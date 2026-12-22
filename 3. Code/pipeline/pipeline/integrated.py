"""INTEGRATED PIPELINE for one client: optimiser -> PIs -> transition engine (exact Day-0 cost) -> score -> best PI.

    solve_client(eng, persona, ci, workdir, cid,...) -> result row (a dict; plain JSON)

`eng` is an `optengine.Engine` shared by all clients of a worker (its market data is loaded once). The transition engine runs in a CHILD process (HiGHS can segfault). Everything not needed later is
deleted by the caller; the row keeps the numbers, the scoring inputs and the best PI.
"""
from __future__ import annotations

from income_basis import income_basis  # noqa: E402
from input_policy import set_aside  # noqa: E402
import copy
import json
import os
import subprocess
import sys
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import scoring  # noqa: E402

CHILD = HERE / "price_child.py"
CHILD_TIMEOUT_S = int(os.environ.get("LPL_CHILD_TIMEOUT", "3000"))                   # D-037: a campaign sets a smaller limit so that one exact pricing cannot run for hours


#  (transition engine docs D174, TRIAL): what EVERY pricing call of the chain asks of the transition engine. Needs transition engine: an older engine refuses these keys (every proposal then fails to price).
#   placement follow_record  the plan follows the proposal's accounts
#   min_completion           a plan that makes less than this share of the asked change is not trusted (no trade is added). 0.90 is a starting value the user chose; it is not derived from data
#   time_budget / time_limit long solver limits, so that the answer does not change because the machine was busy
MIN_COMPLETION = 0.90
TRANSITION_CONFIG = {"placement": "follow_record", "time_budget": 300.0, "time_limit": 60.0}


def transition_options(detail: str = "summary", **extra) -> dict:
    return {"mode": "exact", "detail": detail, "min_completion": MIN_COMPLETION, "config": dict(TRANSITION_CONFIG), **extra}


def non_holdable_in_scope(ci: dict, data_roots=None) -> list:
    """In-scope holdings of products the advisory platform cannot hold (the cost table says `can_be_held_in_lpl_sam` is not "yes": spot bitcoin and ether, USDT, a gold price series).
    The transition engine refuses every proposal that keeps such a holding, so a client with one in an in-scope account would run the optimiser for minutes and end with `pricing.none_succeeded`.
    Accounts held away are left alone by the advisor and are not listed (the transition engine accepts them). Returns [{account_id, account_type, holding_id, ticker, value}]; nothing is listed
    when the cost table cannot be found (the check never blocks a run by itself)."""
    import csv
    import glob
    roots = list(data_roots or []) + [os.environ.get("OPTENGINE_DATA_ROOT"), os.environ.get("LPL_ANNUITY_SYNTH_DATA_ROOT")]
    no = None
    for r in roots:
        for f in glob.glob(os.path.join(r, "COSTS_FINAL", "**", "COST_TABLE_BY_PRODUCT.csv"), recursive=True) if r else []:
            try:
                with open(f, encoding="utf-8-sig", newline="") as fh:
                    no = {row["product_id"] for row in csv.DictReader(fh) if str(row.get("can_be_held_in_lpl_sam")).strip().lower() != "yes"}
                break
            except (OSError, KeyError):
                no = None
        if no is not None:
            break
    if not no:
        return []
    out = []
    for a in ci.get("accounts") or []:
        if a.get("scope") != "in_scope":
            continue
        for h in a.get("holdings") or []:
            t = (h.get("product_ref") or {}).get("ticker")
            if t in no:
                out.append({"account_id": a.get("account_id"), "account_type": a.get("account_type"), "holding_id": h.get("holding_id"), "ticker": t, "value": round(float(h.get("market_value") or 0.0), 2)})
    return out


def refusal_text(bad: list) -> str:
    items = "; ".join("%s $%s in account %s (%s)" % (b["ticker"], format(b["value"], ",.0f"), b["account_id"], b["account_type"]) for b in bad[:6])
    return ("refused before the optimiser ran: the client holds a product the platform cannot hold in an in-scope account: %s (cost table: can_be_held_in_lpl_sam is not yes). "
            "Every proposal that keeps it would be refused by the transition engine. Move it to a held-away account or remove it, then run again" % items)


def rss_mb():
    try:
        import resource                                                       # Unix only (the cluster); on Windows (local debugging) the figure is 0
        return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 1)
    except Exception:  # noqa: BLE001
        return 0.0


def _price_child(request: dict, work: Path, tag: str, timeout: float = CHILD_TIMEOUT_S):
    """-> (answer dict | None, error text | None, seconds)"""
    rq, an = work / f"req_{tag}.json", work / f"ans_{tag}.json"
    rq.write_text(json.dumps(request, default=str), encoding="utf-8")
    t = time.time()
    try:
        p = subprocess.run([sys.executable, str(CHILD), str(rq), str(an)], capture_output=True, text=True, timeout=timeout, cwd=str(ROOT))
    except subprocess.TimeoutExpired:
        return None, f"timeout {timeout:.0f}s", time.time() - t
    if p.returncode != 0 or not an.exists():
        return None, f"child exit {p.returncode}: {(p.stderr or '')[-300:]}", time.time() - t
    try:
        return json.loads(an.read_text(encoding="utf-8")), None, time.time() - t
    except Exception as e:  # noqa: BLE001
        return None, f"bad answer file: {e}", time.time() - t


def _opt_rows(opt_dir: Path):
    import pandas as pd
    df = pd.read_csv(opt_dir / "candidates.csv")
    return df


def _summ(res: dict | None):
    """the numbers of one transition answer that the scoring and the report need"""
    if res is None:
        return {"status": "no_answer", "trusted": False, "cost": None}
    s = res.get("summary") or {}
    return {"status": res.get("status"), "trusted": bool(res.get("trusted")), "cost": s.get("grand_total_cost"), "weights_cost": s.get("weights_cost"), "moves_cost": s.get("moves_cost"),
            "completion_share": s.get("completion_share"), "tax_total": s.get("tax_total"), "base_value": s.get("base_value"), "n_flags": s.get("n_flags"), "time_limited": s.get("time_limited"), "irmaa": s.get("irmaa_info"),
            "error": (res.get("error") or {}).get("code") if isinstance(res.get("error"), dict) else res.get("error"),
            "error_message": str((res.get("error") or {}).get("message") or "")[:300] or None if isinstance(res.get("error"), dict) else None,
            "warnings": sorted({w.get("code") for w in (res.get("warnings") or []) if isinstance(w, dict)})[:12],
            "verify_failed": ((res.get("verification") or {}).get("failed") or ([(res.get("verification") or {}).get("error")] if (res.get("verification") or {}).get("error") else []))[:6],
            "verify_rows": (res.get("verification") or {}).get("failed_rows")}


def best_plan_record(res: dict) -> dict:
    """What row["best_plan"] (and so <client>.plan.json) keeps of the transition engine's full result.
: `in_plan` is kept too. Swaps INSIDE a workplace plan are priced apart (transition D134): their cost rows are in `ledger`, but their TRADES and checks are only in `result["in_plan"]`.
    Their costs are already in `ledger`: a reader must not add `in_plan["cost"]` again."""
    return {"plan": res.get("plan"), "ledger": res.get("ledger"), "checks": res.get("checks"), "flags": res.get("flags"), "in_plan": res.get("in_plan")}


def solve_client(eng, persona: dict, ci: dict, workdir: Path, cid: str, finisher: str = "relax_round", strategies=None, keep_best_plan: bool = True, use_blend: bool = True, relax_limit: bool = True,
                 tax_model: str = "old", feedback: bool = False) -> dict:
    """tax_model 'old' = the optimiser's M4 for everything; 'transition' = the SWITCH-YEAR tax from the transition engine's taxmodel (D-032). feedback = the exact-cost shrink round (feedback.py) with the no-worse guarantee."""
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    row: dict = {"client": cid, "ok": False, "stages": {}, "errors": [], "tax_model": tax_model, "feedback_on": bool(feedback),
                "filing_status": ((persona.get("household") or {}).get("filing_status")), "income_basis": income_basis(persona)}
    persona, ci, _sa = set_aside(persona, ci)                               # 4 Dec 2026 input policy: spot gold / crypto is not investable wealth: set aside before any engine sees the client
    row["set_aside_usd"] = _sa["set_aside_usd"]
    if _sa["items"]:
        row["set_aside_items"] = _sa["items"]
    bad = non_holdable_in_scope(ci)
    if bad:                                                                 # F15: say it at the door, in the first second, not after the optimiser
        row["errors"].append(refusal_text(bad))
        row["not_holdable"] = bad
        return row
    eng.config.setdefault("tax", {})["model"] = tax_model
    t0 = time.time()
    # ---------------------------------------------------------------- 1. the optimiser
    try:
        from optengine.steps import s7_output_validation as s7
        t = time.time()
        ctx = eng.prepare(persona, ci)
        row["tax_model_used"] = type(ctx.models.tax).__name__
        try:
            row["marginal_rates"] = {k: round(float(v), 4) for k, v in ctx.models.tax.marginal_rates().items()}      # LOOP 25 Nov: the client's marginal tax rates (a planted tax-location flaw costs nothing at a 0% rate)
        except Exception:  # noqa: BLE001
            row["marginal_rates"] = None                      # what RAN (the row's tax_model is what was asked): the acceptance check compares the two
        row["stages"]["prepare_s"] = round(time.time() - t, 1)
        t = time.time()
        if strategies:
            from optengine.contracts import RunResult
            rs = [eng.run(ctx, n, finisher=finisher) for n in strategies if n != "blend_to_risk"]
            g = ctx._memo.get("a1_grid")
            core, ci_eval = (g["core"], g["ci_eval"]) if g else eng._core(ctx)
            run = RunResult(results=tuple(rs), pis=(), baseline=eng._baseline(core, ci_eval))
        else:
            run = eng.run_all(ctx, finisher=finisher)
        row["stages"]["strategies_s"] = round(time.time() - t, 1)
        if not any(r.candidates for r in run.results) and relax_limit:
            # D-010: no book meets the client's loss limit L at all (e.g. 6% tolerance with a fixed book): re-run the cheap strategies with L raised in steps, so that the client still gets
            # the least-risky answer; the step is reported (row["limit_relaxed"]) and the score marks the choice as a fallback.
            L0 = float((persona.get("risk") or {}).get("max_tolerable_loss") or 0.0)
            for mult in (1.25, 1.6, 2.2, 3.5, 6.0):
                p2 = copy.deepcopy(persona)
                p2.setdefault("risk", {})["max_tolerable_loss"] = min(1.0, L0 * mult)
                ctx2 = eng.prepare(p2, ci)
                names = ["benchmark_60_40", "benchmark_equal_weight", "benchmark_target_date", "a3_hrp", "a3_erc", "a5_glide_path"]
                from optengine.contracts import RunResult
                rs = [eng.run(ctx2, n, finisher=finisher) for n in names]
                g = ctx2._memo.get("a1_grid")
                core2, ci_eval2 = (g["core"], g["ci_eval"]) if g else eng._core(ctx2)
                run2 = RunResult(results=tuple(rs), pis=(), baseline=eng._baseline(core2, ci_eval2))
                if any(r.candidates for r in rs):
                    ctx, run = ctx2, run2
                    row["tax_model_used"] = type(ctx.models.tax).__name__
                    row["limit_relaxed"] = {"from": L0, "to": round(min(1.0, L0 * mult), 4), "factor": mult}
                    break
            row["stages"]["relax_s"] = round(time.time() - t, 1)
        t = time.time()
        if use_blend and (not strategies or "blend_to_risk" in strategies):
            from blend import add_blends                                       # D-008: the largest step towards a better book that still passes the client's own risk rule
            run = add_blends(eng, ctx, run)
            row["stages"]["blend_s"] = round(time.time() - t, 1)
        try:
            from optengine.core.risk_rule import mark
            g_ = ctx._memo.get("a1_grid")
            ci_pos_ = (g_["core"] if g_ else eng._core(ctx)[0]).ci_positions()
            row["ci_feasible"] = bool(mark(ctx, ci_pos_, ci_pos_)["feasible"])
        except Exception:  # noqa: BLE001
            row["ci_feasible"] = None
        try:                                                                  # R16 disclosure (report-only): which funds the history guard removed for this client, and why (empty when the overlay has no guard)
            hg = (getattr(ctx, "inputs", None) or {}).get("history_guard")
            row["history_guard"] = json.loads(json.dumps(hg, default=str)) if hg is not None else None
        except Exception:  # noqa: BLE001
            row["history_guard"] = None
        t = time.time()
        run = eng.validate(ctx, run)
        opt_dir = workdir / "opt"
        s7.write(str(opt_dir), ctx, run)
        row["stages"]["write_s"] = round(time.time() - t, 1)
        try:                                                                  # which assumptions this client's run actually used (evidence for the synthetic-data audit)
            su = json.loads((opt_dir / "synthetic_used.json").read_text(encoding="utf-8"))
            row["synthetic_used"] = sorted(su.keys()) if isinstance(su, dict) else sorted({str(x.get("key") or x.get("name") or x)[:60] for x in su})[:40]
        except Exception:  # noqa: BLE001
            row["synthetic_used"] = None
        row["opt_status"] = {r.strategy: {"status": r.status, "reason": (r.reason or "")[:160], "n": len(r.candidates), "s": r.seconds, "notes": [str(x)[:120] for x in r.notes[:4]]} for r in run.results}
    except Exception as e:  # noqa: BLE001
        row["errors"].append("optimiser: " + "".join(traceback.format_exception_only(type(e), e)).strip()[:400])
        row["trace"] = traceback.format_exc()[-1500:]
        if "no instrument is buyable" in str(e):                              # D-011: the client's own gates leave nothing to buy: the honest answer is "keep the CI", not an error
            row["choice"] = {"rule": scoring.RULE, "horizon_years": scoring.HORIZON_YEARS, "best": scoring.KEEP_LABEL, "best_advantage": 0.0, "fallback": None, "keep_beats_all": True,
                             "reason": "no instrument passes the client's own screening gates (risk tolerance etc.): nothing can be recommended, the CI stays"}
            try:                                                              # D-038 (report text only; the answer 'keep' is unchanged): say WHY, because the screen's 'largest drop at step 7' is not the cause for these clients
                _ci = ci if isinstance(ci, dict) else json.loads(Path(ci).read_text(encoding="utf-8"))
                _scope = [(a.get("account_type"), a.get("value")) for a in _ci.get("accounts", []) if a.get("scope") == "in_scope"]
                if _scope and all(str(k).startswith("annuity") for k, _v in _scope):
                    row["not_assessable"] = {"reason": "the only account in scope is an annuity (%s); no fund can be bought inside it and the other accounts are held away, so there is nothing for the fund optimiser to change. Annuity alternatives are not compared by this tool: the client must be told the portfolio could NOT be assessed (this is not a finding that keeping is best)." % ", ".join("%s $%s" % (k, format(round(float(v or 0)), ",")) for k, v in _scope)}
                    row["choice"]["reason"] = row["not_assessable"]["reason"]
            except Exception:  # noqa: BLE001
                pass
            row["ok"], row["unoptimisable"] = True, True
            row["v0"] = float(ci.get("total_value") or 0.0)
        row["stages"]["total_s"] = round(time.time() - t0, 1)
        row["rss_mb"] = rss_mb()
        return row
    # ---------------------------------------------------------------- 2. the PIs
    df = _opt_rows(opt_dir)
    ci_row = df[df.strategy == "ci_retain"].iloc[0]
    v0 = float(ci.get("total_value") or 0.0)
    row["v0"], row["r_ci"], row["cvar_ci"] = v0, float(ci_row["exp_return_1y_nominal_net"]), float(ci_row["cvar95_loss_1y_nominal_net"])
    row["cvar_limit"] = float((persona.get("risk") or {}).get("max_tolerable_loss") or 0.0)
    pis, docs = [], []
    for _, r in df.iterrows():
        if r["strategy"] == "ci_retain" or not isinstance(r["label"], str):   # rows without a label are strategies that produced no candidate (skipped / infeasible): not PIs
            continue
        entry = {"label": r["label"], "strategy": r["strategy"], "kind": r["kind"], "r_net": float(r["exp_return_1y_nominal_net"]), "cvar": float(r["cvar95_loss_1y_nominal_net"]),
                 "feasible": bool(r["feasible"]), "risk_note": str(r["risk_rule_note"])[:120], "opt_tax": float(r["transition_tax_usd_nominal"]), "opt_cost": float(r["transition_cost_usd_nominal"]),
                 "placement": str(r["placement_status"]), "roundtrip_ok": bool(r["roundtrip_ok"]), "opt_flags": str(r["flags"])[:200] if str(r["flags"]) != "nan" else ""}
        f = r["file"]
        if isinstance(f, str) and f.endswith(".json") and (opt_dir / f).exists():
            docs.append(json.loads((opt_dir / f).read_text(encoding="utf-8")))
            entry["_i"] = len(docs) - 1
        else:
            entry["status"], entry["cost"], entry["trusted"] = "no_pi_file", None, False
        pis.append(entry)
    row["n_pis"] = len(pis)
    if not pis:                                                                # D-039: the optimiser found no book that differs from the CI and passes the client's own gates (every strategy 'same book as the CI' or infeasible): the honest answer is "the CI stays"
        row["choice"] = {"rule": scoring.RULE, "horizon_years": scoring.HORIZON_YEARS, "best": scoring.KEEP_LABEL, "best_advantage": 0.0, "fallback": None, "keep_beats_all": True,
                         "reason": "no book other than the CI passes the client's own risk rule and gates (every strategy returned the CI itself or no feasible book): nothing to recommend, the CI stays"}
        row["ok"], row["no_alternative"] = True, True
        row["stages"]["total_s"] = round(time.time() - t0, 1)
        row["rss_mb"] = rss_mb()
        return row
    # ---------------------------------------------------------------- 3. the transition engine prices every written PI
    if docs:
        t = time.time()
        req = {"request_id": cid, "ci": ci, "persona": persona, "pis": docs, "options": transition_options(bands=False)}
        ans, err, secs = _price_child(req, workdir, "all")
        row["stages"]["transition_s"] = round(time.time() - t, 1)
        results = (ans or {}).get("results") or []
        if ans is None or len(results) != len(docs):
            row["errors"].append("transition(all): " + (err or f"answer has {len(results)} results for {len(docs)} PIs: {str((ans or {}).get('error'))[:200]}"))
            results = [None] * len(docs)
            if ans is None or not results:                                     # a crash or a refusal of the batch: price each PI alone (a crash then costs one PI, not all)
                for k, d in enumerate(docs):
                    a1, e1, _ = _price_child({"request_id": f"{cid}-{k}", "ci": ci, "persona": persona, "pi": d, "options": transition_options(bands=False)}, workdir, f"one{k}")
                    results[k] = ((a1 or {}).get("results") or [None])[0]
                    if a1 is None:
                        row["errors"].append(f"transition(pi {k}): {e1}")
        for e in pis:
            if "_i" in e:
                e.update(_summ(results[e.pop("_i")]))
        priced_ = [e for e in pis if e.get("cost") is not None and e.get("trusted")]
        msgs_ = {}
        for e in pis:
            if e.get("error_message"):
                msgs_[e["error_message"]] = msgs_.get(e["error_message"], 0) + 1
        if pis and not priced_ and msgs_:                                   # F16: when no proposal could be priced, the stage says why (the most common sentences of the transition engine)
            row["errors"].append("pricing: " + "; ".join("%s (%d of %d proposals)" % (m, c, len(pis)) for m, c in sorted(msgs_.items(), key=lambda kv: -kv[1])[:3])[:600])
    # ---------------------------------------------------------------- 4. score and choose
    row["pis"] = pis
    row["choice"] = scoring.score_client(row)
    fb_docs = {}
    if feedback and docs:
        row["choice_round0"] = copy.deepcopy(row["choice"])
        try:
            import feedback as fb
            t = time.time()
            info = fb.feedback_round(eng, ctx, run, row, workdir, cid, persona, ci, _price_child, _summ, _opt_rows)
            fb_docs = info.pop("docs", {})
            row["feedback"] = info
            row["stages"]["feedback_s"] = round(time.time() - t, 1)
        except Exception as e:  # noqa: BLE001                                     the feedback round must never lose a client: round 0 stands
            row["choice"] = row["choice_round0"]
            row["feedback"] = {"error": "".join(traceback.format_exception_only(type(e), e)).strip()[:300], "no_worse": True}
            row["errors"].append("feedback: " + row["feedback"]["error"])
    # ---------------------------------------------------------------- 5. the best PI: keep its document and the transition engine's plan
    b = row["choice"].get("best")
    if b and b != scoring.KEEP_LABEL and keep_best_plan:
        if b in fb_docs:
            best_doc = fb_docs[b]
        else:
            file = df[df.label == b].iloc[0]["file"]
            best_doc = json.loads((opt_dir / file).read_text(encoding="utf-8"))
        row["best_pi"] = best_doc
        req = {"request_id": cid + "-best", "ci": ci, "persona": persona, "pi": best_doc, "options": transition_options("full", record=False)}
        ans, err, _ = _price_child(req, workdir, "best")
        if ans and ans.get("results"):
            r0 = ans["results"][0]
            res = r0.get("result") or {}
            row["best_plan"] = best_plan_record(res)
        elif err:
            row["errors"].append("transition(best, full): " + err)
    # ---------------------------------------------------------------- 5b. the REDUCED-MENU rule (PROTOCOL entry 2): the best PI among A3 HRP / A3 ERC / the A1 options and their blends and shrinks, stored with its document
    try:
        import re as _re

        def _parent(lbl):
            b = _re.sub(r"^(Shrink \d+% of |Blend \d+% of )+", "", lbl)
            return _re.sub(r"\(.*?\)|S\d+ to \d+%", "", b).strip()
        a1 = ("Growth", "Balanced", "Defensive", "Minimal change", "Low-cost partial")
        sub = [copy.deepcopy(p) for p in row["pis"] if isinstance(p.get("label"), str) and (_parent(p["label"]).startswith("A3 ") or _parent(p["label"]) in a1)]
        r2 = {"v0": row["v0"], "r_ci": row["r_ci"], "ci_feasible": row.get("ci_feasible"), "cvar_limit": row.get("cvar_limit"), "pis": sub}
        ch2 = scoring.score_client(r2)
        row["reduced"] = {"best": ch2.get("best"), "best_advantage": ch2.get("best_advantage"), "fallback": ch2.get("fallback"), "n_candidates": len(sub)}
        b2 = ch2.get("best")
        if b2 and b2 != scoring.KEEP_LABEL:
            if b2 in fb_docs:
                row["best_pi_reduced"] = fb_docs[b2]
            else:
                hit = df[df.label == b2]
                if len(hit):
                    row["best_pi_reduced"] = json.loads((opt_dir / hit.iloc[0]["file"]).read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        row["reduced"] = {"error": repr(e)[:200]}
    if os.environ.get("LPL_STORE_ALL") == "1":                               # D-044: keep the documents of ALL eligible PIs so that other selection rules can be scored offline on realised returns (local development runs only: the rows get large)
        try:
            allp = {}
            for p_ in row["pis"]:
                if p_.get("eligible") and isinstance(p_.get("label"), str) and len(allp) < 60:
                    lab = p_["label"]
                    if lab in fb_docs:
                        allp[lab] = fb_docs[lab]
                    else:
                        hit = df[df.label == lab]
                        if len(hit):
                            allp[lab] = json.loads((opt_dir / hit.iloc[0]["file"]).read_text(encoding="utf-8"))
            row["all_pi_docs"] = allp
        except Exception as e:  # noqa: BLE001
            row["all_pi_docs_error"] = repr(e)[:200]
    row["ok"] = bool(row["choice"].get("best"))                              # the choice may be "keep the CI": a valid answer
    row["stages"]["total_s"] = round(time.time() - t0, 1)
    row["rss_mb"] = rss_mb()
    return row


def solve_client_both(eng, persona: dict, ci: dict, workdir: Path, cid: str, **kw) -> dict:
    """D-038: BEST OF BOTH tax models. Runs the pipeline twice (the optimiser's own tax model without feedback, and the transition engine's switch-year tax with the feedback round), and keeps the answer whose EXACT-priced
    advantage (the transition engine prices every PI of both runs, the same scoring rule) is higher. Why: in job 809409 the merged tax model alone scored lower than the old one for ~150 of 3,250 clients (L-028): the
    optimiser's linearised estimates steer the search differently, and the exact judge, not the estimate, must decide. Costs twice the optimiser time."""
    workdir = Path(workdir)
    kw = {k: v for k, v in kw.items() if k not in ("tax_model", "feedback")}
    a = solve_client(eng, persona, ci, workdir / "old", cid, tax_model="old", feedback=False, **kw)
    c = solve_client(eng, persona, ci, workdir / "transition", cid, tax_model="transition", feedback=True, **kw)

    def adv(r):
        return ((r.get("choice") or {}).get("best_advantage")) if r.get("ok") else None
    aa, ca = adv(a), adv(c)
    if ca is None and aa is None:
        pick, row = "transition", c
    elif ca is None:
        pick, row = "old", a
    elif aa is None:
        pick, row = "transition", c
    else:
        pick, row = ("old", a) if aa > ca else ("transition", c)
    other = a if pick == "transition" else c
    row = dict(row)
    row["client"] = cid
    row["both"] = {"picked": pick, "advantage_old": aa, "advantage_transition": ca, "other_errors": list(other.get("errors") or [])[:3]}
    row["stages"] = dict(row.get("stages") or {}, total_s=round(float((a.get("stages") or {}).get("total_s") or 0) + float((c.get("stages") or {}).get("total_s") or 0), 1))
    row["tax_model"] = "both"
    return row

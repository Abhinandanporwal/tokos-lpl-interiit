"""THE SINGLE OUTPUT FILE PER CLIENT of the end-to-end pipeline (, 2 Dec 2026): `final/<client>.json`.

One file holds everything the engines output for the client, so that the advisor proposal, the investor-ready proposal and any other reader take what they need from ONE place:
  candidates               ONE table with the same fields for EVERY portfolio compared (the current one, our proposals, every advisor PI; none or many advisor PIs): status, trust, Day-0 cost and tax, back-test, projection, gates, and the result against the current portfolio on every seed
  decision                 the delivered decision (three-seed rule of stable_decision.py), with its status in plain words and the verdict of every seed
  seeds                    for every seed run: the arm, seed, paths and the COMPLETE comparison document (comparison.json: candidates, back-test, projection, tax view, gates, decision, flags, settings, timings)
  optimiser_stage          the optimiser's row for the client (every field it writes: proposals with cost, trust and eligibility, the choice, the feedback round, the saved best plan, the proposal records), and the selection entry
  assumptions_and_limitations
      engine_flags         the free-text flags and notes every engine wrote for this client (projection, back-test, comparison, transition)
      structured           the machine-readable facts: state tax complete / missing / approximated, wash sales modelled, the loss limit used and its source, the interim-value check, the rebalancing rule
      state                only the client's own state: what the tax engine assumes for it (starting point, evidence, what is unverified for the client's filing status, the state's rules), and what the engine returned
      general_assumptions  the engine-wide assumptions that shape every client's numbers (register rows, verified, HIGH impact; the list is relevance.GENERAL_IDS)
      client_specific_assumptions  register rows that apply because of THIS client's state, accounts, holdings or proposals, each with `applies_to` (client / current portfolio / the proposals) and the reason
      limitations          the open limitations (DISCREPANCIES_V2) that apply to this client, each with `applies_to`
      not_shown            counts and ids of what was left out because it does not apply (the complete register is referenced below)
  provenance               engine versions as the comparison wrote them, the optimiser's stage, the register version, the time of the run, seconds per stage
No number is computed here: the file only gathers what the engines wrote. All data are SYNTHETIC; human review is pending.

    python pipeline/final_output.py --stageb OUT_DIR [--rows rows.jsonl...] [--selection selection.json] [--register pipeline/assumptions_register.json] [--out OUT_DIR/final] [--clients CL001,CL002]
OUT_DIR holds <client>_v15 / _v15s2 / _v15s3 / comparison.json (the stage B result; the arms are read from the folder names) as stable_decision.py expects."""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from stable_decision import stable_decision  # noqa: E402  (the delivery rule is NOT re-implemented here)
import relevance  # noqa: E402  (: which assumptions and limitations apply to THIS client)

SCHEMA = "lpl_client_result"
SCHEMA_VERSION = "1.2.0"
ARMS = ("v15", "v15s2", "v15s3")
ASPECT = {"tax": "tax", "tax data": "tax", "state fund tax": "tax", "retirement": "projection", "backtest": "backtest", "optimiser": "optimisation", "transition": "transition",
          "comparison": "comparison", "pipeline_loop": "pipeline"}          # every other component of the register is a data component
DATA_COMPONENTS_ARE = "data"
STATUS_KIND = {"three_seed_agreement": "switch", "incomplete_seeds": "keep_incomplete_seeds", "not_reproducible": "keep_not_reproducible"}


def _aspect(component: str) -> str:
    return ASPECT.get(component, DATA_COMPONENTS_ARE)


def decision_block(docs: dict) -> dict:
    ordered = [docs.get(a) for a in ARMS]
    sd = stable_decision(ordered)
    per = []
    for arm in ARMS:
        d = docs.get(arm)
        if not d:
            per.append({"arm": arm, "available": False})
            continue
        dom = d["decision"]["decisions"]["dominance"]
        sc = d.get("scenario") or {}
        per.append({"arm": arm, "available": True, "seed": sc.get("seed"), "paths": sc.get("paths"), "verdict": dom.get("verdict"), "winner": dom.get("winner"),
                    "keep_basis": dom.get("keep_basis"), "robust": dom.get("robust")})
    basis = sd.get("basis")
    kind = STATUS_KIND.get(basis) or ("switch" if sd["verdict"] == "switch" else "keep_evidenced")
    text = {"switch": "switch: the same proposal wins on all three seeds",
            "keep_incomplete_seeds": "keep by default: at least one seed has no result, so the three-seed rule cannot be applied (not an endorsement of the current portfolio)",
            "keep_not_reproducible": "keep: a seed said switch but the seeds do not agree on the same winner (not reproducible)",
            "keep_evidenced": "keep: every seed says keep (basis: %s)" % basis}[kind]
    return {"verdict": sd["verdict"], "winner": sd.get("winner"), "basis": basis, "grade": sd.get("grade"), "status_kind": kind, "status_text": text, "per_seed": per,
            "rule": "a switch is delivered only when all three seeds name the same winner (pipeline/stable_decision.py)"}


def compact_flags(flags) -> list:
    """the flags of one run, repeated messages collapsed by template: the projection writes one note per path-year (23,000 copies of 'state tax of PA: the retirement-income exclusion was applied (amount)' for one client).
    A message that occurs once stays as it is; a template that occurs n times becomes {"text": first example, "count": n, "numbers_vary": bool}. The complete list stays unchanged in the seed's comparison document."""
    groups, order = {}, []
    for f in flags or []:
        t = re.sub(r"\d+(\.\d+)?", "#", str(f))
        if t not in groups:
            groups[t] = [f, 0, set()]
            order.append(t)
        groups[t][1] += 1
        groups[t][2].add(str(f))
    return [groups[t][0] if groups[t][1] == 1 else {"text": groups[t][0], "count": groups[t][1], "numbers_vary": len(groups[t][2]) > 1} for t in order]


def _flags(doc: dict) -> dict:
    out = {"comparison": [], "projection": {}, "backtest": {}, "notes_by_candidate": {}}
    for k in ("flags",):
        out["comparison"] += [f for f in compact_flags(doc.get(k) or []) if f not in out["comparison"]]
    for c in doc.get("candidates", []):
        lab = c.get("label")
        rt, bt = c.get("rt") or {}, c.get("bt") or {}
        if rt.get("flags"):
            out["projection"][lab] = compact_flags(rt["flags"])
        if bt.get("flags"):
            out["backtest"][lab] = compact_flags(bt["flags"])
        if c.get("notes"):
            out["notes_by_candidate"][lab] = c["notes"]
    return out


def _structured(doc: dict) -> dict:
    cands = doc.get("candidates", [])
    state = {}
    for c in cands:
        rt = c.get("rt") or {}
        if "state_tax_complete" in rt:
            state[c.get("label")] = {k: rt.get(k) for k in ("state_tax_complete", "state_tax_missing_years", "state_tax_missing_share", "state_tax_missing_reason", "state_tax_approximated", "state_tax_approximation")}
    wash = sorted({c.get("label") for c in cands if (c.get("rt") or {}).get("wash_sales_modelled") is False})
    return {"state_tax": state or None, "wash_sales_modelled": False if wash else None, "loss_limit": (doc.get("client") or {}).get("loss_limit") or (doc.get("client") or {}).get("max_tolerable_loss"),
            "client_facts": doc.get("client"), "loss_limit_notes": (doc.get("client") or {}).get("notes"), "loss_limit_source": (doc.get("client") or {}).get("loss_limit_source"), "interim_check": doc.get("interim_check"), "rebalancing_rule": doc.get("rebalancing_rule"), "backtest_window": doc.get("backtest_window"),
            "backtest_settings": doc.get("backtest_settings"), "projection_settings": doc.get("projection_settings"), "horizon": doc.get("horizon")}


BT_FIELDS = ("status", "after_tax_cagr", "after_tax_cagr_real", "end_value_after_tax", "volatility", "max_drawdown", "fees_paid", "trade_costs", "cumulative_net_tax", "fee_and_cost_drag", "tax_drag")
RT_FIELDS = ("status", "paths", "last_age", "success_probability", "unfunded_share_mean", "terminal_wealth_median", "wealth_at_last_age_after_tax", "legacy_probability",
             "lifetime_tax_and_costs_median", "first_year_tax_median", "avg_spendable_median")
PAIRED_FIELDS = ("success_difference", "success_difference_se", "terminal_after_tax_difference_median", "lifetime_tax_difference_median", "break_even_years")
ROLE = {"current": "current portfolio", "optimiser": "our proposal (the optimiser)", "advisor": "advisor proposal (supplied)"}


def candidate_table(docs: dict, winner: str | None) -> dict:
    """ONE table, the same fields for every portfolio compared: the current portfolio (CI), our proposals and every advisor PI (none or many). A field that does not apply is null, never
    left out. Numbers are copied from the comparison document of the first seed (the main run); `vs_current_by_seed` gives the result against the current portfolio on every seed."""
    main = next((docs[a] for a in ARMS if docs.get(a)), None)
    if not main:
        return {"menu": {}, "rows": []}
    rows = []
    for c in main.get("candidates", []):
        lab, kind = c.get("label"), c.get("kind")
        bt, rt, tx, gate, paired = c.get("bt") or {}, c.get("rt") or {}, c.get("tax") or {}, c.get("gate") or {}, c.get("paired_vs_ci") or {}
        d0 = c.get("day0_cost") or {}
        cats = d0.get("by_category") or {}
        day0_tax = tx.get("day0_tax")
        if day0_tax is None and (cats or d0.get("amount") == 0.0):                   # no exact plan: the tax part of the cost categories (0 for the current portfolio); null when the cost has no breakdown
            day0_tax = round(sum(v for k, v in cats.items() if str(k).startswith("tax") and isinstance(v, (int, float))), 2)
        vs = {}
        for a in ARMS:
            d = docs.get(a)
            per = (((d or {}).get("decision") or {}).get("decisions") or {}).get("dominance", {}).get("per_pi", {}) if d else {}
            vs[a] = ({"class": per[lab].get("class"), "gate_pass": per[lab].get("gate_pass")} if lab in per else None) if d else None
        rows.append({
            "label": lab, "role": ROLE.get(kind, kind), "kind": kind, "status": c.get("status"), "trusted": c.get("trusted"), "priced_as": c.get("priced_as"),
            "transition_warnings": c.get("transition_warnings") or [], "error": c.get("error"),
            "day0": {"cost_usd": d0.get("amount"), "cost_by_category": d0.get("by_category"), "cost_source": d0.get("source"), "tax_usd": day0_tax, "moved_value_usd": c.get("moved_value")},
            "backtest": {k: bt.get(k) for k in BT_FIELDS}, "backtest_window": (bt.get("window") or {}).get("label") if isinstance(bt.get("window"), dict) else None,
            "projection": {k: rt.get(k) for k in RT_FIELDS},
            "tax": {k: tx.get(k) for k in ("backtest_yearly_tax_paid", "backtest_tax_drag", "projection_first_year_tax_median", "projection_lifetime_tax_median")},
            "gates": {"pass": gate.get("pass"), "violation": gate.get("violation"), "by_gate": {g: {"pass": v.get("pass"), "warn": v.get("warn")} for g, v in (gate.get("gates") or {}).items()},
                      "warnings": gate.get("warnings") or []},
            "paired_vs_current": {k: paired.get(k) for k in PAIRED_FIELDS} if paired else {k: None for k in PAIRED_FIELDS},
            "vs_current_by_seed": vs, "delivered": bool(winner) and lab == winner})
    menu = {"current": [r["label"] for r in rows if r["kind"] == "current"], "optimiser": [r["label"] for r in rows if r["kind"] == "optimiser"],
            "advisor": [r["label"] for r in rows if r["kind"] == "advisor"]}
    return {"menu": menu, "advisor_pi_count": len(menu["advisor"]), "taken_from_seed": next(a for a in ARMS if docs.get(a)), "rows": rows}


def load_register(path: Path | None) -> dict:
    if not path or not Path(path).exists():
        return {"version": None, "rows": [], "discrepancies": []}
    return json.loads(Path(path).read_text(encoding="utf-8"))


def proposal_records(row: dict | None, sel: dict | None, extra: dict | None = None) -> dict:
    """candidate label (as the comparison names it) -> the proposal's CI-schema record from the optimiser stage: 'Optimiser PI' = the first selected label, 'Optimiser PI k' = the k-th"""
    out = {}
    docs = (row or {}).get("all_pi_docs") or {}
    for k, name in enumerate((sel or {}).get("labels") or [], start=1):
        if name in docs:
            out["Optimiser PI" if k == 1 else "Optimiser PI %d" % k] = docs[name]
    out.update(extra or {})                      # the advisors' own records ("Advisor PI k"), when the inputs folder holds them
    return out


def load_profiles(path: Path | None) -> dict | None:
    p = Path(path) if path else HERE / "state_profiles.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def major_assumptions(reg: dict) -> dict:
    by = {}
    for r in reg.get("rows", []):
        if r.get("impact") != "HIGH" or r.get("verdict_v2") not in ("STILL_TRUE", "CHANGED", "NEW") or r.get("verify_method") in ("cannot_check", "none", None):
            continue
        by.setdefault(_aspect(r.get("component", "")), []).append({k: r.get(k) for k in ("id", "component", "topic", "assumption_plain_english", "value_or_rule", "where", "status", "impact", "verdict_v2", "verify_method")})
    return by


def known_limitations(reg: dict) -> list:
    return [{k: d.get(k) for k in ("item", "area", "status", "what_now", "effect_if_open", "handling")} for d in reg.get("discrepancies", [])
            if str(d.get("status", "")).startswith(("STILL_OPEN", "OPEN", "CHANGED", "CANNOT_CHECK", "REPORT", "DECLARED"))]


def assumptions_block(cid, docs, row, sel, reg, ci, profiles, flags, structured, advisors=None) -> dict:
    """option A (decided by the lead, 2 Dec 2026): only what applies to this client, its current portfolio and its proposals; the full register stays in assumptions_register.json"""
    F = relevance.build_features(docs, ci, proposal_records(row, sel, advisors), profiles, decision_block(docs)["verdict"])
    rows = relevance.select_rows(reg, F, _aspect)
    lim = relevance.select_limitations(reg, F)
    first = next((d for d in docs.values() if d), {})
    client = first.get("client") or {}
    return {"engine_flags": flags, "structured": structured,
            "state": relevance.state_block(profiles, client.get("state"), client.get("filing_status"), structured.get("state_tax")),
            "general_assumptions": rows["general"], "client_specific_assumptions": rows["conditional"], "limitations": lim["shown"],
            "not_shown": {"assumption_rows": len(rows["not_shown_row_ids"]), "assumption_row_ids": rows["not_shown_row_ids"], "limitations_text_only": lim["not_shown_text_only"],
                          "limitations_not_applicable": lim["not_shown_not_applicable"]},
            "relevance": {"features_true": {k: {"sources": v["sources"], "reasons": v["reasons"]} for k, v in F.items() if k != "always"},
                          "rule": "general rows are shown once; a conditional row is shown only when its condition is true for the client, its current portfolio or a proposal; a conditional row without a rule is not shown (counted); "
                                  "when the holdings of a source are not available every holdings feature counts as true for it",
                          "holdings_available": {"current_portfolio": ci is not None, "proposals": sorted(proposal_records(row, sel, advisors))}},
            "register": {"version": reg.get("version"), "rows_total": len(reg.get("rows", [])), "sha256": reg.get("sha256"), "file": "pipeline/assumptions_register.json",
                         "state_profiles": {"law_year": (profiles or {}).get("law_year"), "built_from": (profiles or {}).get("built_from")}}}


def input_policy_block(row: dict | None, sel: dict | None) -> dict:
    """4 Dec 2026 input policy: spot gold and crypto the client holds are set aside (not investable wealth, not modelled). Always present; 0 when the client holds none. Advisor proposals that held spot assets are listed too."""
    sa = (sel or {}).get("set_aside") or {}
    items = sa.get("items") or (row or {}).get("set_aside_items") or []
    usd = sa.get("set_aside_usd", (row or {}).get("set_aside_usd", 0.0)) or 0.0
    adv = sa.get("advisor_pis") or {}
    return {"set_aside_usd": round(float(usd), 2), "items": items, "advisor_proposals_changed": adv,
            "rule": "spot bitcoin, ether, USDT, physical gold and the gold price series are not investable wealth here: set aside before the engines run, kept by the client, not modelled (no return, risk, tax or sale); "
                    "ETFs on gold, silver or bitcoin stay investable",
            "note": ("the client keeps $%s of spot gold / crypto outside the review: the comparison ignores its price risk and tax, so the portfolio may be less risky than the client's whole wealth" % format(float(usd), ",.0f")
                     if usd else "") + (" An advisor proposal that held spot gold / crypto was stripped of it and its accounts conformed to the client's trimmed accounts." if adv else "")}


def build_client(cid: str, docs: dict, row: dict | None, sel: dict | None, reg: dict, meta: dict | None, ci: dict | None = None, profiles: dict | None = None, advisors: dict | None = None) -> dict:
    present = [d for d in docs.values() if d]
    first = present[0] if present else {}
    flags = {a: _flags(d) for a, d in docs.items() if d}
    structured = _structured(first) if first else {}
    return {
        "schema": SCHEMA, "schema_version": SCHEMA_VERSION, "synthetic": True, "human_review_pending": True, "client": cid,
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "decision": decision_block(docs),
        "input_policy": input_policy_block(row, sel),
        "candidates": candidate_table(docs, decision_block(docs).get("winner")),
        "seeds": [{"arm": a, "seed": (d.get("scenario") or {}).get("seed"), "paths": (d.get("scenario") or {}).get("paths"), "comparison": d} for a, d in docs.items() if d],
        "optimiser_stage": {"row": row, "selection": sel},
        "assumptions_and_limitations": assumptions_block(cid, docs, row, sel, reg, ci, profiles, flags, structured, advisors),
        "provenance": {"engine_version_text": first.get("engine_version"), "run_at": {a: d.get("run_at") for a, d in docs.items() if d}, "seconds": {a: d.get("seconds") for a, d in docs.items() if d},
                       "optimiser_stage_seconds": (row or {}).get("stages"), "meta": meta},
    }


def gather(stageb: Path, clients: list[str] | None) -> dict:
    found = {}
    for f in sorted(stageb.glob("*_*/comparison.json")):
        name = f.parent.name
        cid, arm = name.rsplit("_", 1)
        if arm in ARMS and (clients is None or cid in clients):
            found.setdefault(cid, {})[arm] = json.loads(f.read_text(encoding="utf-8"))
    return found


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--stageb", required=True)
    ap.add_argument("--rows", nargs="*", default=[], help="stage A rows (rows_*.jsonl)")
    ap.add_argument("--selection", default="")
    ap.add_argument("--register", default=str(HERE / "assumptions_register.json"))
    ap.add_argument("--meta", default="", help="a json file with versions, commit ids, data fingerprints to copy into provenance.meta")
    ap.add_argument("--out", default="")
    ap.add_argument("--clients", default="")
    ap.add_argument("--ci-dir", default="", help="folder with <client>_ci.json (the current portfolios): lets the display check what the client holds; without it every holdings-based assumption counts as applying")
    ap.add_argument("--state-profiles", default="", help="state_profiles.json (default: next to this file)")
    a = ap.parse_args(argv)
    sb = Path(a.stageb)
    out = Path(a.out) if a.out else sb / "final"
    out.mkdir(parents=True, exist_ok=True)
    want = [x for x in a.clients.split(",") if x] or None
    rows = {}
    for rf in a.rows:
        for line in open(rf, encoding="utf-8"):
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if o.get("kind") == "client":
                rows[str(o["client"]).split("__")[0]] = o
    sel = {}
    if a.selection and Path(a.selection).exists():
        for e in json.loads(Path(a.selection).read_text(encoding="utf-8")):
            sel[e["client"]] = e
    reg = load_register(Path(a.register))
    meta = json.loads(Path(a.meta).read_text(encoding="utf-8")) if a.meta else None
    profiles = load_profiles(a.state_profiles or None)
    index = []
    for cid, docs in sorted(gather(sb, want).items()):
        ci = None
        if a.ci_dir:
            ci = None
            for name in (cid + ".ci.json", cid + "_ci.json"):                                   # the stage-B inputs folder writes <client>.ci.json, the client folders <client>_ci.json
                cf = Path(a.ci_dir) / name
                if cf.exists():
                    ci = json.loads(cf.read_text(encoding="utf-8"))
                    break
        advisors = {}
        if a.ci_dir:                                                                          # the advisors' own records sit beside the CI: <client>.advisor_pi1.json, 2, ...
            for k, af in enumerate(sorted(Path(a.ci_dir).glob(cid + ".advisor_pi*.json"), key=lambda f: int(re.sub(r"\D", "", f.stem.split(".")[-1]) or 0)), start=1):
                advisors["Advisor PI %d" % k] = json.loads(af.read_text(encoding="utf-8"))
        res = build_client(cid, docs, rows.get(cid), sel.get(cid), reg, meta, ci, profiles, advisors)
        p = out / (cid + ".json")
        p.write_text(json.dumps(res, default=str), encoding="utf-8")
        index.append({"client": cid, "verdict": res["decision"]["verdict"], "status_kind": res["decision"]["status_kind"], "winner": res["decision"]["winner"], "grade": res["decision"]["grade"],
                      "advisor_pis": res["candidates"].get("advisor_pi_count", 0), "file": p.name, "bytes": p.stat().st_size, "seeds": [s["arm"] for s in res["seeds"]]})
    (out / "INDEX.json").write_text(json.dumps({"schema": SCHEMA + "_index", "schema_version": SCHEMA_VERSION, "clients": index}, indent=1), encoding="utf-8")
    print("%d clients written to %s (%.0f MB)" % (len(index), out, sum(x["bytes"] for x in index) / 1e6))


if __name__ == "__main__":
    main()

"""ACCEPTANCE CHECKS of the merge campaign (D-032): per-client verdicts over the rows of the arms, and the statement the numbers support.

    python pipeline/merge_check.py --arms A=reports/rounds/<a>/rows.jsonl B=<b rows> C=<c rows> [--out reports/MERGE_CHECK.json] [--md reports/MERGE_CHECK.md]

Arms: A = M4 tax, no feedback (the pipeline as it was);  B = transition-engine switch-year tax;  C = B + the exact-cost feedback round.
Per client and arm a FAILURE is any of:
  timecap    D-037: the worker stopped the client at its per-client time cap (no answer; a failure of its own kind)
  crash      the row is not ok, or has an error other than a stated refusal (D-011: 'no instrument is buyable' is a stated refusal, listed apart, not a failure)
  risk       the best PI is neither risk-rule feasible nor covered by a stated relaxation (choice.fallback or row.limit_relaxed) and is not 'keep the CI'
  verify     the transition engine does not call the best PI trusted, or one of its plan checks is false
  noworse    (arm C) the feedback round lowered the best advantage (row.feedback.no_worse is false, or choice below choice_round0)
  feedback   (arm C) the feedback round raised an error (it falls back to round 0; the row says so; counted as a failure to FIND bugs, the client is still answered)
Reported, never failed: advantage by arm, the optimiser's own Day-0 tax of the best PI against the transition engine's priced tax (the point of the merge: the gap should shrink from A to B), timing.
The sizing line is the rule of three: n clients with 0 failures -> failure rate below 3/n at 95% confidence."""
from __future__ import annotations

import argparse
import json
import statistics
from pathlib import Path

import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scoring import KEEP_LABEL as KEEP  # noqa: E402                         the one label the pipeline uses for 'keep the CI'

REFUSAL = "no instrument is buyable"
EXPECTED_MODEL = {"A": "DefaultTaxModel", "C": "TransitionTaxModel"}


def load(path: Path) -> dict:
    rows = {}
    for ln in Path(path).read_text(encoding="utf-8").splitlines():
        try:
            r = json.loads(ln)
        except json.JSONDecodeError:
            continue
        if r.get("kind") == "client":
            rows[r["client"]] = r
    return rows


def split_campaign(paths, expect=None):
    """rows of a Param campaign (ids 'CL001__A' / 'CL001__C'; any number of rows_*.jsonl files) -> {'A': {base: row}, 'C': {...}, 'B': {...}} and the ids that never produced a row.
    B is NOT run: it is round 0 of the C row (same code path before the feedback step); its `choice` is the C row's `choice_round0`."""
    arms = {"A": {}, "C": {}}
    for pth in paths:
        for cid, r in load(Path(pth)).items():
            base, _, arm = cid.rpartition("__")
            if arm in arms:
                r["base"] = base
                arms[arm][base] = r
    arms["B"] = {b: dict(r, choice=r["choice_round0"]) for b, r in arms["C"].items() if r.get("choice_round0")}
    missing = []
    if expect:
        want = [c["id"] for c in json.load(open(expect, encoding="utf-8"))]
        have = {(a, b) for a in ("A", "C") for b in arms[a]}
        missing = [i for i in want if (i.rpartition("__")[2], i.rpartition("__")[0]) not in have]
    return arms, missing


def best_entry(r: dict):
    b = (r.get("choice") or {}).get("best")
    return next((p for p in r.get("pis") or [] if p.get("label") == b), None)


def judge(r: dict, arm_feedback: bool, arm: str = "") -> dict:
    """arm 'B' is derived (round 0 of a C row): only the choice is B's, so the plan checks and the model are not judged for it"""
    fails, notes = [], []
    errs = [e for e in r.get("errors") or []]
    refusal = bool(r.get("unoptimisable")) or bool(r.get("no_alternative")) or any(REFUSAL in e for e in errs)
    if refusal:
        return {"refusal": True, "fails": [], "notes": ["stated refusal: no instrument passes the client's own gates (D-011)"]}
    pis = r.get("pis") or []
    if (not r.get("ok") and r.get("ci_feasible") is False and pis and all(p_.get("status") == "infeasible" for p_ in pis)
            and "no PI could be priced" in str((r.get("choice") or {}).get("fallback") or "")):
        # the CI breaks the client's own loss limit AND the transition engine finds nothing movable (every PI infeasible): no answer exists; listed apart, to be triaged by hand
        return {"refusal": True, "fails": [], "notes": ["stated limit: the CI fails the risk limit and nothing in it can be moved (every PI infeasible): no answer exists (listed apart, triage by hand)"]}
    if r.get("time_cap"):                                                      # D-037: the worker stopped the client at its time cap: no answer, counted as a failure of its own kind (never hidden, never a pass)
        return {"refusal": False, "fails": ["timecap: " + "; ".join(errs)[:120]], "notes": notes}
    other = [e for e in errs if not e.startswith("feedback:")]
    if not r.get("ok") or other:
        fails.append("crash: " + ("; ".join(other)[:160] if other else "row not ok"))
        return {"refusal": False, "fails": fails, "notes": notes}
    ch = r.get("choice") or {}
    best = ch.get("best")
    e = best_entry(r)
    if arm in EXPECTED_MODEL and r.get("tax_model_used") and r["tax_model_used"] != EXPECTED_MODEL[arm]:
        fails.append(f"model: arm {arm} ran {r['tax_model_used']}, expected {EXPECTED_MODEL[arm]}")
    if arm == "B":
        return {"refusal": False, "fails": fails, "notes": ["B: advantage only"]}
    if best and best != KEEP:
        stated = bool(ch.get("fallback")) or bool(r.get("limit_relaxed"))
        if not (e and e.get("feasible")) and not stated:
            fails.append("risk: best PI infeasible without a stated relaxation")
        if e and not (e.get("trusted") and e.get("status") == "ok"):
            fails.append(f"verify: best PI status {e.get('status')} trusted {e.get('trusted')}")
        saved = r.get("best_plan") or {}
        bp = saved.get("checks") or {}
        bad = [k for k, v in bp.items() if isinstance(v, bool) and not v]
        in_plan_priced = "in_plan_priced" in ((e or {}).get("warnings") or [])
        if not bp:
            if in_plan_priced:
                notes.append("no lot-level plan checks: every trade is inside a plan account (status ok, trusted)")        # the transition engine returns no lot plan for in-plan-only moves
            else:
                fails.append("verify: no plan checks returned for the best PI")
        elif bad:
            fails.append("verify: plan checks false: " + ",".join(bad))
        #: the trades inside workplace plans are saved with their own checks (one set per plan account)
        inside = saved.get("in_plan") or {}
        bad_inside = sorted(f"{aid}:{k}" for aid, c in (inside.get("checks") or {}).items() for k, v in c.items() if not v)
        if bad_inside:
            fails.append("verify: in-plan checks false: " + ",".join(bad_inside))
        if in_plan_priced and saved:
            if "in_plan" not in saved:
                notes.append("row saved before V16: the trades inside workplace plans are not in it")
            elif not inside.get("accounts") or not inside.get("checks"):
                fails.append("verify: trades inside a workplace plan were priced but best_plan does not hold them with their checks")
    if arm_feedback:
        fb = r.get("feedback") or {}
        if fb.get("error"):
            fails.append("feedback: " + fb["error"][:140])
        r0 = (r.get("choice_round0") or {}).get("best_advantage")
        a = ch.get("best_advantage")
        if fb.get("no_worse") is False or (r0 is not None and a is not None and a < r0 - 1e-6):
            fails.append(f"noworse: advantage {a} below round-0 {r0}")
    return {"refusal": False, "fails": fails, "notes": notes}


def day0_gap(r: dict):
    """(optimiser's own Day-0 tax of the best PI, the transition engine's priced tax) or None"""
    e = best_entry(r)
    if not e or e.get("tax_total") is None or e.get("opt_tax") is None:
        return None
    return float(e["opt_tax"]), float(e["tax_total"])


def summarise(rows: dict, feedback: bool, arm: str = "") -> dict:
    out = {"n": len(rows), "refusals": [], "failures": {}, "advantage": {}, "gap": [], "seconds": []}
    for cid, r in sorted(rows.items()):
        j = judge(r, feedback, arm)
        if j["refusal"]:
            out["refusals"].append(cid)
        elif j["fails"]:
            out["failures"][cid] = j["fails"]
        ch = r.get("choice") or {}
        out["advantage"][cid] = ch.get("best_advantage")
        g = day0_gap(r)
        if g and max(abs(g[0]), abs(g[1])) > 100:
            out["gap"].append((cid, g[0], g[1]))
        if (r.get("stages") or {}).get("total_s") is not None:
            out["seconds"].append(float(r["stages"]["total_s"]))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--arms", nargs="+", default=[])
    ap.add_argument("--campaign", nargs="+", default=[], help="rows_*.jsonl files of one Param campaign (arms A and C in one list; B is round 0 of C)")
    ap.add_argument("--expect", default="", help="the campaign's clients/list.json: every id in it must have produced a row")
    ap.add_argument("--out", default="reports/MERGE_CHECK.json")
    ap.add_argument("--md", default="reports/MERGE_CHECK.md")
    a = ap.parse_args()
    arms, missing = {}, []
    if a.campaign:
        arms, missing = split_campaign(a.campaign, a.expect or None)
    for spec in a.arms:
        k, p = spec.split("=", 1)
        arms[k] = load(Path(p))
    res = {k: summarise(v, feedback=(k == "C"), arm=k) for k, v in arms.items()}
    if missing:
        for i in missing:
            arm = i.rpartition("__")[2]
            if arm in res:
                res[arm]["failures"][i.rpartition("__")[0]] = ["missing: no result row (time budget, worker death or never started)"]
    cmp = {}
    ids = set.intersection(*[set(v) for v in arms.values()]) if arms else set()
    for x, y in (("A", "B"), ("B", "C"), ("A", "C")):
        if x in arms and y in arms:
            d = []
            for cid in sorted(ids):
                ax, ay = res[x]["advantage"].get(cid), res[y]["advantage"].get(cid)
                if ax is not None and ay is not None:
                    d.append(ay - ax)
            if d:
                cmp[f"{y}-{x}"] = {"n": len(d), "mean": statistics.fmean(d), "median": statistics.median(d), "better": sum(1 for v in d if v > 1e-6), "worse": sum(1 for v in d if v < -1e-6),
                                   "same": sum(1 for v in d if abs(v) <= 1e-6), "worst": min(d), "best": max(d)}
    if "A" in arms and "C" in arms:                                      # D-038: the better of the two exact-priced answers per client ("best of both tax models")
        d_u, pick_c, pick_a, d_c = [], 0, 0, []
        for cid in sorted(ids):
            aa, ca = res["A"]["advantage"].get(cid), res["C"]["advantage"].get(cid)
            if aa is None or ca is None:
                continue
            d_u.append(max(aa, ca) - aa)
            d_c.append(ca - aa)
            if ca > aa:
                pick_c += 1
            elif aa > ca:
                pick_a += 1
        if d_u:
            cmp["U-A (best of A and C)"] = {"n": len(d_u), "mean": statistics.fmean(d_u), "median": statistics.median(d_u), "better": sum(1 for v in d_u if v > 1e-6), "worse": 0,
                                           "same": sum(1 for v in d_u if v <= 1e-6), "worst": min(d_u), "best": max(d_u), "picked_C": pick_c, "picked_A": pick_a, "sum": sum(d_u), "sum_C_minus_A": sum(d_c)}
    lines = ["# Merge campaign: acceptance checks", "", f"- ids expected but without a result row: {len(missing)}" if a.expect else "- (no expected-id list given)", ""]
    for k, s in res.items():
        n_ok = s["n"] - len(s["refusals"])
        nf = len(s["failures"])
        gaps = [abs(o - t) / max(abs(t), 1.0) for _, o, t in s["gap"]]
        lines += [f"## Arm {k}", f"- clients {s['n']}; stated refusals {len(s['refusals'])} ({', '.join(s['refusals'][:12])}); answered {n_ok}; failures {nf}",
                  f"- seconds per client: median {statistics.median(s['seconds']):.0f}, max {max(s['seconds']):.0f}" if s["seconds"] else "- no timing",
                  (f"- optimiser's own Day-0 tax vs the priced tax of the best PI (clients with either above 100 dollars, n={len(gaps)}): median relative gap {statistics.median(gaps):.3f}, mean {statistics.fmean(gaps):.3f}, "
                   f"over 25%: {sum(1 for g in gaps if g > 0.25)}") if gaps else "- no Day-0 tax gap rows"]
        for cid, f in list(s["failures"].items())[:40]:
            lines.append(f"  - FAIL {cid}: {'; '.join(f)}")
        if n_ok and nf == 0:
            lines.append(f"- rule of three: 0 failures in {n_ok} answered clients: failure rate below {3.0 / n_ok:.4f} at 95% confidence (for clients like these)")
        lines.append("")
    lines.append("## By filing status (the failure rate is read per status: 0 failures in n answered clients of a status -> below 3/n at 95%)")
    for k, rows in arms.items():
        if k == "B":
            continue
        grp = {}
        for cid, r in rows.items():
            fsx = r.get("filing_status") or "unknown"
            j = judge(r, k == "C", k)
            g = grp.setdefault(fsx, [0, 0, 0])             # answered, failures, refusals
            if j["refusal"]:
                g[2] += 1
            else:
                g[0] += 1
                g[1] += 1 if j["fails"] else 0
        for fsx, (n_ans, n_f, n_ref) in sorted(grp.items()):
            rule = f", failure rate below {3.0 / n_ans:.4f} at 95%" if n_ans and n_f == 0 else ""
            lines.append(f"- arm {k} {fsx}: answered {n_ans}, failures {n_f}, stated refusals {n_ref}{rule}")
    lines.append("")
    lines.append("## Income basis (D-034: confirmed by the client, or an upper bound)")
    for k, rows in arms.items():
        if k == "B":
            continue
        comp = sum(1 for r in rows.values() if (r.get("income_basis") or {}).get("complete") is True)
        unc = sum(1 for r in rows.values() if (r.get("income_basis") or {}).get("complete") is False)
        lines.append(f"- arm {k}: complete {comp}, upper bound (something the client did not state) {unc}, not recorded {len(rows) - comp - unc}")
    lines.append("")
    lines.append("## Advantage differences (same clients, the scoring rule's advantage in dollars, H=10)")
    for k, v in cmp.items():
        lines.append(f"- {k}: n {v['n']}, better {v['better']}, same {v['same']}, worse {v['worse']}, median {v['median']:.0f}, mean {v['mean']:.0f}, worst {v['worst']:.0f}, best {v['best']:.0f}")
        if "picked_C" in v:
            lines.append(f"  - picks: merged model (C) wins {v['picked_C']}, old model (A) wins {v['picked_A']}; total dollars gained over A: best-of-both {v['sum']:.0f}, merged model alone {v['sum_C_minus_A']:.0f}")
    Path(a.out).write_text(json.dumps({"arms": {k: {kk: vv for kk, vv in s.items() if kk != "gap"} for k, s in res.items()}, "compare": cmp}, indent=1, default=str), encoding="utf-8")
    Path(a.md).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()

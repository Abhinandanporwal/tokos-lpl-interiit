"""Read the pre-registered first read of the dominance decider (build_cmp13_package.py: arms,, v13s2, v13p200 on the 38 clients) and report exactly what MASTER_ENGINE_2026-11-19/PROTOCOL.md (entry of 23 Nov 2026) lists:
the share of clients by verdict; agreement with 's weighted recommendation and every disagreement with its criteria; how often each criterion reads better / same / worse; the share of verdicts that hold at two
standard errors; the share that are the same across the two seeds and the two path counts; how many switches needed the ladder; how many current portfolios fail G1 (paired form) and how many would have failed at the old
1.25 x and at the strict limit.   python pipeline/cmp13_report.py OUT_DIR [--selection loop/cmp_work3/selection.json] [--json REPORT.json]
No threshold is invented here: it only counts."""
import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

CRIT = ("funded", "curve", "unfunded", "wealth", "legacy", "tax_costs", "maxdd", "cvar5", "growth")


def load(d, cid, arm):
    f = d / ("%s_%s" % (cid, arm)) / "comparison.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


def key(o):
    dm = o["decision"]["decisions"]["dominance"]
    return (dm["verdict"], dm["winner"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out_dir")
    ap.add_argument("--selection", default=str(Path(__file__).resolve().parent.parent / "loop" / "cmp_work3" / "selection.json"))
    ap.add_argument("--json")
    a = ap.parse_args()
    d = Path(a.out_dir)
    sel = json.loads(Path(a.selection).read_text(encoding="utf-8"))
    ids = [s["client"] for s in sel]
    R = {cid: {arm: load(d, cid, arm) for arm in ("v12", "v13", "v13s2", "v13p200")} for cid in ids}
    miss = [(c, arm) for c in ids for arm in R[c] if R[c][arm] is None]
    ok = [c for c in ids if all(R[c][arm] is not None for arm in ("v12", "v13"))]
    rep = {"clients": len(ids), "complete_v12_v13": len(ok), "missing": miss}
    # verdicts
    ver = Counter(R[c]["v13"]["decision"]["decisions"]["dominance"]["verdict"] for c in ok)
    rep["verdicts_v13"] = dict(ver)
    # agreement with  (its own recommendation: switch to a label or keep)
    agree, dis = 0, []
    for c in ok:
        v12 = R[c]["v12"]["decision"]["selected"]
        v13 = R[c]["v13"]["decision"]["decisions"]["dominance"]
        w12 = v12["winner"] if v12["verdict"] == "switch" else "keep"
        w13 = v13["winner"] if v13["verdict"] == "switch" else ("keep" if v13["verdict"] == "keep" else v13["verdict"])
        if w12 == w13:
            agree += 1
        else:
            reasons = []
            for lab, info in v13["per_pi"].items():
                reasons.append((lab, info["class"], [r["crit"] + ":" + r["status"] for r in info["rows"] if r["status"] in ("better", "worse")]))
            dis.append({"client": c, "state": next(s["state"] for s in sel if s["client"] == c), "v12": w12, "v13": w13, "criteria": reasons})
    rep["agree_with_v12"] = agree
    rep["disagreements"] = dis
    # criteria
    crit = {k: Counter() for k in CRIT}
    for c in ok:
        for info in R[c]["v13"]["decision"]["decisions"]["dominance"]["per_pi"].values():
            for r in info["rows"]:
                crit[r["crit"]][r["status"]] += 1
    rep["criteria_better_same_worse"] = {k: dict(v) for k, v in crit.items()}
    rep["robust_at_2k"] = sum(1 for c in ok if R[c]["v13"]["decision"]["decisions"]["dominance"]["robust"])
    # stability
    st = {}
    for arm in ("v13s2", "v13p200"):
        both = [c for c in ok if R[c][arm] is not None]
        st[arm] = {"compared": len(both), "same_verdict_and_winner": sum(1 for c in both if key(R[c]["v13"]) == key(R[c][arm])),
                   "changed": [(c, key(R[c]["v13"]), key(R[c][arm])) for c in both if key(R[c]["v13"]) != key(R[c][arm])]}
    rep["stability"] = st
    rep["switches_with_ladder"] = sum(1 for c in ok if R[c]["v13"]["decision"]["decisions"]["dominance"].get("tie_break"))
    # G1 of the current portfolio: paired/majority form, old 1.25 x, strict
    g = Counter()
    for c in ok:
        o = R[c]["v13"]
        L = o["client"]["loss_limit"]
        ci = o["candidates"][0]
        x = abs(ci["bt"].get("max_drawdown") or 0.0)
        g["ci_fails_g1_majority_form"] += (not ci["gate"]["gates"].get("G1_loss_tolerance", {"pass": True})["pass"])
        g["ci_fails_at_old_1.25x"] += x > 1.25 * L
        g["ci_fails_strict_limit"] += x > L
        for p in o["candidates"][1:]:
            gg = p["gate"]["gates"].get("G1_loss_tolerance")
            g["pi_fails_g1_paired"] += bool(gg) and not gg["pass"]
            g["pis"] += 1
    rep["g1"] = dict(g)
    if a.json:
        Path(a.json).write_text(json.dumps(rep, indent=1, default=str), encoding="utf-8")
    print("clients complete (v12 and v13):", len(ok), "of", len(ids), "| missing arms:", len(miss))
    print("V13 verdicts:", dict(ver))
    print("agree with V12's recommendation:", agree, "of", len(ok))
    for x in dis:
        print("  differs:", x["client"], x["state"], "V12:", x["v12"], "| V13:", x["v13"], "|", x["criteria"])
    print("criteria (better/same/worse over every proposal):")
    for k in CRIT:
        print("  %-10s %s" % (k, dict(crit[k])))
    print("verdict holds at two standard errors:", rep["robust_at_2k"], "of", len(ok))
    for arm, v in st.items():
        print("stability %s: same verdict and winner in %d of %d; changed: %s" % (arm, v["same_verdict_and_winner"], v["compared"], v["changed"]))
    print("switches that needed the ladder:", rep["switches_with_ladder"])
    print("G1:", dict(g))


if __name__ == "__main__":
    main()

"""Read the  read on Param (build_cmp15_package.py: arms  = reference,, v15s2, v15p200 on the 38 clients of cmp_work3) and report what PROTOCOL.md (entry of 24 Nov 2026) lists:
the IDENTITY CHECK (every per_pi row of  equals 's:  may change only gates, verdict, basis, flips, red flag and grade); verdict and basis counts; the red flags; every verdict that differs from  with its reason;
the G1 failures of proposals ( vs); grades; stability across seed and paths; the generated flip sentences of CL002, CL091 and CL013.
python pipeline/cmp15_report.py OUT_DIR [OUT_DIR2...] [--json REPORT.json]    (several directories when the arms ran in several jobs)
No threshold is invented here: it only counts."""
import argparse
import json
from collections import Counter
from pathlib import Path

SELECTION = Path(__file__).resolve().parent.parent / "loop" / "cmp_work3" / "selection.json"


def load(dirs, cid, arm):
    for d in dirs:
        f = d / ("%s_%s" % (cid, arm)) / "comparison.json"
        if f.exists():
            return json.loads(f.read_text(encoding="utf-8"))
    return None


def dom(o):
    return o["decision"]["decisions"]["dominance"]


def g1fails(o):
    return [c["label"] for c in o["candidates"][1:] if (c["gate"]["gates"].get("G1_loss_tolerance") or {}).get("pass") is False]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dirs", nargs="+")
    ap.add_argument("--json")
    a = ap.parse_args()
    dirs = [Path(x) for x in a.dirs]
    ids = [s["client"] for s in json.loads(SELECTION.read_text(encoding="utf-8"))]
    R = {c: {arm: load(dirs, c, arm) for arm in ("v14", "v15", "v15s2", "v15p200")} for c in ids}
    ok = [c for c in ids if R[c]["v14"] and R[c]["v15"]]
    rep = {"clients": len(ids), "complete_v14_v15": len(ok), "missing": [(c, arm) for c in ids for arm in R[c] if R[c][arm] is None]}
    # identity check
    bad = []
    for c in ok:
        a14, a15 = dom(R[c]["v14"])["per_pi"], dom(R[c]["v15"])["per_pi"]
        if json.dumps({k: v["rows"] for k, v in a14.items()}, sort_keys=True) != json.dumps({k: v["rows"] for k, v in a15.items()}, sort_keys=True):
            bad.append(c)
        for lab in ("Current (CI)",):
            pass
    rep["identity_failures"] = bad
    # counts
    basis = Counter()
    for c in ok:
        d = dom(R[c]["v15"])
        basis[d["verdict"] + (":" + d["keep_basis"] if d.get("keep_basis") else "")] += 1
    rep["v15_verdicts"] = dict(basis)
    rep["v14_verdicts"] = dict(Counter(dom(R[c]["v14"])["verdict"] for c in ok))
    rep["grades_v15"] = dict(Counter(R[c]["v15"]["decision"]["confidence"]["grade"] for c in ok))
    flags = Counter()
    for c in ok:
        fl = dom(R[c]["v15"])["limit_flag"]
        flags["ci_exceeds_limit"] += bool(fl["ci_exceeds_limit"])
        flags["every_portfolio_exceeds"] += bool(fl["every_portfolio_exceeds"])
        flags["a_proposal_respects_it"] += bool(fl["ci_exceeds_limit"] and fl["proposals_respecting"])
    rep["red_flags"] = dict(flags)
    diff = []
    for c in ok:
        d14, d15 = dom(R[c]["v14"]), dom(R[c]["v15"])
        k14, k15 = (d14["verdict"], d14["winner"]), (d15["verdict"], d15["winner"])
        if k14 != k15:
            diff.append({"client": c, "v14": k14, "v15": k15, "basis": d15.get("keep_basis"), "flips": [f["sentence"] for f in d15.get("flips", [])]})
    rep["differs_from_v14"] = diff
    rep["g1_failures_proposals"] = {"v14": sum(len(g1fails(R[c]["v14"])) for c in ok), "v15": sum(len(g1fails(R[c]["v15"])) for c in ok),
                                    "cleared_by_v15": [(c, x) for c in ok for x in g1fails(R[c]["v14"]) if x not in g1fails(R[c]["v15"])]}
    st = {}
    for arm in ("v15s2", "v15p200"):
        both = [c for c in ok if R[c][arm]]
        key = lambda o: (dom(o)["verdict"], dom(o)["winner"])      # noqa: E731
        st[arm] = {"compared": len(both), "same": sum(1 for c in both if key(R[c]["v15"]) == key(R[c][arm])),
                   "changed": [(c, key(R[c]["v15"]), key(R[c][arm])) for c in both if key(R[c]["v15"]) != key(R[c][arm])]}
    rep["stability"] = st
    rep["robust_at_2k"] = sum(1 for c in ok if dom(R[c]["v15"])["robust"])
    rep["flip_sentences"] = {c: [f["sentence"] for f in dom(R[c]["v15"]).get("flips", [])] for c in ("CL002", "CL091", "CL013") if c in ok}
    if a.json:
        Path(a.json).write_text(json.dumps(rep, indent=1, default=str), encoding="utf-8")
    print("clients complete (v14 and v15):", len(ok), "of", len(ids), "| missing arms:", len(rep["missing"]))
    print("IDENTITY CHECK (per_pi rows of v15 equal v14):", "PASS" if not bad else "FAIL %s" % bad)
    print("v14 verdicts:", rep["v14_verdicts"])
    print("v15 verdicts:", rep["v15_verdicts"])
    print("v15 grades:", rep["grades_v15"], "| holds at two standard errors:", rep["robust_at_2k"], "of", len(ok))
    print("red flags:", rep["red_flags"])
    print("G1 failures of proposals: v14", rep["g1_failures_proposals"]["v14"], "-> v15", rep["g1_failures_proposals"]["v15"], "| cleared:", rep["g1_failures_proposals"]["cleared_by_v15"])
    print("verdicts that differ from v14:", len(diff))
    for x in diff:
        print("  ", x["client"], x["v14"], "->", x["v15"], x["basis"])
    for arm, v in st.items():
        print("stability %s: same in %d of %d; changed: %s" % (arm, v["same"], v["compared"], v["changed"]))
    for c, ss in rep["flip_sentences"].items():
        for s in ss:
            print("flip %s: %s" % (c, s))


if __name__ == "__main__":
    main()

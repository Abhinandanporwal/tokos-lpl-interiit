""" (30 Nov 2026): READ the result of the annuity comparison job (pipeline/build_annuity_compare_package.py): for every client record and arm, did the back-test of the CURRENT portfolio run, what did the decider conclude,
how confident, and what changed between arms.
usage: python pipeline/annuity_compare_read.py <out_<job> folder> [--json out.json]
The result of a comparison keeps its decision in decision.selected: `verdict` is 'keep', 'switch' or 'no_suitable_candidate' (no recommendation possible), `winner` is the label of the chosen portfolio
(checked on 200 past results of the loop). Prints, per arm: the back-test status of the current portfolio, the confidence grades, the outcomes; then the clients whose conclusion differs between  and,
and what the income floor did."""
import glob
import json
import os
import sys
from collections import Counter, defaultdict

root = sys.argv[1]
rows = defaultdict(dict)
for f in glob.glob(os.path.join(root, "*", "comparison.json")):
    d = os.path.basename(os.path.dirname(f))
    cid, arm = d.rsplit("_", 1)
    try:
        j = json.load(open(f, encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        rows[cid][arm] = {"error": str(e)[:80]}
        continue
    cands = {c["label"]: c for c in j.get("candidates", [])}
    cur = cands.get("Current (CI)") or {}
    sel = (j.get("decision") or {}).get("selected") or {}
    conf = (j.get("decision") or {}).get("confidence") or {}
    rows[cid][arm] = {"backtest_current": (cur.get("bt") or {}).get("status"), "verdict": sel.get("verdict"), "chosen": sel.get("winner") or "", "grade": conf.get("grade"),
                      "meaning": (conf.get("meaning") or "")[:90], "headline": ((j.get("narrative") or {}).get("headline") or "")[:140], "candidates": sorted(cands),
                      "floor_candidates": [k for k in cands if k.startswith("Income floor")]}
    fl = os.path.join(os.path.dirname(f), "income_floor.json")
    if os.path.exists(fl):
        rows[cid][arm]["floor_report"] = json.load(open(fl, encoding="utf-8"))
arms = sorted({a for r in rows.values() for a in r})
print("clients:", len(rows), "arms:", arms)
for a in arms:
    c1 = Counter(r[a].get("backtest_current") for r in rows.values() if a in r)
    c2 = Counter(r[a].get("grade") for r in rows.values() if a in r)
    c3 = Counter(r[a].get("verdict") for r in rows.values() if a in r)
    print("")
    print("== arm %s" % a)
    print("   back-test of the current portfolio: %s" % dict(c1))
    print("   confidence grade: %s" % dict(c2))
    print("   outcome (keep / switch / no_suitable_candidate = no recommendation possible): %s" % dict(c3))
chg = [c for c, r in rows.items() if "v22" in r and "v24" in r and (r["v22"].get("verdict") != r["v24"].get("verdict") or r["v22"].get("grade") != r["v24"].get("grade") or r["v22"].get("chosen") != r["v24"].get("chosen"))]
print("")
print("clients whose conclusion differs between v22 and v24: %d of %d" % (len(chg), len(rows)))
for c in sorted(chg)[:25]:
    print("  %s: v22 [%s, %s, %s]  ->  v24 [%s, %s, %s]" % (c, rows[c]["v22"].get("verdict"), rows[c]["v22"].get("chosen"), rows[c]["v22"].get("grade"), rows[c]["v24"].get("verdict"), rows[c]["v24"].get("chosen"), rows[c]["v24"].get("grade")))
if "v24floor" in arms:
    built = [c for c, r in rows.items() if r.get("v24floor", {}).get("floor_candidates")]
    won = [c for c in built if rows[c]["v24floor"].get("verdict") == "switch" and (rows[c]["v24floor"].get("chosen") or "").startswith("Income floor")]
    print("")
    print("income floor: built for %d clients, chosen by the decider for %d; no floor for %d" % (len(built), len(won), len(rows) - len(built)))
    why = Counter()
    for c, r in rows.items():
        for nb in (r.get("v24floor", {}).get("floor_report") or {}).get("not_built", []):
            why[nb.get("reason", "")[:70]] += 1
    for k, v in why.most_common(6):
        print("   not built (%d): %s" % (v, k))
if "--json" in sys.argv:
    json.dump(rows, open(sys.argv[sys.argv.index("--json") + 1], "w"), indent=1, default=str)

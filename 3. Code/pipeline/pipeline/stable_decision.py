"""D-043b (28 Nov 2026): the DELIVERED decision is the three-seed agreement.
One comparison call uses one simulation seed (100 paths; the third run uses 200); on the adopted arm of fresh set 2, 23 clients switched on seed 1 but only 16 on all three seeds (7 of 23 did not reproduce). A switch is therefore delivered only if the SAME proposal wins on every seed run
(tools/run_client.py: default seed, --seed 20261121, --seed 20261122); otherwise the delivered answer is KEEP, basis 'not_reproducible'.
    stable_decision(docs)  -> {"verdict", "winner", "basis", "grade" (switches only: HIGH if robust at 2 SE on all seeds, else MEDIUM), "per_seed": [(verdict, winner),...]}      docs = the comparison.json dicts of the seeds
    python pipeline/stable_decision.py <out_dir> [client...]   (reads <client>_v15 / _v15s2 / _v15s3/comparison.json; writes <out_dir>/delivered/<client>.json: THE delivered decision)"""
import json
import sys
from pathlib import Path


def _dom(doc):
    d = doc["decision"]["decisions"]["dominance"]
    return d["verdict"], d.get("winner"), d.get("keep_basis")


def stable_decision(docs):
    per = [_dom(d) for d in docs if d]
    if len(per) != len(docs) or not per:
        return {"verdict": "keep", "winner": None, "basis": "incomplete_seeds", "per_seed": [(v, w) for v, w, _ in per]}
    wins = {w for v, w, _ in per if v == "switch"}
    if all(v == "switch" for v, _, _ in per) and len(wins) == 1:
        grade = "HIGH" if all((d["decision"]["decisions"]["dominance"].get("robust") for d in docs)) else "MEDIUM"      # HIGH only if the switch also holds at two standard errors on every seed (the comparison engine's own grade rule)
        return {"verdict": "switch", "winner": wins.pop(), "basis": "three_seed_agreement", "grade": grade, "per_seed": [(v, w) for v, w, _ in per]}
    if any(v == "switch" for v, _, _ in per):
        return {"verdict": "keep", "winner": None, "basis": "not_reproducible", "per_seed": [(v, w) for v, w, _ in per]}
    return {"verdict": "keep", "winner": None, "basis": per[0][2] or "default", "per_seed": [(v, w) for v, w, _ in per]}


def main(argv):
    d = Path(argv[0]); ids = argv[1:] or sorted({p.parent.name[:-4] for p in d.glob("*_v15/comparison.json")})
    n = {"switch": 0, "not_reproducible": 0}
    for c in ids:
        docs = [json.loads((d / f"{c}_{a}" / "comparison.json").read_text(encoding="utf-8")) if (d / f"{c}_{a}" / "comparison.json").exists() else None for a in ("v15", "v15s2", "v15s3")]
        r = stable_decision(docs)
        (d / "delivered").mkdir(exist_ok=True)
        (d / "delivered" / f"{c}.json").write_text(json.dumps({"client": c, **r}, indent=1, default=str), encoding="utf-8")      # the DELIVERED decision of the client (three-seed rule)
        n["switch"] += r["verdict"] == "switch"; n["not_reproducible"] += r["basis"] == "not_reproducible"
        if r["verdict"] == "switch" or r["basis"] == "not_reproducible":
            print(c, r["verdict"], r["winner"], r["basis"], r.get("grade", ""))
    print(f"{len(ids)} clients: delivered switches {n['switch']}, single-seed switches withheld as not reproducible {n['not_reproducible']}")


if __name__ == "__main__":
    main(sys.argv[1:])

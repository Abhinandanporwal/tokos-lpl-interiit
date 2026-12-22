"""Read comparison outputs for the loop: {client: verdict} and a compact per-client record (aggregates for the lead; the loop's workers never get the holdout's per-client lines).
    python pipeline/loop_read.py OUT_DIR [OUT_DIR2...] --arm  --json VERDICTS.json [--ids CL001,CL002]"""
import argparse
import json
from pathlib import Path


def read(dirs, arm, ids=None):
    res = {}
    for d in dirs:
        for f in sorted(Path(d).glob(f"*_{arm}/comparison.json")):
            cid = f.parent.name[: -(len(arm) + 1)]
            if ids and cid not in ids:
                continue
            o = json.loads(f.read_text(encoding="utf-8"))
            dm = o["decision"]["decisions"]["dominance"]
            res[cid] = {"verdict": dm["verdict"] + (":" + dm["keep_basis"] if dm.get("keep_basis") else ""), "winner": dm.get("winner"), "grade": o["decision"]["confidence"]["grade"],
                        "flag": bool((dm.get("limit_flag") or {}).get("ci_exceeds_limit")), "n_proposals": len(o["candidates"]) - 1}
    return res


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("dirs", nargs="+")
    ap.add_argument("--arm", default="v15")
    ap.add_argument("--ids")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    r = read(a.dirs, a.arm, set(a.ids.split(",")) if a.ids else None)
    if a.json:
        Path(a.json).write_text(json.dumps({c: v["verdict"] for c, v in r.items()}, indent=1), encoding="utf-8")
    from collections import Counter
    print(len(r), "clients;", dict(Counter(v["verdict"] for v in r.values())))
    return r


if __name__ == "__main__":
    main()

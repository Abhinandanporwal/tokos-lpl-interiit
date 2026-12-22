"""S2 of the loop protocol: HONEST KEEPS.  For every client whose verdict is 'keep', is there a proposal that an INDEPENDENT screen would call better at equal risk?

The screen does not use the decider's rules.  It uses the optimiser campaign's own rows (stage A, LPL_STORE_ALL or not): a PI is a 'missed improvement' when it is
  - eligible (trusted exact cost, passes the client's D1 risk rule), AND
  - its 1-year CVaR is at or below the CI's (risk matched), AND
  - its 1-year net return is above the CI's, AND
  - its exact-cost advantage at 10 years is positive and at least SIZE (default 0.5% of the starting value; the protocol's convention for 'material', not tuned).
Output: per client the best such PI and its advantage; the share of keeps with none ('honest keeps').  A missed improvement is NOT proof that the decider is wrong (the back-test and projection may disagree
with the optimiser's 1-year model); it is the list the Critic reads.

    python pipeline/honest_keep_check.py --rows ROWS.jsonl [...] --verdicts VERDICTS.json [--size 0.005] [--json OUT.json]
VERDICTS.json = {client: "keep"|"switch"|...} (from the comparison outputs, see pipeline/loop_read.py).
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from e2e_select import load_rows  # noqa: E402


def missed(row, size):
    out = []
    v0 = float(row["v0"])
    for p in row.get("pis", []):
        if not p.get("eligible") or not p.get("advantage"):
            continue
        adv = p["advantage"].get("10") or max(p["advantage"].values())
        if p["cvar"] <= row["cvar_ci"] + 1e-9 and p["r_net"] > row["r_ci"] + 1e-6 and adv >= size * v0:
            out.append({"label": p["label"], "advantage_10y": round(adv, 2), "share_of_value": round(adv / v0, 4), "r_gain": round(p["r_net"] - row["r_ci"], 5), "cost": p.get("cost")})
    out.sort(key=lambda x: -x["advantage_10y"])
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows", nargs="+", required=True)
    ap.add_argument("--verdicts", required=True)
    ap.add_argument("--size", type=float, default=0.005)
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    rows = load_rows(a.rows)
    verd = json.load(open(a.verdicts, encoding="utf-8"))
    keeps = [c for c, v in verd.items() if str(v).startswith("keep")]
    res = {}
    for c in keeps:
        r = rows.get(c)
        res[c] = None if r is None else missed(r, a.size)
    known = {c: m for c, m in res.items() if m is not None}
    honest = [c for c, m in known.items() if not m]
    rep = {"keeps": len(keeps), "with_row": len(known), "honest": len(honest), "honest_share": round(len(honest) / len(known), 3) if known else None,
           "missed": {c: m[:2] for c, m in known.items() if m}, "no_row": [c for c, m in res.items() if m is None], "size": a.size}
    if a.json:
        Path(a.json).write_text(json.dumps(rep, indent=1), encoding="utf-8")
    print("keeps:", rep["keeps"], "| with an optimiser row:", rep["with_row"], "| honest (no missed improvement):", rep["honest"], "share", rep["honest_share"])
    for c, m in rep["missed"].items():
        print(" ", c, m[0])


if __name__ == "__main__":
    main()

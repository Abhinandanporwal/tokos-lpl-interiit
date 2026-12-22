"""Compare two frozen result folders (tools/freeze.py). Pre-tax fields must match exactly; after-tax changes are summarised.
python tools/diff_frozen.py OLD NEW"""
import json
import sys
from pathlib import Path

PRE = [("full_period", "levels", "gross"), ("full_period", "levels", "net_fees"), ("full_period", "money", "end_value_gross"),
       ("full_period", "money", "end_value_net_fees"), ("rolling",), ("calendar_years",)]


def get(d, path):
    for k in path:
        d = d.get(k) if isinstance(d, dict) else None
    return d


def strip_tax(x):
    if isinstance(x, dict):
        return {k: strip_tax(v) for k, v in x.items() if "after_tax" not in k and "net_tax" not in k and k not in ("tax_paid",)}
    if isinstance(x, list):
        return [strip_tax(v) for v in x]
    return x


def main(a, b):
    bad, moved = 0, []
    for f in sorted(Path(a).glob("*.json")):
        g = Path(b) / f.name
        if not g.exists():
            continue
        x, y = json.loads(f.read_text()), json.loads(g.read_text())
        if x.get("status") != y.get("status"):
            print(f.name, "status", x.get("status"), y.get("status"))
            bad += 1
            continue
        if x.get("status") != "ok":
            continue
        for p in PRE:
            if strip_tax(get(x, p)) != strip_tax(get(y, p)):
                print(f.name, "PRE-TAX DIFFERS at", "/".join(p))
                bad += 1
        ax, ay = get(x, ("full_period", "money", "end_value_after_tax")), get(y, ("full_period", "money", "end_value_after_tax"))
        if ax and ay:
            moved.append((ay / ax - 1, f.name))
    moved.sort()
    print(f"files with pre-tax differences: {bad}")
    if moved:
        print(f"after-tax end value change: min {moved[0][0]:+.4%} ({moved[0][1]}), max {moved[-1][0]:+.4%} ({moved[-1][1]}), "
              f"median {moved[len(moved) // 2][0]:+.4%}, n={len(moved)}")


if __name__ == "__main__":
    main(*sys.argv[1:3])

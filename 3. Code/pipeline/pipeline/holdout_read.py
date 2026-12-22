"""AGGREGATES of a holdout read (lead only; the loop's workers never see per-client lines of the holdout).
    python pipeline/holdout_read.py OUT_DIR [...] --arm  --split loop/holdout_r0/split.json --part validation|sealed|both [--ext-dirs...]
Prints: verdict counts (keep default/proven, switch, no_suitable...), grades, red flags, missing clients; the 9 clients without an optimiser answer count as 'keep (no proposal)'. No per-client line is printed."""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from loop_read import read  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("dirs", nargs="+")
    ap.add_argument("--arm", default="v15")
    ap.add_argument("--split", default="loop/holdout_r0/split.json")
    ap.add_argument("--part", default="validation", choices=["validation", "sealed", "both"])
    a = ap.parse_args(argv)
    sp = json.load(open(a.split, encoding="utf-8"))
    ids = set(sp["validation"] if a.part == "validation" else sp["sealed"] if a.part == "sealed" else sp["validation"] + sp["sealed"])
    r = read(a.dirs, a.arm, ids)
    nopi = len(set(sp["no_pi"]) & ids) if a.part != "both" else len(sp["no_pi"])
    print("part:", a.part, "| clients with a comparison:", len(r), "of", len(ids), "| without an optimiser answer (keep, no proposal):", nopi)
    print("verdicts:", dict(Counter(v["verdict"] for v in r.values())))
    print("grades:", dict(Counter(v["grade"] for v in r.values())), "| red flags (CI above the loss limit):", sum(v["flag"] for v in r.values()))
    print("missing:", len(ids - set(r)))
    return r


if __name__ == "__main__":
    main()

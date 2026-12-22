"""Joins the chunk rows of proj_worker (rows_*.jsonl) per client and computes the paired metrics, the success numbers and the relative gate on ALL paths of the client.

    python pipeline/proj_aggregate.py OUT_DIR_OR_FILES... --out MASTER_ENGINE_2026-11-19/PROJ_HOLD_2250.jsonl"""
from __future__ import annotations

import argparse
import glob
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gates
import pi_metrics as M


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("inputs", nargs="+")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    files = []
    for x in a.inputs:
        files += glob.glob(str(Path(x) / "rows_*.jsonl")) if Path(x).is_dir() else [x]
    by = {}
    bad = {}
    for f in files:
        for line in open(f, encoding="utf-8"):
            try:
                r = json.loads(line)
            except Exception:  # noqa: BLE001
                continue
            if r.get("ok"):
                by.setdefault(r["client"], []).append(r)
            else:
                bad.setdefault(r["client"], []).append(r.get("error"))
    with open(a.out, "w", encoding="utf-8") as g:
        for cid, chunks in sorted(by.items()):
            chunks.sort(key=lambda r: r["chunk"])
            cat = lambda k: [x for ch in chunks for x in ch[k]]
            vc = {"paths": list(range(len(cat("depletion_ci")))), "depletion_age": cat("depletion_ci"), "wealth_T": cat("wealth_ci"), "short": cat("short_ci"), "need": cat("need_ci")}
            vp = {"paths": vc["paths"], "depletion_age": cat("depletion_pi"), "wealth_T": cat("wealth_pi"), "short": cat("short_pi"), "need": cat("need_pi")}
            rec = {"client": cid, "n_paths": len(vc["paths"]), "chunks": len(chunks), "failed_chunks": len(bad.get(cid, [])),
                   "single_ci": M.single(vc, (80, 90)), "single_pi": M.single(vp, (80, 90)), "paired": M.paired(vc, vp, (80, 90)),
                   "gate": gates.relative_longevity_gate(vc["depletion_age"], vp["depletion_age"], gates.gate_ages(chunks[0]))}      #: 80, 90 and the run's own last age
            g.write(json.dumps(rec, default=str) + "\n")
    print(f"{len(by)} clients aggregated; clients with only failed chunks: {sorted(set(bad) - set(by))[:10]}")


if __name__ == "__main__":
    main()

"""python -m optengine <persona.json> <ci.json> <out_dir> [options]"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import __version__
from .data_bundle import DataRootError
from .engine import FINISHERS, prepare_out_folder, run_cli
from .lib.m0_intake import IntakeError

def _default_root() -> Path:
    """The nearest folder above the package that holds the team's TAX_DATA_FINAL package ( data layout)."""
    for p in Path(__file__).resolve().parents:
        if (p / "TAX_DATA_FINAL").is_dir():
            return p
    return Path(__file__).resolve().parents[2]


DEFAULT_ROOT = _default_root()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m optengine", description="optengine " + __version__ + ": persona + CI -> "
                                 "proposed investments per strategy (CI schema 0.1.0). Writes pis/, candidates.csv, run.json.")
    ap.add_argument("persona", nargs="?", help="persona JSON (schema 0.9.0)")
    ap.add_argument("ci", nargs="?", help="current investment JSON (CI schema 0.1.0)")
    ap.add_argument("out", nargs="?", help="output folder")
    ap.add_argument("--data-root", default=os.environ.get("OPTENGINE_DATA_ROOT", str(DEFAULT_ROOT)),
                    help="folder holding ASSET_DATA_FINAL, COSTS_FINAL, TAX_DATA_FINAL, PERSONAS_FINAL, CI_FINAL "
                         "(default: $OPTENGINE_DATA_ROOT, else the nearest folder above the package holding TAX_DATA_FINAL)")
    ap.add_argument("--strategies", default=None, help="comma-separated names (default: run_all = every strategy + the CI)")
    ap.add_argument("--finisher", default="relax_round", choices=[str(f) for f in FINISHERS],
                    type=lambda s: "None" if s.lower() == "none" else s,
                    help="finisher for every book (default relax_round; 'none' = no finisher)")
    ap.add_argument("--config", default=None, help="JSON file of dotted overrides, e.g. {\"strategies.a3_hrp.on\": false}")
    ap.add_argument("--overwrite", action="store_true",
                    help="allowed to reuse a non-empty output folder: removes only the engine's own files (run.json, "
                         "candidates*.csv, assumptions_log.json, synthetic_used.json, sources_log.csv, pis/*.json), nothing else")
    ap.add_argument("--reproducible", action="store_true", help="omit the `created` timestamp from run.json")
    ap.add_argument("--list", action="store_true", help="list the strategies and exit")
    a = ap.parse_args(argv)
    if a.list:
        from .strategies import list_strategies
        for s in list_strategies():
            print(f"{s['name']:<24} {s['kind'] or '-':<10} {'built' if s['built'] else 'planned':<8} {s['needs'] or ''}")
        return 0
    if not (a.persona and a.ci and a.out):
        ap.error("persona, ci and out are required (or use --list)")
    fin = None if a.finisher == "None" else a.finisher
    try:
        prepare_out_folder(a.out, a.overwrite)
        over = json.loads(Path(a.config).read_text(encoding="utf-8")) if a.config else None
        p = run_cli(a.persona, a.ci, a.out, a.data_root, a.strategies.split(",") if a.strategies else None, fin, over, a.reproducible)
    except (OSError, json.JSONDecodeError, DataRootError, IntakeError) as e:    # bad path / file / input: a message, not a trace
        print(f"error: {type(e).__name__}: {e}", file=sys.stderr)
        return 2
    print(f"wrote {p.name} in {Path(a.out).name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

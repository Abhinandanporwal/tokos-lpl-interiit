"""Test helper: a synthetic household from the team's generator, written to a temporary folder.

The generator and its data folder sit next to this package in the team workspace (`Strategy/generator/V2_3` and the data
root that holds the five FINAL packages); where they are absent (a shipped copy of the engine) `household` skips the
test with a reason, and the tests that use fixtures keep running. Every household is SYNTHETIC.
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

from _harness import skip

ROOT = Path(__file__).resolve().parents[1]
GEN_DIR = ROOT.parent / "generator" / "V2_3"
GEN_DATA_ROOT = ROOT.parents[1] / "generator_data_root"      # flat view of the nested FINAL packages (see its README)
_CACHE: dict = {}


def household(seed: int, **answers) -> tuple[Path, Path]:
    """(persona.json, current_investment.json) for generator seed `seed` (one PI asked; `answers` override its questions)."""
    key = (seed, json.dumps(answers, sort_keys=True))
    if key in _CACHE:
        return _CACHE[key]
    if not (GEN_DIR / "generator_V2_3.py").exists() or not GEN_DATA_ROOT.exists():
        skip("generator V2.3 or its data root is not next to this package")
    if str(GEN_DIR) not in sys.path:
        sys.path.insert(0, str(GEN_DIR))
    import generator_V2_3 as G
    G.set_data_root(GEN_DATA_ROOT)
    if "ref" not in _CACHE:
        _CACHE["ref"] = G.load_reference()
    g = G.generate({"n_pi": 1, "stress": "no", **answers}, seed, _CACHE["ref"])
    d = Path(tempfile.mkdtemp(prefix=f"optengine_gen{seed}_"))
    pid = g["persona"]["persona_id"]
    p, c = d / f"persona_{pid}.json", d / f"current_investment_{pid}.json"
    p.write_text(json.dumps(g["persona"], indent=1, default=str), encoding="utf-8")
    c.write_text(json.dumps(g["ci"], indent=1, default=str), encoding="utf-8")
    _CACHE[key] = (p, c)
    return p, c

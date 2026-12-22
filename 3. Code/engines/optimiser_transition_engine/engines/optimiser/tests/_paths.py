"""Test helper: where the data root and the fixture households are. The data root is the folder holding the five FINAL data
packages (ASSET_DATA_FINAL, COSTS_FINAL, TAX_DATA_FINAL, PERSONAS_FINAL, CI_FINAL): $OPTENGINE_DATA_ROOT, else two folders
above this package (the team workspace layout)."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = Path(os.environ.get("OPTENGINE_DATA_ROOT") or ROOT.parents[1])
FINAL_INPUTS = ROOT / "tests" / "fixtures_final"      # SYNTHETIC households (persona + CI in the FINAL schemas)


def inputs_of(household: str) -> tuple[Path, Path]:
    d = FINAL_INPUTS / household
    return next(d.glob("persona_*.json")), next(d.glob("current_investment_*.json"))

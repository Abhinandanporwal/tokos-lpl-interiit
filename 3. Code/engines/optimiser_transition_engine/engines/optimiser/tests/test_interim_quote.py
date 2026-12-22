""" (1 Dec 2026): the insurer's QUOTED cash surrender value (CI 0.1.2 `account_facts.annuity.interim_surrender_value`) is the exit cost of a held annuity in the optimiser too, as in the transition engine:
  no quote -> the schedule estimate; a quote -> exit cost = 1 - quote / stated value, basis 'quote', bonus recapture and market value adjustment inside it; a quote above the stated value (or zero) is NOT used and says so.
Needs a data root whose CI schema is 0.1.2 (the project data package CI_FINAL carries it once published; tests are skipped otherwise) and the synthetic package for the schedule estimate.
Run: python tests/test_interim_quote.py"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _harness import run_tests, skip  # noqa: E402
from _paths import DATA_ROOT  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures_interim"
HOLD = "H022"
_S: dict = {}


def schema_ok():
    f = DATA_ROOT / "CI_FINAL" / "CI_FINAL" / "schema" / "ci.schema.json"
    if not f.exists():
        return False
    return "0.1.2" in json.loads(f.read_text(encoding="utf-8"))["properties"]["schema_version"].get("enum", [])


def lot(ci):
    if not schema_ok():
        skip("the data root's CI schema is not 0.1.2")
    from optengine import Engine
    persona = json.loads((FIX / "persona_cl052.json").read_text(encoding="utf-8"))
    ctx = Engine(DATA_ROOT).prepare(persona, ci)
    lots = ctx.profile.intake.lots
    return lots[lots.instrument == HOLD].iloc[0]


def base_ci():
    return json.loads((FIX / "ci_fia_t08.json").read_text(encoding="utf-8"))


def with_quote(q):
    ci = base_ci()
    ci["schema_version"] = "0.1.2"
    a = next(x["account_facts"]["annuity"] for x in ci["accounts"] if x["account_facts"].get("annuity"))
    a["interim_surrender_value"], a["interim_value_date"] = q, ci["valuation_date"]
    return ci


def test_without_a_quote_the_schedule_prices_the_exit():
    l = lot(base_ci())
    assert l.exit_basis != "quote" and 0.0 < l.exit_fee_pct < 0.5


def test_a_quote_is_the_whole_exit_cost():
    l = lot(with_quote(130000.0))
    assert l.exit_basis == "quote"
    assert abs(l.exit_fee_pct - (1.0 - 130000.0 / 137676.0)) < 1e-9
    assert "QUOTED" in l.exit_flags and "market value adjustment" not in l.exit_flags.replace("the market value adjustment)", "")


def test_a_quote_above_the_stated_value_is_not_used():
    base = lot(base_ci())
    l = lot(with_quote(150000.0))
    assert l.exit_basis == base.exit_basis and abs(l.exit_fee_pct - base.exit_fee_pct) < 1e-12
    assert "needs_input" in l.exit_flags


def test_the_quote_matches_the_transition_engines_price():
    """both engines see the same exit cost for the same quote: 7,676 on a 137,676 contract with a 130,000 quote"""
    l = lot(with_quote(130000.0))
    assert abs(l.exit_fee_pct * 137676.0 - 7676.0) < 0.01


if __name__ == "__main__":
    run_tests(globals())

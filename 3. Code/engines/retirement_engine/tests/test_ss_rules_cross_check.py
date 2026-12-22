""": the compiled Social Security rules file of the tax engine (state_social_security_rules_2026.json, built by tax_engine/tools/apply_ss_rules.py) and this engine's own lookup (retirement/state_social_security.py)
are two independent implementations of the same reading of the final tax table; they must agree for every state. The transition engine uses a copy of the file, this engine reads the table directly."""
import json
import pathlib
import sys
import unittest
from decimal import Decimal

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from retirement import state_social_security as SSS      # noqa: E402

FILE = ROOT / "tax_engine" / "annual_tax" / "state_tax" / "data" / "state_social_security_rules_2026.json"


class TwoImplementations(unittest.TestCase):
    def test_every_state_agrees(self):
        sys.path.insert(0, str(ROOT / "tax_engine"))
        from annual_tax.engine import AnnualTaxEngine
        records = AnnualTaxEngine().state_rules().rules
        compiled = json.loads(FILE.read_text(encoding="utf-8"))["states"]
        self.assertEqual(sorted(compiled), sorted(records))
        for state, entry in compiled.items():
            with self.subTest(state=state):
                info = SSS.treatment(state, records[state].provisions)
                self.assertEqual(entry["action"], info["action"])
                self.assertEqual(sorted(entry["row_ids"]), sorted(info["row_ids"]))
                if entry["action"] == "subtract_if_agi_at_or_below_limit":
                    self.assertEqual({k: Decimal(v) for k, v in entry["limits"].items()}, info["limits"])
                if entry["action"] == "subtract_if_all_filers_at_or_above_age":
                    self.assertEqual(entry["minimum_age"], info["minimum_age"])

    def test_the_two_copies_of_the_file_lookups_are_the_same_table(self):
        a = (ROOT / "inputs" / "TAX_DATA_FINAL" / "tax" / "ENGINE" / "current_values.csv").read_bytes()
        b = (ROOT / "tax_engine" / "TAX_DATA_FINAL" / "tax" / "ENGINE" / "current_values.csv").read_bytes()
        self.assertEqual(a, b)


if __name__ == "__main__":
    unittest.main()

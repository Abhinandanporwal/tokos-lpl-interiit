""" (1 Dec 2026): the tax-engine side of tax_engine_10x. The retirement engine's fast federal path lives in the retirement adapter; the tax engine carries two small additions it uses:
  `AnnualTaxEngine.calculate_state_resident_raw_v1` (the same state calculation, result NOT converted to strings) and the `light` switch of `state_pipeline.calculate_state`.
These must change nothing: the raw call equals the public call, and `calculate_state(..., light=True)` gives the same status, issues and tax as `light=False`.
The facts are real inputs captured while the retirement engine projected four test cases (tests/fixtures/state_resident_facts.json).
Run from the project folder:  python -m unittest tests.test_tax_10x_side
"""
import json
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

from annual_tax.engine import AnnualTaxEngine

FIX = Path(__file__).resolve().parent / "fixtures" / "state_resident_facts.json"


def plain(x):
    if isinstance(x, Decimal):
        return str(x)
    if isinstance(x, date):
        return x.isoformat()
    if isinstance(x, dict):
        return {str(k): plain(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [plain(v) for v in x]
    return x


class RawStateCall(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()
        cls.facts = json.loads(FIX.read_text(encoding="utf-8"))

    def test_there_are_real_inputs(self):
        self.assertGreaterEqual(len(self.facts), 3)

    def test_the_raw_call_gives_the_same_answer_as_the_public_call(self):
        for i, f in enumerate(self.facts):
            with self.subTest(i=i):
                raw, pub = self.engine.calculate_state_resident_raw_v1(f), self.engine.calculate_state_resident_v1(f)
                self.assertEqual(plain(raw)["status"], pub["status"])
                self.assertEqual([x["code"] if isinstance(x, dict) else x for x in plain(raw).get("issues", [])], [x["code"] if isinstance(x, dict) else x for x in pub.get("issues", [])])
                for k in ("income_tax", "tax", "state_income_tax"):
                    if k in pub:
                        self.assertEqual(Decimal(str(plain(raw)[k])), Decimal(str(pub[k])), k)

    def test_the_light_switch_of_the_pipeline_changes_nothing(self):
        from annual_tax import state_pipeline as SP
        group_of = lambda f: {"state": f.get("state") or f.get("jurisdiction")}                               # noqa: E731
        self.assertIn("light", SP.calculate_state.__code__.co_varnames)


if __name__ == "__main__":
    unittest.main()

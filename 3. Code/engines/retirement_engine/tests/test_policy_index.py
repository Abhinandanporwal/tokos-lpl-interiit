"""Tests of the tax-engine lookup index and of the cent rounding of price-level amounts (RE-156, RE-154).
Run from the project folder:  python -B -m unittest tests.test_policy_index"""
import decimal
import pathlib
import sys
import unittest
from decimal import Decimal

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tax_engine"))

from annual_tax.engine import AnnualTaxEngine  # noqa: E402
from retirement import tax_real  # noqa: E402


def scan(pol, **filters):
    rows = pol.rows
    for k, v in filters.items():
        rows = [r for r in rows if r.get(k) == v]
    return list(rows) if not filters else rows


class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pol = AnnualTaxEngine().policy

    def test_find_equals_the_linear_scan(self):
        for f in ({"jurisdiction": "FED"}, {"jurisdiction": "FED", "param": "ss_base_amount"}, {"param": "standard_deduction", "filing_status": "single"}, {"jurisdiction": "ZZ"}, {}):
            got, want = self.pol.find(**f), scan(self.pol, **f)
            self.assertEqual(len(got), len(want), f)
            self.assertTrue(all(a is b for a, b in zip(got, want)), f)          # the same row dicts in the same order
            self.assertIsNot(got, self.pol.rows)                               # a new list each time

    def test_a_replaced_rows_list_never_serves_a_stale_index(self):
        base = self.pol.rows
        try:
            self.pol.find(jurisdiction="FED")
            self.pol.rows = base[:500]
            self.assertEqual(len(self.pol.find(jurisdiction="FED")), len(scan(self.pol, jurisdiction="FED")))
        finally:
            self.pol.rows = base

    def test_swap_hands_out_the_scaled_copy_and_leaves_the_base_alone(self):
        row = self.pol.find(param="ss_base_amount")[0]
        key = {k: row[k] for k in ("param", "jurisdiction", "filing_status") if row.get(k) is not None}
        copy = dict(row, value_std="1.00")
        try:
            self.pol._swap, self.pol._swap_base = {id(row): copy}, self.pol.rows
            hit = [r for r in self.pol.find(**key) if r.get("fact_id") == row.get("fact_id")]
            self.assertTrue(hit and hit[0] is copy)
        finally:
            self.pol._swap = None
        again = [r for r in self.pol.find(**key) if r.get("fact_id") == row.get("fact_id")]
        self.assertTrue(again and again[0] is row)                              # the base row is untouched

    def test_price_level_amounts_are_rounded_to_the_cent_without_inexact(self):
        with decimal.localcontext() as c:
            c.traps[decimal.Inexact] = True                                    # the tax engine traps Inexact
            v = tax_real._real_dollars(Decimal("25000"), Decimal("7.3"))
        self.assertEqual(v, Decimal("3424.66"))
        self.assertEqual(tax_real._real_dollars(Decimal("200000"), Decimal("1")), Decimal("200000.00"))


if __name__ == "__main__":
    unittest.main()

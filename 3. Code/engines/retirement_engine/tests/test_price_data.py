"""Price model layer 1: the pure functions, checked by hand arithmetic (no asset data needed)."""
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from retirement import price_data as pd  # noqa: E402


class PriceData(unittest.TestCase):
    def test_prev_month(self):
        self.assertEqual(pd.prev_month("2017-01"), "2016-12")
        self.assertEqual(pd.prev_month("2017-03"), "2017-02")

    def test_month_end_is_last_date_of_month(self):
        self.assertEqual(pd.month_ends({"2017-01-03": 1, "2017-01-31": 2, "2017-02-01": 3}), {"2017-01": 2, "2017-02": 3})

    def test_total_return_adds_payment_in_its_month(self):
        px = {"2016-12-30": 100.0, "2017-01-31": 104.0, "2017-02-28": 104.0}
        r = pd.monthly_total_returns(px, [("2017-01-15", 1.0)])
        self.assertAlmostEqual(r["2017-01"], 0.05)   # (104 + 1) / 100 - 1
        self.assertAlmostEqual(r["2017-02"], 0.0)
        self.assertNotIn("2016-12", r)                # first month is only a base

    def test_gap_month_is_skipped_not_spanned(self):
        px = {"2016-12-30": 100.0, "2017-03-31": 110.0}
        self.assertEqual(pd.monthly_total_returns(px, []), {})

    def test_real_return_deflates_by_cpi_of_same_month(self):
        cpi = {"2016-12": 100.0, "2017-01": 102.0}
        self.assertAlmostEqual(pd.to_real({"2017-01": 0.0302}, cpi)["2017-01"], 0.01)   # 1.0302 / 1.02 - 1
        self.assertEqual(pd.to_real({"2017-02": 0.01}, cpi), {})                         # no CPI: dropped, not zero-inflation

    def test_payment_amount_total_else_components_else_unknown(self):
        row = dict.fromkeys(("total_per_share",) + pd.COMPONENTS, "")
        self.assertEqual(pd.payment_amount(row), (None, False))
        self.assertEqual(pd.payment_amount(dict(row, income="1.0", other="0.25")), (1.25, True))
        self.assertEqual(pd.payment_amount(dict(row, total_per_share="2.0", income="1.0")), (2.0, False))

    def test_price_source_prefers_market_close_when_near_best(self):
        c = {("nav_usd", "a"): {str(i): 1 for i in range(100)}, ("close_as_published", "b"): {str(i): 1 for i in range(97)}}
        self.assertEqual(pd._pick_price(c), ("close_as_published", "b"))
        c[("close_as_published", "b")] = {str(i): 1 for i in range(50)}
        self.assertEqual(pd._pick_price(c), ("nav_usd", "a"))   # a thin close series loses


if __name__ == "__main__":
    unittest.main()

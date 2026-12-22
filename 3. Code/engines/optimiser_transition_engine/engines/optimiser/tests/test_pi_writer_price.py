""" (3 Dec 2026): _Builder.price returns exactly what the  scan returned (the same rows, the same last close, last date and first date), and raises the same error for an unknown ticker or a ticker with no row on or before the valuation date.
Run from engines/optimiser:  python -B tests/test_pi_writer_price.py"""
import pathlib
import sys
import types
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

try:
    import cvxpy  # noqa: F401
except ImportError:                                  # price does not use the solver: a stand-in lets the module import on a machine without cvxpy
    from unittest import mock
    sys.modules["cvxpy"] = mock.MagicMock()

from optengine.output import pi_writer as PW  # noqa: E402


def v24_price(md, vd, t):
    """the  function, verbatim"""
    p = md.prices
    s = p[(p.product_id == t) & (p.date <= vd)]
    if s.empty:
        raise PW.PIWriteError(f"{t}: no price on or before the valuation date")
    last = s.loc[s.date.idxmax()]
    return float(last.close), str(last.date.date()), str(s.date.min().date())


def make_prices(r):
    rows = []
    for t in ["VTI", "BND", "AAA", "ZZZ", "LATE"]:
        n = r.integers(0, 60)
        dates = pd.to_datetime("2026-01-01") + pd.to_timedelta(r.permutation(200)[:n], unit="D")
        for d in dates:
            rows.append((t, d, float(r.random() * 100)))
    rows.append(("LATE", pd.Timestamp("2026-12-30"), 5.0))
    df = pd.DataFrame(rows, columns=["product_id", "date", "close"])
    return df.sample(frac=1.0, random_state=int(r.integers(0, 1000))).reset_index(drop=True)      # the original row order is arbitrary


class PriceV25(unittest.TestCase):
    def test_price_equals_the_v24_scan_for_every_ticker_and_case(self):
        r = np.random.default_rng(20261203)
        checked = 0
        for case in range(60):
            prices = make_prices(r)
            md = types.SimpleNamespace(prices=prices)
            stub = types.SimpleNamespace(md=md, vd=pd.Timestamp("2026-06-30"))
            for t in ["VTI", "BND", "AAA", "ZZZ", "LATE", "MISSING"]:
                try:
                    want = ("ok", v24_price(md, stub.vd, t))
                except PW.PIWriteError as e:
                    want = ("err", str(e))
                try:
                    got = ("ok", PW._Builder.price(stub, t))
                except PW.PIWriteError as e:
                    got = ("err", str(e))
                self.assertEqual(want, got, (case, t))
                checked += 1
        self.assertEqual(checked, 360)


if __name__ == "__main__":
    unittest.main()

""" (21 Nov 2026, M-068): the back-test's own tax-deferred draws are an `ira` stream for the state's retirement-income exclusion. New file; needs the tax engine  beside it (skipped otherwise)."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from btengine import tax_v2, te  # noqa: E402

BL = te.taxmodel.Baseline
GOT = tax_v2.engine()[0]
try:
    from annual_tax.state_tax import retirement_exclusion  # noqa: F401
    HAVE = GOT is not None
except ImportError:
    HAVE = False


def tax(rx, **kw):
    saved = tax_v2.STATE_RX
    tax_v2.STATE_RX = rx
    try:
        return tax_v2.household_tax(BL(**{k: v for k, v in kw.items() if k not in ("draw", "gain")}), extra_ordinary=kw.get("draw", 0.0) + kw.get("gain", 0.0), extra_nii=kw.get("gain", 0.0))
    finally:
        tax_v2.STATE_RX = saved


@unittest.skipIf(not HAVE, "tax engine V7 not beside the back-test")
class OwnDraws(unittest.TestCase):
    base = dict(fs="single", state="IL", age=70.0, ordinary=40000.0, ss=0.0, n65=1, ages=(70.0,))

    def test_illinois_exempts_the_ira_draw_and_the_off_switch_gives_v5(self):
        on, off = tax("on", draw=20000.0, **self.base), tax("off", draw=20000.0, **self.base)
        self.assertEqual((on["state_status"], off["state_status"]), ("ok", "ok"))
        self.assertAlmostEqual(off["state"] - on["state"], 20000.0 * 0.0495, places=2)
        self.assertAlmostEqual(on["state_retirement_exclusion"], 20000.0, places=2)

    def test_a_non_qualified_annuity_gain_is_not_a_stream(self):
        on, off = tax("on", gain=20000.0, **self.base), tax("off", gain=20000.0, **self.base)
        self.assertEqual(on["state"], off["state"])
        self.assertNotIn("state_retirement_exclusion", on)

    def test_no_draw_no_change(self):
        self.assertEqual(tax("on", **self.base)["state"], tax("off", **self.base)["state"])


if __name__ == "__main__":
    unittest.main()

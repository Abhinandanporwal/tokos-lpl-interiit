""": a household with a member aged 65 or more in CT, NC or NY is no longer refused by the state calculator (tax engine: the income tax has no age-65 allowance, kind none_by_law), so the adapter returns a state tax,
with the age split on or off; HI, LA and RI are still refused (no statement in the data)."""
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from test_state_age65_split import make                    # noqa: E402
from test_state_social_security import facts               # noqa: E402


class NoneByLawAdapter(unittest.TestCase):
    def test_ct_nc_ny_are_computed_whatever_the_split_setting(self):
        for st in ("CT", "NC", "NY"):
            on, off = make("on", st)._compute(facts()), make("off", st)._compute(facts())
            self.assertIsNotNone(on["state_tax"], st)
            self.assertEqual(on["state_tax"], off["state_tax"], st)
            self.assertGreater(on["state_tax"], 0, st)

    def test_hi_la_ri_are_computed_since_m068(self):                       # 21 Nov 2026: LA and RI none_by_law, HI an additional exemption of 1,144 (rows E034355 to E034357)
        for st in ("HI", "LA", "RI"):
            self.assertGreater(make("on", st)._compute(facts())["state_tax"], 0, st)


if __name__ == "__main__":
    unittest.main()

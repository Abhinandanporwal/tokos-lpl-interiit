"""Retirement engine  (23 Nov 2026, round M-072): the pension statement PER STREAM in the projection.  A government pension that the client flags (persona 0.14.0 `covered_by_social_security` false)
is the stream `government_pension:service_without_social_security`; a pension that is covered or not stated stays `government_pension`.  The tax engine  reads the tag.  The adapter is spied on."""
import copy
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import retirement  # noqa: E402
from retirement import tax_real  # noqa: E402
from test_engine import load  # noqa: E402
from test_state_m071_adapter import StatementFromThePersona  # noqa: E402

TAG = "government_pension:service_without_social_security"


def pension(covered, amount, owner="primary", state="MN"):
    d = dict(StatementFromThePersona.PENSION, annual_amount=amount, owner=owner, source_state=state)
    if covered is not None:
        d["covered_by_social_security"] = covered
    return d


class PerStream(unittest.TestCase):
    def streams(self, items, state="MN"):
        seen = []
        orig = tax_real.RealTax.__call__

        def spy(self, f):
            seen.append((int(f["year"]), {k: dict(v) for k, v in (f.get("retirement_streams") or {}).items()}))
            return orig(self, f)

        p, c = load("case_2_working_couple")
        p = copy.deepcopy(p)
        p["household"]["state"] = state
        p["retirement"]["other_income"] = items
        tax_real.RealTax.__call__ = spy
        try:
            r = retirement.project(p, c, {"tax_part": "real", "last_age": 74, "state_social_security": "subtract"}, check_inputs=False)
        finally:
            tax_real.RealTax.__call__ = orig
        self.assertEqual(r["status"], "ok", r.get("problems") or r.get("missing"))
        return seen

    def test_only_the_flagged_pension_is_tagged(self):
        seen = self.streams([pension(False, 12000.0), pension(True, 8000.0, owner="spouse")])
        later = [d for _, d in seen if d.get(TAG) and d.get("government_pension")]
        self.assertTrue(later, "no year held both streams")
        for d in later:
            self.assertEqual(set(d[TAG]), {"primary"})
            self.assertEqual(set(d["government_pension"]), {"spouse"})

    def test_a_pension_that_is_covered_or_not_stated_is_not_tagged(self):
        for covered in (True, None):
            seen = self.streams([pension(covered, 12000.0)])
            self.assertTrue(any(d.get("government_pension") for _, d in seen))
            self.assertFalse(any(TAG in d for _, d in seen), covered)

    def test_the_two_amounts_are_kept_apart_for_one_owner(self):
        seen = self.streams([pension(False, 12000.0), pension(True, 8000.0)])
        d = next(d for _, d in seen if d.get(TAG) and d.get("government_pension"))
        self.assertAlmostEqual(d[TAG]["primary"] / d["government_pension"]["primary"], 12000.0 / 8000.0, places=6)


if __name__ == "__main__":
    unittest.main()

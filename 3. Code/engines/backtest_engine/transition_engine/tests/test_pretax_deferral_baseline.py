"""L-015 (18 Nov 2026): the transition baseline reads a worker's `annual_gross` net of the employee's pre-tax deferral, the same reading as the annual tax engine's modelled persona.
Hand-worked: gross 100,000 with a 10,000 traditional 401(k) deferral and a 2,000 SIMPLE IRA deferral: the taxed wage is 88,000. Limits (final data, 2026, tier 1): 24,500 and 17,000."""
import copy
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, HERE)

import gen  # noqa: E402
from transition.taxmodel import TaxParams, baseline_from_persona  # noqa: E402

TP = TaxParams()


def persona(gross=100000, d401=0, dsim=0, se=False):
    p = copy.deepcopy(gen.PERSONAS[0])
    p["household"]["spouse"] = None
    p["household"]["filing_status"] = "single"
    x = p["household"]["primary"]
    x["earned_income"] = dict(x.get("earned_income") or {}, annual_gross=gross, self_employed=se)
    x["contributions"] = dict(x.get("contributions") or {}, traditional_401k=d401, simple_ira=dsim)
    p["retirement"]["other_income"] = []
    p["unknown_fields"] = [u for u in p.get("unknown_fields", []) if "/contributions/" not in u and "earned_income" not in u]      # the fixture lists them as unknown; here they are stated
    p["household"]["primary"]["social_security"] = dict(x.get("social_security") or {}, annual_benefit_at_claim_age=0)
    return p


class DeferralReading(unittest.TestCase):
    def test_the_limits_come_from_the_separate_file(self):
        self.assertEqual(TP.const[("elective_deferral_limit_401k_403b_457b_tsp", "all")], 24500.0)
        self.assertEqual(TP.const[("simple_401k_elective_deferral_limit", "all")], 17000.0)

    def test_the_taxed_wage_is_gross_less_the_deferral(self):
        b = baseline_from_persona(TP, persona(100000, 10000, 2000))
        self.assertAlmostEqual(b.ordinary, 88000.0, places=2)
        self.assertTrue(any(f.startswith("modelled:annual_gross_is_before_pre_tax_deferrals") for f in b.flags))

    def test_no_deferral_means_no_change(self):
        b = baseline_from_persona(TP, persona(100000))
        self.assertAlmostEqual(b.ordinary, 100000.0, places=2)
        self.assertFalse(any("pre_tax_deferrals" in f for f in b.flags))

    def test_left_as_it_is_and_said_when_the_reading_cannot_be_applied(self):
        for kw, text in ((dict(d401=30000), "above its statutory limit"), (dict(dsim=17500), "above its statutory limit"), (dict(gross=8000, d401=10000), "above its statutory limit or above the pay")):
            b = baseline_from_persona(TP, persona(**dict({"gross": 100000}, **kw)))
            self.assertAlmostEqual(b.ordinary, float(kw.get("gross", 100000)), places=2)
            self.assertTrue(any(text in f for f in b.flags), (kw, b.flags))
        # D-034 (19 Nov 2026): a self-employed person's pay is no longer left as it is: the gross is the PROFIT (upper bound, flagged), self-employment tax is computed and half of it deducted
        b = baseline_from_persona(TP, persona(**dict({"gross": 100000}, d401=10000, se=True)))
        self.assertAlmostEqual(b.ordinary, 100000.0 - 0.5 * 14129.55, places=2)
        self.assertTrue(any(f.startswith("upper_bound:") for f in b.flags), b.flags)

    def test_an_unknown_amount_is_left_alone(self):
        p = persona(100000, 10000)
        p["unknown_fields"] = ["/household/primary/contributions/traditional_401k"]
        self.assertAlmostEqual(baseline_from_persona(TP, p).ordinary, 100000.0, places=2)


if __name__ == "__main__":
    unittest.main()

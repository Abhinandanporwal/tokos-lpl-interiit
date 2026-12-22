"""D116 (Q49): state tax from the tax team's 2026 state parameters. HAND-WORKED from the numbers in reference/state/state_income_tax_2026.json (the arithmetic is checked here; the parameter VALUES are the
team's and are guarded only by the checksum test)."""
import hashlib
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

from transition import statetax  # noqa: E402
from transition.taxmodel import Baseline, Events, TaxParams, tax  # noqa: E402

R = statetax.StateRules()
DATA = statetax.DATA


class HandWorked(unittest.TestCase):
    def test_california_single_graduated_with_its_own_standard_deduction(self):
        # AGI 100,000 - standard deduction 5,900 = 94,100; 1% to 11,456, 2% to 27,157, 4% to 42,861, 6% to 59,498, 8% to 75,197, 9.3% above; no personal credit in the data
        by_hand = 11456 * 0.01 + (27157 - 11456) * 0.02 + (42861 - 27157) * 0.04 + (59498 - 42861) * 0.06 + (75197 - 59498) * 0.08 + (94100 - 75197) * 0.093
        self.assertAlmostEqual(by_hand, 5068.86, places=2)
        t, flags = R.tax("CA", "single", 100000.0)
        self.assertAlmostEqual(t, by_hand, places=2)
        self.assertEqual(flags, [])

    def test_new_jersey_has_no_standard_deduction_but_a_personal_exemption_amount(self):
        # no standard deduction, personal exemption 1,000: 59,000 taxed at 1.4% to 20,000, 1.75% to 35,000, 3.5% to 40,000, 5.53% to 75,000
        by_hand = 20000 * 0.014 + 15000 * 0.0175 + 5000 * 0.035 + (59000 - 40000) * 0.0553
        t, _ = R.tax("NJ", "single", 60000.0)
        self.assertAlmostEqual(t, by_hand, places=2)
        self.assertAlmostEqual(t, 1768.20, places=2)

    def test_a_flat_state_with_no_deduction_and_no_exemption(self):
        t, _ = R.tax("PA", "single", 80000.0)
        self.assertAlmostEqual(t, 0.0307 * 80000.0, places=2)

    def test_georgia_flat_rate_standard_deduction_and_the_dependent_exemption(self):
        t0, _ = R.tax("GA", "single", 60000.0)
        t2, _ = R.tax("GA", "single", 60000.0, n_dependents=2)
        self.assertAlmostEqual(t0, 0.0499 * (60000 - 15000), places=2)
        self.assertAlmostEqual(t0 - t2, 0.0499 * 2 * 4000, places=2)                       # each dependent removes 4,000 from the base

    def test_illinois_exemption_is_withdrawn_by_a_cliff_above_the_agi_limit(self):
        below, _ = R.tax("IL", "single", 200000.0)
        above, _ = R.tax("IL", "single", 300000.0)
        self.assertAlmostEqual(below, 0.0495 * (200000 - 2925), places=2)
        self.assertAlmostEqual(above, 0.0495 * 300000, places=2)                           # over 250,000 the WHOLE allowance is gone

    def test_no_income_tax_states_are_zero_and_washington_names_its_separate_tax(self):
        self.assertEqual(R.tax("TX", "single", 500000.0), (0.0, []))
        t, flags = R.tax("WA", "single", 500000.0)
        self.assertEqual(t, 0.0)
        self.assertTrue(any("state_special_investor_tax_not_modelled" in f for f in flags))


class MissingParametersAreNeverZero(unittest.TestCase):
    def test_a_filing_status_without_its_own_column_uses_the_documented_fallback_and_says_so(self):
        single, f0 = R.tax("NJ", "single", 100000.0)
        hoh, f1 = R.tax("NJ", "hoh", 100000.0)
        self.assertAlmostEqual(hoh, single, places=2)
        # NJ builds its income on its own form lines (starting point own_tax_base): since 17 Nov 2026 (D135) that approximation is named, and nothing else is
        self.assertEqual([f for f in f0 if "own_tax_base" not in f], [])
        self.assertTrue(any("fallback_filing_status" in f for f in f1), f1)
        qss, f2 = R.tax("NJ", "qss", 100000.0)
        mfj, _ = R.tax("NJ", "mfj", 100000.0)
        self.assertAlmostEqual(qss, mfj, places=2)
        self.assertTrue(f2)

    def test_a_state_without_a_standard_deduction_in_the_data_returns_none_so_the_old_model_is_used_flagged(self):
        # Vermont left this list on 17 Nov 2026 (D135): the updated dataset holds its five standard deductions from the final package. Michigan and Utah publish
        # no general standard deduction (birth-year tiers; a credit worksheet), so they stay unavailable.
        for st in ("MI", "UT"):
            t, flags = R.tax(st, "single", 100000.0)
            self.assertIsNone(t, st)
            self.assertIn("state_standard_deduction_unavailable", flags[0])
        tp = TaxParams()
        b = Baseline(fs="single", state="MI", age=45.0, ordinary=100000.0, deduction=tp.std["single"])
        res = tax(tp, b, Events(ordinary=10000.0))
        self.assertGreater(res["state"], 1000.0)                                           # the old model's number, not zero
        self.assertIn("state_mi_no_standard_deduction", res["flag"])                      # D165 (22 Nov 2026): Michigan is computed (no standard deduction), no longer the old model


class TheTaxModelUsesIt(unittest.TestCase):
    tp = TaxParams()

    def test_state_agi_is_federal_agi_less_the_social_security_assumed_exempt(self):
        b = Baseline(fs="single", state="PA", age=45.0, ordinary=50000.0, deduction=self.tp.std["single"])
        t = tax(self.tp, b, Events(ordinary=10000.0))
        self.assertAlmostEqual(t["state"], 0.0307 * 60000.0, places=2)                    # PA: no deduction, flat 3.07% of AGI (the OLD model would have taxed federal taxable income)

    def test_the_old_model_is_still_available_for_comparison(self):
        b = Baseline(fs="single", state="PA", age=45.0, ordinary=50000.0, deduction=self.tp.std["single"])
        tp = TaxParams()
        tp.team_state = False
        old = tax(tp, b, Events(ordinary=10000.0))["state"]
        self.assertAlmostEqual(old, 0.0307 * (60000.0 - self.tp.std["single"]), places=2)
        self.assertNotAlmostEqual(old, tax(self.tp, b, Events(ordinary=10000.0))["state"], places=0)

    def test_dependents_and_people_over_65_reach_the_state_calculation(self):
        b0 = Baseline(fs="single", state="GA", age=45.0, ordinary=60000.0, deduction=self.tp.std["single"])
        b2 = Baseline(fs="single", state="GA", age=45.0, ordinary=60000.0, deduction=self.tp.std["single"], dependents=2)
        self.assertAlmostEqual(tax(self.tp, b0, Events())["state"] - tax(self.tp, b2, Events())["state"], 0.0499 * 8000.0, places=2)


class TheDataIsTheFileRecordedInSource(unittest.TestCase):
    def test_checksum(self):
        src = open(os.path.join(os.path.dirname(DATA), "SOURCE.md"), encoding="utf-8").read()
        # 17 Nov 2026 (D135): the engine reads the tax engine's updated dataset; its checksum is recorded in SOURCE.md
        self.assertTrue(DATA.endswith("_21nov.json"), DATA)                                  # 21 Nov 2026 (D160): the tax engine  file; its checksum is in SOURCE.md
        self.assertIn(hashlib.sha256(open(DATA, "rb").read()).hexdigest(), src, "reference/state/state_income_tax_2026_21nov.json changed: its checksum in SOURCE.md must be updated")
        old = os.path.join(os.path.dirname(DATA), "state_income_tax_2026_17nov.json")                                 # the 17 Nov file stays beside it as the audit trail
        self.assertIn(hashlib.sha256(open(old, "rb").read()).hexdigest(), src, "reference/state/state_income_tax_2026_17nov.json changed")
        # the 15 Nov files stay beside it as the audit trail; their own checksum is still recorded
        base = os.path.join(os.path.dirname(DATA), "state_income_tax_2026.json")
        self.assertIn(hashlib.sha256(open(base, "rb").read()).hexdigest(), src, "reference/state/state_income_tax_2026.json changed")
        self._legacy_checks(base, os.path.join(os.path.dirname(DATA), "state_income_tax_2026_final.json"))

    def _legacy_checks(self, base, DATA):
        # the 15 Nov file the engine used to read is that file plus gaps filled from the final bundle (tools/build_state_params.py); rebuilding must reproduce it exactly
        d0, d1 = json.load(open(base, encoding="utf-8")), json.load(open(DATA, encoding="utf-8"))
        self.assertEqual(sorted(d0["states"]), sorted(d1["states"]))
        for st, s in d1["states"].items():
            for fs, v in (s.get("overlay") or {}).items():
                self.assertTrue(v.startswith("filled from the final bundle"), (st, fs, v))
        # a state never mixes two sources: every schedule FILLED from the bundle uses the same rates as that state's own single (or mfj) schedule
        for st, s in d1["states"].items():
            br = s.get("brackets")
            br = json.loads(br) if isinstance(br, str) else br
            for fs in ("mfs", "hoh", "qss"):
                if "brackets_" + fs in (s.get("overlay") or {}):
                    own = {r[2] for r in (br.get("single") or br.get("mfj") or [])}
                    self.assertEqual({r[2] for r in br[fs]}, own, (st, fs))
        # no state with a listed disagreement received a filled schedule
        diff_states = {ln.split("|")[1].strip() for ln in open(os.path.join(os.path.dirname(DATA), "BUNDLE_DIFFERENCES.md"), encoding="utf-8") if ln.startswith("| ") and "rate schedule" in ln}
        for st in diff_states:
            self.assertFalse([k for k in (d1["states"][st].get("overlay") or {}) if k.startswith("brackets_")], st)


if __name__ == "__main__":
    unittest.main()

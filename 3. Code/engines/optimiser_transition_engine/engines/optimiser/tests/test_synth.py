""" (30 Nov 2026): the optimiser's annuity exit defaults and horizon from the SYNTHETIC annuity package (the lead's decision of 29 Nov 2026).
Needs LPL_ANNUITY_SYNTH_PKG (the SYNTHETIC_ANNUITY_LONGEVITY folder) and LPL_ANNUITY_SYNTH_DATA_ROOT (a data root with ASSET_DATA_FINAL) and the package's generated test CIs
in LPL_ANNUITY_SYNTH_TEST_CIS (a folder written by `python -m annuity_synth test-cis`); skipped otherwise. Run:  python -m unittest tests.test_synth"""
import json
import os
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

PKG, ROOT, CIS = (os.environ.get(k) for k in ("LPL_ANNUITY_SYNTH_PKG", "LPL_ANNUITY_SYNTH_DATA_ROOT", "LPL_ANNUITY_SYNTH_TEST_CIS"))
HAVE = bool(PKG and ROOT and CIS and (Path(CIS) / "CL018-v1-T02.json").exists())


@unittest.skipUnless(HAVE, "synthetic annuity package or its generated test CIs not configured")
class SynthV13(unittest.TestCase):
    def setUp(self):
        from optengine.lib import synth_link
        synth_link.reset()

    def frames(self, case):
        from optengine.lib.m0_intake import _frames
        ci = json.loads((Path(CIS) / ("CL018-v1-%s.json" % case)).read_text(encoding="utf-8"))
        lots, accts, ann = _frames(ci, None)
        return ci, lots, ann

    def defaults(self, case, synth_on):
        from optengine.lib.m0_intake import annuity_exit_defaults
        ci, lots, ann = self.frames(case)
        lots = lots.copy()
        annuity_exit_defaults(lots, ann, ci["valuation_date"], [0.07] * 10, persona=None, cfg={"annuity_synth": synth_on})
        return lots[lots.is_annuity.astype(bool)]

    def test_variable_annuity_with_exit_kind_none_gets_its_type_default_labelled(self):
        on = self.defaults("T02", True)
        off = self.defaults("T02", False)
        self.assertFalse(on.empty)
        self.assertTrue(any("SYNTHETIC_ANNUITY_LONGEVITY" in str(f) for f in on.exit_flags), list(on.exit_flags))
        self.assertFalse(any("SYNTHETIC_ANNUITY_LONGEVITY" in str(f) for f in off.exit_flags))
        # variable default: 7/7/6/5/4/3/2% by contract year; the fixed-MVA per-year default used for every type before is not lower in year 3
        self.assertLessEqual(float(on.exit_fee_pct.iloc[0]), float(off.exit_fee_pct.iloc[0]) + 1e-9)

    def test_bonus_recapture_is_counted_for_a_fixed_indexed_contract_with_a_bonus(self):
        # T08 is locked in the optimiser (indexed return not modelled), but its exit price is still computed
        on = self.defaults("T08", True)
        off = self.defaults("T08", False)
        if on.empty:
            self.skipTest("T08 not surrenderable in this client")
        self.assertGreaterEqual(float(on.exit_fee_pct.iloc[0]), float(off.exit_fee_pct.iloc[0]) - 1e-9)
        self.assertTrue(any("bonus recapture COUNTED" in str(f) for f in on.exit_flags), list(on.exit_flags))

    def test_off_equals_v11(self):
        off = self.defaults("T02", False)
        self.assertFalse(any("SYNTHETIC_ANNUITY_LONGEVITY" in str(f) for f in off.exit_flags))

    def test_horizon_comes_from_the_mortality_rule(self):
        from optengine.lib import horizon_rule as hr, synth_link
        per = json.loads((Path(ROOT) / "client_sets" / "CLIENTS_100_2026-11-16" / "all_personas.json").read_text(encoding="utf-8"))
        per = per if isinstance(per, list) else list(per.values())
        p = per[0].get("persona", per[0])
        H = hr.horizon(synth_link.synth(), p)
        self.assertTrue(90 <= H <= 105, H)
        ck = hr.checkpoints(H)
        self.assertEqual(ck[:4], [60, 70, 80, 90])
        self.assertEqual(100 in ck, H < 100)                    # 100 only when H < 100
        self.assertEqual(max(ck), max(H, 100) if H < 100 else H)
        self.assertEqual(hr.gate_ages(H), [80, 90, max(100, H)])

    def test_report_marks_ages_already_passed_not_applicable(self):
        from optengine.lib import horizon_rule as hr
        r = hr.report(75, 102)
        self.assertEqual(r["not_applicable"], [60, 70])
        self.assertEqual(r["applicable"], [80, 90, 102])
        self.assertEqual(r["last_age"], 102)
        self.assertEqual(hr.report(50, 93)["ages"], [60, 70, 80, 90, 93, 100])


if __name__ == "__main__":
    unittest.main()

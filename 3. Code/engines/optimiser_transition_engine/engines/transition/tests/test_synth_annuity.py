""" (29 Nov 2026): annuity exit terms from the SYNTHETIC annuity package (T1 type default, T2 bonus recapture, T3 value given up, T4 market value adjustment).
Needs the package: set LPL_ANNUITY_SYNTH_PKG (the SYNTHETIC_ANNUITY_LONGEVITY folder) and LPL_ANNUITY_SYNTH_DATA_ROOT (the data root with ASSET_DATA_FINAL); skipped otherwise.
Without the package the engine is  (the 510 older tests prove it)."""
import copy
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, HERE)

import gen  # noqa: E402
from test_moves import TABLES, persona_tx, taxable_acct  # noqa: E402
from transition import synth_link  # noqa: E402
from transition.engine import cost, prepare  # noqa: E402

PI = {"weights": {"AGG": 0.5, "VTI": 0.5}}
HAVE = bool(gen.SYNTH_ENV.get("LPL_ANNUITY_SYNTH_PKG") and gen.SYNTH_ENV.get("LPL_ANNUITY_SYNTH_DATA_ROOT"))          # gen.py took the variables out of the environment for the legacy tests


def ann_case(exit_terms=None, facts=None, ptype="variable_annuity", issue="2023-06-01", value=100000.0):
    p = persona_tx(earned=100000.0)
    an = gen.hand_annuity_account("AN1", value, issue, inv=70000.0)
    h = an["holdings"][0]
    h["product_type"] = ptype
    if exit_terms is not None:
        h["exit_terms"] = exit_terms
    fa = an["account_facts"]["annuity"]
    fa.update(facts or {})
    return p, gen.assemble_ci(p, [taxable_acct("A1", 100000.0), an])


@unittest.skipUnless(HAVE, "synthetic annuity package not configured")
class SynthAnnuityV12(unittest.TestCase):
    def setUp(self):
        os.environ.update(gen.SYNTH_ENV)
        synth_link.reset()

    def tearDown(self):
        for k in gen.SYNTH_ENV:
            os.environ.pop(k, None)
        synth_link.reset()

    def sur(self, p, ci):
        prep = prepare(ci, p, [], tables=TABLES)
        return cost(prep, PI, bands=False, annuity="surrender_all")

    def test_package_loads(self):
        self.assertTrue(synth_link.available(), synth_link.last_error())

    def test_t1_variable_annuity_with_exit_kind_none_gets_the_variable_default_not_the_fixed_mva_default(self):
        p, ci = ann_case(exit_terms={"kind": "none", "applies_to": "both", "anchor_date": "2023-06-01", "end_date": None, "schedule": [], "free_withdrawal_pct": 0.10, "market_value_adjustment": False},
                         facts={"annuity_type": "variable"})
        r = self.sur(p, ci)
        self.assertEqual(r["status"], "ok", r.get("infeasible_reason"))
        sc = r["by_category"]["surrender_charge"]
        # valuation Nov 2026, issue Jun 2023: contract year 4 on the VARIABLE default schedule (7,7,6,5,4,3,2%) = 5% of 90,000 (10% free)
        self.assertAlmostEqual(sc, 0.05 * 90000.0, delta=1.0)
        self.assertTrue(any("synthetic" in f for f in r["flags"]), r["flags"][:5])

    def test_t2_bonus_recapture_is_counted_and_vests_out(self):
        p, ci = ann_case(exit_terms={"kind": "surrender_charge", "applies_to": "both", "anchor_date": "2023-06-01", "end_date": "2030-06-01", "schedule": [{"from_year": 1, "rate": 0.07}, {"from_year": 2, "rate": 0.07}, {"from_year": 3, "rate": 0.06}, {"from_year": 4, "rate": 0.05}, {"from_year": 5, "rate": 0.04}, {"from_year": 6, "rate": 0.03}, {"from_year": 7, "rate": 0.02}], "free_withdrawal_pct": 0.10, "market_value_adjustment": False},
                         facts={"annuity_type": "variable", "premium_bonus_rate": 0.05, "bonus_recapture": True})
        r = self.sur(p, ci)
        self.assertEqual(r["status"], "ok", r.get("infeasible_reason"))
        b = r["by_category"].get("bonus_recapture", 0.0)
        self.assertGreater(b, 0.0)
        self.assertLess(b, 0.05 * 70000.0)                                  # year 3 of 7: vested part only, never more than the whole bonus
        self.assertFalse(any(f.startswith("unpriced:bonus recapture") for f in r["flags"]))
        self.assertTrue(r["checks"]["conservation_ok"])

    def test_t4_mva_on_a_fixed_contract_is_counted_with_a_synthetic_label(self):
        p, ci = ann_case(exit_terms={"kind": "surrender_charge", "applies_to": "both", "anchor_date": "2023-06-01", "end_date": "2033-06-01", "schedule": [{"from_year": i + 1, "rate": max(0.0, 0.07 - 0.01 * i)} for i in range(7)], "free_withdrawal_pct": 0.10, "market_value_adjustment": True},
                         facts={"annuity_type": "fixed", "guarantee_period_years": 10}, ptype="fixed_annuity")
        r = self.sur(p, ci)
        self.assertEqual(r["status"], "ok", r.get("infeasible_reason"))
        self.assertTrue(any("market value adjustment" in f and "synthetic" in f for f in r["flags"]), [f for f in r["flags"] if "market" in f])
        self.assertFalse(any(f.startswith("range:market value adjustment may add or subtract, not costed") for f in r["flags"]))
        self.assertTrue(r["checks"]["conservation_ok"])

    def test_t3_forfeited_rider_is_reported_beside_the_cost_not_inside_it(self):
        p, ci = ann_case(exit_terms={"kind": "surrender_charge", "applies_to": "both", "anchor_date": "2023-06-01", "end_date": "2030-06-01", "schedule": [{"from_year": i + 1, "rate": max(0.0, 0.07 - 0.01 * i)} for i in range(7)], "free_withdrawal_pct": 0.10, "market_value_adjustment": False},
                         facts={"annuity_type": "variable", "income_rider_value": 120000.0, "annual_charges": {"mortality_and_expense": 0.012, "administrative": 0.001, "rider": 0.01, "subaccount": 0.005}})
        r = self.sur(p, ci)
        self.assertEqual(r["status"], "ok", r.get("infeasible_reason"))
        self.assertTrue(r.get("value_given_up"), "the rider value must be reported")
        self.assertEqual(r["value_given_up"][0]["label"], synth_link.LABEL)
        self.assertNotIn("value_given_up", r["by_category"])             # never inside the cost (D68)

    def test_the_clients_own_schedule_always_wins(self):
        sched = [{"from_year": 1, "rate": 0.03}, {"from_year": 2, "rate": 0.03}, {"from_year": 3, "rate": 0.03}, {"from_year": 4, "rate": 0.02}]
        p, ci = ann_case(exit_terms={"kind": "surrender_charge", "applies_to": "both", "anchor_date": "2023-06-01", "end_date": "2027-06-01", "schedule": sched, "free_withdrawal_pct": 0.10, "market_value_adjustment": False},
                         facts={"annuity_type": "variable"})
        r = self.sur(p, ci)
        self.assertAlmostEqual(r["by_category"]["surrender_charge"], 0.02 * 90000.0, delta=1.0)          # contract year 4 of the client's own schedule: 2%

    def test_bands_with_a_defaulted_schedule_and_an_mva_keep_their_order(self):
        """the bug found on 29 Nov: a positive MVA credit must be limited to the surrender charge OF THE BAND (0% in the favours band for a defaulted schedule)"""
        p, ci = ann_case(exit_terms={"kind": "surrender_charge", "applies_to": "both", "anchor_date": "2023-06-01", "end_date": None, "schedule": [], "free_withdrawal_pct": 0.10, "market_value_adjustment": True},
                         facts={"annuity_type": "fixed", "guarantee_period_years": 5}, ptype="fixed_annuity")
        prep = prepare(ci, p, [], tables=TABLES)
        r = cost(prep, PI, bands=True, annuity="surrender_all")
        self.assertEqual(r["status"], "ok", r.get("infeasible_reason"))
        g = {k: v["grand_total_cost"] for k, v in r["band_grand_cost"].items()}
        self.assertLessEqual(g["favours"], g["base"] + 1e-6)
        self.assertLessEqual(g["base"], g["against"] + 1e-6)
        # with no schedule charge in the favours band the credit is limited to 0: the favours cost never falls below the cost of the same plan with no annuity charge at all
        none_ex = {"kind": "surrender_charge", "applies_to": "both", "anchor_date": "2023-06-01", "end_date": "2033-06-01", "schedule": [{"from_year": 1, "rate": 0.0}], "free_withdrawal_pct": 0.10, "market_value_adjustment": False}      # an explicit 0% schedule
        p0, ci0 = ann_case(exit_terms=none_ex, facts={"annuity_type": "fixed", "guarantee_period_years": 5}, ptype="fixed_annuity")
        synth_link.reset()
        os.environ.pop("LPL_ANNUITY_SYNTH_PKG", None)
        base0 = cost(prepare(ci0, p0, [], cfg=__import__("transition.model", fromlist=["Config"]).Config(annuity_synth=False), tables=TABLES), PI, bands=False, annuity="surrender_all")
        os.environ.update(gen.SYNTH_ENV)
        synth_link.reset()
        self.assertGreaterEqual(g["favours"], base0["grand_total_cost"] - 5.0)

    def test_the_gateway_answer_is_strict_json_with_a_rider_and_an_mva(self):
        import json
        from transition import gateway as G
        p, ci = ann_case(exit_terms={"kind": "surrender_charge", "applies_to": "both", "anchor_date": "2023-06-01", "end_date": "2033-06-01", "schedule": [{"from_year": i + 1, "rate": max(0.0, 0.07 - 0.01 * i)} for i in range(7)], "free_withdrawal_pct": 0.10, "market_value_adjustment": True},
                         facts={"annuity_type": "fixed", "guarantee_period_years": 10, "income_rider_value": 120000.0, "annual_charges": {"mortality_and_expense": 0.012, "administrative": 0.001, "rider": 0.01, "subaccount": 0.005}}, ptype="fixed_annuity")
        out = G.price({"ci": ci, "persona": p, "pi": {"weights": {"VTI": 0.5, "AGG": 0.5}}, "annuity": "surrender_all"})
        json.dumps(out, allow_nan=False)                                                    # numpy floats from the package must not leak into the answer
        s = out["results"][0]["summary"]
        self.assertIsInstance(s["value_given_up"], list)
        self.assertTrue(s["value_given_up"], "a contract with a rider reports its value given up")
        self.assertNotIn("value_given_up", s["cost_by_category"])

    def test_switched_off_the_engine_is_v11(self):
        import dataclasses
        from transition.model import Config
        p, ci = ann_case(exit_terms={"kind": "none", "applies_to": "both", "anchor_date": "2023-06-01", "end_date": None, "schedule": [], "free_withdrawal_pct": 0.10, "market_value_adjustment": False},
                         facts={"annuity_type": "variable"})
        prep = prepare(ci, p, [], cfg=Config(annuity_synth=False), tables=TABLES)
        r = cost(prep, PI, bands=False, annuity="surrender_all")
        self.assertEqual(r["by_category"].get("bonus_recapture", 0.0), 0.0)
        self.assertEqual(r.get("value_given_up"), [])


class MvaLimitUnit(unittest.TestCase):
    """no package needed: the positive MVA credit is limited to the surrender charge OF THE BAND (the bug of 29 Nov: it was limited by the base band's rate, so the favours band got a credit out of nothing)"""
    def terms(self, scenario, factor):
        from unittest import mock
        from transition import annuity_exit
        from transition.costs import CostBook
        from transition.model import Config
        cc = {"annuity_type": "fixed", "sources": {"schedule": "synthetic default"}, "flags": [], "surrender_rate": {"favours": 0.0, "base": 0.05, "against": 0.05},
              "mva": {"factor": factor, "remaining_years": 4.0}}
        h = {"holding_id": "H1", "exit_terms": {"kind": "none", "applies_to": "both", "anchor_date": "2023-06-01", "end_date": None, "schedule": [], "free_withdrawal_pct": 0.10, "market_value_adjustment": True}}
        with mock.patch.object(annuity_exit.synth_link, "available", return_value=True), mock.patch.object(annuity_exit.synth_link, "complete", return_value=cc):
            return annuity_exit.terms(CostBook(), Config(scenario=scenario), {}, h, {"issue_date": "2023-06-01"}, "2026-11-07", {})

    def test_favours_band_gets_no_credit_when_its_surrender_charge_is_zero(self):
        self.assertEqual(self.terms("favours", 0.03)["mva_factor"], 0.0)

    def test_base_band_credit_is_limited_to_the_band_charge(self):
        self.assertAlmostEqual(self.terms("base", 0.03)["mva_factor"], 0.03)
        self.assertAlmostEqual(self.terms("base", 0.08)["mva_factor"], 0.05)

    def test_a_negative_adjustment_is_a_cost_in_every_band(self):
        for scn in ("favours", "base", "against"):
            self.assertAlmostEqual(self.terms(scn, -0.02)["mva_factor"], -0.02)


class WithoutPackageIsV11(unittest.TestCase):
    def test_nothing_changes_when_the_package_is_not_configured(self):
        saved = {k: os.environ.pop(k, None) for k in ("LPL_ANNUITY_SYNTH_PKG", "LPL_ANNUITY_SYNTH_DATA_ROOT")}
        try:
            synth_link.reset()
            self.assertFalse(synth_link.available())
            p, ci = ann_case(exit_terms={"kind": "none", "applies_to": "both", "anchor_date": "2023-06-01", "end_date": None, "schedule": [], "free_withdrawal_pct": 0.10, "market_value_adjustment": False},
                             facts={"annuity_type": "variable"})
            prep = prepare(ci, p, [], tables=TABLES)
            r = cost(prep, PI, bands=False, annuity="surrender_all")
            self.assertEqual(r["status"], "ok")
            self.assertEqual(r["by_category"].get("bonus_recapture", 0.0), 0.0)
            self.assertEqual(r.get("value_given_up"), [])
            self.assertTrue(any("fixed-MVA" in f or "assumed:" in f for f in r["flags"]))        # 's labelled default
        finally:
            for k, v in saved.items():
                if v is not None:
                    os.environ[k] = v
            synth_link.reset()


if __name__ == "__main__":
    unittest.main()

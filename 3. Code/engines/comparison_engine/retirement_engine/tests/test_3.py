""" (30 Nov 2026): R4 of the engine update plan - an income rider (guaranteed lifetime withdrawal benefit) of a held variable or indexed annuity keeps paying after its account is empty.
Needs LPL_ANNUITY_SYNTH_PKG and LPL_ANNUITY_SYNTH_DATA_ROOT (skipped otherwise); the last class proves that without them  is  (no rider income)."""
import copy
import os
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import retirement  # noqa: E402
from retirement import engine, synth_link  # noqa: E402
from test_engine import flat_market  # noqa: E402

CASE = ROOT / "test_cases" / "case_3_early_retired_couple_with_annuity"
KEEP = {k: os.environ.get(k) for k in ("LPL_ANNUITY_SYNTH_PKG", "LPL_ANNUITY_SYNTH_DATA_ROOT")}
HAVE = all(KEEP.values())


def setup_env(on):
    for k, v in KEEP.items():
        if on and v:
            os.environ[k] = v
        else:
            os.environ.pop(k, None)
    synth_link.reset()


def with_rider(a, an):
    an.update({"annuity_type": "variable", "annuitised": False, "income_start_age": None, "annual_income_amount": None, "income_rider_value": 200000.0,
               "rider_rollup_rate": 0.05, "rider_rollup_end_age": None, "payout_rate_by_age": [], "guaranteed_payout_rate": None,
               "annual_charges": {"mortality_and_expense": 0.0115, "administrative": 0.0015, "rider": 0.011, "subaccount": 0.007}})
    a["_shrink_to"] = 500.0                                                            # the account is (all but) empty: the rider is what pays (the money moves to another account in run)


def without_rider(a, an):
    with_rider(a, an)
    an["income_rider_value"] = None
    an["annual_charges"] = {"mortality_and_expense": 0.0115, "administrative": 0.0015, "rider": None, "subaccount": 0.007}


def shrink_and_move(ci):
    """an annuity account marked `_shrink_to` gets that value; the difference moves to the first other account of the same scope and bucket group (totals and the portfolio rules stay true)"""
    src = [a for a in ci["accounts"] if "_shrink_to" in a]
    for a in src:
        new = a.pop("_shrink_to")
        old = float(a["value"])
        dst = [b for b in ci["accounts"] if b is not a and b["scope"] == a["scope"] and b["account_type"] in ("taxable_brokerage", "traditional_ira", "rollover_ira", "roth_ira")][0]
        for acc, tgt in ((a, new), (dst, float(dst["value"]) + old - new)):
            h = acc["holdings"][0]
            h["market_value"] = tgt
            h["lots"][0]["market_value"] = tgt
            acc["value"] = tgt
            if len(acc["holdings"]) > 1:
                raise AssertionError("test helper expects one holding in the accounts it edits")


def run(mutate, settings=None):
    p, ci = retirement.load_json(CASE / "persona.json"), copy.deepcopy(retirement.load_json(CASE / "ci.json"))
    for a in ci["accounts"]:
        an = (a.get("account_facts") or {}).get("annuity")
        if an:
            mutate(a, an)
    shrink_and_move(ci)
    s = {"tax_part": "none", "last_age": 90}
    s.update(settings or {})
    return retirement.project(p, ci, s, flat_market())


def income(r):
    return sum(row.get("annuity_income", 0.0) for row in r["path"][:200])


@unittest.skipUnless(HAVE, "needs the package")
class RiderIncome(unittest.TestCase):
    def setUp(self):
        setup_env(True)

    def test_an_empty_account_with_a_rider_keeps_paying_for_life(self):
        r = run(with_rider)
        self.assertEqual(r["status"], "ok", r)
        self.assertTrue(any("V19 R4" in f for f in r["run_record"]["flags"]), r["run_record"]["flags"][:8])
        self.assertGreater(income(r), 0.0)

    def test_the_same_contract_without_a_rider_pays_nothing(self):
        r = run(without_rider)
        self.assertEqual(r["status"], "ok", r)
        self.assertFalse(any("V19 R4" in f for f in r["run_record"]["flags"]))
        self.assertEqual(income(r), 0.0)

    def test_the_income_is_the_benefit_base_times_the_riders_payout_rate(self):
        p, ci = retirement.load_json(CASE / "persona.json"), copy.deepcopy(retirement.load_json(CASE / "ci.json"))
        for a in ci["accounts"]:
            an = (a.get("account_facts") or {}).get("annuity")
            if an:
                with_rider(a, an)
        st = engine.build_state(p, ci)
        g = [a["glwb"] for a in st["accounts"] if a.get("glwb")]
        self.assertEqual(len(g), 1)
        g = g[0]
        self.assertAlmostEqual(g["income_nominal"], g["benefit_base"] * g["rate"], places=6)
        self.assertGreaterEqual(g["benefit_base"], 200000.0)                          # the roll-up only adds
        self.assertTrue(0.04 <= g["rate"] <= 0.0725, g["rate"])

    def test_a_rider_account_that_still_has_money_pays_nothing_in_the_first_year(self):
        def full(a, an):
            with_rider(a, an)
            a.pop("_shrink_to")                                                       # the account keeps its $100,000
        r = run(full)
        self.assertEqual(r["status"], "ok", r)
        empty = run(with_rider)
        def first_pay(res):
            for i, row in enumerate(res["path"]):
                if row.get("annuity_income", 0.0) > 0:
                    return i
            return 10 ** 6
        self.assertGreater(first_pay(empty), -1)
        self.assertLess(first_pay(empty), 10 ** 6)                                     # the empty account pays (from the rider's first withdrawal age)
        self.assertGreater(first_pay(r), first_pay(empty))                             # the account with money pays later, if at all: only once the plan has emptied it


@unittest.skipUnless(HAVE, "needs the package")
class PurchasedIncomeAnnuity(unittest.TestCase):
    """R5: a proposal that BUYS an income annuity reaches the projection as a held income annuity worth the premium; it pays premium x the package's payout rate for life."""

    def test_a_purchased_income_annuity_pays_the_payout_rate_of_its_premium(self):
        setup_env(True)

        def purchase(a, an):
            an.update({"annuity_type": "immediate_income", "annuitised": False, "annual_income_amount": None, "income_start_age": 50, "income_start_date": None,         # a start already reached: it pays from the first year
                       "payout_option": "life_only", "income_cola": {"kind": "none", "fixed_rate": None}, "annual_charges": {"mortality_and_expense": None, "administrative": None, "rider": None, "subaccount": None}})
        r = run(purchase)
        self.assertEqual(r["status"], "ok", r)
        flags = r["run_record"]["flags"]
        self.assertTrue(any("V15 R3" in f for f in flags), flags[:8])
        first = next(row["annuity_income"] for row in r["path"] if row.get("annuity_income", 0.0) > 0)
        self.assertTrue(0.04 * 100000.0 < first < 0.12 * 100000.0, first)               # 100,000 premium at a payout rate of 4% to 12% a year (age 50s to 70s)


class WithoutThePackageIsV18(unittest.TestCase):
    def setUp(self):
        setup_env(False)

    def tearDown(self):
        setup_env(True)

    def test_no_rider_income_without_the_package(self):
        r = run(with_rider)
        self.assertFalse(any("V19 R4" in f for f in (r.get("run_record") or {}).get("flags", [])))
        self.assertEqual(income(r), 0.0)


if __name__ == "__main__":
    unittest.main()

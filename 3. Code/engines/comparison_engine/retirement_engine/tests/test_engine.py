"""Tests for build stages 1 to 5 and the link to the real tax engine. Expected values are worked by hand or come from
a source outside this code (the tax engine's own published example); none is produced by the code under test.
Tax comes only from the real tax engine (RE-93). tax_part "none" switches tax off for the closed-form test only.

Run from the project folder:  python -B -m unittest discover -s tests -v
"""
import copy
import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import retirement  # noqa: E402
from retirement import persona_converter, price_models, taxdata  # noqa: E402
from retirement.tax_real import RealTax  # noqa: E402

CASES = {n: ROOT / "test_cases" / n for n in ("case_1_single_retiree", "case_2_working_couple", "case_3_early_retired_couple_with_annuity")}
CLASSES = ["us_large_cap", "us_growth_nasdaq", "us_total_mid_small", "international_equity", "individual_stock", "real_estate_listed",
           "bonds_nominal", "tips", "cash_and_t_bills", "bank_deposit_cd", "balanced_target_date", "gold_and_commodities", "crypto"]
REAL = {"tax_part": "real"}

# Case 1, first year (2027, age 79), worked by hand. Required distribution 250,000 / 21.1 = 11,848.34.
# The amount is 22,400 AFTER tax. All of the withdrawal W is ordinary income (required distribution, then excluded wealth).
# Social Security 52,000: with W near 24,000 the taxable part is 0.85 (W - 8,000) + 4,500 = 0.85 W - 2,300.
# Income 1.85 W - 2,300, less 16,100 + 2,050 + 6,000: taxable 1.85 W - 26,450, in the 12% bracket.
# Tax = 1,240 + 0.12 (1.85 W - 26,450 - 12,400) = 0.222 W - 3,422. Without any withdrawal the tax is nothing.
# W - (0.222 W - 3,422) = 22,400  ->  W = 18,978 / 0.778.
GROSS_1 = 18978.0 / 0.778
TAX_1 = 0.222 * GROSS_1 - 3422.0


def load(name, income=True):
    """income=False clears the dividend and interest fields, so a hand-worked year has no investment income in it."""
    p, c = retirement.load_json(CASES[name] / "persona.json"), retirement.load_json(CASES[name] / "ci.json")
    if not income:
        for a in c["accounts"]:
            for h in a["holdings"]:
                h["income"].update({k: None for k in ("trailing_yield", "ordinary_interest", "ordinary_dividend", "qualified_dividend", "capital_gain_distribution")})
                h["income"]["character_source"] = "unknown"
    return p, c


def flat_market(years=60):
    """No return and no inflation: every balance changes only by money moved."""
    return price_models.fixed_rate(years, real_return={c: 0.0 for c in CLASSES}, inflation=0.0, income_yield={})


def facts(**over):
    f = {"filing_status": "single", "state": None, "ages": [40], "year": 2027, "early_events": [], "wages": 0.0, "pre_tax_contributions": 0.0,
         "social_security": 0.0, "other_income_taxable": 0.0, "interest": 0.0, "ordinary_dividends": 0.0, "qualified_dividends": 0.0,
         "tax_exempt_interest": 0.0, "capital_gain_distributions": 0.0, "short_term_gain": 0.0, "long_term_gain": 0.0,
         "tax_deferred_withdrawals_taxable": 0.0, "roth_withdrawals_taxable": 0.0, "annuity_income_taxable": 0.0,
         "excluded_wealth_withdrawals": 0.0, "early_withdrawal_base": 0.0, "carry_short_loss": 0.0, "carry_long_loss": 0.0, "self_employment_profit": 0.0}
    f.update(over)
    return f


def young_single():
    p, _ = load("case_1_single_retiree")
    p["household"]["primary"]["date_of_birth"] = "1990-01-01"          # under 65: no aged or senior amounts
    return p


def real_tax(**over):
    return RealTax(young_single(), {"last_age": 100})(facts(**over))


class TaxTable(unittest.TestCase):
    def test_required_distribution_factors_come_from_the_table(self):
        self.assertEqual(taxdata.rmd_factor(73), 26.5)      # Uniform Lifetime Table, printed value
        self.assertEqual(taxdata.rmd_factor(79), 21.1)
        self.assertEqual(taxdata.rmd_start_age(1948), 72)
        self.assertEqual(taxdata.rmd_start_age(1965), 75)


class TaxEngine(unittest.TestCase):
    def test_matches_its_own_published_example(self):
        # tax_engine/examples/annual_return_2026_demo.py, case A: 150,000 of wages, single, total federal tax 24,734.00
        self.assertAlmostEqual(real_tax(wages=150000.0)["federal_income_tax"], 24734.00, places=2)

    def test_long_term_gain_inside_the_zero_band_is_untaxed(self):
        # single, under 65: 16,100 standard deduction; a 40,000 long-term gain leaves 23,900 taxable, below the 49,450 zero band
        self.assertAlmostEqual(real_tax(long_term_gain=40000.0)["federal_income_tax"], 0.0, places=2)

    def test_capital_loss_is_limited_and_carried(self):
        r = real_tax(wages=50000.0, long_term_gain=-10000.0)
        self.assertAlmostEqual(r["carry_long_loss"], 7000.0, places=2)                     # 3,000 used, 7,000 carried
        # 50,000 - 3,000 - 16,100 = 30,900 taxable: 1,240 + 12% of 18,500 = 3,460
        self.assertAlmostEqual(r["federal_income_tax"], 3460.0, places=2)

    def test_early_withdrawal_adds_ten_percent(self):
        # a 20,000 taxable IRA withdrawal at 37: 20,000 - 16,100 = 3,900 taxable -> 390, plus 10% of 20,000
        r = real_tax(tax_deferred_withdrawals_taxable=20000.0, early_events=[{"kind": "ira_distribution", "birth_date": "1990-01-01", "amount": 20000.0}])
        self.assertAlmostEqual(r["additional_tax_early_withdrawal"], 2000.0, places=2)
        self.assertAlmostEqual(r["federal_income_tax"], 390.0, places=2)


class Projection(unittest.TestCase):
    def test_all_three_cases_run_and_repeat_exactly(self):
        for name in CASES:
            p, c = load(name)
            a, b = retirement.project(p, c, dict(REAL, last_age=80)), retirement.project(p, c, dict(REAL, last_age=80))
            self.assertEqual(a["status"], "ok", name)
            self.assertEqual(a["path"], b["path"], name)

    def test_flat_market_no_tax_closed_form(self):
        # case 1: wealth 560,000 (504,000 + 56,000 excluded), rate 0.04 -> 22,400 a year.
        # With no return, no inflation, no tax and no fee, wealth after k years is 560,000 - 22,400 k: exactly empty after 25 years.
        p, c = load("case_1_single_retiree", income=False)
        r = retirement.project(p, c, {"tax_part": "none", "last_age": 110}, flat_market())
        rows = r["path"]
        for k in (1, 2, 10, 25):
            self.assertAlmostEqual(rows[k - 1]["wealth_end"], 560000.0 - 22400.0 * k, places=4)
            self.assertAlmostEqual(rows[k - 1]["withdrawn_from_portfolio_gross"], 22400.0, places=4)
            self.assertEqual(rows[k - 1]["shortfall"], 0.0)
        self.assertAlmostEqual(rows[25]["shortfall"], 22400.0, places=4)                  # year 26: nothing left
        self.assertEqual(r["summary"]["depletion_age_by_path"][0], 79 + 25)               # born 1948: age 79 in 2027
        self.assertEqual(r["summary"]["share_of_paths_with_money_left_by_age"][103], 1.0)
        self.assertEqual(r["summary"]["share_of_paths_with_money_left_by_age"][104], 0.0)

    def test_amount_is_after_tax_first_year_by_hand(self):
        p, c = load("case_1_single_retiree", income=False)
        row = retirement.project(p, c, dict(REAL, last_age=80))["path"][0]
        self.assertAlmostEqual(row["target_amount_after_tax"], 22400.0, places=6)
        self.assertAlmostEqual(row["required_distribution"], 250000.0 / 21.1, places=6)
        #  (30 Nov 2026): since tax engine  Oregon's state tax of a 65+ filer is COMPUTED (it was refused before), so the gross
        # withdrawal is larger than the federal-only hand value GROSS_1; the federal part is still checked by hand at the actual W.
        W = row["withdrawn_from_portfolio_gross"]
        self.assertGreater(W, GROSS_1)
        self.assertAlmostEqual(row["tax_federal"], 0.222 * W - 3422.0, delta=0.05)
        self.assertAlmostEqual(row["tax_on_withdrawal"], row["tax_federal"] + row["tax_state"] + row["tax_early_withdrawal"], delta=0.05)
        self.assertAlmostEqual(row["withdrawn_from_portfolio_net"], 22400.0, delta=0.02)
        self.assertAlmostEqual(row["withdrawn_by_pool"]["excluded"], W - 250000.0 / 21.1, delta=0.05)
        self.assertAlmostEqual(row["net_spendable_after_tax"], 22400.0 + 52000.0, delta=0.02)   # no tax falls on Social Security alone

    def test_real_tax_engine_gives_the_hand_worked_federal_year_and_computes_oregon(self):
        #  (30 Nov 2026): tax engine  computes Oregon for a filer aged 65 or over (earlier versions refused it). The federal part is
        # the hand-worked 0.222 W - 3,422 at the actual withdrawal W; the state part is positive and its basis is flagged.
        p, c = load("case_1_single_retiree", income=False)
        r = retirement.project(p, c, dict(REAL, last_age=80))
        self.assertEqual(r["status"], "ok")
        row = r["path"][0]
        W = row["withdrawn_from_portfolio_gross"]
        self.assertAlmostEqual(row["tax_federal"], 0.222 * W - 3422.0, delta=0.05)
        self.assertGreater(row["tax_state"], 0.0)
        self.assertAlmostEqual(row["tax_total"], row["tax_federal"] + row["tax_state"] + row["tax_early_withdrawal"], delta=0.05)
        self.assertTrue(any("state tax of OR" in f for f in r["run_record"]["flags"]))
        self.assertGreater(r["run_record"]["tax_engine_latency"]["calls"], 0)

    def test_investment_income_is_taxed_every_year(self):
        # case 2 (Illinois, both working): real dividend and interest yields in the taxable account raise the year's tax.
        p, c = load("case_2_working_couple")
        p0, c0 = load("case_2_working_couple", income=False)
        with_income = retirement.project(p, c, dict(REAL, last_age=42))["path"][0]
        without = retirement.project(p0, c0, dict(REAL, last_age=42))["path"][0]
        self.assertGreater(with_income["income_in_taxable_accounts"], 1000.0)
        self.assertEqual(without["income_in_taxable_accounts"], 0.0)
        self.assertGreater(with_income["tax_total"], without["tax_total"])
        self.assertGreater(with_income["tax_state"], 0.0)
        self.assertAlmostEqual(with_income["tax_total"], with_income["tax_federal"] + with_income["tax_early_withdrawal"] + with_income["tax_state"], places=6)

    def test_client_receives_the_target_in_every_withdrawal_year(self):
        p, c = load("case_1_single_retiree")
        for r in retirement.project(p, c, dict(REAL, last_age=90))["path"]:
            if r["shortfall"] == 0:
                self.assertAlmostEqual(r["withdrawn_from_portfolio_net"], r["target_amount_after_tax"], delta=0.02)

    def test_oldest_lot_first_and_gain_by_hand(self):
        # Taxable account first, no tax. Need 22,400 - 11,848.34 = 10,551.66, spread 60% / 30% / 10% over VTI / BND / VMFXX.
        # VTI oldest lot: value 80,000, basis 30,000 -> 62.5% of what is sold is gain. BND lot: value 60,000, basis 66,000 -> a 10% loss.
        p, c = load("case_1_single_retiree", income=False)
        r = retirement.project(p, c, {"tax_part": "none", "pool_order": ["taxable", "excluded", "annuity_nonqualified", "tax_deferred", "roth"]}, flat_market())
        need = 22400.0 - 250000.0 / 21.1
        row = r["path"][0]
        self.assertAlmostEqual(row["withdrawn_by_pool"]["taxable"], need, places=6)
        self.assertAlmostEqual(row["realised_gain_long"], 0.6 * need * 0.625 - 0.3 * need * 0.1, places=6)
        self.assertAlmostEqual(row["realised_gain_short"], 0.0, places=6)                 # the money-market lot has no gain
        self.assertNotIn("excluded", row["withdrawn_by_pool"])

    def test_settings_can_be_changed(self):
        p, c = load("case_1_single_retiree")
        self.assertEqual(retirement.project(p, c, dict(REAL, last_age=90))["path"][-1]["age_primary"], 90)
        self.assertEqual(retirement.load_settings()["last_age"], 100)                      # the default (RE-72)
        prop = retirement.project(p, c, dict(REAL, last_age=80, withdrawal_plan="proportional"))["path"][0]["withdrawn_by_pool"]
        self.assertGreater(len(prop), 1)                                                  # several pools drawn at once

    def test_ten_year_window_table_can_be_selected(self):
        p, c = load("case_1_single_retiree", income=False)
        a = retirement.project(p, c, dict(REAL, last_age=85))
        b = retirement.project(p, c, dict(REAL, last_age=85, return_table="ten_year_window"))
        self.assertNotEqual(a["path"][-1]["wealth_end"], b["path"][-1]["wealth_end"])
        self.assertTrue(any("2016-2026" in f for f in b["run_record"]["flags"]))

    def test_working_years_then_amount_fixed_at_first_withdrawal_year(self):
        # case 2: withdrawals start at 67 (2053). The amount is 4% of wealth at the start of that year (RE-21), after tax (RE-84).
        p, c = load("case_2_working_couple")
        rows = retirement.project(p, c, dict(REAL, last_age=68))["path"]
        before, first = rows[25], rows[26]
        self.assertEqual((before["phase"], first["phase"], first["age_primary"]), ("accumulating", "withdrawing", 67))
        self.assertAlmostEqual(first["target_amount_after_tax"], 0.04 * before["wealth_end"], places=4)
        self.assertEqual(before["withdrawn_from_portfolio_gross"], 0.0)
        self.assertAlmostEqual(first["withdrawn_from_portfolio_net"], first["target_amount_after_tax"], delta=0.02)
        self.assertGreaterEqual(first["withdrawn_from_portfolio_gross"], first["target_amount_after_tax"])

    def test_one_off_need_is_an_extra_withdrawal(self):
        # case 3: a 43,000 need one year from now, on top of 4% of 538,000 = 21,520 (RE-50)
        p, c = load("case_3_early_retired_couple_with_annuity")
        rows = retirement.project(p, c, dict(REAL, last_age=64))["path"]
        self.assertAlmostEqual(rows[0]["target_amount_after_tax"], 21520.0 + 43000.0, places=4)
        self.assertAlmostEqual(rows[1]["target_amount_after_tax"], 21520.0, places=4)

    def test_same_portfolio_with_a_higher_fee_ends_worse(self):
        p, c = load("case_2_working_couple")
        dearer = copy.deepcopy(c)
        dearer["accounts"][0]["plan_fee"]["rate"] = 0.01
        cheap = retirement.project(p, c, dict(REAL, last_age=50))["path"][-1]["wealth_end"]
        self.assertLess(retirement.project(p, dearer, dict(REAL, last_age=50))["path"][-1]["wealth_end"], cheap)

    def test_a_missing_required_field_stops_the_run(self):
        p, c = load("case_1_single_retiree")
        p["retirement"]["withdrawal_rate"] = None
        r = retirement.project(p, c, REAL, check_inputs=False)
        self.assertEqual((r["status"], r["missing"]), ("needs_input", ["/retirement/withdrawal_rate"]))


class Conservation(unittest.TestCase):
    def test_no_money_is_created_or_destroyed(self):
        # Flat market (no return, no inflation), real tax. Every year, wealth must fall by exactly what left the portfolio:
        # the gross withdrawal less what was reinvested and less annuity income (that money left the wealth figures when the
        # contract started), plus fees and surrender charges, plus tax on investment income paid from the portfolio, plus the
        # contract value in the year an annuity starts paying (RE-78). The annuity's own 4% crediting rate is set to 0 here.
        for name, last_age in (("case_1_single_retiree", 92), ("case_3_early_retired_couple_with_annuity", 70)):
            p, c = load(name, income=False)
            for a in c["accounts"]:
                ann = a["account_facts"].get("annuity")
                if ann:
                    ann["crediting_rate"], ann["guaranteed_minimum_crediting_rate"] = 0.0, 0.0
            previous = p["wealth"]["investable_wealth"]
            prev_annuity = sum(a["value"] for a in c["accounts"] if a["account_type"].startswith("annuity"))
            for r in retirement.project(p, c, dict(REAL, last_age=last_age), flat_market())["path"]:
                left = prev_annuity if (r["balance_annuity_nonqualified"] < 1.0 and prev_annuity > 1.0) else 0.0
                out = (r["withdrawn_from_portfolio_gross"] - r["annuity_income"] - r["forced_surplus_reinvested"]
                       + r["costs"] + r["tax_paid_from_portfolio_beyond_amount"] + left)
                self.assertAlmostEqual(r["wealth_end"], previous - out, delta=0.5, msg="%s %d" % (name, r["year"]))
                previous, prev_annuity = r["wealth_end"], r["balance_annuity_nonqualified"]


class ManyPaths(unittest.TestCase):
    """The engine has to work for many paths, not only the one fixed path the first build produced."""

    @staticmethod
    def two_paths(years, rates=(0.0, 0.20)):
        s = price_models.fixed_rate(years, real_return={c: 0.0 for c in CLASSES}, inflation=0.0, income_yield={})
        s["paths"] = len(rates)
        s["class_return"] = [[{c: r for c in CLASSES}] * years for r in rates]
        s["inflation"] = [[0.0] * years for _ in rates]
        s["model"] = "two hand-made paths"
        return s

    def test_summary_across_paths_by_hand(self):
        # case 1, no tax, no fee. Path 0: no return, so empty after exactly 25 years of 22,400 (depletion at age 104, as in the closed-form test).
        # Path 1: 20% a year, far more than the 4% rate takes out, so the money never runs out.
        p, c = load("case_1_single_retiree", income=False)
        r = retirement.project(p, c, {"tax_part": "none", "last_age": 110}, self.two_paths(40))
        s = r["summary"]
        self.assertEqual(s["paths"], 2)
        self.assertEqual(s["depletion_age_by_path"], {0: 104, 1: None})
        self.assertEqual(s["share_of_paths_with_money_left_by_age"][103], 1.0)
        self.assertEqual(s["share_of_paths_with_money_left_by_age"][104], 0.5)
        self.assertEqual(s["share_of_paths_with_any_shortfall"], 0.5)
        self.assertEqual(len([x for x in r["path"] if x["path"] == 1]), len([x for x in r["path"] if x["path"] == 0]))
        a = [x for x in r["path"] if x["path"] == 0][-1]["wealth_end"]
        b = [x for x in r["path"] if x["path"] == 1][-1]["wealth_end"]
        self.assertAlmostEqual(a, 0.0, places=4)
        self.assertGreater(b, 1e6)
        w = s["wealth_at_last_age"]                              # two values: quantiles interpolate between them
        self.assertAlmostEqual(w["lowest_tenth"], a + 0.1 * (b - a), places=4)
        self.assertAlmostEqual(w["middle"], a + 0.5 * (b - a), places=4)
        self.assertAlmostEqual(w["highest_tenth"], a + 0.9 * (b - a), places=4)
        self.assertAlmostEqual(w["average"], (a + b) / 2, places=4)
        self.assertIn("2 simulated paths", s["how_to_read_this"])

    def test_wealth_net_of_unfunded_ranks_paths_that_ran_out(self):
        # same hand-made paths as above: path 0 runs out at 104 and cannot pay the target in the years after, path 1 never does.
        p, c = load("case_1_single_retiree", income=False)
        r = retirement.project(p, c, {"tax_part": "none", "last_age": 110}, self.two_paths(40))
        s = r["summary"]
        rows0 = [x for x in r["path"] if x["path"] == 0]
        u0 = sum(x["shortfall"] for x in rows0)
        self.assertEqual(sum(1 for x in rows0 if x["shortfall"] > 0.5), 7)            # ages 104 to 110, one shortfall year each, 22,400 a year
        self.assertAlmostEqual(u0, 7 * 22400.0, places=2)
        tips = price_models.table_values("equilibrium")["tips"]                      #  (RE-170): unpaid amounts are carried to the last age at the TIPS rate
        carried0 = 22400.0 * sum((1 + tips) ** j for j in range(7))                   # age 104 is six years before 110, age 110 is zero years
        self.assertGreater(carried0, u0)
        b = [x for x in r["path"] if x["path"] == 1][-1]["wealth_end"]
        u = s["lifetime_unfunded_spending"]                                           # plain dollars, not carried
        self.assertAlmostEqual(u["lowest_tenth"], 0.1 * u0, places=4)
        self.assertAlmostEqual(u["average"], u0 / 2, places=4)
        n = s["wealth_net_of_unfunded"]                          # path 0: 0 - carried0 (below zero), path 1: b
        self.assertAlmostEqual(n["lowest_tenth"], -carried0 + 0.1 * (b + carried0), places=4)
        self.assertAlmostEqual(n["middle"], -carried0 + 0.5 * (b + carried0), places=4)
        self.assertIsNotNone(s["wealth_at_last_age"]["average_standard_error"])
        self.assertIn("TIPS", s["how_to_read_this"])

    def test_the_carry_rate_does_not_follow_the_scenario_table(self):
        # a scenario table (ten-year window) has a negative TIPS rate: the unfunded measure must still use the equilibrium table's
        p, c = load("case_1_single_retiree", income=False)
        a = retirement.project(p, c, {"tax_part": "none", "last_age": 110}, self.two_paths(40))
        b = retirement.project(p, c, {"tax_part": "none", "last_age": 110, "return_table": "ten_year_window"}, self.two_paths(40))
        self.assertEqual(a["summary"]["wealth_net_of_unfunded"]["lowest_tenth"], b["summary"]["wealth_net_of_unfunded"]["lowest_tenth"])

    def test_a_zero_median_is_flagged_and_still_ranks_by_how_badly_the_money_ran_out(self):
        p, c = load("case_1_single_retiree", income=False)
        scen = self.two_paths(40, rates=(0.0, 0.0))
        a = retirement.project(p, c, {"tax_part": "none", "last_age": 110}, scen)
        self.assertEqual(a["summary"]["wealth_at_last_age"]["middle"], 0.0)
        self.assertTrue(any("middle (median) wealth at the last age is zero" in f for f in a["run_record"]["flags"]))
        dearer = copy.deepcopy(c)                                # a higher fee runs out sooner: both end at 0, but it leaves more unpaid
        dearer["accounts"][0]["advisory_fee"]["rate"] = 0.01
        b = retirement.project(p, dearer, {"tax_part": "none", "last_age": 110}, scen)
        self.assertEqual(b["summary"]["wealth_at_last_age"]["middle"], 0.0)                       # the floored figure cannot tell them apart...
        self.assertLess(b["summary"]["wealth_net_of_unfunded"]["middle"], a["summary"]["wealth_net_of_unfunded"]["middle"])   #... this one can

    def test_the_same_scenario_set_pairs_two_portfolios(self):
        p, c = load("case_1_single_retiree", income=False)
        dearer = copy.deepcopy(c)
        dearer["accounts"][0]["advisory_fee"]["rate"] = 0.01
        scen = self.two_paths(40, rates=(0.03, 0.06))
        a = retirement.project(p, c, {"tax_part": "none", "last_age": 100}, scen)
        b = retirement.project(p, dearer, {"tax_part": "none", "last_age": 100}, scen)
        self.assertEqual(a["run_record"]["comparison_key"], b["run_record"]["comparison_key"])
        for path in (0, 1):                                    # the higher fee loses on every single path (the fee invariant)
            wa = [x for x in a["path"] if x["path"] == path][-1]["wealth_end"]
            wb = [x for x in b["path"] if x["path"] == path][-1]["wealth_end"]
            self.assertLess(wb, wa)

    def test_a_scenario_set_that_is_too_short_stops_the_run(self):
        p, c = load("case_1_single_retiree", income=False)
        r = retirement.project(p, c, {"tax_part": "none", "last_age": 100}, self.two_paths(5))
        self.assertEqual(r["status"], "stopped")

    def test_one_path_says_it_is_one_path(self):
        p, c = load("case_1_single_retiree", income=False)
        r = retirement.project(p, c, {"tax_part": "none", "last_age": 85})
        self.assertIn("ONE PATH", r["summary"]["how_to_read_this"])


class Annuity(unittest.TestCase):
    def test_scheduled_annuity_starts_paying_at_its_start_age(self):
        # case 3: a fixed annuity of 100,000 pays 6,000 a year from the annuitant's age 65 (2030), level, no cost-of-living rule (RE-78).
        # In 2026 dollars a level payment loses buying power. At the start of 2030 three years of the team's inflation path have passed:
        # the price level is 1.095491 (worked in inputs/INFLATION_PATH_2026-11-16/explanation.md, section 2) and 1.126 after four years.
        p, c = load("case_3_early_retired_couple_with_annuity", income=False)
        rows = retirement.project(p, c, {"tax_part": "none", "last_age": 66})["path"]
        by_year = {r["year"]: r for r in rows}
        self.assertEqual(by_year[2029]["annuity_income"], 0.0)
        self.assertAlmostEqual(by_year[2030]["annuity_income"], 6000.0 / 1.095491, delta=0.01)
        self.assertAlmostEqual(by_year[2031]["annuity_income"], 6000.0 / (1.095491 * 1.026731), delta=0.01)      # year 4 of the path: 2.6731%
        self.assertLess(by_year[2030]["balance_annuity_nonqualified"], 1.0)        # the contract value became the income stream


class InflationPath(unittest.TestCase):
    def test_client_inflation_rate_overrides_the_path(self):
        """RE-114: a client's own rate replaces the default path in every year, constant. Annuity case 3: 6,000 level nominal from 2030 (three years of inflation)."""
        p, c = load("case_3_early_retired_couple_with_annuity")
        p["profile"]["client_inflation_rate"] = 0.04
        res = retirement.project(p, c, {"tax_part": "none"})
        self.assertEqual(res["status"], "ok")
        row = next(r for r in res["path"] if r["year"] == 2030)
        self.assertAlmostEqual(row["annuity_income"], 6000.0 / 1.04 ** 3, 6)
        self.assertTrue(any("the client's own rate, a constant 4.00%" in f for f in res["run_record"]["flags"]))
        base = retirement.project(load("case_3_early_retired_couple_with_annuity")[0], c, {"tax_part": "none"})
        self.assertNotEqual(res["run_record"]["comparison_key"], base["run_record"]["comparison_key"])
        p["profile"]["client_inflation_rate"] = 0.03                                              # no 74-year limit with a constant rate
        long_run = retirement.project(p, c, {"tax_part": "none", "last_age": 125})
        self.assertEqual(long_run["status"], "ok")

    """The team's Path A (inputs/INFLATION_PATH_2026-11-16) and how the engine uses it."""

    def test_the_path_is_the_default_and_matches_the_teams_printed_values(self):
        # explanation.md section 2: rates 3.3945%, 3.0464%, 2.8202%, 2.6731%, 2.5775%; price level 1.033945, 1.065443, 1.095491 after 1, 2, 3 years
        s = price_models.fixed_rate(74)
        rates = s["inflation"][0]
        for got, printed in zip(rates[:5], (0.033945, 0.030464, 0.028202, 0.026731, 0.025775)):
            self.assertAlmostEqual(got, printed, places=6)
        level = 1.0
        for r, printed in zip(rates[:3], (1.033945, 1.065443, 1.095491)):
            level *= 1 + r
            self.assertAlmostEqual(level, printed, places=6)
        self.assertAlmostEqual(rates[-1], 0.024, places=6)
        self.assertEqual(len(rates), 74)
        self.assertFalse(any("WARNING" in n for n in s["notes"]))                 # the file is the reviewed one
        self.assertEqual(retirement.load_settings()["inflation_case"], "path_a")

    def test_price_level_at_the_end_matches_the_teams_figure(self):
        level = 1.0
        for r in price_models.fixed_rate(74)["inflation"][0]:
            level *= 1 + r
        self.assertAlmostEqual(level, 5.946, places=3)                            # explanation.md section 4: 5.946 at 74 years

    def test_a_run_that_needs_more_years_than_the_path_stops_with_a_reason(self):
        # born 1948 and run to 100: 22 years, fits. A last age of 190 would need 112 years; the path ends after 74.
        p, c = load("case_1_single_retiree", income=False)
        self.assertEqual(retirement.project(p, c, {"tax_part": "none", "last_age": 100})["status"], "ok")
        r = retirement.project(p, c, {"tax_part": "none", "last_age": 190})
        self.assertEqual(r["status"], "stopped")
        self.assertIn("inflation path covers 74", r["reason"])
        with self.assertRaises(ValueError):
            price_models.fixed_rate(75)

    def test_constant_cases_remain_available_for_comparison(self):
        s = price_models.fixed_rate(5, inflation_case="constant_market_2_23")
        self.assertEqual(s["inflation"][0], [0.0223] * 5)
        self.assertTrue(any("comparison case" in n for n in s["notes"]))
        with self.assertRaises(ValueError):
            price_models.fixed_rate(5, inflation_case="nonsense")

    def test_frozen_thresholds_wrapper_by_hand(self):
        # A made-up tax: 20% of everything above 10,000. Real income 20,000 at price level 2 is 40,000 in that year's dollars;
        # with the thresholds frozen it pays 0.2 x 30,000 = 6,000, which is 3,000 in 2026 dollars. Indexed, it would pay 0.2 x 10,000 = 2,000.
        def toy(f):
            total = 0.2 * max(f["wages"] - 10000.0, 0.0)
            return {"federal_income_tax": total, "additional_tax_early_withdrawal": 0.0, "state_tax": None, "total": total,
                    "carry_short_loss": f["carry_short_loss"], "carry_long_loss": 0.0, "detail": {"adjusted_gross_income": f["wages"]}}
        f = facts(wages=20000.0, carry_short_loss=500.0)
        out = retirement.engine._tax_in_nominal_dollars(toy, f, 2.0)
        self.assertAlmostEqual(out["total"], 3000.0, places=6)
        self.assertAlmostEqual(out["carry_short_loss"], 500.0, places=6)           # passed in and out in 2026 dollars
        self.assertAlmostEqual(out["detail"]["adjusted_gross_income"], 20000.0, places=6)
        self.assertAlmostEqual(retirement.engine._tax_in_nominal_dollars(toy, f, 1.0)["total"], 2000.0, places=6)

    def test_indexed_by_law_year_one_equal_and_ordered_between_the_other_two_modes(self):
        # RE-154: amounts fixed by statute (Social Security base amounts, NIIT, loss limit) shrink in 2026 dollars; indexed ones stay. A retiree with Social Security pays more than under all-indexed and less than under all-frozen.
        p, c = load("case_1_single_retiree")
        a = retirement.project(p, c, dict(REAL, last_age=100, tax_thresholds="indexed_with_inflation"))
        b = retirement.project(p, c, dict(REAL, last_age=100, tax_thresholds="indexed_by_law"))
        f = retirement.project(p, c, dict(REAL, last_age=100, tax_thresholds="frozen_2026"))
        self.assertAlmostEqual(a["path"][0]["tax_total"], b["path"][0]["tax_total"], places=6)       # price level 1.0 in year 1
        ta, tb, tf = (sum(x["tax_total"] for x in r["path"]) for r in (a, b, f))
        self.assertGreater(tb, ta)
        self.assertLess(tb, tf)
        self.assertTrue(any("indexed_by_law" in x for x in b["run_record"]["flags"]))

    def test_frozen_thresholds_change_nothing_in_year_one_and_raise_tax_later(self):
        p, c = load("case_2_working_couple", income=False)
        a = retirement.project(p, c, dict(REAL, last_age=52))
        b = retirement.project(p, c, dict(REAL, last_age=52, tax_thresholds="frozen_2026"))
        self.assertEqual(a["status"], "ok")
        self.assertAlmostEqual(a["path"][0]["tax_total"], b["path"][0]["tax_total"], places=6)     # price level 1.0 at the start of year 1
        self.assertGreater(b["path"][-1]["tax_total"], a["path"][-1]["tax_total"])                  # bracket creep in later years
        self.assertTrue(any("frozen at their 2026 amounts" in x for x in b["run_record"]["flags"]))


EDGE = {n: ROOT / "test_cases" / n for n in ("case_4_small_early_retired_couple_mixed_assets", "case_5_rich_single_concentrated_stocks",
                                              "case_6_couple_still_working_past_73", "case_7_early_retired_couple_crypto_gold_529_annuity")}


def run_edge(name):
    return retirement.project(retirement.load_json(EDGE[name] / "persona.json"), retirement.load_json(EDGE[name] / "ci.json"))


class EdgeCases(unittest.TestCase):
    """The four edge-case portfolios (test_cases/case_4 to case_7): they run to the end and show what they were built to show. Figures are worked by hand."""

    def test_small_couple_gets_four_percent_and_no_tax(self):
        #  (21 Nov 2026): Pennsylvania is approximated by default now (state_own_base_approximation); this test keeps its  meaning with the approximation off
        res = retirement.project(retirement.load_json(EDGE["case_4_small_early_retired_couple_mixed_assets"] / "persona.json"), retirement.load_json(EDGE["case_4_small_early_retired_couple_mixed_assets"] / "ci.json"), {"state_own_base_approximation": "off"})
        self.assertEqual(res["status"], "ok")
        first = res["path"][0]
        self.assertAlmostEqual(first["target_amount_after_tax"], 0.04 * 188000.0, 6)            # 7,520: the rate, not the 190,000 the persona says it needs
        self.assertAlmostEqual(first["withdrawn_from_portfolio_gross"], 7520.0, 3)
        self.assertEqual(first["tax_total"], 0.0)
        self.assertTrue(any("is 4% covered" in f for f in res["run_record"]["flags"]))
        self.assertTrue(any("state tax of PA is not computed" in f for f in res["run_record"]["flags"]))
        self.assertAlmostEqual(res["checks"]["need_covered_share"], 7520.0 / 190000.0, 9)

    def test_rich_single_has_no_state_tax_and_the_one_off_need(self):
        res = run_edge("case_5_rich_single_concentrated_stocks")
        self.assertEqual(res["status"], "ok")
        rows = res["path"]
        self.assertAlmostEqual(rows[0]["target_amount_after_tax"], 0.04 * 3113000.0, 6)         # 124,520: excluded wealth is inside the base
        self.assertAlmostEqual(rows[0]["withdrawn_from_portfolio_net"], 124520.0, 0)
        self.assertTrue(all(r["tax_state"] == 0 for r in rows))                                  # Alaska
        third = next(r for r in rows if r["year"] == 2029)
        self.assertAlmostEqual(third["target_amount_after_tax"], 124520.0 + 249000.0, 6)        # the medical need in year 3
        self.assertEqual(sum(r["shortfall"] for r in rows), 0.0)
        self.assertGreater(rows[0]["required_distribution"], 0.0)                               # aged 75: required distribution from the IRA

    def test_couple_working_past_73_still_takes_the_required_distribution(self):
        res = run_edge("case_6_couple_still_working_past_73")
        self.assertEqual(res["status"], "ok")
        first = res["path"][0]
        self.assertEqual(first["phase"], "accumulating")
        self.assertAlmostEqual(first["wages"], 289000.0 + 156000.0, 6)
        self.assertGreater(first["required_distribution"], 0.0)                                  # the SEP IRA and IRA must pay out although they work
        # self-employment tax by hand (RE-113): 289,000 x 0.9235 = 266,891.50 net earnings; old-age part 184,500 x 0.124 = 22,878.00 (the wage base);
        # Medicare part 266,891.50 x 0.029 = 7,739.85; together 30,617.85. The tax engine computes it; half of it is deducted from income.
        self.assertAlmostEqual(first["tax_self_employment"], 30617.85, 2)
        self.assertAlmostEqual(first["tax_total"], first["tax_federal"] + first["tax_self_employment"] + (first["tax_state"] or 0.0), 6)
        self.assertTrue(any("takes it as net profit" in f for f in res["run_record"]["flags"]))
        self.assertEqual(res["path"][2]["tax_self_employment"], 0.0)                              # retired from 81: no self-employment tax

    def test_early_retired_couple_with_many_asset_types(self):
        res = run_edge("case_7_early_retired_couple_crypto_gold_529_annuity")
        self.assertEqual(res["status"], "ok")
        first = res["path"][0]
        self.assertAlmostEqual(first["target_amount_after_tax"], 0.04 * 2358000.0 + 189000.0, 6)  # the rate plus the home repair of year 1
        self.assertAlmostEqual(first["withdrawn_from_portfolio_net"], first["target_amount_after_tax"], 0)
        self.assertTrue(any("collectible" in f for f in res["run_record"]["flags"]))
        self.assertEqual(sum(r["shortfall"] for r in res["path"]), 0.0)


class Converter(unittest.TestCase):
    def test_persona_fits_the_tax_engines_own_schema_without_conversion(self):
        #: the tax engine  schema is persona 0.12.0, the same as ours; the engine passes the record through unchanged.
        from jsonschema import Draft202012Validator
        schema = json.loads((ROOT / "tax_engine/Persona/schema/persona.schema.json").read_text(encoding="utf-8"))
        v = Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)
        for name in CASES:
            p, _ = load(name)
            self.assertEqual([e.message for e in v.iter_errors(p)], [], name)
            self.assertEqual(p["schema_version"], "0.12.0")

    def test_converter_only_adds_back_the_four_removed_fields(self):
        p, _ = load("case_1_single_retiree")
        out = persona_converter.persona_to_0_9(p, 100)
        self.assertEqual(out["retirement"]["horizon_age"], 100.0)
        self.assertIsNone(out["household"]["primary"]["life_expectancy_age"])
        self.assertIsNone(out["derived"]["funded_ratio"])
        out["retirement"].pop("horizon_age")
        out["household"]["primary"].pop("life_expectancy_age")
        out["derived"].pop("funded_ratio")
        out["derived"].pop("funded_label")
        out["schema_version"], out["unknown_fields"] = p["schema_version"], p["unknown_fields"]
        self.assertEqual(out, p)



class SpendingModes(unittest.TestCase):
    """ (RE-172): two independent spending modes. Case 1 is already withdrawing (age 79): required distribution 11,848.34, Social Security 52,000."""

    def first_withdrawal(self, settings, need=None, rate="keep", tax=False):
        p, c = load("case_1_single_retiree", income=False)
        if need is not None:
            p["retirement"]["income_need"] = need
        if rate != "keep":
            p["retirement"]["withdrawal_rate"] = rate
        r = retirement.project(p, c, dict({"tax_part": "real" if tax else "none", "last_age": 81}, **settings), flat_market())
        self.assertEqual(r["status"], "ok", r)
        return [x for x in r["path"] if x["phase"] == "withdrawing"]

    def test_the_default_is_the_rate_and_it_ignores_the_need(self):
        a = self.first_withdrawal({})
        b = self.first_withdrawal({"spending_mode": "withdrawal_rate"}, need={"annual_amount": 999999.0, "basis": "after_tax"})
        self.assertAlmostEqual(a[0]["target_amount_after_tax"], 22400.0, places=2)     # 4% of 560,000
        self.assertEqual([x["wealth_end"] for x in a], [x["wealth_end"] for x in b])

    def test_need_mode_pays_the_stated_amount_and_never_reads_the_rate(self):
        rows = self.first_withdrawal({"spending_mode": "income_need"}, need={"annual_amount": 30000.0, "basis": "after_tax"}, rate=0.10)
        self.assertEqual([round(x["target_amount_after_tax"], 2) for x in rows], [30000.0] * len(rows))   # same buying power every year

    def test_need_mode_after_tax_leaves_the_amount_after_tax(self):
        r = self.first_withdrawal({"spending_mode": "income_need"}, need={"annual_amount": 30000.0, "basis": "after_tax"}, tax=True)[0]
        self.assertAlmostEqual(r["withdrawn_from_portfolio_net"], 30000.0, delta=0.5)
        self.assertGreater(r["withdrawn_from_portfolio_gross"], 30000.0)

    def test_need_mode_pre_tax_withdraws_the_amount_before_tax(self):
        r = self.first_withdrawal({"spending_mode": "income_need"}, need={"annual_amount": 30000.0, "basis": "pre_tax"}, tax=True)[0]
        self.assertAlmostEqual(r["withdrawn_from_portfolio_gross"], 30000.0, places=2)
        self.assertGreater(r["tax_on_withdrawal"], 0.0)
        self.assertAlmostEqual(r["withdrawn_from_portfolio_net"], 30000.0 - r["tax_on_withdrawal"], delta=0.5)
        self.assertEqual(r["shortfall"], 0.0)

    def test_need_mode_needs_the_need_and_a_bad_mode_stops(self):
        p, c = load("case_1_single_retiree", income=False)
        p["retirement"]["income_need"] = {"annual_amount": None, "basis": "pre_tax"}
        r = retirement.project(p, c, {"tax_part": "none", "spending_mode": "income_need"}, flat_market(), check_inputs=False)   # the schema itself refuses a null
        self.assertEqual(r, {"status": "needs_input", "missing": ["/retirement/income_need/annual_amount"]})
        self.assertEqual(retirement.project(p, c, {"tax_part": "none", "spending_mode": "other"}, flat_market(), check_inputs=False)["status"], "stopped")


if __name__ == "__main__":
    unittest.main()

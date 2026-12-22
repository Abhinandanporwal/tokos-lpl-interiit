"""R2, R3, R7 (and R4/R5 below): unknown (null) contract fields, the one-contract-one-action rule, bands and flags. Cases follow the Q36 run (results/q36_unknown_paths)."""
import copy
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, HERE)

import gen  # noqa: E402
from test_annuity_branches import PI, case  # noqa: E402
from test_moves import TABLES  # noqa: E402
from transition.annuity import AnnuityCatalog  # noqa: E402
from transition.costs import CostBook, catalogue_year_max, unknown_exit_rate  # noqa: E402
from transition.engine import annuity_branches, blocked_annuities, cost, prepare, rank_annuity_targets, surrenderable_annuities  # noqa: E402
from transition.model import Config  # noqa: E402

EXCH = {"type": "annuity_exchange", "holding_id": "AN1H0", "product": "GUARDIAN_FTA", "guarantee_years": 5}


def build(mut=None, **kw):
    p, ci = case(**kw)
    a = [x for x in ci["accounts"] if x["account_id"] == "AN1"][0]
    if mut:
        mut(a, a["holdings"][0])
    return p, ci


def surrender(p, ci, cfg=None):
    prep = prepare(ci, p, [], cfg or Config(), tables=TABLES)
    return cost(prep, PI, bands=False, annuity="surrender_all")


def exchange(p, ci, cfg=None, **mv):
    prep = prepare(ci, p, [dict(EXCH, **mv)], cfg or Config(), tables=TABLES)
    return prep


def charge_of(prep):
    return sum(x["amount_usd"] for x in prep.moves_result.ledger if x["category"] == "surrender_charge")


class R2IncompleteExitTerms(unittest.TestCase):
    def test_the_seven_percent_is_the_highest_rate_in_our_annuity_data(self):
        cat = AnnuityCatalog()
        top = max(max(cat.schedule(k, st, y)[0] or [0]) for (k, st, y) in cat.rates)
        self.assertEqual(len(cat.rates), 1068)
        self.assertAlmostEqual(top, unknown_exit_rate())                        # derived from the data at load, not typed

    def test_case_c_anchor_date_null_charges_the_highest_rate_of_its_own_schedule_never_zero(self):
        p, ci = build(lambda a, h: h["exit_terms"].update(anchor_date=None))
        sur = surrender(p, ci)
        self.assertEqual(sur["status"], "ok", sur.get("infeasible_reason"))
        self.assertAlmostEqual(sur["by_category"]["surrender_charge"], 0.07 * 90000.0, places=2)          # 7% x (100,000 less the 10% free share)
        self.assertTrue(any(f.startswith("assumed:anchor date missing") for f in sur["flags"]), sur["flags"])
        self.assertAlmostEqual(charge_of(exchange(p, ci)), 0.07 * 90000.0, places=2)                       # the exchange pays it too

    def test_case_d_schedule_empty_uses_the_seven_year_schedule_from_the_anchor(self):
        p, ci = build(lambda a, h: h["exit_terms"].update(schedule=[]))
        sur = surrender(p, ci)
        self.assertAlmostEqual(sur["by_category"]["surrender_charge"], 0.06 * 90000.0, places=2)          # contract year 4: the fixed-MVA catalogue's per-year maximum is 6%
        self.assertTrue(any(f.startswith("assumed:surrender schedule missing") for f in sur["flags"]))
        self.assertAlmostEqual(charge_of(exchange(p, ci)), 0.06 * 90000.0, places=2)

    def test_the_default_schedule_is_the_per_year_maximum_of_the_fixed_mva_catalogue_computed_independently_here(self):
        cat = AnnuityCatalog()
        per, longest, shapes = {}, 0, set()
        for (k, st, y) in cat.rates:
            s = cat.schedule(k, st, y)[0]
            if s:
                shapes.add(tuple(s))
                longest = max(longest, len(s))
                for i, r in enumerate(s):
                    per[i + 1] = max(per.get(i + 1, 0.0), r)
        self.assertEqual(longest, len(catalogue_year_max()))
        self.assertEqual([round(per[i + 1], 4) for i in range(longest)], [round(x, 4) for x in catalogue_year_max()])
        self.assertTrue(all(a >= b for a, b in zip(catalogue_year_max(), catalogue_year_max()[1:])))          # a maximum of declining schedules declines

    def test_anchor_known_schedule_empty_is_never_a_silent_zero_in_any_contract_year(self):
        # valuation date of the hand cases is 2026-11-07: anchors chosen for contract years 5, 8, 9, 10 and 12; 10% free share of 100,000, so the base is 90,000
        ymax = catalogue_year_max()
        expect = {"2022-01-01": (5, ymax[4]), "2019-01-01": (8, ymax[7]), "2018-01-01": (9, ymax[8]), "2017-01-01": (10, ymax[9]), "2015-01-01": (12, 0.0)}       # the rates come from the catalogue, not from this file
        for anchor, (year, rate) in expect.items():
            p, ci = build(lambda a, h, anchor=anchor: h["exit_terms"].update(anchor_date=anchor, schedule=[], end_date=None))
            sur = surrender(p, ci)
            self.assertEqual(sur["status"], "ok", anchor)
            self.assertAlmostEqual(sur["by_category"].get("surrender_charge", 0.0), rate * 90000.0, places=2, msg="contract year %d" % year)
            self.assertTrue(any(f.startswith("assumed:surrender schedule") and ("year %d" % year) in f for f in sur["flags"]), (year, sur["flags"]))        # SAID, also when it is zero
        p, ci = build(lambda a, h: h["exit_terms"].update(anchor_date="2015-01-01", schedule=[], end_date="2031-01-01"))      # past every schedule, but a stated end date that has not passed
        self.assertAlmostEqual(surrender(p, ci)["by_category"]["surrender_charge"], catalogue_year_max()[-1] * 90000.0, places=2)

    def test_the_default_is_the_same_in_base_and_against_and_zero_in_favours(self):
        p, ci = build(lambda a, h: h["exit_terms"].update(anchor_date=None))
        got = {s: charge_of(exchange(p, ci, Config(scenario=s))) for s in ("favours", "base", "against")}
        self.assertEqual(got["favours"], 0.0)
        self.assertAlmostEqual(got["base"], got["against"])
        self.assertGreater(got["base"], 0.0)

    def test_with_no_schedule_and_no_anchor_the_generic_seven_percent_applies(self):
        def mut(a, h):
            h["exit_terms"].update(anchor_date=None, schedule=[], end_date="2031-01-01")
        p, ci = build(mut)
        self.assertAlmostEqual(surrender(p, ci)["by_category"]["surrender_charge"], 0.07 * 90000.0, places=2)

    def test_a_stated_end_date_that_has_passed_means_no_charge_and_no_assumption(self):
        p, ci = build(lambda a, h: h["exit_terms"].update(anchor_date=None, end_date="2020-01-01"))
        sur = surrender(p, ci)
        self.assertNotIn("surrender_charge", sur["by_category"])
        self.assertFalse(any(f.startswith("assumed:anchor date missing") for f in sur["flags"]))

    def test_complete_terms_are_unchanged_and_kind_none_on_a_deferred_annuity_is_an_unknown_schedule(self):
        p, ci = build()
        self.assertAlmostEqual(surrender(p, ci)["by_category"]["surrender_charge"], 4500.0, places=2)         # the Q36 baseline
        p, ci = build(lambda a, h: h.__setitem__("exit_terms", gen.exit_none()))
        sur = surrender(p, ci)
        self.assertGreater(sur["by_category"].get("surrender_charge", 0.0), 0.0)                                # R11 (D109, user 15 Nov): the schema cannot tell `none` from unknown, so it is priced as unknown, never as a silent $0
        self.assertTrue(any("records exit terms `none`" in f for f in sur["flags"]))

    def test_other_kinds_with_incomplete_terms_stay_flagged_not_assumed(self):
        et = {"kind": "redemption_fee", "applies_to": "sale", "anchor_date": None, "end_date": None, "schedule": [{"from_year": 1, "rate": 0.02}], "free_withdrawal_pct": None, "market_value_adjustment": None}
        self.assertEqual(CostBook.exit_rate(et, "2026-06-01"), (0.0, "exit_terms_incomplete: charge not costed"))
        self.assertEqual(CostBook.exit_rate(dict(et, kind="surrender_charge"), "2026-06-01")[0], 0.02)       # same terms, kind surrender_charge: the schedule's own maximum


class R3AnnuitisedUnknown(unittest.TestCase):
    def setUp(self):
        self.p, self.ci = build(lambda a, h: a["account_facts"]["annuity"].update(annuitised=None))

    def test_case_g_is_not_surrenderable_and_not_exchangeable_and_flagged(self):
        prep = prepare(self.ci, self.p, [], tables=TABLES)
        self.assertEqual(surrenderable_annuities(prep), [])
        r = cost(prep, PI, bands=False, annuity="surrender_all")
        self.assertEqual(r["status"], "ok")
        self.assertEqual(r["annuity_branch"]["surrender"], [])
        self.assertTrue(any(f.startswith("needs_input:annuitised unknown") for f in r["flags"]), r["flags"])
        self.assertAlmostEqual(r["kept_annuity_value"], 100000.0, places=2)                 # it stays, and its value is still counted for comparisons
        bad = cost(prep, PI, bands=False, annuity=["AN1H0"])
        self.assertEqual(bad["status"], "infeasible")
        ex = exchange(self.p, self.ci)
        self.assertEqual(ex.error["status"], "infeasible")
        self.assertIn("needs_input", ex.error["infeasible_reason"])

    def test_the_config_switch_runs_the_disclosed_alternative(self):
        cfg = Config(annuitised_unknown_as="accumulating")
        prep = prepare(self.ci, self.p, [], cfg, tables=TABLES)
        self.assertEqual(surrenderable_annuities(prep), ["AN1H0"])
        r = cost(prep, PI, bands=False, annuity="surrender_all")
        self.assertEqual(r["annuity_branch"]["surrender"], ["AN1H0"])
        self.assertTrue(any("treated as ACCUMULATING" in f for f in r["flags"]))
        self.assertIsNone(exchange(self.p, self.ci, cfg).error)

    def test_known_values_are_unchanged(self):
        for known, movable in ((False, True), (True, False)):
            p, ci = build(lambda a, h, k=known: a["account_facts"]["annuity"].update(annuitised=k))
            self.assertEqual(bool(surrenderable_annuities(prepare(ci, p, [], tables=TABLES))), movable)


class R7OneContractOneAction(unittest.TestCase):
    def test_the_q39_case_exchange_then_surrender_is_refused_with_the_reason(self):
        p, ci = build()
        prep = exchange(p, ci)
        self.assertIsNone(prep.error)
        r = cost(prep, PI, bands=False, annuity="surrender_all")
        self.assertEqual(r["status"], "infeasible")
        self.assertIn("one contract, one action", r["infeasible_reason"])
        self.assertIn("AN1H0-X", r["infeasible_reason"])
        r = cost(prep, PI, bands=False, annuity=["AN1H0-X"])
        self.assertEqual(r["status"], "infeasible")
        legacy = cost(prepare(ci, p, [EXCH], Config(annuity_surrender=True), tables=TABLES), PI, bands=False)
        self.assertEqual(legacy["status"], "infeasible")                                                  # the legacy switch cannot bypass the rule

    def test_the_keep_branch_and_the_branch_list_are_unaffected(self):
        p, ci = build()
        prep = exchange(p, ci)
        self.assertEqual(blocked_annuities(prep).keys(), {"AN1H0-X"})
        self.assertEqual(cost(prep, PI, bands=False)["status"], "ok")
        self.assertEqual(surrenderable_annuities(prep), [])
        br = annuity_branches(prep, PI)
        self.assertEqual([b["status"] for b in br], ["ok"])                                               # only 'keep': nothing refused is enumerated

    def test_a_partial_exchange_does_not_exist(self):                                              # user 14 Nov (D89): too dynamic; an exchange moves the whole contract
        p, ci = build()
        for f in (0.4, 0.999, 1.5):
            prep = exchange(p, ci, fraction=f)
            self.assertIsNotNone(prep.error, f)
            self.assertIn("partial 1035 exchange is not offered", prep.error["infeasible_reason"])
        self.assertIsNone(exchange(p, ci, fraction=1.0).error)

    def test_another_contract_can_still_be_surrendered_next_to_an_exchange(self):
        p = case()[0]
        ci = gen.assemble_ci(p, [gen.hand_annuity_account("AN1", 100000.0, "2023-06-01", inv=70000.0), gen.hand_annuity_account("AN2", 80000.0, "2018-01-01", inv=50000.0),
                                 gen.mk_account("T1", "taxable_brokerage", "taxable", [gen.mk_holding("T1H1", "VTI", 100000.0, [gen.mk_lot("T1L1", 100000.0, 90000.0, "2019-01-01")])], gen.blocks())])
        prep = prepare(ci, p, [EXCH], tables=TABLES)
        self.assertIsNone(prep.error, prep.error)
        self.assertEqual(surrenderable_annuities(prep), ["AN2H0"])
        r = cost(prep, PI, bands=False, annuity=["AN2H0"])
        self.assertEqual(r["status"], "ok", r.get("infeasible_reason"))
        self.assertEqual(r["annuity_branch"]["surrender"], ["AN2H0"])


if __name__ == "__main__":
    unittest.main()

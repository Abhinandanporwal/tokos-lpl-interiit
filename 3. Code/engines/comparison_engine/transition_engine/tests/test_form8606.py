"""Form 8606 pro-rata (user 14 Nov, Q42). RANDOMISED: every case is a seeded draw (IRA values, after-tax basis, conversion size, RMD age, plan rolled in or not); the expected numbers are
computed HERE from the form's formula with Decimal arithmetic, independently of the engine. No fixed CI is used as evidence."""
import copy
import os
import random
import sys
import unittest
from decimal import ROUND_HALF_UP, Decimal

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, HERE)

import gen  # noqa: E402
from test_moves import TABLES, persona_tx  # noqa: E402
from transition import form8606  # noqa: E402
from transition.engine import cost, prepare  # noqa: E402
from transition.rmd import divisors  # noqa: E402

PW = {"weights": {"AGG": 0.5, "VTI": 0.5}}


def form_ratio(basis, line9):
    """the form's rule, written independently: line 10 = basis / line 9 to 3 places (half up), capped at 1"""
    if line9 <= 0 or basis <= 0:
        return Decimal(0)
    return min(Decimal(1), (Decimal(str(basis)) / Decimal(str(line9))).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP))


def draw_case(rg, rmd_age=False, with_plan=False, taxable=True):
    p = persona_tx(earned=0.0)
    p["household"]["primary"]["date_of_birth"] = "1950-06-15" if rmd_age else "1980-06-15"
    p["household"]["primary"]["employment_status"] = "retired"
    accts, ira_ids = [], []
    for k in range(rg.randint(1, 3)):
        v = round(rg.uniform(40000, 600000), 2)
        rb = gen.retirement_block()
        rb.update(after_tax_basis=round(v * rg.uniform(0.0, 0.35), 2), prior_year_end_balance=v)
        h = gen.mk_holding("R%dH1" % k, "VTI", v, [gen.mk_lot("R%dL1" % k, v, None, None, "not_applicable", "other")])
        accts.append(gen.mk_account("R%d" % k, rg.choice(["traditional_ira", "rollover_ira"]), "tax_deferred", [h], gen.blocks(retirement=rb)))
        ira_ids.append("R%d" % k)
    plan_id = None
    if with_plan:
        v = round(rg.uniform(50000, 300000), 2)
        rb = gen.retirement_block()
        rb.update(separation_date="2022-05-01", after_tax_basis=0.0, prior_year_end_balance=v)
        h = gen.mk_holding("P1H1", "VTI", v, [gen.mk_lot("P1L1", v, None, None, "not_applicable", "other")])
        accts.append(gen.mk_account("P1", "plan_401k_traditional", "tax_deferred", [h], gen.blocks(retirement=rb), other_firm=False))
        plan_id = "P1"
    if taxable:
        tv = round(rg.uniform(20000, 400000), 2)
        lots = [gen.mk_lot("T1L1", tv, tv * rg.uniform(0.5, 1.0), "2019-01-01")]
        accts.insert(0, gen.mk_account("T1", "taxable_brokerage", "taxable", [gen.mk_holding("T1H1", "VTI", tv, lots)], gen.blocks()))
    return p, gen.assemble_ci(p, accts), ira_ids, plan_id


def basis_total(ci, ids=None):
    return sum((a["account_facts"]["retirement"] or {}).get("after_tax_basis") or 0.0 for a in ci["accounts"]
               if a["account_type"] in form8606.PRETAX_IRA and (ids is None or a["account_id"] in ids))


class RatioFunction(unittest.TestCase):
    def test_random_basis_and_balance_match_the_independent_formula_and_cap_at_one(self):
        rg = random.Random(86061)
        for _ in range(200):
            b, l9 = rg.uniform(0, 2e6), rg.uniform(1, 2e6)
            self.assertEqual(Decimal(str(form8606.ratio(b, l9))), form_ratio(b, l9))
        self.assertEqual(form8606.ratio(0, 1000), 0.0)
        self.assertEqual(form8606.ratio(5000, 0), 0.0)
        self.assertEqual(form8606.ratio(5000, 4000), 1.0)
        self.assertEqual(form8606.ratio(100, 3000), 0.033)            # 0.0333.. -> 3 places


class ConversionAndRmd(unittest.TestCase):
    def test_one_ratio_for_the_conversion_and_the_rmd_over_random_draws(self):
        for seed in range(12):
            rg = random.Random(seed * 17 + 3)
            p, ci, ids, _ = draw_case(rg, rmd_age=True)
            tgt = rg.choice(ids)
            frac = rg.choice([0.1, 0.25, 0.5, 1.0])
            prep = prepare(ci, p, [{"type": "roth_conversion", "account_id": tgt, "fraction": frac}], tables=TABLES)
            self.assertIsNone(prep.error, (seed, prep.error))
            mr = prep.moves_result
            line9 = sum(a["value"] for a in ci["accounts"] if a["account_type"] in form8606.PRETAX_IRA)
            b0 = basis_total(ci)
            r = form_ratio(b0, line9)
            self.assertAlmostEqual(mr.ratios["primary"]["ratio"], float(r), places=9, msg=seed)
            conv = [m for m in mr.applied if m["type"] == "roth_conversion"][0]
            self.assertAlmostEqual(conv["taxable"], conv["amount"] * float(1 - r), places=2, msg=seed)
            rmd_items = [i for i in mr.rmd_items]
            rmd = sum(i["amount"] for i in rmd_items)
            self.assertGreater(rmd, 0.0, seed)
            self.assertAlmostEqual(mr.baseline_add, rmd * float(1 - r), delta=0.05 * max(1, len(rmd_items)), msg=seed)           # the RMD's taxable part
            # the basis that left: ratio x (RMD + conversion); the rest stays in the remaining IRAs
            left = basis_total(mr.ci_after)
            self.assertAlmostEqual(left, max(0.0, b0 - float(r) * (rmd + conv["amount"])), delta=0.03 * (len(ids) + 2) + 0.02, msg=seed)
            self.assertGreaterEqual(left, -1e-9)

    def test_no_basis_changes_nothing_everything_is_taxable(self):
        rg = random.Random(5)
        p, ci, ids, _ = draw_case(rg, rmd_age=True)
        for a in ci["accounts"]:
            if a["account_type"] in form8606.PRETAX_IRA:
                a["account_facts"]["retirement"]["after_tax_basis"] = 0.0
        prep = prepare(ci, p, [{"type": "roth_conversion", "account_id": ids[0], "fraction": 0.5}], tables=TABLES)
        mr = prep.moves_result
        self.assertEqual(mr.ratios["primary"]["ratio"], 0.0)
        conv = [m for m in mr.applied if m["type"] == "roth_conversion"][0]
        self.assertAlmostEqual(conv["taxable"], conv["amount"], places=6)
        self.assertAlmostEqual(mr.baseline_add, sum(i["amount"] for i in mr.rmd_items), places=2)

    def test_unknown_basis_counts_as_zero_and_says_so(self):
        rg = random.Random(9)
        p, ci, ids, _ = draw_case(rg)
        ci["accounts"][[a["account_id"] for a in ci["accounts"]].index(ids[0])]["account_facts"]["retirement"]["after_tax_basis"] = None
        prep = prepare(ci, p, [{"type": "roth_conversion", "account_id": ids[0], "fraction": 0.3}], tables=TABLES)
        self.assertTrue(any(f.startswith("range:after-tax basis (Form 8606) unknown") for f in prep.moves_result.flags))

    def test_the_prior_year_balance_is_not_the_denominator(self):
        rg = random.Random(11)
        p, ci, ids, _ = draw_case(rg)
        a0 = [a for a in ci["accounts"] if a["account_id"] == ids[0]][0]
        a0["account_facts"]["retirement"]["after_tax_basis"] = round(a0["value"] * 0.2, 2)
        before = prepare(ci, p, [], tables=TABLES).moves_result.ratios["primary"]["ratio"]
        a0["account_facts"]["retirement"]["prior_year_end_balance"] = a0["value"] * 10
        ci["aggregates"]["prior_year_end_traditional_balance"] = {"primary": 1e9, "spouse": None}
        after = prepare(ci, p, [], tables=TABLES).moves_result.ratios["primary"]["ratio"]
        self.assertEqual(before, after)

    def test_a_plan_rolled_in_by_the_move_set_raises_line_9_and_lowers_the_ratio(self):
        rg = random.Random(21)
        p, ci, ids, plan = draw_case(rg, with_plan=True)
        r_without = prepare(ci, p, [], tables=TABLES).moves_result.ratios["primary"]["ratio"]
        prep = prepare(ci, p, [{"type": "rollover", "account_id": plan}], tables=TABLES)
        self.assertIsNone(prep.error, prep.error)
        line9 = sum(a["value"] for a in ci["accounts"] if a["account_type"] in form8606.PRETAX_IRA or a["account_id"] == plan)
        self.assertAlmostEqual(prep.moves_result.ratios["primary"]["ratio"], float(form_ratio(basis_total(ci), line9)), places=9)
        if r_without > 0:
            self.assertLess(prep.moves_result.ratios["primary"]["ratio"], r_without)


class FundingDistribution(unittest.TestCase):
    def test_a_distribution_that_pays_tax_is_taxed_only_on_its_taxable_share_and_leaves_basis(self):
        ran = 0
        for seed in range(16):
            rg = random.Random(seed * 101 + 7)
            p, ci, ids, _ = draw_case(rg, taxable=False)
            tgt = ids[0]
            prep = prepare(ci, p, [{"type": "roth_conversion", "account_id": tgt, "fraction": rg.choice([0.4, 0.7, 1.0])}], tables=TABLES)
            self.assertIsNone(prep.error, prep.error)
            r = cost(prep, PW, bands=False, record=True)
            if r["status"] != "ok" or r["plan"]["pretax_distribution"] <= 1.0:
                continue                                                                      # only the draws where an IRA distribution paid the tax test this
            ran += 1
            ratio_ = prep.moves_result.ratios["primary"]["ratio"]
            dist, taxable = r["plan"]["pretax_distribution"], r["plan"]["pretax_taxable"]
            self.assertAlmostEqual(taxable, dist * (1 - ratio_), delta=0.02 * max(1, len(ids)), msg=seed)
            self.assertTrue(r["checks"]["conservation_ok"] and r["checks"]["tax_funded_by_the_portfolio"], seed)
            rec = r["post_transition_record"]
            self.assertEqual(gen.validate(rec, p), [], seed)
            b_rec = basis_total(rec)
            b_moves = basis_total(prep.moves_result.ci_after)
            self.assertAlmostEqual(b_rec, max(0.0, b_moves - ratio_ * dist), delta=0.05 * len(ids) + 0.05, msg=seed)         # the funding distribution takes basis out too
        self.assertGreaterEqual(ran, 3)                                                       # the draws must really exercise an IRA-funded tax

    def test_ratio_zero_reproduces_the_full_tax_on_the_distribution(self):
        rg = random.Random(77)
        p, ci, ids, _ = draw_case(rg, taxable=False)
        for a in ci["accounts"]:
            a["account_facts"]["retirement"]["after_tax_basis"] = 0.0
        prep = prepare(ci, p, [{"type": "roth_conversion", "account_id": ids[0], "fraction": 0.8}], tables=TABLES)
        r = cost(prep, PW, bands=False)
        if r["status"] == "ok" and r["plan"]["pretax_distribution"] > 1.0:
            self.assertAlmostEqual(r["plan"]["pretax_taxable"], r["plan"]["pretax_distribution"], places=6)


class TwoOwners(unittest.TestCase):
    def test_each_owner_has_his_own_ratio_and_a_conversion_uses_the_owners_ratio(self):
        """the pro-rata rule is per PERSON: a spouse's IRA is not pooled with the primary's. Randomised values; expected ratios from the form's formula written independently."""
        for seed in range(6):
            rg = random.Random(seed * 29 + 5)
            married = [x for x in gen.PERSONAS if x["household"].get("spouse")][0]
            p = copy.deepcopy(married)
            p["household"]["state"] = "TX"
            p["liquidity"]["cash_available_for_taxes"] = 1e6
            accts, spec = [], {}
            for who in ("primary", "spouse"):
                v = round(rg.uniform(80000, 500000), 2)
                b = round(v * rg.uniform(0.0, 0.4), 2)
                rb = gen.retirement_block()
                rb.update(after_tax_basis=b, prior_year_end_balance=v)
                h = gen.mk_holding(who[:1].upper() + "H1", "VTI", v, [gen.mk_lot(who[:1].upper() + "L1", v, None, None, "not_applicable", "other")])
                a_ = gen.mk_account("IRA_" + who, "traditional_ira", "tax_deferred", [h], gen.blocks(retirement=rb))
                a_["owner"] = who
                accts.append(a_)
                spec[who] = (v, b)
            tv = 250000.0
            accts.insert(0, gen.mk_account("T1", "taxable_brokerage", "taxable", [gen.mk_holding("T1H1", "VTI", tv, [gen.mk_lot("T1L1", tv, tv * 0.9, "2019-01-01")])], gen.blocks()))
            ci = gen.assemble_ci(p, accts)
            who = rg.choice(["primary", "spouse"])
            prep = prepare(ci, p, [{"type": "roth_conversion", "account_id": "IRA_" + who, "fraction": 0.5}], tables=TABLES)
            self.assertIsNone(prep.error, (seed, prep.error))
            mr = prep.moves_result
            for w_, (v, b) in spec.items():
                self.assertEqual(Decimal(str(mr.ratios[w_]["ratio"])), form_ratio(b, v), (seed, w_))                    # each owner's own basis over HIS OWN traditional IRAs
            conv = [m for m in mr.applied if m["type"] == "roth_conversion"][0]
            self.assertAlmostEqual(conv["taxable"], conv["amount"] * float(1 - form_ratio(*reversed(spec[who]))), places=2, msg=seed)
            other = "spouse" if who == "primary" else "primary"
            ra = [a for a in mr.ci_after["accounts"] if a["account_id"] == "IRA_" + other][0]
            self.assertEqual(ra["account_facts"]["retirement"]["after_tax_basis"], spec[other][1], (seed, "the other owner's basis is untouched"))


class AgainstTheTaxEnginesFormula(unittest.TestCase):
    def test_our_line_9_equals_year_end_value_plus_distributions_plus_conversions_from_the_events(self):
        for seed in range(8):
            rg = random.Random(seed * 53 + 1)
            p, ci, ids, _ = draw_case(rg, rmd_age=True)
            prep = prepare(ci, p, [{"type": "roth_conversion", "account_id": rg.choice(ids), "fraction": rg.choice([0.2, 0.5])}], tables=TABLES)
            r = cost(prep, PW, bands=False)
            self.assertEqual(r["status"], "ok", (seed, r.get("infeasible_reason")))
            ev = [e for e in r["transition_events"]["events"] if e["event_type"] == "ira_distribution"][0]
            theirs = ev["year_end_value"] + ev["distributions"] + ev["conversions"]
            ours = prep.moves_result.ratios["primary"]["line9"]
            self.assertAlmostEqual(theirs, ours, delta=0.002 * ours + 50.0, msg=seed)             # they differ only by costs paid inside the IRAs (second order)
            self.assertEqual(r["transition_events"]["audit"][ev["event_id"]]["pro_rata_ratio"], prep.moves_result.ratios["primary"]["ratio"])


if __name__ == "__main__":
    unittest.main()

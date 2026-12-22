"""R8: handover to the annual tax engine. The post-transition record never changes `distributions_taken_this_year`; `transition_events` lists what the transition did in the tax engine's
event vocabulary (ONE ira_distribution per owner, with the RMD, the tax-funding distribution and the Roth conversion labelled inside it). The tax engine itself was NOT run."""
import copy
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, HERE)

import gen  # noqa: E402
from test_annuity_branches import PI, case  # noqa: E402
from test_moves import TABLES, persona_tx, taxable_acct  # noqa: E402
from transition.engine import cost, prepare  # noqa: E402

COMMON = {"event_id", "event_type", "owner_id", "account_id", "effective_date", "sequence", "provenance", "note"}
# the keys the tax engine's ledger ACCEPTS (it rejects any other): copied on 14 Nov 2026 from tax_engine_v1 annual_tax/transactions.py (EXTRA), retirement.py (IRA_KEYS, ROTH_KEYS), annuity.py (KEYS).
# If that engine changes, this table must be refreshed from it.
GRAMMAR = {"ira_distribution": COMMON | {"distributions", "conversions", "year_end_value", "basis", "has_current_year_nondeductible_contribution"},
           "roth_distribution": COMMON | {"gross_amount", "taxable_part"},
           "annuity_withdrawal": COMMON | {"kind", "amount_received", "contract_value_before", "investment_in_contract_before"},
           "annuity_surrender": COMMON | {"amount_received", "investment_in_contract_before"},
           "annuity_exchange": COMMON | {"to_account_id", "investment_in_contract_before", "direct_exchange", "partial"},
           "sale": COMMON | {"asset_id", "units", "gross_proceeds", "eligible_selling_cost"}}
REQUIRED = {"ira_distribution": {"distributions", "conversions", "year_end_value", "basis"}, "roth_distribution": {"gross_amount", "taxable_part"},
            "annuity_withdrawal": {"amount_received", "contract_value_before", "investment_in_contract_before"}, "annuity_surrender": {"amount_received", "investment_in_contract_before"},
            "annuity_exchange": {"to_account_id", "investment_in_contract_before"}, "sale": {"asset_id", "units", "gross_proceeds"}}
PW = {"weights": {"AGG": 0.5, "VTI": 0.5}}


def ira_case(dob="1952-03-15", ira=400000.0, taxable=0.0, basis=0.0, dist_taken=0.0, roth_amount=200000.0):
    p = persona_tx(earned=0.0)
    p["household"]["primary"]["date_of_birth"] = dob
    p["household"]["primary"]["employment_status"] = "retired"
    rb = gen.retirement_block()
    rb.update(prior_year_end_balance=ira, rmd_taken_this_year=None, distributions_taken_this_year=dist_taken, after_tax_basis=basis)
    h = gen.mk_holding("R1H1", "VTI", ira, [gen.mk_lot("R1L1", ira, None, None, "not_applicable", "other")])
    accts = [gen.mk_account("R1", "traditional_ira", "tax_deferred", [h], gen.blocks(retirement=rb))]
    if taxable:
        accts.insert(0, taxable_acct("A1", taxable))
    ci = gen.assemble_ci(p, accts)
    moves = [{"type": "roth_conversion", "account_id": "R1", "amount": roth_amount}] if roth_amount else []
    return p, ci, moves


class RecordLeavesDistributionsAlone(unittest.TestCase):
    def test_distributions_taken_this_year_is_never_written_but_the_rmd_counter_moves(self):
        p, ci, moves = ira_case(dist_taken=1234.0)
        prep = prepare(ci, p, moves, tables=TABLES)
        self.assertIsNone(prep.error, prep.error)
        r = cost(prep, PW, bands=False, record=True)
        self.assertEqual(r["status"], "ok", (r.get("infeasible_reason"), r.get("checks")))
        self.assertGreater(r["plan"]["pretax_distribution"], 1000.0)                      # no taxable money: the tax was paid by a pre-tax distribution
        rec = r["post_transition_record"]
        self.assertEqual(gen.validate(rec, p), [])
        r1 = [a for a in rec["accounts"] if a["account_id"] == "R1"][0]["account_facts"]["retirement"]
        self.assertEqual(r1["distributions_taken_this_year"], 1234.0)                       # the input value, untouched
        self.assertAlmostEqual(r1["rmd_taken_this_year"], 400000.0 / 25.5, places=2)       # the RMD counter IS updated
        for a in rec["accounts"]:
            ret = (a["account_facts"] or {}).get("retirement")
            if ret and a["account_id"] != "R1":
                self.assertEqual(ret["distributions_taken_this_year"], 0.0, a["account_id"])


class OneMergedIraEventPerOwner(unittest.TestCase):
    def setUp(self):
        self.p, self.ci, self.moves = ira_case()
        self.prep = prepare(self.ci, self.p, self.moves, tables=TABLES)
        self.r = cost(self.prep, PW, bands=False, record=True)
        self.ev = self.r["transition_events"]

    def test_one_event_with_the_three_amounts_labelled_inside_it(self):
        self.assertEqual(self.r["status"], "ok", self.r.get("infeasible_reason"))
        ira = [e for e in self.ev["events"] if e["event_type"] == "ira_distribution"]
        self.assertEqual(len(ira), 1)                                                      # a second one for the same owner and year would raise `duplicate_aggregate`
        e = ira[0]
        rmd = 400000.0 / 25.5
        fund = self.r["plan"]["pretax_distribution"]
        self.assertAlmostEqual(e["conversions"], 200000.0, places=2)
        self.assertAlmostEqual(e["distributions"], rmd + fund, delta=0.02)
        a = self.ev["audit"][e["event_id"]]
        comp = {c["label"]: c for c in a["components_of_distributions"]}
        self.assertAlmostEqual(comp["rmd"]["amount"], rmd, places=2)
        self.assertIn("annual tax engine", comp["rmd"]["tax_owner"])
        self.assertAlmostEqual(comp["tax_funding_distribution"]["amount"], fund, delta=0.02)
        self.assertIn("this engine", comp["tax_funding_distribution"]["tax_owner"])
        self.assertAlmostEqual(a["roth_conversions"][0]["amount"], 200000.0, places=2)
        self.assertEqual(e["owner_id"], "primary")
        self.assertTrue(a["proxies"])                                                      # year_end_value is a proxy and says so

    def test_year_end_value_is_the_post_transition_value_of_the_owners_traditional_iras(self):
        e = [x for x in self.ev["events"] if x["event_type"] == "ira_distribution"][0]
        rec = self.r["post_transition_record"]
        rec_value = sum(a["value"] for a in rec["accounts"] if a["account_type"] in ("traditional_ira", "rollover_ira", "sep_ira", "simple_ira"))
        self.assertAlmostEqual(e["year_end_value"], rec_value, delta=0.05)

    def test_the_basis_is_the_input_basis_and_unknown_is_zero_and_said_so(self):
        p, ci, moves = ira_case(basis=20000.0)
        e = [x for x in cost(prepare(ci, p, moves, tables=TABLES), PW, bands=False)["transition_events"]["events"] if x["event_type"] == "ira_distribution"][0]
        self.assertEqual(e["basis"], 20000.0)
        p, ci, moves = ira_case(basis=0.0)
        ci["accounts"][0]["account_facts"]["retirement"]["after_tax_basis"] = None
        ev = cost(prepare(ci, p, moves, tables=TABLES), PW, bands=False)["transition_events"]
        e = [x for x in ev["events"] if x["event_type"] == "ira_distribution"][0]
        self.assertEqual(e["basis"], 0.0)
        self.assertTrue(any("after_tax_basis unknown" in x for x in ev["audit"][e["event_id"]]["proxies"]))

    def test_the_conversion_taxable_part_matches_the_tax_engines_form_8606_formula_when_the_basis_is_zero(self):
        from decimal import ROUND_HALF_UP, Decimal
        e = [x for x in self.ev["events"] if x["event_type"] == "ira_distribution"][0]
        line9 = Decimal(str(e["year_end_value"])) + Decimal(str(e["distributions"])) + Decimal(str(e["conversions"]))
        ratio = min(Decimal(1), (Decimal(str(e["basis"])) / line9).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP))
        taxable_theirs = Decimal(str(e["conversions"])) * (1 - ratio)
        ours = [m for m in self.r["moves"]["applied"] if m["type"] == "roth_conversion"][0]["taxable"]
        self.assertAlmostEqual(float(taxable_theirs), ours, places=2)

    def test_no_ira_event_when_nothing_was_distributed_or_converted(self):
        p, ci, _ = ira_case(dob="1962-03-15", taxable=100000.0, roth_amount=0)
        ev = cost(prepare(ci, p, [], tables=TABLES), PW, bands=False)["transition_events"]
        self.assertFalse(any(e["event_type"] == "ira_distribution" for e in ev["events"]))


class PlanRmdIsNotAnIraDistribution(unittest.TestCase):
    def test_a_separated_plan_at_rmd_age_is_listed_as_not_listed_and_stays_out_of_the_ira_event(self):
        p, ci, moves = ira_case()
        rb = gen.retirement_block()
        rb.update(separation_date="2022-05-01", prior_year_end_balance=200000.0)
        h = gen.mk_holding("P1H1", "VTI", 200000.0, [gen.mk_lot("P1L1", 200000.0, None, None, "not_applicable", "other")])
        plan = gen.mk_account("P1", "plan_401k_traditional", "tax_deferred", [h], gen.blocks(retirement=rb), other_firm=True)
        accts = [copy.deepcopy(a) for a in ci["accounts"]] + [plan]
        ci2 = gen.assemble_ci(p, accts)
        prep = prepare(ci2, p, moves, tables=TABLES)
        self.assertIsNone(prep.error, prep.error)
        plan_rmd = [i for i in prep.moves_result.rmd_items if i["account_id"] == "P1"]
        self.assertEqual(len(plan_rmd), 1)                                                 # the plan's RMD IS due (separated, past the start age)
        ev = cost(prep, PW, bands=False)["transition_events"]
        self.assertTrue(any(f.startswith("not_listed:the RMD of") and "P1" in f and "plan_401k_traditional" in f for f in ev["flags"]), ev["flags"])
        e = [x for x in ev["events"] if x["event_type"] == "ira_distribution"][0]
        comp = ev["audit"][e["event_id"]]["components_of_distributions"]
        self.assertEqual({c["account_id"] for c in comp if c["label"] == "rmd"}, {"R1"})   # only the IRA's RMD is inside the IRA aggregate
        self.assertAlmostEqual(sum(c["amount"] for c in comp if c["label"] == "rmd"), 400000.0 / 25.5, places=2)
        self.assertNotIn("sequence", e)                                                    # the ledger's same-day order rule is all-or-none


class RothFundedTax(unittest.TestCase):
    def test_a_roth_account_that_pays_the_tax_is_a_roth_distribution_event_with_taxable_part_zero(self):
        p = persona_tx(earned=0.0, age_dob="1958-03-15")
        h = gen.mk_holding("R1H1", "VTI", 60000.0, [gen.mk_lot("R1L1", 60000.0, None, None, "not_applicable", "other")])
        ira = gen.mk_account("R1", "traditional_ira", "tax_deferred", [h], gen.blocks(retirement=gen.retirement_block()))
        h2 = gen.mk_holding("RR1", "VTI", 80000.0, [gen.mk_lot("RR1L", 80000.0, None, None, "not_applicable", "other")])
        roth = gen.mk_account("RO", "roth_ira", "tax_free", [h2], gen.blocks(roth={"first_contribution_year": 2010, "conversions": [], "distributions_this_year": {"amount": None, "taxable_part": None}}))
        ci = gen.assemble_ci(p, [ira, roth])
        prep = prepare(ci, p, [{"type": "roth_conversion", "account_id": "R1", "amount": 60000.0}], tables=TABLES)
        r = cost(prep, PI, bands=False)
        self.assertEqual(r["status"], "ok", r.get("infeasible_reason"))
        ev = r["transition_events"]
        rd = [e for e in ev["events"] if e["event_type"] == "roth_distribution"]
        self.assertTrue(rd)
        self.assertEqual(rd[0]["taxable_part"], 0.0)
        self.assertLessEqual(set(rd[0]), GRAMMAR["roth_distribution"])
        self.assertGreater(rd[0]["gross_amount"], 0.0)
        self.assertTrue(any("5-year clock" in x for x in ev["audit"][rd[0]["event_id"]]["proxies"]))


class EventsFollowTheGrammar(unittest.TestCase):
    def check(self, ev):
        for e in ev["events"]:
            t = e["event_type"]
            self.assertLessEqual(set(e), GRAMMAR[t], (t, set(e) - GRAMMAR[t]))                # nothing the tax engine's ledger would reject as an unknown key
            self.assertTrue(REQUIRED[t] <= set(e), (t, REQUIRED[t] - set(e)))
            self.assertIn(e["event_id"], ev["audit"])
            self.assertEqual(ev["audit"][e["event_id"]]["status"], "unverified_handover_draft")
        self.assertEqual(len({e["event_id"] for e in ev["events"]}), len(ev["events"]))

    def test_every_event_type_uses_only_grammar_keys(self):
        p, ci = case()
        prep = prepare(ci, p, [], tables=TABLES)
        seen = set()
        for ann in ("keep", "surrender_all"):
            ev = cost(prep, PI, bands=False, annuity=ann)["transition_events"]
            self.check(ev)
            seen |= {e["event_type"] for e in ev["events"]}
        prep = prepare(ci, p, [{"type": "annuity_exchange", "holding_id": "AN1H0", "product": "GUARDIAN_FTA", "guarantee_years": 5}], tables=TABLES)
        ev = cost(prep, PI, bands=False)["transition_events"]
        self.check(ev)
        seen |= {e["event_type"] for e in ev["events"]}
        p, ci, moves = ira_case()
        ev = cost(prepare(ci, p, moves, tables=TABLES), PW, bands=False)["transition_events"]
        self.check(ev)
        seen |= {e["event_type"] for e in ev["events"]}
        self.assertEqual(seen, {"annuity_surrender", "annuity_exchange", "ira_distribution", "sale"})                  # annuity_withdrawal is no longer produced (no partial surrender, D100)

    def test_the_annuity_events_give_the_taxable_amount_the_tax_engine_formulas_give(self):
        p, ci = case()
        prep = prepare(ci, p, [], tables=TABLES)
        full = cost(prep, PI, bands=False, annuity="surrender_all")["transition_events"]
        e = [x for x in full["events"] if x["event_type"] == "annuity_surrender"][0]
        self.assertAlmostEqual(e["amount_received"], 95500.0, places=2)                    # 100,000 less the 4,500 charge
        taxable_theirs = max(0.0, e["amount_received"] - e["investment_in_contract_before"])        # annuity.py: complete surrender: received less investment in contract
        self.assertAlmostEqual(taxable_theirs, full["audit"][e["event_id"]]["taxable_here"], places=2)
        self.assertAlmostEqual(taxable_theirs, 25500.0, places=2)
        # (a partial surrender / annuity_withdrawal event is no longer produced: D100)

    def test_an_exchange_event_is_always_a_whole_contract(self):                                      # no partial exchange exists (D89), which is also all the tax engine's ledger accepts
        p, ci = case()
        prep = prepare(ci, p, [{"type": "annuity_exchange", "holding_id": "AN1H0", "product": "GUARDIAN_FTA", "guarantee_years": 5}], tables=TABLES)
        ev = cost(prep, PI, bands=False)["transition_events"]
        e = [x for x in ev["events"] if x["event_type"] == "annuity_exchange"][0]
        self.assertFalse(e["partial"])
        self.assertTrue(ev["audit"][e["event_id"]]["emittable"])
        self.assertAlmostEqual(e["investment_in_contract_before"], 70000.0, places=2)

    def test_sales_carry_the_chosen_lots_and_say_when_they_cannot_be_emitted(self):
        p, ci = case()
        ev = cost(prepare(ci, p, [], tables=TABLES), PI, bands=False)["transition_events"]
        sales = [e for e in ev["events"] if e["event_type"] == "sale"]
        self.assertTrue(sales)
        s = sales[0]
        a = ev["audit"][s["event_id"]]
        self.assertIsNone(s["units"])                                                      # the CI lots carry no units
        self.assertFalse(a["emittable"])
        self.assertAlmostEqual(sum(x["amount"] for x in a["lot_allocation_chosen_by_this_engine"]), s["gross_proceeds"], delta=0.02)
        self.assertTrue(any("FIFO" in x for x in a["proxies"]))
        self.assertGreater(s["eligible_selling_cost"], 0.0)
        ci2 = copy.deepcopy(ci)
        for a_ in ci2["accounts"]:
            for h in a_["holdings"]:
                for l in h["lots"]:
                    l["units"] = l["market_value"] / 100.0
        ev2 = cost(prepare(ci2, p, [], tables=TABLES), PI, bands=False)["transition_events"]
        s2 = [e for e in ev2["events"] if e["event_type"] == "sale"][0]
        self.assertAlmostEqual(s2["units"], s2["gross_proceeds"] / 100.0, delta=0.01)
        self.assertTrue(ev2["audit"][s2["event_id"]]["emittable"])

    def test_the_events_never_enter_the_cost(self):
        p, ci = case()
        prep = prepare(ci, p, [], tables=TABLES)
        r = cost(prep, PI, bands=False, annuity="surrender_all")
        self.assertIn("transition_events", r)
        self.assertEqual(r["transition_events"]["status"], "unverified_handover_draft")
        self.assertIn("never emit", r["transition_events"]["purpose"])


if __name__ == "__main__":
    unittest.main()

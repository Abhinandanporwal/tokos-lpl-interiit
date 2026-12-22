""" (30 Nov 2026), T6 and T5 of the engine update plan: NEW annuity targets (income annuities in every option, QLAC, FIA / RILA) bought from an account or reached by a 1035 exchange, priced with the
SYNTHETIC annuity package. Needs LPL_ANNUITY_SYNTH_PKG and LPL_ANNUITY_SYNTH_DATA_ROOT (the tests marked so are skipped otherwise). The class `WithoutThePackage` proves nothing is invented without it."""
import copy
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, HERE)

import catalogue as C  # noqa: E402
import gen  # noqa: E402
from test_moves import TABLES, persona_tx  # noqa: E402
from transition import synth_link  # noqa: E402
from transition.engine import cost, prepare  # noqa: E402

KEEP = {k: gen.SYNTH_ENV.get(k) for k in ("LPL_ANNUITY_SYNTH_PKG", "LPL_ANNUITY_SYNTH_DATA_ROOT")}          # gen.py takes the variables out of the environment for the legacy tests
HAVE = all(KEEP.values())
PI = {"weights": {"VTI": 0.5, "AGG": 0.5}}


def setup_env(on):
    for k, v in KEEP.items():
        if on and v:
            os.environ[k] = v
        else:
            os.environ.pop(k, None)
    synth_link.reset()


def persona(age_dob="1965-05-20", spouse=False):
    p = persona_tx(age_dob=age_dob)
    p["liquidity"]["cash_available_for_taxes"] = 0.0
    if not spouse:
        p["household"].pop("spouse", None)
    return p


def persona_joint():
    p = copy.deepcopy([x for x in gen.PERSONAS if x["persona_id"] == "P06"][0])
    p["household"]["state"] = "TX"
    p["liquidity"]["cash_available_for_taxes"] = 0.0
    p["liquidity"]["needs"] = []
    return p


def case(extra=(), spouse=False, dob="1965-05-20"):
    p = persona_joint() if spouse else persona(dob, spouse)
    accts = [C.taxable("A1", [("VTI", [(150000.0, 0.6, 900)]), ("AGG", [(150000.0, 0.8, 900)])]), C.ira("A2", [("VTI", 300000.0)])] + list(extra)
    return p, C.ci_of(p, accts)


def buy(kind, amount=60000.0, src="A1", **kw):
    return dict({"type": "annuity_purchase", "kind": kind, "from_account_id": src, "amount": amount}, **kw)


def contract(prep, hold_type):
    accts = [a for a in prep.moves_result.ci_after["accounts"] if any(h["product_type"] == hold_type for h in a["holdings"])]
    return accts[-1]


@unittest.skipUnless(HAVE, "needs the package")
class IncomePurchase(unittest.TestCase):
    def setUp(self):
        setup_env(True)

    def run_move(self, mv, **kw):
        p, ci = case(**kw)
        prep = prepare(ci, p, [mv], tables=TABLES)
        return p, ci, prep

    def test_an_immediate_life_annuity_states_its_income_from_the_package_rate(self):
        p, ci, prep = self.run_move(buy("income", option="life_only"))
        self.assertIsNone(prep.error, prep.error)
        a = contract(prep, "income_annuity")
        an = a["account_facts"]["annuity"]
        self.assertEqual((an["annuity_type"], an["annuitised"], an["payout_option"]), ("immediate_income", True, "life_only"))
        S = synth_link.synth()
        rate = S.income.payout_rate(ci["valuation_date"], S.household(p, ci["valuation_date"]).primary_age, band="base", option="life_only", certain_years=0, cola=None, joint_age=None, survivor_pct=1.0, defer_years=0)
        self.assertAlmostEqual(an["annual_income_amount"], round(60000.0 * rate, 2), places=2)
        self.assertEqual(an["investment_in_contract"], 60000.0)
        self.assertEqual(a["account_type"], "annuity_nonqualified")
        self.assertTrue(any("synthetic" in f for f in prep.moves_result.flags))

    def test_the_post_transition_record_is_valid_and_wealth_is_conserved(self):
        p, ci, prep = self.run_move(buy("income", option="life_only"))
        r = cost(prep, PI, bands=False, record=True)
        self.assertEqual(r["status"], "ok", (r.get("infeasible_reason"), r.get("checks")))
        self.assertTrue(all(v for v in r["checks"].values() if isinstance(v, bool)), r["checks"])
        self.assertEqual(gen.validate(r["post_transition_record"], p), [])
        self.assertEqual(r["post_transition_record"]["schema_version"], "0.1.1")          # a record with a new contract is written as CI 0.1.1
        self.assertEqual(ci["schema_version"], "0.1.0")                                    # the input record is never touched
        self.assertEqual(r["moves_cost"], 0.0)

    def test_certain_years_cola_and_deferral_change_the_income_in_the_expected_direction(self):
        _, _, base = self.run_move(buy("income", option="life_only"))
        inc = lambda prep: contract(prep, "income_annuity")["account_facts"]["annuity"]["annual_income_amount"]
        _, _, cert = self.run_move(buy("income", option="life_with_period_certain", certain_years=10))
        _, _, cpi = self.run_move(buy("income", option="life_only", cola="cpi_linked"))
        _, _, dfd = self.run_move(buy("income", option="life_only", defer_years=10))
        self.assertLess(inc(cert), inc(base))                       # a guarantee costs income
        self.assertLess(inc(cpi), inc(base))                        # a CPI-linked income starts lower
        self.assertGreater(inc(dfd), inc(base))                     # waiting ten years pays more a year
        an = contract(dfd, "income_annuity")["account_facts"]["annuity"]
        self.assertEqual((an["annuity_type"], an["annuitised"]), ("deferred_income", False))
        self.assertAlmostEqual(an["income_start_age"], round(prep_age(dfd) + 10, 1), places=1)

    def test_a_joint_option_needs_a_spouse_and_pays_less_than_single(self):
        _, _, single = self.run_move(buy("income", option="joint_and_survivor"))
        self.assertIsNotNone(single.error)                          # no spouse in the persona: refused
        self.assertTrue(any("spouse" in str(single.error) for _ in [0]), single.error)
        p, ci = case(spouse=True)
        prep = prepare(ci, p, [buy("income", option="joint_and_survivor", survivor_pct=1.0)], tables=TABLES)
        life = prepare(ci, p, [buy("income", option="life_only")], tables=TABLES)
        self.assertIsNone(prep.error, prep.error)
        self.assertLess(contract(prep, "income_annuity")["account_facts"]["annuity"]["annual_income_amount"], contract(life, "income_annuity")["account_facts"]["annuity"]["annual_income_amount"])

    def test_a_qlac_is_bought_inside_an_ira_up_to_the_data_limit(self):
        _, _, ok = self.run_move(buy("income", amount=100000.0, src="A2", option="life_only", defer_years=15, qlac=True))
        self.assertIsNone(ok.error, ok.error)
        a = contract(ok, "income_annuity")
        self.assertEqual(a["account_type"], "annuity_qualified")
        self.assertTrue(a["account_facts"]["annuity"]["qualified"])
        _, _, over = self.run_move(buy("income", amount=211000.0, src="A2", option="life_only", defer_years=15, qlac=True))
        self.assertIsNotNone(over.error)
        self.assertIn("QLAC limit", str(over.error))
        _, _, taxable = self.run_move(buy("income", amount=50000.0, src="A1", option="life_only", defer_years=15, qlac=True))
        self.assertIsNotNone(taxable.error)
        _, _, immediate = self.run_move(buy("income", amount=50000.0, src="A2", option="life_only", defer_years=0, qlac=True))
        self.assertIsNotNone(immediate.error)

    def test_an_ira_purchase_is_untaxed_and_the_record_validates(self):
        p, ci, prep = self.run_move(buy("income", amount=80000.0, src="A2", option="life_only"))
        self.assertIsNone(prep.error, prep.error)
        r = cost(prep, PI, bands=False, record=True)
        self.assertEqual(r["status"], "ok", (r.get("infeasible_reason"), r.get("checks")))
        self.assertEqual(r["moves"]["tax"]["total"], 0.0)
        self.assertEqual(gen.validate(r["post_transition_record"], p), [])

    def test_bad_arguments_are_refused_with_a_reason(self):
        for mv in (buy("income", option="nonsense"), buy("income", option="period_certain"), buy("income", cola="weird"), buy("income", defer_years=-1), buy("income", amount=0.0), buy("income", src="A9")):
            _, _, prep = self.run_move(mv)
            self.assertIsNotNone(prep.error, mv)


def prep_age(prep):
    p = prep.persona
    S = synth_link.synth()
    return S.household(p, prep.ci["valuation_date"]).primary_age if hasattr(prep, "ci") else 65.0


@unittest.skipUnless(HAVE, "needs the package")
class IndexedPurchaseAndExchange(unittest.TestCase):
    def setUp(self):
        setup_env(True)

    def test_a_fia_purchase_states_the_package_terms_and_the_record_validates(self):
        p, ci = case()
        prep = prepare(ci, p, [buy("indexed", strategy="FIA_CAP_1Y")], tables=TABLES)
        self.assertIsNone(prep.error, prep.error)
        a = contract(prep, "indexed_annuity")
        an = a["account_facts"]["annuity"]
        self.assertEqual(an["annuity_type"], "fixed_indexed")
        self.assertEqual(an["indexed_terms"]["return_basis"], "synthetic_index_model")
        self.assertTrue(an["indexed_terms"]["return_modelled_from_data"])
        self.assertGreater(an["indexed_terms"]["cap"], 0.0)
        r = cost(prep, PI, bands=False, record=True)
        self.assertEqual(r["status"], "ok", (r.get("infeasible_reason"), r.get("checks")))
        self.assertEqual(gen.validate(r["post_transition_record"], p), [])

    def test_a_rila_has_a_buffer_or_floor_and_an_interim_value_limit_flag(self):
        p, ci = case()
        prep = prepare(ci, p, [buy("indexed", strategy="RILA_BUFFER10_1Y")], tables=TABLES)
        self.assertIsNone(prep.error, prep.error)
        an = contract(prep, "indexed_annuity")["account_facts"]["annuity"]
        self.assertEqual(an["annuity_type"], "index_linked")
        self.assertTrue(an["indexed_terms"]["buffer"] or an["indexed_terms"]["floor"] is not None)
        self.assertTrue(any("interim value of a RILA" in f for f in prep.moves_result.flags))

    def test_an_unknown_strategy_is_refused(self):
        p, ci = case()
        prep = prepare(ci, p, [buy("indexed", strategy="NOPE")], tables=TABLES)
        self.assertIsNotNone(prep.error)

    def test_a_1035_exchange_into_an_income_annuity_carries_the_basis_and_prices_the_exit(self):
        p = persona()
        ann = C.annuity("AN1", value=100000.0, issue_days=900, inv_ratio=0.7)
        ci = C.ci_of(p, [C.taxable("A1", [("VTI", [(150000.0, 0.6, 900)])]), ann])
        mv = {"type": "annuity_exchange", "kind": "income", "holding_id": ann["holdings"][0]["holding_id"], "option": "life_only"}
        prep = prepare(ci, p, [mv], tables=TABLES)
        self.assertIsNone(prep.error, prep.error)
        new = [a for a in prep.moves_result.ci_after["accounts"] if any(h["product_type"] == "income_annuity" for h in a["holdings"])]
        self.assertEqual(len(new), 1)
        an = new[0]["account_facts"]["annuity"]
        self.assertEqual(an["investment_in_contract"], 70000.0)                # the old contract's investment carries over
        self.assertLess(new[0]["value"], 100000.0)                              # the old contract's surrender charge came out of the premium
        self.assertTrue(any(l["category"] == "surrender_charge" for l in prep.moves_result.ledger))

    def test_a_1035_exchange_of_an_income_annuity_is_refused(self):
        p = persona()
        ann = C.annuity("AN1", value=100000.0, annuitised=True)
        ci = C.ci_of(p, [C.taxable("A1", [("VTI", [(150000.0, 0.6, 900)])]), ann])
        prep = prepare(ci, p, [{"type": "annuity_exchange", "kind": "income", "holding_id": ann["holdings"][0]["holding_id"], "option": "life_only"}], tables=TABLES)
        self.assertIsNotNone(prep.error)


class WithoutThePackage(unittest.TestCase):
    def setUp(self):
        setup_env(False)

    def tearDown(self):
        setup_env(True)

    def test_a_new_target_is_refused_not_invented(self):
        p, ci = case()
        prep = prepare(ci, p, [buy("income", option="life_only")], tables=TABLES)
        self.assertIsNotNone(prep.error)
        self.assertIn("synthetic annuity package", str(prep.error))

    def test_the_catalogue_purchase_still_works_without_the_package(self):
        p, ci = case()
        prep = prepare(ci, p, [{"type": "annuity_purchase", "from_account_id": "A1", "amount": 60000.0, "product": "GUARDIAN_FTA", "guarantee_years": 5}], tables=TABLES)
        self.assertIsNone(prep.error, prep.error)


if __name__ == "__main__":
    unittest.main()

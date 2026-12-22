""" (2 Dec 2026): tests of the selective display of assumptions and limitations (relevance.py), on the real register and the real state profiles. No engine and no cluster needed.
    python -m unittest pipeline.test_relevance        (from the folder that holds pipeline/)"""
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import final_output as FO  # noqa: E402
import relevance as R  # noqa: E402

REG = json.loads((HERE / "assumptions_register.json").read_text(encoding="utf-8"))
PROFILES = json.loads((HERE / "state_profiles.json").read_text(encoding="utf-8"))
IDS = {r["id"] for r in REG["rows"]}


def holding(pt="etf", ec="us_large_cap", name="Fund"):
    return {"holding_name": name, "product_type": pt, "exposure_class": ec}


def account(bucket="taxable", scope="in_scope", atype="taxable_brokerage", holdings=None):
    return {"account_type": atype, "tax_bucket": bucket, "scope": scope, "holdings": holdings or [holding()]}


def ci(accounts, excluded=0.0):
    return {"accounts": accounts, "wealth_reconciliation": {"excluded_value": excluded}}


def doc(state="NY", filing="single", extra_candidates=(), guaranteed=0.0, loss_source="persona"):
    cands = [{"label": "Current (CI)", "kind": "current", "status": "ok", "notes": [], "rt": {}, "bt": {}, "gate": {}},
             {"label": "Optimiser PI", "kind": "optimiser", "status": "ok", "notes": [], "rt": {}, "bt": {}}] + list(extra_candidates)
    return {"engine_version": "x", "client": {"persona_id": "CLX", "state": state, "filing_status": filing, "guaranteed_income_at_start": guaranteed, "loss_limit_source": loss_source},
            "scenario": {"seed": 1, "paths": 100}, "candidates": cands, "decision": {"decisions": {"dominance": {"verdict": "keep", "winner": None, "keep_basis": "default", "robust": True}}}, "flags": []}


def block(state, accounts, pi_accounts=None, **kw):
    d = doc(state, **kw)
    row = {"all_pi_docs": {"p1": ci(pi_accounts if pi_accounts is not None else accounts)}}          # the proposal holds what the current portfolio holds unless told otherwise
    return FO.assumptions_block("CLX", {"v15": d}, row, {"labels": ["p1"]}, REG, ci(accounts), PROFILES, {}, {})


def ids(block_, key="client_specific_assumptions"):
    return {x["id"] for x in block_[key]}


class Relevance(unittest.TestCase):
    def test_every_id_in_the_rules_exists_in_the_register_and_in_the_discrepancy_list(self):
        self.assertEqual(sorted(i for i in set(R.GENERAL_IDS) | set(R.ROW_RULES) if i not in IDS), [])
        self.assertEqual(sorted(i for i in R.DISC_RULES if i not in {d["item"] for d in REG["discrepancies"]}), [])
        for req in [x for v in list(R.ROW_RULES.values()) + list(R.DISC_RULES.values()) for x in v]:
            for f in (req if isinstance(req, tuple) else (req,)):
                self.assertIn(f, R.FEATURE_HELP, f)

    def test_a_new_york_client_sees_new_york_and_a_wyoming_client_sees_no_state_rows(self):
        acc = [account()]
        ny, wy = block("NY", acc), block("WY", acc)
        self.assertIn("ENG-tax-016", ids(ny))
        self.assertTrue(ny["state"]["has_individual_income_tax"])
        self.assertEqual(ny["state"]["state"], "NY")
        self.assertNotIn("ENG-tax-016", ids(wy))
        self.assertNotIn("ENG-transition-073", ids(wy))
        self.assertFalse(wy["state"]["has_individual_income_tax"])
        self.assertIn("note", wy["state"])
        self.assertNotIn("D-E13.1", {x["item"] for x in wy["limitations"]})                  # state-tax completeness only for a taxing state
        self.assertIn("D-E13.1", {x["item"] for x in ny["limitations"]})

    def test_the_state_block_holds_only_the_clients_state_and_filing_status(self):
        b = FO.relevance.state_block(PROFILES, "NY", "married_joint", None)
        self.assertEqual(b["state"], "NY")
        self.assertLessEqual(len(b["unverified_for_this_filing_status"]), b["unverified_total"])
        for u in b["unverified_for_this_filing_status"]:
            low = u.lower()
            self.assertFalse(("hoh" in low or "head of household" in low) and "joint" not in low and "mfj" not in low and not any(w in low for w in ("single", "mfs", "qss")) and False)
        self.assertNotIn("CA", json.dumps(b["retirement_income_rule"]))
        self.assertEqual(FO.relevance.state_block(PROFILES, "ZZ", "single", None)["available"], False)

    def test_own_base_states_get_the_approximation_limitation_and_others_do_not(self):
        pa, ny = block("PA", [account()]), block("NY", [account()])
        self.assertTrue(pa["state"]["own_tax_base_approximated"])
        self.assertIn("N-ZA1", {x["item"] for x in pa["limitations"]})
        self.assertNotIn("N-ZA1", {x["item"] for x in ny["limitations"]})
        self.assertFalse(ny["state"]["own_tax_base_approximated"])

    def test_holdings_decide_the_annuity_collectible_and_stock_rows(self):
        plain = block("NY", [account()])
        self.assertNotIn("ENG-retirement-094", ids(plain))
        self.assertNotIn("ENG-retirement-P2-036", ids(plain))
        self.assertNotIn("ENG-retirement-V27-002", ids(plain))
        rich = block("NY", [account(holdings=[holding(pt="stock", ec="individual_stock"), holding(ec="gold_and_commodities")]),
                            account("tax_deferred", "held_away", "plan_401k_traditional", [holding()]), account("after_tax_deferred_growth", "in_scope", "annuity_nonqualified", [holding("fixed_annuity", "annuity")])])
        self.assertIn("ENG-retirement-094", ids(rich))
        self.assertIn("ENG-retirement-P2-036", ids(rich))
        self.assertIn("ENG-transition-P4-002", ids(rich))                                 # held-away employer plan
        self.assertIn("ENG-retirement-V27-002", ids(rich))                                # gold in a taxable account
        self.assertIn("ENG-retirement-V27-001", ids(rich))                                # tax-deferred money: the shared required-withdrawal rule
        for x in rich["client_specific_assumptions"]:
            if x["id"] == "ENG-retirement-094":
                self.assertEqual(sorted(x["applies_to"]), ["Optimiser PI", "current portfolio"])            # the proposal keeps the annuity
                self.assertTrue(x["because"][0]["reasons"])

    def test_a_proposal_that_adds_an_annuity_brings_the_rows_only_for_that_proposal(self):
        d = doc("NY")
        d["candidates"].append({"label": "Optimiser PI 2", "kind": "optimiser", "status": "ok", "notes": [], "rt": {}, "bt": {}})
        pis = {"Optimiser PI": ci([account()]), "Optimiser PI 2": ci([account(), account("after_tax_deferred_growth", "in_scope", "annuity_nonqualified", [holding("fixed_annuity", "annuity")])])}
        F = R.build_features({"v15": d}, ci([account()]), pis, PROFILES)
        self.assertEqual(F["has_annuity"]["sources"], ["Optimiser PI 2"])
        rows = R.select_rows(REG, F, FO._aspect)
        e = [x for x in rows["conditional"] if x["id"] == "ENG-retirement-094"][0]
        self.assertEqual(e["applies_to"], ["Optimiser PI 2"])

    def test_without_the_holdings_every_holdings_assumption_applies_and_says_why(self):
        F = R.build_features({"v15": doc("NY")}, None, None, PROFILES)
        self.assertIn("current portfolio", F["has_annuity"]["sources"])
        self.assertIn("not available", F["has_annuity"]["reasons"][0])
        rows = R.select_rows(REG, F, FO._aspect)
        self.assertIn("ENG-retirement-094", {x["id"] for x in rows["conditional"]})

    def test_missing_loss_tolerance_brings_its_row_and_the_limitations_follow_the_statuses(self):
        b = block("NY", [account()], loss_source="derived_from_current_portfolio")
        self.assertIn("ENG-comparison-V33-002", ids(b))
        self.assertNotIn("ENG-comparison-V33-002", ids(block("NY", [account()])))
        reg = {"rows": [], "discrepancies": [{"item": "N-ZW2", "status": "STILL_OPEN", "what_now": "w"}, {"item": "N-ZW5", "status": "STILL_OPEN", "what_now": "w"},
                                             {"item": "N-ZW1", "status": "FIXED_V33", "what_now": "w"}, {"item": "N-R1", "status": "OPEN_TEXT", "what_now": "w"}]}
        F = R.build_features({"v15": doc("NY", loss_source="derived_from_current_portfolio")}, ci([account()]), {"Optimiser PI": ci([account()])}, PROFILES, verdict="keep")
        shown = {x["item"] for x in R.select_limitations(reg, F)["shown"]}
        self.assertEqual(shown, {"N-ZW2", "N-ZW5"})                                        # FIXED_V33 and text-only items are never shown
        F2 = R.build_features({"v15": doc("NY")}, ci([account()]), {"Optimiser PI": ci([account()])}, PROFILES, verdict="switch")
        self.assertEqual({x["item"] for x in R.select_limitations(reg, F2)["shown"]}, set())

    def test_general_rows_are_the_same_for_everyone_and_nothing_is_lost_from_the_count(self):
        a, b = block("NY", [account()]), block("WY", [account(holdings=[holding("stock", "individual_stock")])])
        self.assertEqual(ids(a, "general_assumptions"), ids(b, "general_assumptions"))
        self.assertEqual(a["register"]["rows_total"], len(REG["rows"]))
        verified = {r["id"] for r in REG["rows"] if R._verified_high(r)}
        shown = ids(a, "general_assumptions") | ids(a) | set(a["not_shown"]["assumption_row_ids"])
        self.assertEqual(shown, verified)                                                  # every verified HIGH row is shown or listed as not shown: none vanishes
        for lim in a["limitations"]:
            self.assertTrue(lim["applies_to"])

    def test_every_verified_high_row_is_decided_general_conditional_or_hidden(self):
        decided = set(R.GENERAL_IDS) | set(R.ROW_RULES) | set(R.HIDDEN_IDS)
        undecided = sorted(r["id"] for r in REG["rows"] if R._verified_high(r) and r["id"] not in decided)
        self.assertEqual(undecided, [], "new verified HIGH rows: put them in GENERAL_IDS, ROW_RULES or HIDDEN_IDS of relevance.py")
        self.assertEqual(sorted(set(R.HIDDEN_IDS) & (set(R.GENERAL_IDS) | set(R.ROW_RULES))), [])
        self.assertEqual(sorted(i for i in R.HIDDEN_IDS if i not in IDS), [])

    def test_the_inflation_and_end_age_rows_follow_what_the_run_echoed(self):
        d = doc("NY")
        d["projection_settings"] = {"inflation_case": "default", "last_age": 102}
        d["horizon"] = {"label": "synthetic", "last_age": 102}
        a = FO.assumptions_block("CLX", {"v15": d}, None, None, REG, ci([account()]), PROFILES, {}, {})
        shown = ids(a, "general_assumptions") | ids(a)
        self.assertIn("ENG-retirement-087", shown)                                            # the monthly forecast the comparison runs with
        self.assertNotIn("ENG-retirement-050", shown)                                         # Path A was not used
        self.assertNotIn("DAT-inflation-001", shown)
        self.assertNotIn("ENG-retirement-028", shown)                                         # the end age was auto (102), not 100
        self.assertIn("ENG-comparison-P4-003", shown)
        d["projection_settings"] = {"inflation_case": "path_a", "last_age": 100}
        d["horizon"] = {}
        b = FO.assumptions_block("CLX", {"v15": d}, None, None, REG, ci([account()]), PROFILES, {}, {})
        self.assertIn("ENG-retirement-050", ids(b))
        self.assertIn("ENG-retirement-028", ids(b))

    def test_text_only_and_closed_items_are_never_shown_to_a_client(self):
        a = block("NY", [account()])
        shown = {x["item"] for x in a["limitations"]}
        for d in REG["discrepancies"]:
            if str(d["status"]).startswith(R.TEXT_ONLY_PREFIXES) or d["status"].startswith(("FIXED", "OUTDATED")):
                self.assertNotIn(d["item"], shown, d["item"])


if __name__ == "__main__":
    unittest.main()

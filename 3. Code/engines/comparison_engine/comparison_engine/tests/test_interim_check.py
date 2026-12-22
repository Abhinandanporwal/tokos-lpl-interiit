""" (1 Dec 2026): the interim-value check. Stand-ins for the transition engine and for the comparison, so every branch is tested without a run:
  which proposals surrender an indexed contract, the CI with a quote entered, the re-priced proposals, and the decision logic (not triggered / same decision at every point / the decision changes / ends equal to the base).
Run: python -m unittest tests.test_interim_check   (from the comparison_engine folder)"""
import copy
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cmpengine import interim_check as IC  # noqa: E402


def contract(hid="H1", value=100000.0, **facts):
    an = {"annuity_type": "fixed_indexed", "annuitised": False, "interim_surrender_value": None}
    an.update(facts)
    return {"account_id": "A_" + hid, "account_facts": {"annuity": an}, "holdings": [{"holding_id": hid, "product_type": "indexed_annuity", "market_value": value}]}


def etf(value=50000.0):
    return {"account_id": "T1", "account_facts": {"annuity": None}, "holdings": [{"holding_id": "E1", "product_type": "etf", "market_value": value}]}


CI = {"valuation_date": "2026-11-07", "schema_version": "0.1.1", "accounts": [contract(), etf()]}


def record_without(hid):
    return {"accounts": [a for a in copy.deepcopy(CI["accounts"]) if not any(h["holding_id"] == hid for h in a["holdings"])]}


def cands(*recs):
    return [{"label": "Current (CI)", "record": CI}] + [{"label": "P%d" % (i + 1), "record": r} for i, r in enumerate(recs)]


class Detection(unittest.TestCase):
    def test_only_a_proposal_that_gives_the_contract_up_is_listed(self):
        got = IC.surrendering(CI, cands(record_without("H1"), copy.deepcopy(CI)))
        self.assertEqual(got, {"H1": [1]})

    def test_a_partly_surrendered_contract_counts(self):
        part = copy.deepcopy(CI)
        part["accounts"][0]["holdings"][0]["market_value"] = 40000.0
        self.assertEqual(IC.surrendering(CI, cands(part)), {"H1": [1]})

    def test_a_contract_with_a_quote_or_annuitised_or_not_indexed_is_not_exposed(self):
        quoted = copy.deepcopy(CI)
        quoted["accounts"][0]["account_facts"]["annuity"]["interim_surrender_value"] = 90000.0
        self.assertEqual(IC.surrendering(quoted, cands(record_without("H1"))), {})
        ann = copy.deepcopy(CI)
        ann["accounts"][0]["account_facts"]["annuity"]["annuitised"] = True
        self.assertEqual(IC.surrendering(ann, cands(record_without("H1"))), {})
        fixed = copy.deepcopy(CI)
        fixed["accounts"][0]["account_facts"]["annuity"]["annuity_type"] = "fixed"
        self.assertEqual(IC.surrendering(fixed, cands(record_without("H1"))), {})

    def test_a_candidate_without_a_record_is_skipped(self):
        c = cands(record_without("H1"))
        c.append({"label": "failed", "record": None})
        self.assertEqual(IC.surrendering(CI, c), {"H1": [1]})


class QuoteAndReprice(unittest.TestCase):
    def test_the_quote_is_entered_as_0_1_2_and_the_original_is_untouched(self):
        out = IC.with_quotes(CI, {"H1": 93123.456})
        an = out["accounts"][0]["account_facts"]["annuity"]
        self.assertEqual((out["schema_version"], an["interim_surrender_value"], an["interim_value_date"]), ("0.1.2", 93123.46, "2026-11-07"))
        self.assertIsNone(CI["accounts"][0]["account_facts"]["annuity"]["interim_surrender_value"])
        self.assertEqual(CI["schema_version"], "0.1.1")

    def test_only_the_named_contract_gets_the_quote(self):
        ci = copy.deepcopy(CI)
        ci["accounts"].append(contract("H2"))
        out = IC.with_quotes(ci, {"H1": 90000.0})
        self.assertEqual(out["accounts"][2]["account_facts"]["annuity"]["interim_surrender_value"], None)

    def test_the_proposals_that_surrender_are_priced_through_the_transition_engine(self):
        rec = record_without("H1")
        props = [{"label": "Optimiser PI", "record": rec, "plan": {"x": 1}}, {"label": "Advisor", "weights": {"VTI": 1.0}}, {"label": "Keeps", "record": copy.deepcopy(CI)}]
        out = IC.repriced(props, cands(rec, {}, copy.deepcopy(CI)), {"H1": [1, 2]})
        self.assertEqual((out[0]["price"], out[0]["plan"], out[0]["annuity"]), ("gateway", None, ["H1"]))
        self.assertEqual(out[1]["annuity"], ["H1"])
        self.assertNotIn("price", out[1])                                                               # weights are priced by the gateway anyway
        self.assertNotIn("annuity", out[2])
        self.assertEqual(props[0]["plan"], {"x": 1})                                                    # the originals are not changed


class Decision(unittest.TestCase):
    def setUp(self):
        self.keep_range = IC.range_of
        self.calls = []

    def tearDown(self):
        IC.range_of = self.keep_range

    def fake_compare(self, answers):
        it = iter(answers)

        def compare(persona, ci, props, settings, log=None):
            self.calls.append(copy.deepcopy(ci["accounts"][0]["account_facts"]["annuity"]["interim_surrender_value"]))
            v, w = next(it)
            return {"decision": {"selected": {"verdict": v, "winner": w}}}
        return compare

    def run_check(self, rng, answers, delivered=("switch", "P1"), proposals=None, c=None):
        IC.range_of = lambda persona, ci, hid: rng
        props = proposals or [{"label": "P1", "record": record_without("H1"), "plan": None}]
        return IC.run({}, CI, props, {"paths": 1}, c or cands(record_without("H1")), list(delivered), self.fake_compare(answers))

    def test_nothing_surrenders_no_check(self):
        out = IC.run({}, CI, [{"label": "P1", "record": copy.deepcopy(CI)}], {}, cands(copy.deepcopy(CI)), ["keep", "Current (CI)"], self.fake_compare([]))
        self.assertFalse(out["triggered"])
        self.assertEqual(self.calls, [])

    def test_a_surrender_without_a_range_is_said_not_invented(self):
        out = self.run_check(None, [])
        self.assertFalse(out["triggered"])
        self.assertIn("no range", out["reason"])

    def test_the_same_decision_at_every_point_says_the_limit_does_not_matter(self):
        out = self.run_check({"holding_id": "H1", "base": 90000.0, "low": 90000.0, "high": 96000.0, "index_return": 0.1, "credit": 0.068, "term_start": "2025-11-10"},
                             [("switch", "P1"), ("switch", "P1")])
        self.assertTrue(out["triggered"])
        self.assertFalse(out["decision_changes"])
        self.assertIn("does not change this decision", out["text"])
        self.assertEqual(self.calls, [None, 96000.0])                                                  # the base run (no quote) and the HIGH end only: the low end equals the base

    def test_a_decision_that_changes_says_so_and_asks_for_the_quote(self):
        out = self.run_check({"holding_id": "H1", "base": 90000.0, "low": 85000.0, "high": 90000.0, "index_return": -0.2, "credit": -0.05, "term_start": "2021-06-01"},
                             [("switch", "P1"), ("keep", "Current (CI)")])
        self.assertTrue(out["decision_changes"])
        self.assertIn("CHANGES", out["text"])
        self.assertIn("insurer's quote", out["text"])
        self.assertEqual(self.calls, [None, 85000.0])                                                  # the base and the LOW end only

    def test_both_ends_are_run_when_both_differ_from_the_base(self):
        out = self.run_check({"holding_id": "H1", "base": 90000.0, "low": 88000.0, "high": 95000.0, "index_return": 0.0, "credit": 0.0, "term_start": "2025-11-10"},
                             [("switch", "P1"), ("switch", "P1"), ("switch", "P1")])
        self.assertEqual(self.calls, [None, 88000.0, 95000.0])
        self.assertFalse(out["decision_changes"])

    def test_the_delivered_decision_is_shown_when_the_repriced_base_differs(self):
        out = self.run_check({"holding_id": "H1", "base": 90000.0, "low": 90000.0, "high": 96000.0, "index_return": 0.1, "credit": 0.068, "term_start": "2025-11-10"},
                             [("keep", "Current (CI)"), ("keep", "Current (CI)")], delivered=("switch", "P1"))
        self.assertFalse(out["decision_changes"])
        self.assertIn("The delivered decision is to switch to P1", out["text"])

    def test_the_decision_is_said_in_words(self):
        self.assertEqual(IC.say(["keep", "Current (CI)"]), "keep the current portfolio")
        self.assertEqual(IC.say(["switch", "Advisor PI"]), "switch to Advisor PI")
        self.assertEqual(IC.say(["no_suitable_candidate", None]), "no suitable candidate")

    def test_the_candidates_that_surrender_are_named(self):
        out = self.run_check({"holding_id": "H1", "base": 90000.0, "low": 90000.0, "high": 96000.0, "index_return": 0.1, "credit": 0.068, "term_start": "2025-11-10"}, [("switch", "P1"), ("switch", "P1")])
        self.assertEqual(out["holdings"][0]["surrendered_by"], ["P1"])


class Wiring(unittest.TestCase):
    def test_the_pipeline_and_the_client_tool_know_the_option(self):
        pipe = (ROOT / "cmpengine" / "pipeline.py").read_text(encoding="utf-8")
        self.assertIn("interim_check.run", pipe)
        self.assertIn('"interim_check": False', pipe)
        self.assertIn("--interim-check", (ROOT / "tools" / "run_client.py").read_text(encoding="utf-8"))
        self.assertIn("Surrender value inside a crediting term", (ROOT / "cmpengine" / "report_html.py").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()

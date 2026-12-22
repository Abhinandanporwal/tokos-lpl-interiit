"""Advisor PIs, none or many: the selection copies them, the single output file lists every portfolio compared with the same fields, and the decision can name an advisor PI.
Run: python -B -m unittest test_advisor_pis   (from the pipeline folder)"""
import json
import tempfile
import unittest
from pathlib import Path

import e2e_select
import final_output as FO


def cand(label, kind, success, **extra):
    c = {"label": label, "kind": kind, "status": "ok", "notes": [], "day0_cost": {"amount": 0.0 if kind == "current" else 1234.5, "by_category": {}, "source": "x"},
         "bt": {"status": "ok", "after_tax_cagr": 0.05, "window": {"label": "full"}}, "rt": {"status": "ok", "success_probability": success},
         "tax": {"day0_tax": None if kind == "current" else 100.0}, "gate": {"gates": {"G1": {"pass": True, "warn": False}}, "pass": True, "violation": 0.0, "warnings": []},
         "moved_value": 0.0 if kind == "current" else 50000.0}
    if kind != "current":
        c["trusted"] = True
        c["paired_vs_ci"] = {"success_difference": success - 0.8}
    c.update(extra)
    return c


def doc(winner):
    cands = [cand("Current (CI)", "current", 0.8), cand("Optimiser PI", "optimiser", 0.85), cand("Advisor PI 1", "advisor", 0.9), cand("Advisor PI 2", "advisor", 0.7)]
    per = {c["label"]: {"class": "dominates" if c["label"] == winner else "trade_off", "gate_pass": True} for c in cands[1:]}
    return {"candidates": cands, "scenario": {"seed": 1, "paths": 5},
            "decision": {"decisions": {"dominance": {"verdict": "switch" if winner else "keep", "winner": winner or "Current (CI)", "per_pi": per, "keep_basis": None, "robust": True}}}}


class CandidateTable(unittest.TestCase):
    def test_every_portfolio_has_the_same_fields_and_advisor_pis_are_listed(self):
        docs = {"v15": doc("Advisor PI 1"), "v15s2": doc("Advisor PI 1"), "v15s3": doc("Advisor PI 1")}
        t = FO.candidate_table(docs, "Advisor PI 1")
        self.assertEqual(t["menu"]["advisor"], ["Advisor PI 1", "Advisor PI 2"])
        self.assertEqual(t["advisor_pi_count"], 2)
        keys = {tuple(sorted(r)) for r in t["rows"]}
        self.assertEqual(len(keys), 1, "the rows do not share one schema")
        adv = next(r for r in t["rows"] if r["label"] == "Advisor PI 1")
        self.assertTrue(adv["delivered"])
        self.assertEqual(adv["day0"]["cost_usd"], 1234.5)
        self.assertEqual(adv["vs_current_by_seed"]["v15s3"]["class"], "dominates")
        self.assertEqual(adv["role"], "advisor proposal (supplied)")

    def test_day0_tax_comes_from_the_cost_categories_when_there_is_no_exact_plan(self):
        d = doc(None)
        d["candidates"][1]["tax"]["day0_tax"] = None
        d["candidates"][1]["day0_cost"]["by_category"] = {"tax_federal_capital_gain": 10.0, "tax_state": 5.5, "spread": 3.0}
        d["candidates"][0]["tax"]["day0_tax"] = None
        t = FO.candidate_table({"v15": d}, None)
        by = {r["label"]: r for r in t["rows"]}
        self.assertEqual(by["Optimiser PI"]["day0"]["tax_usd"], 15.5)
        self.assertEqual(by["Current (CI)"]["day0"]["tax_usd"], 0.0)

    def test_no_advisor_pi_gives_an_empty_advisor_list_and_the_same_schema(self):
        d = doc(None)
        d["candidates"] = d["candidates"][:2]
        t = FO.candidate_table({"v15": d}, None)
        self.assertEqual(t["menu"]["advisor"], [])
        self.assertEqual(t["advisor_pi_count"], 0)
        self.assertEqual(len(t["rows"]), 2)
        self.assertTrue(all(r["vs_current_by_seed"]["v15s2"] is None for r in t["rows"]))

    def test_the_decision_can_name_an_advisor_pi(self):
        docs = {a: doc("Advisor PI 2") for a in FO.ARMS}
        res = FO.decision_block(docs)
        self.assertEqual((res["verdict"], res["winner"]), ("switch", "Advisor PI 2"))


class Selection(unittest.TestCase):
    def test_advisor_pis_are_copied_and_a_client_without_an_optimiser_proposal_is_still_compared(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "persona.json").write_text(json.dumps({"household": {"state": "TX", "filing_status": "single"}}))
            (d / "ci.json").write_text(json.dumps({"total_value": 1}))
            (d / "list.json").write_text(json.dumps([{"id": "C1", "persona_path": str(d / "persona.json"), "ci_path": str(d / "ci.json")},
                                                      {"id": "C2", "persona_path": str(d / "persona.json"), "ci_path": str(d / "ci.json")}]))
            (d / "rows.jsonl").write_text("")
            adv = d / "adv"
            adv.mkdir()
            (adv / "C1.advisor_pi_b.json").write_text(json.dumps({"total_value": 2}))
            (adv / "C1.advisor_pi_a.json").write_text(json.dumps({"total_value": 3}))
            e2e_select.main(["--rows", str(d / "rows.jsonl"), "--list", str(d / "list.json"), "--ids", "C1,C2", "--out", str(d / "out"), "--advisor-dir", str(adv)])
            sel = json.loads((d / "out" / "selection.json").read_text())
            self.assertEqual([s["client"] for s in sel], ["C1"])
            self.assertEqual(sel[0]["advisor_pis"], ["C1.advisor_pi1.json", "C1.advisor_pi2.json"])
            self.assertFalse(sel[0]["has_pi"])
            self.assertEqual(json.loads((d / "out" / "inputs" / "C1.advisor_pi1.json").read_text())["total_value"], 3)      # sorted by file name: _a before _b


if __name__ == "__main__":
    unittest.main()

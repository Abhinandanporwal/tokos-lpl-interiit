""" (2 Dec 2026): tests of final_output.py, the single output file per client. No engine and no cluster needed.
    python -m unittest pipeline.test_final_output        (from the folder that holds pipeline/)"""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import final_output as FO  # noqa: E402
from stable_decision import stable_decision  # noqa: E402


def doc(verdict, winner=None, basis=None, seed=1, paths=100, robust=True):
    return {"engine_version": "comparison-engine X", "run_at": "2026-12-02T00:00:00", "settings": {}, "client": {"persona_id": "CLX", "loss_limit": 0.2, "notes": []},
            "scenario": {"seed": seed, "paths": paths}, "seconds": {"total": 1.0},
            "candidates": [{"label": "Current (CI)", "rt": {"flags": ["a flag"], "state_tax_complete": True, "state_tax_missing_years": [], "state_tax_missing_share": 0.0, "state_tax_missing_reason": None,
                                                           "state_tax_approximated": False, "state_tax_approximation": None, "wash_sales_modelled": False}, "bt": {"flags": []}, "notes": ["n1"]}],
            "decision": {"decisions": {"dominance": {"verdict": verdict, "winner": winner, "keep_basis": basis, "robust": robust}}},
            "flags": [], "interim_check": {"triggered": False}, "rebalancing_rule": {"rule_id": "SR-2"}}


REG = {"version": "assumptions_V2", "sha256": "x", "rows": [
    {"id": "A-1", "component": "tax", "impact": "HIGH", "verdict_v2": "STILL_TRUE", "verify_method": "file_unchanged", "topic": "t", "assumption_plain_english": "a", "value_or_rule": "v", "where": "w", "status": "convention"},
    {"id": "A-2", "component": "retirement", "impact": "HIGH", "verdict_v2": "CANNOT_CHECK", "verify_method": "cannot_check"},
    {"id": "A-3", "component": "retirement", "impact": "LOW", "verdict_v2": "STILL_TRUE", "verify_method": "line_present"},
    {"id": "A-4", "component": "asset data", "impact": "HIGH", "verdict_v2": "CHANGED", "verify_method": "worker_code", "topic": "t", "assumption_plain_english": "a", "value_or_rule": "new", "where": "w"},
], "discrepancies": [{"item": "D-1", "area": "x", "status": "STILL_OPEN", "what_now": "w", "effect_if_open": "e", "handling": "h"}, {"item": "D-2", "area": "x", "status": "FIXED", "what_now": "w"}]}


class FinalOutput(unittest.TestCase):
    def test_switch_needs_three_seeds_and_matches_stable_decision(self):
        d = {"v15": doc("switch", "Optimiser PI", seed=1), "v15s2": doc("switch", "Optimiser PI", seed=2), "v15s3": doc("switch", "Optimiser PI", seed=3, paths=200)}
        r = FO.build_client("CLX", d, None, None, REG, None)
        sd = stable_decision([d["v15"], d["v15s2"], d["v15s3"]])
        self.assertEqual((r["decision"]["verdict"], r["decision"]["winner"], r["decision"]["basis"], r["decision"]["grade"]), (sd["verdict"], sd["winner"], sd["basis"], sd["grade"]))
        self.assertEqual(r["decision"]["status_kind"], "switch")
        self.assertEqual([s["arm"] for s in r["seeds"]], ["v15", "v15s2", "v15s3"])
        self.assertEqual(r["seeds"][2]["paths"], 200)

    def test_the_four_kinds_of_keep_are_told_apart(self):
        ev = {"v15": doc("keep", basis="default"), "v15s2": doc("keep", basis="default"), "v15s3": doc("keep", basis="default")}
        self.assertEqual(FO.build_client("C", ev, None, None, REG, None)["decision"]["status_kind"], "keep_evidenced")
        mixed = {"v15": doc("switch", "A"), "v15s2": doc("keep", basis="default"), "v15s3": doc("switch", "A")}
        self.assertEqual(FO.build_client("C", mixed, None, None, REG, None)["decision"]["status_kind"], "keep_not_reproducible")
        missing = {"v15": doc("switch", "A"), "v15s2": None, "v15s3": doc("switch", "A")}
        r = FO.build_client("C", missing, None, None, REG, None)
        self.assertEqual(r["decision"]["status_kind"], "keep_incomplete_seeds")
        self.assertFalse(r["decision"]["per_seed"][1]["available"])

    def test_every_field_of_every_comparison_is_carried_unchanged(self):
        d = {a: doc("keep", basis="default", seed=i) for i, a in enumerate(FO.ARMS)}
        before = copy.deepcopy(d)
        r = FO.build_client("C", d, {"client": "C", "pis": []}, {"client": "C"}, REG, {"commits": {"x": "y"}})
        for s in r["seeds"]:
            self.assertEqual(s["comparison"], before[s["arm"]])
        self.assertEqual(r["optimiser_stage"]["row"], {"client": "C", "pis": []})
        self.assertEqual(r["provenance"]["meta"], {"commits": {"x": "y"}})
        json.dumps(r, default=str)

    def test_assumptions_block_shows_only_what_applies(self):
        r = FO.build_client("C", {"v15": doc("keep", basis="default")}, None, None, REG, None)
        a = r["assumptions_and_limitations"]
        self.assertEqual(a["general_assumptions"], [])                                          # A-1 and A-4 are neither general nor tagged: not shown, only counted and listed
        self.assertEqual(sorted(a["not_shown"]["assumption_row_ids"]), ["A-1", "A-4"])          # A-2 cannot be checked and A-3 is LOW: never candidates
        self.assertEqual(a["limitations"], [])                                                  # D-1 has no rule; D-2 is FIXED
        self.assertEqual(a["not_shown"]["limitations_not_applicable"], ["D-1"])
        self.assertEqual(a["register"]["rows_total"], 4)
        self.assertEqual(a["structured"]["state_tax"]["Current (CI)"]["state_tax_complete"], True)
        self.assertIs(a["structured"]["wash_sales_modelled"], False)
        self.assertEqual(a["engine_flags"]["v15"]["projection"]["Current (CI)"], ["a flag"])

    def test_repeated_flags_are_collapsed_but_unique_ones_stay(self):
        flags = ["state tax of PA: the exclusion was applied (%d; status modelled)" % i for i in range(1000)] + ["a unique flag", "state tax of PA: the exclusion was applied (5; status modelled)"]
        c = FO.compact_flags(flags)
        self.assertEqual(len(c), 2)
        self.assertEqual(c[1], "a unique flag")
        self.assertEqual((c[0]["count"], c[0]["numbers_vary"], c[0]["text"]), (1001, True, flags[0]))
        self.assertEqual(FO.compact_flags(["x", "y"]), ["x", "y"])
        self.assertEqual(FO.compact_flags(None), [])
        d = doc("keep", basis="default")
        d["candidates"][0]["rt"]["flags"] = flags
        r = FO.build_client("C", {"v15": d}, None, None, REG, None)
        self.assertEqual(len(r["assumptions_and_limitations"]["engine_flags"]["v15"]["projection"]["Current (CI)"]), 2)
        self.assertEqual(len(r["seeds"][0]["comparison"]["candidates"][0]["rt"]["flags"]), 1002)          # the full list is untouched in the seed's comparison

    def test_the_files_are_written_with_an_index(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            for a in FO.ARMS:
                (t / ("CLX_" + a)).mkdir()
                (t / ("CLX_" + a) / "comparison.json").write_text(json.dumps(doc("keep", basis="default")), encoding="utf-8")
            FO.main(["--stageb", str(t), "--register", str(t / "none.json"), "--out", str(t / "final")])
            self.assertTrue((t / "final" / "CLX.json").exists())
            idx = json.loads((t / "final" / "INDEX.json").read_text(encoding="utf-8"))
            self.assertEqual(idx["clients"][0]["client"], "CLX")
            self.assertEqual(json.loads((t / "final" / "CLX.json").read_text(encoding="utf-8"))["schema"], "lpl_client_result")


if __name__ == "__main__":
    unittest.main()

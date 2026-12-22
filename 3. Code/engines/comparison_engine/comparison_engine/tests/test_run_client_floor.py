""" (30 Nov 2026): `tools/run_client.py --income-floor` builds the income floor candidates and adds them as proposals. The pricing is the transition engine's and the decision is the unchanged decider's, so these tests check the WIRING with the builder replaced by a stub (the builder's own sizing is tested in test_income_floor.py)."""
import json
import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import run_client  # noqa: E402
from cmpengine import income_floor  # noqa: E402


def write(d, name, obj):
    p = pathlib.Path(d) / name
    p.write_text(json.dumps(obj), encoding="utf-8")
    return str(p)


class Wiring(unittest.TestCase):
    def run_main(self, persona, built):
        seen = {}

        def fake_compare(p, ci, props, settings):
            seen["props"] = props
            return {"client": {"persona_id": "X"}, "narrative": {"headline": "h"}, "decision": {"confidence": {"grade": "g"}}}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(run_client, "compare_client", fake_compare), mock.patch.object(run_client, "render", lambda o: "<html/>"), \
                mock.patch.object(income_floor, "build", side_effect=built):
            run_client.main(["--persona", write(d, "p.json", persona), "--ci", write(d, "c.json", {"accounts": []}), "--income-floor", "--out", str(pathlib.Path(d) / "o")])
            rep = json.loads((pathlib.Path(d) / "o" / "income_floor.json").read_text(encoding="utf-8"))
        return seen["props"], rep

    def test_a_single_client_gets_a_life_only_floor_level_and_cpi_linked(self):
        calls = []

        def built(persona, ci, option, cola):
            calls.append((option, cola))
            return {"ok": True, "record": {"r": cola}, "text": "t", "notes": ["n"], "premium": 1.0}
        props, rep = self.run_main({"household": {"primary": {}, "spouse": None}}, built)
        self.assertEqual(calls, [("life_only", "none"), ("life_only", "cpi_linked")])
        self.assertEqual([p["label"] for p in props], ["Income floor (life only, level)", "Income floor (life only, CPI-linked)"])
        self.assertTrue(all(p["kind"] == "optimiser" for p in props))
        self.assertEqual(len(rep["candidates"]), 2)

    def test_a_couple_gets_a_joint_floor(self):
        calls = []

        def built(persona, ci, option, cola):
            calls.append(option)
            return {"ok": True, "record": {}, "text": "t", "notes": []}
        self.run_main({"household": {"primary": {}, "spouse": {"date_of_birth": "1960-01-01"}}}, built)
        self.assertEqual(set(calls), {"joint_and_survivor"})

    def test_a_client_with_no_gap_is_reported_and_adds_no_candidate(self):
        props, rep = self.run_main({"household": {"primary": {}, "spouse": None}}, lambda p, c, o, k: {"ok": False, "reason": "already covers"})
        self.assertEqual(props, [])
        self.assertEqual(len(rep["not_built"]), 2)
        self.assertEqual(rep["not_built"][0]["reason"], "already covers")


if __name__ == "__main__":
    unittest.main()

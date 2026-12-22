""" (1 Dec 2026): CI schema 0.1.2 (the insurer's quoted cash surrender value, `account_facts.annuity.interim_surrender_value`, and its date). The projection does not use a quote (it is about the Day-0 exit price, which the transition
engine prices), so a record that carries one must run exactly as the same record without it: same rows, same flags. What is tested: a 0.1.2 record is accepted by the tax engine's version gates and by the projection, and the quote changes nothing here.
Run from the project folder:  python -B -m unittest tests.test_ci_012"""
import copy
import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import retirement  # noqa: E402
from retirement import path_generator as G  # noqa: E402

CASE = "case_3_early_retired_couple_with_annuity"


def run(ci, persona, paths=3):
    scen = G.generate_for_portfolio(ci, persona, last_age=100, paths=paths, seed=20261120)["scenario_set"]
    res = retirement.project(persona, ci, {"last_age": 100, "rebalancing": {"enabled": True}}, scenario_set=scen)
    assert res["status"] == "ok", res.get("reason")
    rr = res.get("run_record") or {}
    return json.dumps(res["path"], sort_keys=True, default=str), json.dumps(sorted(rr.get("flags") or []), default=str)


class Ci012(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.persona = retirement.load_json(ROOT / "test_cases" / CASE / "persona.json")
        cls.ci = retirement.load_json(ROOT / "test_cases" / CASE / "ci.json")

    def annuity(self, ci):
        return next(a["account_facts"]["annuity"] for a in ci["accounts"] if (a.get("account_facts") or {}).get("annuity"))

    def test_a_0_1_2_record_with_a_quote_runs_like_the_same_record_without_it(self):
        plain = copy.deepcopy(self.ci)
        plain["schema_version"] = "0.1.2"
        quoted = copy.deepcopy(plain)
        an = self.annuity(quoted)
        h = next(h for a in quoted["accounts"] if (a.get("account_facts") or {}).get("annuity") for h in a["holdings"])
        an["interim_surrender_value"], an["interim_value_date"] = round(0.9 * float(h["market_value"]), 2), quoted["valuation_date"]
        self.assertEqual(run(quoted, self.persona), run(plain, self.persona))

    def test_the_three_versions_are_accepted_by_the_projection(self):
        outs = []
        for ver in ("0.1.0", "0.1.1", "0.1.2"):
            ci = copy.deepcopy(self.ci)
            ci["schema_version"] = ver
            outs.append(run(ci, self.persona, paths=2))
        self.assertEqual(outs[0], outs[1])
        self.assertEqual(outs[1], outs[2])

    def test_the_embedded_tax_engine_gates_name_the_version(self):
        for f in ("engine.py", "realizations.py"):
            self.assertIn("'0.1.2'", (ROOT / "tax_engine" / "annual_tax" / f).read_text(encoding="utf-8"))

    def test_the_schema_copies_know_the_fields(self):
        for rel in ("inputs/CI_FINAL/schema/ci.schema.json", "tax_engine/CI_PI/ci/schema/ci.schema.json"):
            sch = json.loads((ROOT / rel).read_text(encoding="utf-8"))
            self.assertEqual(sch["properties"]["schema_version"], {"enum": ["0.1.0", "0.1.1", "0.1.2"]}, rel)
            an = sch["properties"]["accounts"]["items"]["properties"]["account_facts"]["properties"]["annuity"]
            self.assertIn("interim_surrender_value", an["properties"], rel)
            self.assertNotIn("interim_surrender_value", an["required"], rel)


if __name__ == "__main__":
    unittest.main()

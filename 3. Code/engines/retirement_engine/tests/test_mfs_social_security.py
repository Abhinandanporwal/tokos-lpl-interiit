"""Married filing separately with Social Security: the projection must read the persona's own answer (household.mfs_facts.lived_apart_all_year)
instead of passing "unknown" to the tax engine, which refused the whole projection (`social_security_mfs_residence_unknown`).
Run from the project folder:  python -B -m unittest tests.test_mfs_social_security"""
import copy
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import retirement  # noqa: E402
from retirement import path_generator as G, tax_real as TR  # noqa: E402

CASE = "case_3_early_retired_couple_with_annuity"


def mfs_persona(apart):
    persona = copy.deepcopy(retirement.load_json(ROOT / "test_cases" / CASE / "persona.json"))
    persona["household"]["filing_status"] = "married_separate"
    persona["household"]["primary"]["social_security"] = {"claim_age": 67.0, "annual_benefit_at_claim_age": 30000.0, "benefit_at_full_retirement_age": 30000.0}      # the case has none: the check needs a benefit to tax
    persona["household"]["mfs_facts"] = {"lived_apart_all_year": apart, "spouse_itemizes": False}
    return persona


class MfsResidence(unittest.TestCase):
    def test_the_adapter_reads_the_persona_answer(self):
        for apart, want in ((False, True), (True, False)):
            with self.subTest(lived_apart_all_year=apart):
                rt = TR.RealTax(mfs_persona(apart), {})
                self.assertIs(rt._mfs_lived_with_spouse(), want)

    def test_other_filing_statuses_and_a_missing_answer_stay_none(self):
        joint = retirement.load_json(ROOT / "test_cases" / CASE / "persona.json")
        self.assertIsNone(TR.RealTax(joint, {})._mfs_lived_with_spouse())
        p = mfs_persona(False)
        del p["household"]["mfs_facts"]
        self.assertIsNone(TR.RealTax(p, {})._mfs_lived_with_spouse())

    def test_a_separate_filer_with_social_security_projects(self):
        persona = mfs_persona(False)
        ci = retirement.load_json(ROOT / "test_cases" / CASE / "ci.json")
        scen = G.generate_for_portfolio(ci, persona, last_age=100, paths=2, seed=20261120)["scenario_set"]
        res = retirement.project(persona, ci, {"last_age": 100}, scenario_set=scen)
        self.assertEqual(res["status"], "ok", res.get("reason"))
        self.assertNotIn("social_security_mfs_residence_unknown", str(res.get("reason")) + str((res.get("run_record") or {}).get("flags")))


if __name__ == "__main__":
    unittest.main()

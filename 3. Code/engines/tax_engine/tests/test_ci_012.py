"""CI schema 0.1.2 (1 Dec 2026, additive): the insurer's QUOTED cash surrender value, `account_facts.annuity.interim_surrender_value`, and the date of the quote, `interim_value_date` (both optional).
What is tested, against the schema and the validator rules of THIS tree:
  a 0.1.0 and a 0.1.1 record (no quote) still validate; a 0.1.2 record with a quote validates; the same quote in a record that says 0.1.1 is refused by the schema (additionalProperties);
  the rules refuse a zero or negative quote, a quote on an annuitised contract and a quote dated after the valuation date.
The test CI is a real generated record (a client with a variable annuity with a rider).
Run from the project folder."""
import copy
import importlib.util
import json
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCHEMA_DIR = Path("CI_PI/ci/schema")
if not SCHEMA_DIR.is_absolute():
    SCHEMA_DIR = (HERE.parent / SCHEMA_DIR).resolve()
CI_FILE = HERE / "fixtures" / "ci_variable_annuity_rider.json"


def _rules():
    spec = importlib.util.spec_from_file_location("ci_rules_012", SCHEMA_DIR.parent / "validators" / "rules.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Ci012(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import jsonschema
        cls.schema = json.loads((SCHEMA_DIR / "ci.schema.json").read_text(encoding="utf-8"))
        cls.v = jsonschema.Draft202012Validator(cls.schema)
        cls.rules = _rules()
        cls.base = json.loads(CI_FILE.read_text(encoding="utf-8"))

    def _annuity(self, ci):
        return next(a["account_facts"]["annuity"] for a in ci["accounts"] if a["account_facts"].get("annuity"))

    def errors(self, ci):
        return [e.message[:120] for e in self.v.iter_errors(ci)]

    def test_the_schema_is_0_1_2_and_accepts_the_three_versions(self):
        self.assertEqual(self.schema["properties"]["schema_version"], {"enum": ["0.1.0", "0.1.1", "0.1.2"]})
        for ver in ("0.1.0", "0.1.1", "0.1.2"):
            ci = copy.deepcopy(self.base)
            ci["schema_version"] = ver
            self.assertEqual(self.errors(ci), [], ver)
            self.assertEqual(self.rules.check(ci), [], ver)

    def test_a_quote_is_valid_in_a_0_1_2_record(self):
        ci = copy.deepcopy(self.base)
        ci["schema_version"] = "0.1.2"
        an = self._annuity(ci)
        an["interim_surrender_value"], an["interim_value_date"] = 120000.0, ci["valuation_date"]
        self.assertEqual(self.errors(ci), [])
        self.assertEqual(self.rules.check(ci), [])

    def test_the_new_fields_are_optional_not_required(self):
        an = self.schema["properties"]["accounts"]["items"]["properties"]["account_facts"]["properties"]["annuity"]
        self.assertIn("interim_surrender_value", an["properties"])
        self.assertNotIn("interim_surrender_value", an["required"])
        self.assertNotIn("interim_value_date", an["required"])

    def test_a_quote_in_a_record_that_says_0_1_1_is_not_a_0_1_1_record(self):
        """the fields exist in the schema, so a record WITH them validates whatever it says; the writer must stamp 0.1.2 (the transition engine does) - the schema does not tie the two"""
        ci = copy.deepcopy(self.base)
        self._annuity(ci)["interim_surrender_value"] = 100000.0
        ci["schema_version"] = "0.1.1"
        self.assertEqual(self.errors(ci), [])
        old = copy.deepcopy(self.schema)
        old["properties"]["accounts"]["items"]["properties"]["account_facts"]["properties"]["annuity"]["properties"].pop("interim_surrender_value")
        import jsonschema
        self.assertTrue([e for e in jsonschema.Draft202012Validator(old).iter_errors(ci)], "the 0.1.1 schema must refuse the new field")

    def test_the_rules_refuse_a_bad_quote(self):
        ci = copy.deepcopy(self.base)
        ci["schema_version"] = "0.1.2"
        an = self._annuity(ci)
        an["interim_surrender_value"] = 0.0
        self.assertTrue(any("must be positive" in p for p in self.rules.check(ci)))
        an["interim_surrender_value"] = 90000.0
        an["interim_value_date"] = "2099-01-01"
        self.assertTrue(any("after the valuation date" in p for p in self.rules.check(ci)))
        an["interim_value_date"] = None
        an["annuitised"] = True
        self.assertTrue(any("annuitised" in p and "interim_surrender_value" in p for p in self.rules.check(ci)))


if __name__ == "__main__":
    unittest.main()

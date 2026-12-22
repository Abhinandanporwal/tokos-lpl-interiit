import hashlib
import os
import sys
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
from transition import gateway, rmd, rmd_rule


class RmdRuleV24(unittest.TestCase):
    def test_shared_rule_checksum(self):
        folder = os.path.join(HERE, "..", "src", "transition")
        actual = hashlib.sha256((Path(folder) / "rmd_rule.py").read_bytes()).hexdigest()
        expected = (Path(folder) / "rmd_rule.sha256").read_text(encoding="utf-8").split()[0]
        self.assertEqual(actual, expected)

    def test_boundary_birth_dates_use_shared_rule(self):
        cases = {"1949-06-30": 72, "1949-07-01": 72, "1950-12-31": 72,
                 "1951-01-01": 73, "1958-12-31": 73, "1959-01-01": 73,
                 "1960-01-01": 75}
        for dob, expected in cases.items():
            self.assertEqual(rmd_rule.start_age(dob)[0], expected)
            self.assertEqual(rmd.start_age({"household": {"primary": {"date_of_birth": dob}}}, "primary")[0], expected)

    def test_primary_persona_override_is_kept_and_spouse_uses_rule(self):
        p = {"derived": {"required_withdrawal_age": 70}, "household": {
            "primary": {"date_of_birth": "1959-04-01"}, "spouse": {"date_of_birth": "1960-01-01"}}}
        self.assertEqual(rmd.start_age(p, "primary")[0], 70)
        spouse_age, _, flag = rmd.start_age(p, "spouse")
        self.assertEqual(spouse_age, 75)
        self.assertIn("shared rule", flag)

    def test_1959_rule_is_flagged_as_assumption(self):
        _, _, flag = rmd.start_age({"household": {"primary": {"date_of_birth": "1959-12-31"}}}, "primary")
        self.assertIn("1959", flag)
        self.assertIn("assumed", flag)

    def test_persona_difference_is_a_structured_warning(self):
        warnings = []
        gateway._warn_rmd_persona_age({"derived": {"required_withdrawal_age": 72},
                                      "household": {"primary": {"date_of_birth": "1959-04-01"}}}, warnings)
        self.assertEqual(warnings, [{"code": "rmd_persona_age_differs",
                                     "message": "persona states 72, the rule gives 73"}])

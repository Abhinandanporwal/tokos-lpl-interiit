import hashlib
import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


def load(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


rmd_rule = load("v24_rmd_rule", "optengine/lib/rmd_rule.py")
ss = load("v24_social_security", "optengine/lib/social_security.py")
loss_limit = load("v24_loss_limit", "optengine/lib/loss_limit.py")


class RmdSocialSecurityV24(unittest.TestCase):
    def test_shared_rule_checksum_and_birth_date_boundaries(self):
        folder = ROOT / "optengine" / "lib"
        actual = hashlib.sha256((folder / "rmd_rule.py").read_bytes()).hexdigest()
        expected = (folder / "rmd_rule.sha256").read_text(encoding="utf-8").split()[0]
        self.assertEqual(actual, expected)
        self.assertEqual([rmd_rule.start_age(d)[0] for d in ("1950-12-31", "1951-01-01", "1959-06-01", "1960-01-01")], [72, 73, 73, 75])


    def test_a4_excludes_social_security_when_claim_age_is_missing(self):
        hh = {"ss_primary": 30000, "ss_claim_age_primary": None,
              "ss_spouse": 12000, "ss_claim_age_spouse": None}
        self.assertEqual(ss.income(hh, 80, 3), 0)
        self.assertIn("claim age is missing", ss.missing_claim_age_note(hh))


    def test_a6_missing_claim_age_means_no_social_security_income(self):
        hh = {"ss_primary": 20000, "ss_claim_age_primary": None}
        self.assertEqual(ss.income(hh, 68), 0)
        self.assertEqual(ss.income({**hh, "ss_claim_age_primary": 67}, 68), 20000)

    def test_missing_loss_limit_uses_current_portfolio_cvar95(self):
        class Intake:
            household = {"L": 0.0}
            flags = {}

        class Core:
            L = 0.0
            intake = Intake()

        core = Core()
        cap = loss_limit.apply_current_portfolio_cap(core, {"CVaR95_pct": 0.173})
        self.assertAlmostEqual(cap, 0.173)
        self.assertAlmostEqual(core.L, 0.173)
        self.assertEqual(core.intake.household["L"], 0.173)
        self.assertEqual(core.intake.flags["loss_limit_source"], "derived_from_current_portfolio")

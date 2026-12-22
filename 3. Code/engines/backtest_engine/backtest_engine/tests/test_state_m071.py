""" (22 Nov 2026, M-071): the audit passes each filer's Social Security (Rhode Island) and the client's pension statement (Vermont) to the tax engine's state rules.  New file; needs the tax engine  beside the back-test.
Hand figures: Rhode Island married joint, ages 70 and 60, taxable benefits 28,100 (50,000 of interest on top of 40,000 of benefits): the share of the person at full retirement age 0.75 -> 21,075 subtracted,
equal split 14,050, 0.25 -> 7,025 (the state tax falls as that person holds more of the benefits).  Vermont: a government pension of 40,000 and no Social Security: the statement switches the pension exemption on."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from btengine import tax_v2, te  # noqa: E402

BL = te.taxmodel.Baseline
GOT = tax_v2.engine()[0]
try:
    from annual_tax.state_tax.ss_worksheets import rhode_island  # noqa: F401
    import inspect
    HAVE = GOT is not None and "benefits_by_person" in inspect.signature(rhode_island).parameters
except ImportError:
    HAVE = False


@unittest.skipIf(not HAVE, "tax engine V10 not beside the back-test")
class ByPerson(unittest.TestCase):
    def ri(self, people):
        return tax_v2.household_tax(BL(fs="mfj", state="RI", age=70.0, ordinary=50000.0, ss=sum(people), n65=1, ages=(70.0, 60.0), ss_people=tuple(people)))

    def test_rhode_island_follows_who_holds_the_benefits(self):
        heavy, equal, light = self.ri((30000.0, 10000.0)), self.ri((20000.0, 20000.0)), self.ri((10000.0, 30000.0))
        for r in (heavy, equal, light):
            self.assertEqual(r["state_status"], "ok")
        self.assertLess(heavy["state"], equal["state"])
        self.assertLess(equal["state"], light["state"])

    def test_vermont_statement(self):
        def vt(statements):
            return tax_v2.household_tax(BL(fs="mfj", state="VT", age=70.0, ordinary=40000.0, ss=0.0, n65=1, ages=(70.0, 60.0), statements=statements,
                                           ret_streams={"government_pension": {"primary": 40000.0}}))
        on, off = vt(("service_without_social_security",)), vt(())
        self.assertEqual(on["state_status"], "ok")
        self.assertLess(on["state"], off["state"])


@unittest.skipIf(not HAVE, "tax engine V10 not beside the back-test")
class StateExempt(unittest.TestCase):
    def test_interest_the_state_exempts_is_subtracted(self):
        f = lambda x: tax_v2.household_tax(BL(fs="single", state="GA", age=50.0, ordinary=80000.0, ss=0.0, n65=0, ages=(50.0,), state_exempt=x))      # noqa: E731
        a, b = f(0.0), f(25000.0)
        self.assertEqual(a["state_status"], "ok")
        self.assertEqual(a["agi"], b["agi"])
        self.assertLess(b["state"], a["state"])


if __name__ == "__main__":
    unittest.main()

"""A fast sample of the scenario catalogue (tests/catalogue.py) inside the unit suite: every family, the stated expectations, the calculation verification and the engine's own checks. The full catalogue (259+
cases, alternative-plan audit, maximum-accuracy pass) is run by tools/run_catalogue.py; its result is what the dashboard's Testing tab shows. Also: every case builds, every id is unique, weights that are not
legal are REFUSED (a negative weight used to be dropped silently)."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)

import catalogue as C  # noqa: E402
from test_moves import TABLES, persona_tx, taxable_acct  # noqa: E402
import gen  # noqa: E402
from transition.engine import cost, prepare  # noqa: E402
from transition.verify import verify  # noqa: E402


class Catalogue(unittest.TestCase):
    def test_ids_are_unique_and_every_family_is_there(self):
        ids = [c.id for c in C.REGISTRY]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(set(C.families()), {"basics", "lots", "clients", "accounts", "moves", "annuities", "costs", "structure", "stress", "refusals"})
        self.assertGreaterEqual(len(ids), 370)

    def test_a_sample_of_every_family_passes_its_stated_expectations_and_verification(self):
        picked = []
        for fam in C.families():
            picked += [c for c in C.REGISTRY if c.family == fam][:: max(1, len([c for c in C.REGISTRY if c.family == fam]) // 4)][:4]
        picked = [c for c in picked if "slow" not in c.tags]
        self.assertGreater(len(picked), 25)
        for c in picked:
            s = c.build()
            prep = prepare(s.ci, s.persona, s.moves, tables=TABLES)
            r = dict(prep.error) if prep.error else cost(prep, s.weights, bands=False, record=True, annuity=s.annuity)
            for ex in c.expect:
                text, ok = ex(r, None, s)
                self.assertTrue(ok, "%s: %s" % (c.id, text))
            if r.get("status") == "ok":
                self.assertTrue(all(v for v in r["checks"].values() if isinstance(v, bool)), (c.id, r["checks"]))
                v = verify(prep, s.weights, r, annuity=s.annuity)
                self.assertTrue(v["ok"], (c.id, [(k["id"], k["rows"]) for k in v["checks"] if not k["ok"]]))


class IllegalWeights(unittest.TestCase):
    def setUp(self):
        p = persona_tx(earned=100000.0)
        self.p, self.ci = p, gen.assemble_ci(p, [taxable_acct("A1", 100000.0)])
        self.prep = prepare(self.ci, p, [], tables=TABLES)

    def refused(self, w, text):
        r = cost(self.prep, {"weights": w}, bands=False)
        self.assertEqual(r["status"], "infeasible", r)
        self.assertIn(text, r["infeasible_reason"])

    def test_a_negative_weight_is_refused_not_dropped(self):
        self.refused({"VTI": 1.2, "AGG": -0.2}, "negative")

    def test_not_a_number_and_not_finite_are_refused(self):
        self.refused({"VTI": float("nan"), "AGG": 1.0}, "not finite")
        self.refused({"VTI": "abc", "AGG": 1.0}, "not a number")

    def test_an_empty_or_all_zero_proposal_is_refused(self):
        self.refused({}, "zero")
        self.refused({"VTI": 0.0, "AGG": 0.0}, "zero")


if __name__ == "__main__":
    unittest.main()

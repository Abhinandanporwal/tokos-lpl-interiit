"""The optional fast path must change NOTHING in the output: the same call with it off and on gives identical JSON (fixtures only)."""
import copy
import json
import unittest

from annual_tax import fast_path
from annual_tax.engine import AnnualTaxEngine
from annual_tax.event_adapter import context_for_engine
from annual_tax.persona_ci_bridge import run_persona_ci
from tests.test_team3_persona_ci_bridge import attest, case, sale, two_lot_case


def dump(x):
    return json.dumps(x, sort_keys=True, default=str)


class FastPathEquivalence(unittest.TestCase):
    def setUp(self):
        fast_path.disable()
        self.engine = AnnualTaxEngine()
        self.ctx = context_for_engine(self.engine, 2026)

    def tearDown(self):
        fast_path.disable()

    def both(self, fn):
        fast_path.disable()
        off = dump(fn())
        fast_path.enable()
        on_cold = dump(fn())
        on_warm = dump(fn())
        return off, on_cold, on_warm

    def test_calculate_is_identical(self):
        persona, ci = case()
        off, cold, warm = self.both(lambda: self.engine.calculate(copy.deepcopy(persona), copy.deepcopy(ci)))
        self.assertEqual(off, cold)
        self.assertEqual(off, warm)

    def test_bridge_run_with_a_sale_is_identical(self):
        persona, ci = case()
        ev = [sale('e1', '2026-12-01', '40', '50000')]
        off, cold, warm = self.both(lambda: run_persona_ci(copy.deepcopy(persona), copy.deepcopy(ci), copy.deepcopy(ev), self.ctx, attest(), self.engine))
        self.assertEqual(off, cold)
        self.assertEqual(off, warm)

    def test_wash_sale_case_is_identical(self):
        persona, ci = two_lot_case()
        ev = [sale('e1', '2026-11-20', '100', '80000')]
        off, cold, warm = self.both(lambda: run_persona_ci(copy.deepcopy(persona), copy.deepcopy(ci), copy.deepcopy(ev), self.ctx, attest(), self.engine))
        self.assertEqual(off, cold)
        self.assertEqual(off, warm)

    def test_a_missing_attestation_is_refused_the_same_way(self):
        persona, ci = case()
        ev = [sale('e1', '2026-12-01', '40', '50000')]
        off, cold, warm = self.both(lambda: run_persona_ci(copy.deepcopy(persona), copy.deepcopy(ci), copy.deepcopy(ev), self.ctx, None, self.engine))
        self.assertEqual(off, cold)
        self.assertEqual(off, warm)

    def test_a_changed_ci_is_not_served_from_the_cache(self):
        persona, ci = case()
        ev = [sale('e1', '2026-12-01', '40', '50000')]
        fast_path.enable()
        a = dump(run_persona_ci(copy.deepcopy(persona), copy.deepcopy(ci), copy.deepcopy(ev), self.ctx, attest(), self.engine))
        ci2 = copy.deepcopy(ci)
        ci2['accounts'][0]['holdings'][0]['lots'][0]['basis_total'] = 90000        # a different CI must give the answer for THAT CI
        b = dump(run_persona_ci(copy.deepcopy(persona), ci2, copy.deepcopy(ev), self.ctx, attest(), self.engine))
        fast_path.disable()
        b_off = dump(run_persona_ci(copy.deepcopy(persona), ci2, copy.deepcopy(ev), self.ctx, attest(), self.engine))
        self.assertNotEqual(a, b)
        self.assertEqual(b, b_off)

    def test_the_cache_does_not_leak_between_callers(self):
        persona, ci = case()
        fast_path.enable()
        r1 = self.engine.calculate(copy.deepcopy(persona), copy.deepcopy(ci))
        r1['components']['validation']['status'] = 'tampered'                       # a caller edits its answer...
        r2 = self.engine.calculate(copy.deepcopy(persona), copy.deepcopy(ci))
        self.assertNotEqual(r2['components']['validation']['status'], 'tampered')   #... the next caller does not see it


if __name__ == '__main__':
    unittest.main()

"""Person 3: end to end through the public engine methods (persona + CI + events -> bounded annual federal diagnostic).

Hand-worked expected tax (not produced by the engine). 2026 single filer; the fixture persona has 133000 earned income, and
the sale below realizes a 10000 long-term gain. Rates and amounts are the 2026 single schedule and standard deduction as
used by the other branch's own vector (taxable 116900 -> 20654):
  AGI                         133000 + 10000                               = 143000
  standard deduction                                                        - 16100
  taxable income                                                            = 126900   (10000 preferential, 116900 ordinary)
  ordinary tax on 116900      10% x 12400 = 1240; 12% x 38000 = 4560; 22% x 55300 = 12166; 24% x 11200 = 2688  = 20654
  long-term gain 10000        above the 0% zone: 15% x 10000                = 1500
  total                                                                     = 22154
With 1000 qualified and 250 ordinary dividends added:
  AGI 144250; taxable 128150; preferential 11000; ordinary taxable 117150
  ordinary tax 1240 + 4560 + 12166 + 24% x 11450 (= 2748)                   = 20714
  preferential 15% x 11000                                                  = 1650
  total                                                                     = 22364
NIIT is attested not applicable: MAGI 143000 and 144250 are below the 200000 single threshold.
"""
import copy
import json
import unittest
from decimal import Decimal

from annual_tax.engine import AnnualTaxEngine
from annual_tax.event_adapter import is_stale, run_annual_federal
from annual_tax.persona_ci_bridge import run_persona_ci
from tests.new_ci_fixture import make_case
from tests.test_team3_event_adapter import household, opening, events as adapter_events
from tests.test_team3_persona_ci_bridge import attest, case, sale


def dividend(event_id, date, qualified, ordinary):
    return {'event_id': event_id, 'event_type': 'distribution', 'owner_id': 'primary', 'account_id': 'A_NEW', 'asset_id': 'AAA',
            'effective_date': date, 'tax_bucket': 'taxable',
            'components': [{'character': 'qualified_dividend', 'amount': qualified}, {'character': 'ordinary_dividend', 'amount': ordinary}]}


class EndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()
        cls.ctx = cls.engine.run_context_v1(2026)

    def test_persona_ci_sale_matches_the_hand_worked_tax(self):
        persona, ci = case()
        res = self.engine.calculate_persona_ci_annual_federal_v1(persona, ci, [sale('e1', '2026-12-01', '40', '50000')], self.ctx, attest())
        self.assertEqual(res['status'], 'provisional', [i for i in res['issues'] if i['blocking']])
        self.assertEqual(Decimal(res['annual_federal']['bounded_federal_tax']), 22154)
        self.assertIsNone(res['annual_federal']['federal_total'])                      # never presented as a filed-return total

    def test_persona_ci_sale_plus_dividends_matches_the_hand_worked_tax(self):
        persona, ci = case()
        evs = [sale('e1', '2026-12-01', '40', '50000'), dividend('d1', '2026-12-15', '1000', '250')]
        res = self.engine.calculate_persona_ci_annual_federal_v1(persona, ci, evs, self.ctx, attest())
        self.assertEqual(res['status'], 'provisional', [i for i in res['issues'] if i['blocking']])
        self.assertEqual(Decimal(res['annual_federal']['bounded_federal_tax']), 22364)
        self.assertEqual(Decimal(res['event_derived']['ordinary_income_from_events']), 1250)       # qualified 1000 + ordinary 250

    def test_engine_methods_equal_the_direct_modules(self):
        persona, ci = case()
        evs = [sale('e1', '2026-12-01', '40', '50000')]
        direct = json.loads(json.dumps(run_persona_ci(persona, ci, evs, self.ctx, attest(), self.engine), default=str))
        self.assertEqual(self.engine.calculate_persona_ci_annual_federal_v1(persona, ci, evs, self.ctx, attest()), direct)
        household_facts = household(self.engine)
        events_direct = json.loads(json.dumps(run_annual_federal(opening(), adapter_events(), self.engine.run_context_v1(2026), household_facts, self.engine), default=str))
        self.assertEqual(self.engine.calculate_events_annual_federal_v1(opening(), adapter_events(), self.engine.run_context_v1(2026), household_facts), events_direct)

    def test_output_is_plain_json_with_exact_money_strings(self):
        persona, ci = case()
        res = self.engine.calculate_persona_ci_annual_federal_v1(persona, ci, [sale('e1', '2026-12-01', '40', '50000')], self.ctx, attest())
        text = json.dumps(res)                                                            # no Decimal or other non-JSON value is left in the result
        self.assertIsInstance(res['annual_federal']['bounded_federal_tax'], str)
        self.assertEqual(json.loads(text), res)

    def test_decimal_and_string_inputs_give_the_same_answer(self):
        persona, ci = case()
        as_text = json.loads(json.dumps(sale('e1', '2026-12-01', '40', '50000.00'), default=str))
        as_decimal = dict(as_text, gross_proceeds=Decimal('50000.00'))
        first = self.engine.calculate_persona_ci_annual_federal_v1(persona, ci, [as_text], self.ctx, attest())
        second = self.engine.calculate_persona_ci_annual_federal_v1(persona, ci, [as_decimal], self.ctx, attest())
        self.assertEqual(first['annual_federal']['bounded_federal_tax'], second['annual_federal']['bounded_federal_tax'])

    def test_float_money_is_refused_not_rounded(self):
        persona, ci = case()
        bad = sale('e1', '2026-12-01', '40', 50000.5)
        res = self.engine.calculate_persona_ci_annual_federal_v1(persona, ci, [bad], self.ctx, attest())
        self.assertEqual(res['ledger']['status'], 'invalid')
        self.assertIsNone(res['annual_federal'])

    def test_missing_attestations_never_give_a_tax_figure(self):
        persona, ci = case()
        res = self.engine.calculate_persona_ci_annual_federal_v1(persona, ci, [sale('e1', '2026-12-01', '40', '50000')], self.ctx, None)
        self.assertEqual(res['status'], 'needs_input')
        self.assertIsNone(res['annual_federal'])

    def test_unsupported_lot_selection_is_refused_clearly(self):
        persona, ci = case()
        bad = dict(sale('e1', '2026-12-01', '40', '50000'), lot_selection='A_NEW_H1_L1')
        res = self.engine.calculate_persona_ci_annual_federal_v1(persona, ci, [bad], self.ctx, attest())
        self.assertEqual(res['ledger']['status'], 'unsupported')
        self.assertIsNone(res['annual_federal'])

    def test_a_change_to_any_input_makes_the_saved_result_stale(self):
        o, e, h = opening(), adapter_events(), household(self.engine)
        ctx = self.engine.run_context_v1(2026)
        res = run_annual_federal(o, e, ctx, h, self.engine)
        self.assertFalse(is_stale(res, o, e, ctx, h, self.engine))
        self.assertTrue(is_stale(res, o, e, dict(ctx, dollar_basis='real_2026_usd'), h, self.engine))

    def test_inputs_are_never_mutated(self):
        persona, ci = case()
        evs, att = [sale('e1', '2026-12-01', '40', '50000')], attest()
        before = copy.deepcopy((persona, ci, evs, att, self.ctx))
        self.engine.calculate_persona_ci_annual_federal_v1(persona, ci, evs, self.ctx, att)
        self.assertEqual((persona, ci, evs, att, self.ctx), before)

    def test_snapshot_only_calculate_is_unchanged_and_still_refuses_an_annual_total(self):
        persona, ci = make_case()
        out = self.engine.calculate(persona, ci)                       # the public call: no events, so no annual total
        self.assertIsNone(out['annual_income_tax_total'])
        self.assertNotEqual(out['finality_status'], 'final')
        self.assertFalse(out['health_included_in_income_tax_total'])

    def test_two_engines_agree(self):
        persona, ci = case()
        evs = [sale('e1', '2026-12-01', '40', '50000')]
        other = AnnualTaxEngine()
        a = self.engine.calculate_persona_ci_annual_federal_v1(persona, ci, evs, self.ctx, attest())
        b = other.calculate_persona_ci_annual_federal_v1(persona, ci, evs, other.run_context_v1(2026), attest())
        self.assertEqual(a, b)


if __name__ == '__main__':
    unittest.main()

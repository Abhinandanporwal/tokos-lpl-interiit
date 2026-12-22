"""Person 3: TEAM-V1 contract checks, the aggregation rule and orchestration wiring with stand-in stages.

The stand-ins prove wiring and finality handling only. They say nothing about tax-law correctness (that is the goldens' job).
Expected totals are plain sums written in the test, for example 100 + 20 + 0 = 120.
"""
import copy
import unittest

from annual_tax.engine import AnnualTaxEngine
from annual_tax.event_adapter import run_annual_federal
from annual_tax.team_contracts import (COMPATIBLE_EVENT_VERSIONS, INTERFACE_VERSION, aggregate_tax, component_from_annual_federal,
                                       run_pipeline, validate_event_batch, validate_run_context)
from annual_tax.transactions import process_events
from tests.test_team3_event_adapter import events, household, opening, CTX


def ctx(**over):
    base = {'event_year': 2026, 'law_year': 2026, 'dollar_basis': 'nominal_usd', 'policy_id': 'SYNTHETIC-VINTAGE-A',
            'supported_scope': ['federal', 'state', 'local'], 'interface_version': INTERFACE_VERSION}
    base.update(over)
    return base


def comp(scope, amount, status='complete'):
    return {'scope': scope, 'status': status, 'amount': amount, 'issues': [], 'policy_id': 'SYNTHETIC-VINTAGE-A'}


def batch(**over):
    base = {'interface_version': COMPATIBLE_EVENT_VERSIONS[0], 'status': 'processed', 'finality': 'final', 'realized_sales': [],
            'remaining_lots': [], 'characterized_income': [], 'cash_flows': [], 'account_states': [], 'pending_windows': [],
            'issues': [], 'coverage': {}, 'run_context': {}}
    base.update(over)
    return base


class StubPolicy:
    """Stand-in policy provider naming a synthetic law vintage."""
    policy_id = 'SYNTHETIC-VINTAGE-A'
    law_year = 2026

    def find(self, **filters):
        return []


def stub_processor(result):
    calls = []

    def processor(opening_state, evs, run_context, policy):
        calls.append(policy.policy_id)
        return result
    processor.calls = calls
    return processor


def stub_calculator(components):
    calls = []

    def calculator(batch_dict, tax_inputs, run_context, policy):
        calls.append(run_context['policy_id'])
        return components
    calculator.calls = calls
    return calculator


class RunContextTests(unittest.TestCase):
    def test_complete_context_is_accepted(self):
        self.assertEqual(validate_run_context(ctx()), [])

    def test_each_field_is_checked(self):
        for key, bad in (('event_year', '2026'), ('event_year', True), ('law_year', None), ('dollar_basis', ''), ('policy_id', ' '),
                         ('supported_scope', []), ('supported_scope', ['federal', 'federal']), ('interface_version', 'team-v0')):
            with self.subTest(key=key, bad=bad):
                codes = [i['path'] for i in validate_run_context(ctx(**{key: bad}))]
                self.assertIn(key, codes)

    def test_not_an_object(self):
        self.assertEqual(validate_run_context(None)[0]['code'], 'run_context_invalid')


class EventBatchTests(unittest.TestCase):
    def test_real_ledger_output_conforms(self):
        engine = AnnualTaxEngine()
        real = process_events(opening(), events(), {'event_year': 2026, 'law_year': 2026}, engine.policy).to_dict()
        self.assertEqual(validate_event_batch(real), [])

    def test_missing_part_unknown_version_and_bad_status_are_reported(self):
        broken = batch()
        del broken['pending_windows']
        self.assertEqual([i['code'] for i in validate_event_batch(broken)], ['batch_field_missing'])
        self.assertEqual([i['code'] for i in validate_event_batch(batch(interface_version='other'))], ['event_version_unknown'])
        self.assertEqual([i['code'] for i in validate_event_batch(batch(status='done'))], ['batch_status_unknown'])
        self.assertEqual([i['code'] for i in validate_event_batch(batch(finality='maybe'))], ['batch_finality_unknown'])


class AggregationTests(unittest.TestCase):
    def test_complete_components_sum_to_the_requested_total(self):
        res = aggregate_tax([comp('federal', '100'), comp('state', '20'), comp('local', '0')], ['federal', 'state', 'local'])
        self.assertEqual((res['status'], res['total']), ('complete', '120'))             # 100 + 20 + 0

    def test_health_is_reported_separately_and_not_added(self):
        res = aggregate_tax([comp('federal', '100'), comp('state', '20'), comp('local', '0')], ['federal', 'state', 'local'],
                            health={'monthly_cash_flow': '50'})
        self.assertEqual(res['total'], '120')
        self.assertEqual(res['health'], {'monthly_cash_flow': '50'})

    def test_missing_required_component_gives_null_total_and_keeps_the_rest(self):
        res = aggregate_tax([comp('federal', '100'), comp('local', '0')], ['federal', 'state', 'local'])
        self.assertIsNone(res['total'])
        self.assertEqual(res['status'], 'needs_input')
        self.assertEqual([c['scope'] for c in res['components']], ['federal', 'local'])      # supported parts preserved
        self.assertIn('component_missing', [i['code'] for i in res['issues']])

    def test_null_amount_is_never_zero(self):
        res = aggregate_tax([comp('federal', None, 'complete')], ['federal'])
        self.assertIsNone(res['total'])
        self.assertNotEqual(res['total'], '0')
        self.assertEqual(res['status'], 'needs_input')

    def test_provisional_component_gives_a_provisional_total(self):
        res = aggregate_tax([comp('federal', '21934.000', 'provisional')], ['federal'])
        self.assertEqual((res['status'], res['total']), ('provisional', '21934'))

    def test_provisional_without_amount_is_needs_input_not_provisional(self):
        res = aggregate_tax([comp('federal', None, 'provisional')], ['federal'])
        self.assertEqual((res['status'], res['total']), ('needs_input', None))

    def test_unsupported_component_blocks_the_total(self):
        res = aggregate_tax([comp('federal', '100'), comp('state', None, 'unsupported')], ['federal', 'state'])
        self.assertEqual((res['status'], res['total']), ('unsupported', None))

    def test_federal_only_total_is_not_an_all_jurisdiction_total(self):
        res = aggregate_tax([comp('federal', '100')], ['federal', 'state'])
        self.assertIsNone(res['total'])

    def test_float_bool_and_junk_amounts_are_refused(self):
        for bad in (100.0, True, 'abc', 'NaN', [1]):
            with self.subTest(bad=bad):
                res = aggregate_tax([comp('federal', bad)], ['federal'])
                self.assertIsNone(res['total'])
                self.assertIn('component_amount_invalid', [i['code'] for i in res['issues']])

    def test_duplicate_component_and_empty_scope_are_refused(self):
        self.assertIsNone(aggregate_tax([comp('federal', '1'), comp('federal', '2')], ['federal'])['total'])
        self.assertIsNone(aggregate_tax([comp('federal', '1')], [])['total'])

    def test_exact_decimal_sum_has_no_binary_float_error(self):
        res = aggregate_tax([comp('federal', '0.1'), comp('state', '0.2')], ['federal', 'state'])
        self.assertEqual(res['total'], '0.3')

    def test_inputs_are_not_mutated(self):
        comps = [comp('federal', '100'), comp('state', '20')]
        before = copy.deepcopy(comps)
        aggregate_tax(comps, ['federal', 'state'])
        self.assertEqual(comps, before)


class PipelineWiringTests(unittest.TestCase):
    """Stand-in stages: wiring and finality only."""

    def run_it(self, event_result, components, run_context=None, scopes=None):
        proc, calc = stub_processor(event_result), stub_calculator(components)
        res = run_pipeline(proc, calc, {}, [], run_context or ctx(), {}, StubPolicy(), scopes)
        return res, proc, calc

    def test_all_complete_and_final_gives_a_final_total(self):
        res, proc, calc = self.run_it(batch(), [comp('federal', '100'), comp('state', '20'), comp('local', '0')])
        self.assertEqual((res['status'], res['final'], res['tax']['total']), ('complete', True, '120'))
        self.assertEqual(proc.calls, ['SYNTHETIC-VINTAGE-A'])                    # the named synthetic policy reached the event stage
        self.assertEqual(res['policy_id'], 'SYNTHETIC-VINTAGE-A')

    def test_pending_wash_window_is_never_final(self):
        res, _, _ = self.run_it(batch(finality='provisional', pending_windows=[{'sale_event_id': 'S1'}]),
                                [comp('federal', '100'), comp('state', '20'), comp('local', '0')])
        self.assertFalse(res['final'])
        self.assertEqual(res['status'], 'provisional')

    def test_unprocessed_event_result_stops_before_the_calculator(self):
        res, _, calc = self.run_it(batch(status='invalid'), [comp('federal', '100')])
        self.assertEqual((res['status'], res['tax']), ('needs_input', None))
        self.assertEqual(calc.calls, [])
        self.assertEqual(res['event_status'], 'invalid')

    def test_malformed_event_result_stops_before_the_calculator(self):
        bad = batch()
        del bad['coverage']
        res, _, calc = self.run_it(bad, [comp('federal', '100')])
        self.assertEqual(res['status'], 'needs_input')
        self.assertEqual(calc.calls, [])

    def test_bad_run_context_calls_neither_stage(self):
        res, proc, calc = self.run_it(batch(), [], run_context=ctx(law_year='2026'))
        self.assertEqual(res['status'], 'needs_input')
        self.assertEqual((proc.calls, calc.calls), ([], []))

    def test_scope_outside_the_run_context_is_unsupported(self):
        res, proc, _ = self.run_it(batch(), [comp('federal', '1')], run_context=ctx(supported_scope=['federal']), scopes=['federal', 'state'])
        self.assertEqual(res['status'], 'unsupported')
        self.assertEqual(proc.calls, [])

    def test_missing_calculator_component_keeps_the_supported_ones(self):
        res, _, _ = self.run_it(batch(), [comp('federal', '100')])
        self.assertIsNone(res['tax']['total'])
        self.assertEqual([c['scope'] for c in res['tax']['components']], ['federal'])
        self.assertFalse(res['final'])

    def test_same_input_twice_is_equal(self):
        comps = [comp('federal', '100'), comp('state', '20'), comp('local', '0')]
        self.assertEqual(self.run_it(batch(), comps)[0], self.run_it(batch(), comps)[0])


class RealStageMappingTests(unittest.TestCase):
    def test_real_annual_federal_result_maps_to_a_federal_component(self):
        engine = AnnualTaxEngine()
        res = run_annual_federal(opening(), events(), CTX, household(engine), engine)
        component = component_from_annual_federal(res['annual_federal'])
        self.assertEqual((component['scope'], component['status'], component['amount']), ('federal', 'provisional', '21934.000'))
        agg = aggregate_tax([component], ['federal'])
        self.assertEqual((agg['status'], agg['total']), ('provisional', '21934'))           # never complete: the calculator is provisional

    def test_unavailable_federal_result_maps_to_null(self):
        component = component_from_annual_federal({'status': 'needs_input', 'bounded_federal_tax': None, 'issues': ['x']})
        self.assertIsNone(aggregate_tax([component], ['federal'])['total'])


if __name__ == '__main__':
    unittest.main()

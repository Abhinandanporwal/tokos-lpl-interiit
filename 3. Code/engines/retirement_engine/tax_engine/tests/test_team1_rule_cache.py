"""Person 1: the per-batch rule memo (annual_tax/rule_cache.py) must change speed only, never results.

A batch of sales used to repeat the same full-table rule scan for every sale. The memo makes each distinct lookup once per batch.
"""
import unittest
from decimal import Decimal

from annual_tax.lot_ledger import HOLDING_RULES
from annual_tax.rule_cache import BatchRules, for_batch
from annual_tax.transactions import process_events
from annual_tax.wash_sales import WASH_RULES
from annual_tax.distributions import CAP_GAIN_DIVIDEND_RULES

ALL_RULES = set(HOLDING_RULES + WASH_RULES + CAP_GAIN_DIVIDEND_RULES)


class CountingRules:
    """Stand-in provider that counts calls and can have its rows changed between batches."""

    def __init__(self, ids=ALL_RULES):
        self.ids, self.calls = set(ids), 0

    def find(self, **kw):
        self.calls += 1
        return [{'fact_id': kw['fact_id'], 'tax_year': 'undated'}] if kw.get('fact_id') in self.ids else []


def batch(sales):
    lots = [{'lot_id': 'L1', 'owner_id': 'o', 'account_id': 'a', 'asset_id': 'X', 'units': str(sales * 10), 'basis': str(sales * 1000),
             'acquisition_date': '2020-01-02', 'how_acquired': 'purchase'}]
    events = [{'event_id': f'S{i}', 'event_type': 'sale', 'owner_id': 'o', 'account_id': 'a', 'asset_id': 'X',
               'effective_date': f'2026-{1 + i % 12:02d}-{1 + i % 27:02d}', 'units': '10', 'gross_proceeds': str(950 + (i % 2) * 100)}
              for i in range(sales)]
    return {'lots': lots}, events


CTX = {'event_year': 2026, 'law_year': 2026}


class RuleCacheTests(unittest.TestCase):
    def test_lookups_do_not_grow_with_the_number_of_sales(self):
        counts = []
        for sales in (5, 60):
            provider = CountingRules()
            opening, events = batch(sales)
            result = process_events(opening, events, CTX, provider)
            self.assertEqual(result.status, 'processed', result.issues)
            counts.append(provider.calls)
        self.assertEqual(counts[0], counts[1])                       # same number of provider scans for 5 sales and for 60
        self.assertLessEqual(counts[1], len(ALL_RULES) + 2)

    def test_memo_answers_equal_the_provider_answers(self):
        provider = CountingRules(ids={'L-B0025-V00011', 'L-B0025-V00013'})
        memo = BatchRules(provider)
        for filters in ({'fact_id': 'L-B0025-V00011'}, {'fact_id': 'L-B0025-V00024'}, {'fact_id': 'L-B0025-V00013'}, {'param': 'x'}, {}):
            for _ in range(2):
                self.assertEqual(memo.find(**filters), provider.find(**filters))
        self.assertEqual(memo.find(fact_id='L-B0025-V00011'), [{'fact_id': 'L-B0025-V00011', 'tax_year': 'undated'}])
        self.assertEqual(memo.find(fact_id='L-B0025-V00024'), [])        # a missing rule stays missing

    def test_a_new_batch_sees_changed_rows(self):
        provider = CountingRules(ids=set())                          # no rules at all: terms cannot be stated
        opening, events = batch(3)
        first = process_events(opening, events, CTX, provider)
        self.assertTrue(first.pending_windows or first.unresolved or first.finality == 'provisional')
        provider.ids = set(ALL_RULES)                                # the rules appear before the next batch
        second = process_events(opening, events, CTX, provider)
        self.assertEqual(second.finality, 'final')                   # nothing from the first batch was remembered
        self.assertEqual({a['term_status'] for s in second.realized_sales for a in s['lot_allocations']}, {'complete'})

    def test_full_output_is_identical_with_the_cache_switched_off(self):
        """The cache may change speed only. Run with it and with it patched out, on the demo year, a synthetic batch and a
        benchmark workload, and compare the whole serialized result."""
        import json
        from pathlib import Path
        from unittest import mock
        from annual_tax.engine import AnnualTaxEngine
        engine = AnnualTaxEngine()
        demo = json.loads((Path(__file__).resolve().parent / 'fixtures' / 'team1' / 'demo_year.json').read_text(encoding='utf-8'), parse_float=Decimal)
        spec = __import__('importlib.util').util.spec_from_file_location('bench', Path(__file__).resolve().parents[1] / 'tools' / 'benchmark_tax_engine.py')
        bench = __import__('importlib.util').util.module_from_spec(spec)
        spec.loader.exec_module(bench)
        opening_b, events_b, _ = bench.build_workload(5, 120)
        cases = [(demo['opening_state'], demo['events'], demo['run_context']), (*batch(25), CTX), (opening_b, events_b, CTX)]
        for opening, events, ctx in cases:
            cached = process_events(opening, events, ctx, engine.policy).to_dict()
            with mock.patch('annual_tax.transactions.for_batch', lambda provider: provider):          # no memo at all
                plain = process_events(opening, events, ctx, engine.policy).to_dict()
            self.assertEqual(cached, plain)
            self.assertEqual(cached['status'], 'processed')

    def test_returned_lists_are_copies(self):
        memo = BatchRules(CountingRules())
        first = memo.find(fact_id='L-B0025-V00011')
        first.append('junk')
        self.assertEqual(memo.find(fact_id='L-B0025-V00011'), [{'fact_id': 'L-B0025-V00011', 'tax_year': 'undated'}])

    def test_unhashable_filters_pass_through_and_none_stays_none(self):
        class AnyFilter:
            calls = 0

            def find(self, **kw):
                AnyFilter.calls += 1
                return []
        provider = AnyFilter()
        memo = BatchRules(provider)
        memo.find(fact_id=['not', 'hashable'])
        memo.find(fact_id=['not', 'hashable'])
        self.assertEqual(AnyFilter.calls, 2)                         # not cached, not an error
        self.assertIsNone(for_batch(None))

    def test_the_memo_is_not_kept_on_the_provider(self):
        provider = CountingRules()
        process_events(*batch(3), CTX, provider)
        self.assertFalse(any(isinstance(v, BatchRules) for v in vars(provider).values()))


if __name__ == '__main__':
    unittest.main()

"""Person 1, Delivery A: purchases, partial sales, FIFO / specific ID, conservation.

SYNTHETIC arithmetic and validation cases only; they certify no tax eligibility.
Expected values are hand-computed in tests/fixtures/team1/delivery_a.json or inline
and are never derived from the production functions.
"""
import copy
import decimal
import json
import unittest
from decimal import Decimal
from pathlib import Path
from annual_tax.transactions import process_events

FIX = json.loads((Path(__file__).resolve().parent / 'fixtures' / 'team1' / 'delivery_a.json').read_text(encoding='utf-8'))
CTX = {'event_year': 2026, 'law_year': 2026, 'dollar_basis': 'nominal_usd', 'policy_id': 'synthetic'}
D = Decimal


def build(case):
    case = copy.deepcopy(case)      # fixtures are shared; tests must never mutate them
    base = FIX['lot']
    opening = {'lots': [{**base, **l} for l in case['opening']]}
    events = [{**base, **e} for e in case['events']]
    return opening, events


def run(name):
    opening, events = build(FIX['cases'][name])
    return opening, events, process_events(opening, events, CTX)


class DeliveryATests(unittest.TestCase):
    def check_expect(self, res, expect):
        self.assertEqual(res.status, 'processed', res.issues)
        sale = res.realized_sales[-1]
        self.assertEqual(sale['gain'], D(expect['gain']))
        self.assertEqual(sale['allocated_basis'], D(expect['allocated_basis']))
        self.assertEqual(sale['net_proceeds'], D(expect['net_proceeds']))
        got = {l.lot_id: (l.units, l.basis) for l in res.remaining_lots}
        want = {k: (D(u), D(b)) for k, (u, b) in expect['remaining'].items()}
        self.assertEqual(got, want)

    def test_v1_partial_sale(self):
        _, _, res = run('v1_partial_sale')
        self.check_expect(res, FIX['cases']['v1_partial_sale']['expect'])

    def test_v2_costs(self):
        _, _, res = run('v2_costs')
        self.check_expect(res, FIX['cases']['v2_costs']['expect'])

    def test_v3_oversell_refused_state_unchanged(self):
        opening, events, res = run('v3_oversell')
        case = FIX['cases']['v3_oversell']
        self.assertEqual(res.status, case['expect_status'])
        self.assertEqual(res.issues[0].code, case['expect_code'])
        self.assertEqual(res.realized_sales, [])
        self.assertEqual([(l.lot_id, l.units, l.basis) for l in res.remaining_lots], [('L1', D('100'), D('1000'))])
        self.assertEqual(opening, build(case)[0])          # caller input untouched
        self.assertEqual(events, build(case)[1])

    def test_v4_duplicate_event_id(self):
        _, _, res = run('v4_duplicate_event')
        self.assertEqual(res.status, 'invalid')
        self.assertEqual(res.issues[0].code, 'duplicate_event_id')
        self.assertEqual(res.realized_sales, [])
        self.assertEqual(res.coverage['events_posted'], 0)

    def test_v7_deterministic_and_inputs_unchanged(self):
        opening, events = build(FIX['cases']['same_date_prorata'])
        o0, e0 = copy.deepcopy(opening), copy.deepcopy(events)
        a = process_events(opening, events, CTX).to_dict()
        b = process_events(opening, events, CTX).to_dict()
        self.assertEqual(a, b)
        self.assertEqual((opening, events), (o0, e0))

    def test_same_date_lots_prorata_weighted_average(self):
        _, _, res = run('same_date_prorata')
        self.check_expect(res, FIX['cases']['same_date_prorata']['expect'])
        allocs = {a['lot_id']: (a['units'], a['allocated_basis']) for a in res.realized_sales[0]['lot_allocations']}
        self.assertEqual(allocs, {'A': (D('30'), D('300')), 'B': (D('20'), D('400'))})
        self.assertEqual(res.issues[0].code, 'same_date_lots_prorated')

    def test_fifo_takes_earliest_lot_first(self):
        _, _, res = run('fifo_earlier_lot_first')
        self.check_expect(res, FIX['cases']['fifo_earlier_lot_first']['expect'])
        self.assertEqual(res.realized_sales[0]['lot_selection_method'], 'fifo_default')

    def test_specific_identification_is_not_supported(self):
        """User decision 13 Nov: FIFO only. Any lot_selection is refused, never silently ignored."""
        opening, events = build(FIX['cases']['v1_partial_sale'])
        events[0]['lot_selection'] = {'method': 'specific_identification', 'evidence': 'standing_instruction',
                                      'allocations': [{'lot_id': 'L1', 'units': '40'}]}
        res = process_events(opening, events, CTX)
        self.assertEqual((res.status, res.issues[0].code), ('unsupported', 'specific_identification_not_supported'))
        self.assertEqual(res.realized_sales, [])

    def test_misspelt_field_is_refused_not_ignored(self):
        opening, events = build(FIX['cases']['v1_partial_sale'])
        events[0]['eligible_selling_fee'] = '10'          # would silently drop a cost if ignored
        res = process_events(opening, events, CTX)
        self.assertEqual((res.status, res.issues[0].code), ('invalid', 'unknown_field'))
        opening, events = build(FIX['cases']['v1_partial_sale'])
        opening['lots'][0]['cost_basis'] = '1000'
        self.assertEqual(process_events(opening, events, CTX).issues[0].code, 'unknown_field')

    def test_refused_batch_carries_only_the_refusal(self):
        """Info notes from earlier sales must not survive an atomic refusal."""
        opening, events = build(FIX['cases']['same_date_prorata'])
        events[0]['sequence'] = 1
        events.append({**events[0], 'event_id': 'S2', 'units': '500', 'sequence': 2, 'effective_date': '2026-03-02'})
        res = process_events(opening, events, CTX)
        self.assertEqual([i.code for i in res.issues], ['insufficient_units'])

    def test_exact_conservation_with_non_terminating_split(self):
        """Three same-date lots of 1 unit/$100; sell 1 unit. Each lot: allocated + remaining basis == 100 exactly."""
        base = FIX['lot']
        opening = {'lots': [{**base, 'lot_id': k, 'units': '1', 'basis': '100', 'acquisition_date': '2024-01-01',
                             'how_acquired': 'purchase'} for k in 'ABC']}
        events = [{**base, 'event_id': 'S1', 'event_type': 'sale', 'effective_date': '2026-03-01', 'units': '1', 'gross_proceeds': '90'}]
        res = process_events(opening, events, CTX)
        self.assertEqual(res.status, 'processed')
        with decimal.localcontext() as c:
            c.prec = 80
            rem = {l.lot_id: l for l in res.remaining_lots}
            for a in res.realized_sales[0]['lot_allocations']:
                self.assertEqual(a['allocated_basis'] + rem[a['lot_id']].basis, D('100'))
                self.assertEqual(a['units'] + rem[a['lot_id']].units, D('1'))
            self.assertEqual(sum(a['units'] for a in res.realized_sales[0]['lot_allocations']), D('1'))
            self.assertEqual(res.realized_sales[0]['gain'], D('90') - res.realized_sales[0]['allocated_basis'])

    def test_float_amount_refused(self):
        opening, events = build(FIX['cases']['v1_partial_sale'])
        events[0]['gross_proceeds'] = 800.0
        res = process_events(opening, events, CTX)
        self.assertEqual((res.status, res.issues[0].code), ('invalid', 'invalid_number'))

    def test_same_day_sales_without_sequence_run_in_input_order(self):
        """Lot A 50u/$500 (older), lot B 50u/$1000. Sale X1 30u for $450 and X2 40u for $1000, same day (ASSUMPTIONS T1-25).
        X1 first: X1 takes 30 of A (basis 300): gain 150; X2 takes 20 of A (200) + 20 of B (400) = 600: gain 400.
        X2 first: X2 takes 40 of A (400): gain 600; X1 takes 10 of A (100) + 20 of B (400) = 500: gain -50."""
        opening = {'lots': [{'lot_id': 'A', 'owner_id': 'O1', 'account_id': 'A1', 'asset_id': 'X', 'units': '50', 'basis': '500', 'acquisition_date': '2024-01-01', 'how_acquired': 'purchase'},
                            {'lot_id': 'B', 'owner_id': 'O1', 'account_id': 'A1', 'asset_id': 'X', 'units': '50', 'basis': '1000', 'acquisition_date': '2024-06-01', 'how_acquired': 'purchase'}]}
        def sale(eid, units, proceeds):
            return {'event_id': eid, 'event_type': 'sale', 'owner_id': 'O1', 'account_id': 'A1', 'asset_id': 'X', 'effective_date': '2026-03-01', 'units': units, 'gross_proceeds': proceeds}
        x1, x2 = sale('X1', '30', '450'), sale('X2', '40', '1000')
        res = process_events(copy.deepcopy(opening), [x1, x2], CTX)
        self.assertEqual(res.status, 'processed')
        self.assertEqual({s['event_id']: s['gain'] for s in res.realized_sales}, {'X1': D('150'), 'X2': D('400')})
        self.assertIn('same_day_input_order', [i.code for i in res.issues])
        res = process_events(copy.deepcopy(opening), [x2, x1], CTX)
        self.assertEqual({s['event_id']: s['gain'] for s in res.realized_sales}, {'X2': D('600'), 'X1': D('-50')})

    def test_same_day_sale_with_sequence_is_ordered(self):
        opening, events = build(FIX['cases']['v1_partial_sale'])
        events[0]['sequence'] = 1
        events.append({**events[0], 'event_id': 'S2', 'units': '10', 'gross_proceeds': '100', 'sequence': 2})
        res = process_events(opening, events, CTX)
        self.assertEqual(res.status, 'processed')
        self.assertEqual([s['event_id'] for s in res.realized_sales], ['S1', 'S2'])
        self.assertEqual(res.remaining_lots[0].units, D('50'))

    def test_unknown_basis_needs_input_no_gain(self):
        opening, events = build(FIX['cases']['v1_partial_sale'])
        opening['lots'][0]['basis'] = None
        res = process_events(opening, events, CTX)
        self.assertEqual((res.status, res.issues[0].code), ('needs_input', 'lot_basis_unknown'))
        self.assertEqual(res.realized_sales, [])

    def test_unknown_how_acquired_not_defaulted_to_purchase(self):
        opening, events = build(FIX['cases']['v1_partial_sale'])
        del opening['lots'][0]['how_acquired']
        res = process_events(opening, events, CTX)
        self.assertEqual(res.remaining_lots[0].how_acquired, 'unknown')

    def test_unusable_opening_state_gives_unavailable_not_empty(self):
        opening, events = build(FIX['cases']['v1_partial_sale'])
        opening['lots'][0]['units'] = '-1'
        res = process_events(opening, events, CTX)
        self.assertEqual(res.status, 'invalid')
        self.assertIsNone(res.remaining_lots)

    def test_unsupported_event_type_refused(self):
        opening, events = build(FIX['cases']['v1_partial_sale'])
        events[0]['event_type'] = 'transfer'
        res = process_events(opening, events, CTX)
        self.assertEqual((res.status, res.issues[0].code), ('unsupported', 'unsupported_event_type'))

    def test_other_owner_cannot_sell_lot(self):
        opening, events = build(FIX['cases']['v1_partial_sale'])
        events[0]['owner_id'] = 'O2'
        res = process_events(opening, events, CTX)
        self.assertEqual((res.status, res.issues[0].code), ('invalid', 'unknown_holding'))

    def test_basis_conservation(self):
        """Remaining basis + allocated basis equals opening basis + purchase basis (hand total: 600 + 800 + 505 = 1905)."""
        opening, events = build(FIX['cases']['same_date_prorata'])
        base = FIX['lot']
        events = [{**base, 'event_id': 'P9', 'event_type': 'purchase', 'lot_id': 'C', 'units': '25', 'gross_amount': '500',
                   'eligible_cost': '5', 'effective_date': '2026-01-05'},
                  {**base, 'event_id': 'S9', 'event_type': 'sale', 'units': '120', 'gross_proceeds': '3000', 'effective_date': '2026-04-01'}]
        res = process_events(opening, events, CTX)
        self.assertEqual(res.status, 'processed', res.issues)
        total_in = D('600') + D('800') + D('505')                    # A + B + purchase lot C incl. $5 cost
        remaining = sum(l.basis for l in res.remaining_lots)
        self.assertEqual(remaining + res.realized_sales[0]['allocated_basis'], total_in)
        self.assertEqual(sum(l.units for l in res.remaining_lots) + D('120'), D('125'))


if __name__ == '__main__':
    unittest.main()

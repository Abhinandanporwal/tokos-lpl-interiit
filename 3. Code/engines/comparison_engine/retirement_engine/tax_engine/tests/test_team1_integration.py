"""Person 1: A+B+C integration. One year of mixed activity through process_events.

SYNTHETIC. Every expected number below is worked out by hand in the docstring, never taken from the engine.

The year (owner O1):
  opening L1 = 100 X, basis 1000 (2024-01-02);   opening L2 = 50 Y, basis 500 (2024-06-01)
  02-10  X dividend 30, fully reinvested into lot R1 (3 units)                      (B: distribution)
  03-01  sell 60 X for 540: FIFO from L1, basis 600, raw loss 60                    (A: sale)
  03-20  buy lot P1 = 20 X for 160                                                  (A: purchase)
  04-01  sell 10 Y for 40: basis 10/50 x 500 = 100, raw loss 60
  04-15  buy 10 Y inside an IRA (tax_advantaged purchase)                           (B: IRA trigger)
  IRA    basis 6000, year-end value 24000, distributions 4000                       (C: Form 8606)
  06-01  annuity withdrawal 1500, value 12000, investment 10000                     (C: income-first)
  fail   annuity payment for two lives (unsupported, fail-soft)                     (C: fail-soft)

Hand-worked results:
  X loss 60 on 60 units = $1 per unit. Replacements inside +/-30 days, earliest first: R1 (3 units, 19 days before),
  P1 (20 units, 19 days after) = 23 units, so disallowed 23, adjusted gain -37.
  R1 basis 30 + 3 = 33, P1 basis 160 + 20 = 180, L1 keeps 40 units / 400.
  Y loss 60, the IRA bought 10 units back = all 10 sold units: disallowed 60, adjusted gain 0, no basis added anywhere.
  IRA: line 9 = 24000 + 4000 = 28000, ratio 6000/28000 = 0.2142 -> 0.214, nontaxable 856, taxable 3144, basis left 5144.
  Annuity withdrawal: taxable = min(1500, 12000 - 10000) = 1500; investment stays 10000 - 0 = 10000 (income comes out first).
  Income total: dividend 30 + IRA 3144 + annuity 1500 = 4674 (taxable record amounts).
"""
import copy
import json
import unittest
from decimal import Decimal
from pathlib import Path
from annual_tax.transactions import process_events
from annual_tax.retirement import IRA_RULES
from annual_tax.annuity import EXCHANGE_RULES, PAYMENT_RULES, SURRENDER_RULES, WITHDRAWAL_RULES
from annual_tax.lot_ledger import HOLDING_RULES
from annual_tax.wash_sales import WASH_RULES

D = Decimal
ROOT = Path(__file__).resolve().parents[1]
CTX = {'event_year': 2026, 'law_year': 2026, 'dollar_basis': 'nominal_usd', 'policy_id': 'synthetic'}
ACCOUNT_TYPES = {'ira_distribution', 'roth_conversion', 'annuity_withdrawal', 'annuity_payment'}


class Rules:
    TABLE_V = {65: '20.0'}

    def __init__(self):
        self.ids = set(IRA_RULES + WITHDRAWAL_RULES + SURRENDER_RULES + EXCHANGE_RULES + PAYMENT_RULES + HOLDING_RULES + WASH_RULES)

    def find(self, **kw):
        if kw.get('param') == 'expected_return_multiple_one_life_table_v':
            return [{'fact_id': f'T{a}', 'tax_year': 'undated', 'value_std': v, 'condition': f'TABLE V ONE LIFE; age {a}'} for a, v in self.TABLE_V.items()]
        f = kw['fact_id']
        year = '2025' if f.startswith('L-B0446') or f == 'L-B0025-V00024' else 'undated'
        return [{'fact_id': f, 'tax_year': year}] if f in self.ids else []


def opening():
    return {'lots': [
        {'lot_id': 'L1', 'owner_id': 'O1', 'account_id': 'A1', 'asset_id': 'X', 'units': '100', 'basis': '1000',
         'acquisition_date': '2024-01-02', 'how_acquired': 'purchase'},
        {'lot_id': 'L2', 'owner_id': 'O1', 'account_id': 'A1', 'asset_id': 'Y', 'units': '50', 'basis': '500',
         'acquisition_date': '2024-06-01', 'how_acquired': 'purchase'}]}


def ev(eid, etype, date, asset='X', account='A1', **f):
    return {'event_id': eid, 'event_type': etype, 'owner_id': 'O1', 'account_id': account, 'asset_id': asset, 'effective_date': date, **f}


LEDGER = [
    ev('D1', 'distribution', '2026-02-10', tax_bucket='taxable', components=[{'character': 'ordinary_dividend', 'amount': '30'}],
       reinvestment={'lot_id': 'R1', 'units': '3', 'amount': '30'}),
    ev('S1', 'sale', '2026-03-01', units='60', gross_proceeds='540'),
    ev('P1', 'purchase', '2026-03-20', lot_id='P1', units='20', gross_amount='160'),
    ev('S2', 'sale', '2026-04-01', asset='Y', units='10', gross_proceeds='40'),
    ev('P2', 'purchase', '2026-04-15', asset='Y', account='IRA1', lot_id='IRAY', units='10', gross_amount='50', tax_bucket='tax_advantaged'),
]
ACCOUNT = [
    {'event_id': 'I1', 'event_type': 'ira_distribution', 'owner_id': 'O1', 'account_id': 'ALL_TRAD_IRA', 'effective_date': '2026-12-31',
     'distributions': '4000', 'conversions': '0', 'year_end_value': '24000', 'basis': '6000'},
    {'event_id': 'N1', 'event_type': 'annuity_withdrawal', 'owner_id': 'O1', 'account_id': 'ANN1', 'effective_date': '2026-06-01', 'kind': 'withdrawal',
     'amount_received': '1500', 'contract_value_before': '12000', 'investment_in_contract_before': '10000'},
]
FAILSOFT = [{'event_id': 'N2', 'event_type': 'annuity_payment', 'owner_id': 'O1', 'account_id': 'ANN2', 'effective_date': '2026-07-01',
             'amount_received': '12000', 'annual_payment_at_start': '12000', 'age_at_annuity_start': 65,
             'investment_in_contract_at_start': '120000', 'excluded_in_prior_years': '0', 'lives': 2}]


def run(events, rules=None, opening_state=None):
    return process_events(opening_state or opening(), copy.deepcopy(events), dict(CTX), rules or Rules())


def by_event(res):
    return {r.get('event_id', r['event_type']): r for r in res.characterized_income}


def ledger_view(res):
    d = res.to_dict()
    return {'sales': d['realized_sales'], 'lots': d['remaining_lots'], 'cash': d['cash_flows'],
            'income': [r for r in d['characterized_income'] if r.get('event_type') not in ACCOUNT_TYPES]}


def account_view(res):
    d = res.to_dict()
    return {'income': [r for r in d['characterized_income'] if r.get('event_type') in ACCOUNT_TYPES], 'states': d['account_states']}


class IntegrationABC(unittest.TestCase):
    def setUp(self):
        self.res = run(LEDGER + ACCOUNT)

    def test_batch_processes_and_is_final(self):
        """No pending window, no unsupported issue, nothing unresolved: final."""
        self.assertEqual((self.res.status, self.res.finality, self.res.unresolved), ('processed', 'final', []))
        self.assertEqual(self.res.wash_sale_coverage_basis, 'assumed_complete')

    def test_x_sale_wash_adjusted_by_reinvested_dividend_and_purchase(self):
        s = {r['event_id']: r for r in self.res.realized_sales}['S1']
        self.assertEqual((s['gain'], s['disallowed_loss'], s['adjusted_gain']), (D('-60'), D('23'), D('-37')))
        self.assertEqual(s['wash_sale_status'], 'final_adjusted')
        self.assertEqual({a['term'] for a in s['lot_allocations']}, {'long_term'})

    def test_replacement_lots_carry_the_deferred_loss_and_tacked_holding_period(self):
        lots = {l.lot_id: l for l in self.res.remaining_lots}
        self.assertEqual((lots['R1'].units, lots['R1'].basis), (D('3'), D('33')))
        self.assertEqual((lots['P1'].units, lots['P1'].basis), (D('20'), D('180')))
        self.assertEqual((lots['L1'].units, lots['L1'].basis), (D('40'), D('400')))
        self.assertEqual(str(lots['R1'].holding_start), '2024-01-02')

    def test_ira_trigger_disallows_the_whole_y_loss_and_adds_no_basis(self):
        s = {r['event_id']: r for r in self.res.realized_sales}['S2']
        self.assertEqual((s['gain'], s['disallowed_loss'], s['adjusted_gain']), (D('-60'), D('60'), D('0')))
        lots = {l.lot_id: l for l in self.res.remaining_lots}
        self.assertNotIn('IRAY', lots)
        self.assertEqual((lots['L2'].units, lots['L2'].basis), (D('40'), D('400')))
        self.assertIn('wash_sale_loss_not_recoverable_in_tax_advantaged_account', [i.code for i in self.res.issues])

    def test_income_records(self):
        inc = {r.get('event_type') or r['character']: r for r in self.res.characterized_income}
        self.assertEqual(inc['ira_distribution']['amount'], D('3144'))
        self.assertEqual(inc['ira_distribution']['pro_rata_ratio'], D('0.214'))
        self.assertEqual(inc['ira_distribution']['rule_status'], 'complete')          # Form 8606 records are 2025: in force (T1-26)
        self.assertEqual(inc['annuity_withdrawal']['amount'], D('1500'))
        self.assertEqual(inc['ordinary_dividend']['amount'], D('30'))
        total = sum(r['income_inclusion_amount'] for r in self.res.characterized_income if r['income_inclusion_amount'] is not None)
        self.assertEqual(total, D('4674'))

    def test_account_states(self):
        st = self.res.account_states
        self.assertEqual([s['ira_basis_after'] for s in st if 'ira_basis_after' in s], [D('5144')])
        self.assertEqual([s['investment_in_contract'] for s in st if 'investment_in_contract' in s], [D('10000')])   # income comes out first

    def test_no_cross_contamination_between_ledger_and_account_events(self):
        full = run(LEDGER + ACCOUNT)
        self.assertEqual(ledger_view(full), ledger_view(run(LEDGER)))
        self.assertEqual(account_view(full), account_view(run(ACCOUNT)))

    def test_event_order_in_the_input_does_not_change_results(self):
        a = run(LEDGER + ACCOUNT).to_dict()
        b = run(list(reversed(LEDGER + ACCOUNT))).to_dict()
        for k in ('realized_sales', 'remaining_lots', 'account_states'):
            self.assertEqual(sorted(map(str, a[k])), sorted(map(str, b[k])), k)

    def test_inputs_unmutated_second_run_identical_and_json_safe(self):
        events, op = copy.deepcopy(LEDGER + ACCOUNT), opening()
        before_e, before_o = copy.deepcopy(events), copy.deepcopy(op)
        r1 = process_events(op, events, dict(CTX), Rules())
        r2 = process_events(op, events, dict(CTX), Rules())
        self.assertEqual((events, op), (before_e, before_o))
        self.assertEqual(r1.to_dict(), r2.to_dict())
        json.dumps(r1.to_dict(), default=str)


class IntegrationFailSoft(unittest.TestCase):
    def test_one_unsupported_event_leaves_everything_else_unchanged(self):
        """Adding a two-life annuity payment (unsupported): ledger and other account results identical, finality provisional, one unresolved record."""
        base, plus = run(LEDGER + ACCOUNT), run(LEDGER + ACCOUNT + FAILSOFT)
        self.assertEqual(ledger_view(plus), ledger_view(base))
        self.assertEqual([r for r in account_view(plus)['income'] if r['event_id'] != 'N2'], account_view(base)['income'])
        bad = [r for r in plus.characterized_income if r['event_id'] == 'N2'][0]
        self.assertEqual((bad['amount'], bad['inclusion_status']), (None, 'unsupported'))
        self.assertEqual((plus.status, plus.finality), ('processed', 'provisional'))
        self.assertEqual(len(plus.unresolved), 1)
        self.assertIn('annuity_second_age_missing', [i.code for i in plus.issues])          #: two lives without the second age (before: annuity_joint_life_not_supported)

    def test_malformed_event_refuses_the_whole_batch_and_returns_opening_lots(self):
        bad = {**ACCOUNT[1], 'amount_received': 1500.5}                                   # float
        res = run(LEDGER + [bad])
        self.assertEqual((res.status, res.realized_sales, res.characterized_income), ('invalid', [], []))
        self.assertEqual({l.lot_id: (l.units, l.basis) for l in res.remaining_lots}, {'L1': (D('100'), D('1000')), 'L2': (D('50'), D('500'))})

    def test_missing_rules_give_pending_wash_sales_and_unsupported_account_records(self):
        res = process_events(opening(), copy.deepcopy(LEDGER + ACCOUNT), dict(CTX), None)
        self.assertEqual(res.finality, 'provisional')
        self.assertTrue(res.pending_windows)
        self.assertTrue(all(r['amount'] is None for r in res.characterized_income if r.get('event_type') in ACCOUNT_TYPES))


class IntegrationRealRules(unittest.TestCase):
    def test_same_numbers_with_the_real_supplied_rule_tables(self):
        from annual_tax.policy import Policy
        data = ROOT / 'TAX_DATA_STANDARD'
        if not data.exists():
            self.skipTest('TAX_DATA_STANDARD not present')
        res = run(LEDGER + ACCOUNT, rules=Policy(data))
        sales = {r['event_id']: r for r in res.realized_sales}
        self.assertEqual((sales['S1']['adjusted_gain'], sales['S2']['adjusted_gain']), (D('-37'), D('0')))
        self.assertEqual([r['amount'] for r in res.characterized_income if r.get('event_type') == 'ira_distribution'], [D('3144')])
        self.assertEqual(res.status, 'processed')


class RejectionMessages(unittest.TestCase):
    """A rejected batch must say WHY, WHAT and WHERE: code, path (event index and field), event id and type, and the offending figures."""
    def reject(self, mutate):
        events = copy.deepcopy(LEDGER + ACCOUNT)
        mutate(events)
        res = run(events)
        self.assertNotEqual(res.status, 'processed')
        self.assertEqual((res.realized_sales, res.characterized_income), ([], []))
        return res.issues[0]

    def test_float_names_the_event_and_the_field(self):
        i = self.reject(lambda e: e[1].update(gross_proceeds=540.5))
        self.assertEqual((i.code, i.path), ('invalid_number', 'events/1/gross_proceeds'))
        for text in ("event_id='S1'", "event_type='sale'", 'gross_proceeds', 'float', 'Batch rejected', 'nothing was posted'):
            self.assertIn(text, i.message)

    def test_misspelt_field_is_named(self):
        i = self.reject(lambda e: e[1].update(gross_procedes='540'))
        self.assertEqual((i.code, i.path), ('unknown_field', 'events/1'))
        self.assertIn('gross_procedes', i.message)

    def test_oversell_names_the_sale_units_asked_and_held(self):
        i = self.reject(lambda e: e[1].update(units='1000'))
        self.assertEqual((i.code, i.path), ('insufficient_units', 'events/1'))
        for text in ("event_id='S1'", '2026-03-01', 'Asked to sell 1000', '103 units held', 'L1'):
            self.assertIn(text, i.message)

    def test_runtime_refusals_name_event_and_place(self):
        i = self.reject(lambda e: e.append({**e[-2], 'event_id': 'I2'}))
        self.assertEqual((i.code, i.path), ('duplicate_aggregate', 'events/%d' % (len(LEDGER) + len(ACCOUNT))))
        for text in ("event_id='I2'", "event_type='ira_distribution'"):
            self.assertIn(text, i.message)
        i = self.reject(lambda e: e.insert(0, ev('P9', 'purchase', '2026-03-20', lot_id='L1', units='1', gross_amount='1')))
        self.assertEqual((i.code, i.path), ('duplicate_lot_id', 'events/0/lot_id'))
        self.assertIn("event_id='P9'", i.message)
        i = self.reject(lambda e: e.insert(0, ev('S9', 'sale', '2026-03-01', asset='ZZZ', units='1', gross_proceeds='1')))
        self.assertEqual((i.code, i.path), ('unknown_holding', 'events/0'))
        self.assertIn("event_id='S9'", i.message)

    def test_missing_field_and_bad_date_and_duplicate(self):
        i = self.reject(lambda e: e[2].pop('lot_id'))
        self.assertEqual((i.code, i.path), ('missing_field', 'events/2/lot_id'))
        i = self.reject(lambda e: e[1].update(effective_date='2026-13-01'))
        self.assertEqual((i.code, i.path), ('invalid_date', 'events/1/effective_date'))
        i = self.reject(lambda e: e.append(copy.deepcopy(e[0])))
        self.assertEqual(i.code, 'duplicate_event_id')
        self.assertIn("'D1'" if "'D1'" in i.message else 'D1', i.message)


class DemoScript(unittest.TestCase):
    def test_demo_file_and_script_run_and_match_the_hand_numbers(self):
        """The manual-test file demo_year.json is the same year as above; the demo script must run on it and on --raw."""
        import contextlib, io, importlib.util
        base = ROOT / 'tests' / 'fixtures' / 'team1'
        spec = importlib.util.spec_from_file_location('demo_run', base / 'demo_run.py')
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        doc = json.loads((base / 'demo_year.json').read_text(encoding='utf-8'), parse_float=Decimal)
        self.assertEqual((doc['events'], doc['opening_state']), (LEDGER + ACCOUNT, opening()))
        for argv in (['demo_run.py'], ['demo_run.py', str(base / 'demo_year.json'), '--raw']):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(mod.main(argv), 0)
        self.assertIn('S1', out.getvalue())


if __name__ == '__main__':
    unittest.main()

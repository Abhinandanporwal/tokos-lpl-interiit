"""Person 1, Delivery C: traditional IRA pro-rata, Roth, annuity events.

SYNTHETIC cases; expected values are worked out by hand in each docstring, never from the production code.
They certify mechanics against the supplied rule text (Form 8606 lines, income-first, 1035) and NOT eligibility
or the 10% additional tax (not evaluated). A different person must still review them.
"""
import copy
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
CTX = {'event_year': 2026, 'law_year': 2026}


class Rules:
    def __init__(self, ids, years=None):
        self.ids, self.years = set(ids), years or {}
    TABLE_V = {65: '20.0', 70: '16.0'}          # Pub 939 Table V one life (supplied rows): only the ages the tests use

    def find(self, **kw):
        if kw.get('param') == 'expected_return_multiple_one_life_table_v':
            return [{'fact_id': f'T{a}', 'tax_year': 'undated', 'value_std': v, 'condition': f'TABLE V ONE LIFE; age {a}'} for a, v in self.TABLE_V.items()]
        f = kw['fact_id']
        return [{'fact_id': f, 'tax_year': self.years.get(f, 'undated')}] if f in self.ids else []


ALL = Rules(IRA_RULES + WITHDRAWAL_RULES + SURRENDER_RULES + EXCHANGE_RULES + PAYMENT_RULES + HOLDING_RULES + WASH_RULES,
            {f: '2025' for f in IRA_RULES if f.startswith('L-B0446')})


def ira(eid='I1', dist='0', conv='0', value='0', basis='0', date='2026-12-31', owner='O1', **extra):
    return {'event_id': eid, 'event_type': 'ira_distribution', 'owner_id': owner, 'account_id': 'ALL_TRAD_IRA', 'effective_date': date,
            'distributions': dist, 'conversions': conv, 'year_end_value': value, 'basis': basis, **extra}


def ann(etype, eid='A1', **f):
    return {'event_id': eid, 'event_type': etype, 'owner_id': 'O1', 'account_id': 'ANN1', 'effective_date': '2026-06-01', **f}


def run(events, rules=ALL, ctx=None):
    return process_events({'lots': []}, events, ctx or CTX, rules)


def by_type(res):
    return {r['event_type']: r for r in res.characterized_income}


class IraTests(unittest.TestCase):
    def test_pro_rata_distribution_only(self):
        """basis 6000, year-end value 24000, distributions 4000. Line 9 = 24000+4000 = 28000; line 10 = 6000/28000 = 0.2142.. -> 0.214.
        Nontaxable 4000 x 0.214 = 856; taxable 3144; basis left 6000 - 856 = 5144."""
        res = run([ira(dist='4000', value='24000', basis='6000')])
        r = by_type(res)['ira_distribution']
        self.assertEqual((r['pro_rata_ratio'], r['nontaxable_amount'], r['amount'], r['income_inclusion_amount']), (D('0.214'), D('856'), D('3144'), D('3144')))
        self.assertEqual(r['inclusion_status'], 'computed_form_8606_pro_rata')
        self.assertEqual(r['rule_status'], 'complete')                        # Form 8606 records are 2025: newest supplied, in force (T1-26)
        self.assertEqual(res.account_states[0]['ira_basis_after'], D('5144'))
        self.assertEqual((r['additional_tax_status'], r['additional_tax_base']), ('base_provided_for_tax_calculation', D('3144')))

    def test_distribution_and_roth_conversion_same_year(self):
        """dist 2000 + conversion 2000, value 24000, basis 6000: line 9 = 28000, ratio 0.214. Each: nontaxable 428, taxable 1572. Basis left 5144."""
        res = run([ira(dist='2000', conv='2000', value='24000', basis='6000')])
        t = by_type(res)
        self.assertEqual((t['ira_distribution']['amount'], t['roth_conversion']['amount']), (D('1572'), D('1572')))
        self.assertEqual(res.account_states[0]['ira_basis_after'], D('5144'))

    def test_ratio_capped_at_one_and_zero_basis(self):
        """basis 50000, value 1000, dist 1000: line 9 = 2000, ratio 25 -> capped 1.000: nothing taxable, basis left 49000. Zero basis: all taxable."""
        r = by_type(run([ira(dist='1000', value='1000', basis='50000')]))['ira_distribution']
        self.assertEqual((r['pro_rata_ratio'], r['amount']), (D('1'), D('0')))
        r = by_type(run([ira(dist='1000', value='9000', basis='0')]))['ira_distribution']
        self.assertEqual((r['pro_rata_ratio'], r['amount']), (D('0'), D('1000')))

    def test_prior_year_balance_is_never_used_and_zero_activity_is_not_income(self):
        res = run([ira(dist='0', conv='0', value='24000', basis='6000')])
        self.assertEqual(res.characterized_income, [])
        self.assertEqual(res.account_states[0]['ira_basis_after'], D('6000'))

    def test_special_computation_and_missing_rules_are_fail_soft(self):
        sale_free = [ira(dist='4000', value='24000', basis='6000', has_current_year_nondeductible_contribution=True)]
        res = run(sale_free)
        r = res.characterized_income[0]
        self.assertEqual((res.status, res.finality, r['amount'], r['inclusion_status']), ('processed', 'provisional', None, 'unsupported'))
        self.assertEqual(res.issues[0].code, 'ira_special_computation_required')
        res = run([ira(dist='4000', value='24000', basis='6000')], rules=None)
        self.assertEqual((res.characterized_income[0]['amount'], res.issues[0].code), (None, 'retirement_rules_unavailable'))

    def test_one_aggregate_per_owner_per_year(self):
        res = run([ira('I1', dist='1', value='9'), ira('I2', dist='1', value='9', date='2026-12-30')])
        self.assertEqual((res.status, res.issues[0].code), ('invalid', 'duplicate_aggregate'))
        res = run([ira('I1', dist='1', value='9'), ira('I2', dist='1', value='9', owner='O2')])         # different owner is fine
        self.assertEqual(res.status, 'processed')

    def test_negative_or_float_amounts_refused(self):
        self.assertEqual(run([ira(dist='-1')]).issues[0].code, 'invalid_amount')
        self.assertEqual(run([ira(dist=4000.0)]).issues[0].code, 'invalid_number')

    def test_real_supplied_rules_give_the_same_numbers(self):
        from annual_tax.policy import Policy
        data = ROOT / 'TAX_DATA_STANDARD'
        if not data.exists():
            self.skipTest('TAX_DATA_STANDARD not present')
        r = by_type(run([ira(dist='4000', value='24000', basis='6000')], rules=Policy(data)))['ira_distribution']
        self.assertEqual((r['amount'], r['rule_status']), (D('3144'), 'complete'))


class RothTests(unittest.TestCase):
    def roth(self, gross, taxable):
        return {'event_id': 'R1', 'event_type': 'roth_distribution', 'owner_id': 'O1', 'account_id': 'ROTH1', 'effective_date': '2026-05-01',
                'gross_amount': gross, 'taxable_part': taxable}

    def test_reported_taxable_part_is_carried_once_not_recomputed(self):
        r = run([self.roth('1000', '200')]).characterized_income
        self.assertEqual((len(r), r[0]['amount'], r[0]['gross_amount'], r[0]['inclusion_status']), (1, D('200'), D('1000'), 'caller_reported_taxable_part_not_recomputed'))

    def test_taxable_part_cannot_exceed_gross(self):
        self.assertEqual(run([self.roth('100', '200')]).issues[0].code, 'invalid_amount')


class AnnuityTests(unittest.TestCase):
    def test_withdrawal_is_income_first(self):
        """Value 12000, investment in contract 10000: income on the contract = 2000. Withdraw 1500: all taxable, investment stays 10000.
        Withdraw 3000: 2000 taxable, 1000 nontaxable, investment left 9000."""
        r = by_type(run([ann('annuity_withdrawal', amount_received='1500', contract_value_before='12000', investment_in_contract_before='10000')]))['annuity_withdrawal']
        self.assertEqual((r['amount'], r['nontaxable_amount'], r['inclusion_status']), (D('1500'), D('0'), 'income_first_withdrawal'))
        res = run([ann('annuity_withdrawal', amount_received='3000', contract_value_before='12000', investment_in_contract_before='10000')])
        r = by_type(res)['annuity_withdrawal']
        self.assertEqual((r['amount'], r['nontaxable_amount']), (D('2000'), D('1000')))
        self.assertEqual(res.account_states[0]['investment_in_contract'], D('9000'))

    def test_contract_loan_is_treated_like_a_withdrawal(self):
        r = by_type(run([ann('annuity_withdrawal', kind='loan', amount_received='500', contract_value_before='12000', investment_in_contract_before='10000')]))['annuity_withdrawal']
        self.assertEqual((r['amount'], r['inclusion_status']), (D('500'), 'income_first_contract_loan'))

    def test_withdrawal_when_value_below_investment_has_no_income(self):
        res = run([ann('annuity_withdrawal', amount_received='500', contract_value_before='9000', investment_in_contract_before='10000')])
        r = by_type(res)['annuity_withdrawal']
        self.assertEqual((r['amount'], r['nontaxable_amount']), (D('0'), D('500')))
        self.assertEqual(res.account_states[0]['investment_in_contract'], D('9500'))

    def test_surrender(self):
        """Received 13000, investment 10000: 3000 taxable. Received 9000: 0 taxable (a loss is not computed here)."""
        self.assertEqual(by_type(run([ann('annuity_surrender', amount_received='13000', investment_in_contract_before='10000')]))['annuity_surrender']['amount'], D('3000'))
        r = by_type(run([ann('annuity_surrender', amount_received='9000', investment_in_contract_before='10000')]))['annuity_surrender']
        self.assertEqual(r['amount'], D('0'))

    def test_direct_1035_exchange_is_tax_free_and_carries_investment(self):
        res = run([ann('annuity_exchange', to_account_id='ANN2', investment_in_contract_before='10000', direct_exchange=True)])
        r = res.characterized_income[0]
        self.assertEqual((r['amount'], r['inclusion_status']), (D('0'), 'tax_free_direct_1035_exchange'))
        self.assertEqual((res.account_states[0]['account_id'], res.account_states[0]['investment_in_contract']), ('ANN2', D('10000')))

    def test_partial_or_indirect_exchange_unsupported(self):
        for extra, code in (({'partial': True, 'direct_exchange': True}, 'annuity_partial_exchange_not_supported'), ({}, 'annuity_exchange_not_direct')):
            res = run([ann('annuity_exchange', to_account_id='ANN2', investment_in_contract_before='10000', **extra)])
            self.assertEqual((res.characterized_income[0]['amount'], res.issues[0].code), (None, code))

    def payment(self, **f):
        base = dict(amount_received='12000', annual_payment_at_start='12000', age_at_annuity_start=65,
                    investment_in_contract_at_start='120000', excluded_in_prior_years='0')
        return ann('annuity_payment', **{**base, **f})

    def test_annuitized_payment_exclusion_ratio(self):
        """Age 65: Table V multiple 20.0. Expected return = 12000 x 20.0 = 240000; ratio = 120000/240000 = 0.5.
        Received 12000: excluded 6000, taxable 6000, cumulative excluded 6000."""
        res = run([self.payment()])
        r = res.characterized_income[0]
        self.assertEqual((r['expected_return'], r['exclusion_ratio'], r['nontaxable_amount'], r['amount']), (D('240000'), D('0.5'), D('6000'), D('6000')))
        self.assertEqual((r['inclusion_status'], r['expected_return_multiple']), ('exclusion_ratio_single_life_table_v', D('20.0')))
        self.assertEqual(res.account_states[0]['excluded_cumulative'], D('6000'))

    def test_exclusion_stops_when_investment_is_recovered(self):
        """118000 already excluded of 120000: only 2000 room. Received 12000: excluded 2000 (not 6000), taxable 10000, cumulative 120000."""
        res = run([self.payment(excluded_in_prior_years='118000')])
        r = res.characterized_income[0]
        self.assertEqual((r['nontaxable_amount'], r['amount']), (D('2000'), D('10000')))
        self.assertEqual(res.account_states[0]['excluded_cumulative'], D('120000'))
        self.assertEqual(run([self.payment(excluded_in_prior_years='120000')]).characterized_income[0]['amount'], D('12000'))

    def test_ratio_capped_at_one_and_partial_year(self):
        r = run([self.payment(investment_in_contract_at_start='300000')]).characterized_income[0]       # 300000 > 240000 expected: ratio 1
        self.assertEqual((r['exclusion_ratio'], r['amount']), (D('1'), D('0')))
        # Age 70 multiple 16.0: payment 6000/yr, investment 48000: expected 96000, ratio 0.5; received 3000: excluded 1500, taxable 1500.
        r = run([self.payment(age_at_annuity_start=70, annual_payment_at_start='6000', investment_in_contract_at_start='48000',
                              amount_received='3000')]).characterized_income[0]
        self.assertEqual((r['exclusion_ratio'], r['nontaxable_amount'], r['amount']), (D('0.5'), D('1500'), D('1500')))

    def test_joint_life_unknown_age_and_missing_rules_are_unsupported(self):
        for extra, code in (({'lives': 2}, 'annuity_second_age_missing'), ({'lives': 3}, 'annuity_joint_life_not_supported'), ({'age_at_annuity_start': 3}, 'annuity_table_unavailable')):      #: two lives need the second age (Table VI)
            res = run([self.payment(**extra)])
            self.assertEqual((res.characterized_income[0]['amount'], res.issues[0].code), (None, code))
        self.assertEqual(run([self.payment()], rules=None).issues[0].code, 'annuity_rules_unavailable')

    def test_real_supplied_table_v_gives_the_same_multiple(self):
        from annual_tax.policy import Policy
        data = ROOT / 'TAX_DATA_STANDARD'
        if not data.exists():
            self.skipTest('TAX_DATA_STANDARD not present')
        r = run([self.payment()], rules=Policy(data)).characterized_income[0]
        self.assertEqual((r['expected_return_multiple'], r['amount']), (D('20.0'), D('6000')))

    def test_every_table_v_age_resolves_with_the_real_rows_and_multiples_fall_with_age(self):
        """Catches condition-text parsing gaps the age-65 test cannot: ages 5 to 115 must all resolve and the multiple must not rise with age."""
        from annual_tax.policy import Policy
        from annual_tax.annuity import table_v_multiple
        data = ROOT / 'TAX_DATA_STANDARD'
        if not data.exists():
            self.skipTest('TAX_DATA_STANDARD not present')
        pol = Policy(data)
        values = [table_v_multiple(pol, age) for age in range(5, 116)]
        self.assertNotIn(None, values)
        self.assertTrue(all(a >= b for a, b in zip(values, values[1:])))

    def test_taxable_withdrawals_carry_the_additional_tax_base_for_the_tax_calculation(self):
        r = by_type(run([ann('annuity_withdrawal', amount_received='1500', contract_value_before='12000',
                             investment_in_contract_before='10000')]))['annuity_withdrawal']
        self.assertEqual((r['additional_tax_base'], r['additional_tax_status']), (D('1500'), 'base_provided_for_tax_calculation'))

    def test_missing_rules_are_fail_soft(self):
        res = run([ann('annuity_surrender', amount_received='13000', investment_in_contract_before='10000')], rules=Rules(()))
        self.assertEqual((res.status, res.characterized_income[0]['amount'], res.issues[0].code), ('processed', None, 'annuity_rules_unavailable'))

    def test_unknown_field_refused(self):
        self.assertEqual(run([ann('annuity_surrender', amount_received='1', investment_in_contract_before='1', surrender_charge='5')]).issues[0].code, 'unknown_field')


class MixedBatchTests(unittest.TestCase):
    def test_unsupported_account_event_does_not_stop_the_ledger(self):
        """A sale (basis 400, gain 400) plus an unsupported IRA event: the sale is computed, the IRA record is unsupported, finality provisional."""
        opening = {'lots': [{'lot_id': 'L1', 'owner_id': 'O1', 'account_id': 'A1', 'asset_id': 'X', 'units': '100', 'basis': '1000',
                             'acquisition_date': '2024-01-02', 'how_acquired': 'purchase'}]}
        events = [{'event_id': 'S1', 'event_type': 'sale', 'owner_id': 'O1', 'account_id': 'A1', 'asset_id': 'X', 'effective_date': '2026-03-01',
                   'units': '40', 'gross_proceeds': '800'}, ira(dist='4000', value='24000', basis='6000', has_current_year_nondeductible_contribution=True)]
        res = process_events(opening, events, CTX, ALL)
        self.assertEqual((res.status, res.finality, res.realized_sales[0]['gain']), ('processed', 'provisional', D('400')))
        self.assertEqual(res.characterized_income[0]['inclusion_status'], 'unsupported')

    def test_whole_year_one_batch_is_json_serializable_and_deterministic(self):
        import json
        events = [ira(dist='4000', value='24000', basis='6000'), ann('annuity_surrender', amount_received='13000', investment_in_contract_before='10000')]
        a, b = run(events).to_dict(), run(copy.deepcopy(events)).to_dict()
        self.assertEqual(a, b)
        json.dumps(a)


class IndependentReviewFixes(unittest.TestCase):
    """Defects found in the independent review of Delivery C: inputs that used to give a confident wrong number are now refused."""
    def code(self, ev):
        return run([ev]).issues[0].code

    def test_flags_must_be_real_booleans(self):
        """'yes' or 1 used to be ignored, silently skipping the special computation or turning a partial exchange into a whole one."""
        self.assertEqual(self.code(ira(dist='1000', value='9000', basis='500', has_current_year_nondeductible_contribution='yes')), 'invalid_event')
        self.assertEqual(self.code(ira(dist='1000', value='9000', basis='500', has_current_year_nondeductible_contribution=1)), 'invalid_event')
        self.assertEqual(self.code(ann('annuity_exchange', to_account_id='N2', investment_in_contract_before='5', direct_exchange=True, partial='yes')), 'invalid_event')
        self.assertEqual(self.code(ann('annuity_exchange', to_account_id='N2', investment_in_contract_before='5', direct_exchange='yes')), 'invalid_event')

    def test_withdrawal_cannot_exceed_contract_value(self):
        """5000 out of a 3000 contract gave investment -2000."""
        self.assertEqual(self.code(ann('annuity_withdrawal', amount_received='5000', contract_value_before='3000', investment_in_contract_before='2000')), 'invalid_amount')

    def test_prior_exclusions_cannot_exceed_the_investment(self):
        """Prior exclusions 5000 on an investment of 1000 gave cumulative excluded 5000."""
        self.assertEqual(self.code(ann('annuity_payment', amount_received='1000', annual_payment_at_start='12000', age_at_annuity_start=65,
                                       investment_in_contract_at_start='1000', excluded_in_prior_years='5000')), 'invalid_amount')

    def test_exchange_to_the_same_account_is_refused(self):
        self.assertEqual(self.code(ann('annuity_exchange', to_account_id='ANN1', investment_in_contract_before='5', direct_exchange=True)), 'invalid_event')


if __name__ == '__main__':
    unittest.main()

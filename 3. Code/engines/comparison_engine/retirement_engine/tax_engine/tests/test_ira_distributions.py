"""Taxable part of CI-reported retirement distributions and the required minimum distribution (annual_tax/ira_distributions.py, 18 Nov 2026, D-024). Hand-worked.

Form 8606 (the engine's own rule): line 9 = year-end value + distributions; nontaxable share = basis / line 9 rounded to 3 places; taxable = distributions x (1 - share).
  single IRA, value 100,000, basis 20,000, distributed 10,000: line 9 = 110,000; 20,000 / 110,000 = 0.1818 -> 0.182; nontaxable 1,820; taxable 8,180
  two IRAs of one owner are ONE contract: values 60,000 + 40,000, basis 6,000 + 4,000, distributed 3,000 + 2,000: line 9 = 105,000; 10,000 / 105,000 = 0.0952 -> 0.095; nontaxable 475; taxable 4,525
Required minimum distribution = prior year-end balance / Uniform Lifetime divisor of the age reached in the year (final data 2026 tier 1): age 73 = 26.5, age 75 = 24.6.
  75 and 246,000 -> 10,000; 73 and 265,000 -> 10,000.
"""
from __future__ import annotations

import json
import unittest
from decimal import Decimal as D
from pathlib import Path

from annual_tax.engine import AnnualTaxEngine
from annual_tax.ira_distributions import _table, compute, stated_in_full
from annual_tax.modelled_persona import merge_attestations, model_persona
from annual_tax.persona_facts import facts_from_persona_ci

ENGINE = AnnualTaxEngine()
YEAR = 2026
CLIENTS = Path(__file__).resolve().parents[4] / 'CLIENTS_100_2026-11-16'
STATED = {'year_end_balance': 'snapshot_balance', 'no_rollover_transfer_or_qcd': True, 'no_current_year_nondeductible_contribution': True,
          'required_minimum_distribution': 'at_least_required', 'source_id': 'test'}


def persona(born_year=1976, who='primary'):
    return {'household': {who: {'date_of_birth': '%d-06-15' % born_year}}}


def account(aid='A1', kind='traditional_ira', owner='primary', value=100000, basis=0, dist=0, prior=None, rmd=0):
    return {'account_id': aid, 'account_type': kind, 'owner': owner, 'tax_bucket': 'tax_deferred', 'value': value,
            'account_facts': {'retirement': {'after_tax_basis': basis, 'prior_year_end_balance': prior, 'distributions_taken_this_year': dist, 'rmd_taken_this_year': rmd}}}


def run(accounts, born_year=1976, stated=STATED):
    return compute(persona(born_year), {'accounts': accounts}, ENGINE.policy, YEAR, stated)


class FormEightSixOhSix(unittest.TestCase):
    def test_one_ira_pro_rata(self):
        r = run([account(value=100000, basis=20000, dist=10000, prior=95000)], born_year=1976)
        self.assertEqual(r['taxable_total'], D('8180'))
        self.assertEqual(r['ledger'][0]['ira']['form_8606_nontaxable_ratio'], '0.182')
        self.assertEqual(r['handled_accounts'], {'A1'})

    def test_two_iras_are_one_contract(self):
        r = run([account('A1', value=60000, basis=6000, dist=3000, prior=58000), account('A2', 'rollover_ira', value=40000, basis=4000, dist=2000, prior=39000)])
        self.assertEqual(r['taxable_total'], D('4525'))
        self.assertEqual(r['handled_accounts'], {'A1', 'A2'})

    def test_no_basis_means_fully_taxable(self):
        self.assertEqual(run([account(value=100000, basis=0, dist=2567.8)])['taxable_total'], D('2567.8'))

    def test_no_distribution_and_no_requirement_means_nothing_taxable(self):
        r = run([account(value=100000, dist=0, prior=95000)])
        self.assertEqual(r['taxable_total'], D('0'))
        self.assertEqual(r['handled_accounts'], {'A1'})


class RequiredMinimumDistribution(unittest.TestCase):
    def test_age_75_divisor_24_6(self):
        r = run([account(value=240000, dist=0, prior=246000)], born_year=1951)
        self.assertEqual(r['taxable_total'], D('10000'))
        self.assertEqual(r['ledger'][0]['divisor'], '24.6')
        self.assertEqual(r['ledger'][0]['divisor_row'], 'E017081')
        self.assertTrue(r['ledger'][0]['rmd_applies'])

    def test_age_73_divisor_26_5(self):
        self.assertEqual(run([account(value=260000, prior=265000)], born_year=1953)['taxable_total'], D('10000'))

    def test_the_larger_of_reported_and_required_is_the_year(self):
        self.assertEqual(run([account(value=240000, dist=4000, prior=246000)], born_year=1951)['taxable_total'], D('10000'))     # 4,000 already taken counts toward the 10,000
        self.assertEqual(run([account(value=240000, dist=15000, prior=246000)], born_year=1951)['taxable_total'], D('15000'))

    def test_under_the_start_age_nothing_is_required(self):
        r = run([account(value=240000, dist=0, prior=246000)], born_year=1954)                        # 72 in 2026
        self.assertFalse(r['ledger'][0]['rmd_applies'])
        self.assertEqual(r['taxable_total'], D('0'))

    def test_not_modelled_uses_only_the_reported_amount(self):
        stated = dict(STATED, required_minimum_distribution='not_modelled')
        self.assertEqual(run([account(value=240000, dist=4000, prior=246000)], born_year=1951, stated=stated)['taxable_total'], D('4000'))

    def test_an_unknown_prior_balance_falls_back_to_the_reported_amount_and_says_so(self):
        r = run([account(value=240000, dist=4000, prior=None)], born_year=1951)
        self.assertEqual(r['taxable_total'], D('4000'))
        self.assertIn('rmd_prior_balance_unknown', [i['code'] for i in r['issues']])

    def test_the_basis_lowers_the_taxable_part_of_the_required_amount(self):
        # required 10,000; value 240,000, basis 24,000: line 9 = 250,000; 24,000 / 250,000 = 0.096; taxable = 10,000 x 0.904 = 9,040
        self.assertEqual(run([account(value=240000, basis=24000, prior=246000)], born_year=1951)['taxable_total'], D('9040'))

    def test_the_divisor_table_comes_from_the_final_data(self):
        t = _table()
        self.assertEqual(t['start_age'], D('73'))
        self.assertEqual(t['divisors'][75], D('24.6'))
        self.assertEqual(t['divisors'][120], D('2.0'))


class EmployerPlans(unittest.TestCase):
    def test_a_traditional_plan_distribution_is_taxable_in_full(self):
        r = run([account('P1', 'plan_401k_traditional', dist=5000, basis=0, prior=200000)], born_year=1976)
        self.assertEqual(r['taxable_total'], D('5000'))

    def test_a_plan_with_an_after_tax_basis_is_left_unresolved(self):
        r = run([account('P1', 'plan_401k_traditional', dist=5000, basis=1000, prior=200000)], born_year=1976)
        self.assertEqual(r['handled_accounts'], set())
        self.assertIn('plan_after_tax_basis_not_modelled', [i['code'] for i in r['issues']])

    def test_a_plan_has_its_own_required_amount(self):
        self.assertEqual(run([account('P1', 'plan_403b', dist=0, basis=0, prior=246000)], born_year=1951)['taxable_total'], D('10000'))


class StatementsAndLimits(unittest.TestCase):
    def test_nothing_is_derived_without_the_full_statement(self):
        for bad in (None, {}, dict(STATED, year_end_balance='guess'), dict(STATED, no_rollover_transfer_or_qcd=False), {k: v for k, v in STATED.items() if k != 'source_id'}):
            r = run([account(dist=5000)], stated=bad)
            self.assertEqual(r['handled_accounts'], set())
            self.assertEqual(r['taxable_total'], D('0'))
        self.assertTrue(stated_in_full(STATED))
        self.assertIn('reported_distributions_statement_incomplete', [i['code'] for i in run([account(dist=5000)], stated={})['issues']])

    def test_a_roth_a_joint_registration_and_an_inherited_ira_are_left_alone(self):
        roth = account('R1', 'roth_ira', dist=5000)
        joint = account('J1', owner='joint', dist=5000)
        inherited = account('I1', dist=5000)
        inherited['account_facts']['inherited_ira'] = {'x': 1}
        self.assertEqual(run([roth, joint, inherited])['handled_accounts'], set())

    def test_the_spouse_is_handled_separately(self):
        p = {'household': {'primary': {'date_of_birth': '1976-06-15'}, 'spouse': {'date_of_birth': '1951-06-15'}}}
        r = compute(p, {'accounts': [account('A1', value=100000, dist=1000), account('A2', owner='spouse', value=240000, prior=246000)]}, ENGINE.policy, YEAR, STATED)
        self.assertEqual(r['taxable_by_owner'], {'primary': D('1000'), 'spouse': D('10000')})

    def test_under_60_flags_the_additional_tax_that_is_not_computed(self):
        r = run([account(value=100000, dist=5000)], born_year=1976)
        self.assertIn('early_distribution_additional_tax_not_computed', [i['code'] for i in r['issues']])

    def test_the_assumptions_are_disclosed(self):
        codes = [a['code'] for a in run([account(value=240000, prior=246000)], born_year=1951)['assumptions']]
        self.assertEqual(codes, ['ira_year_end_balance_is_the_snapshot_balance', 'reported_distributions_are_not_rollovers_transfers_or_qcds', 'rmd_uniform_lifetime_table_and_at_least_required'])


@unittest.skipUnless((CLIENTS / 'all_ci.json').exists(), 'the 100 synthetic clients are not next to this engine')
class ThroughTheConverter(unittest.TestCase):
    """Client CL002: a traditional IRA of 166,848.93 with 2,567.80 distributed this year and no basis (all taxable)."""

    @classmethod
    def setUpClass(cls):
        def listed(name):
            data = json.loads((CLIENTS / name).read_text(encoding='utf-8'))
            return list(data.values()) if isinstance(data, dict) else data
        cls.persona = next(p for p in listed('all_personas.json') if p['persona_id'] == 'CL002')
        cls.ci = next(c for c, p in zip(listed('all_ci.json'), listed('all_personas.json')) if p['persona_id'] == 'CL002')

    def attestations(self, extra=None):
        from tests.test_persona_facts import full_attestations
        att = full_attestations(YEAR)
        att['persona_investment_streams'] = 'use_persona'
        att['persona_retirement_streams_disjoint_from_events'] = True
        return merge_attestations(att, extra or {})

    def test_the_engine_refuses_without_the_statement_and_derives_the_income_with_it(self):
        modelled = model_persona(self.persona, ci=self.ci)
        before = facts_from_persona_ci(modelled['persona'], self.ci, attestations=self.attestations({k: v for k, v in modelled['attestations_extra'].items() if k != 'reported_distributions'}), engine=ENGINE)
        msg = [i['message'] for i in before['issues'] if i['code'] == 'persona_income_not_established']
        self.assertTrue(msg and 'reported_distribution_taxable_part_unresolved' in msg[0], before['issues'])
        after = facts_from_persona_ci(modelled['persona'], self.ci, attestations=self.attestations(modelled['attestations_extra']), engine=ENGINE)
        msg2 = [i['message'] for i in after['issues'] if i['code'] == 'persona_income_not_established']
        self.assertFalse(msg2 and 'reported_distribution_taxable_part_unresolved' in msg2[0], after['issues'])
        self.assertIn('reported_distributions_derived', [i['code'] for i in after['issues']])
        led = after['reported_distributions']
        self.assertEqual(D(led['taxable_total']), D('2567.8'))
        self.assertEqual(D(led['ledger'][0]['ira']['reported_distributions']), D('2567.8'))


if __name__ == '__main__':
    unittest.main()

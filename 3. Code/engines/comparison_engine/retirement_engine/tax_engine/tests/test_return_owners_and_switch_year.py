"""Who owns the income, and in which year (18 Nov 2026): the derived retirement-distribution and holdings income must land on the right RETURN and in the right YEAR.

* Married filing separately (or single, head of household): the bridge gives the return only its own owner; the spouse's retirement distributions and the spouse's own accounts belong to the spouse's return; a JOINT account on such a return is not allocated.
* Switch year: the transition engine takes the required minimum distribution of an in-base IRA before it builds its base and counts its tax in the moves: the annual side keeps the distributions the CI reports as already taken and does NOT add the top-up to the required amount again.
* A persona with its own interest or dividend streams does not get the holdings income derived on top (the same money may be counted twice).
"""
from __future__ import annotations

import json
import unittest
from decimal import Decimal as D
from pathlib import Path

from annual_tax import holdings_income as H
from annual_tax.engine import AnnualTaxEngine
from annual_tax.ira_distributions import compute
from annual_tax.modelled_persona import merge_attestations, model_persona
from annual_tax.persona_facts import facts_from_persona_ci
from tests.test_holdings_income import STATED as HSTATED
from tests.test_holdings_income import TABLE, account as hacct, holding
from tests.test_ira_distributions import STATED, account
from tests.test_persona_facts import full_attestations, load

ENGINE = AnnualTaxEngine()
CLIENTS = Path(__file__).resolve().parents[4] / 'CLIENTS_100_2026-11-16'


def couple():
    return {'household': {'primary': {'date_of_birth': '1976-06-15'}, 'spouse': {'date_of_birth': '1951-06-15'}}}


class OwnersOfTheReturn(unittest.TestCase):
    ACCOUNTS = [account('A1', value=100000, dist=1000), account('A2', owner='spouse', value=240000, prior=246000)]

    def test_a_joint_return_counts_both(self):
        r = compute(couple(), {'accounts': self.ACCOUNTS}, ENGINE.policy, 2026, STATED, ('primary', 'spouse'))
        self.assertEqual(r['taxable_by_owner'], {'primary': D('1000'), 'spouse': D('10000')})

    def test_a_separate_return_counts_only_its_own_owner_and_says_so(self):
        r = compute(couple(), {'accounts': self.ACCOUNTS}, ENGINE.policy, 2026, STATED, ('primary',))
        self.assertEqual(r['taxable_by_owner'], {'primary': D('1000')})
        self.assertEqual(r['handled_accounts'], {'A1'})
        self.assertIn('spouse_distributions_not_on_this_return', [i['code'] for i in r['issues']])

    def test_holdings_income_follows_the_same_rule(self):
        saved = H._CACHE.get('rows')
        H._CACHE['rows'] = TABLE
        try:
            accounts = [hacct([holding(units=1000, hid='H1')], owner='primary', aid='A1'), hacct([holding(units=1000, hid='H2')], owner='spouse', aid='A2'), hacct([holding(units=1000, hid='H3')], owner='joint', aid='A3')]
            joint = H.compute({'accounts': accounts}, HSTATED, 2026, ('primary', 'spouse'))
            self.assertEqual(joint['ordinary'], D('2220'))                              # three accounts of 740
            separate = H.compute({'accounts': accounts}, HSTATED, 2026, ('primary',))
            self.assertEqual(separate['ordinary'], D('740'))                            # only the filer's own account
            self.assertEqual([x['why'] for x in separate['left_out']], ['a joint account on a return that is not a joint return: the share of this filer is not known'])
        finally:
            if saved is None:
                H._CACHE.pop('rows', None)
            else:
                H._CACHE['rows'] = saved


@unittest.skipUnless((CLIENTS / 'all_ci.json').exists(), 'the 100 synthetic clients are not next to this engine')
class SwitchYear(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        def listed(name):
            data = json.loads((CLIENTS / name).read_text(encoding='utf-8'))
            return list(data.values()) if isinstance(data, dict) else data
        cls.pairs = list(zip(listed('all_personas.json'), listed('all_ci.json')))

    def attestations(self, persona, ci):
        att = full_attestations(2026)
        att['persona_investment_streams'] = 'use_persona'
        att['persona_retirement_streams_disjoint_from_events'] = True
        modelled = model_persona(persona, ci=ci)
        return modelled['persona'], merge_attestations(att, modelled['attestations_extra'])

    def test_the_switch_year_keeps_the_reported_distributions_and_drops_the_rmd_top_up(self):
        for persona, ci in self.pairs:
            p, att = self.attestations(persona, ci)
            base = facts_from_persona_ci(p, ci, attestations=att, engine=ENGINE)
            led = (base.get('reported_distributions') or {}).get('ledger') or []
            if not any(x.get('rmd_applies') and D(x.get('ira', {}).get('required_minimum', '0')) > D(x.get('ira', {}).get('reported_distributions', '0')) for x in led):
                continue
            switch = facts_from_persona_ci(p, ci, attestations=att, engine=ENGINE, mode='switch_year')
            self.assertIn('switch_year_rmd_owned_by_transition_engine', [i['code'] for i in switch['issues']])
            reported = sum(D(x['ira']['reported_distributions']) for x in switch['reported_distributions']['ledger'] if 'ira' in x)
            self.assertLess(D(switch['reported_distributions']['taxable_total']), D(base['reported_distributions']['taxable_total']))
            self.assertEqual(sum(D(x['ira']['distributions_used']) for x in switch['reported_distributions']['ledger'] if 'ira' in x), reported)
            return
        self.skipTest('no client with an RMD above the reported amount')


class PersonaStreams(unittest.TestCase):
    def test_holdings_income_is_not_derived_over_the_personas_own_dividend_stream(self):
        persona, ci = load()
        persona['retirement']['other_income'] = [{'type': 'qualified_dividends', 'annual_amount': 5000, 'owner': 'primary', 'start_age': 0}]
        m = model_persona(persona, ci=ci)
        self.assertNotIn('holdings_income', m['attestations_extra'])
        self.assertIn('persona_has_investment_streams', [s['code'] for s in m['skipped']])

    def test_without_such_a_stream_it_is_derived(self):
        persona, ci = load()
        persona['retirement']['other_income'] = []
        self.assertIn('holdings_income', model_persona(persona, ci=ci)['attestations_extra'])


if __name__ == '__main__':
    unittest.main()

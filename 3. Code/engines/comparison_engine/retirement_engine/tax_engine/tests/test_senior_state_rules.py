"""The age-65 / blindness allowance of AZ, MT, NM, OH, SC, WV and KY (18 Nov 2026): the seven states whose allowance does not fit the one-slot "additional amount per box" model.

Every figure is a row of the final data (annual_tax/state_tax/data/state_senior_rules_2026.json, built by tools/apply_senior_rules.py). Expected figures are worked by hand as DIFFERENCES between the same
client with and without the claim, so they do not depend on any other part of the state record:
  AZ  2,100 per person aged 65, 1,500 per blind person, off the base; flat 2.5%       -> 52.50 / 37.50 / 90.00 of tax
  MT  5,660 per person aged 65 off the base, no blindness amount in the data           -> 5,660 x the top-bracket rate
  NM  8,000 down to 1,000 per person (65 or blind) by federal-AGI band; none above     -> the band table of the row
  OH  a credit of 50 per return while (state income base - exemptions) <= 100,000      -> 50
  SC  15,000 per person aged 65 less the retirement deduction claimed                  -> 15,000, 11,000 (4,000 claimed), 0 (20,000 claimed)
  WV  up to 8,000 per person aged 65, never more than the income                       -> min(8,000, income)
  KY  a credit of 40 per person aged 65                                                -> 40 each
"""
from __future__ import annotations

import copy
import importlib.util
import json
import unittest
from decimal import Decimal as D
from pathlib import Path

from annual_tax.engine import AnnualTaxEngine
from annual_tax.persona_facts import calculate_year
from annual_tax.state_tax.resident import calculate_state_resident_v1, senior_rules
from tests.test_persona_facts import full_attestations, load

ROOT = Path(__file__).resolve().parents[1]


def run(state, filing='single', start='100000', age=None, blind=None, combined=None, extra=None, personal=1):
    n = combined if combined is not None else (age or 0) + (blind or 0)
    facts = {'schema_version': 'state_resident_facts_v1', 'state': state, 'filing_status': filing, 'starting_income': start, 'federal_agi': start,
             'additions': '0', 'subtractions': '0', 'deduction_method': 'standard', 'itemized_deduction': '0', 'personal_exemptions': personal, 'dependent_exemptions': 0,
             'age65_or_blind_count': n, 'federal_income_tax_paid': '0', 'allowed_nonrefundable_credits': '0', 'full_year_resident': True, 'eligibility_established': True,
             'adjustments_complete': True, 'credits_complete': True, 'source_id': 'test'}
    if age is not None:
        facts.update(age65_count=age, blind_count=blind or 0)
    if extra:
        facts.update(extra)
    return calculate_state_resident_v1(facts)


def tax(r):
    return D(str(r['income_tax_after_credits']))


class Arizona(unittest.TestCase):
    def test_separate_amounts_for_age_and_blindness(self):
        base = tax(run('AZ', age=0, blind=0))
        self.assertEqual(base - tax(run('AZ', age=1, blind=0)), D('52.50'))                  # 2,100 x 2.5%
        self.assertEqual(base - tax(run('AZ', age=0, blind=1)), D('37.50'))                  # 1,500 x 2.5%
        self.assertEqual(base - tax(run('AZ', age=1, blind=1)), D('90.00'))                  # a person who is both gets both: 3,600 x 2.5%
        both = run('AZ', filing='mfj', age=2, blind=0)
        self.assertEqual(both['senior_allowance'], D('4200'))

    def test_the_combined_count_alone_is_still_refused(self):
        r = run('AZ', combined=1)
        self.assertEqual(r['status'], 'unsupported')
        self.assertIn('age65_or_blind_allowance_unavailable', r['issues'])


class Montana(unittest.TestCase):
    def test_age_subtraction_only(self):
        base, one = run('MT', age=0, blind=0), run('MT', age=1, blind=0)
        self.assertEqual(one['senior_allowance'], D('5660'))
        self.assertEqual(D(str(base['taxable_income'])) - D(str(one['taxable_income'])), D('5660'))
        self.assertEqual(tax(base) - tax(one), D('5660') * D('0.0565'))                      # both taxable incomes sit in the top bracket of the data (5.65%): 319.79

    def test_a_blind_person_is_refused_because_the_data_holds_no_blindness_amount(self):
        r = run('MT', age=0, blind=1)
        self.assertEqual(r['status'], 'unsupported')
        self.assertIn('blindness_allowance_not_in_data_for_state', r['issues'])


class NewMexico(unittest.TestCase):
    def amount(self, start, filing='single', n=1):
        return run('NM', filing=filing, start=start, combined=n)['senior_allowance']

    def test_single_column_bands(self):
        for start, want in (('18000', 8000), ('18001', 7000), ('19500', 7000), ('19501', 6000), ('21000', 6000), ('28500', 1000), ('28501', 0), ('100000', 0)):
            self.assertEqual(self.amount(start), D(want), start)

    def test_joint_column_and_two_people(self):
        self.assertEqual(self.amount('30000', 'mfj', 2), D('16000'))                         # 8,000 each
        self.assertEqual(self.amount('30001', 'mfj', 2), D('14000'))
        self.assertEqual(self.amount('51000', 'mfj', 1), D('1000'))
        self.assertEqual(self.amount('51001', 'mfj', 1), D('0'))

    def test_married_separate_and_head_of_household_columns(self):
        from decimal import Decimal
        from annual_tax.state_tax.resident import _senior_effect
        rule = senior_rules()['NM']
        def amt(filing, income):
            base, credit, notes, gaps = _senior_effect(rule, filing, {'federal_agi': Decimal(income), 'state_agi': Decimal(income)}, 0, 0, 1, None, Decimal(income))
            return base
        self.assertEqual(amt('mfs', '15000'), D('8000'))
        self.assertEqual(amt('mfs', '25500'), D('1000'))
        self.assertEqual(amt('mfs', '25501'), D('0'))
        self.assertEqual(amt('hoh', '30000'), D('8000'))                                     # head of household and surviving spouse use the joint column
        self.assertEqual(amt('qss', '51000'), D('1000'))

    def test_it_reduces_the_base_by_exactly_the_amount(self):
        extra = {'additions': '30000'}                                                          # state base 50,000 so the whole 6,000 is used
        base, one = run('NM', start='20000', combined=0, extra=extra), run('NM', start='20000', combined=1, extra=extra)
        self.assertEqual(D(str(base['taxable_income'])) - D(str(one['taxable_income'])), D('6000'))

    def test_one_deduction_per_person_aged_or_blind_works_with_the_combined_count(self):
        self.assertEqual(run('NM', start='20000', combined=1)['status'], 'provisional')


class Ohio(unittest.TestCase):
    def test_credit_of_50_while_income_less_exemptions_is_within_the_limit(self):
        base, one = run('OH', age=0, blind=0), run('OH', age=1, blind=0)
        self.assertEqual(one['senior_credit'], D('50'))
        self.assertEqual(tax(base) - tax(one), D('50'))

    def test_the_limit_is_100000_of_income_less_the_exemption(self):
        allowance = D(str(run('OH', age=1, blind=0)['exemption_allowance']))                # the state's own exemption allowance for this return
        edge = str(D('100000') + allowance)
        self.assertEqual(run('OH', start=edge, age=1, blind=0)['senior_credit'], D('50'))
        self.assertEqual(run('OH', start=str(D(edge) + 1), age=1, blind=0)['senior_credit'], D('0'))

    def test_one_credit_per_return_even_for_two_people(self):
        self.assertEqual(run('OH', filing='mfj', age=2, blind=0)['senior_credit'], D('50'))


class SouthCarolina(unittest.TestCase):
    def test_full_deduction_stands_for_the_retirement_deduction_and_says_so(self):
        r = run('SC', age=1, blind=0)
        self.assertEqual(r['senior_allowance'], D('15000'))
        self.assertIn('sc_age_deduction_full_amount_stands_for_the_retirement_deduction', [a['code'] for a in r['assumptions']])

    def test_reduced_by_the_retirement_deduction_claimed(self):
        self.assertEqual(run('SC', age=1, blind=0, extra={'retirement_deduction_claimed': '4000'})['senior_allowance'], D('11000'))
        self.assertEqual(run('SC', age=1, blind=0, extra={'retirement_deduction_claimed': '20000'})['senior_allowance'], D('0'))

    def test_two_people_on_a_joint_return(self):
        self.assertEqual(run('SC', filing='mfj', age=2, blind=0)['senior_allowance'], D('30000'))


class WestVirginia(unittest.TestCase):
    def test_up_to_8000_never_more_than_the_income(self):
        self.assertEqual(run('WV', age=1, blind=0)['senior_allowance'], D('8000'))
        self.assertEqual(run('WV', start='5000', age=1, blind=0)['senior_allowance'], D('5000'))
        self.assertEqual(run('WV', filing='mfj', age=2, blind=0)['senior_allowance'], D('16000'))

    def test_the_year_of_the_cap_is_disclosed(self):
        self.assertIn('wv_senior_deduction_cap_year', [a['code'] for a in run('WV', age=1, blind=0)['assumptions']])


class Kentucky(unittest.TestCase):
    def test_credit_of_40_per_person(self):
        base = tax(run('KY', age=0, blind=0))
        self.assertEqual(base - tax(run('KY', age=1, blind=0)), D('40'))
        self.assertEqual(base - tax(run('KY', filing='mfj', age=2, blind=0, personal=2)), D('80') + (base - base))   # plus nothing else: KY has no personal exemption model

    def test_the_undated_source_is_disclosed(self):
        self.assertIn('ky_senior_credit_undated', [a['code'] for a in run('KY', age=1, blind=0)['assumptions']])


class TheRulesAreInTheDataAndTheCallIsChecked(unittest.TestCase):
    def test_seven_states_have_a_rule_and_every_figure_names_its_data_row(self):
        rules = senior_rules()
        self.assertEqual(sorted(rules), ['AL', 'AR', 'AZ', 'CT', 'HI', 'KY', 'LA', 'MA', 'MT', 'NC', 'NM', 'NY', 'OH', 'PA', 'RI', 'SC', 'WV'])      # 21 Nov 2026: CT NC NY joined (kind none_by_law, tests/test_age65_none_by_law.py)
        text = json.dumps(rules)
        for row in ('E000269', 'E000271', 'E005500', 'E007017', 'E006991', 'E008835', 'E009923', 'E004063', 'E034342', 'E034343', 'E034344', 'E004261', 'E004263', 'E034353', 'E034354', 'E000131', 'E034355', 'E034356', 'E034357'):
            self.assertIn(row, text)

    def test_the_file_equals_what_the_final_data_gives(self):
        spec = importlib.util.spec_from_file_location('apply_senior_rules', ROOT / 'tools' / 'apply_senior_rules.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        want = json.dumps(module.build(), indent=1, sort_keys=True, ensure_ascii=False) + '\n'
        self.assertEqual((ROOT / 'annual_tax' / 'state_tax' / 'data' / 'state_senior_rules_2026.json').read_text(encoding='utf-8').replace('\r\n', '\n'), want)

    def test_the_split_must_add_up(self):
        with self.assertRaises(ValueError):
            run('AZ', combined=3, extra={'age65_count': 1, 'blind_count': 1})

    def test_the_split_is_given_together_or_not_at_all(self):
        with self.assertRaises(ValueError):
            run('AZ', combined=1, extra={'age65_count': 1})

    def test_a_state_without_a_rule_ignores_the_split(self):
        a, b = run('CA', age=1, blind=0), run('CA', combined=1)
        self.assertEqual(a['income_tax_after_credits'], b['income_tax_after_credits'])

    def test_no_claim_means_nothing_changes(self):
        for state in ('AZ', 'MT', 'NM', 'OH', 'SC', 'WV', 'KY'):
            r = run(state, combined=0)
            self.assertNotIn('senior_allowance', r)


class ThroughThePersona(unittest.TestCase):
    """The persona path: the converter splits the aged and the blind and the state figure carries the allowance."""

    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()

    def year(self, state, aged=True):
        from annual_tax.modelled_persona import merge_attestations, model_persona
        from tests.test_modelled_persona import retired_with_benefit
        persona, ci = retired_with_benefit() if aged else load()                        # a person of 68 who receives Social Security, or the manual case (age 40)
        persona['household']['state'] = state
        att = full_attestations(ci['tax_year'])
        if aged:
            modelled = model_persona(persona)
            persona, att = modelled['persona'], merge_attestations(att, modelled['attestations_extra'])
        result = calculate_year(persona, ci, tax_year=ci['tax_year'], attestations=att, engine=self.engine)
        self.assertEqual(result['conversion']['status'], 'ready', result['conversion']['issues'])
        return result['state']

    def test_arizona_and_kentucky_get_their_allowance_from_a_persona_aged_68(self):
        az = self.year('AZ')
        self.assertIn(az['status'], ('provisional', 'complete'), az['issues'])
        self.assertEqual(D(str(az['detail']['senior_allowance'])), D('2100'))
        ky = self.year('KY')
        self.assertEqual(D(str(ky['detail']['senior_credit'])), D('40'))

    def test_a_persona_under_65_has_no_claim(self):
        az = self.year('AZ', aged=False)
        self.assertNotIn('senior_allowance', az['detail'])


if __name__ == '__main__':
    unittest.main()

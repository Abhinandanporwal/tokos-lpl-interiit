"""Tax engine  (21 Nov 2026, round M-069): hand-worked cases of the new state rules.

Alabama  (Form 40 2025: standard deduction chart page 9, dependent exemption chart page 8, federal income tax deduction line 12)
  single, Alabama AGI 100,000, federal tax 15,000: taxable 100,000 - 15,000 - 2,500 - 1,500 = 81,000; tax 10 + 100 + 78,000 x 5% = 4,010
  married joint, 2 dependents, AGI 60,000, federal tax 5,000: 60,000 - 5,000 - 5,000 - 3,000 - 2 x 500 = 46,000; tax 20 + 200 + 40,000 x 5% = 2,220
Utah (TC-40 2025): single, Utah income 60,000: tax 4.5% = 2,700; taxpayer credit 6% x 15,750 = 945 less 1.3% x (60,000 - 18,213) = 543.231 -> 401.769; Social Security credit 20,000 x 4.5% = 900 less 2.5% x (60,000 - 54,000) = 150 -> 750
Rhode Island, Vermont, Minnesota: see the cases below (every figure from the printed worksheets named in the data rows).
"""
import unittest
from decimal import Decimal as D

from annual_tax.engine import AnnualTaxEngine
from annual_tax.state_tax import retirement_exclusion as RE
from annual_tax.state_tax import ss_worksheets as SSW
from annual_tax.state_tax.special import al_standard_deduction, special_rules, whole_dollars
from annual_tax.state_tax.resident import calculate_state_resident_v1


def facts(state, fs, agi, **kw):
    f = {'schema_version': 'state_resident_facts_v1', 'state': state, 'filing_status': fs, 'starting_income': str(agi), 'federal_agi': str(agi), 'additions': '0', 'subtractions': '0',
         'deduction_method': 'standard', 'itemized_deduction': '0', 'personal_exemptions': 1, 'dependent_exemptions': 0, 'age65_or_blind_count': 0, 'federal_income_tax_paid': '0',
         'allowed_nonrefundable_credits': '0', 'full_year_resident': True, 'eligibility_established': True, 'adjustments_complete': True, 'credits_complete': True, 'source_id': 'test'}
    f.update(kw)
    return f


def ex(state, fs, ages, streams, agi, **kw):
    return RE.retirement_exclusion(state, fs, [{'age': a} for a in ages], {k: {o: str(v) for o, v in by.items()} for k, by in streams.items()}, agi, **kw)


STATEMENT = ('service_without_social_security',)


class Alabama(unittest.TestCase):
    def test_the_chart_matches_the_printed_booklet(self):
        al = special_rules()['AL']
        for fs, agi, want in (('single', 25999, 3000), ('single', 26000, 2975), ('single', 26500, 2950), ('single', 35500, 2500), ('mfj', 26000, 8325), ('mfj', 35000, 5175), ('mfj', 35500, 5000),
                              ('mfs', 12999, 4250), ('mfs', 13000, 4162), ('mfs', 17749, 2578), ('mfs', 17750, 2500), ('hoh', 25999, 5200), ('hoh', 30000, 3985), ('hoh', 35000, 2635)):
            self.assertEqual(al_standard_deduction(al, fs, D(agi))[0], D(want), (fs, agi))
        self.assertEqual(al_standard_deduction(al, 'qss', D(50000))[0], None)                       # no column for a qualifying surviving spouse
        self.assertEqual(whole_dollars(D('25999.50')), D(26000))

    def test_single_with_the_federal_tax_deduction(self):
        r = calculate_state_resident_v1(facts('AL', 'single', 100000, federal_income_tax_paid='15000', state_special_rules=True))
        self.assertEqual(r['status'], 'provisional')
        self.assertEqual(r['taxable_income'], D(81000))
        self.assertEqual(r['income_tax_after_credits'], D(4010))
        self.assertEqual(r['federal_income_tax_deduction_taken'], D(15000))

    def test_the_default_direct_call_is_unchanged(self):
        r = calculate_state_resident_v1(facts('AL', 'single', 100000, federal_income_tax_paid='15000'))
        self.assertEqual(r['taxable_income'], D(95500))                                              #: deduction 3,000, no federal tax deduction

    def test_joint_with_dependents_by_agi_band(self):
        r = calculate_state_resident_v1(facts('AL', 'mfj', 60000, federal_income_tax_paid='5000', dependent_exemptions=2, state_special_rules=True))
        self.assertEqual(r['taxable_income'], D(46000))
        self.assertEqual(r['income_tax_after_credits'], D(2220))
        r = calculate_state_resident_v1(facts('AL', 'mfj', 120000, federal_income_tax_paid='0', dependent_exemptions=2, state_special_rules=True))
        self.assertEqual(r['taxable_income'], D(120000 - 5000 - 3000 - 600))                           # 300 per dependent over 100,000

    def test_a_qualifying_surviving_spouse_is_refused(self):
        r = calculate_state_resident_v1(facts('AL', 'qss', 50000, state_special_rules=True))
        self.assertEqual(r['status'], 'unsupported')


class Utah(unittest.TestCase):
    UF = {'federal_deduction': '15750', 'taxable_social_security': '20000', 'retirement_credit_people': 0, 'military_retirement': '0', 'tax_exempt_interest': '0'}

    def test_taxpayer_credit_and_social_security_credit(self):
        r = calculate_state_resident_v1(facts('UT', 'single', 60000, state_special_rules=True, utah_credit_facts=dict(self.UF)))
        self.assertEqual(r['status'], 'provisional')
        self.assertEqual(r['taxable_income'], D(60000))                                                # no deduction, no exemption against income
        self.assertEqual(r['income_tax_before_credits'], D(2700))
        self.assertEqual(r['special_credits']['utah_taxpayer_credit'], D('401.769'))
        self.assertEqual(r['special_credits']['utah_other_credit'], D(750))
        self.assertEqual(r['income_tax_after_credits'], D('1548.231'))

    def test_retirement_credit_replaces_the_social_security_credit_when_larger(self):
        uf = dict(self.UF, taxable_social_security='0', retirement_credit_people=1)
        r = calculate_state_resident_v1(facts('UT', 'single', 30000, state_special_rules=True, utah_credit_facts=uf))
        # 450 less 2.5% x (30,000 - 25,000) = 325; taxpayer credit 945 - 1.3% x 11,787 = 791.769; tax 1,350
        self.assertEqual(r['special_credits']['utah_other_credit'], D(325))
        self.assertEqual(r['income_tax_after_credits'], D('233.231'))

    def test_the_dependent_exemption_is_in_the_credit_base_not_in_the_income(self):
        uf = dict(self.UF, taxable_social_security='0', federal_deduction='31500')
        r = calculate_state_resident_v1(facts('UT', 'mfj', 40000, state_special_rules=True, utah_credit_facts=uf, dependent_exemptions=2, personal_exemptions=1))
        self.assertEqual(r['taxable_income'], D(40000))
        # base (31,500 + 2 x 2,111) x 6% = 2,143.32; less 1.3% x (40,000 - 36,426) = 46.462 -> 2,096.858; tax 1,800 -> nothing left
        self.assertEqual(r['special_credits']['utah_taxpayer_credit'], D('2096.858'))
        self.assertEqual(r['income_tax_after_credits'], D(0))

    def test_a_filer_at_the_standard_deduction_is_exempt(self):
        r = calculate_state_resident_v1(facts('UT', 'single', 15750, state_special_rules=True, utah_credit_facts=dict(self.UF, taxable_social_security='0')))
        self.assertEqual(r['income_tax_after_credits'], D(0))

    def test_the_default_direct_call_still_refuses_utah(self):
        r = calculate_state_resident_v1(facts('UT', 'single', 60000))
        self.assertEqual(r['status'], 'unsupported')
        self.assertIn('standard_deduction_amount_unavailable', r['issues'])

    def test_missing_credit_facts_refuse(self):
        r = calculate_state_resident_v1(facts('UT', 'single', 60000, state_special_rules=True))
        self.assertEqual(r['status'], 'unsupported')
        self.assertIn('utah_credit_facts_missing', r['issues'])


class Pipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()

    def run_state(self, state, extra=None, filing='single'):
        from annual_tax.state_pipeline import calculate_state
        group = {'state': state, 'full_year_resident': True, 'other_state_income': False, 'dependents': 0, 'age65_or_blind_count': 0}
        annual = {'status': 'provisional', 'calculation': {'adjusted_gross_income': '143000', 'taxable_income': '126900', 'regular_tax': '22154', 'nonrefundable_credits_used': '0', 'niit': '0', 'deduction': '15750'}}
        return calculate_state(self.engine, group, filing, annual, extra or {})

    def test_alabama_through_the_pipeline(self):
        r = self.run_state('AL', {'own_base_approximation': True})
        self.assertEqual(r['status'], 'provisional')
        # 143,000 - 22,154 (federal tax) - 2,500 - 1,500 = 116,846; tax 10 + 100 + 113,846 x 5% = 5,802.30
        self.assertEqual(D(r['income_tax']), D('5802.30'))
        self.assertIn('state_federal_income_tax_deduction_uses_the_modelled_federal_tax:AL', r['issues'])

    def test_alabama_needs_the_federal_tax_pieces(self):
        from annual_tax.state_pipeline import calculate_state
        group = {'state': 'AL', 'full_year_resident': True, 'other_state_income': False, 'dependents': 0, 'age65_or_blind_count': 0}
        annual = {'status': 'provisional', 'calculation': {'adjusted_gross_income': '143000', 'taxable_income': '126900', 'regular_tax': '22154'}}
        r = calculate_state(self.engine, group, 'single', annual, {'own_base_approximation': True})
        self.assertIsNone(r['income_tax'])
        self.assertIn('federal_income_tax_for_the_state_deduction_unavailable', r['issues'])

    def test_alabama_and_utah_with_the_many_digits_of_a_real_federal_result(self):
        """M-069 regression: the federal engine hands over figures with 25 or more digits; the exact state calculator refused Alabama with them (the retirement projection then had no state tax at all)"""
        from annual_tax.state_pipeline import calculate_state
        annual = {'status': 'provisional', 'calculation': {'adjusted_gross_income': '143000.123456789012345678901234', 'taxable_income': '126900.1', 'regular_tax': '22154.123456789012345678901234567',
                                                           'nonrefundable_credits_used': '0.000000000000001234567890123', 'niit': '12.3456789012345678901234567', 'deduction': '15750.000000000000001'}}
        for st, extra in (('AL', {'own_base_approximation': True}), ('UT', {'ss_taxable': '20000.123456789012345678901234567', 'tax_year': 2026, 'people_ages': [75]})):
            group = {'state': st, 'full_year_resident': True, 'other_state_income': False, 'dependents': 0, 'age65_or_blind_count': 0}
            r = calculate_state(self.engine, group, 'single', annual, extra)
            self.assertEqual(r['status'], 'provisional', (st, r['issues']))
            self.assertIsNotNone(r['income_tax'], st)

    def test_utah_through_the_pipeline(self):
        r = self.run_state('UT')
        self.assertEqual(r['status'], 'provisional')
        self.assertEqual(D(r['income_tax']), D('6435.000'))                                            # 4.5 percent of 143,000; the credit is phased out
        r = self.run_state('UT', {'ss_taxable': '20000', 'tax_year': 2026, 'people_ages': [75]})
        self.assertEqual(D(r['income_tax']), D('6435.000'))                                            # the credits are 0 at this income
        r2 = self.run_state('UT', {'ss_taxable': '20000', 'tax_year': 2026, 'people_ages': [75]})
        self.assertEqual(r2['detail']['special_credits']['utah_other_credit_is'], 'none')


class RhodeIsland(unittest.TestCase):
    ENTRY = None

    @classmethod
    def setUpClass(cls):
        import json
        from pathlib import Path
        p = Path(SSW.__file__).resolve().parent / 'data' / 'state_social_security_rules_2026.json'
        cls.ENTRY = json.loads(p.read_text(encoding='utf-8'))['states']['RI']

    def test_social_security_modification(self):
        e = self.ENTRY
        self.assertEqual(e['action'], 'ri_fra_cliff')
        self.assertEqual(SSW.rhode_island(e, 'single', D(20000), D(100000), [68]), (D(20000), 'subtracted'))
        self.assertEqual(SSW.rhode_island(e, 'single', D(20000), D(107000), [68]), (D(0), 'agi_above_limit'))      # the AGI must be LESS than the limit
        self.assertEqual(SSW.rhode_island(e, 'single', D(20000), D(100000), [66]), (D(0), 'age_condition_not_met'))
        self.assertEqual(SSW.rhode_island(e, 'mfj', D(30000), D(120000), [68, 60]), (D(15000), 'partial'))          # only the spouse at full retirement age
        self.assertEqual(SSW.rhode_island(e, 'qss', D(30000), D(133000), [70]), (D(30000), 'subtracted'))          # joint limit 133,750

    def test_pension_modification_excludes_iras_and_uses_the_joint_limit_for_a_surviving_spouse(self):
        self.assertEqual(ex('RI', 'single', [67], {'employer_plan': {'primary': 70000}}, 107000)['amount'], D(50000))
        self.assertEqual(ex('RI', 'single', [67], {'ira': {'primary': 70000}}, 90000)['amount'], D(0))             # M-069 correction: an IRA does not qualify
        self.assertEqual(ex('RI', 'qss', [67], {'private_pension': {'primary': 70000}}, 120000)['amount'], D(50000))    #  used 107,000 for a qualifying surviving spouse


class VermontMinnesota(unittest.TestCase):
    def test_vermont_military_exemption_phases_out(self):
        m = {'military_pension': {'primary': 20000}}
        self.assertEqual(ex('VT', 'single', [66], m, 125000)['amount'], D(20000))
        self.assertEqual(ex('VT', 'single', [66], m, 150000)['amount'], D(10000))                                   # (175,000 - 150,000) / 50,000 = 0.50
        self.assertEqual(ex('VT', 'single', [66], m, 174000)['amount'], D(400))                                     # 0.02 x 20,000
        self.assertEqual(ex('VT', 'single', [66], m, 175000)['amount'], D(0))

    def test_vermont_government_pension_is_the_alternative_to_social_security_and_needs_the_statement(self):
        g = {'government_pension': {'primary': 15000}}
        self.assertEqual(ex('VT', 'single', [66], g, 60000)['amount'], D(0))                                        # no statement: not applied
        r = ex('VT', 'single', [66], g, 60000)
        self.assertIn('retirement_layer_needs_client_statement', [a['code'] for a in r['assumptions']])
        self.assertEqual(ex('VT', 'single', [66], g, 60000, statements=STATEMENT)['amount'], D(5000))               # lesser of 15,000 and 10,000, x 0.50
        self.assertEqual(ex('VT', 'single', [66], g, 60000, ss_subtracted=3000, statements=STATEMENT)['amount'], D(2000))   # only what exceeds the Social Security exemption
        self.assertEqual(ex('VT', 'single', [66], g, 60000, ss_subtracted=7000, statements=STATEMENT)['amount'], D(0))
        self.assertEqual(ex('VT', 'mfj', [66, 64], g, 69999, statements=STATEMENT)['amount'], D(10000))             # below 70,000 joint: in full, capped at 10,000

    def test_minnesota_public_pension_subtraction(self):
        g = {'government_pension': {'primary': 20000}}
        self.assertEqual(ex('MN', 'single', [66], g, 90000)['amount'], D(0))                                        # no statement
        self.assertEqual(ex('MN', 'single', [66], g, 86000, statements=STATEMENT)['amount'], D(13850))              # the cap, no reduction below the start
        self.assertEqual(ex('MN', 'single', [66], g, 90000, statements=STATEMENT)['amount'], D(11080))              # 3,590 over: 2 steps -> 80 percent of 13,850
        self.assertEqual(ex('MN', 'mfj', [66, 64], {'government_pension': {'primary': 40000}}, 120000, statements=STATEMENT)['amount'], D(13845))     # 9,220 over: 5 steps -> 50 percent of 27,690
        self.assertEqual(ex('MN', 'single', [66], g, 105000, statements=STATEMENT)['amount'], D(0))                 # 18,590 over: 10 steps


if __name__ == '__main__':
    unittest.main()

"""Parameter-derived boundaries and schema fragments, never invented persona records."""
from pathlib import Path
import unittest
from annual_tax.core import Context, D, ZERO
from annual_tax.policy import Policy
from annual_tax.jurisdictions import (state_schedule, apply_schedule, calculate_state,
                                     calculate_local, DERIVED_ZERO_BAND)
from annual_tax.health import irmaa_monthly_tier, calculate

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'TAX_DATA_STANDARD'

class StateHealthTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.policy = Policy(DATA)

    def test_state_schedule_parameter_boundaries(self):
        # CA brackets: T-brackets-BR-CA-2026-ordinary_income-single-*.
        bands, _ = state_schedule(self.policy, 'CA', 'single')
        first = bands[0]
        self.assertEqual(apply_schedule(first.upper, bands), first.upper*first.rate)
        cent = D('.01')
        self.assertEqual(apply_schedule(first.upper+cent,bands)-apply_schedule(first.upper,bands), cent*bands[1].rate)
        self.assertEqual(apply_schedule(ZERO,bands),ZERO)

    def test_zero_band_is_derived_only_below_the_first_published_bracket(self):
        # DE, ID, MO, MS, ND, OH and OK publish only their positive brackets,
        # so the band below the lowest one is zero-rated and is stated here.
        bands, _ = state_schedule(self.policy, 'OH', 'single')
        self.assertEqual(bands[0].lower, ZERO)
        self.assertEqual(bands[0].rate, ZERO)
        self.assertIn(DERIVED_ZERO_BAND, bands[0].facts)
        self.assertEqual(apply_schedule(bands[0].upper, bands), ZERO)

    def test_a_schedule_missing_its_first_bracket_is_refused_not_zero_rated(self):
        # If bracket 1 is absent the lowest surviving bracket is not the start
        # of the schedule, so treating the gap below it as zero-rated would
        # silently exempt income the state taxes. New York's first bracket
        # covers 0 to 8,500 at 3.9%; dropping it must refuse, not exempt.
        policy = Policy(DATA)
        before, _ = state_schedule(policy, 'NY', 'single')
        taxed = apply_schedule(D('8500'), before)
        self.assertGreater(taxed, ZERO)
        policy.rows = [r for r in policy.rows
                       if not (r['fact_id'].startswith('T-brackets-')
                               and r['jurisdiction'] == 'NY'
                               and r['filing_status'] == 'single'
                               and r['condition'] == 'ordinary_income; bracket 1')]
        with self.assertRaises(ValueError) as caught:
            state_schedule(policy, 'NY', 'single')
        self.assertIn('first bracket', str(caught.exception))

    def test_state_schedule_does_not_include_surtax(self):
        bands, rows = state_schedule(self.policy,'CA','single')
        self.assertTrue(all(r['condition'].startswith('ordinary_income;') for r in rows))
        self.assertTrue(all('surtax' not in fid for b in bands for fid in b.facts))

    def test_residence_and_source_states_are_separate(self):
        # Field-only validation fixture, not a full source record.
        ctx = Context({'household': {'state':'TX','full_year_state_resident':True,
            'other_state_income_states':['CA'],'filing_status':'single'}},{},self.policy)
        result=calculate_state(ctx)
        self.assertEqual(result.values['annual_income_tax'],ZERO) # L-B0087-V00003.
        self.assertEqual(result.status,'unsupported')
        self.assertIn('CA',result.values['other_jurisdictions'])

    def test_part_year_not_assumed_full_year(self):
        ctx=Context({'household':{'state':'TX','full_year_state_resident':False,
            'other_state_income_states':[],'filing_status':'single'}},{},self.policy)
        result=calculate_state(ctx)
        self.assertIsNone(result.values['annual_income_tax'])
        self.assertTrue(any(i.code=='part_year_allocation_unrepresented' for i in result.issues))

    def test_unknown_residency_not_false(self):
        ctx=Context({'household':{'state':'TX','full_year_state_resident':True,
            'other_state_income_states':[]},'unknown_fields':['/household/full_year_state_resident']},{},self.policy)
        self.assertEqual(calculate_state(ctx).status,'needs_input')

    def test_missing_state_is_not_no_tax(self):
        ctx=Context({'household':{'state':'CA','full_year_state_resident':True,
            'other_state_income_states':[],'filing_status':'single','local_jurisdiction':None}},{},self.policy)
        self.assertIsNone(calculate_state(ctx).values['annual_income_tax'])
        self.assertIsNone(calculate_local(ctx).values['annual_income_tax'])

    def test_explicit_texas_local_no_tax(self):
        ctx=Context({'household':{'state':'TX','full_year_state_resident':True,
            'other_state_income_states':[]}},{},self.policy)
        self.assertEqual(calculate_local(ctx).values['annual_income_tax'],ZERO)

    def test_local_unknown_cannot_be_explicit_no_tax(self):
        ctx=Context({'household':{'state':'TX','full_year_state_resident':True,
            'other_state_income_states':[]},
            'unknown_fields':['/household/other_state_income_states']},{},self.policy)
        result=calculate_local(ctx)
        self.assertIsNone(result.values['annual_income_tax'])
        self.assertEqual(result.status,'needs_input')

    def test_irmaa_rejects_nonfinite_magi(self):
        with self.assertRaises(ValueError):
            irmaa_monthly_tier(self.policy,D('NaN'),'single')

    def test_irmaa_all_source_boundaries(self):
        # B0757 supplies each bound, its inclusivity, and expected monthly amount.
        for filing in ('single','mfj','mfs'):
            bounds=self.policy.find(source='loop',tax_year='2026',filing_status=filing,param='irmaa_partb_magi_upper_bound')
            for bound in bounds:
                if not bound['condition'].startswith('Part B full coverage'):
                    continue
                value=D(bound['value_std'])
                row_number=bound['condition'].split('MAGI band row ')[1].split(';')[0]
                expected=[r for r in self.policy.find(source='loop',tax_year='2026',filing_status=filing,
                    param='irmaa_partb_income_related_adjustment') if r['condition']==f'Part B full coverage; '+
                    ('married filing separately; ' if filing=='mfs' else '')+f'MAGI band row {row_number}'][0]
                point=value if '; inclusive ' in bound['condition'] else value-D('.01')
                got=irmaa_monthly_tier(self.policy,point,filing)
                self.assertEqual(got.status,'complete')
                self.assertEqual(got.values['irmaa_partb_income_related_adjustment'],D(expected['value_std']))

    def test_irmaa_top_bound_inclusive(self):
        bound=self.policy.find(fact_id='L-B0757-V00042')[0]
        result=irmaa_monthly_tier(self.policy,D(bound['value_std']),'single')
        expected=self.policy.find(fact_id='L-B0757-V00043')[0]
        self.assertEqual(result.values['irmaa_partb_income_related_adjustment'],D(expected['value_std']))

    def test_irmaa_not_current_magi(self):
        ctx=Context({'household':{'filing_status':'single','primary':{'health':{
            'coverage_before_medicare':'not_applicable','enrolled_in_medicare':True}}},
            'tax_inputs':{'magi_two_years_ago':None,'magi_current_year_estimate':ZERO}},{},self.policy)
        result=calculate(ctx)
        self.assertEqual(result.status,'needs_input')
        self.assertIsNone(result.values['medicare']['monthly_conditional_tables'])
        self.assertIsNone(result.values['medicare']['annual_irmaa'])

    def test_health_annual_not_monthly_times_twelve(self):
        # MAGI boundary from B0757, missing months remains missing.
        threshold=D(self.policy.find(fact_id='L-B0757-V00004')[0]['value_std'])
        ctx=Context({'household':{'filing_status':'single','primary':{'health':{
            'coverage_before_medicare':'not_applicable','enrolled_in_medicare':True}}},
            'tax_inputs':{'magi_two_years_ago':threshold}},{},self.policy)
        result=calculate(ctx)
        self.assertIsNotNone(result.values['medicare']['monthly_conditional_tables'])
        self.assertIsNone(result.values['medicare']['annual_irmaa'])
        self.assertEqual(result.status,'unsupported')

    def test_aca_marketplace_is_not_a_premium(self):
        ctx=Context({'household':{'primary':{'health':{
            'coverage_before_medicare':'aca_marketplace','enrolled_in_medicare':False}}}},{},self.policy)
        result=calculate(ctx)
        self.assertEqual(result.values['aca']['status'],'unsupported')
        self.assertIsNone(result.values['aca']['reconciliation'])

if __name__=='__main__':
    unittest.main()

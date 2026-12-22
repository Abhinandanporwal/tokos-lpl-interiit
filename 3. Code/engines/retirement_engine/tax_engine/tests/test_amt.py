"""Alternative minimum tax: parameters, phase-out, the rate kink and refusals.

No parameter is written into this file as a literal. Each is read from
`TAX_DATA_STANDARD/tables/federal_facts.csv` through `policy.find(...)`, so a
table edit moves the expectation rather than breaking an invented one. The
worked vectors state their arithmetic in comments and are asserted as exact
digit strings, so a rescaled or rounded answer fails rather than passes.

The module under test refuses more than it computes, and that is the behaviour
under test: the supplied tables carry the exemption, the phase-out and the
breakpoint but almost no Form 6251 Part I adjustment, so an unattested AMTI is
never treated as complete.
"""
from decimal import Decimal as D, getcontext
import json
import unittest

from annual_tax.engine import AnnualTaxEngine
from annual_tax.federal_taxes.amt import (
    AmtError, EXEMPTION_CATEGORY, alternative_minimum_tax, alternative_minimum_tax_v1)

CATEGORIES = ('single', 'mfj', 'mfs', 'estate')
STATUSES = ('single', 'mfj', 'mfs', 'hoh', 'qss')
AMOUNT_KEYS = ('exemption', 'taxable_excess', 'tentative_minimum_tax', 'alternative_minimum_tax')


def table(policy, param, filing_status, year='2026'):
    rows = [r for r in policy.find(param=param, filing_status=filing_status)
            if r['tax_year'] == year and r.get('value_std')]
    assert len(rows) == 1, f'{param}/{filing_status}/{year}: {len(rows)} rows'
    return D(rows[0]['value_std'])


def newest(policy, param, filing_status):
    rows = [r for r in policy.find(param=param, filing_status=filing_status)
            if r['tax_year'].isdigit() and int(r['tax_year']) <= 2026 and r.get('value_std')]
    year = max(int(r['tax_year']) for r in rows)
    return D({r['value_std'] for r in rows if int(r['tax_year']) == year}.pop()), year


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()
        cls.policy = cls.engine.policy
        cls.exemption = {c: table(cls.policy, 'amt_exemption', c) for c in CATEGORIES}
        cls.threshold = {c: table(cls.policy, 'amt_phaseout_threshold', c) for c in CATEGORIES}
        cls.complete = {c: table(cls.policy, 'amt_exemption_phaseout_complete_amount', c)
                        for c in CATEGORIES}
        cls.phaseout_rate = table(cls.policy, 'amt_exemption_phaseout_rate', 'not_applicable')
        cls.breakpoint = table(cls.policy, 'amt_28pct_breakpoint', 'all')
        cls.lower, cls.lower_year = newest(cls.policy, 'amt_rate_first_tier', 'all')
        cls.upper, cls.upper_year = newest(cls.policy, 'amt_rate_second_tier', 'all')

    def run_amt(self, filing_status='single', amti='300000', regular='50000',
                complete=True, credit=None):
        return alternative_minimum_tax(
            self.policy, filing_status=filing_status,
            alternative_minimum_taxable_income=None if amti is None else D(amti),
            regular_tax_for_comparison=None if regular is None else D(regular),
            amti_complete=complete,
            amt_foreign_tax_credit=None if credit is None else D(credit))

    def expected_tentative(self, excess, filing_status='single'):
        breakpoint_value = (self.breakpoint / 2 if filing_status == 'mfs' else self.breakpoint)
        return (min(excess, breakpoint_value) * self.lower
                + max(D(0), excess - breakpoint_value) * self.upper)


class DataConsistencyTests(Base):
    """The strongest check available without leaving the repository."""

    def test_threshold_plus_exemption_over_rate_equals_the_published_phase_out_end(self):
        """If this stops holding, the 2026 parameter set has drifted. At the
        25% rate every earlier year carries, none of the four would close."""
        for category in CATEGORIES:
            with self.subTest(category=category):
                computed = (self.threshold[category]
                            + self.exemption[category] / self.phaseout_rate)
                self.assertEqual(computed, self.complete[category])

    def test_the_phase_out_rate_for_2026_is_not_the_earlier_years_rate(self):
        """Section 70107(d) changed it for years beginning after 2025. Reusing
        the rate from any other year would misprice every phase-out taxpayer."""
        self.assertEqual(self.phaseout_rate, D('0.5'))
        earlier = {D(r['value_std']) for r in self.policy.find(param='amt_exemption_phaseout_rate')
                   if r['tax_year'].isdigit() and int(r['tax_year']) < 2026 and r.get('value_std')}
        self.assertTrue(earlier)
        self.assertNotIn(self.phaseout_rate, earlier)

    def test_the_separate_return_exemption_is_half_the_joint_one(self):
        self.assertEqual(self.exemption['mfs'] * 2, self.exemption['mfj'])

    def test_the_rates_have_no_2026_record_and_are_carried_from_the_newest_earlier_year(self):
        self.assertEqual((self.lower_year, self.upper_year), (2025, 2025))
        for param in ('amt_rate_first_tier', 'amt_rate_second_tier'):
            self.assertEqual([r for r in self.policy.find(param=param, filing_status='all')
                              if r['tax_year'] == '2026'], [])

    def test_a_carried_rate_is_declared_on_every_computed_result(self):
        result = self.run_amt()
        reported = {f['parameter']: f for f in result['policy_fallback_facts']}
        self.assertEqual(sorted(reported), ['amt_rate_first_tier', 'amt_rate_second_tier'])
        for entry in reported.values():
            self.assertEqual(entry['source_year'], 2025)
            self.assertEqual(entry['status'], 'prior_value_not_verified_for_target_year')


class ExemptionPhaseOutTests(Base):
    """Every boundary of the phase-out, for every statutory category."""

    def status_for(self, category):
        return next(s for s, c in EXEMPTION_CATEGORY.items() if c == category)

    def test_full_exemption_at_and_below_the_threshold(self):
        for category in ('single', 'mfj', 'mfs'):
            status = self.status_for(category)
            threshold = self.threshold[category]
            for amti in (D(0), threshold - 1, threshold):
                with self.subTest(category=category, amti=str(amti)):
                    result = self.run_amt(status, str(amti), '0')
                    self.assertEqual(result['exemption'], self.exemption[category])

    def test_one_dollar_above_the_threshold_withdraws_at_the_stated_rate(self):
        for category in ('single', 'mfj', 'mfs'):
            status, threshold = self.status_for(category), self.threshold[category]
            with self.subTest(category=category):
                result = self.run_amt(status, str(threshold + 1), '0')
                self.assertEqual(result['exemption'],
                                 self.exemption[category] - self.phaseout_rate)

    def test_the_exemption_reaches_exactly_zero_at_the_published_end(self):
        for category in ('single', 'mfj', 'mfs'):
            status, end = self.status_for(category), self.complete[category]
            with self.subTest(category=category):
                self.assertEqual(self.run_amt(status, str(end - 1), '0')['exemption'],
                                 self.phaseout_rate)
                self.assertEqual(self.run_amt(status, str(end), '0')['exemption'], D(0))

    def test_the_exemption_never_goes_negative_above_the_end(self):
        for category in ('single', 'mfj', 'mfs'):
            status, end = self.status_for(category), self.complete[category]
            for amti in (end + 1, end * 2, D('1E+12')):
                with self.subTest(category=category, amti=str(amti)):
                    result = self.run_amt(status, str(amti), '0')
                    self.assertEqual(result['exemption'], D(0))
                    self.assertEqual(result['taxable_excess'], amti)

    def test_head_of_household_uses_the_unmarried_figures(self):
        for amti in ('300000', '600000', '700000'):
            with self.subTest(amti=amti):
                single, hoh = self.run_amt('single', amti, '0'), self.run_amt('hoh', amti, '0')
                self.assertEqual(hoh['exemption_category'], 'single')
                self.assertEqual(hoh['exemption'], single['exemption'])
                self.assertEqual(hoh['alternative_minimum_tax'],
                                 single['alternative_minimum_tax'])

    def test_a_qualifying_surviving_spouse_uses_the_joint_figures(self):
        for amti in ('900000', '1200000', '1400000'):
            with self.subTest(amti=amti):
                joint, qss = self.run_amt('mfj', amti, '0'), self.run_amt('qss', amti, '0')
                self.assertEqual(qss['exemption_category'], 'mfj')
                self.assertEqual(qss['exemption'], joint['exemption'])
                self.assertEqual(qss['alternative_minimum_tax'],
                                 joint['alternative_minimum_tax'])


class RateKinkTests(Base):
    """26% to the breakpoint, 28% above it, and half the breakpoint on a
    separate return."""

    def excess_to(self, target, filing_status='single'):
        """An AMTI that lands the taxable excess exactly on `target`."""
        probe = self.run_amt(filing_status, '0', '0')
        return target + probe['exemption']

    def test_the_marginal_cent_at_the_breakpoint_is_taxed_at_the_upper_rate(self):
        cent = D('0.01')
        for status in ('single', 'mfj', 'mfs'):
            with self.subTest(status=status):
                edge = self.breakpoint / 2 if status == 'mfs' else self.breakpoint
                income = self.excess_to(edge, status)
                at = self.run_amt(status, str(income), '0')
                over = self.run_amt(status, str(income + cent), '0')
                self.assertEqual(at['taxable_excess'], edge)
                self.assertEqual(at['tentative_minimum_tax'], edge * self.lower)
                self.assertEqual(over['tentative_minimum_tax'] - at['tentative_minimum_tax'],
                                 cent * self.upper)

    def test_the_cent_below_the_breakpoint_is_taxed_at_the_lower_rate(self):
        cent = D('0.01')
        income = self.excess_to(self.breakpoint)
        at = self.run_amt('single', str(income), '0')
        under = self.run_amt('single', str(income - cent), '0')
        self.assertEqual(at['tentative_minimum_tax'] - under['tentative_minimum_tax'],
                         cent * self.lower)

    def test_a_separate_return_reaches_the_upper_rate_sooner(self):
        """The 2026 table states one breakpoint; section 55(b)(1)(A) halves it
        for a separate return, as the 2025 pair in the same table shows."""
        excess = self.breakpoint
        joint = self.run_amt('mfj', str(self.excess_to(excess, 'mfj')), '0')
        separate = self.run_amt('mfs', str(self.excess_to(excess, 'mfs')), '0')
        self.assertEqual(joint['taxable_excess'], separate['taxable_excess'])
        self.assertGreater(separate['tentative_minimum_tax'], joint['tentative_minimum_tax'])
        self.assertEqual(separate['tentative_minimum_tax'],
                         self.expected_tentative(excess, 'mfs'))

    def test_the_tentative_minimum_matches_the_closed_form_across_the_range(self):
        for status in STATUSES:
            for amti in ('0', '100000', '500000', '700000', '2000000', '1E+9'):
                with self.subTest(status=status, amti=amti):
                    result = self.run_amt(status, amti, '0')
                    self.assertEqual(result['tentative_minimum_tax'],
                                     self.expected_tentative(result['taxable_excess'], status))


class AgainstRegularTaxTests(Base):
    def test_the_alternative_minimum_tax_is_the_excess_over_the_regular_tax(self):
        result = self.run_amt('single', '700000', '150000')
        self.assertEqual(result['tentative_minimum_tax'] - D('150000'),
                         result['alternative_minimum_tax'])

    def test_an_equal_regular_tax_gives_exactly_zero(self):
        tentative = self.run_amt('single', '700000', '0')['tentative_minimum_tax']
        self.assertEqual(self.run_amt('single', '700000', str(tentative))
                         ['alternative_minimum_tax'], D(0))

    def test_a_larger_regular_tax_gives_zero_not_a_refund(self):
        """A tentative minimum below the regular tax means no alternative
        minimum tax, never a negative that would refund regular tax."""
        for regular in ('191111', '250000', '1E+9'):
            with self.subTest(regular=regular):
                result = self.run_amt('single', '700000', regular)
                self.assertEqual(result['alternative_minimum_tax'], D(0))
                self.assertGreater(result['tentative_minimum_tax'], D(0))


class WorkedVectorTests(Base):
    """Exact digit strings, so a rounded or rescaled answer fails."""

    def test_single_below_the_phase_out(self):
        # Exemption 90,100 in full; 300,000 - 90,100 = 209,900 of excess,
        # all below the 244,500 breakpoint: 209,900 x 0.26 = 54,574.
        # Against 50,000 of regular tax the AMT is 4,574.
        result = self.run_amt('single', '300000', '50000')
        self.assertEqual(str(result['exemption']), '90100.0')
        self.assertEqual(str(result['taxable_excess']), '209900.0')
        self.assertEqual(str(result['tentative_minimum_tax']), '54574.000')
        self.assertEqual(str(result['alternative_minimum_tax']), '4574.000')

    def test_single_past_the_complete_phase_out(self):
        # 700,000 is past 680,200, so the exemption is 0 and the whole
        # 700,000 is the excess: 244,500 x 0.26 = 63,570 plus
        # 455,500 x 0.28 = 127,540, giving 191,110. Less 150,000 = 41,110.
        result = self.run_amt('single', '700000', '150000')
        self.assertEqual(str(result['exemption']), '0')
        self.assertEqual(str(result['tentative_minimum_tax']), '191110.000')
        self.assertEqual(str(result['alternative_minimum_tax']), '41110.000')

    def test_joint_inside_the_phase_out(self):
        # 140,200 - 0.5 x (1,200,000 - 1,000,000) = 40,200 of exemption.
        # 1,200,000 - 40,200 = 1,159,800 of excess; 244,500 x 0.26 = 63,570
        # plus 915,300 x 0.28 = 256,284, giving 319,854.
        result = self.run_amt('mfj', '1200000', '0')
        self.assertEqual(str(result['exemption']), '40200.00')
        self.assertEqual(str(result['taxable_excess']), '1159800.00')
        self.assertEqual(str(result['tentative_minimum_tax']), '319854.0000')

    def test_separate_return_halves_both_the_exemption_and_the_breakpoint(self):
        # 70,100 of exemption; 500,000 - 70,100 = 429,900 of excess;
        # 122,250 x 0.26 = 31,785 plus 307,650 x 0.28 = 86,142 = 117,927.
        result = self.run_amt('mfs', '500000', '0')
        self.assertEqual(str(result['exemption']), '70100.0')
        self.assertEqual(str(result['tentative_minimum_tax']), '117927.000')

    def test_zero_and_negative_amti_produce_no_tax(self):
        for amti in ('0', '-50000'):
            with self.subTest(amti=amti):
                result = self.run_amt('single', amti, '0')
                self.assertEqual(result['taxable_excess'], D(0))
                self.assertEqual(result['tentative_minimum_tax'], D(0))
                self.assertEqual(result['alternative_minimum_tax'], D(0))

    def test_amti_with_cents_stays_exact(self):
        # 300,000.07 - 90,100 = 209,900.07 x 0.26 = 54,574.0182
        result = self.run_amt('single', '300000.07', '0')
        self.assertEqual(str(result['tentative_minimum_tax']), '54574.0182')

    def test_a_caller_context_cannot_change_the_answer(self):
        expected = self.run_amt('single', '300000.07', '0')['tentative_minimum_tax']
        previous = getcontext().prec
        try:
            for precision in (6, 15, 28):
                getcontext().prec = precision
                with self.subTest(prec=precision):
                    self.assertEqual(self.run_amt('single', '300000.07', '0')
                                     ['tentative_minimum_tax'], expected)
        finally:
            getcontext().prec = previous


class RefusalTests(Base):
    def assert_refused(self, result, issue):
        self.assertIn(issue, result['issues'])
        self.assertEqual(result['status'], 'needs_input')
        for key in AMOUNT_KEYS:
            self.assertIsNone(result[key], key + ' survived a refusal')

    def test_an_unattested_amti_is_never_treated_as_complete(self):
        """The tables carry almost no Form 6251 Part I item, so an AMTI the
        caller has not vouched for cannot be assumed to include preferences."""
        for value in (False, None):
            with self.subTest(complete=value):
                self.assert_refused(self.run_amt(complete=value),
                                    'amti_preferences_and_adjustments_not_established')

    def test_a_missing_amti_is_refused(self):
        self.assert_refused(self.run_amt(amti=None),
                            'alternative_minimum_taxable_income_missing')

    def test_a_missing_regular_tax_is_refused(self):
        self.assert_refused(self.run_amt(regular=None), 'regular_tax_for_comparison_missing')

    def test_a_supplied_foreign_tax_credit_is_refused_not_ignored(self):
        """Dropping a credit the caller took the trouble to supply would
        overstate the tax while looking like a complete answer."""
        self.assert_refused(self.run_amt(credit='1000'), 'amt_foreign_tax_credit_not_applied')

    def test_every_computed_result_cites_its_parameters(self):
        result = self.run_amt()
        facts = {row['fact']['param'] for row in result['trace']}
        self.assertEqual(facts, {'amt_exemption', 'amt_phaseout_threshold',
                                 'amt_exemption_phaseout_rate', 'amt_rate_first_tier',
                                 'amt_rate_second_tier', 'amt_28pct_breakpoint'})

    def test_a_computed_result_is_provisional_and_says_why(self):
        result = self.run_amt()
        self.assertEqual(result['status'], 'provisional')
        self.assertIn('caller_established_amti_not_independently_verified', result['issues'])
        self.assertTrue(any(a['code'] == 'amti_supplied_not_derived'
                            for a in result['assumptions']))


class InputRejectionTests(Base):
    def test_malformed_amounts_raise(self):
        for kwargs in ({'amti': 'NaN'}, {'amti': 'Infinity'}, {'regular': 'NaN'},
                       {'regular': '-1'}):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(AmtError):
                    self.run_amt(**kwargs)

    def test_a_float_is_rejected(self):
        with self.assertRaises(AmtError):
            alternative_minimum_tax(self.policy, filing_status='single',
                                    alternative_minimum_taxable_income=300000.0,
                                    regular_tax_for_comparison=D('0'), amti_complete=True)

    def test_a_non_boolean_attestation_is_rejected(self):
        for value in (1, 0, 'yes'):
            with self.subTest(value=value):
                with self.assertRaises(AmtError):
                    self.run_amt(complete=value)

    def test_an_unknown_filing_status_is_rejected(self):
        for status in ('married', 'estate', 'SINGLE', '', None):
            with self.subTest(status=status):
                with self.assertRaises(AmtError):
                    self.run_amt(filing_status=status)


class VersionedRecordTests(Base):
    def record(self, **over):
        facts = {'schema_version': 'alternative_minimum_tax_facts_v1', 'tax_year': 2026,
                 'filing_status': 'single', 'alternative_minimum_taxable_income': '300000',
                 'regular_tax_for_comparison': '50000', 'amti_complete': True,
                 'amt_foreign_tax_credit': None}
        facts.update(over)
        return facts

    def test_the_versioned_record_matches_the_direct_call(self):
        result = alternative_minimum_tax_v1(self.record(), self.policy)
        self.assertEqual(str(result['alternative_minimum_tax']), '4574.000')

    def test_the_key_set_is_exact(self):
        for facts in ([self.record(schema_version='v2')]
                      + [{**self.record(), 'extra': 1}]
                      + [{k: v for k, v in self.record().items() if k != key}
                         for key in self.record()]):
            with self.subTest(keys=sorted(facts) if isinstance(facts, dict) else facts):
                with self.assertRaises(AmtError):
                    alternative_minimum_tax_v1(facts, self.policy)

    def test_only_the_supported_law_year_is_accepted(self):
        for year in (2025, 2027, '2026', None):
            with self.subTest(year=year):
                with self.assertRaises(AmtError):
                    alternative_minimum_tax_v1(self.record(tax_year=year), self.policy)

    def test_the_engine_serializes_amounts_as_strings(self):
        result = self.engine.calculate_alternative_minimum_tax_v1(self.record())
        self.assertEqual(result['alternative_minimum_tax'], '4574.000')
        for key in AMOUNT_KEYS:
            self.assertIsInstance(result[key], str)
        json.dumps(result)

    def test_a_refusal_serializes_with_nulls_intact(self):
        result = self.engine.calculate_alternative_minimum_tax_v1(
            self.record(amti_complete=False))
        for key in AMOUNT_KEYS:
            self.assertIsNone(result[key])
        json.dumps(result)

    def test_no_float_survives_serialization(self):
        def walk(value):
            if isinstance(value, float):
                self.fail('a float reached the serialized result')
            if isinstance(value, dict):
                for item in value.values():
                    walk(item)
            if isinstance(value, list):
                for item in value:
                    walk(item)
        walk(self.engine.calculate_alternative_minimum_tax_v1(self.record()))


if __name__ == '__main__':
    unittest.main()

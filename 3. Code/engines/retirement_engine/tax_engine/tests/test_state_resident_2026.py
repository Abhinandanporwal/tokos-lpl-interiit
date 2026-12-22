"""The sourced 2026 state dataset: coverage, invariants and reconciliation.

Value-level expectations for individual jurisdictions live in
test_state_golden_2026; this module asserts properties that must hold for every
jurisdiction regardless of its particular rates.
"""
from decimal import Decimal as D
import unittest

from annual_tax.engine import AnnualTaxEngine
from annual_tax.state_tax.resident import calculate_state_resident
from annual_tax.state_tax.rules import FILING_STATUSES, load_state_rules

JURISDICTIONS = ('AK AL AR AZ CA CO CT DC DE FL GA HI IA ID IL IN KS KY LA MA MD ME MI MN MO MS MT '
                 'NC ND NE NH NJ NM NV NY OH OK OR PA RI SC SD TN TX UT VA VT WA WI WV WY').split()
NO_INCOME_TAX = ('AK', 'FL', 'NH', 'NV', 'SD', 'TN', 'TX', 'WA', 'WY')
#: Taxing jurisdictions with no usable general standard deduction. Taxing the
#: whole base as though the state granted no deduction would be wrong by the
#: size of the deduction, so the standard election refuses by name instead of
#: returning a knowably overstated amount. Michigan's only rows are the Tier 2
#: and Tier 3 deductions a filer qualifies for by birth year; Utah's is the
#: federal amount as an input to its taxpayer-credit worksheet, not a
#: deduction from income.
NO_2026_STANDARD_DEDUCTION = ('MI', 'UT')


def assert_standard_deduction_refusal(case, result, code):
    """A refusal names the missing parameter and carries no amount at all."""
    case.assertEqual(result['status'], 'unsupported')
    case.assertIn('standard_deduction_amount_unavailable', result['issues'])
    for key in ('taxable_income', 'income_tax_before_credits', 'income_tax_after_credits'):
        case.assertIsNone(result[key], f'{code} refused but still reported {key}')


def resident(rules, state, **updates):
    values = dict(state=state, filing_status='single', starting_income=D('75000'),
                  federal_agi=D('75000'), additions=D('0'), subtractions=D('0'),
                  deduction_method='standard', itemized_deduction=D('0'),
                  personal_exemptions=1, dependent_exemptions=0, age65_or_blind_count=0,
                  federal_income_tax_paid=D('0'), allowed_nonrefundable_credits=D('0'),
                  full_year_resident=True, eligibility_established=True,
                  adjustments_complete=True, credits_complete=True, ruleset=rules)
    values.update(updates)
    return calculate_state_resident(**values)


class CoverageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = load_state_rules()

    def test_every_state_and_the_district_are_present(self):
        self.assertEqual(sorted(self.rules.rules), sorted(JURISDICTIONS))
        self.assertEqual(len(JURISDICTIONS), 51)

    def test_no_income_tax_jurisdictions_are_exactly_the_expected_nine(self):
        found = sorted(c for c, r in self.rules.rules.items() if not r.has_individual_income_tax)
        self.assertEqual(found, sorted(NO_INCOME_TAX))

    def test_every_taxing_jurisdiction_has_a_single_and_joint_schedule(self):
        """Single and married-filing-jointly are the two statuses the project
        tax tables state for every taxing jurisdiction, so both must resolve."""
        missing = {code: [s for s in ('single', 'mfj') if rule.bands(s) is None]
                   for code, rule in self.rules.rules.items() if rule.has_individual_income_tax}
        self.assertEqual({c: v for c, v in missing.items() if v}, {})

    def test_filing_status_gaps_are_declared_not_silent(self):
        """Where the tables state no schedule for a status, the record must say
        so in `unverified`. A gap a caller cannot see is worse than a gap."""
        for code, rule in sorted(self.rules.rules.items()):
            if not rule.has_individual_income_tax:
                continue
            absent = [s for s in FILING_STATUSES if rule.bands(s) is None]
            if not absent:
                continue
            with self.subTest(state=code):
                declared = ' '.join(rule.unverified)
                for status in absent:
                    self.assertIn(status, declared,
                                  f'{code} has no {status} schedule and does not declare it')

    def test_every_jurisdiction_cites_an_authority(self):
        for code, rule in sorted(self.rules.rules.items()):
            with self.subTest(state=code):
                self.assertTrue(rule.authorities)
                self.assertTrue(all(a.strip() for a in rule.authorities))

    def test_no_jurisdiction_rests_on_unverified_parameters(self):
        unverified = sorted(c for c, r in self.rules.rules.items() if r.evidence_status == 'unverified')
        self.assertEqual(unverified, [])

    def test_federal_taxable_income_states_do_not_deduct_twice(self):
        """A state starting from federal taxable income has already taken the
        federal deduction and exemptions. Applying a state standard deduction
        or exemption on top of that base would subtract the same relief twice,
        so any such record must say in its notes why it is correct."""
        for code, rule in sorted(self.rules.rules.items()):
            if rule.starting_point != 'federal_taxable_income':
                continue
            with self.subTest(state=code):
                doubles = (rule.deduction.model != 'none' or rule.exemptions.model != 'none')
                if doubles:
                    self.assertTrue(rule.notes.strip(),
                                    f'{code} starts from federal taxable income and still applies a '
                                    f'state deduction or exemption, with no note explaining why')

    def test_the_only_2026_standard_deduction_gaps_are_the_three_named(self):
        """Pins `NO_2026_STANDARD_DEDUCTION` to the dataset rather than to habit.

        A fourth state losing its 2026 amount, or one of these three regaining
        one, must fail here rather than quietly change what the refusal tests
        below are exercising.
        """
        missing = sorted(code for code, rule in self.rules.rules.items()
                         if rule.has_individual_income_tax and rule.deduction.model != 'none'
                         and any(rule.deduction.amounts.get(s) is None for s in ('single', 'mfj')))
        self.assertEqual(missing, sorted(NO_2026_STANDARD_DEDUCTION))
        for code in NO_2026_STANDARD_DEDUCTION:
            with self.subTest(state=code):
                # No 2026 amount for *any* status, not merely for the main two.
                amounts = self.rules.rules[code].deduction.amounts
                self.assertEqual({s: amounts[s] for s in FILING_STATUSES},
                                 {s: None for s in FILING_STATUSES})

    def test_schedules_are_contiguous_and_open_ended(self):
        for code, rule in sorted(self.rules.rules.items()):
            for status in FILING_STATUSES:
                bands = rule.bands(status)
                if bands is None:
                    continue
                with self.subTest(state=code, status=status):
                    self.assertEqual(bands[0].lower, D('0'))
                    self.assertIsNone(bands[-1].upper)
                    for left, right in zip(bands, bands[1:]):
                        self.assertEqual(left.upper, right.lower)
                    self.assertTrue(all(D('0') <= b.rate <= D('1') for b in bands))


class InvariantTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = load_state_rules()
        cls.taxing = sorted(c for c, r in cls.rules.rules.items() if r.has_individual_income_tax)

    def test_every_jurisdiction_produces_an_amount_for_single_and_joint(self):
        """48 of the 51 jurisdictions; the other three refuse, by name.

        MI, UT and VT state no 2026 standard deduction, so the standard
        election yields no amount for either status. That is a refusal with a
        named parameter, never a zero and never a borrowed year's figure.
        """
        computed, refused = set(), set()
        for code in sorted(self.rules.rules):
            for status in ('single', 'mfj'):
                with self.subTest(state=code, status=status):
                    result = resident(self.rules, code, filing_status=status)
                    if result['income_tax_after_credits'] is None:
                        assert_standard_deduction_refusal(self, result, code)
                        refused.add(code)
                        continue
                    self.assertIn(result['status'], ('provisional', 'complete'))
                    self.assertGreaterEqual(result['income_tax_after_credits'], D('0'))
                    self.assertLessEqual(result['income_tax_after_credits'], D('75000'))
                    computed.add(code)
        self.assertEqual(sorted(refused), sorted(NO_2026_STANDARD_DEDUCTION))
        self.assertEqual(len(computed), len(JURISDICTIONS) - len(NO_2026_STANDARD_DEDUCTION))
        self.assertFalse(computed & refused, 'a jurisdiction both computed and refused')

    def test_remaining_statuses_either_compute_or_refuse_with_a_reason(self):
        """Separate, head-of-household and surviving-spouse filers must never
        get a number derived from another status' parameters. Either the record
        states their parameters, or the result is null with a named gap."""
        for code in sorted(self.rules.rules):
            for status in ('mfs', 'hoh', 'qss'):
                with self.subTest(state=code, status=status):
                    result = resident(self.rules, code, filing_status=status)
                    if result['income_tax_after_credits'] is not None:
                        self.assertIn(result['status'], ('provisional', 'complete'))
                        self.assertGreaterEqual(result['income_tax_after_credits'], D('0'))
                        continue
                    self.assertEqual(result['status'], 'unsupported')
                    self.assertTrue(
                        any(i.endswith('_unavailable') or 'unavailable' in i
                            for i in result['issues']),
                        f'{code}/{status} refused without naming the missing parameter: '
                        f'{result["issues"]}')

    def test_zero_income_never_produces_a_positive_tax(self):
        """Zero income is zero tax, except where no amount is produced at all.

        A jurisdiction with no sourced 2026 standard deduction returns nothing,
        which is a different answer from "owes nothing" and must stay different.
        """
        refused = set()
        for code in sorted(self.rules.rules):
            with self.subTest(state=code):
                result = resident(self.rules, code, starting_income=D('0'), federal_agi=D('0'))
                if result['income_tax_after_credits'] is None:
                    assert_standard_deduction_refusal(self, result, code)
                    refused.add(code)
                    continue
                self.assertEqual(result['income_tax_after_credits'], D('0'))
        self.assertEqual(sorted(refused), sorted(NO_2026_STANDARD_DEDUCTION))

    def test_tax_is_nondecreasing_in_income(self):
        points = [D(x) for x in ('0', '15000', '40000', '75000', '150000', '400000', '1200000')]
        for code in self.taxing:
            results = [resident(self.rules, code, starting_income=p, federal_agi=p)
                       for p in points]
            with self.subTest(state=code):
                if code in NO_2026_STANDARD_DEDUCTION:
                    # No amount to order: every point refuses, at every income.
                    for result in results:
                        assert_standard_deduction_refusal(self, result, code)
                    continue
                amounts = [r['income_tax_after_credits'] for r in results]
                self.assertEqual(amounts, sorted(amounts))

    def test_no_jurisdiction_exceeds_its_own_top_marginal_rate(self):
        for code in self.taxing:
            bands = self.rules.rules[code].bands('single')
            top = max(b.rate for b in bands)
            income = D('900000')
            result = resident(self.rules, code, starting_income=income, federal_agi=income)
            with self.subTest(state=code):
                if code in NO_2026_STANDARD_DEDUCTION:
                    assert_standard_deduction_refusal(self, result, code)
                    continue
                self.assertLessEqual(result['income_tax_after_credits'], income * top)

    def test_a_subtraction_never_increases_tax(self):
        for code in self.taxing:
            plain = resident(self.rules, code)
            reduced = resident(self.rules, code, subtractions=D('10000'))
            with self.subTest(state=code):
                if code in NO_2026_STANDARD_DEDUCTION:
                    assert_standard_deduction_refusal(self, plain, code)
                    assert_standard_deduction_refusal(self, reduced, code)
                    continue
                self.assertLessEqual(reduced['income_tax_after_credits'],
                                     plain['income_tax_after_credits'])

    def test_an_addition_never_decreases_tax(self):
        for code in self.taxing:
            plain = resident(self.rules, code)
            raised = resident(self.rules, code, additions=D('10000'))
            with self.subTest(state=code):
                if code in NO_2026_STANDARD_DEDUCTION:
                    assert_standard_deduction_refusal(self, plain, code)
                    assert_standard_deduction_refusal(self, raised, code)
                    continue
                self.assertGreaterEqual(raised['income_tax_after_credits'],
                                        plain['income_tax_after_credits'])

    def test_part_year_residence_is_refused_everywhere(self):
        for code in sorted(self.rules.rules):
            with self.subTest(state=code):
                result = resident(self.rules, code, full_year_resident=False)
                self.assertIsNone(result['income_tax_after_credits'])
                self.assertEqual(result['status'], 'unsupported')

    def test_no_tax_states_return_an_explicit_zero(self):
        for code in NO_INCOME_TAX:
            with self.subTest(state=code):
                result = resident(self.rules, code)
                self.assertEqual(result['income_tax_after_credits'], D('0'))
                self.assertFalse(result['has_individual_income_tax'])

    def test_washington_capital_gains_excise_is_reported_not_zeroed(self):
        result = resident(self.rules, 'WA')
        self.assertEqual(result['income_tax_after_credits'], D('0'))
        self.assertTrue(any(i.startswith('separate_state_level_tax_not_calculated')
                            for i in result['issues']),
                        'WA result must disclose the separate capital gains excise tax')


class ReconciliationTests(unittest.TestCase):
    def test_dataset_agrees_with_the_project_tax_tables(self):
        from tools.verify_state_rules import compare, table_schedules
        rules = load_state_rules()
        findings = [f for f in compare(rules, table_schedules())
                    if f['kind'] not in ('float_artifact_in_tables', 'documented_correction')]
        self.assertEqual(findings, [], 'dataset and TAX_DATA_STANDARD schedules disagree')


class EngineApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()

    def test_public_versioned_state_path(self):
        facts = {'schema_version': 'state_resident_facts_v1', 'state': 'IL',
                 'filing_status': 'mfj', 'starting_income': '100000', 'federal_agi': '100000',
                 'additions': '2000', 'subtractions': '10000', 'deduction_method': 'none',
                 'itemized_deduction': '0', 'personal_exemptions': 1, 'dependent_exemptions': 0,
                 'age65_or_blind_count': 0, 'federal_income_tax_paid': '0',
                 'allowed_nonrefundable_credits': '1000', 'full_year_resident': True,
                 'eligibility_established': True, 'adjustments_complete': True,
                 'credits_complete': True, 'source_id': 'state-record'}
        result = self.engine.calculate_state_resident_v1(facts)
        self.assertEqual(result['status'], 'provisional')
        self.assertEqual(result['jurisdiction'], 'IL')
        # Serialized output is Decimal strings, never floats.
        self.assertIsInstance(result['income_tax_after_credits'], str)

    def test_state_coverage_report_lists_every_jurisdiction(self):
        report = self.engine.state_coverage_v1()
        self.assertEqual(report['schema_version'], 'state_coverage_v1')
        self.assertEqual(sorted(report['jurisdictions']), sorted(JURISDICTIONS))
        self.assertEqual(report['law_year'], 2026)


if __name__ == '__main__':
    unittest.main()

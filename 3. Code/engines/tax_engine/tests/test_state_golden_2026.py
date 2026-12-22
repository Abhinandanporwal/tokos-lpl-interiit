"""Worked 2026 expectations computed from the cited statutory parameters.

Each vector states the arithmetic it asserts, so a reader can check the number
against the authority named in the dataset rather than against this engine.
These are resident income tax before payments and outside any local tax.
"""
from decimal import Decimal as D
import unittest

from annual_tax.engine import AnnualTaxEngine
from annual_tax.state_tax.illinois import calculate_illinois_resident
from annual_tax.state_tax.resident import calculate_state_resident
from annual_tax.state_tax.rules import load_state_rules


#: Taxing jurisdictions with no usable general standard deduction (Michigan
#: publishes only its birth-year Tier 2 and Tier 3 deductions; Utah's figure is
#: an input to its taxpayer-credit worksheet). The standard election refuses
#: for them rather than taxing the base as though the state granted nothing, so
#: no vector below can read an amount out of their results.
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


class IllinoisConsistencyTests(unittest.TestCase):
    """The bounded Illinois contract and the general engine must not disagree.

    Two independent encodings of one state's law are a useful cross-check only
    while they are actually compared.
    """

    @classmethod
    def setUpClass(cls):
        cls.rules = load_state_rules()
        cls.bundle = AnnualTaxEngine().policy.selected_federal_bundle

    def legacy(self, **updates):
        values = dict(policy=self.bundle, filing_status='mfj', federal_agi=D('100000'),
                      additions=D('2000'), subtractions=D('10000'), eligible_exemptions=2,
                      additional_allowance=D('0'), allowed_nonrefundable_credits=D('1000'),
                      full_year_resident=True, eligibility_established=True,
                      adjustments_complete=True, credits_complete=True)
        values.update(updates)
        return calculate_illinois_resident(**values)

    def general(self, **updates):
        # The dataset states Illinois' joint allowance as one per-return figure
        # already covering both spouses, so it is claimed once where the legacy
        # contract counts two eligible exemptions.
        values = dict(filing_status='mfj', starting_income=D('100000'), federal_agi=D('100000'),
                      additions=D('2000'), subtractions=D('10000'), personal_exemptions=1,
                      allowed_nonrefundable_credits=D('1000'), deduction_method='none')
        values.update(updates)
        return resident(self.rules, 'IL', **values)

    def test_same_tax_for_the_same_established_facts(self):
        legacy, general = self.legacy(), self.general()
        self.assertEqual(general['state_agi'], legacy['base_income'])
        self.assertEqual(general['exemption_allowance'], legacy['exemption_allowance'])
        self.assertEqual(general['taxable_income'], legacy['taxable_income'])
        self.assertEqual(general['income_tax_after_credits'], legacy['income_tax_after_credits'])

    def test_same_exemption_cliff_boundary(self):
        for agi in (D('500000'), D('500001')):
            with self.subTest(agi=agi):
                legacy = self.legacy(federal_agi=agi, additions=D('0'), subtractions=D('0'))
                general = self.general(starting_income=agi, federal_agi=agi,
                                       additions=D('0'), subtractions=D('0'))
                self.assertEqual(general['exemption_allowance'], legacy['exemption_allowance'])
                self.assertEqual(general['income_tax_after_credits'],
                                 legacy['income_tax_after_credits'])

    def test_additional_allowance_maps_to_the_age_or_blindness_exemption(self):
        legacy = self.legacy(additional_allowance=D('1000'))
        general = self.general(age65_or_blind_count=1)
        self.assertEqual(general['exemption_allowance'], legacy['exemption_allowance'])
        self.assertEqual(general['income_tax_after_credits'], legacy['income_tax_after_credits'])


class FlatRateVectorTests(unittest.TestCase):
    """Flat-rate states: tax is one multiplication on a stated base."""

    @classmethod
    def setUpClass(cls):
        cls.rules = load_state_rules()

    def test_flat_states_match_rate_times_taxable_income(self):
        """One multiplication per flat state, except where there is no base.

        Michigan and Utah are flat and have no sourced 2026 standard deduction,
        so they report no taxable income to multiply; the refusal is asserted
        by name instead of the product.
        """
        flat = [c for c, r in self.rules.rules.items()
                if r.has_individual_income_tax and r.structure == 'flat']
        self.assertTrue(flat, 'dataset should contain flat-rate jurisdictions')
        refused = set()
        for code in sorted(flat):
            result = resident(self.rules, code, starting_income=D('120000'), federal_agi=D('120000'))
            with self.subTest(state=code):
                if result['taxable_income'] is None:
                    assert_standard_deduction_refusal(self, result, code)
                    refused.add(code)
                    continue
                bands = self.rules.rules[code].bands('single')
                rate = max(b.rate for b in bands)
                threshold = max((b.upper for b in bands if b.rate == 0 and b.upper is not None),
                                default=D('0'))
                expected = max(D('0'), result['taxable_income'] - threshold) * rate
                self.assertEqual(result['income_tax_before_credits'], expected)
        self.assertEqual(sorted(refused),
                         sorted(set(flat) & set(NO_2026_STANDARD_DEDUCTION)))
        self.assertEqual(sorted(refused), ['MI', 'UT'])


class ProgressiveBoundaryTests(unittest.TestCase):
    """At a bracket edge, one more cent is taxed at the next rate and no more."""

    @classmethod
    def setUpClass(cls):
        cls.rules = load_state_rules()

    def test_every_internal_bracket_edge_is_exact(self):
        cent = D('0.01')
        refused = set()
        for code, rule in sorted(self.rules.rules.items()):
            if not rule.has_individual_income_tax:
                continue
            # Push the edge through deductions and exemptions by solving for
            # the income that lands the taxable base exactly on the edge. Where
            # the 2026 standard deduction is unsourced there is no offset to
            # measure, because there is no result: the probe refuses by name.
            probe = resident(self.rules, code, starting_income=D('0'), federal_agi=D('0'))
            if probe['deduction_allowed'] is None:
                with self.subTest(state=code):
                    assert_standard_deduction_refusal(self, probe, code)
                refused.add(code)
                continue
            bands = rule.bands('single')
            for index, band in enumerate(bands[:-1]):
                edge = band.upper
                offset = probe['deduction_allowed'] + probe['exemption_allowance']
                income = edge + offset
                at = resident(self.rules, code, starting_income=income, federal_agi=income)
                over = resident(self.rules, code, starting_income=income + cent,
                                federal_agi=income + cent)
                if at['taxable_income'] != edge:
                    continue  # A phase-out moves the allowance; covered elsewhere.
                with self.subTest(state=code, edge=str(edge)):
                    step = over['income_tax_before_credits'] - at['income_tax_before_credits']
                    self.assertEqual(step, cent * bands[index + 1].rate)
        self.assertEqual(sorted(refused), sorted(NO_2026_STANDARD_DEDUCTION))


if __name__ == '__main__':
    unittest.main()

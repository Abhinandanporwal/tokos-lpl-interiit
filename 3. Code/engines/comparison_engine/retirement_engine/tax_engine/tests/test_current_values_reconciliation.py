"""The state dataset must not carry a value its own source has withdrawn.

`TAX_DATA_FINAL/tax/ENGINE/current_values.csv` merges three streams and marks
the winner of each key `recommended`. A row that lost -- `superseded_by` names a
better one -- is, in the package's own words, never to be used.

Arizona was the case that made this worth testing. The dataset carried an
8,350 / 16,700 standard deduction that came from the tax team's unverified 2026
rows (tier 7). The package withdraws both in favour of the loop-verified
official figures of 15,750 / 31,500 -- roughly double. Using the withdrawn pair
inflated every Arizona resident's taxable income by about 15,000 and the
calculation gave no sign of it, because a number was available and no rule was
missing. Nothing in the engine could have caught that; only the comparison can.

Missouri looks like the same shape and is not. Its booklet says in so many words
that the state and federal standard deductions are the same amounts, so the
dataset's 16,100 / 32,200 is this year's federal figure under a stated
conformity, while the package carries last year's because that is the booklet it
read. That difference is a tax-year judgement, not a withdrawn value, and the
tests below pin the distinction rather than letting a tool flatten it.

Run: `python -B -m unittest tests.test_current_values_reconciliation`
"""
from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools import reconcile_current_values as reconcile  # noqa: E402

from annual_tax.state_tax.rules import load_state_rules  # noqa: E402

RULES = load_state_rules()


def findings():
    data = json.loads(reconcile.TARGET.read_text(encoding='utf-8'))
    return reconcile.classify(data, reconcile.load_table())


class NoWithdrawnValueSurvives(unittest.TestCase):
    def test_the_dataset_carries_no_superseded_allowance(self):
        withdrawn = [f for f in findings() if f['kind'] == 'superseded']
        self.assertEqual(withdrawn, [], 'run `python -I tools/reconcile_current_values.py --apply`')

    def test_the_checker_agrees(self):
        import contextlib
        import io
        with contextlib.redirect_stdout(io.StringIO()):   # the report is for a reader, not the suite
            self.assertEqual(reconcile.main(['--check']), 0)

    def test_arizona_uses_the_official_figures_not_the_withdrawn_ones(self):
        amounts = RULES.rules['AZ'].deduction.amounts
        self.assertEqual(amounts['single'], Decimal('15750'))
        self.assertEqual(amounts['mfj'], Decimal('31500'))
        self.assertNotEqual(amounts['single'], Decimal('8350'))

    def test_arizona_discloses_where_its_figure_came_from(self):
        notes = ' '.join(RULES.rules['AZ'].unverified)
        self.assertIn('TAX_DATA_FINAL withdraws', notes)
        self.assertIn('8350', notes)

    def test_the_arizona_correction_moves_the_tax(self):
        """A regression guard with an amount on it, not just a parameter."""
        from annual_tax.state_tax.resident import calculate_state_resident
        result = calculate_state_resident(
            state='AZ', filing_status='single', starting_income=Decimal('100000'),
            federal_agi=Decimal('100000'), additions=Decimal(0), subtractions=Decimal(0),
            deduction_method='standard', itemized_deduction=Decimal(0),
            personal_exemptions=0, dependent_exemptions=0, age65_or_blind_count=0,
            federal_income_tax_paid=Decimal(0), allowed_nonrefundable_credits=Decimal(0),
            full_year_resident=True, eligibility_established=True,
            adjustments_complete=True, credits_complete=True, ruleset=RULES)
        self.assertEqual(result['deduction_allowed'], Decimal('15750'))
        self.assertEqual(result['taxable_income'], Decimal('84250'))


class ConformityIsNotTreatedAsAStaleValue(unittest.TestCase):
    def test_missouri_is_classified_as_conformity_not_superseded(self):
        kinds = {(f['state'], f['status']): f['kind'] for f in findings()
                 if f['state'] == 'MO' and f['block'] == 'standard_deduction'}
        self.assertEqual(kinds.get(('MO', 'single')), 'conformity_to_federal')
        self.assertEqual(kinds.get(('MO', 'mfj')), 'conformity_to_federal')

    def test_missouri_keeps_the_current_federal_amount(self):
        federal = reconcile.federal_standard_deduction()
        amounts = RULES.rules['MO'].deduction.amounts
        self.assertEqual(amounts['single'], Decimal(federal['single']))
        self.assertEqual(amounts['mfj'], Decimal(federal['mfj']))

    def test_missouri_says_the_figure_rests_on_conformity(self):
        notes = ' '.join(RULES.rules['MO'].unverified)
        self.assertIn('conformity to the federal amount', notes)
        self.assertIn('decoupled', notes)

    def test_conformity_is_never_inferred_from_two_numbers_matching(self):
        """Only a state whose own rows carry the sentence may be treated this way.

        Colorado's deduction also equals a federal figure, but its rows carry no
        conformity sentence in this parameter, so it must not be classified here.
        """
        conforming = {f['state'] for f in findings() if f['kind'] == 'conformity_to_federal'}
        self.assertEqual(conforming, {'MO'})


class TheReportStaysHonestAboutWhatWasNotDecided(unittest.TestCase):
    """Differences the tool deliberately leaves alone must stay visible."""

    def test_remaining_differences_are_classified_not_hidden(self):
        kinds = {f['kind'] for f in findings()}
        self.assertTrue(kinds <= {'agrees', 'superseded', 'conformity_to_federal',
                                  'newer_in_dataset', 'absent', 'fill_candidate',
                                  'fill_needs_a_convention'}, sorted(kinds))

    def test_every_fillable_cell_has_been_filled(self):
        self.assertEqual([f for f in findings() if f['kind'] == 'fill_candidate'], [],
                         'run `python -I tools/reconcile_current_values.py --apply`')

    def test_a_cell_held_back_still_refuses_and_says_why(self):
        """A cell the tool would not fill must stay empty, with a stated reason.

        Michigan is the case to hold: its only standard-deduction rows are the
        Tier 2 and Tier 3 deductions a filer qualifies for by birth year, so a
        general allowance cannot be taken from them, and the record must keep
        refusing rather than grant every Michigan filer $20,000.
        """
        held = [f for f in findings() if f['kind'] == 'fill_needs_a_convention']
        self.assertGreater(len(held), 0)
        for item in held:
            with self.subTest(state=item['state'], block=item['block'], status=item['status']):
                self.assertTrue(item['reason'].strip())
                block = (RULES.rules[item['state']].deduction if item['block'] == 'standard_deduction'
                         else RULES.rules[item['state']].exemptions)
                amounts = block.amounts if item['block'] == 'standard_deduction' else block.personal
                self.assertIsNone((amounts or {}).get(item['status']))
        michigan = [f for f in held if f['state'] == 'MI' and f['block'] == 'standard_deduction']
        self.assertEqual(len(michigan), 3)
        self.assertIn('conditional on who the filer is', michigan[0]['reason'])

    def test_a_filled_cell_records_the_tax_year_it_came_from(self):
        """Vermont stopped refusing; the year that bought it must travel along."""
        amounts = RULES.rules['VT'].deduction.amounts
        self.assertEqual(amounts['single'], Decimal('7650'))
        self.assertEqual(amounts['hoh'], Decimal('11450'))
        notes = ' '.join(RULES.rules['VT'].unverified)
        self.assertIn('filled from TAX_DATA_FINAL', notes)
        self.assertIn('tax year 2025', notes)
        self.assertIn('not 2026 law', notes)

    def test_a_cell_filled_from_a_2026_document_claims_no_shortfall(self):
        """New York's rows are tier 1 and dated 2026: no caveat is owed."""
        note = next(n for n in RULES.rules['NY'].unverified
                    if n.startswith('standard_deduction hoh: filled from'))
        self.assertIn('tax year 2026', note)
        self.assertNotIn('not 2026 law', note)

    def test_iowa_keeps_its_no_double_count_protection(self):
        """Filling Iowa's other statuses would have switched the rule off.

        Its newest rows for them are 2022 figures from before Iowa conformed to
        the federal deduction. Mixing those into the record would make the
        amounts no longer uniformly conformity-derived, and the full federal
        deduction would be taken a second time for single and joint filers.
        """
        rule = RULES.rules['IA']
        self.assertTrue(rule.deduction.already_included_in_starting_point)
        self.assertIsNone(rule.deduction.amounts['hoh'])
        held = [f for f in findings() if f['state'] == 'IA' and f['kind'] == 'fill_needs_a_convention'
                and f['block'] == 'standard_deduction']
        self.assertEqual(sorted(f['status'] for f in held), ['hoh', 'mfs', 'qss'])
        self.assertIn('one reading of one document', held[0]['reason'])

    def test_a_dataset_value_newer_than_the_package_is_kept_and_reported(self):
        newer = {f['state'] for f in findings() if f['kind'] == 'newer_in_dataset'}
        self.assertIn('IL', newer)
        # Illinois' 2026 bulletin figure, not the package's 2025 reading.
        self.assertEqual(RULES.rules['IL'].exemptions.personal['single'], Decimal('2925'))


if __name__ == '__main__':
    unittest.main()

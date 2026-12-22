"""Hand-worked checks on the state data loaded from TAX_DATA_FINAL on 17 Nov 2026.

Every expected figure below is worked by hand from the package rows named in the comment, not read back
from the engine. The decisions behind each cell (applied and not applied) are in `_update_log/`.
"""
from __future__ import annotations

import sys
import json
import unittest
from decimal import Decimal as D
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from annual_tax.state_tax.resident import calculate_state_resident  # noqa: E402
from annual_tax.state_tax.rules import FILING_STATUSES, load_state_rules  # noqa: E402

RULES = load_state_rules()


def run(state, status, income, **overrides):
    kwargs = dict(starting_income=D(income), federal_agi=D(0), additions=D(0), subtractions=D(0),
                  deduction_method='standard', itemized_deduction=D(0), personal_exemptions=0,
                  dependent_exemptions=0, age65_or_blind_count=0, federal_income_tax_paid=D(0),
                  allowed_nonrefundable_credits=D(0), full_year_resident=True,
                  eligibility_established=True, adjustments_complete=True, credits_complete=True)
    kwargs.update(overrides)
    return calculate_state_resident(state=state, filing_status=status, ruleset=RULES, **kwargs)


class ReplacedScheduleTests(unittest.TestCase):
    def test_west_virginia_single_uses_the_official_2026_rates(self):
        # L-B0093 (tier 1, 2026): 2.11% to 10,000; 2.81% to 25,000; 3.16% to 40,000; 4.22% to 60,000;
        # 4.58% above. The dataset held the 2025 rates (2.22%... 4.82%) until 17 Nov 2026.
        # Taxable 70,000: 10,000*.0211 = 211; 15,000*.0281 = 421.50; 15,000*.0316 = 474;
        # 20,000*.0422 = 844; 10,000*.0458 = 458; total 2,408.50.
        result = run('WV', 'single', 70000, deduction_method='none')
        self.assertEqual(result['status'], 'provisional')
        self.assertEqual(result['taxable_income'], D('70000'))
        self.assertEqual(result['income_tax_before_credits'], D('2408.50'))

    def test_north_dakota_zero_band_ends_at_the_2026_figure(self):
        # L-B0487 (tier 1, 2026) single: 0% to 49,575; 1.95% to 250,400; 2.5% above.
        # Federal taxable income 300,000 (its standard deduction is already inside): 200,825*.0195 = 3,916.0875
        # + 49,600*.025 = 1,240 -> 5,156.0875.
        result = run('ND', 'single', 300000)
        self.assertEqual(result['income_tax_before_credits'], D('5156.0875'))


class LoadedScheduleTests(unittest.TestCase):
    def test_new_york_head_of_household_is_now_computed(self):
        # B0902 (tier 1, 2026) HoH: 3.9% to 12,800; 4.4% to 17,650; 5.15% to 20,900; 5.4% to 107,650.
        # Taxable 100,000 (no deduction): 12,800*.039 = 499.20; 4,850*.044 = 213.40;
        # 3,250*.0515 = 167.375; 79,100*.054 = 4,271.40; total 5,151.375.
        result = run('NY', 'hoh', 100000, deduction_method='none')
        self.assertEqual(result['status'], 'provisional')
        self.assertEqual(result['income_tax_before_credits'], D('5151.375'))

    def test_a_schedule_the_package_could_not_support_is_still_refused_by_name(self):
        # Idaho head of household: only a 2024 table (top rate 5.695%) exists and Idaho's 2026 rate is 5.3%.
        result = run('ID', 'hoh', 75000)
        self.assertEqual(result['status'], 'unsupported')
        self.assertIn('rate_schedule_unavailable_for_filing_status', result['issues'])
        self.assertIsNone(result['income_tax_after_credits'])


class LoadedAllowanceTests(unittest.TestCase):
    def test_missouri_married_separate_deduction_grows_by_the_published_step(self):
        # L-B0070 (tier 3, tax year 2025): mfs 15,750 with no box, 17,350 with one box (+1,600 per box).
        base = run('MO', 'single', 100000)
        self.assertEqual(base['deduction_allowed'], D('16100'))
        one = run('MO', 'single', 100000, age65_or_blind_count=1)
        self.assertEqual(one['deduction_allowed'], D('18100'))        # 16,100 + the published 2,000

    def test_nebraska_filled_status_carries_its_own_step_and_others_are_refused(self):
        # L-B0074 (tier 3, 2025): head of household 12,600 / 14,600 / 16,600 -> step 2,000.
        hoh = run('NE', 'hoh', 100000, age65_or_blind_count=2)
        self.assertEqual(hoh['deduction_allowed'], D('16600'))
        # Single has a 2026 base amount (8,850) but its only box figure is 1,600 from tax year 2018 (L-B0343-V00342, tier 3). Until 18 Nov 2026 that figure was refused as too old; the user's rule is
        # "take the latest data whatever its year and flag it", so it is now applied: one box = 8,850 + 1,600 = 10,450, and the result says the figure is from 2018 (tests/test_stale_year_allowances.py).
        single = run('NE', 'single', 100000, age65_or_blind_count=1)
        self.assertEqual(single['status'], 'provisional')
        self.assertEqual(single['deduction_allowed'], D('10450'))
        self.assertIn('tax year 2018', json.dumps(single, default=str))
        # Surviving spouse has no Nebraska standard deduction figure at all, so a claim there is still refused by name.
        qss = run('NE', 'qss', 100000, age65_or_blind_count=1)
        self.assertEqual(qss['status'], 'unsupported')

    def test_district_of_columbia_age_addition_depends_on_filing_status(self):
        # L-B0458 (tier 1, 2026): 2,050 for an unmarried filer, 1,650 for a married one, per box.
        # DC single standard deduction 16,100; taxable income falls by exactly the addition.
        base = run('DC', 'single', 100000)
        aged = run('DC', 'single', 100000, age65_or_blind_count=1)
        self.assertEqual(base['taxable_income'] - aged['taxable_income'], D('2050'))
        base = run('DC', 'mfj', 100000)
        aged = run('DC', 'mfj', 100000, age65_or_blind_count=2)
        self.assertEqual(base['taxable_income'] - aged['taxable_income'], D('3300'))

    def test_a_conditional_figure_is_not_applied_and_travels_with_the_result(self):
        # Michigan's only standard-deduction rows depend on birth year; they are not a general allowance.
        result = run('MI', 'single', 75000)
        self.assertEqual(result['status'], 'unsupported')
        self.assertIn('standard_deduction_amount_unavailable', result['issues'])
        notes = ' '.join(result['unverified_parameters'])
        self.assertIn('not applied', notes)

    def test_every_filled_cell_states_the_year_it_comes_from(self):
        for code, rule in RULES.rules.items():
            if not rule.has_individual_income_tax:
                continue
            for note in rule.unverified:
                if 'filled from TAX_DATA_FINAL' in note:
                    self.assertIn('tax year', note, code + ': ' + note[:80])


class CoverageTests(unittest.TestCase):
    def test_non_joint_statuses_resolve_in_more_states_than_before_the_load(self):
        # Before 17 Nov 2026 (dataset recorded in _update_log): mfs 11, hoh 11, qss 8 of 42 taxing states.
        taxing = [c for c, r in RULES.rules.items() if r.has_individual_income_tax]
        self.assertEqual(len(taxing), 42)
        for status, before in (('mfs', 11), ('hoh', 11), ('qss', 8)):
            resolved = [c for c in taxing if run(c, status, 75000, personal_exemptions=1)['status'] != 'unsupported']
            with self.subTest(status=status):
                self.assertGreater(len(resolved), before + 5)

    def test_a_refusal_is_never_a_zero(self):
        taxing = [c for c, r in RULES.rules.items() if r.has_individual_income_tax]
        for code in taxing:
            for status in FILING_STATUSES:
                result = run(code, status, 75000)
                if result['status'] == 'unsupported':
                    self.assertIsNone(result['income_tax_after_credits'], (code, status))


if __name__ == '__main__':
    unittest.main()

"""Age-65 / blindness allowances loaded from TAX_DATA_FINAL (18 Nov 2026), with worked examples.

Every expected number below is arithmetic done by hand from the cited TAX_DATA_FINAL row ids (see _update_log/CHANGES_age65.md for the full ledger) and the
state's own 2026 rate table in the dataset. The tests fail on the engine as it was before this change (backup in _update_log/backup_before_age65/).
One age-or-blindness "box" is one claim (age 65, or blind); the engine takes the count.
"""
import unittest
from decimal import Decimal as D

from annual_tax.state_tax.resident import calculate_state_resident
from annual_tax.state_tax.rules import load_state_rules

AGE_REFUSAL = ('age65_or_blind_allowance_unavailable', 'age65_or_blind_allowance_unavailable_for_filing_status')


def run(state, income, count, filing='single', starting=None, **updates):
    rules = load_state_rules()
    rule = rules.require(state)
    exemptions = rule.exemptions
    personal = 0 if exemptions is None or exemptions.model == 'none' else (2 if (filing == 'mfj' and not exemptions.per_return) else 1)
    values = dict(state=state, filing_status=filing, starting_income=D(income) if starting is None else D(starting), federal_agi=D(income),
                  additions=D(0), subtractions=D(0), deduction_method='standard', itemized_deduction=D(0), personal_exemptions=personal,
                  dependent_exemptions=0, age65_or_blind_count=count, federal_income_tax_paid=D(0), allowed_nonrefundable_credits=D(0),
                  full_year_resident=True, eligibility_established=True, adjustments_complete=True, credits_complete=True)
    values.update(updates)
    return calculate_state_resident(ruleset=rules, **values)


class FilledStates(unittest.TestCase):
    def test_maryland_extra_exemption_1000_per_box(self):
        # rows: MD additional_exemption_age65_or_blind = 1000 (all statuses, L-B0164-V00010, tier 3, undated page): each of taxpayer and spouse, if 65 or older or blind.
        # single, AGI 100,000: standard deduction 3,350 and personal exemption 3,200 (dataset rows), so taxable income = 93,450 (no box) or 92,450 (one box).
        # MD bands (dataset): 2% to 1,000; 3% to 2,000; 4% to 3,000; 4.75% to 100,000. Tax(93,450) = 20 + 30 + 40 + 90,450 x 4.75% = 4,386.375;
        # Tax(92,450) = 90 + 89,450 x 4.75% = 4,338.875; the difference is 1,000 x 4.75% = 47.50.
        none, one = run('MD', 100000, 0), run('MD', 100000, 1)
        self.assertEqual(none['income_tax_after_credits'], D('4386.375'))
        self.assertEqual(one['income_tax_after_credits'], D('4338.875'))
        self.assertEqual(none['income_tax_after_credits'] - one['income_tax_after_credits'], D('47.5'))

    def test_california_senior_credit_149_is_a_credit_not_a_deduction(self):
        # rows: CA senior_exemption_credit_amount = 149 (L-B0142-V00408, tier 3, tax year 2024) and blind_exemption_credit_amount = 149 (same year: equal, so one count is safe).
        # single, AGI 100,000: standard deduction 5,900 -> taxable 94,100. Bands: 11,456 x 1% = 114.56; 15,701 x 2% = 314.02; 15,704 x 4% = 628.16; 16,637 x 6% = 998.22;
        # 15,699 x 8% = 1,255.92; (94,100 - 75,197) = 18,903 x 9.3% = 1,757.979; total 5,068.859. The record carries no personal credit, so the box credit is the only credit: 5,068.859 - 149.
        none, one = run('CA', 100000, 0), run('CA', 100000, 1)
        self.assertEqual(none['income_tax_before_credits'], D('5068.859'))
        self.assertEqual(none['income_tax_after_credits'], D('5068.859'))
        self.assertEqual(one['income_tax_before_credits'], D('5068.859'))             # taxable income is NOT reduced
        self.assertEqual(one['income_tax_after_credits'], D('4919.859'))
        self.assertEqual(one['exemption_credits'], D('149'))

    def test_maine_per_box_addition_derived_from_the_published_schedule(self):
        # rows (all tier 1, 2026): unmarried 65 or over OR blind = 2,050 (L-B0057-V00111); unmarried 65 or over AND blind = 4,100  = two boxes x 2,050.
        # single, AGI 100,000: standard deduction 15,700, personal exemption 5,300 -> taxable 79,000 (no box) or 76,950 (one box = 2,050).
        # ME single bands: 5.8% to 27,400; 6.75% to 64,850; 7.15% above. Tax(79,000) = 1,589.2 + 2,527.875 + 14,150 x 7.15% = 5,128.8; Tax(76,950) = 1,589.2 + 2,527.875 + 12,100 x 7.15% = 4,982.225.
        none, one = run('ME', 100000, 0), run('ME', 100000, 1)
        self.assertEqual(none['income_tax_after_credits'], D('5128.8'))
        self.assertEqual(one['income_tax_after_credits'], D('4982.225'))
        two = run('ME', 100000, 2)                                              # a person who is 65 and blind: two boxes = 4,100
        self.assertEqual(two['taxable_income'], D('74900'))

    def test_maine_married_filing_separately_stays_refused(self):
        # the printed MFS wording carries a footnote that makes the amount depend on the spouse: not a general amount
        result = run('ME', 100000, 1, filing='mfs')
        self.assertEqual(result['status'], 'unsupported')
        self.assertTrue(set(AGE_REFUSAL) & set(result['issues']))
        self.assertIsNone(result['income_tax_after_credits'])

    def test_minnesota_aged_or_blind_addition(self):
        # rows: MN additional_standard_deduction_age65, tier 1, 2026: single 2,000 (L-B0069-V00105; the row says "aged or blind", one amount for both), mfj 1,600 (, per spouse),
        # qss 1,600; mfs 1,550 (, tier 3, 2025, the blindness row of the same year is also 1,550).
        # single, AGI 100,000: standard deduction 15,300, no personal exemption -> taxable 84,700 (no box) or 82,700 (one box). Bands: 5.35% to 33,310; 6.8% to 109,430.
        # Tax(84,700) = 1,782.085 + 51,390 x 6.8% = 5,276.605; Tax(82,700) = 1,782.085 + 49,390 x 6.8% = 5,140.605; difference 2,000 x 6.8% = 136.
        none, one = run('MN', 100000, 0), run('MN', 100000, 1)
        self.assertEqual(none['income_tax_after_credits'], D('5276.605'))
        self.assertEqual(one['income_tax_after_credits'], D('5140.605'))
        joint = run('MN', 100000, 2, filing='mfj')                              # both spouses 65: 2 x 1,600 on a joint standard deduction of 30,600
        self.assertEqual(joint['deduction_allowed'], D('33800'))

    def test_no_state_is_refused_where_it_was_resolved_before(self):
        for state in ('MD', 'CA', 'ME', 'MN'):
            self.assertEqual(run(state, 100000, 0)['status'], 'provisional')


class StartingPointStates(unittest.TestCase):
    """Colorado, Iowa and North Dakota start from federal taxable income, which already holds the federal additional standard deduction for age or blindness."""

    def test_no_refusal_and_no_double_count(self):
        for state in ('CO', 'IA', 'ND'):
            base = run(state, 60000, 0, starting='46000')
            aged = run(state, 60000, 1, starting='46000')
            self.assertEqual(aged['status'], 'provisional', state)
            self.assertEqual(aged['income_tax_after_credits'], base['income_tax_after_credits'], state)    # nothing added: it is inside the starting figure
            self.assertIn('age65_or_blind_allowance_inside_the_starting_point', [a['code'] for a in aged['assumptions']], state)
            self.assertNotIn('age65_or_blind_allowance_inside_the_starting_point', [a['code'] for a in base['assumptions']], state)

    def test_a_state_that_does_not_start_from_federal_taxable_income_still_refuses(self):
        # HI starts from federal AGI and the data holds no age allowance row for it: the engine cannot tell "none by law" from "missing" (NC, which this test used until 21 Nov 2026, now has a none_by_law row: tests/test_age65_none_by_law.py)
        self.assertTrue(set(AGE_REFUSAL) & set(run('HI', 60000, 1)['issues']))


class StillRefused(unittest.TestCase):
    """Each of these has data that does NOT fit the engine's model, or no data at all. A claim is refused, never turned into a zero."""

    def assert_refuses(self, state, filing='single'):
        self.assertEqual(run(state, 80000, 0, filing=filing)['status'], 'provisional', state + ' resolves without the claim')
        result = run(state, 80000, 1, filing=filing)
        self.assertEqual(result['status'], 'unsupported', state)
        self.assertTrue(set(AGE_REFUSAL) & set(result['issues']), state)
        for key in ('taxable_income', 'income_tax_before_credits', 'income_tax_after_credits'):
            self.assertIsNone(result[key], state + ' reported ' + key)

    def test_arizona_age_amount_differs_from_blind_amount(self):
        # AZ: age 65 = 2,100 (L-B0454-V00007, 2025) but blind = 1,500; the engine's single count cannot say which; and the data is an income exemption, the record's exemptions are a credit
        self.assert_refuses('AZ')

    # Georgia (1,300, tax year 2023) and Nebraska (1,600 / 1,300, tax year 2018) were refused here as "too old" until 18 Nov 2026. The user's rule is "take the latest data whatever its year, and flag the year":
    # they are now APPLIED and flagged, and tests/test_stale_year_allowances.py holds their worked examples.

    # New Mexico (9 amounts by FAGI band per status, L-B0077-) and the six states AZ MT OH SC WV KY (when the caller gives the age / blind split) are modelled since 18 Nov 2026:
    # tests/test_senior_state_rules.py. With only the COMBINED count the six still refuse (test_arizona_age_amount_differs_from_blind_amount above); New Mexico works from the combined count.

    def test_states_with_no_age_row_in_the_data(self):
        for state in ('HI',):                            # CT left this list on 21 Nov 2026 (none_by_law); RI and LA on 21 Nov 2026 too (M-068); HI has its amount since then but still refuses the COMBINED count (needs the age / blind split)
            self.assert_refuses(state)


if __name__ == '__main__':
    unittest.main()

"""Collectibles (the 28% rate gain) in the annual federal calculation (18 Nov 2026).

Law: a LONG-TERM gain on a collectible is taxed at the ordinary rate but never above 28% (the 28% is a CAP, not a flat rate). Structure: 26 U.S.C. 1(h)(1)(A)-(F), written from the statute (our tables hold the 28% cap and the
0/15/20 thresholds but not the worksheet's stacking), so these tests pin the arithmetic by hand, not by reading the engine's own output.

2026 single bands (from the engine's data): 10% to 12,400; 12% to 50,400; 22% to 105,700; 24% to 201,775; 32% to 256,225; 35% to 640,600; 37% above. 0% long-term up to 49,450; 15% up to 545,500.
Hand tax on the band tops: 12,400 -> 1,240;  50,400 -> 5,800;  105,700 -> 17,966;  201,775 -> 41,024;  256,225 -> 58,448;  640,600 -> 192,979.25.
Y (the top of the last band below 25%) = 201,775.
"""
import csv
import os
import unittest
from decimal import Decimal as D
from pathlib import Path

from annual_tax.annual_return import calculate_annual_return_v1
from annual_tax.collectibles_tags import ASSUMPTION, TAGS, collectible_tag, is_collectible
from annual_tax.engine import AnnualTaxEngine
from annual_tax.federal import bracket_tax, capital_gain_tax_with_collectibles, ordinary_schedule, preferential_tax
from annual_tax.federal_taxes.collectibles import collectibles_28pct_gain
from tests.test_annual_return import annual_facts

BANDS = [(D(12400), D('0.10')), (D(50400), D('0.12')), (D(105700), D('0.22')), (D(201775), D('0.24')), (D(256225), D('0.32')), (D(640600), D('0.35')), (None, D('0.37'))]
ZERO_UP, FIFTEEN_UP = D(49450), D(545500)
RATES = (D(0), D('0.15'), D('0.20'))
CAP = D('0.28')


def hand_tax(x):
    """independent of the engine: marginal tax on the 2026 single bands above"""
    x = D(x)
    tax, lower = D(0), D(0)
    for upper, rate in BANDS:
        top = x if upper is None else min(x, upper)
        if top > lower:
            tax += (top - lower) * rate
        if upper is None or x <= upper:
            break
        lower = upper
    return tax


def tax(taxable, ancg, coll):
    return capital_gain_tax_with_collectibles(D(taxable), D(ancg), D(coll), BANDS, ZERO_UP, FIFTEEN_UP, *RATES, CAP)


class Arithmetic(unittest.TestCase):
    def test_hand_tax_table_matches_the_comment(self):
        for top, expected in ((12400, '1240'), (50400, '5800'), (105700, '17966'), (201775, '41024'), (256225, '58448'), (640600, '192979.25')):
            self.assertEqual(hand_tax(top), D(expected))

    def test_low_bracket_filer_pays_the_ordinary_rate_not_28(self):
        # T = 30,000, collectibles 10,000 (ordinary 20,000): A = max(20,000, min(201,775, 30,000)) = 30,000 -> nothing is left for the 28% step; tax = 1,240 + (30,000 - 12,400) x 0.12 = 3,352
        r = tax(30000, 0, 10000)
        self.assertEqual(r['tax'], D(3352))
        self.assertEqual(r['collectibles_at_cap_rate_amount'], D(0))

    def test_high_bracket_filer_is_capped_at_28(self):
        # T = 400,000 = ordinary 350,000 + collectibles 50,000. A = 350,000: tax(350,000) = 58,448 + 93,775 x 0.35 = 91,269.25; 28% on 50,000 = 14,000; total 105,269.25
        # (all at ordinary rates it would be 91,269.25 + 50,000 x 0.35 = 108,769.25: the cap saves 3,500 = 50,000 x (0.35 - 0.28))
        r = tax(400000, 0, 50000)
        self.assertEqual(r['tax'], D('105269.25'))
        self.assertEqual(r['regular_tax_on_all_income'], D('108769.25'))
        self.assertEqual(r['collectibles_at_cap_rate_amount'], D(50000))

    def test_the_gain_that_straddles_the_25_percent_line(self):
        # ordinary 150,000 + collectibles 100,000, T = 250,000. A = max(150,000, min(201,775, 250,000)) = 201,775: the first 51,775 of the gain is taxed at the ordinary 22/24% rates,
        # the rest (250,000 - 201,775 = 48,225) at 28% = 13,503. Total 41,024 + 13,503 = 54,527 (all ordinary would be 41,024 + 48,225 x 0.32 = 56,456)
        r = tax(250000, 0, 100000)
        self.assertEqual(r['ordinary_amount'], D(201775))
        self.assertEqual(r['tax'], D(54527))
        self.assertEqual(r['regular_tax_on_all_income'], D(56456))

    def test_with_other_long_term_gain_present(self):
        # T = 300,000 = ordinary 200,000 + other LTCG 50,000 + collectibles 50,000. A = max(300,000 - 100,000, min(201,775, 250,000)) = 201,775 -> 41,024
        # 0% part: min(50,000, max(0, 49,450 - 250,000)) = 0; 15% part: min(50,000, 545,500 - 201,775) = 50,000 -> 7,500; 28% on 300,000 - 201,775 - 50,000 = 48,225 -> 13,503. Total 62,027
        r = tax(300000, 50000, 50000)
        self.assertEqual((r['fifteen_rate_amount'], r['zero_rate_amount'], r['twenty_rate_amount']), (D(50000), D(0), D(0)))
        self.assertEqual(r['tax'], D(62027))

    def test_the_28_percent_gain_does_not_push_other_gains_into_the_20_percent_band(self):
        # 1(h)(1)(C)(ii): the 15% band is measured from (ordinary amount + 0% part), WITHOUT the 28% gain.
        # T = 700,000 = ordinary 400,000 + other LTCG 150,000 + collectibles 150,000. A = 400,000 -> 58,448 + 143,775 x 0.35 = 108,769.25
        # 15% part: min(150,000, 545,500 - 400,000) = 145,500 -> 21,825; 20% part: 4,500 -> 900; 28% on 700,000 - 400,000 - 150,000 = 150,000 -> 42,000. Total 173,494.25
        r = tax(700000, 150000, 150000)
        self.assertEqual((r['fifteen_rate_amount'], r['twenty_rate_amount']), (D(145500), D(4500)))
        self.assertEqual(r['tax'], D('173494.25'))

    def test_tax_is_never_more_than_ordinary_tax_and_never_less_than_plain_gain_tax(self):
        # properties over a grid: the cap ("shall not exceed") and the floor (a collectible is never taxed LESS than the same gain taxed as an ordinary long-term gain)
        for taxable in (20000, 60000, 130000, 260000, 500000, 900000):
            for ancg in (0, 10000, 80000):
                for coll in (0, 5000, 40000, 200000):
                    if ancg + coll > taxable:
                        continue
                    r = tax(taxable, ancg, coll)
                    self.assertLessEqual(r['tax'], hand_tax(taxable), (taxable, ancg, coll))
                    ordinary = D(taxable) - D(ancg) - D(coll)
                    plain = hand_tax(ordinary) + preferential_tax(ordinary, D(ancg) + D(coll), ZERO_UP, FIFTEEN_UP, *RATES)['tax']
                    self.assertGreaterEqual(r['tax'], min(plain, hand_tax(taxable)) - D('0.000001'), (taxable, ancg, coll))

    def test_without_a_collectibles_gain_it_equals_the_existing_stacking(self):
        for taxable in (20000, 60000, 130000, 260000, 500000, 900000):
            for ancg in (0, 10000, 80000, 300000):
                if ancg > taxable:
                    continue
                ordinary = D(taxable) - D(ancg)
                old = min(hand_tax(ordinary) + preferential_tax(ordinary, D(ancg), ZERO_UP, FIFTEEN_UP, *RATES)['tax'], hand_tax(taxable))
                self.assertEqual(tax(taxable, ancg, 0)['tax'], old, (taxable, ancg))

    def test_the_engines_own_schedule_is_the_one_used_above(self):
        engine = AnnualTaxEngine()
        self.assertEqual([(None if u is None else D(u), D(r)) for u, r in ordinary_schedule(engine.policy, 'single')], BANDS)
        self.assertEqual(bracket_tax(D(250000), BANDS), hand_tax(250000))


class Netting(unittest.TestCase):
    def test_worksheet_logic(self):
        # collectibles 20,000 less a 5,000 long-term carryover and a 3,000 net short-term loss = 12,000
        self.assertEqual(collectibles_28pct_gain(D(20000), D(5000), D(-3000), D(50000)), D(12000))
        # a collectibles loss gives no 28% gain
        self.assertEqual(collectibles_28pct_gain(D(-5000), D(0), D(0), D(50000)), D(0))
        # never more than the net long-term gain left after all netting
        self.assertEqual(collectibles_28pct_gain(D(80000), D(0), D(0), D(50000)), D(50000))
        # a net short-term GAIN does not reduce it; a short-term loss does
        self.assertEqual(collectibles_28pct_gain(D(10000), D(0), D(4000), D(9000)), D(9000))
        self.assertEqual(collectibles_28pct_gain(D(10000), D(0), D(-4000), D(9000)), D(6000))

    def test_bad_inputs_are_refused(self):
        with self.assertRaises(ValueError):
            collectibles_28pct_gain(10000, D(0), D(0), D(10))             # not a Decimal
        with self.assertRaises(ValueError):
            collectibles_28pct_gain(D(1), D(-1), D(0), D(1))


def d(x):
    return D(str(x))


class InTheAnnualReturn(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()

    def facts(self, collectible=None, gain='50000'):
        f = annual_facts(self.engine, filing_status='single')
        # ordinary taxable income 200,000 after the 16,100 standard deduction: noncapital 216,100
        f['income'] = dict(f['income'], noncapital_income='216100')
        # AGI is over the 200,000 NIIT threshold, so 'not applicable' would be refused (rightly): let the engine compute it. NII = the 50,000 gain, MAGI - 200,000 = 66,100:
        # NIIT = 3.8% x min(50,000, 66,100) = 1,900 in BOTH variants, so it moves the absolute totals by 1,900 and the difference not at all.
        f['niit'] = {'applicability': 'computed', 'magi': None, 'investment_income': '0', 'source_id': 'niit'}
        ev = {'event_id': 'e1', 'scope_id': 'E2E', 'owner_id': 'primary', 'account_id': 'A1', 'date': '2026-07-01', 'character': 'long_term', 'adjusted_gain': gain, 'source_id': 'ev'}
        if collectible is not None:
            ev['collectible'] = collectible
        f['capital_events'] = [ev]
        return f

    def bounded(self, **kw):
        return self.engine.calculate_annual_federal_v1(self.facts(**kw))

    def test_flagged_gain_is_taxed_with_the_cap_rule(self):
        # taxable income 250,000 = ordinary 200,000 + collectibles 50,000: A = 201,775 -> 41,024; 28% on 48,225 = 13,503; income tax 54,527; plus NIIT 1,900 = 56,427
        out = self.bounded(collectible=True)
        self.assertEqual(out['status'], 'provisional', out['issues'])
        self.assertEqual(d(out['bounded_federal_tax']), D(56427))
        self.assertEqual(d(out['calculation']['regular_tax']), D(54527))
        self.assertEqual(d(out['capital']['collectibles_28pct_gain']), D(50000))
        self.assertEqual(out['calculation']['collectibles']['assumption'], 'collectibles_rule_from_statute_structure')

    def test_the_same_gain_unflagged_is_an_ordinary_long_term_gain(self):
        # tax(200,000) = 17,966 + 94,225 x 0.24 = 40,598 (hand: 105,700 -> 17,966; 200,000 - 105,700 = 94,300 x 0.24 = 22,632 -> 40,598) + 50,000 x 15% = 7,500 -> 48,098
        out = self.bounded(collectible=False)
        self.assertEqual(d(out['calculation']['regular_tax']), D(48098))
        self.assertEqual(d(out['bounded_federal_tax']), D(49998))                    # + NIIT 1,900
        self.assertEqual(d(out['capital']['collectibles_28pct_gain']), D(0))
        self.assertNotIn('collectibles', out['calculation'])
        self.assertEqual(d(self.bounded()['bounded_federal_tax']), D(49998))         # the key absent = unflagged = the old behaviour

    def test_the_flag_costs_exactly_the_difference(self):
        self.assertEqual(d(self.bounded(collectible=True)['bounded_federal_tax']) - d(self.bounded(collectible=False)['bounded_federal_tax']), D(6429))

    def test_a_short_term_event_cannot_be_flagged(self):
        f = self.facts(collectible=True)
        f['capital_events'][0]['character'] = 'short_term'
        with self.assertRaises(ValueError):
            self.engine.calculate_annual_federal_v1(f)

    def test_the_flag_must_be_a_boolean(self):
        with self.assertRaises(ValueError):
            self.engine.calculate_annual_federal_v1(self.facts(collectible='yes'))

    def test_a_collectibles_loss_is_just_a_loss(self):
        out = self.bounded(collectible=True, gain='-10000')
        self.assertEqual(d(out['capital']['collectibles_28pct_gain']), D(0))

    def test_the_annual_return_total_carries_it(self):
        total = calculate_annual_return_v1(self.facts(collectible=True), self.engine)['total_tax']
        self.assertEqual(d(total), D(56427))


class Tags(unittest.TestCase):
    def test_gld_is_documented_and_the_others_are_labelled(self):
        self.assertEqual(TAGS['GLD']['evidence'], 'documented')
        self.assertTrue(is_collectible('gld'))
        for t in ('IAU', 'BAR', 'GLDM', 'SGOL', 'SLV', 'SIVR'):
            self.assertEqual(TAGS[t]['evidence'], 'product_type_only', t)
            self.assertTrue(is_collectible(t), t)
        self.assertEqual(collectible_tag('GLD')['assumption'], ASSUMPTION['code'])

    def test_other_rules_and_unknown_tickers_are_not_collectibles(self):
        for t in ('PSLV', 'DBC', 'PDBC', 'VTI', 'AAPL', ''):
            self.assertFalse(is_collectible(t), t)

    def test_levels_can_restrict_to_documented_only(self):
        self.assertTrue(is_collectible('GLD', levels=('documented',)))
        self.assertFalse(is_collectible('IAU', levels=('documented',)))

    def test_the_documented_evidence_row_exists_in_the_asset_data(self):
        facts = Path(__file__).resolve().parent.parent / 'ASSET_DATA_V2' / '06_Gold_and_commodities' / 'facts.csv'
        if not facts.exists():
            self.skipTest('asset data not provisioned in this copy')
        rows = [r for r in csv.DictReader(open(facts, encoding='utf-8-sig')) if r['product_id'] == 'GLD' and r['field'] == 'tax_status']
        self.assertTrue(rows)
        self.assertIn('grantor trust', (rows[0]['value'] or '').lower())


if __name__ == '__main__':
    unittest.main()

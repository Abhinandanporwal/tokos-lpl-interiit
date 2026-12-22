"""Person 1, Delivery B: holding-period term, distributions/reinvestment, wash sales.

SYNTHETIC cases. Expected values are worked out by hand in each docstring and never come from the
production code. A fake rule provider tests plumbing; one test uses the real supplied rule tables to
prove the cited rule IDs exist. These tests certify mechanics only, NOT tax-law eligibility: the wash
and holding-period vectors still need independent review by Person 3 (definition of done, item 5).

Common setup: owner O1, account A1, asset X. Wash-sale coverage (asserted by the test) covers
2026-01-01..2026-12-31 for O1/A1, tax-advantaged purchases checked.
"""
import copy
import json
import unittest
from decimal import Decimal
from pathlib import Path
from annual_tax.transactions import process_events
from annual_tax.lot_ledger import HOLDING_RULES
from annual_tax.wash_sales import WASH_RULES

D = Decimal
ROOT = Path(__file__).resolve().parents[1]
BASE = {'owner_id': 'O1', 'account_id': 'A1', 'asset_id': 'X'}
COVER = {'asserted_by': 'synthetic test', 'owner_ids': ['O1'], 'account_ids': ['A1'], 'complete_from': '2026-01-01',
         'complete_through': '2026-12-31', 'tax_advantaged_purchases_checked': True}
CTX = {'event_year': 2026, 'law_year': 2026, 'dollar_basis': 'nominal_usd', 'policy_id': 'synthetic', 'wash_sale_coverage': COVER}


class FakeRules:
    """Stands in for Person 2's provider: find(fact_id=...) -> rows. 2025-dated rows are treated as current (T1-26)."""
    def __init__(self, ids=HOLDING_RULES + WASH_RULES, years=None):
        self.ids, self.years = set(ids), years or {'L-B0025-V00024': '2025', 'L-B0025-V00064': '2025', 'L-B0025-V00065': '2025'}
    def find(self, **kw):
        fid = kw['fact_id']
        return [{'fact_id': fid, 'tax_year': self.years.get(fid, 'undated')}] if fid in self.ids else []


RULES = FakeRules()


def lot(lot_id, units, basis, acquired, how='purchase', **extra):
    return {**BASE, 'lot_id': lot_id, 'units': units, 'basis': basis, 'acquisition_date': acquired, 'how_acquired': how, **extra}


def sale(eid, date, units, proceeds, **extra):
    return {**BASE, 'event_id': eid, 'event_type': 'sale', 'effective_date': date, 'units': units, 'gross_proceeds': proceeds, **extra}


def buy(eid, date, lot_id, units, gross, **extra):
    return {**BASE, 'event_id': eid, 'event_type': 'purchase', 'effective_date': date, 'lot_id': lot_id, 'units': units,
            'gross_amount': gross, **extra}


def run(lots, events, ctx=None, rules=RULES):
    c = copy.deepcopy(CTX) if ctx is None else ctx
    return process_events({'lots': lots}, events, c, rules)


def rem(res):
    return {l.lot_id: (l.units, l.basis, l.holding_start) for l in res.remaining_lots}


class SplitRemovedTests(unittest.TestCase):
    def test_split_events_are_unsupported(self):
        """No supplied rule or data for split basis (ASSUMPTIONS T1-7): the event type is refused, not approximated."""
        res = run([lot('L1', '100', '1000', '2024-01-02')],
                  [{**BASE, 'event_id': 'SP1', 'event_type': 'split', 'effective_date': '2026-05-01', 'ratio_from': '1', 'ratio_to': '2'}])
        self.assertEqual((res.status, res.issues[0].code), ('unsupported', 'unsupported_event_type'))


class HoldingTermTests(unittest.TestCase):
    def term(self, acquired, sold, how='purchase', rules=RULES, ctx=None):
        res = run([lot('L1', '1', '10', acquired, how)], [sale('S1', sold, '1', '20')], ctx, rules)
        return res.realized_sales[0]['lot_allocations'][0]

    def test_anniversary_boundary(self):
        """Acquired 2025-03-05. Counting starts 2025-03-06, so one year ends 2026-03-05: short through that day, long from 03-06."""
        self.assertEqual(self.term('2025-03-05', '2026-03-05')['term'], 'short_term')
        self.assertEqual(self.term('2025-03-05', '2026-03-06')['term'], 'long_term')

    def test_leap_day_acquisition(self):
        """Acquired 2024-02-29: one year ends 2025-02-28 (short); 2025-03-01 is long."""
        self.assertEqual(self.term('2024-02-29', '2025-02-28')['term'], 'short_term')
        self.assertEqual(self.term('2024-02-29', '2025-03-01')['term'], 'long_term')

    def test_gift_inheritance_unknown_are_unsupported_not_invented(self):
        for how in ('gift', 'inheritance', 'unknown'):
            a = self.term('2020-01-01', '2026-03-01', how)
            self.assertEqual((a['term'], a['term_status']), (None, 'unsupported'), how)
            self.assertEqual(a['gain'], D('10'))      # lot facts still preserved

    def test_no_rule_provider_or_missing_rules_is_unsupported(self):
        self.assertEqual(self.term('2020-01-01', '2026-03-01', rules=None)['term_status'], 'unsupported')
        self.assertEqual(self.term('2020-01-01', '2026-03-01', rules=FakeRules(ids=()))['term_status'], 'unsupported')

    def test_older_dated_rules_are_the_law_in_force_not_provisional(self):
        """ASSUMPTIONS T1-26:  is a 2025 record and law_year is 2026: the newest supplied record applies, so the term is complete."""
        self.assertEqual(self.term('2020-01-01', '2026-03-01')['term_status'], 'complete')


class DistributionTests(unittest.TestCase):
    def dist(self, comps, reinvest=None, bucket='taxable', **extra):
        e = {**BASE, 'event_id': 'D1', 'event_type': 'distribution', 'effective_date': '2026-03-15', 'tax_bucket': bucket, 'components': comps, **extra}
        if reinvest is not None:
            e['reinvestment'] = reinvest
        return e

    def test_reinvested_dividend_income_once_and_new_lot_basis(self):
        """$80 ordinary + $20 qualified = $100, fully reinvested into 2 units: income 100 once, cash 0, new lot basis 100."""
        res = run([], [self.dist([{'character': 'ordinary_dividend', 'amount': '80'}, {'character': 'qualified_dividend', 'amount': '20'}],
                                 {'lot_id': 'R1', 'units': '2', 'amount': '100'})])
        self.assertEqual(res.status, 'processed', res.issues)
        self.assertEqual(sum(i['income_inclusion_amount'] for i in res.characterized_income), D('100'))
        self.assertEqual({i['character']: i['amount'] for i in res.characterized_income}, {'ordinary_dividend': D('80'), 'qualified_dividend': D('20')})
        cf = res.cash_flows[0]
        self.assertEqual((cf['gross_amount'], cf['cash_amount'], cf['reinvested_amount'], cf['basis_effect']), (D('100'), D('0'), D('100'), D('100')))
        self.assertEqual(rem(res)['R1'][:2], (D('2'), D('100')))
        self.assertEqual(res.remaining_lots[0].how_acquired, 'reinvested_dividends')
        self.assertEqual(res.characterized_income[0]['period'], 2026)

    def test_partial_reinvestment_leaves_cash(self):
        res = run([], [self.dist([{'character': 'ordinary_interest', 'amount': '100'}], {'lot_id': 'R1', 'units': '1', 'amount': '60'})])
        self.assertEqual((res.cash_flows[0]['cash_amount'], rem(res)['R1'][1]), (D('40'), D('60')))

    def test_cash_only_distribution_creates_no_lot(self):
        res = run([], [self.dist([{'character': 'ordinary_dividend', 'amount': '30'}])])
        self.assertEqual((res.remaining_lots, res.cash_flows[0]['cash_amount']), ([], D('30')))

    def test_tax_exempt_interest_is_a_separate_fact_not_income_here(self):
        res = run([], [self.dist([{'character': 'tax_exempt_interest', 'amount': '25'}])])
        r = res.characterized_income[0]
        self.assertEqual((r['income_inclusion_amount'], r['inclusion_status']), (None, 'separate_fact_not_income_here'))

    def test_return_of_capital_is_written_off_fail_soft(self):
        """ROC is written off (T1-6): that distribution gets an `unsupported` record, lots are untouched and the batch still runs."""
        res = run([], [self.dist([{'character': 'return_of_capital', 'amount': '25'}])])
        self.assertEqual((res.status, res.issues[0].code, res.issues[0].status), ('processed', 'character_not_modelled', 'unsupported'))
        self.assertEqual((res.characterized_income[0]['amount'], res.characterized_income[0]['inclusion_status']), (None, 'unsupported'))
        self.assertEqual((res.finality, res.remaining_lots, res.cash_flows), ('provisional', [], []))

    def test_capital_gain_distribution_is_long_term_per_supplied_rule(self):
        """L-B0443-V00012 / L-B0027-V00004: a capital gain dividend is treated as a gain on an asset held more than 1 year."""
        from annual_tax.distributions import CAP_GAIN_DIVIDEND_RULES
        e = self.dist([{'character': 'capital_gain_distribution', 'amount': '40'}, {'character': 'ordinary_dividend', 'amount': '10'}])
        res = run([], [e], rules=FakeRules(ids=HOLDING_RULES + WASH_RULES + CAP_GAIN_DIVIDEND_RULES))
        terms = {i['character']: (i['term'], i['term_status']) for i in res.characterized_income}
        self.assertEqual(terms, {'capital_gain_distribution': ('long_term', 'complete'), 'ordinary_dividend': (None, 'not_applicable')})
        res = run([], [e], rules=None)
        self.assertEqual(res.characterized_income[0]['term_status'], 'unsupported')

    def test_non_taxable_account_distribution_is_fail_soft_and_does_not_stop_the_batch(self):
        """An IRA dividend must not kill a batch that also holds a sale: the sale is computed, the IRA event is `unsupported`."""
        res = run([lot('L1', '100', '1000', '2024-01-02')],
                  [self.dist([{'character': 'ordinary_dividend', 'amount': '30'}], bucket='tax_deferred'), sale('S1', '2026-03-01', '40', '800')])
        self.assertEqual((res.status, res.issues[0].code, res.issues[0].status), ('processed', 'distribution_outside_taxable_account', 'unsupported'))
        self.assertEqual((res.realized_sales[0]['gain'], res.characterized_income[0]['inclusion_status'], res.finality), (D('400'), 'unsupported', 'provisional'))

    def test_malformed_distribution_is_still_refused_atomically(self):
        res = run([], [self.dist([{'character': 'ordinary_dividend', 'amount': '-5'}])])
        self.assertEqual((res.status, res.issues[0].code), ('invalid', 'invalid_amount'))

    def test_finality_is_provisional_when_a_term_is_unsupported(self):
        """A sale from a gift lot has a gain but its short/long term is unsupported: the batch must not say `final`."""
        res = run([lot('G', '10', '100', '2020-01-01', 'gift')], [sale('S1', '2026-03-01', '10', '300')])
        self.assertEqual((res.status, res.finality, res.realized_sales[0]['gain']), ('processed', 'provisional', D('200')))
        self.assertEqual((res.unresolved[0]['kind'], res.unresolved[0]['lot_id']), ('holding_term', 'G'))
        res = run([lot('L', '10', '100', '2020-01-01')], [sale('S1', '2026-03-01', '10', '300')])
        self.assertEqual((res.finality, res.unresolved), ('final', []))     # purchase lot, rules present: final

    def test_finality_is_provisional_when_a_capital_gain_distribution_has_no_rule_provider(self):
        e = self.dist([{'character': 'capital_gain_distribution', 'amount': '40'}])
        res = run([], [e], rules=None)
        self.assertEqual((res.finality, res.unresolved[0]['kind']), ('provisional', 'income_record'))

    def test_reinvestment_cannot_exceed_distribution_or_reuse_lot_id(self):
        res = run([], [self.dist([{'character': 'ordinary_dividend', 'amount': '30'}], {'lot_id': 'R1', 'units': '1', 'amount': '31'})])
        self.assertEqual(res.issues[0].code, 'reinvestment_exceeds_distribution')
        res = run([lot('R1', '1', '10', '2024-01-01')], [self.dist([{'character': 'ordinary_dividend', 'amount': '30'}], {'lot_id': 'R1', 'units': '1', 'amount': '30'})])
        self.assertEqual(res.issues[0].code, 'duplicate_lot_id')

    def test_result_is_json_serializable(self):
        res = run([], [self.dist([{'character': 'ordinary_dividend', 'amount': '30'}], {'lot_id': 'R1', 'units': '1', 'amount': '30'})])
        json.dumps(res.to_dict())


class WashSaleTests(unittest.TestCase):
    """Loss lot L1: 100 units, basis $1,000, acquired 2025-01-02. Sale S1 on 2026-03-10 (window 2026-02-08..2026-04-09)."""
    L1 = lot('L1', '100', '1000', '2025-01-02')

    def s1(self, proceeds='700'):
        return sale('S1', '2026-03-10', '100', proceeds)

    def test_full_replacement_disallows_loss_adds_basis_and_tacks_holding_period(self):
        """Loss 1000-700 = 300 fully disallowed. Replacement R (100u, $800) basis 800+300 = 1100, holding starts 2025-01-02.
        Selling R on 2026-06-01 for $1300: gain 200, LONG term only because of tacking (R's own date 2026-03-20 would be short)."""
        res = run([self.L1], [self.s1(), buy('P1', '2026-03-20', 'R', '100', '800'), sale('S2', '2026-06-01', '100', '1300')])
        self.assertEqual(res.status, 'processed', res.issues)
        s1, s2 = res.realized_sales
        self.assertEqual((s1['gain'], s1['disallowed_loss'], s1['adjusted_gain']), (D('-300'), D('300'), D('0')))
        self.assertEqual(s1['wash_sale_status'], 'final_adjusted')
        link = s1['lot_allocations'][0]['wash_sale_links'][0]
        self.assertEqual((link['replacement_lot_id'], link['units'], link['disallowed_loss']), ('R', D('100'), D('300')))
        self.assertEqual((s2['allocated_basis'], s2['gain']), (D('1100'), D('200')))
        self.assertEqual(s2['lot_allocations'][0]['term'], 'long_term')
        self.assertEqual(res.finality, 'final')
        self.assertEqual(res.pending_windows, [])

    def test_partial_replacement_disallows_proportionally(self):
        """Replacement only 40 of 100 units: disallowed 300 x 40/100 = 120, adjusted loss -180, R basis 400+120 = 520."""
        res = run([self.L1], [self.s1(), buy('P1', '2026-03-20', 'R', '40', '400')])
        s1 = res.realized_sales[0]
        self.assertEqual((s1['disallowed_loss'], s1['adjusted_gain']), (D('120'), D('-180')))
        self.assertEqual(rem(res)['R'][:2], (D('40'), D('520')))

    def test_replacement_lot_larger_than_matched_units_is_flagged_approximate(self):
        """Sell 40 of L1 (basis 400) for 280: loss 120. Replacement R is 100 units / $800: all 120 is disallowed, R basis 920
        (spread over the whole lot), and R's holding period is reported unsupported, with an info issue explaining why."""
        res = run([self.L1], [sale('S1', '2026-03-10', '40', '280'), buy('P1', '2026-03-20', 'R', '100', '800'), sale('S2', '2026-06-01', '160', '2000')])
        s1, s2 = res.realized_sales
        self.assertEqual((s1['gain'], s1['disallowed_loss']), (D('-120'), D('120')))
        r_alloc = [a for a in s2['lot_allocations'] if a['lot_id'] == 'R'][0]
        self.assertEqual(r_alloc['allocated_basis'], D('920'))
        self.assertEqual((r_alloc['term'], r_alloc['term_status']), (None, 'unsupported'))
        self.assertIn('wash_sale_partial_replacement_approximation', [i.code for i in res.issues])

    def test_purchase_before_sale_within_window_counts(self):
        res = run([self.L1], [buy('P0', '2026-02-20', 'R', '100', '800'), self.s1()])
        self.assertEqual(res.realized_sales[0]['disallowed_loss'], D('300'))
        self.assertEqual(rem(res)['R'][:2], (D('100'), D('1100')))

    def test_window_boundaries_30_days_inclusive(self):
        """Sale 2026-03-10: +30 days is 2026-04-09 (counts), 04-10 does not; -30 days is 02-08 (counts), 02-07 does not."""
        for date, expected in (('2026-04-09', '300'), ('2026-04-10', '0'), ('2026-02-08', '300'), ('2026-02-07', '0')):
            res = run([self.L1], [buy('P', date, 'R', '100', '800'), self.s1()])
            self.assertEqual(res.realized_sales[0]['disallowed_loss'], D(expected), date)

    def test_no_replacement_with_asserted_coverage_is_final_loss(self):
        res = run([self.L1], [self.s1()])
        s = res.realized_sales[0]
        self.assertEqual((s['wash_sale_status'], s['disallowed_loss'], s['adjusted_gain'], res.finality), ('final_no_wash', D('0'), D('-300'), 'final'))

    def test_no_coverage_assertion_assumes_events_are_complete_and_says_so(self):
        """User decision: a working engine. Without an explicit assertion the supplied events are assumed complete (T1-10)
        and the result says `assumed_complete`; an explicit assertion is `caller_asserted`."""
        ctx = copy.deepcopy(CTX); del ctx['wash_sale_coverage']
        res = run([self.L1], [self.s1()], ctx)
        s = res.realized_sales[0]
        self.assertEqual((s['wash_sale_status'], s['adjusted_gain'], res.finality, res.wash_sale_coverage_basis),
                         ('final_no_wash', D('-300'), 'final', 'assumed_complete'))
        self.assertEqual(run([self.L1], [self.s1()]).wash_sale_coverage_basis, 'caller_asserted')

    def test_incomplete_explicit_coverage_is_pending(self):
        """Workflow vector 6, reinterpreted: an explicit but incomplete coverage statement is pending, not a confirmed loss."""
        ctx = copy.deepcopy(CTX); del ctx['wash_sale_coverage']['asserted_by']
        res = run([self.L1], [self.s1()], ctx)
        s = res.realized_sales[0]
        self.assertEqual(s['wash_sale_status'], 'pending')
        self.assertIn('wash_sale_coverage_incomplete', s['wash_sale_pending_reasons'])
        self.assertEqual((res.finality, len(res.pending_windows)), ('provisional', 1))
        self.assertIn('wash_sale_pending', [i.code for i in res.issues])

    def test_window_not_fully_covered_or_tax_advantaged_unchecked_is_pending(self):
        ctx = copy.deepcopy(CTX); ctx['wash_sale_coverage']['complete_through'] = '2026-04-01'
        self.assertIn('wash_sale_window_not_fully_covered', run([self.L1], [self.s1()], ctx).realized_sales[0]['wash_sale_pending_reasons'])
        ctx = copy.deepcopy(CTX); ctx['wash_sale_coverage']['tax_advantaged_purchases_checked'] = False
        self.assertIn('wash_sale_tax_advantaged_purchases_unchecked', run([self.L1], [self.s1()], ctx).realized_sales[0]['wash_sale_pending_reasons'])
        ctx = copy.deepcopy(CTX); ctx['wash_sale_coverage']['account_ids'] = ['A9']
        self.assertIn('wash_sale_coverage_excludes_sale_owner_or_account', run([self.L1], [self.s1()], ctx).realized_sales[0]['wash_sale_pending_reasons'])

    def test_rules_unavailable_is_pending_and_no_matching(self):
        res = run([self.L1], [self.s1(), buy('P1', '2026-03-20', 'R', '100', '800')], rules=None)
        s = res.realized_sales[0]
        self.assertEqual((s['wash_sale_status'], s['disallowed_loss']), ('pending', D('0')))
        self.assertIn('wash_sale_rules_unavailable', s['wash_sale_pending_reasons'])

    def test_substantially_identical_needs_supplied_relationship_not_ticker_equality(self):
        other = {**buy('P1', '2026-03-20', 'R', '100', '800'), 'asset_id': 'Y'}
        self.assertEqual(run([self.L1], [self.s1(), other]).realized_sales[0]['disallowed_loss'], D('0'))
        ctx = copy.deepcopy(CTX); ctx['identity_groups'] = {'X': 'g1', 'Y': 'g1'}
        self.assertEqual(run([self.L1], [self.s1(), other], ctx).realized_sales[0]['disallowed_loss'], D('300'))

    def test_spouse_or_other_account_purchase_counts_when_covered(self):
        other = {**buy('P1', '2026-03-20', 'R', '100', '800'), 'owner_id': 'O2', 'account_id': 'A2'}
        self.assertEqual(run([self.L1], [self.s1(), other]).realized_sales[0]['disallowed_loss'], D('0'))     # explicit coverage excludes O2
        noc = copy.deepcopy(CTX); del noc['wash_sale_coverage']
        self.assertEqual(run([self.L1], [self.s1(), other], noc).realized_sales[0]['disallowed_loss'], D('300'))   # default: all owners in the batch
        ctx = copy.deepcopy(CTX); ctx['wash_sale_coverage'].update(owner_ids=['O1', 'O2'], account_ids=['A1', 'A2'])
        res = run([self.L1], [self.s1(), other], ctx)
        self.assertEqual(res.realized_sales[0]['disallowed_loss'], D('300'))
        self.assertEqual(rem(res)['R'][:2], (D('100'), D('1100')))

    def test_reinvested_dividend_lot_is_a_replacement_purchase(self):
        """Reinvest 5 units ($50) on 2026-03-15 matches 5 of 100 loss units: disallowed 15, new lot basis 65."""
        d = {**BASE, 'event_id': 'D1', 'event_type': 'distribution', 'effective_date': '2026-03-15', 'tax_bucket': 'taxable',
             'components': [{'character': 'ordinary_dividend', 'amount': '50'}], 'reinvestment': {'lot_id': 'RD', 'units': '5', 'amount': '50'}}
        res = run([self.L1], [self.s1(), d])
        self.assertEqual(res.realized_sales[0]['disallowed_loss'], D('15'))
        self.assertEqual(rem(res)['RD'][:2], (D('5'), D('65')))

    def test_replacement_units_are_not_used_twice(self):
        """Two $300 losses (S1 on L1, S2 on L2), one 100-unit replacement within both windows: it is matched once, to the earlier sale."""
        res = run([self.L1, lot('L2', '100', '1000', '2025-02-02')],
                  [self.s1(), sale('S2', '2026-03-12', '100', '700'), buy('P1', '2026-03-20', 'R', '100', '800')])
        s1, s2 = res.realized_sales
        self.assertEqual((s1['disallowed_loss'], s2['disallowed_loss']), (D('300'), D('0')))
        self.assertEqual((s2['adjusted_gain'], s2['wash_sale_status']), (D('-300'), 'final_no_wash'))
        self.assertEqual(rem(res)['R'][:2], (D('100'), D('1100')))

    def test_gain_sale_has_no_wash_status(self):
        res = run([self.L1], [sale('S1', '2026-03-10', '100', '1500'), buy('P1', '2026-03-20', 'R', '100', '800')])
        self.assertEqual((res.realized_sales[0]['wash_sale_status'], res.realized_sales[0]['disallowed_loss']), ('not_applicable_no_loss', D('0')))
        self.assertEqual(rem(res)['R'][:2], (D('100'), D('800')))

    def test_replacement_basis_unknown_is_pending(self):
        res = run([self.L1, lot('U', '10', None, '2026-03-01')], [self.s1()])
        s = res.realized_sales[0]
        self.assertEqual((s['wash_sale_status'], s['disallowed_loss']), ('pending', D('0')))
        self.assertIn('wash_sale_replacement_basis_unknown', s['wash_sale_pending_reasons'])
        self.assertEqual(res.finality, 'provisional')

    def test_same_lot_remainder_is_a_replacement(self):
        """Lot 100u/$1000 bought 2026-03-01; sell 50 on 03-10 for 400: basis 500, loss 100. The 50 units still held were bought
        within 30 days before the sale, so all 100 is disallowed and they take it: remainder basis 500 + 100 = 600."""
        res = run([lot('L', '100', '1000', '2026-03-01')], [sale('S1', '2026-03-10', '50', '400')])
        s = res.realized_sales[0]
        self.assertEqual((s['gain'], s['disallowed_loss'], s['adjusted_gain'], s['wash_sale_status']), (D('-100'), D('100'), D('0'), 'final_adjusted'))
        self.assertEqual(rem(res)['L'][:2], (D('50'), D('600')))

    def test_same_lot_remainder_smaller_than_loss_units(self):
        """Sell 70 for 560: basis 700, loss 140. Only 30 units remain: disallowed 140 x 30/70 = 60, adjusted loss -80, remainder basis 300+60 = 360."""
        res = run([lot('L', '100', '1000', '2026-03-01')], [sale('S1', '2026-03-10', '70', '560')])
        s = res.realized_sales[0]
        self.assertEqual((s['disallowed_loss'], s['adjusted_gain']), (D('60'), D('-80')))
        self.assertEqual(rem(res)['L'][:2], (D('30'), D('360')))

    def test_remainder_basis_is_in_place_before_a_later_sale(self):
        """After the first sale the remainder basis is 600 (above). Selling it for 1000 later: gain 400, not 500."""
        res = run([lot('L', '100', '1000', '2026-03-01')], [sale('S1', '2026-03-10', '50', '400'), sale('S2', '2026-06-01', '50', '1000')])
        self.assertEqual((res.realized_sales[1]['allocated_basis'], res.realized_sales[1]['gain']), (D('600'), D('400')))

    def test_remainder_not_counted_when_lot_older_than_30_days(self):
        res = run([lot('L', '100', '1000', '2026-01-15')], [sale('S1', '2026-03-10', '50', '400')])
        self.assertEqual((res.realized_sales[0]['disallowed_loss'], rem(res)['L'][:2]), (D('0'), (D('50'), D('500'))))

    def test_chain_loss_is_deferred_then_recognised(self):
        """L2 (bought 2026-03-05) is the replacement for S1's 300 loss (basis 1000 -> 1300, holding tacked to 2025-01-02) and is then
        sold at 700 on 03-20: its own loss is 1300-700 = 600, of which 300 is the deferred amount. Nothing is lost or counted twice."""
        res = run([self.L1, lot('L2', '100', '1000', '2026-03-05')], [self.s1(), sale('S2', '2026-03-20', '100', '700')])
        s1, s2 = res.realized_sales
        self.assertEqual((s1['disallowed_loss'], s1['adjusted_gain']), (D('300'), D('0')))
        self.assertEqual((s2['allocated_basis'], s2['gain'], s2['disallowed_loss'], s2['adjusted_gain']), (D('1300'), D('-600'), D('0'), D('-600')))
        self.assertEqual((s2['lot_allocations'][0]['term'], s2['wash_sale_status']), ('long_term', 'final_no_wash'))
        self.assertEqual(res.finality, 'final')

    def test_gift_and_inherited_lots_are_not_purchases_so_never_replacements(self):
        """Only acquisitions by purchase count (L-B0025-V00056). A gift or inheritance in the window is ignored, not blocking."""
        for how in ('gift', 'inheritance', 'unknown'):
            res = run([self.L1, lot('G', '10', '100', '2026-03-01', how)], [self.s1()])
            s = res.realized_sales[0]
            self.assertEqual((s['wash_sale_status'], s['disallowed_loss'], s['adjusted_gain']), ('final_no_wash', D('0'), D('-300')), how)

    def test_ira_replacement_disallows_loss_and_adds_basis_nowhere(self):
        """Buying 100 units in an IRA within the window (L-B0025-V00062, V00089/90): the 300 loss is disallowed and no lot's basis rises."""
        ctx = copy.deepcopy(CTX); ctx['wash_sale_coverage'].update(account_ids=['A1', 'IRA1'])
        ira = {**buy('P1', '2026-03-20', 'R', '100', '800'), 'account_id': 'IRA1', 'tax_bucket': 'tax_advantaged'}
        res = run([self.L1], [self.s1(), ira], ctx)
        s = res.realized_sales[0]
        self.assertEqual((s['disallowed_loss'], s['adjusted_gain'], s['wash_sale_status']), (D('300'), D('0'), 'final_adjusted'))
        self.assertEqual(res.remaining_lots, [])
        self.assertIn('wash_sale_loss_not_recoverable_in_tax_advantaged_account', [i.code for i in res.issues])
        self.assertEqual(s['lot_allocations'][0]['wash_sale_links'][0]['replacement_kind'], 'tax_advantaged')

    def test_pass_two_allocates_exactly_like_pass_one_and_inputs_untouched(self):
        lots, events = [copy.deepcopy(self.L1)], [self.s1(), buy('P1', '2026-03-20', 'R', '100', '800'), sale('S2', '2026-06-01', '60', '700')]
        l0, e0 = copy.deepcopy(lots), copy.deepcopy(events)
        a = run(lots, events).to_dict()
        self.assertEqual(a, run(lots, events).to_dict())
        self.assertEqual((lots, events), (l0, e0))
        s2 = a['realized_sales'][1]
        self.assertEqual(s2['allocated_basis'], str(D('1100') * D('60') / D('100')))      # 660: adjusted lot basis, pro rata

    def test_real_supplied_rule_tables_contain_every_cited_rule(self):
        """Uses the real Policy loader (repo-relative TAX_DATA_STANDARD) instead of the fake provider."""
        from annual_tax.policy import Policy
        data = ROOT / 'TAX_DATA_STANDARD'
        if not data.exists():
            self.skipTest('TAX_DATA_STANDARD not present')
        res = run([self.L1], [self.s1(), buy('P1', '2026-03-20', 'R', '100', '800')], rules=Policy(data))
        s = res.realized_sales[0]
        self.assertEqual((s['wash_sale_status'], s['disallowed_loss']), ('final_adjusted', D('300')))
        self.assertEqual(s['lot_allocations'][0]['term_status'], 'complete')       #  is a 2025 record: still the law in force (T1-26)


if __name__ == '__main__':
    unittest.main()

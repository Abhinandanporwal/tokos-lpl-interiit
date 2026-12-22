"""Boundary tests for the SEPP modification recapture tax (26 U.S.C. 72(t)(4)).

Every rate asserted here is read from `TAX_DATA_STANDARD/tables/federal_facts.csv`
through `policy.find(fact_id=...)`; no rate is written into this file as a
literal. The rule records `L-B0032-V00018/19/20` and the age records
`L-B0401-V00003/4` are text, not numbers, so what is asserted about them is
their content and that the calculation cites them.

Two gaps dominate this file, and both are pinned harder than the arithmetic:

* **The five-year period is not in the supplied data.** `L-B0032-V00020` says
  "before the date limitation" and names no span. The module applies five years
  and declares it; the tests check the declaration travels with every result
  that relied on it, and that a caller can override it.
* **The interest is not in the supplied data.** 72(t)(4)(A) imposes the
  deferred tax "plus interest for the deferral period". A recapture reported
  without interest is understated, so every positive recapture must carry
  `recapture_interest_not_computed`, a null `recapture_interest` and a null
  `total_recapture_including_interest`. A test that let any of those three
  decay into a number would let the engine publish a too-small tax that looks
  complete.
"""
from __future__ import annotations

import json
import unittest
from datetime import date, timedelta
from decimal import Decimal, getcontext

from annual_tax.engine import AnnualTaxEngine
from annual_tax.federal_taxes import early_distribution as ed
from annual_tax.federal_taxes import sepp_recapture as sr
from annual_tax.federal_taxes.sepp_recapture import (
    SeppRecaptureError, five_year_period_elapsed, sepp_recapture_tax)

IRA_RATE_FACT = 'L-B0410-V00001'            # 10%, IRS, traditional and Roth IRAs
PLAN_RATE_FACT = 'L-B0401-V00002'           # 10%, 26 U.S.C. 72(t)(1)
RECAPTURE_RULE = 'L-B0032-V00020'           # sepp_recapture_rule, 2025
ONE_TIME_SWITCH_RULE = 'L-B0032-V00019'     # sepp_one_time_switch, 2025
SEPP_METHODS_RULE = 'L-B0032-V00018'        # sepp_methods, 2025
AGE_FACTS = ('L-B0401-V00003', 'L-B0401-V00004')
# The SEPP *payment* interest rate. Never the interest on this recapture.
SEPP_PAYMENT_RATE_FACTS = ('L-B0446-V00001', 'L-B0446-V00002', 'L-B0446-V00003')
# The section 6621 underpayment rates. Not tied to 72(t)(4) by any record.
UNDERPAYMENT_FACTS = ('L-B0278-V00001', 'L-B0278-V00002',
                      'L-B0278-V00003', 'L-B0278-V00004')

PAYMENTS = [Decimal('10000.00'), Decimal('10000.00'), Decimal('10000.00')]


class SeppBase(unittest.TestCase):
    """Shared engine, policy and record builders."""

    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()
        cls.policy = cls.engine.policy
        cls.rates = {fid: cls.rate(fid) for fid in (IRA_RATE_FACT, PLAN_RATE_FACT)}

    @classmethod
    def rate(cls, fact_id):
        """The rate exactly as the supplied table states it, as a Decimal."""
        rows = cls.policy.find(fact_id=fact_id)
        assert len(rows) == 1, fact_id
        row = rows[0]
        assert row['unit_std'] == 'fraction' and not row['unit_flag'], fact_id
        return Decimal(row['value_std'])

    @staticmethod
    def record(**overrides):
        """A series that recaptures: modified under 59 1/2, inside five years."""
        base = {'series_id': 'S1', 'plan_kind': 'ira', 'modification_reason': 'other',
                'sheltered_payments': list(PAYMENTS),
                'reached_age_59_and_a_half': False,
                'five_year_period_elapsed': False}
        base.update(overrides)
        return base

    def one(self, *, tax_year=2026, **overrides):
        """Run one series through the calculator, in the modification year."""
        record = self.record(**overrides)
        when = record.get('modification_date')
        if isinstance(when, date):
            tax_year = when.year
        elif isinstance(when, str):
            # A malformed date is the module's error to raise, not the helper's.
            try:
                tax_year = date.fromisoformat(when).year
            except ValueError:
                pass
        return sepp_recapture_tax(self.policy, record, tax_year=tax_year)

    def facts(self, series=None, **overrides):
        payload = {'schema_version': 'sepp_recapture_facts_v1', 'tax_year': 2026,
                   'return_scope_id': 'scope:test',
                   'series': self.record() if series is None else series}
        payload.update(overrides)
        return payload

    def through_engine(self, series=None, **overrides):
        return self.engine.calculate_sepp_recapture_tax_v1(self.facts(series, **overrides))

    # -- shared assertions ------------------------------------------------
    def assertNoAmounts(self, out):
        """A refusal leaves nothing a reader could copy as an answer."""
        for key in sr.AMOUNT_FIELDS:
            self.assertIsNone(out[key], key)
        self.assertIsNone(out['rate_fact_id'])
        self.assertEqual(out['trace'], [])


class SuppliedFactTests(SeppBase):
    """The supplied records say what the module claims they say."""

    def test_rate_rows_are_the_shared_seventy_two_t_rates(self):
        """The recapture charges the same rate the sheltered tax would have.

        The rate is taken through `early_distribution`'s own mapping, so a
        table edit that moved the additional tax would move the recapture with
        it rather than leaving the two silently disagreeing.
        """
        self.assertEqual(self.rates[IRA_RATE_FACT], Decimal('0.1'))
        self.assertEqual(self.rates[PLAN_RATE_FACT], Decimal('0.1'))
        self.assertIs(sr.KIND_RATE_FACTS, ed.KIND_RATE_FACTS)
        self.assertIs(sr.reached_age_59_and_a_half, ed.reached_age_59_and_a_half)
        self.assertEqual(sr.AGE_FACTS, AGE_FACTS)
        for plan_kind, fact in (('ira', IRA_RATE_FACT), ('roth_ira', IRA_RATE_FACT),
                                ('qualified_plan', PLAN_RATE_FACT)):
            with self.subTest(plan_kind=plan_kind):
                kind = sr.PLAN_KIND_DISTRIBUTION_KIND[plan_kind]
                self.assertEqual(ed.KIND_RATE_FACTS[kind], fact)
                self.assertEqual(self.one(plan_kind=plan_kind)['rate_fact_id'], fact)

    def test_the_recapture_rule_row_carries_the_carve_outs_in_its_condition(self):
        """The death and disability carve-outs are sourced, not invented here.

        The row's `value_std`-side text is truncated to the lead-in, so if the
        substance ever moved out of `condition` the module would be resting on
        nothing, and these tests would be the place that noticed.
        """
        rows = self.policy.find(fact_id=RECAPTURE_RULE)
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row['param'], 'sepp_recapture_rule')
        self.assertEqual(row['unit_std'], 'text')
        self.assertEqual(row['verification'], 'loop_verified:GOV')
        self.assertIn('You may have to pay a recapture tax if you modify', row['value_raw'])
        condition = row['condition']
        for phrase in ('death', 'disability', 'date limitation', 'recapture tax'):
            self.assertIn(phrase, condition, phrase)

    def test_the_one_time_switch_row_states_the_exemption_and_its_condition(self):
        """`L-B0032-V00019` is the whole authority for the RMD-switch carve-out."""
        rows = self.policy.find(fact_id=ONE_TIME_SWITCH_RULE)
        self.assertEqual(len(rows), 1)
        self.assertIn('one-time switch to the required minimum distribution method',
                      rows[0]['value_raw'])
        self.assertIn('without incurring the recapture tax', rows[0]['value_raw'])
        self.assertIn('must follow RMD method afterwards', rows[0]['condition'])

    def test_no_supplied_record_states_the_length_of_the_period(self):
        """The five-year span is absent from every supplied table.

        This is the premise of ASSUMPTIONS SEPP-1. If a record ever appears
        that states the span, this test fails and the assumption should be
        replaced by a citation.
        """
        wanted = ('five year', 'five-year', '5-year', '5 year', '60 month', 'sixty month')
        for row in self.policy.rows:
            if 'sepp' not in row.get('param', '').lower():
                continue
            haystack = ' '.join(str(row.get(key, '')).lower()
                                for key in ('value_raw', 'condition', 'notes'))
            for phrase in wanted:
                self.assertNotIn(phrase, haystack, row['fact_id'])

    def test_the_sepp_payment_interest_rate_is_not_the_recapture_interest(self):
        """`L-B0446-*` is the rate used to COMPUTE the payments, and is unused here.

        Conflating it with the deferral interest would produce a confident
        number from a rule about something else entirely. The module never
        reads those rows, so they can never reach a result.
        """
        row = self.policy.find(fact_id='L-B0446-V00001')[0]
        self.assertIn('fixed amortization method or the fixed annuitization method',
                      row['value_raw'])
        charged = self.one()
        cited = {entry['fact_id'] for entry in charged['trace']}
        for fact_id in SEPP_PAYMENT_RATE_FACTS + UNDERPAYMENT_FACTS:
            self.assertNotIn(fact_id, cited, fact_id)
        self.assertNotIn(fact_id, sr.RULE_FACTS)

    def test_the_rule_rows_are_2025_and_reported_as_carried_forward(self):
        """2025 rule text used for 2026 law is flagged, never passed off as 2026.

        `policy_fallback_facts` is the only signal that the authority predates
        the law year being computed.
        """
        for fact_id in (RECAPTURE_RULE, ONE_TIME_SWITCH_RULE, SEPP_METHODS_RULE):
            self.assertEqual(self.policy.find(fact_id=fact_id)[0]['tax_year'], '2025')
        out = self.one()
        reported = {entry['fact_id']: entry for entry in out['policy_fallback_facts']}
        self.assertEqual(set(reported), set(sr.RULE_FACTS))
        for entry in reported.values():
            self.assertEqual(entry['source_year'], 2025)
            self.assertEqual(entry['law_year'], 2026)
            self.assertEqual(entry['status'], 'prior_value_not_verified_for_target_year')


class FiveYearBoundaryTests(SeppBase):
    """The five-year leg, to the day, under the module's declared convention."""

    # First payment -> the day the five-year period closes: the fifth
    # anniversary, clamped where that month is shorter (ASSUMPTIONS SEPP-1).
    CLOSE_DATES = {
        '2019-01-01': '2024-01-01',
        '2021-06-15': '2026-06-15',
        '2020-02-29': '2025-02-28',   # leap-day start; February 2025 is short
        '2016-02-29': '2021-02-28',   # same, a cycle earlier
        '2020-12-31': '2025-12-31',   # crosses no month boundary; no clamp
        '2021-03-31': '2026-03-31',   # a 31-day anniversary month; no clamp
    }

    def test_helper_flips_on_exactly_the_fifth_anniversary(self):
        """False the day before, True on the day and after.

        One day either side of this line is the difference between a 10% charge
        on every sheltered payment and nothing at all.
        """
        for first, close in self.CLOSE_DATES.items():
            start, on = date.fromisoformat(first), date.fromisoformat(close)
            with self.subTest(first=first, close=close):
                self.assertFalse(five_year_period_elapsed(start, on - timedelta(days=1)))
                self.assertTrue(five_year_period_elapsed(start, on))
                self.assertTrue(five_year_period_elapsed(start, on + timedelta(days=1)))

    def test_calculator_agrees_with_the_helper_on_every_boundary(self):
        """The same three days routed through the full calculation.

        The age leg is stated True throughout, so only the five-year leg moves
        and the recapture appears or vanishes for exactly one reason.
        """
        rate = self.rates[IRA_RATE_FACT]
        for first, close in self.CLOSE_DATES.items():
            on = date.fromisoformat(close)
            for offset, elapsed in ((-1, False), (0, True), (1, True)):
                when = on + timedelta(days=offset)
                with self.subTest(first=first, modification=when.isoformat()):
                    out = self.one(five_year_period_elapsed=None,
                                   reached_age_59_and_a_half=True,
                                   first_payment_date=first,
                                   modification_date=when.isoformat())
                    self.assertEqual(out['five_year_basis'],
                                     'derived_from_first_payment_date')
                    if elapsed:
                        self.assertEqual(out['status'], 'complete')
                        self.assertEqual(out['recapture_tax'], sr.ZERO)
                    else:
                        self.assertEqual(out['status'], 'provisional')
                        self.assertEqual(out['recapture_tax'], Decimal('30000.00') * rate)

    def test_a_modification_the_day_before_five_years_still_recaptures_past_59_and_a_half(self):
        """Age alone does not save the series; the statute needs both legs.

        This is the leg a reader is most likely to drop, because the ordinary
        72(t) additional tax stops at 59 1/2 and this one does not.
        """
        out = self.one(five_year_period_elapsed=False, reached_age_59_and_a_half=True)
        self.assertEqual(out['status'], 'provisional')
        self.assertGreater(out['recapture_tax'], sr.ZERO)
        self.assertIn('recapture_interest_not_computed', out['issues'])

    def test_a_caller_stated_period_overrides_the_derived_one(self):
        """A stated leg wins over dates that would derive the opposite.

        The span is an assumption, so a caller who reads the statute
        differently must be able to supply the answer instead of the inputs.
        """
        out = self.one(five_year_period_elapsed=True, reached_age_59_and_a_half=True,
                       first_payment_date='2026-01-01', modification_date='2026-02-01')
        self.assertEqual(out['five_year_basis'], 'caller_stated')
        self.assertEqual(out['status'], 'complete')
        self.assertEqual(out['recapture_tax'], sr.ZERO)

    def test_the_unsourced_span_is_declared_only_when_it_was_relied_on(self):
        """The SEPP-1 assumption rides with every derived result, and no other.

        Attaching it to a caller-stated leg would cry wolf; omitting it from a
        derived one would hide the single unsourced number in the module.
        """
        derived = self.one(five_year_period_elapsed=None, reached_age_59_and_a_half=False,
                           first_payment_date='2024-01-01', modification_date='2026-01-01')
        codes = [a['code'] for a in derived['assumptions']]
        self.assertIn('five_year_period_length_not_in_supplied_data', codes)
        stated = self.one()
        self.assertNotIn('five_year_period_length_not_in_supplied_data',
                         [a['code'] for a in stated['assumptions']])


class AgeBoundaryTests(SeppBase):
    """59 1/2 to the day, through the sibling module's shared convention."""

    HALF_DATES = {
        '1964-02-29': '2023-08-29',   # leap-day birth; August is long enough
        '1964-08-31': '2024-02-29',   # half-date lands in a leap February
        '1965-08-31': '2025-02-28',   # same, non-leap: clamps to the 28th
        '1966-07-01': '2026-01-01',   # month 13 wraps into the next year
    }

    def test_calculator_agrees_with_the_shared_helper_on_every_boundary(self):
        """Three days around 59 1/2, with the five-year leg stated satisfied.

        Only the age leg moves, so the recapture appearing or vanishing can
        only be the age test doing it.
        """
        rate = self.rates[IRA_RATE_FACT]
        for birth, half in self.HALF_DATES.items():
            on = date.fromisoformat(half)
            for offset, reached in ((-1, False), (0, True), (1, True)):
                when = on + timedelta(days=offset)
                with self.subTest(birth=birth, modification=when.isoformat()):
                    out = self.one(reached_age_59_and_a_half=None,
                                   five_year_period_elapsed=True, birth_date=birth,
                                   modification_date=when.isoformat())
                    self.assertEqual(out['age_basis'], 'derived_from_birth_date')
                    if reached:
                        self.assertEqual(out['status'], 'complete')
                        self.assertEqual(out['recapture_tax'], sr.ZERO)
                    else:
                        self.assertEqual(out['status'], 'provisional')
                        self.assertEqual(out['recapture_tax'], Decimal('30000.00') * rate)

    def test_age_basis_distinguishes_a_stated_age_from_a_derived_one(self):
        """A caller-stated age is an assertion nobody checked, and says so."""
        self.assertEqual(self.one(reached_age_59_and_a_half=True)['age_basis'],
                         'caller_stated')
        derived = self.one(reached_age_59_and_a_half=None, five_year_period_elapsed=True,
                           birth_date='1964-02-29', modification_date='2023-08-29')
        self.assertEqual(derived['age_basis'], 'derived_from_birth_date')

    def test_the_two_legs_are_independent(self):
        """The whole 2x2: no recapture only when both legs are satisfied.

        Reading the statute as "either leg saves the series" would erase a real
        recapture in two of these four cells.
        """
        cases = {(True, True): ('complete', True), (True, False): ('provisional', False),
                 (False, True): ('provisional', False), (False, False): ('provisional', False)}
        for (elapsed, reached), (status, free) in cases.items():
            with self.subTest(five_year=elapsed, age=reached):
                out = self.one(five_year_period_elapsed=elapsed,
                               reached_age_59_and_a_half=reached)
                self.assertEqual(out['status'], status)
                if free:
                    self.assertEqual(out['recapture_tax'], sr.ZERO)
                else:
                    self.assertEqual(out['recapture_tax'],
                                     Decimal('30000.00') * self.rates[IRA_RATE_FACT])


class CarveOutTests(SeppBase):
    """Death, disability and the one-time RMD switch, each from its own record."""

    def test_death_and_disability_produce_no_recapture(self):
        """`L-B0032-V00020`'s condition excepts them by name.

        Worst case: the dates would otherwise recapture, and they do not.
        """
        for reason in ('death', 'disability'):
            with self.subTest(reason=reason):
                out = self.one(modification_reason=reason,
                               five_year_period_elapsed=False,
                               reached_age_59_and_a_half=False)
                self.assertEqual(out['status'], 'provisional')
                self.assertEqual(out['recapture_tax'], sr.ZERO)
                self.assertEqual(out['recapture_interest'], sr.ZERO)
                self.assertEqual(out['total_recapture_including_interest'], sr.ZERO)
                self.assertIn('asserted_by_caller_not_verified',
                              ' '.join(out['issues']))

    def test_the_one_time_switch_to_the_rmd_method_produces_no_recapture(self):
        """`L-B0032-V00019` states it outright, and the condition it carries.

        The record requires the RMD method to be followed afterwards, which the
        engine cannot see, so the result is provisional and says why.
        """
        out = self.one(modification_reason='one_time_switch_to_rmd_method',
                       five_year_period_elapsed=False, reached_age_59_and_a_half=False)
        self.assertEqual(out['status'], 'provisional')
        self.assertEqual(out['recapture_tax'], sr.ZERO)
        self.assertEqual(out['issues'], [
            'one_time_switch_to_rmd_method_asserted_by_caller_rmd_method_afterwards_not_verified'])
        self.assertIn('modification_reason_asserted_not_verified',
                      [a['code'] for a in out['assumptions']])
        self.assertIn(ONE_TIME_SWITCH_RULE, [e['fact_id'] for e in out['trace']])

    def test_a_carve_out_needs_neither_dates_nor_payments(self):
        """An excepted modification is resolved without the date test at all.

        Demanding a birth date to conclude "no recapture because the taxpayer
        died" would block a resolved answer behind an irrelevant fact.
        """
        out = self.one(modification_reason='death', sheltered_payments=None,
                       five_year_period_elapsed=None, reached_age_59_and_a_half=None)
        self.assertEqual(out['status'], 'provisional')
        self.assertEqual(out['recapture_tax'], sr.ZERO)
        self.assertIsNone(out['five_year_basis'])
        self.assertIsNone(out['age_basis'])

    def test_a_complete_date_test_outranks_nothing_and_stays_complete(self):
        """Past both legs with reason `other`, the result is `complete`.

        This is the only status stronger than provisional the module returns:
        the date test is the one question the supplied records plus SEPP-1
        fully answer.
        """
        out = self.one(five_year_period_elapsed=True, reached_age_59_and_a_half=True)
        self.assertEqual(out['status'], 'complete')
        self.assertEqual(out['issues'], [
            'no_recapture_modification_after_both_five_year_period_and_age_59_and_a_half'])
        self.assertEqual(out['total_recapture_including_interest'], sr.ZERO)


class InterestGapTests(SeppBase):
    """The statute's "plus interest" is never silently dropped."""

    def test_every_positive_recapture_reports_the_interest_as_missing(self):
        """Three signals at once: the issue, a null interest and a null total.

        A recapture reported without interest is understated. Any one of these
        three decaying into a number would let the engine publish a too-small
        liability that looks finished.
        """
        cases = [{'five_year_period_elapsed': False, 'reached_age_59_and_a_half': False},
                 {'five_year_period_elapsed': False, 'reached_age_59_and_a_half': True},
                 {'five_year_period_elapsed': True, 'reached_age_59_and_a_half': False},
                 {'plan_kind': 'qualified_plan'}, {'plan_kind': 'roth_ira'},
                 {'sheltered_payments': None,
                  'sheltered_payments_total': Decimal('30000.00')}]
        for overrides in cases:
            with self.subTest(overrides=overrides):
                out = self.one(**overrides)
                self.assertEqual(out['status'], 'provisional')
                self.assertGreater(out['recapture_tax'], sr.ZERO)
                self.assertIsNone(out['recapture_interest'])
                self.assertIsNone(out['total_recapture_including_interest'])
                self.assertIn('recapture_interest_not_computed', out['issues'])
                self.assertIn('total_recapture_incomplete_without_interest', out['issues'])
                codes = [a['code'] for a in out['assumptions']]
                self.assertIn('recapture_interest_not_in_supplied_data', codes)

    def test_the_interest_assumption_names_the_rows_it_refused_to_use(self):
        """The near misses are named so nobody reaches for them later.

        The 2026 section 6621 rates exist; what is missing is any record tying
        them to 72(t)(4), any rate for the earlier years the deferral period
        covers, and any compounding convention. Three gaps, not one.
        """
        out = self.one()
        message = next(a['message'] for a in out['assumptions']
                       if a['code'] == 'recapture_interest_not_in_supplied_data')
        for phrase in ('6621', 'L-B0278', 'L-B0446', 'compounding', 'deferral period'):
            self.assertIn(phrase, message, phrase)

    def test_a_zero_recapture_has_a_real_zero_interest_and_a_real_total(self):
        """No recapture means no interest, and the total is a number, not a gap.

        Nulling the total of a series that owes nothing would make a settled
        answer look like a missing one.
        """
        out = self.one(five_year_period_elapsed=True, reached_age_59_and_a_half=True)
        self.assertEqual(out['recapture_interest'], sr.ZERO)
        self.assertEqual(out['total_recapture_including_interest'], sr.ZERO)
        self.assertNotIn('recapture_interest_not_computed', out['issues'])
        self.assertNotIn('recapture_interest_not_in_supplied_data',
                         [a['code'] for a in out['assumptions']])

    def test_the_scope_says_the_interest_is_outside_the_number(self):
        """The result's own prose must not read as a whole liability."""
        out = self.one()
        self.assertIn('interest for the deferral period', out['scope'])
        self.assertIn('72(t)(4)', out['scope'])


class RateAndArithmeticTests(SeppBase):
    """Rate x sheltered payments, exact or refused."""

    def test_worked_vectors_are_exact_to_the_last_decimal_place(self):
        """Hand-computed vectors across both rate facts and both input routes."""
        vectors = [
            # 1. three 10,000 payments, IRA 10%:        30000.00 x 0.1 = 3000.000
            ('ira', {'sheltered_payments': list(PAYMENTS)}, IRA_RATE_FACT, '3000.000'),
            # 2. stated total, qualified plan 10%:      87654.32 x 0.1 = 8765.432
            ('qualified_plan', {'sheltered_payments': None,
                                'sheltered_payments_total': Decimal('87654.32')},
             PLAN_RATE_FACT, '8765.432'),
            # 3. uneven payments, Roth 10%: 1234.56+2345.67+3456.78 = 7037.01
            #                                            7037.01 x 0.1 = 703.701
            ('roth_ira', {'sheltered_payments': [Decimal('1234.56'), Decimal('2345.67'),
                                                 Decimal('3456.78')]},
             IRA_RATE_FACT, '703.701'),
            # 4. a sub-cent total, IRA 10%:                 0.07 x 0.1 = 0.007
            ('ira', {'sheltered_payments': [Decimal('0.07')]}, IRA_RATE_FACT, '0.007'),
        ]
        for plan_kind, extra, fact, expected in vectors:
            with self.subTest(plan_kind=plan_kind, expected=expected):
                out = self.one(plan_kind=plan_kind, **extra)
                self.assertEqual(out['rate_fact_id'], fact)
                self.assertEqual(out['rate'], self.rates[fact])
                self.assertEqual(str(out['recapture_tax']), expected)
                self.assertEqual(out['recapture_tax'],
                                 out['sheltered_payments_total'] * self.rates[fact])

    def test_amounts_are_decimal_and_never_float(self):
        """Money leaves the calculator as Decimal, and bools do not pass as money."""
        out = self.one()
        for key in ('sheltered_payments_total', 'rate', 'recapture_tax'):
            self.assertIsInstance(out[key], Decimal, key)
            self.assertNotIsInstance(out[key], float, key)

    def test_a_zero_sheltered_total_is_a_resolved_zero_not_a_missing_fact(self):
        """Zero sheltered payments is established information: a zero recapture.

        It is still a modification that recaptures, so the interest gap stays:
        zero tax plus unknown interest is not a complete answer by accident.
        """
        out = self.one(sheltered_payments=[Decimal('0'), Decimal('0')])
        self.assertEqual(out['status'], 'provisional')
        self.assertEqual(out['recapture_tax'], sr.ZERO)
        self.assertEqual(out['sheltered_payments_total'], sr.ZERO)
        self.assertNotIn('sheltered_payments_missing', out['issues'])

    def test_an_empty_payment_list_totals_zero_rather_than_blocking(self):
        """`[]` is an answer -- no sheltered payments -- not a missing field."""
        out = self.one(sheltered_payments=[])
        self.assertEqual(out['sheltered_payments_total'], sr.ZERO)
        self.assertEqual(out['recapture_tax'], sr.ZERO)

    def test_many_decimal_places_survive_intact(self):
        """Unrounded ledger figures are multiplied, not truncated to cents."""
        # 1234.56789012345678 x 0.1 = 123.456789012345678
        out = self.one(sheltered_payments=[Decimal('1234.56789012345678')])
        self.assertEqual(str(out['recapture_tax']), '123.456789012345678')

    def test_a_payment_list_is_summed_under_the_module_context_not_the_caller_s(self):
        """A total wider than the default 28 digits is exact, whatever the caller set.

        This is the sibling module's bug, reproduced on purpose: each part can
        be exact while the sum is quietly rounded under the ambient context.
        # 12345678901234567890123456789.01 x 2 = 24691357802469135780246913578.02
        #                                 x 0.1 = 2469135780246913578024691357.802
        """
        wide = Decimal('12345678901234567890123456789.01')
        expected = '2469135780246913578024691357.802'
        out = self.one(sheltered_payments=[wide, wide])
        self.assertEqual(str(out['sheltered_payments_total']),
                         '24691357802469135780246913578.02')
        self.assertEqual(str(out['recapture_tax']), expected)
        previous = getcontext().prec
        try:
            for precision in (6, 15, 28):
                getcontext().prec = precision
                with self.subTest(prec=precision):
                    again = self.one(sheltered_payments=[wide, wide])
                    self.assertEqual(str(again['recapture_tax']), expected)
        finally:
            getcontext().prec = previous

    def test_a_total_too_wide_for_exact_arithmetic_is_refused_not_rounded(self):
        """Both the sum and the product raise rather than round, with distinct text.

        A silently rounded recapture is indistinguishable from a correct one in
        the output, which is the failure mode worth paying a refusal for.
        """
        with self.assertRaises(SeppRecaptureError) as summing:
            self.one(sheltered_payments=[Decimal('1' * 41)])
        self.assertIn('sheltered payment total', str(summing.exception))
        self.assertIn('exact arithmetic', str(summing.exception))
        with self.assertRaises(SeppRecaptureError) as charging:
            self.one(sheltered_payments=None,
                     sheltered_payments_total=Decimal('1' * 41))
        self.assertIn('recaptured tax', str(charging.exception))
        # Exactly at the limit the answer is produced, not refused: the refusal
        # is for what cannot be exact, not for anything merely large.
        at_limit = self.one(sheltered_payments=None,
                            sheltered_payments_total=Decimal('1' * 40))
        self.assertEqual(str(at_limit['recapture_tax']), '1' * 39 + '.1')


class RefusalTests(SeppBase):
    """Every gap is named, and every named gap clears every amount."""

    def test_each_missing_fact_names_its_own_issue_and_its_own_field(self):
        """One missing fact at a time, each with its documented code and field.

        Downstream callers route on these codes; a swallowed one turns a
        request for input into a silent zero.
        """
        cases = [
            ({'modification_reason': None}, 'modification_reason_unknown',
             'modification_reason'),
            ({'five_year_period_elapsed': None}, 'five_year_period_status_unknown',
             'first_payment_date'),
            ({'reached_age_59_and_a_half': None}, 'age_at_modification_unknown',
             'birth_date'),
            ({'sheltered_payments': None}, 'sheltered_payments_missing',
             'sheltered_payments'),
            ({'sheltered_payments': [Decimal('1'), None]}, 'sheltered_payments_missing',
             'sheltered_payments'),
        ]
        for overrides, issue, field in cases:
            with self.subTest(issue=issue):
                out = self.one(**overrides)
                self.assertEqual(out['status'], 'needs_input')
                self.assertIn(issue, out['issues'])
                self.assertIn(field, out['needs_input_fields'])
                self.assertNoAmounts(out)

    def test_a_refusal_clears_an_already_computed_total(self):
        """Known payments do not survive a refusal on another field.

        A result carrying a real total next to a null tax invites a reader to
        apply 10% by hand and call it the answer.
        """
        out = self.one(reached_age_59_and_a_half=None)
        self.assertEqual(out['status'], 'needs_input')
        self.assertIsNone(out['sheltered_payments_total'])
        self.assertNoAmounts(out)

    def test_both_date_legs_missing_are_reported_together(self):
        """A caller fixing one gap at a time should not need two round trips."""
        out = self.one(five_year_period_elapsed=None, reached_age_59_and_a_half=None)
        self.assertEqual(out['status'], 'needs_input')
        self.assertIn('five_year_period_status_unknown', out['issues'])
        self.assertIn('age_at_modification_unknown', out['issues'])

    def test_a_partial_date_pair_is_unknown_not_a_closed_period(self):
        """A first payment date without a modification date proves nothing.

        Reading an absent date as "the period closed" erases a real recapture;
        reading it as "it did not" invents one. Both are refused.
        """
        for extra in ({'first_payment_date': '2019-01-01'}, {}):
            with self.subTest(extra=extra):
                out = self.one(five_year_period_elapsed=None,
                               reached_age_59_and_a_half=True, **extra)
                self.assertEqual(out['status'], 'needs_input')
                self.assertIsNone(out['five_year_basis'])
                self.assertIn('five_year_period_status_unknown', out['issues'])

    def test_a_non_qualified_annuity_is_refused_not_charged(self):
        """26 U.S.C. 72(q) is absent, so neither the tax nor its recapture reaches it.

        Charging 10% under the IRA or qualified-plan rule would be an invented
        liability wearing a citation that does not cover the contract.
        """
        out = self.one(plan_kind='nonqualified_annuity')
        self.assertEqual(out['status'], 'unsupported')
        self.assertEqual(out['issues'], ['annuity_sepp_recapture_rule_unavailable'])
        self.assertNoAmounts(out)

    def test_a_simple_ira_series_is_refused_because_the_rate_varies_per_payment(self):
        """72(t)(6)(A) puts 25% on payments inside the two-year period.

        A series spans years, so one blended rate would be a guess in one
        direction or the other, by a factor of 2.5 on the affected payments.
        """
        out = self.one(plan_kind='simple_ira')
        self.assertEqual(out['status'], 'unsupported')
        self.assertEqual(out['issues'],
                         ['simple_ira_two_year_rate_not_resolvable_per_payment'])
        self.assertNoAmounts(out)

    def test_an_unknown_plan_kind_is_refused_not_mapped_to_a_default(self):
        """An unrecognised plan kind never falls through to the IRA rate."""
        for plan_kind in (None, '', 'pension', 'IRA', '403b', 7):
            with self.subTest(plan_kind=repr(plan_kind)):
                out = self.one(plan_kind=plan_kind)
                self.assertEqual(out['status'], 'unsupported')
                self.assertEqual(out['issues'], ['plan_kind_unsupported'])
                self.assertNoAmounts(out)

    def test_a_refused_series_carries_no_invented_evidence(self):
        """A trace on a result that produced no amount would suggest a rule ran."""
        for overrides in ({'plan_kind': 'nonqualified_annuity'},
                          {'modification_reason': None},
                          {'sheltered_payments': None},
                          {'reached_age_59_and_a_half': None}):
            with self.subTest(overrides=overrides):
                out = self.one(**overrides)
                self.assertEqual(out['trace'], [])
                self.assertIsNone(out['rate_fact_id'])

    def test_payments_are_not_required_when_no_recapture_arises(self):
        """Past both legs, unknown payments do not block a settled zero.

        The amount of the sheltered payments cannot change an answer of zero,
        so demanding them would turn a resolved series into a question.
        """
        out = self.one(five_year_period_elapsed=True, reached_age_59_and_a_half=True,
                       sheltered_payments=None)
        self.assertEqual(out['status'], 'complete')
        self.assertEqual(out['recapture_tax'], sr.ZERO)
        self.assertIsNone(out['sheltered_payments_total'])


class InputRejectionTests(SeppBase):
    """Structurally invalid input raises; it is not merely incomplete."""

    def assertRejects(self, **overrides):
        with self.assertRaises(SeppRecaptureError):
            self.one(**overrides)

    def test_money_must_be_an_exact_nonnegative_finite_decimal(self):
        """Floats, negatives, NaN, Infinity, ints, strings and bools are rejected.

        A float imports binary rounding error into a tax; a negative payment is
        a refund this provision cannot produce; NaN would poison the total.
        """
        bad = (30000.0, 0.1, Decimal('-0.01'), Decimal('NaN'), Decimal('sNaN'),
               Decimal('Infinity'), Decimal('-Infinity'), 30000, '30000.00', True)
        for value in bad:
            with self.subTest(total=repr(value)):
                self.assertRejects(sheltered_payments=None,
                                   sheltered_payments_total=value)
            with self.subTest(entry=repr(value)):
                self.assertRejects(sheltered_payments=[Decimal('1'), value])

    def test_supplying_both_a_list_and_a_total_is_rejected(self):
        """Two figures for one quantity is a disagreement, not extra information.

        Preferring either one would let argument order decide a tax.
        """
        self.assertRejects(sheltered_payments=list(PAYMENTS),
                           sheltered_payments_total=Decimal('30000.00'))
        self.assertRejects(sheltered_payments=[], sheltered_payments_total=Decimal('0'))

    def test_a_non_list_payment_collection_is_rejected(self):
        for value in ('30000', 5, {'2021': '10000'}, Decimal('1')):
            with self.subTest(value=repr(value)):
                self.assertRejects(sheltered_payments=value)

    def test_flags_must_be_real_booleans(self):
        """Truthy stand-ins would flip a leg of the date test by accident."""
        for field in ('reached_age_59_and_a_half', 'five_year_period_elapsed'):
            for value in ('yes', 'false', 0, 1, '', [], Decimal(1)):
                with self.subTest(field=field, value=repr(value)):
                    self.assertRejects(**{field: value})

    def test_dates_must_be_iso(self):
        bad_dates = ('2019-13-01', '2019-02-30', '03/31/2019', '2019-02-28T00:00',
                     'yesterday', '', '2026-1-1', 2019)
        for value in bad_dates:
            with self.subTest(first_payment_date=repr(value)):
                self.assertRejects(first_payment_date=value)
            with self.subTest(birth_date=repr(value)):
                self.assertRejects(birth_date=value)
            with self.subTest(modification_date=repr(value)):
                self.assertRejects(modification_date=value)

    def test_dates_that_contradict_each_other_are_structural_errors(self):
        """A modification before the first payment, or before birth, cannot be fixed.

        More facts will not resolve it; the fields disagree about what the
        record is.
        """
        self.assertRejects(five_year_period_elapsed=None,
                           first_payment_date='2026-06-01',
                           modification_date='2026-05-31')
        self.assertRejects(reached_age_59_and_a_half=None, birth_date='2026-06-01',
                           modification_date='2026-05-31')

    def test_a_modification_outside_the_tax_year_is_rejected(self):
        """The recapture increases the tax for the year of modification.

        Reporting it in another year would move a real liability to a return
        that does not owe it, and leave the one that does looking clean.
        """
        with self.assertRaises(SeppRecaptureError) as caught:
            sepp_recapture_tax(self.policy, self.record(modification_date='2025-06-01'),
                               tax_year=2026)
        self.assertIn('year of modification', str(caught.exception))
        # The matching year is accepted.
        out = sepp_recapture_tax(self.policy, self.record(modification_date='2026-06-01'),
                                 tax_year=2026)
        self.assertEqual(out['status'], 'provisional')

    def test_modification_reason_must_be_one_of_the_named_four(self):
        """An unrecognised reason is never quietly treated as `other`.

        Treating an unknown word as "other" would charge a recapture the caller
        may have been trying to except.
        """
        for reason in ('Death', 'disabled', 'rmd_switch', '', 7, True):
            with self.subTest(reason=repr(reason)):
                self.assertRejects(modification_reason=reason)
        self.assertEqual(sr.MODIFICATION_REASONS,
                         ('death', 'disability', 'one_time_switch_to_rmd_method', 'other'))

    def test_series_id_must_be_a_nonempty_string(self):
        for series_id in (None, '', '   ', 7, ['S1'], True):
            with self.subTest(series_id=repr(series_id)):
                self.assertRejects(series_id=series_id)

    def test_unsupported_fields_and_non_objects_are_rejected(self):
        """Silently dropping an unknown field is how a caller's fact stops counting."""
        for extra in ('interest', 'amount', 'exception_code', 'trace'):
            with self.subTest(field=extra):
                with self.assertRaises(SeppRecaptureError):
                    sepp_recapture_tax(self.policy, self.record(**{extra: 'x'}))
        for bad in (None, 'series', 5, ['series_id']):
            with self.subTest(record=repr(bad)):
                with self.assertRaises(SeppRecaptureError):
                    sepp_recapture_tax(self.policy, bad)

    def test_tax_year_must_be_a_calendar_year(self):
        for value in (2026.0, '2026', True, 0, 10000, None):
            with self.subTest(tax_year=repr(value)):
                with self.assertRaises(SeppRecaptureError):
                    sepp_recapture_tax(self.policy, self.record(), tax_year=value)


class EvidenceTests(SeppBase):
    """Every amount carries the records it was computed from."""

    @staticmethod
    def fact_ids(result):
        return [entry['fact_id'] for entry in result['trace']]

    def test_trace_cites_the_rate_the_three_sepp_rules_and_both_age_rows(self):
        """The citation is what lets a reviewer check the result without rerunning it.

        A 10% recapture and a 10% additional tax look identical in the number
        alone; only the cited rules tell them apart.
        """
        out = self.one()
        self.assertEqual(self.fact_ids(out),
                         [IRA_RATE_FACT, RECAPTURE_RULE, ONE_TIME_SWITCH_RULE,
                          SEPP_METHODS_RULE, *AGE_FACTS])
        rate_entry = out['trace'][0]
        self.assertEqual(rate_entry['fact']['value_std'], str(self.rates[IRA_RATE_FACT]))
        self.assertTrue(rate_entry['evidence_id'])

    def test_zero_outcomes_also_carry_evidence(self):
        """"No recapture" is a conclusion from a rule and needs the same citation."""
        for overrides in ({'five_year_period_elapsed': True,
                           'reached_age_59_and_a_half': True},
                          {'modification_reason': 'disability'}):
            with self.subTest(overrides=overrides):
                out = self.one(**overrides)
                self.assertEqual(self.fact_ids(out),
                                 [IRA_RATE_FACT, RECAPTURE_RULE, ONE_TIME_SWITCH_RULE,
                                  SEPP_METHODS_RULE, *AGE_FACTS])

    def test_trace_rows_are_copies_not_live_table_rows(self):
        """A shared row would let one result's trace rewrite another's rate."""
        out = self.one()
        out['trace'][0]['fact']['value_std'] = '0.99'
        self.assertEqual(self.rate(IRA_RATE_FACT), self.rates[IRA_RATE_FACT])
        self.assertEqual(self.one()['rate'], self.rates[IRA_RATE_FACT])


class EngineSerializationTests(SeppBase):
    """The versioned entry point emits JSON-safe strings, never Decimals."""

    def test_payload_round_trips_through_json(self):
        """Anything left as a Decimal would raise here, not at a caller's boundary."""
        out = self.through_engine({
            'series_id': 'S1', 'plan_kind': 'ira', 'modification_reason': 'other',
            'sheltered_payments': ['10000.00', '10000.50', 9999],
            'first_payment_date': '2023-01-01', 'modification_date': '2026-05-01',
            'birth_date': '1980-01-01'})
        text = json.dumps(out)
        self.assertEqual(json.loads(text), out)
        self.assertNotIn('Decimal(', text)
        # 10000.00 + 10000.50 + 9999 = 29999.50; x 0.1 = 2999.950
        self.assertEqual(out['sheltered_payments_total'], '29999.50')
        self.assertEqual(out['recapture_tax'], '2999.950')
        self.assertIsNone(out['recapture_interest'])
        self.assertIsNone(out['total_recapture_including_interest'])
        self.assertEqual(out['return_scope_id'], 'scope:test')
        self.assertEqual(out['tax_year'], 2026)
        self.assertEqual(out['five_year_basis'], 'derived_from_first_payment_date')

    def test_a_refused_series_serializes_its_nulls_not_zeros(self):
        """A zero in place of null would turn a missing liability into a settled one."""
        out = self.through_engine(dict(self.record(), sheltered_payments=['10000.00'],
                                       reached_age_59_and_a_half=None))
        self.assertEqual(out['status'], 'needs_input')
        for key in sr.AMOUNT_FIELDS:
            self.assertIsNone(out[key], key)
        json.dumps(out)

    def test_v1_envelope_rejects_wrong_shape(self):
        """A renamed, missing or extra top-level key means a different schema."""
        cases = {
            'wrong schema_version': {'schema_version': 'sepp_recapture_facts_v2'},
            'null schema_version': {'schema_version': None},
            'non-int tax_year': {'tax_year': '2026'},
            'bool tax_year': {'tax_year': True},
            'float tax_year': {'tax_year': 2026.0},
            'out-of-range tax_year': {'tax_year': 0},
            'blank scope': {'return_scope_id': '  '},
            'non-string scope': {'return_scope_id': 7},
            'non-object series': {'series': ['S1']},
            'extra key': {'law_year': 2026},
        }
        for label, override in cases.items():
            with self.subTest(case=label):
                with self.assertRaises(SeppRecaptureError):
                    self.through_engine(**override)
        for missing in ('schema_version', 'tax_year', 'return_scope_id', 'series'):
            with self.subTest(missing=missing):
                payload = self.facts()
                payload.pop(missing)
                with self.assertRaises(SeppRecaptureError):
                    self.engine.calculate_sepp_recapture_tax_v1(payload)
        with self.assertRaises(SeppRecaptureError):
            self.engine.calculate_sepp_recapture_tax_v1(['not', 'a', 'dict'])

    def test_v1_rejects_unsupported_series_fields(self):
        """An unrecognised per-series field is refused, never ignored."""
        for extra in ('recapture_interest', 'exception_code', 'amount'):
            with self.subTest(field=extra):
                with self.assertRaises(SeppRecaptureError):
                    self.through_engine(dict(self.record(), **{extra: 'x'}))

    def test_v1_money_must_be_an_exact_decimal_literal(self):
        """A float is rejected at the boundary rather than converted.

        No binary rounding error can enter the calculation from JSON.
        """
        for bad in (30000.0, 0.1, [], {}, True, 'abc', ''):
            with self.subTest(value=repr(bad)):
                with self.assertRaises(SeppRecaptureError):
                    self.through_engine(dict(self.record(), sheltered_payments=None,
                                             sheltered_payments_total=bad))
                with self.assertRaises(SeppRecaptureError):
                    self.through_engine(dict(self.record(), sheltered_payments=[bad]))
        for bad in ('NaN', 'Infinity', '-1'):
            with self.subTest(value=bad):
                with self.assertRaises(SeppRecaptureError):
                    self.through_engine(dict(self.record(), sheltered_payments=[bad]))

    def test_the_engine_method_follows_the_sibling_naming(self):
        """The entry point is discoverable next to its sibling, with the same shape."""
        self.assertTrue(hasattr(self.engine, 'calculate_sepp_recapture_tax_v1'))
        self.assertTrue(hasattr(self.engine, 'calculate_early_distribution_additional_tax_v1'))
        out = self.through_engine()
        self.assertEqual(out['schema_version'], 'sepp_recapture_tax_v1')


if __name__ == '__main__':
    unittest.main()

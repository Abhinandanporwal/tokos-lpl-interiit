"""Boundary tests for the additional tax on early distributions (26 U.S.C. 72(t)).

Every rate asserted here is read from `TAX_DATA_STANDARD/tables/federal_facts.csv`
through `policy.find(fact_id=...)`; no rate is written into this file as a
literal, so a table edit moves the expectation rather than breaking an invented
one. The age facts `L-B0401-V00003` / `L-B0401-V00004` are rule text, not
numbers, so what is asserted about them is that the calculation cites them.

The module under test refuses more than it computes, and that is the behaviour
under test: an unasserted statutory exception is a missing fact (the supplied
tables enumerate none but the age one), and a non-qualified annuity is refused
because 26 U.S.C. 72(q) is absent from the supplied data. These tests pin those
refusals as hard as they pin the arithmetic, because a refusal that silently
decays into a zero understates a real liability.
"""
from __future__ import annotations

import json
import unittest
from datetime import date, timedelta
from decimal import Decimal, getcontext

from annual_tax.engine import AnnualTaxEngine
from annual_tax.federal_taxes import early_distribution as ed
from annual_tax.federal_taxes.early_distribution import (
    EarlyDistributionError, additional_tax_on_record,
    early_distribution_additional_tax, reached_age_59_and_a_half)

IRA_RATE_FACT = 'L-B0410-V00001'            # 10%, IRS, traditional and Roth IRAs
PLAN_RATE_FACT = 'L-B0401-V00002'           # 10%, 26 U.S.C. 72(t)(1)
SIMPLE_RATE_FACT = 'L-B0409-V00002'         # 25%, 26 U.S.C. 72(t)(6)(A)
AGE_FACTS = ('L-B0401-V00003', 'L-B0401-V00004')


class EarlyDistributionBase(unittest.TestCase):
    """Shared engine, policy and record builders."""

    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()
        cls.policy = cls.engine.policy
        cls.rates = {fid: cls.rate(fid) for fid in
                     (IRA_RATE_FACT, PLAN_RATE_FACT, SIMPLE_RATE_FACT)}

    @classmethod
    def rate(cls, fact_id):
        """The rate exactly as the supplied table states it, as a Decimal."""
        rows = cls.policy.find(fact_id=fact_id)
        assert len(rows) == 1, fact_id
        row = rows[0]
        assert row['unit_std'] == 'fraction' and not row['unit_flag'], fact_id
        return Decimal(row['value_std'])

    # -- record builders -------------------------------------------------
    @staticmethod
    def record(**overrides):
        """A record that resolves: under 59 1/2, no exception, IRA, known base."""
        base = {'event_id': 'e1', 'kind': 'ira_distribution',
                'additional_tax_base': Decimal('1000.00'),
                'reached_age_59_and_a_half': False, 'exception_applies': False}
        base.update(overrides)
        return base

    def one(self, **overrides):
        """Run one record through the per-record calculator."""
        return additional_tax_on_record(self.policy, self.record(**overrides))

    def facts(self, distributions, **overrides):
        payload = {'schema_version': 'early_distribution_facts_v1', 'tax_year': 2026,
                   'return_scope_id': 'scope:test', 'distributions': distributions}
        payload.update(overrides)
        return payload

    def through_engine(self, distributions, **overrides):
        return self.engine.calculate_early_distribution_additional_tax_v1(
            self.facts(distributions, **overrides))


class RateAndArithmeticTests(EarlyDistributionBase):
    """The rate applied is the supplied one, and the product is exact."""

    def test_supplied_rate_rows_are_the_ones_the_module_names(self):
        """Each rate fact resolves to exactly one usable fraction row.

        If a table edit duplicated or flagged one of these rows the module would
        silently fall back to `additional_tax_rate_unavailable` and every
        liability would read as unsupported, so the premise of every other test
        in this file is checked first.
        """
        self.assertEqual(self.rates[IRA_RATE_FACT], Decimal('0.1'))
        self.assertEqual(self.rates[PLAN_RATE_FACT], Decimal('0.1'))
        self.assertEqual(self.rates[SIMPLE_RATE_FACT], Decimal('0.25'))
        self.assertEqual(ed.IRA_RATE, IRA_RATE_FACT)
        self.assertEqual(ed.QUALIFIED_PLAN_RATE, PLAN_RATE_FACT)
        self.assertEqual(ed.SIMPLE_TWO_YEAR_RATE, SIMPLE_RATE_FACT)
        self.assertEqual(ed.AGE_FACTS, AGE_FACTS)
        for fid in AGE_FACTS:
            rows = self.policy.find(fact_id=fid)
            self.assertEqual(len(rows), 1, fid)
            # The age is printed "59 1/2" as rule text; it carries no number.
            self.assertEqual(rows[0]['unit_std'], 'text', fid)

    def test_worked_vectors_are_exact_to_the_last_decimal_place(self):
        """Six hand-computed vectors, one per kind and per rate fact.

        Rate x base must be exact; a rounded additional tax is a wrong tax, and
        the module promises exact arithmetic or a refusal, never a quiet round.
        """
        vectors = [
            # 1. IRA, 10%:      10000.00 x 0.1  = 1000.000
            ('ira_distribution', {}, '10000.00', IRA_RATE_FACT, '1000.000'),
            # 2. Roth, 10%:      1234.56 x 0.1  = 123.456
            ('roth_distribution', {}, '1234.56', IRA_RATE_FACT, '123.456'),
            # 3. Qualified plan, 10%: 87654.32 x 0.1 = 8765.432
            ('qualified_plan_distribution', {}, '87654.32', PLAN_RATE_FACT, '8765.432'),
            # 4. SIMPLE inside the two-year period, 25%: 4000.00 x 0.25 = 1000.0000
            ('simple_ira_distribution', {'simple_within_two_years': True},
             '4000.00', SIMPLE_RATE_FACT, '1000.0000'),
            # 5. SIMPLE outside it, 10%: 4000.00 x 0.1 = 400.000
            ('simple_ira_distribution', {'simple_within_two_years': False},
             '4000.00', IRA_RATE_FACT, '400.000'),
            # 6. SIMPLE inside, odd cents, 25%: 1234.56 x 0.25 = 308.6400
            ('simple_ira_distribution', {'simple_within_two_years': True},
             '1234.56', SIMPLE_RATE_FACT, '308.6400'),
            # 7. Qualified plan, sub-cent base, 10%: 0.07 x 0.1 = 0.007
            ('qualified_plan_distribution', {}, '0.07', PLAN_RATE_FACT, '0.007'),
        ]
        for kind, extra, base, fact, expected in vectors:
            with self.subTest(kind=kind, base=base, rate_fact=fact):
                out = self.one(kind=kind, additional_tax_base=Decimal(base), **extra)
                self.assertEqual(out['status'], 'provisional')
                self.assertEqual(out['rate_fact_id'], fact)
                self.assertEqual(out['rate'], self.rates[fact])
                self.assertEqual(out['additional_tax'], Decimal(expected))
                # Exact to the digit, not merely numerically equal.
                self.assertEqual(str(out['additional_tax']), expected)
                self.assertEqual(out['additional_tax'],
                                 Decimal(base) * self.rates[fact])

    def test_amounts_are_decimal_and_never_float(self):
        """Money leaves the calculator as Decimal.

        A float would make the tax depend on binary rounding; bool is excluded
        too because `isinstance(True, int)` lets a flag masquerade as money.
        """
        out = self.one(additional_tax_base=Decimal('33333.33'))
        for key in ('base', 'rate', 'additional_tax'):
            self.assertIsInstance(out[key], Decimal, key)
            self.assertNotIsInstance(out[key], float, key)
        total = early_distribution_additional_tax(
            self.policy, [self.record()])['total_additional_tax']
        self.assertIsInstance(total, Decimal)

    def test_zero_base_is_a_resolved_zero_not_a_missing_fact(self):
        """A base of 0 is established information: the tax is 0, status provisional.

        Confusing "nothing includible" with "base unknown" would turn a complete
        answer into a refusal and block the whole year's total.
        """
        out = self.one(additional_tax_base=Decimal('0'))
        self.assertEqual(out['status'], 'provisional')
        self.assertEqual(out['additional_tax'], Decimal('0'))
        self.assertIsNotNone(out['additional_tax'])
        self.assertNotIn('additional_tax_base_missing', out['issues'])

    def test_many_decimal_places_survive_intact(self):
        """A base with far more precision than cents is multiplied, not truncated.

        The ledger's `additional_tax_base` can carry unrounded intermediate
        figures; the module must not quietly impose a 2-decimal view.
        """
        # 1234.56789012345678 x 0.25 = 308.6419725308641950
        base = Decimal('1234.56789012345678')
        out = self.one(kind='simple_ira_distribution', simple_within_two_years=True,
                       additional_tax_base=base)
        self.assertEqual(out['additional_tax'], Decimal('308.6419725308641950'))
        self.assertEqual(out['additional_tax'], base * self.rates[SIMPLE_RATE_FACT])

    def test_very_large_base_is_exact(self):
        """A base far beyond the default 28-digit context is still exact.

        The module raises precision to 40 digits with the Inexact trap armed;
        a base that fits must come back whole, not rounded to the ambient
        context the caller happened to have.
        """
        # 12345678901234567890123456789.01 x 0.1 = 1234567890123456789012345678.901
        base = Decimal('12345678901234567890123456789.01')
        out = self.one(additional_tax_base=base)
        self.assertEqual(str(out['additional_tax']), '1234567890123456789012345678.901')

    def test_base_beyond_exact_arithmetic_is_refused_not_rounded(self):
        """When the product cannot be exact the module raises rather than round.

        A silently rounded additional tax is indistinguishable from a correct
        one in the output, which is the failure mode worth paying a refusal for.
        """
        with self.assertRaises(EarlyDistributionError) as caught:
            self.one(additional_tax_base=Decimal('1' * 41))
        self.assertIn('exact arithmetic', str(caught.exception))


class RateSelectionTests(EarlyDistributionBase):
    """The right supplied rule is applied to the right kind of distribution."""

    def test_rate_fact_id_per_kind(self):
        """Each supported kind reports the fact its rate came from.

        The reported fact id is the only way a reviewer can tell a 10% IRA
        charge from a 10% qualified-plan charge; they share a value, not a rule.
        """
        expected = {'ira_distribution': IRA_RATE_FACT,
                    'roth_distribution': IRA_RATE_FACT,
                    'qualified_plan_distribution': PLAN_RATE_FACT}
        for kind, fact in expected.items():
            with self.subTest(kind=kind):
                out = self.one(kind=kind)
                self.assertEqual(out['rate_fact_id'], fact)
                self.assertEqual(out['rate'], self.rates[fact])

    def test_simple_within_two_years_charges_twenty_five_percent(self):
        """26 U.S.C. 72(t)(6)(A) replaces 10% with 25% inside the two-year period.

        Charging 10% there understates the tax by 15 points of the base.
        """
        out = self.one(kind='simple_ira_distribution', simple_within_two_years=True)
        self.assertEqual(out['rate_fact_id'], SIMPLE_RATE_FACT)
        self.assertEqual(out['rate'], self.rates[SIMPLE_RATE_FACT])
        self.assertEqual(out['additional_tax'],
                         Decimal('1000.00') * self.rates[SIMPLE_RATE_FACT])

    def test_simple_outside_two_years_falls_back_to_the_ira_rate(self):
        """Outside the period a SIMPLE account is charged under the IRA rule.

        Carrying 25% past the period would overstate the tax by 15 points.
        """
        out = self.one(kind='simple_ira_distribution', simple_within_two_years=False)
        self.assertEqual(out['rate_fact_id'], IRA_RATE_FACT)
        self.assertEqual(out['rate'], self.rates[IRA_RATE_FACT])

    def test_simple_two_year_period_unknown_blocks_the_record(self):
        """An unknown two-year status is a missing fact, not an assumed 10%.

        The two candidate rates differ by 2.5x; guessing the cheaper one is a
        systematic understatement.
        """
        out = self.one(kind='simple_ira_distribution', simple_within_two_years=None)
        self.assertEqual(out['status'], 'needs_input')
        self.assertIsNone(out['additional_tax'])
        self.assertIn('simple_two_year_period_unresolved', out['issues'])

    def test_simple_two_year_flag_is_irrelevant_once_59_and_a_half_is_reached(self):
        """Past 59 1/2 the rate question never arises: the answer is zero.

        A needs_input here would block a year that is in fact fully resolved.
        """
        out = self.one(kind='simple_ira_distribution', reached_age_59_and_a_half=True,
                       simple_within_two_years=None, exception_applies=None)
        self.assertEqual(out['status'], 'complete')
        self.assertEqual(out['additional_tax'], ed.ZERO)


class AgeBoundaryTests(EarlyDistributionBase):
    """59 1/2 to the day, under the module's declared calendar convention."""

    # Birth date -> the date 59 1/2 is reached: six calendar months after the
    # 59th birthday, clamped to the last day of a shorter month (ASSUMPTIONS ED-2).
    HALF_DATES = {
        '1964-02-29': '2023-08-29',   # leap-day birth; August is long enough
        '1964-08-31': '2024-02-29',   # half-date lands in a leap February
        '1965-08-31': '2025-02-28',   # same, non-leap: clamps to the 28th
        '1964-03-31': '2023-09-30',   # September has 30 days
        '1964-12-31': '2024-06-30',   # crosses the year boundary, clamps to 30
        '1966-06-30': '2025-12-30',   # December is long; no clamp
        '1966-07-01': '2026-01-01',   # month 13 wraps to January of the next year
        '1967-01-31': '2026-07-31',   # July is long; no clamp
    }

    def test_helper_flips_on_exactly_the_half_birthday(self):
        """`reached_age_59_and_a_half` is False the day before and True on the day.

        One day either side of this line is the difference between a 10% or 25%
        charge and nothing at all, so it is asserted directly rather than only
        through the calculator.
        """
        for birth, half in self.HALF_DATES.items():
            born, on = date.fromisoformat(birth), date.fromisoformat(half)
            with self.subTest(birth=birth, half=half):
                self.assertFalse(reached_age_59_and_a_half(born, on - timedelta(days=1)))
                self.assertTrue(reached_age_59_and_a_half(born, on))
                self.assertTrue(reached_age_59_and_a_half(born, on + timedelta(days=1)))

    def test_calculator_agrees_with_the_helper_on_every_boundary(self):
        """The same three days, routed through the full per-record calculation.

        The helper could be right while the calculator read the wrong field, so
        the boundary is retested where the money is actually produced.
        """
        rate = self.rates[IRA_RATE_FACT]
        for birth, half in self.HALF_DATES.items():
            born, on = date.fromisoformat(birth), date.fromisoformat(half)
            for offset, reached in ((-1, False), (0, True), (1, True)):
                when = on + timedelta(days=offset)
                with self.subTest(birth=birth, when=when.isoformat()):
                    out = self.one(reached_age_59_and_a_half=None, birth_date=birth,
                                   distribution_date=when.isoformat())
                    self.assertEqual(out['age_basis'], 'derived_from_birth_date')
                    if reached:
                        self.assertEqual(out['status'], 'complete')
                        self.assertEqual(out['additional_tax'], ed.ZERO)
                        self.assertIn('no_additional_tax_age_59_and_a_half_reached',
                                      out['issues'])
                    else:
                        self.assertEqual(out['status'], 'provisional')
                        self.assertEqual(out['additional_tax'], Decimal('1000.00') * rate)

    def test_far_sides_of_the_boundary_are_not_accidentally_symmetric(self):
        """A 59th birthday is still early; a 60th birthday is not.

        Guards against an off-by-one in the six-month offset that would pass the
        day-level test only if both sides moved together.
        """
        self.assertFalse(reached_age_59_and_a_half(date(1964, 6, 15), date(2023, 6, 15)))
        self.assertFalse(reached_age_59_and_a_half(date(1964, 6, 15), date(2023, 12, 14)))
        self.assertTrue(reached_age_59_and_a_half(date(1964, 6, 15), date(2023, 12, 15)))
        self.assertTrue(reached_age_59_and_a_half(date(1964, 6, 15), date(2024, 6, 15)))

    def test_age_basis_distinguishes_a_stated_age_from_a_derived_one(self):
        """`age_basis` says where the age came from, and a stated age wins.

        A caller-stated age is an assertion the engine did not check; it must be
        visibly different from one the engine computed from a birth date.
        """
        stated = self.one(reached_age_59_and_a_half=True)
        self.assertEqual(stated['age_basis'], 'caller_stated')
        derived = self.one(reached_age_59_and_a_half=None, birth_date='1964-02-29',
                           distribution_date='2023-08-29')
        self.assertEqual(derived['age_basis'], 'derived_from_birth_date')
        # Stated True overrides dates that would derive False.
        conflicting = self.one(reached_age_59_and_a_half=True, birth_date='2000-01-01',
                               distribution_date='2026-01-01')
        self.assertEqual(conflicting['age_basis'], 'caller_stated')
        self.assertEqual(conflicting['status'], 'complete')

    def test_date_objects_are_accepted_alongside_iso_strings(self):
        """Dates may arrive already parsed; both routes must agree.

        An adapter that hands over `datetime.date` should not get a different
        answer from one that hands over the ISO text.
        """
        as_text = self.one(reached_age_59_and_a_half=None, birth_date='1964-08-31',
                           distribution_date='2024-02-29')
        as_date = self.one(reached_age_59_and_a_half=None, birth_date=date(1964, 8, 31),
                           distribution_date=date(2024, 2, 29))
        self.assertEqual(as_text['status'], as_date['status'])
        self.assertEqual(as_text['additional_tax'], as_date['additional_tax'])
        self.assertEqual(as_date['status'], 'complete')

    def test_a_partial_date_pair_is_unknown_age_not_a_young_taxpayer(self):
        """One date without the other leaves the age unknown.

        Reading a missing birth date as "under 59 1/2" would invent a liability;
        reading it as "over" would erase one. Both are refused.
        """
        for extra in ({'birth_date': '1964-02-29'}, {'distribution_date': '2026-03-01'}, {}):
            with self.subTest(extra=extra):
                out = self.one(reached_age_59_and_a_half=None, **extra)
                self.assertEqual(out['status'], 'needs_input')
                self.assertIsNone(out['additional_tax'])
                self.assertIsNone(out['age_basis'])
                self.assertIn('age_at_distribution_unknown', out['issues'])


class RefusalTests(EarlyDistributionBase):
    """Every gap is named, and every named gap leaves the amount None."""

    def test_each_missing_fact_names_its_own_issue(self):
        """One missing fact at a time, each producing its documented issue code.

        Downstream callers route on these codes; a renamed or swallowed code
        turns a request for input into a silent zero.
        """
        cases = [
            ({'additional_tax_base': None}, 'additional_tax_base_missing'),
            ({'reached_age_59_and_a_half': None}, 'age_at_distribution_unknown'),
            ({'exception_applies': None}, 'exception_applicability_unresolved'),
            ({'exception_applies': True, 'exception_code': None}, 'exception_code_missing'),
            ({'kind': 'simple_ira_distribution', 'simple_within_two_years': None},
             'simple_two_year_period_unresolved'),
        ]
        for overrides, issue in cases:
            with self.subTest(issue=issue):
                out = self.one(**overrides)
                self.assertEqual(out['status'], 'needs_input')
                self.assertIsNone(out['additional_tax'])
                self.assertIsNone(out['rate'])
                self.assertIn(issue, out['issues'])

    def test_unknown_exception_applicability_is_a_gap_not_a_finding_of_none(self):
        """Under 59 1/2 with no assertion about exceptions: needs_input.

        The supplied tables enumerate no exception except the age one, so the
        engine cannot conclude that none applies. Treating silence as "no
        exception applies" would charge taxpayers who are in fact excepted.
        """
        out = self.one(exception_applies=None)
        self.assertEqual(out['status'], 'needs_input')
        self.assertIsNone(out['additional_tax'])
        self.assertEqual(out['issues'], ['exception_applicability_unresolved'])

    def test_asserted_exception_is_zero_but_flagged_as_unverified(self):
        """`exception_applies=True` zeroes the tax and records that nobody checked.

        The engine has no rule to check the assertion against, so the result is
        provisional and carries the warning; a bare zero would read as verified.
        """
        out = self.one(exception_applies=True, exception_code='disability')
        self.assertEqual(out['status'], 'provisional')
        self.assertEqual(out['additional_tax'], ed.ZERO)
        self.assertEqual(out['rate'], ed.ZERO)
        self.assertEqual(out['exception_code'], 'disability')
        self.assertIn('exception_asserted_by_caller_not_verified_against_supplied_rules',
                      out['issues'])
        self.assertEqual(out['rate_fact_id'], IRA_RATE_FACT)

    def test_asserted_exception_requires_a_nonempty_code(self):
        """An exception asserted without naming it is not reviewable.

        Without a code there is nothing for a human to check later, so the
        record stays unresolved rather than becoming an unattributable zero.
        """
        for code in (None,):
            with self.subTest(code=code):
                out = self.one(exception_applies=True, exception_code=code)
                self.assertEqual(out['status'], 'needs_input')
                self.assertIsNone(out['additional_tax'])
                self.assertIn('exception_code_missing', out['issues'])

    def test_exception_explicitly_declined_does_not_block(self):
        """`exception_applies=False` is an answer and the tax is charged.

        The gap is the absence of an assertion, not the assertion of absence.
        """
        out = self.one(exception_applies=False)
        self.assertEqual(out['status'], 'provisional')
        self.assertEqual(out['additional_tax'],
                         Decimal('1000.00') * self.rates[IRA_RATE_FACT])
        self.assertIsNone(out['exception_code'])

    def test_a_computed_record_still_flags_unverified_caller_facts(self):
        """Even a fully computed record says the inputs were not independently checked.

        The base and the exception facts come from the caller; the result is
        provisional for that reason alone.
        """
        out = self.one()
        self.assertEqual(
            out['issues'],
            ['caller_established_base_and_exception_facts_not_independently_verified'])

    def test_several_gaps_are_all_reported_at_once(self):
        """A record missing more than one fact names every gap in one pass.

        Returning only the first would force a caller through a round trip per
        missing field.
        """
        out = self.one(additional_tax_base=None, reached_age_59_and_a_half=None,
                       exception_applies=None)
        self.assertEqual(out['status'], 'needs_input')
        self.assertIn('additional_tax_base_missing', out['issues'])
        self.assertIn('age_at_distribution_unknown', out['issues'])
        # Age unknown is not read as "under 59 1/2", so no exception gap is raised.
        self.assertNotIn('exception_applicability_unresolved', out['issues'])

    def test_age_reached_resolves_to_zero_and_complete(self):
        """At or after 59 1/2 the additional tax is zero and the record is complete.

        This is the one outcome the supplied data fully determines, so it is the
        only status stronger than provisional the module ever returns.
        """
        out = self.one(reached_age_59_and_a_half=True, exception_applies=None)
        self.assertEqual(out['status'], 'complete')
        self.assertEqual(out['additional_tax'], ed.ZERO)
        self.assertEqual(out['rate'], ed.ZERO)
        self.assertEqual(out['issues'], ['no_additional_tax_age_59_and_a_half_reached'])


class AnnuityRefusalTests(EarlyDistributionBase):
    """26 U.S.C. 72(q)(1) IS in the supplied data (law_text_verbatim ANN-FED-IRC72.Q: 10 percent of the includible part); its exceptions are not.

    CHANGED in the review-fixes round (the earlier tests here asserted that 72(q) was absent and refused every annuity): the rate is now applied,
    the caller must state whether an exception applies, and age is never used because the age exception is not in the tables.
    """

    def test_annuity_kinds_are_charged_the_72q_rate_when_no_exception_is_stated_to_apply(self):
        for kind in ('annuity_withdrawal', 'annuity_surrender'):
            with self.subTest(kind=kind):
                out = self.one(kind=kind)                    # base 1,000.00, exception_applies False
                self.assertEqual(out['status'], 'provisional')
                self.assertEqual(out['rate'], Decimal('0.1'))
                self.assertEqual(out['additional_tax'], Decimal('100.000'))
                self.assertEqual(out['rate_fact_id'], 'ANN-FED-IRC72.Q')

    def test_age_unknown_and_no_exception_statement_is_a_missing_fact(self):
        out = self.one(kind='annuity_surrender', exception_applies=None, reached_age_59_and_a_half=None)
        self.assertEqual(out['status'], 'needs_input')
        self.assertEqual(out['issues'], ['annuity_age_or_exception_statement_required'])
        self.assertIsNone(out['additional_tax'])

    def test_under_59_and_a_half_with_no_statement_is_charged_and_the_other_exceptions_are_flagged(self):
        out = self.one(kind='annuity_surrender', exception_applies=None, reached_age_59_and_a_half=False)
        self.assertEqual(out['additional_tax'], Decimal('100.000'))
        self.assertIn('annuity_exceptions_other_than_age_not_checked', out['issues'])

    def test_an_asserted_exception_needs_a_code_and_then_gives_zero(self):
        self.assertEqual(self.one(kind='annuity_surrender', exception_applies=True)['issues'], ['exception_code_missing'])
        out = self.one(kind='annuity_surrender', exception_applies=True, exception_code='72(q)(2)(C) death')
        self.assertEqual((out['status'], out['additional_tax']), ('provisional', Decimal(0)))

    def test_age_59_and_a_half_or_over_gives_zero_for_an_annuity(self):
        """The user's decision: the age exception applies to annuities too (derived from the birth date, same convention as the IRA rule)."""
        out = self.one(kind='annuity_surrender', exception_applies=None, additional_tax_base=Decimal('50000'),
                       birth_date='1950-01-01', distribution_date='2026-01-01', reached_age_59_and_a_half=None)
        self.assertEqual((out['status'], out['additional_tax']), ('complete', Decimal(0)))
        young = self.one(kind='annuity_surrender', exception_applies=None, additional_tax_base=Decimal('50000'),
                         birth_date='1990-01-01', distribution_date='2026-01-01', reached_age_59_and_a_half=None)
        self.assertEqual(young['additional_tax'], Decimal('5000.0'))

    def test_unknown_kind_is_reported_unsupported_not_charged(self):
        """An unrecognised kind is refused rather than mapped to a default rate.

        Note: the module reports this as an `unsupported` record with
        `distribution_kind_unsupported` rather than raising, so a batch of
        otherwise good records still reports each one.
        """
        for kind in ('pension_distribution', '', None, 'IRA_DISTRIBUTION'):
            with self.subTest(kind=kind):
                out = self.one(kind=kind)
                self.assertEqual(out['status'], 'unsupported')
                self.assertEqual(out['issues'], ['distribution_kind_unsupported'])
                self.assertIsNone(out['additional_tax'])


class InputRejectionTests(EarlyDistributionBase):
    """Structurally invalid input raises; it is not merely incomplete."""

    def assertRejects(self, **overrides):
        with self.assertRaises(EarlyDistributionError):
            self.one(**overrides)

    def test_money_must_be_an_exact_nonnegative_finite_decimal(self):
        """Floats, negatives, NaN, Infinity, ints and strings are all rejected.

        A float base silently imports binary rounding error into a tax; a
        negative base is a refund this provision cannot produce; NaN would
        propagate through the total as a quiet poison value.
        """
        for base in (1000.0, 0.1, Decimal('-0.01'), Decimal('-1000'),
                     Decimal('NaN'), Decimal('sNaN'), Decimal('Infinity'),
                     Decimal('-Infinity'), 1000, '1000.00', True):
            with self.subTest(base=repr(base)):
                self.assertRejects(additional_tax_base=base)

    def test_flags_must_be_real_booleans(self):
        """Truthy stand-ins for a boolean are rejected on every flag.

        `'false'`, `0` and `1` are all truthy-or-falsy in ways that would flip a
        tax on or off by accident, so only `True`/`False`/absent is accepted.
        """
        for field in ('reached_age_59_and_a_half', 'exception_applies'):
            for value in ('yes', 'false', 0, 1, '', [], Decimal(1)):
                with self.subTest(field=field, value=repr(value)):
                    self.assertRejects(**{field: value})
        for value in ('yes', 0, 1):
            with self.subTest(field='simple_within_two_years', value=repr(value)):
                self.assertRejects(kind='simple_ira_distribution',
                                   simple_within_two_years=value)

    def test_dates_must_be_iso_and_ordered(self):
        """Malformed dates and a distribution before birth are structural errors.

        A distribution preceding the birth date cannot be resolved by supplying
        more facts; it means the two fields disagree about who the record is.
        """
        bad_dates = ('1964-13-01', '1964-02-30', '03/31/1964', '1964-02-29T00:00',
                     'yesterday', '', '2026-1-1')
        for value in bad_dates:
            with self.subTest(birth_date=value):
                self.assertRejects(reached_age_59_and_a_half=None, birth_date=value,
                                   distribution_date='2026-01-01')
            with self.subTest(distribution_date=value):
                self.assertRejects(reached_age_59_and_a_half=None,
                                   birth_date='1964-01-01', distribution_date=value)
        self.assertRejects(reached_age_59_and_a_half=None, birth_date=1964,
                           distribution_date='2026-01-01')
        self.assertRejects(reached_age_59_and_a_half=None, birth_date='1990-01-01',
                           distribution_date='1989-12-31')
        # `date.fromisoformat` accepts the basic ISO 8601 form on 3.11+, so the
        # compact spelling is a valid date rather than a rejection.
        compact = self.one(reached_age_59_and_a_half=None, birth_date='19640831',
                           distribution_date='20240229')
        self.assertEqual(compact['status'], 'complete')

    def test_event_id_must_be_a_nonempty_string(self):
        """Without an identity a record cannot be reported as unresolved.

        `unresolved_event_ids` is the mechanism that stops a gap from being
        silently dropped, and it needs a usable name for every record.
        """
        for event_id in (None, '', '   ', 7, ['e1'], True):
            with self.subTest(event_id=repr(event_id)):
                self.assertRejects(event_id=event_id)

    def test_exception_code_must_be_a_nonempty_string_when_present(self):
        """A blank or non-string exception code is rejected outright.

        An empty code looks like an assertion but names nothing reviewable.
        """
        for code in ('', '   ', 5, {}):
            with self.subTest(code=repr(code)):
                self.assertRejects(exception_applies=True, exception_code=code)

    def test_non_object_records_and_non_list_batches_are_rejected(self):
        """The shapes themselves are checked before any field is read."""
        for bad in (None, 'record', 5, ['event_id']):
            with self.subTest(record=repr(bad)):
                with self.assertRaises(EarlyDistributionError):
                    additional_tax_on_record(self.policy, bad)
        for bad in (None, 'records', 5, {'event_id': 'a'}):
            with self.subTest(records=repr(bad)):
                with self.assertRaises(EarlyDistributionError):
                    early_distribution_additional_tax(self.policy, bad)

    def test_duplicate_event_ids_in_one_batch_are_rejected(self):
        """Two records sharing an id would double-count or mask one another.

        The total is a sum over identities; a repeated identity makes both the
        total and `unresolved_event_ids` ambiguous.
        """
        with self.assertRaises(EarlyDistributionError):
            early_distribution_additional_tax(
                self.policy, [self.record(event_id='dup'), self.record(event_id='dup')])
        # Distinct ids with otherwise identical content are fine.
        out = early_distribution_additional_tax(
            self.policy, [self.record(event_id='a'), self.record(event_id='b')])
        self.assertEqual(len(out['records']), 2)

    def test_v1_envelope_rejects_wrong_shape(self):
        """The versioned entry point refuses anything but its exact record shape.

        A renamed, missing or extra top-level key means the caller is speaking a
        different schema; guessing at the mapping is how silent data loss starts.
        """
        cases = {
            'wrong schema_version': {'schema_version': 'early_distribution_facts_v2'},
            'null schema_version': {'schema_version': None},
            'non-int tax_year': {'tax_year': '2026'},
            'bool tax_year': {'tax_year': True},
            'float tax_year': {'tax_year': 2026.0},
            'out-of-range tax_year': {'tax_year': 0},
            'blank scope': {'return_scope_id': '  '},
            'non-string scope': {'return_scope_id': 7},
            'extra key': {'law_year': 2026},
        }
        for label, override in cases.items():
            with self.subTest(case=label):
                with self.assertRaises(EarlyDistributionError):
                    self.through_engine([self.record()], **override)
        for missing in ('schema_version', 'tax_year', 'return_scope_id', 'distributions'):
            with self.subTest(missing=missing):
                payload = self.facts([self.record()])
                payload.pop(missing)
                with self.assertRaises(EarlyDistributionError):
                    self.engine.calculate_early_distribution_additional_tax_v1(payload)
        with self.assertRaises(EarlyDistributionError):
            self.engine.calculate_early_distribution_additional_tax_v1(['not', 'a', 'dict'])

    def test_v1_rejects_unsupported_record_fields(self):
        """An unrecognised per-distribution field is refused, never ignored.

        Silently dropping an unknown field is how a caller's `exception_reason`
        or `state` quietly stops affecting the answer.
        """
        for extra in ('exception_reason', 'amount', 'kind_of_plan', 'trace'):
            with self.subTest(field=extra):
                record = dict(self.record(), **{extra: 'x'})
                record['additional_tax_base'] = '1000.00'
                with self.assertRaises(EarlyDistributionError):
                    self.through_engine([record])
        with self.assertRaises(EarlyDistributionError):
            self.through_engine(['not-a-record'])

    def test_v1_base_must_be_an_exact_decimal_literal(self):
        """Through the versioned entry point the base arrives as text or an int.

        A float is rejected at the boundary rather than converted, so no binary
        rounding error can enter the calculation from JSON.
        """
        for bad in (1000.0, 0.1, [], {}, True, 'abc', ''):
            with self.subTest(base=repr(bad)):
                record = dict(self.record(), additional_tax_base=bad)
                with self.assertRaises(EarlyDistributionError):
                    self.through_engine([record])
        for bad in ('NaN', 'Infinity', '-1'):
            with self.subTest(base=bad):
                record = dict(self.record(), additional_tax_base=bad)
                with self.assertRaises(EarlyDistributionError):
                    self.through_engine([record])
        # Integers and exact decimal strings are accepted and converted.
        for good, expected in (('1000.00', '100.000'), (1000, '100.0')):
            with self.subTest(base=repr(good)):
                record = dict(self.record(), additional_tax_base=good)
                out = self.through_engine([record])
                self.assertEqual(out['records'][0]['additional_tax'], expected)


class BatchTests(EarlyDistributionBase):
    """A year's worth of records, and what the total is allowed to say."""

    def resolved(self, event_id, kind, base, **extra):
        return self.record(event_id=event_id, kind=kind,
                           additional_tax_base=Decimal(base), **extra)

    def test_total_sums_every_resolved_record_exactly(self):
        """Mixed kinds and rates total to the exact sum, with status provisional.

        # 1000.00 x 0.1  =  100.000   (IRA)
        # 2500.50 x 0.1  =  250.050   (qualified plan)
        # 4000.00 x 0.25 = 1000.0000  (SIMPLE, inside two years)
        # 1234.56 x 0.1  =  123.456   (SIMPLE, outside two years)
        # total          = 1473.506
        """
        records = [
            self.resolved('a', 'ira_distribution', '1000.00'),
            self.resolved('b', 'qualified_plan_distribution', '2500.50'),
            self.resolved('c', 'simple_ira_distribution', '4000.00',
                          simple_within_two_years=True),
            self.resolved('d', 'simple_ira_distribution', '1234.56',
                          simple_within_two_years=False),
        ]
        out = early_distribution_additional_tax(self.policy, records)
        self.assertEqual(out['status'], 'provisional')
        self.assertEqual(out['total_additional_tax'], Decimal('1473.506'))
        self.assertEqual(out['unresolved_event_ids'], [])
        self.assertEqual(out['total_additional_tax'],
                         sum((r['additional_tax'] for r in out['records']), Decimal(0)))

    def test_all_complete_records_total_zero_with_complete_status(self):
        """Everyone past 59 1/2: a real zero, and the batch is complete.

        This is the only path to a `complete` batch, and it must not be confused
        with a zero produced by dropping unresolved records.
        """
        records = [self.record(event_id='a', reached_age_59_and_a_half=True),
                   self.record(event_id='b', reached_age_59_and_a_half=True)]
        out = early_distribution_additional_tax(self.policy, records)
        self.assertEqual(out['status'], 'complete')
        self.assertEqual(out['total_additional_tax'], Decimal('0'))
        self.assertEqual(out['unresolved_event_ids'], [])

    def test_one_unresolved_record_withholds_the_whole_total(self):
        """A gap anywhere makes the total None and names the record.

        Omitting the unresolved record from the total would understate the
        liability by exactly that record's unknown amount, and the output would
        look like a complete answer.
        """
        records = [self.resolved('good', 'ira_distribution', '1000.00'),
                   self.record(event_id='gap', exception_applies=None)]
        out = early_distribution_additional_tax(self.policy, records)
        self.assertIsNone(out['total_additional_tax'])
        self.assertEqual(out['unresolved_event_ids'], ['gap'])
        self.assertEqual(out['status'], 'needs_input')
        # The resolved record still reports its own amount.
        self.assertEqual(out['records'][0]['additional_tax'],
                         Decimal('1000.00') * self.rates[IRA_RATE_FACT])

    def test_one_annuity_without_an_exception_statement_withholds_the_total(self):
        """CHANGED: an annuity record with no exception statement is now needs_input (it used to be unsupported: 72(q) was thought absent).

        The year's liability is unknown because one fact is missing, not because the other records failed; both facts must be visible at once.
        """
        records = [self.resolved('ira', 'ira_distribution', '10000.00'),
                   self.resolved('plan', 'qualified_plan_distribution', '20000.00'),
                   self.record(event_id='annuity', kind='annuity_surrender', exception_applies=None, reached_age_59_and_a_half=None)]
        out = early_distribution_additional_tax(self.policy, records)
        self.assertIsNone(out['total_additional_tax'])
        self.assertEqual(out['unresolved_event_ids'], ['annuity'])
        self.assertEqual(out['status'], 'needs_input')
        self.assertEqual(out['records'][0]['additional_tax'], Decimal('1000.000'))
        self.assertEqual(out['records'][1]['additional_tax'], Decimal('2000.000'))

    def test_every_unresolved_record_is_named_not_just_the_first(self):
        """`unresolved_event_ids` lists all of them, in input order.

        A caller fixing one gap at a time would otherwise need one round trip
        per missing fact across the whole year.
        """
        records = [self.record(event_id='a', exception_applies=None),
                   self.resolved('b', 'ira_distribution', '100.00'),
                   self.record(event_id='c', kind='pension_distribution'),
                   self.record(event_id='d', additional_tax_base=None),
                   self.record(event_id='e', reached_age_59_and_a_half=True)]
        out = early_distribution_additional_tax(self.policy, records)
        self.assertEqual(out['unresolved_event_ids'], ['a', 'c', 'd'])
        self.assertIsNone(out['total_additional_tax'])
        # needs_input outranks unsupported when both are present.
        self.assertEqual(out['status'], 'needs_input')

    def test_unsupported_outranks_provisional_in_the_batch_status(self):
        """With no needs_input records, an unsupported one sets the batch status."""
        records = [self.resolved('a', 'ira_distribution', '100.00'),
                   self.record(event_id='b', kind='pension_distribution')]
        self.assertEqual(
            early_distribution_additional_tax(self.policy, records)['status'],
            'unsupported')

    def test_provisional_outranks_complete(self):
        """One charged record makes the batch provisional, not complete."""
        records = [self.record(event_id='a', reached_age_59_and_a_half=True),
                   self.resolved('b', 'ira_distribution', '100.00')]
        out = early_distribution_additional_tax(self.policy, records)
        self.assertEqual(out['status'], 'provisional')
        self.assertEqual(out['total_additional_tax'], Decimal('10.000'))

    def test_empty_batch_is_a_complete_zero(self):
        """No distributions means no additional tax, resolved.

        A year with nothing to report should not look like a year with missing
        information.
        """
        out = early_distribution_additional_tax(self.policy, [])
        self.assertEqual(out['status'], 'complete')
        self.assertEqual(out['total_additional_tax'], Decimal('0'))
        self.assertEqual(out['unresolved_event_ids'], [])

    def test_batch_declares_its_scope_and_the_exception_assumption(self):
        """The result states what it excludes and that exceptions are unchecked.

        Without the scope note the number reads as a whole tax position rather
        than one line of it.
        """
        out = early_distribution_additional_tax(self.policy, [self.record()])
        self.assertEqual(out['schema_version'], 'early_distribution_additional_tax_v1')
        codes = [a['code'] for a in out['assumptions']]
        self.assertIn('exceptions_not_enumerated_in_supplied_data', codes)
        self.assertIn('72(q)', out['scope'])


class EvidenceTests(EarlyDistributionBase):
    """Every computed amount carries the records it was computed from."""

    @staticmethod
    def fact_ids(result):
        return [entry['fact_id'] for entry in result['trace']]

    def test_trace_cites_the_rate_row_and_both_age_rows(self):
        """A charged record cites the rate fact it used and the 59 1/2 facts.

        The amount alone is unreviewable: the trace is what lets someone check
        the rate against the source table without rerunning the engine.
        """
        out = self.one()
        self.assertEqual(self.fact_ids(out), [IRA_RATE_FACT, *AGE_FACTS])
        rate_entry = out['trace'][0]
        self.assertEqual(rate_entry['fact']['value_std'], str(self.rates[IRA_RATE_FACT]))
        self.assertEqual(rate_entry['fact']['unit_std'], 'fraction')
        self.assertTrue(rate_entry['evidence_id'])

    def test_simple_within_two_years_trace_shows_both_rate_rows(self):
        """The 25% row is appended after the IRA row it displaces.

        A reader must be able to see which rule was reached first and which one
        replaced it, since both are 72(t) rates on the same distribution.
        """
        out = self.one(kind='simple_ira_distribution', simple_within_two_years=True)
        self.assertEqual(self.fact_ids(out),
                         [IRA_RATE_FACT, *AGE_FACTS, SIMPLE_RATE_FACT])
        self.assertEqual(out['rate_fact_id'], SIMPLE_RATE_FACT)

    def test_zero_and_excepted_records_also_carry_evidence(self):
        """Zero outcomes cite the age facts that produced them.

        "No tax" is a conclusion drawn from a rule, and it needs the same
        citation as a charge.
        """
        for overrides in ({'reached_age_59_and_a_half': True},
                          {'exception_applies': True, 'exception_code': 'sepp'}):
            with self.subTest(overrides=overrides):
                out = self.one(**overrides)
                self.assertEqual(self.fact_ids(out), [IRA_RATE_FACT, *AGE_FACTS])

    def test_refused_records_carry_no_invented_evidence(self):
        """An unresolved or unsupported record cites nothing.

        A trace on a record that produced no amount would suggest a rule was
        applied when none was.
        """
        for overrides in ({'exception_applies': None}, {'kind': 'pension_distribution'},
                          {'additional_tax_base': None}):
            with self.subTest(overrides=overrides):
                out = self.one(**overrides)
                self.assertEqual(out['trace'], [])
                self.assertIsNone(out['rate_fact_id'])

    def test_trace_rows_are_copies_not_live_table_rows(self):
        """Mutating a trace entry cannot reach back into the policy table.

        A shared row would let one record's trace rewrite the rate another
        record later reads.
        """
        out = self.one()
        out['trace'][0]['fact']['value_std'] = '0.99'
        self.assertEqual(self.rate(IRA_RATE_FACT), self.rates[IRA_RATE_FACT])
        self.assertEqual(self.one()['rate'], self.rates[IRA_RATE_FACT])


class EngineSerializationTests(EarlyDistributionBase):
    """The versioned entry point emits JSON-safe strings, never Decimals."""

    def test_amounts_serialize_as_strings_and_none_stays_none(self):
        """Decimal becomes `str`; an unresolved amount stays `null`.

        A float in JSON would lose exactness; a zero in place of null would
        turn a missing liability into a settled one.
        """
        out = self.through_engine([
            dict(self.record(event_id='charged'), additional_tax_base='1234.56'),
            dict(self.record(event_id='gap'), exception_applies=None,
                 additional_tax_base='1000.00'),
        ])
        charged, gap = out['records']
        self.assertEqual(charged['additional_tax'], '123.456')
        self.assertEqual(charged['base'], '1234.56')
        self.assertEqual(charged['rate'], str(self.rates[IRA_RATE_FACT]))
        self.assertIsInstance(charged['additional_tax'], str)
        self.assertIsNone(gap['additional_tax'])
        self.assertIsNone(gap['rate'])
        self.assertIsNone(out['total_additional_tax'])
        self.assertEqual(out['unresolved_event_ids'], ['gap'])

    def test_payload_round_trips_through_json(self):
        """The whole result, trace included, survives `json.dumps`/`loads`.

        Anything left as a Decimal would raise here rather than at a caller's
        serialization boundary.
        """
        out = self.through_engine([
            dict(self.record(event_id='a'), additional_tax_base='10000.00'),
            dict(self.record(event_id='b'), kind='simple_ira_distribution',
                 additional_tax_base='4000.00', simple_within_two_years=True),
            dict(self.record(event_id='c'), kind='annuity_surrender',
                 additional_tax_base=None),
        ])
        text = json.dumps(out)
        self.assertEqual(json.loads(text), out)
        self.assertNotIn('Decimal(', text)
        self.assertEqual(out['tax_year'], 2026)
        self.assertEqual(out['return_scope_id'], 'scope:test')

    def test_engine_total_serializes_exactly(self):
        """A resolved total is the exact decimal text, not a rounded one.

        # 10000.00 x 0.1  = 1000.000
        #  4000.00 x 0.25 = 1000.0000
        # total           = 2000.0000
        """
        out = self.through_engine([
            dict(self.record(event_id='a'), additional_tax_base='10000.00'),
            dict(self.record(event_id='b'), kind='simple_ira_distribution',
                 additional_tax_base='4000.00', simple_within_two_years=True),
        ])
        self.assertEqual(out['total_additional_tax'], '2000.0000')
        self.assertEqual(Decimal(out['total_additional_tax']), Decimal('2000'))

    def test_engine_accepts_dates_and_reports_the_age_basis(self):
        """ISO dates through JSON derive the age and say so.

        # born 1964-08-31 -> 59 1/2 on 2024-02-29 (clamped leap February)
        # distribution 2024-02-28 is one day early: 25000.00 x 0.1 = 2500.000
        """
        out = self.through_engine([{
            'event_id': 'derived', 'kind': 'ira_distribution',
            'additional_tax_base': '25000.00', 'birth_date': '1964-08-31',
            'distribution_date': '2024-02-28', 'exception_applies': False}])
        record = out['records'][0]
        self.assertEqual(record['age_basis'], 'derived_from_birth_date')
        self.assertEqual(record['additional_tax'], '2500.000')
        self.assertEqual(out['total_additional_tax'], '2500.000')
        json.dumps(out)

    def test_engine_rejects_the_same_structural_errors_as_the_module(self):
        """`EarlyDistributionError` propagates out of the engine unchanged.

        Callers catch one error type at the boundary; a bare ValueError or a
        TypeError from deeper down would escape that handler.
        """
        with self.assertRaises(EarlyDistributionError):
            self.through_engine([dict(self.record(), additional_tax_base='-1')])
        with self.assertRaises(EarlyDistributionError):
            self.through_engine([self.record(event_id='dup'),
                                 self.record(event_id='dup')])


class TotalExactnessTests(unittest.TestCase):
    """The batch total must obey the same exactness contract as each record.

    Each record is computed under a 40-digit context with Inexact trapped, but
    the total was summed under whatever context the caller happened to have.
    The default carries 28 digits and no trap, so a wide total was rounded
    after every record had been computed exactly -- the one thing the module
    says in its own error message it does not do.
    """

    @classmethod
    def setUpClass(cls):
        cls.policy = AnnualTaxEngine().policy

    def record(self, index, base):
        return {'event_id': f'e{index}', 'kind': 'ira_distribution',
                'additional_tax_base': Decimal(base),
                'reached_age_59_and_a_half': False, 'exception_applies': False}

    def test_a_total_wider_than_the_default_context_is_exact(self):
        wide = '12345678901234567890123456789.01'
        out = early_distribution_additional_tax(
            self.policy, [self.record(1, wide), self.record(2, wide)])
        # 12345678901234567890123456789.01 x 0.1 = 1234567890123456789012345678.901
        # doubled                              = 2469135780246913578024691357.802
        self.assertEqual(str(out['records'][0]['additional_tax']),
                         '1234567890123456789012345678.901')
        self.assertEqual(str(out['total_additional_tax']),
                         '2469135780246913578024691357.802')

    def test_a_caller_context_cannot_change_the_total(self):
        """A caller is entitled to its own precision; the tax is not."""
        wide = '12345678901234567890123456789.01'
        records = [self.record(1, wide), self.record(2, wide)]
        expected = early_distribution_additional_tax(self.policy, records)['total_additional_tax']
        previous = getcontext().prec
        try:
            for precision in (6, 15, 28):
                getcontext().prec = precision
                with self.subTest(prec=precision):
                    out = early_distribution_additional_tax(self.policy, records)
                    self.assertEqual(out['total_additional_tax'], expected)
        finally:
            getcontext().prec = previous

    def test_ordinary_totals_stay_exact_to_the_cent(self):
        out = early_distribution_additional_tax(
            self.policy, [self.record(1, '10000.07'), self.record(2, '2500.03')])
        # 1000.007 + 250.003 = 1250.010
        self.assertEqual(str(out['total_additional_tax']), '1250.010')


class RecordShapeTests(unittest.TestCase):
    """Malformed input is this module's error, never a leaked builtin one."""

    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()

    def facts(self, distributions):
        return {'schema_version': 'early_distribution_facts_v1', 'tax_year': 2026,
                'return_scope_id': 'scope', 'distributions': distributions}

    def test_a_non_list_distributions_is_rejected_as_a_record_error(self):
        for value in (5, 'I1', {'event_id': 'I1'}, None):
            with self.subTest(value=value):
                with self.assertRaises(EarlyDistributionError):
                    self.engine.calculate_early_distribution_additional_tax_v1(self.facts(value))

    def test_the_simple_flag_is_validated_even_when_unread(self):
        """A record resolved by age never reads the flag, but a caller who put
        a wrong type there should learn it, not have it quietly ignored."""
        with self.assertRaises(EarlyDistributionError):
            additional_tax_on_record(AnnualTaxEngine().policy, {
                'event_id': 'S1', 'kind': 'simple_ira_distribution',
                'additional_tax_base': Decimal('1000'),
                'reached_age_59_and_a_half': True,
                'simple_within_two_years': 'yes'})


if __name__ == '__main__':
    unittest.main()

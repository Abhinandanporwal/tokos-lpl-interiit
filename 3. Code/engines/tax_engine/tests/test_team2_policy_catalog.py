"""Synthetic policy fixtures test selection mechanics, not real tax law."""
from dataclasses import FrozenInstanceError
from datetime import date
from decimal import Decimal as D
import unittest

from annual_tax.policy_catalog import PolicyBundle, PolicyFact, PolicyLookupError


def fact(value, *, start=2030, end=2030, status='single', unit='fraction', source=2029):
    return PolicyFact('test_rate', 'FED', status, unit, D(value), source,
                      start, end, 'synthetic fixture', 'synthetic')


class PolicyCatalogTests(unittest.TestCase):
    def test_selected_law_year_is_independent_of_event_date(self):
        event_date = date(2001, 4, 5)
        old = PolicyBundle('synthetic-a', 2030, [fact('0.1')])
        new = PolicyBundle('synthetic-b', 2031, [fact('0.2', start=2031, end=2031)])
        # Same historic event and base 100: 100 *.10 = 10, 100 *.20 = 20.
        self.assertEqual(D(100) * old.require('test_rate', 'FED', 'single', 'fraction').value, D(10))
        self.assertEqual(D(100) * new.require('test_rate', 'FED', 'single', 'fraction').value, D(20))
        self.assertEqual(event_date, date(2001, 4, 5))
        self.assertNotEqual(old.identity, new.identity)

    def test_no_implicit_fallback_for_missing_year_dimension_or_unit(self):
        bundle = PolicyBundle('synthetic', 2031, [fact('0.1')])
        for param, status, unit in (('test_rate', 'single', 'fraction'),
                                    ('test_rate', 'mfj', 'fraction'),
                                    ('test_rate', 'single', 'usd'),
                                    ('absent', 'single', 'fraction')):
            with self.subTest(param=param, status=status, unit=unit):
                with self.assertRaises(PolicyLookupError):
                    bundle.require(param, 'FED', status, unit)

    def test_applicability_must_be_explicit_even_with_earlier_source(self):
        bundle = PolicyBundle('synthetic', 2031, [fact('0.1', start=2030, end=2032, source=2029)])
        self.assertEqual(bundle.require('test_rate', 'FED', 'single', 'fraction').source_year, 2029)

    def test_duplicate_or_conflicting_applicable_facts_are_rejected(self):
        for other in ('0.1', '0.2'):
            with self.subTest(other=other):
                bundle = PolicyBundle('synthetic', 2030, [fact('0.1'), fact(other)])
                with self.assertRaises(PolicyLookupError):
                    bundle.require('test_rate', 'FED', 'single', 'fraction')

    def test_bundle_is_immutable_and_copies_input(self):
        facts = [fact('0.1')]
        bundle = PolicyBundle('synthetic', 2030, facts)
        facts.append(fact('0.2'))
        self.assertEqual(bundle.require('test_rate', 'FED', 'single', 'fraction').value, D('0.1'))
        with self.assertRaises(FrozenInstanceError):
            bundle.law_year = 2031
        with self.assertRaises(FrozenInstanceError):
            bundle.facts[0].value = D('0.2')

    def test_invalid_metadata_and_inexact_values_are_rejected(self):
        for kwargs in ({'value': 0.1}, {'value': D('NaN')}, {'source_year': True},
                       {'effective_from': 2031, 'effective_through': 2030},
                       {'authority': ''}, {'evidence_status': ''}):
            fields = dict(parameter='test_rate', jurisdiction='FED', filing_status='single',
                          unit='fraction', value=D('0.1'), source_year=2029,
                          effective_from=2030, effective_through=2030,
                          authority='synthetic', evidence_status='synthetic')
            fields.update(kwargs)
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    PolicyFact(**fields)
        for identity, year in (('', 2030), ('a', True), ('a', 0)):
            with self.subTest(identity=identity, year=year):
                with self.assertRaises(ValueError):
                    PolicyBundle(identity, year, [])

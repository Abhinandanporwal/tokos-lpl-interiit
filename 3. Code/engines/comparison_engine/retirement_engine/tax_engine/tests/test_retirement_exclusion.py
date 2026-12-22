"""The state exclusion of pension and retirement income (tax engine, 21 Nov 2026): hand-worked cases for representative states, the shape of the rule file and its tie to the final tax data."""
from __future__ import annotations

import importlib.util
import json
import unittest
from decimal import Decimal as D
from pathlib import Path

from annual_tax.state_tax import retirement_exclusion as RE

ROOT = Path(__file__).resolve().parents[1]


def ex(state, fs, ages, streams, agi, **kw):
    people = [{'age': a} for a in ages]
    return RE.retirement_exclusion(state, fs, people, {k: {o: str(v) for o, v in by.items()} for k, by in streams.items()}, agi, **kw)


def amount(*a, **kw):
    return ex(*a, **kw)['amount']


class TheFile(unittest.TestCase):
    def test_every_jurisdiction_is_in_the_file(self):
        r = RE.rules()
        self.assertEqual(len(r), 51)
        self.assertEqual({v['status'] for v in r.values()}, {'modelled', 'partial', 'none', 'no_income_tax'})
        for st, v in r.items():
            for lay in v['layers']:
                self.assertIn(lay['provenance'], ('table', 'table_and_optimiser', 'optimiser', 'table_and_statute_as_remembered'), st)
                self.assertTrue(lay['rows'] or lay['provenance'] == 'optimiser', (st, lay['id']))

    def test_the_file_equals_what_the_final_data_gives(self):
        spec = importlib.util.spec_from_file_location('apply_retirement_rules', ROOT / 'tools' / 'apply_retirement_rules.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        want = json.dumps(module.document(), indent=1, sort_keys=True, ensure_ascii=False) + '\n'
        self.assertEqual((ROOT / 'annual_tax' / 'state_tax' / 'data' / 'state_retirement_rules_2026.json').read_text(encoding='utf-8').replace('\r\n', '\n'), want)

    def test_every_state_without_a_layer_says_why(self):
        for st, v in RE.rules().items():
            if not v['layers'] and v['status'] != 'no_income_tax':
                self.assertTrue(v.get('note') or v.get('not_modelled'), st)


class FullExemptions(unittest.TestCase):
    def test_pennsylvania_from_59_and_a_half(self):
        s = {'ira': {'primary': 40000}}
        self.assertEqual(amount('PA', 'single', [58], s, 80000), 0)
        self.assertEqual(amount('PA', 'single', [59.5], s, 80000), D(40000))

    def test_illinois_takes_pension_ira_roth_conversion_and_a_qualified_annuity(self):
        s = {'private_pension': {'primary': 10000}, 'ira': {'primary': 20000}, 'roth_conversion': {'primary': 5000}, 'annuity': {'primary': 3000}}
        self.assertEqual(amount('IL', 'single', [66], s, 90000), D(38000))     # kind `annuity` = a QUALIFIED annuity; a commercial (non-qualified) annuity is never typed by the callers, so IL never sees it

    def test_mississippi_early_ira_distributions_are_not_exempt(self):
        s = {'private_pension': {'primary': 10000}, 'ira': {'primary': 20000}}
        self.assertEqual(amount('MS', 'single', [55], s, 60000), D(10000))
        self.assertEqual(amount('MS', 'single', [60], s, 60000), D(30000))


class Caps(unittest.TestCase):
    def test_new_york_20000_per_person_from_59_and_a_half(self):
        self.assertEqual(amount('NY', 'single', [70], {'private_pension': {'primary': 15000}}, 50000), D(15000))
        self.assertEqual(amount('NY', 'single', [70], {'private_pension': {'primary': 30000}}, 50000), D(20000))
        self.assertEqual(amount('NY', 'mfj', [70, 68], {'ira': {'primary': 30000, 'spouse': 5000}}, 80000), D(25000))      # 20,000 for the first, all 5,000 of the second
        self.assertEqual(amount('NY', 'single', [58], {'ira': {'primary': 30000}}, 50000), 0)
        self.assertEqual(amount('NY', 'single', [58], {'government_pension': {'primary': 30000}}, 50000), D(30000))         # a government pension in full, any age

    def test_georgia_by_age(self):
        s = {'private_pension': {'primary': 90000}}
        self.assertEqual(amount('GA', 'single', [61], s, 100000), 0)
        self.assertEqual(amount('GA', 'single', [63], s, 100000), D(35000))
        self.assertEqual(amount('GA', 'single', [65], s, 100000), D(65000))

    def test_south_carolina_3000_under_65_and_10000_from_65(self):
        s = {'private_pension': {'primary': 50000}}
        self.assertEqual(amount('SC', 'single', [64], s, 80000), D(3000))
        self.assertEqual(amount('SC', 'single', [65], s, 80000), D(10000))

    def test_arizona_government_pension_2500_each_and_military_in_full(self):
        self.assertEqual(amount('AZ', 'mfj', [66, 64], {'government_pension': {'primary': 9000, 'spouse': 1000}}, 90000), D(3500))
        self.assertEqual(amount('AZ', 'single', [66], {'military_pension': {'primary': 40000}, 'private_pension': {'primary': 5000}}, 90000), D(40000))

    def test_alabama_db_pensions_in_full_and_6000_of_ira_income_from_65(self):
        s = {'private_pension': {'primary': 30000}, 'ira': {'primary': 20000}}
        self.assertEqual(amount('AL', 'single', [64], s, 90000), D(30000))
        self.assertEqual(amount('AL', 'single', [65], s, 90000), D(36000))

    def test_delaware_and_wisconsin_by_age(self):
        self.assertEqual(amount('DE', 'single', [59], {'private_pension': {'primary': 10000}}, 60000), D(2000))
        self.assertEqual(amount('DE', 'single', [60], {'private_pension': {'primary': 10000}}, 60000), D(10000))
        self.assertEqual(amount('DE', 'single', [60], {'private_pension': {'primary': 30000}}, 60000), D(12500))
        self.assertEqual(amount('WI', 'single', [67], {'ira': {'primary': 30000}}, 50000), D(24000))
        self.assertEqual(amount('WI', 'single', [66], {'ira': {'primary': 30000}}, 14999), D(5000))      # 65 or 66 and an AGI below 15,000
        self.assertEqual(amount('WI', 'single', [66], {'ira': {'primary': 30000}}, 15000), 0)           # at the limit: no


class IncomeTests(unittest.TestCase):
    def test_connecticut_cliff_and_the_75_percent_of_ira_income(self):
        s = {'private_pension': {'primary': 20000}, 'ira': {'primary': 40000}}
        self.assertEqual(amount('CT', 'single', [66], s, 99999), D(20000) + D(30000))
        self.assertEqual(amount('CT', 'single', [66], s, 100000), 0)                 # the limit is "below"
        self.assertEqual(amount('CT', 'mfj', [66, 64], s, 149999), D(50000))

    def test_missouri_private_pension_6000_less_dollar_for_dollar_above_25000(self):
        s = {'private_pension': {'primary': 20000}}
        self.assertEqual(amount('MO', 'single', [66], s, 25000), D(6000))
        self.assertEqual(amount('MO', 'single', [66], s, 30000), D(1000))
        self.assertEqual(amount('MO', 'single', [66], s, 31000), 0)
        self.assertEqual(amount('MO', 'single', [66], {'government_pension': {'primary': 60000}}, 90000), D(48967))

    def test_new_jersey_bands_scale_the_cap(self):
        s = {'private_pension': {'primary': 90000}}
        self.assertEqual(amount('NJ', 'single', [63], s, 100000), D(75000))
        self.assertEqual(amount('NJ', 'single', [63], s, 110000), D('37500.00'))
        self.assertEqual(amount('NJ', 'single', [63], s, 140000), D('18750.00'))
        self.assertEqual(amount('NJ', 'single', [63], s, 150001), 0)
        self.assertEqual(amount('NJ', 'mfj', [63, 61], s, 100000), D(90000))
        self.assertEqual(amount('NJ', 'single', [61], s, 80000), 0)                  # under 62

    def test_rhode_island_at_or_below_the_limit(self):
        s = {'private_pension': {'primary': 70000}}                                  # M-069: an IRA does not qualify (tests/test_special_states_m069.py)
        self.assertEqual(amount('RI', 'single', [67], s, 107000), D(50000))
        self.assertEqual(amount('RI', 'single', [67], s, 107001), 0)
        self.assertEqual(amount('RI', 'single', [66], s, 90000), 0)                  # below the (assumed) full retirement age

    def test_california_military_only_below_the_agi_limit(self):
        s = {'military_pension': {'primary': 30000}}
        self.assertEqual(amount('CA', 'single', [60], s, 125000), D(20000))
        self.assertEqual(amount('CA', 'single', [60], s, 125001), 0)


class SharedWithSocialSecurity(unittest.TestCase):
    def test_colorado_cap_less_the_social_security_subtracted(self):
        s = {'private_pension': {'primary': 40000}}
        self.assertEqual(amount('CO', 'single', [66], s, 80000, ss_subtracted=D(10000)), D(14000))        # 24,000 - 10,000
        self.assertEqual(amount('CO', 'single', [60], s, 80000, ss_subtracted=D(0)), D(20000))
        self.assertEqual(amount('CO', 'single', [66], s, 80000, ss_subtracted=D(30000)), 0)

    def test_the_shared_reduction_is_taken_from_the_cap_before_the_income_is_compared(self):
        self.assertEqual(amount('CO', 'single', [66], {'private_pension': {'primary': 5000}}, 80000, ss_subtracted=D(10000)), D(5000))      # cap 24,000 - 10,000 = 14,000 >= 5,000
        self.assertEqual(amount('CO', 'single', [66], {'private_pension': {'primary': 20000}}, 80000, ss_subtracted=D(10000)), D(14000))

    def test_maryland_and_idaho_cap_less_the_gross_benefit(self):
        self.assertEqual(amount('MD', 'single', [66], {'private_pension': {'primary': 60000}}, 90000, ss_gross=D(20000)), D(21200))
        self.assertEqual(amount('ID', 'single', [66], {'government_pension': {'primary': 60000}}, 90000, ss_gross=D(20000)), D(28216))


class RealDollars(unittest.TestCase):
    def test_a_price_level_divides_the_statutory_amounts(self):
        # New York: 20,000 per person in nominal dollars; at a price level of 2 the amount in the engine's real dollars is 10,000
        s = {'private_pension': {'primary': 30000}}
        self.assertEqual(amount('NY', 'single', [70], s, 50000, limit_divisor=D(2)), D(10000))
        # Rhode Island: the AGI limit 107,000 also shrinks: 110,000 real dollars at level 2 is 220,000 nominal, above the limit
        self.assertEqual(amount('RI', 'single', [67], {'private_pension': {'primary': 70000}}, 53000, limit_divisor=D(2)), D(25000))
        self.assertEqual(amount('RI', 'single', [67], {'private_pension': {'primary': 70000}}, 54000, limit_divisor=D(2)), 0)


class OwnersUnknown(unittest.TestCase):
    def test_a_household_stream_pools_the_caps_of_the_eligible_people_and_says_so(self):
        r = ex('AZ', 'mfj', [66, 64], {'government_pension': {'household': 9000}}, 90000)
        self.assertEqual(r['amount'], D(5000))
        self.assertIn('retirement_owner_unknown_pooled', [a['code'] for a in r['assumptions']])

    def test_states_without_a_rule_exclude_nothing_and_say_why(self):
        for st in ('MA', 'MT', 'NC', 'TX'):
            self.assertEqual(amount(st, 'single', [70], {'private_pension': {'primary': 50000}}, 90000), 0)
        r = ex('OH', 'single', [70], {'private_pension': {'primary': 50000}}, 90000)
        self.assertIn('retirement_exclusion_partly_not_modelled', [a['code'] for a in r['assumptions']])

    def test_the_excluded_income_is_never_excluded_twice_and_never_exceeds_the_income(self):
        for st in RE.rules():
            r = ex(st, 'mfj', [70, 68], {'private_pension': {'primary': 5000}, 'ira': {'spouse': 4000}}, 60000)
            self.assertLessEqual(r['amount'], D(9000), st)


if __name__ == '__main__':
    unittest.main()

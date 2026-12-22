"""Round M-072 (23 Nov 2026): the Vermont / Minnesota pension statement PER STREAM.
A stream key may end in ':' + a client statement ('government_pension:service_without_social_security'); a layer that needs the statement reads only such streams.
Hand figures: Minnesota, single, age 70, federal AGI 60,000 (below the 86,410 start): the public-pension subtraction is the lesser of the income and 13,850.
Vermont, single, age 70, AGI 50,000 (below 55,000): the lesser of the income and 10,000 (less the Social Security exemption taken, here 0)."""
import unittest
from decimal import Decimal

from annual_tax.state_tax import retirement_exclusion as RX

TAG = 'service_without_social_security'
GOV = 'government_pension'
GOV_T = GOV + ':' + TAG


def run(state, fs, ages, streams, agi, **kw):
    return RX.retirement_exclusion(state, fs, [{'age': a} for a in ages], streams, agi, **kw)


def layer(out, lid):
    return next(l['excluded'] for l in out['layers'] if l['id'] == lid)


class HandFigures(unittest.TestCase):
    def test_minnesota_only_the_flagged_pension_counts(self):
        s = {GOV: {'primary': '30000'}, GOV_T: {'primary': '10000'}}
        self.assertEqual(layer(run('MN', 'single', [70], s, 60000), 'mn_public'), Decimal(10000))          #  with the household statement: min(40,000, 13,850) = 13,850 (the overstatement)

    def test_minnesota_the_cap_is_applied_once_to_what_the_layer_reads(self):
        s = {GOV: {'primary': '5000'}, GOV_T: {'primary': '9000', 'spouse': '9000'}}
        out = run('MN', 'mfj', [70, 68], s, 60000)
        self.assertEqual(layer(out, 'mn_public'), Decimal(18000))                                            # the cap of a joint return is 27,690: 18,000 of flagged pension is under it

    def test_vermont(self):
        s = {GOV: {'primary': '12000'}, GOV_T: {'primary': '4000'}}
        self.assertEqual(run('VT', 'single', [70], s, 50000)['amount'], Decimal(4000))                       #  with the household statement: min(16,000, 10,000) = 10,000

    def test_nothing_flagged_nothing_excluded_and_the_old_flag_is_kept(self):
        out = run('MN', 'single', [70], {GOV: {'primary': '30000'}}, 60000)
        self.assertEqual(out['amount'], Decimal(0))
        self.assertIn('retirement_layer_needs_client_statement', [a['code'] for a in out['assumptions']])

    def test_the_caller_statement_for_the_whole_return_still_works(self):
        out = run('MN', 'single', [70], {GOV: {'primary': '30000'}}, 60000, statements=(TAG,))
        self.assertEqual(layer(out, 'mn_public'), Decimal(13850))


class ToTheCentAgainstV10(unittest.TestCase):
    """no flagged pension =  without the statement; every government pension flagged =  with the statement for the return; in all 51 jurisdictions, three filing situations and a spread of AGI"""
    KINDS = ('private_pension', 'ira', 'military_pension')

    def households(self):
        for fs, ages in (('single', [70]), ('mfj', [70, 66]), ('single', [58])):
            for agi in (20000, 60000, 90000, 140000, 400000):
                owners = ['primary'] if len(ages) == 1 else ['primary', 'spouse']
                base = {k: {o: '9000' for o in owners} for k in self.KINDS}
                gov = {o: '14000' for o in owners}
                yield fs, ages, agi, base, gov

    def test_every_state_nothing_flagged(self):
        for state in sorted(RX.rules()):
            for fs, ages, agi, base, gov in self.households():
                a = run(state, fs, ages, dict(base, **{GOV: gov}), agi)
                b = run(state, fs, ages, dict(base, **{GOV: gov}), agi, statements=())
                self.assertEqual((a['amount'], a['layers']), (b['amount'], b['layers']), state)

    def test_every_state_all_flagged_equals_the_return_statement(self):
        for state in sorted(RX.rules()):
            for fs, ages, agi, base, gov in self.households():
                tagged = run(state, fs, ages, dict(base, **{GOV_T: gov}), agi)
                legacy = run(state, fs, ages, dict(base, **{GOV: gov}), agi, statements=(TAG,))
                self.assertEqual(tagged['amount'], legacy['amount'], (state, fs, agi))
                self.assertEqual([(l['id'], l['excluded']) for l in tagged['layers']], [(l['id'], l['excluded']) for l in legacy['layers']], (state, fs, agi))

    def test_a_mixed_household_is_between_the_two(self):
        for state in ('VT', 'MN'):
            for fs, ages, agi, base, gov in self.households():
                none = run(state, fs, ages, dict(base, **{GOV: gov}), agi)['amount']
                allf = run(state, fs, ages, dict(base, **{GOV_T: gov}), agi)['amount']
                half = {o: str(Decimal(v) / 2) for o, v in gov.items()}
                mixed = run(state, fs, ages, dict(base, **{GOV: half, GOV_T: half}), agi)['amount']
                self.assertTrue(none <= mixed <= allf, (state, fs, agi, none, mixed, allf))


if __name__ == '__main__':
    unittest.main()

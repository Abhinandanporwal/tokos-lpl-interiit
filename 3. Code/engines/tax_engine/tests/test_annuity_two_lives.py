""" (1 Dec 2026): non-qualified annuity payments over TWO lives from IRS Publication 939 Table VI.
The table file (TAX_DATA_STANDARD/tables/annuity_table_vi_two_lives.csv) was read from the saved IRS PDF; its SOURCE.json holds the edition, pages and SHA-256 of the PDF and of the file.
What is tested: the publication's own worked example (ages 70 and 67 -> 22.0, spouse multiple 6.0), symmetry, the floor (never below the longer single life), the exclusion ratio of equal and of different survivor payments,
the refusals (second age missing, ages outside 5 to 115, a changed table), and that one-life payments are unchanged.
Run: python -m unittest tests.test_annuity_two_lives
"""
from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from annual_tax import annuity as A
from annual_tax.policy import Policy
from tests.test_team1_delivery_c import ann, run, by_type, CTX

D = Decimal
ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'TAX_DATA_STANDARD'


def pay(**f):
    base = dict(amount_received='12000', annual_payment_at_start='12000', age_at_annuity_start=70, age_second_life=67, lives=2,
                investment_in_contract_at_start='200000', excluded_in_prior_years='0')
    return ann('annuity_payment', **{**base, **f})


@unittest.skipUnless(DATA.exists(), 'TAX_DATA_STANDARD not present')
class TwoLives(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pol = Policy(DATA)

    def test_the_publications_worked_example_ages_70_and_67(self):
        """Pub 939, 'Different payments to survivor', Example 1: Table VI for 70 and 67 = 22.0, Table V for 70 = 16.0, so the spouse's multiple is 6.0."""
        self.assertEqual(A.two_life_multiple(self.pol, 70, 67), D('22.0'))
        self.assertEqual(A.table_v_multiple(self.pol, 70), D('16.0'))
        self.assertEqual(A.two_life_multiple(self.pol, 70, 67) - A.table_v_multiple(self.pol, 70), D('6.0'))

    def test_the_publications_example_with_different_survivor_payments(self):
        """$500 a month for the first life, $350 a month for the survivor: expected return 6000 x 16.0 + 4200 x 6.0 = 121,200 (the figure Pub 939 prints in its exclusion example 2)."""
        r = by_type(run([pay(annual_payment_at_start='6000', survivor_annual_payment='4200', amount_received='6000', investment_in_contract_at_start='62712')], rules=self.pol))['annuity_payment']
        self.assertEqual(r['expected_return'], D('121200'))
        self.assertEqual(r['inclusion_status'], 'exclusion_ratio_two_lives_table_vi')
        self.assertEqual(round(r['exclusion_ratio'], 3), D('0.517'))                   # 62,712 / 121,200 = 51.7% as printed
        self.assertEqual(round(r['nontaxable_amount'], 0), D('3105'))                  # 51.7% of 6,000 (the publication rounds the percentage first: 3,102)

    def test_equal_payments_use_the_table_vi_multiple_directly(self):
        r = by_type(run([pay()], rules=self.pol))['annuity_payment']
        self.assertEqual(r['expected_return_multiple'], D('22.0'))
        self.assertEqual(r['expected_return'], D('264000.0'))
        self.assertEqual(round(r['exclusion_ratio'], 4), round(D('200000') / D('264000'), 4))

    def test_survivor_payment_equal_to_the_first_is_the_same_as_none(self):
        a = by_type(run([pay(survivor_annual_payment='12000')], rules=self.pol))['annuity_payment']
        b = by_type(run([pay()], rules=self.pol))['annuity_payment']
        self.assertEqual((a['expected_return'], a['amount']), (b['expected_return'], b['amount']))

    def test_the_table_is_symmetric_in_the_two_ages(self):
        for a, b in ((60, 75), (35, 90), (5, 115), (67, 70)):
            self.assertEqual(A.two_life_multiple(self.pol, a, b), A.two_life_multiple(self.pol, b, a))

    def test_never_below_the_longer_single_life(self):
        for a in range(5, 116, 5):
            for b in range(5, 116, 5):
                joint = A.two_life_multiple(self.pol, a, b)
                self.assertGreaterEqual(joint, max(A.table_v_multiple(self.pol, a), A.table_v_multiple(self.pol, b)) - D('0.05'), (a, b))

    def test_the_multiple_does_not_rise_with_age_except_the_one_printed_quirk(self):
        rises = [(a, b) for a in range(5, 116) for b in range(6, 116)
                 if A.two_life_multiple(self.pol, a, b) > A.two_life_multiple(self.pol, a, b - 1)]
        self.assertEqual(sorted(rises), [(63, 113)], rises[:6])        # (113, 63) steps along the other axis: its row is the mirror, so only one pair shows as a rise here

    def test_second_age_missing_is_refused_not_guessed(self):
        r = run([pay(age_second_life=None)], rules=self.pol).characterized_income[0]
        self.assertEqual((r['inclusion_status'], r['reason']), ('unsupported', 'annuity_second_age_missing'))

    def test_ages_outside_the_table_are_refused(self):
        r = run([pay(age_second_life=4)], rules=self.pol).characterized_income[0]
        self.assertEqual(r['reason'], 'annuity_two_life_table_unavailable')

    def test_three_lives_stay_unsupported(self):
        r = run([pay(lives=3)], rules=self.pol).characterized_income[0]
        self.assertEqual(r['reason'], 'annuity_joint_life_not_supported')

    def test_one_life_payments_are_unchanged(self):
        r = by_type(run([pay(lives=1, age_second_life=None, age_at_annuity_start=65)], rules=self.pol))['annuity_payment']
        self.assertEqual((r['expected_return_multiple'], r['inclusion_status']), (D('20.0'), 'exclusion_ratio_single_life_table_v'))

    def test_a_changed_table_is_not_used(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            shutil.copytree(DATA / 'tables', tmp / 'tables')
            f = tmp / 'tables' / A.TABLE_VI_FILE
            text = f.read_text(encoding='utf-8')
            old, new = '67,70,22.0', '67,70,23.0'
            self.assertEqual(text.count(old), 1)
            f.write_text(text.replace(old, new), encoding='utf-8')
            class P:
                root = tmp
            A._TABLE_VI_CACHE.pop(str(tmp / 'tables' / A.TABLE_VI_FILE), None)
            self.assertIsNone(A.two_life_multiple(P(), 70, 67))                        # its checksum no longer matches the SOURCE.json
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_a_provider_without_a_data_folder_gives_none(self):
        class P:
            pass
        self.assertIsNone(A.two_life_multiple(P(), 70, 67))

    def test_the_source_record_names_the_edition_and_checksums(self):
        meta = json.loads((DATA / 'tables' / 'annuity_table_vi_two_lives.SOURCE.json').read_text(encoding='utf-8'))
        self.assertIn('Rev. December 2025', meta['source'])
        self.assertEqual(len(meta['pdf_sha256']), 64)
        self.assertEqual(len(meta['file_sha256']), 64)


from tests.test_review_attestations import Base, hh  # noqa: E402


class TwoLivesThroughTheRealEntryPoint(Base):
    """The engine's own policy (not a Policy built by the test) and the whole-run entry point run_annual_federal: the table must be reachable there too."""

    def run_event(self, **extra):
        from annual_tax.event_adapter import context_for_engine, run_annual_federal
        h = hh(self.engine)
        h['coverage']['accounts'] = ['acct-a', 'IRA', 'ANN']
        ctx = context_for_engine(self.engine, 2026, law_year=2026, dollar_basis='nominal_usd')
        ev = {'event_id': 'p', 'event_type': 'annuity_payment', 'owner_id': 'owner-a', 'account_id': 'ANN', 'effective_date': '2026-06-01', 'amount_received': '12000',
              'annual_payment_at_start': '12000', 'age_at_annuity_start': 70, 'age_second_life': 67, 'lives': 2, 'investment_in_contract_at_start': '200000', 'excluded_in_prior_years': '0'}
        ev.update(extra)
        return json.dumps(run_annual_federal({'lots': []}, [ev], ctx, h, self.engine), default=str)

    def test_a_two_life_payment_is_taxed_through_run_annual_federal(self):
        out = self.run_event()
        self.assertIn('2909.0909', out)                                   # 12,000 - 12,000 x 200,000 / (12,000 x 22.0)
        self.assertNotIn('annuity_two_life_table_unavailable', out)

    def test_without_the_second_age_the_real_entry_point_refuses_too(self):
        out = self.run_event(age_second_life=None)
        self.assertIn('annuity_second_age_missing', out)


if __name__ == '__main__':
    unittest.main()

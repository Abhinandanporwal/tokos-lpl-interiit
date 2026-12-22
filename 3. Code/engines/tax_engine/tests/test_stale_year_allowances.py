"""Age/blindness allowances taken from an OLDER tax year, flagged (18 Nov 2026).

Rule (the user, 18 Nov, and the data package's own convention "2026 where an official 2026 document exists, otherwise the latest earlier year, flagged"): take the latest figure whatever its year and say
which year it is from. An earlier cutoff in the loader rejected anything older than 2024 (Georgia 2023, Nebraska 2018); it is gone.

Hand arithmetic, from the cited rows (L-B0154-V00159 Georgia additional standard deduction age 65 or blind 1,300, tax year 2023, tier 3; L-B0343-V00342 /  Nebraska 1,600 single and 1,300 married joint, tax year 2018, tier 3)
and the state's own 2026 rates in the dataset: Georgia is a flat 4.99%; Nebraska's top band is 4.55%.
"""
import json
import subprocess
import sys
import unittest
from decimal import Decimal as D
from pathlib import Path

from tests.test_age65_allowances import run

ENGINE = Path(__file__).resolve().parent.parent


class StaleYearFigures(unittest.TestCase):
    def test_georgia_2023_figure_is_used(self):
        # single, AGI 100,000, standard deduction 15,000: taxable 85,000 x 4.99% = 4,241.50. One box: 85,000 - 1,300 = 83,700 x 4.99% = 4,176.63. The saving is 1,300 x 4.99% = 64.87.
        none, one, two = run('GA', 100000, 0), run('GA', 100000, 1), run('GA', 100000, 2)
        self.assertEqual(none['income_tax_after_credits'], D('4241.5'))
        self.assertEqual(one['income_tax_after_credits'], D('4176.63'))
        self.assertEqual(none['income_tax_after_credits'] - one['income_tax_after_credits'], D('64.87'))
        self.assertEqual(two['taxable_income'], D('82400'))                                   # two boxes (65 and blind): 85,000 - 2 x 1,300
        for status in ('mfj', 'mfs', 'hoh', 'single'):
            self.assertEqual(run('GA', 100000, 1, filing=status)['status'], 'provisional', status)

    def test_nebraska_2018_figures_are_used(self):
        # single, AGI 100,000: standard deduction 8,850 -> taxable 91,150; one box 1,600 -> 89,550. The top band is 4.55%: the saving is 1,600 x 4.55% = 72.80 (two boxes 145.60)
        none, one, two = run('NE', 100000, 0), run('NE', 100000, 1), run('NE', 100000, 2)
        self.assertEqual(one['taxable_income'], D('89550'))
        self.assertEqual(none['income_tax_after_credits'] - one['income_tax_after_credits'], D('72.8'))
        self.assertEqual(none['income_tax_after_credits'] - two['income_tax_after_credits'], D('145.6'))
        # married joint, AGI 300,000 (far into the top band): one box 1,300 x 4.55% = 59.15
        a, b = run('NE', 300000, 0, filing='mfj'), run('NE', 300000, 1, filing='mfj')
        self.assertEqual(a['income_tax_after_credits'] - b['income_tax_after_credits'], D('59.15'))

    def test_the_year_travels_with_the_result(self):
        for state, year in (('GA', '2023'), ('NE', '2018')):
            text = json.dumps(run(state, 100000, 1), default=str)
            self.assertIn('tax year ' + year, text, state)
            self.assertIn('not 2026 law', text, state)
            self.assertIn('the year travels with the result', text, state)

    def test_no_obsolete_cutoff_note_contradicts_the_figure(self):
        for state in ('GA', 'NE'):
            self.assertNotIn('two years older', json.dumps(run(state, 100000, 1), default=str), state)
        data = (ENGINE / 'annual_tax' / 'state_tax' / 'data' / 'state_income_tax_2026.json').read_text(encoding='utf-8')
        self.assertNotIn('more than two years older than 2026', data)

    def test_the_loader_has_nothing_left_to_apply(self):
        # --check returns 0 when every fill the loader would make is already in the dataset (idempotence); it needs the frozen tax package, present in this copy
        tool = ENGINE / 'tools' / 'apply_final_state_data.py'
        done = subprocess.run([sys.executable, '-I', str(tool), '--check'], cwd=str(ENGINE), capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stdout[-400:] + done.stderr[-400:])

    def test_the_loader_no_longer_rejects_by_age(self):
        text = (ENGINE / 'tools' / 'apply_final_state_data.py').read_text(encoding='utf-8')
        self.assertNotIn('more than two years older than 2026', text.split('older = ')[0].split('def additions')[-1] if 'older = ' in text else text)
        self.assertIn('applied as the latest available figure, flagged', text)


if __name__ == '__main__':
    unittest.main()

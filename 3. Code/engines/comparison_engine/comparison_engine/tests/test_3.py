""": one meaning of running out (the first year with unpaid spending) and the payback age, paired by path."""
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from cmpengine import metrics as M  # noqa: E402


def row(path, year, age, wealth, short=0.0, deferred=0.0):
    return {"path": path, "year": year, "age_primary": age, "phase": "withdrawing", "wealth_end": wealth, "shortfall": short,
            "balance_tax_deferred": deferred, "target_amount_after_tax": 100.0, "tax_total": 0.0, "costs": 0.0}


class RunningOut(unittest.TestCase):
    def test_an_empty_account_that_still_pays_is_not_running_out(self):
        # the account is empty from age 81, but an income rider or Social Security pays the spending: no year is short
        rows = [row(0, 2027 + i, 80 + i, 1000.0 if i == 0 else 0.0) for i in range(5)]
        pp = M._per_path(rows, 65)
        self.assertIsNone(pp[0]["depletion_age"])
        self.assertTrue(pp[0]["funded"])

    def test_the_first_unpaid_year_is_the_age_it_runs_out(self):
        rows = [row(0, 2027 + i, 80 + i, 500.0, short=(40.0 if i >= 2 else 0.0)) for i in range(5)]
        pp = M._per_path(rows, 65)
        self.assertEqual(pp[0]["depletion_age"], 82)
        self.assertFalse(pp[0]["funded"])

    def test_cents_are_not_a_shortfall(self):
        rows = [row(0, 2027 + i, 80 + i, 500.0, short=0.4) for i in range(3)]
        self.assertIsNone(M._per_path(rows, 65)[0]["depletion_age"])


class Payback(unittest.TestCase):
    @staticmethod
    def pp(series):
        return {p: {"_shared": {"wealth_by_age_after_tax": dict(zip((60, 61, 62, 63), ws))}} for p, ws in enumerate(series)}

    def test_pays_back_when_the_median_lead_turns_and_stays_positive(self):
        ci = self.pp([(100, 100, 100, 100)] * 3)
        pi = self.pp([(95, 99, 101, 104), (96, 98, 102, 103), (97, 101, 100, 105)])     # median difference: -4, -1, +1, +4
        r = M._break_even(ci, pi, [0, 1, 2], 59.5)
        self.assertEqual(r["wealth_difference_by_age"]["middle"], [-4.0, -1.0, 1.0, 4.0])
        self.assertEqual(r["break_even_age"], 62)
        self.assertEqual(r["break_even_years"], 2.5)

    def test_a_lead_that_is_lost_again_is_not_a_payback(self):
        ci = self.pp([(100, 100, 100, 100)])
        pi = self.pp([(101, 102, 99, 101)])
        self.assertEqual(M._break_even(ci, pi, [0], 59)["break_even_age"], 63)

    def test_never_pays_back(self):
        ci = self.pp([(100, 100, 100, 100)])
        pi = self.pp([(90, 91, 92, 93)])
        r = M._break_even(ci, pi, [0], 59)
        self.assertIsNone(r["break_even_age"])
        self.assertIsNone(r["break_even_years"])

    def test_no_cost_and_ahead_from_the_start(self):
        ci = self.pp([(100, 100, 100, 100)])
        pi = self.pp([(100, 101, 102, 103)])
        self.assertEqual(M._break_even(ci, pi, [0], 59)["break_even_age"], 60)


if __name__ == "__main__":
    unittest.main()

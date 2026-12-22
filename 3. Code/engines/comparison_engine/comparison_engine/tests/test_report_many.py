""": the HTML report no longer crashes when a client has more than 5 candidates (SERIES had 5 colours;  stopped with IndexError
on a client with 6 portfolios, comparison.json saved but no report). The fixture is a real comparison.json (5 candidates, SYNTHETIC client); the test adds more."""
import copy
import json
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from cmpengine import report_html  # noqa: E402

FIXTURE = HERE / "fixtures" / "comparison_5_candidates.json"


def many(n):
    out = json.loads(FIXTURE.read_text(encoding="utf-8"))
    cands = out["candidates"]
    k = 0
    while len(cands) < n:
        c = copy.deepcopy(cands[k % 5])
        c["label"] = "%s (copy %d)" % (c["label"], len(cands))
        cands.append(c)
        k += 1
    return out


class ManyCandidates(unittest.TestCase):
    def test_series_helper_wraps(self):
        self.assertEqual(len(report_html.SERIES), 8)
        self.assertEqual(report_html.ser(0), "ci")
        self.assertEqual(report_html.ser(8), "ci")
        self.assertEqual(report_html.ser(13), report_html.SERIES[13 % 8])

    def test_five_six_eight_and_eleven_candidates_render(self):
        for n in (5, 6, 8, 11):
            out = many(n)
            self.assertEqual(len(out["candidates"]), n)
            html = report_html.render(out)
            self.assertGreater(len(html), 10000, n)
            self.assertIn("--s5:", html)                       # the palette carries the extra colours in light and dark
            self.assertIn("--s7:", html)

    def test_six_candidates_use_the_new_colours(self):
        html = report_html.render(many(6))
        self.assertIn("var(--s5)", html)


if __name__ == "__main__":
    unittest.main()

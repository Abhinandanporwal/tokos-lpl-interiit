""" (3 Dec 2026): families of near-identical flags are collapsed into one message; everything else is untouched.
Run from the project folder:  python -B -m unittest discover -s tests -p test_flag_summary.py"""
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from retirement import flag_summary as F  # noqa: E402


class Collapse(unittest.TestCase):
    def test_a_family_of_twenty_or_more_becomes_one_message(self):
        fam = ["state tax of PA: the exclusion was applied (%d.5; status modelled) (V8)" % i for i in range(F.FAMILY)]
        out = F.collapse_flags(sorted(fam + ["a unique flag"]))
        self.assertEqual(out, sorted(["a unique flag", "state tax of PA: the exclusion was applied (#; status modelled) (V#)" + F.SUFFIX]))

    def test_fewer_than_twenty_stay_as_they_are(self):
        few = ["account A%d is held level (V9)" % i for i in range(F.FAMILY - 1)]
        self.assertEqual(F.collapse_flags(sorted(few)), sorted(few))

    def test_the_same_family_from_two_chunks_gives_the_same_message(self):
        a = ["note (%d)" % i for i in range(0, 30)]
        b = ["note (%d)" % i for i in range(100, 140)]
        self.assertEqual(F.collapse_flags(sorted(a)), F.collapse_flags(sorted(b)))

    def test_messages_the_readers_look_for_survive(self):
        flags = ["state tax is not computed for 2031 (the state refused)", "federal AGI was used as the start of the state's own base (approximation)"]
        self.assertEqual(F.collapse_flags(sorted(flags)), sorted(flags))

    def test_chunks_merged_first_and_collapsed_once_equal_the_whole_run(self):
        """the comparison engine runs the paths in chunks: with AT_SOURCE off each chunk returns its raw messages, the merge is collapsed once and equals the collapse of one run over all paths, whatever the chunk size"""
        whole = ["state tax of PA: the exclusion was applied (%d.0) in year %d on path %d" % (1000 + i, 2030 + i % 20, i) for i in range(300)] + ["a unique note 7"]
        want = F.collapse_flags(sorted(whole))
        old = F.AT_SOURCE
        try:
            F.AT_SOURCE = False
            for size in (1, 3, 5, 19, 40, 300):
                merged = set()
                for i in range(0, len(whole), size):
                    merged.update(F.at_source(sorted(whole[i:i + size])))
                self.assertEqual(F.collapse_flags(sorted(merged)), want, size)
            F.AT_SOURCE = True
            self.assertEqual(F.at_source(sorted(whole)), want)
        finally:
            F.AT_SOURCE = old

    def test_empty(self):
        self.assertEqual(F.collapse_flags([]), [])


if __name__ == "__main__":
    unittest.main()

""" (2 Dec 2026): the required-withdrawal start age is ONE rule in four engines. This test is the one that would have caught the old differences (retirement 73 for people born 1950 or earlier, the tax engine 73 for everyone).
It needs the four engine folders side by side: the newest retirement_engine_V*, tax_engine_V*, optimiser_transition_engine_V* (the folders of one assembled set, for example `loop/v32_work/pkg4/`). Give their parent folder in
LPL_RMD_TREES (default: the folder two levels above this pipeline folder); without them the test is skipped.
    LPL_RMD_TREES=<folder> python -m unittest pipeline.test_rmd_parity        (from the folder that holds pipeline/)"""
import datetime as dt
import hashlib
import importlib.util
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(os.environ.get("LPL_RMD_TREES") or Path(__file__).resolve().parents[2])
def newest(prefix):
    """the folder of the highest version number of this engine in ROOT (,...), so that the test follows the versions"""
    found = sorted((p for p in ROOT.glob(prefix + "_V*") if p.is_dir()), key=lambda p: int(p.name.rsplit("_V", 1)[1]))
    return found[-1] if found else ROOT / (prefix + "_V0")


COPIES = {
    "retirement": newest("retirement_engine") / "retirement",
    "tax": newest("tax_engine") / "annual_tax",
    "transition": newest("optimiser_transition_engine") / "engines" / "transition" / "src" / "transition",
    "optimiser": newest("optimiser_transition_engine") / "engines" / "optimiser" / "optengine" / "lib",
}
BOUNDARY = ["1949-06-30", "1949-07-01", "1950-12-31", "1951-01-01", "1958-12-31", "1959-01-01", "1959-12-31", "1960-01-01"]
EXPECT_AGE = [72, 72, 72, 73, 73, 73, 73, 75]


def law(d: dt.date):
    """independent statement of the rule (26 CFR 1.401(a)(9)-2(b)(2); 1959 assumed 73): the age used by the engines and whether it is an assumption"""
    if d < dt.date(1949, 7, 1):
        return 72, True
    if d <= dt.date(1950, 12, 31):
        return 72, False
    if d.year <= 1958:
        return 73, False
    if d.year == 1959:
        return 73, True
    return 75, False


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, str(path))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def norm(b: bytes) -> bytes:
    return b.replace(b"\r\n", b"\n")


@unittest.skipUnless(all((p / "rmd_rule.py").exists() for p in COPIES.values()), "the four engine folders are not side by side (set LPL_RMD_TREES)")
class RmdParity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = {k: load(p / "rmd_rule.py", "rmd_rule_" + k) for k, p in COPIES.items()}

    def test_the_four_copies_are_the_same_file_and_match_their_checksum(self):
        sums = {k: hashlib.sha256(norm((p / "rmd_rule.py").read_bytes())).hexdigest() for k, p in COPIES.items()}
        self.assertEqual(len(set(sums.values())), 1, sums)
        for k, p in COPIES.items():
            self.assertEqual((p / "rmd_rule.sha256").read_text(encoding="utf-8").split()[0], sums[k], k)

    def test_boundary_birth_dates(self):
        for k, m in self.mod.items():
            self.assertEqual([m.start_age(d)[0] for d in BOUNDARY], EXPECT_AGE, k)
            self.assertEqual([m.start_age(d)[2] for d in BOUNDARY], [True, False, False, False, False, True, True, False], k)       # the pre-1949 simplification and 1959 are flagged

    def test_every_birth_date_from_1945_to_2000_agrees_in_all_engines_and_with_the_law(self):
        d = dt.date(1945, 1, 1)
        n = 0
        while d <= dt.date(2000, 12, 31):
            want = law(d)
            for k, m in self.mod.items():
                a = m.start_age(d)
                self.assertEqual((a[0], a[2]), want, "%s %s" % (k, d))
            d += dt.timedelta(days=1)
            n += 1
        self.assertGreater(n, 20000)

    def test_first_rmd_years(self):
        for k, m in self.mod.items():
            self.assertEqual([m.first_rmd_year(x) for x in ("1951-03-01", "1958-12-31", "1959-06-01", "1960-01-01")], [2024, 2031, 2032, 2035], k)

    def test_the_engines_use_the_shared_rule_in_their_own_code(self):
        sys.path.insert(0, str(newest("retirement_engine")))
        try:
            from retirement import taxdata
            for d, age in zip(BOUNDARY, EXPECT_AGE):
                self.assertEqual(taxdata.rmd_rule(dt.date.fromisoformat(d))["age"] if isinstance(taxdata.rmd_rule(dt.date.fromisoformat(d)), dict) else taxdata.rmd_rule(dt.date.fromisoformat(d))[0], age, d)
        except ImportError as e:                                              # the retirement engine needs numpy and the tax engine: skip if this environment lacks them
            self.skipTest(str(e))
        finally:
            sys.path.remove(str(newest("retirement_engine")))


if __name__ == "__main__":
    unittest.main()

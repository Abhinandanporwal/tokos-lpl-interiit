"""Run ONE engine tree's unittest suite from its root and write every test's outcome as JSON (used by the Param tax-suite job, option 2 of 20 Nov: did the privacy scrub change any test result?).

    python tax_suite_runner.py ROOT OUT.json [--start tests] [--pattern test_*.py] [--top root|none] [--pythonpath REL...]

Default discovery is `unittest discover -s tests -t.` from ROOT (the same call for every tree, so the before and after trees are treated alike).  `--top none` = unittest's own default (modules imported by bare name, as the
transition engine's tests expect: `PYTHONPATH=src python -m unittest discover -s tests`).  Outcomes per test id: ok / fail / error / skip / xfail / xpass; a failed subTest is
recorded under its own id.  Always exits 0: the result is in the JSON, not in the exit status."""
from __future__ import annotations

import json
import os
import platform
import subprocess
import sys
import time
import unittest


class Rec(unittest.TextTestResult):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.rec = {}

    def _put(self, test, kind, msg=""):
        self.rec[test.id()] = [kind, (msg or "")[-1500:]]

    def addSuccess(self, test):
        super().addSuccess(test)
        self._put(test, "ok")

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self._put(test, "fail", self._exc_info_to_string(err, test))

    def addError(self, test, err):
        super().addError(test, err)
        self._put(test, "error", self._exc_info_to_string(err, test))

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self._put(test, "skip", reason)

    def addExpectedFailure(self, test, err):
        super().addExpectedFailure(test, err)
        self._put(test, "xfail")

    def addUnexpectedSuccess(self, test):
        super().addUnexpectedSuccess(test)
        self._put(test, "xpass")

    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        if err is not None:
            kind = "fail" if issubclass(err[0], test.failureException) else "error"
            self._put(subtest, kind, self._exc_info_to_string(err, test))


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("root")
    ap.add_argument("out")
    ap.add_argument("--start", default="tests", help="start folder of the discovery, relative to ROOT")
    ap.add_argument("--pattern", default="test_*.py")
    ap.add_argument("--top", choices=("root", "none"), default="root", help="root = top-level dir ROOT (tests imported as tests.test_x); none = unittest's default (the start folder)")
    ap.add_argument("--pythonpath", action="append", default=[], help="extra sys.path entry, relative to ROOT (repeatable)")
    ap.add_argument("--test", action="append", default=[], help="run only this dotted test name, e.g. test_engine.PropertyTests.test_determinism (repeatable); the start folder is put on sys.path")
    a = ap.parse_args()
    root, out = os.path.abspath(a.root), a.out
    os.chdir(root)
    sys.path.insert(0, root)
    for p in a.pythonpath:
        sys.path.insert(0, os.path.abspath(os.path.join(root, p)))
    info = {"python": sys.version.split()[0], "platform": platform.platform(), "root_name": os.path.basename(root), "start": a.start, "top": a.top, "pythonpath": a.pythonpath}
    for mod in ("jsonschema", "numpy", "scipy"):
        try:
            m = __import__(mod)
            info[mod] = getattr(m, "__version__", "?")
        except Exception as e:  # noqa: BLE001
            info[mod] = "unavailable: " + repr(e)
    try:
        info["git"] = subprocess.run(["git", "--version"], capture_output=True, text=True, timeout=30).stdout.strip() or "no output"
    except Exception as e:  # noqa: BLE001
        info["git"] = "unavailable: " + repr(e)
    t0 = time.time()
    if a.test:
        sys.path.insert(0, os.path.abspath(a.start))
        suite = unittest.defaultTestLoader.loadTestsFromNames(a.test)
    else:
        suite = unittest.defaultTestLoader.discover(a.start, pattern=a.pattern, top_level_dir="." if a.top == "root" else None)
    res = unittest.TextTestRunner(stream=sys.stderr, verbosity=1, resultclass=Rec).run(suite)
    rep = {"info": info, "seconds": round(time.time() - t0, 1), "tests_run": res.testsRun, "outcomes": res.rec,
           "counts": {k: sum(1 for v in res.rec.values() if v[0] == k) for k in ("ok", "fail", "error", "skip", "xfail", "xpass")}}
    with open(out, "w", encoding="utf-8") as f:
        json.dump(rep, f)
    print("RESULT", json.dumps({"tests_run": rep["tests_run"], **rep["counts"], "seconds": rep["seconds"]}), flush=True)


if __name__ == "__main__":
    main()

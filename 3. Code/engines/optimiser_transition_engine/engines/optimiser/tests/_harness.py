"""Minimal test runner (the team's tests are plain scripts printing PASS / FAIL; no pytest dependency).

In a test module:  from _harness import raises, skip, run_tests... if __name__ == "__main__": run_tests(globals)
A test function may take `tmp_path` (a fresh temporary folder). Exit code 1 if any test fails.
"""
from __future__ import annotations

import inspect
import sys
import tempfile
import time
import traceback
from contextlib import contextmanager
from pathlib import Path


class Skip(Exception):
    pass


def skip(reason: str):
    raise Skip(reason)


@contextmanager
def raises(exc):
    try:
        yield
    except exc:
        return
    raise AssertionError(f"expected {exc.__name__}")


def run_tests(ns: dict) -> None:
    tests = [(n, f) for n, f in ns.items() if n.startswith("test_") and callable(f)]
    fails = skips = 0
    for s in (sys.stdout, sys.stderr):      # a failure text with a non-ASCII letter (a strategy label) must not crash the report
        try:
            s.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    for name, f in tests:
        t0 = time.time()
        try:
            if "tmp_path" in inspect.signature(f).parameters:
                with tempfile.TemporaryDirectory() as d:
                    f(Path(d))
            else:
                f()
            print(f"PASS {name} ({time.time() - t0:.1f} s)")
        except Skip as e:
            skips += 1
            print(f"SKIP {name}: {e}")
        except Exception:   # noqa: BLE001  (report every failure, keep going)
            fails += 1
            print(f"FAIL {name}\n{traceback.format_exc()}")
    # skips are counted as passed in the prefix (run_all_gates greps it) but named, so an all-skipped file is not read as proof
    print(f"{len(tests) - fails}/{len(tests)} passed" + (f" ({skips} SKIPPED: nothing was checked by those)" if skips else ""))
    sys.exit(1 if fails else 0)

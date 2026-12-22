"""Run the offline suite. Prints a summary to stdout and writes nothing by default.

Usage: python -B tools/run_tests.py [--out PATH]
Pass --out to save the machine-readable result. An existing file is never replaced unless --overwrite is also given,
so an earlier record cannot be lost by accident.
"""
from pathlib import Path
import argparse
import json
import sys
import unittest
parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
parser.add_argument('--out', help='write the JSON result to this path')
parser.add_argument('--overwrite', action='store_true', help='allow --out to replace an existing file')
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
suite = unittest.defaultTestLoader.discover(str(root/'tests'))
class RecordedResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.executed = []
    def startTest(self, test):
        self.executed.append(test.id())
        super().startTest(test)
result = unittest.TextTestRunner(verbosity=2, resultclass=RecordedResult).run(suite)
report = {'tests_run': result.testsRun, 'passed': result.testsRun-len(result.failures)-len(result.errors)-len(result.skipped)-len(result.expectedFailures),
          'failures':len(result.failures), 'errors':len(result.errors), 'skipped':len(result.skipped),
          'successful':result.wasSuccessful(), 'expected_failures':len(result.expectedFailures), 'unexpected_successes':len(result.unexpectedSuccesses),
          'executed':result.executed,
          'failed_tests':[test.id() for test,_ in result.failures],
          'error_tests':[test.id() for test,_ in result.errors],
          'coverage_limit':'Schema fragments, supplied-parameter boundaries and isolated orchestration probes only. No fabricated full client record or unverifiable annual golden result.',
          'unavailable_expected_result_cases':['actual tax-lot sales and wash-sale allocations','IRA pro-rata and Roth conversion events','full positive-tax state/local annual return','ACA reconciliation and annual Medicare enrollment','multiple interacting portfolio transactions']}
summary = {k: report[k] for k in ('tests_run', 'passed', 'failures', 'errors', 'skipped', 'expected_failures', 'unexpected_successes', 'successful')}
print('RESULT ' + json.dumps(summary))
if args.out:
    target = Path(args.out)
    if target.exists() and not args.overwrite:
        raise SystemExit('Refusing to replace existing ' + str(target) + '; choose another path or pass --overwrite')
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
raise SystemExit(0 if result.wasSuccessful() else 1)

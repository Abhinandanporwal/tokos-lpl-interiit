"""Person 3: the benchmark tool is deterministic and its correctness checksums guard the output of the whole slice.

If a checksum changes, the numbers produced for the benchmark workloads changed: find out why before updating it
(a deliberate policy or rule change is the only good reason). Timings themselves are never asserted.
"""
import importlib.util
import unittest
from pathlib import Path

from annual_tax.engine import AnnualTaxEngine

TOOL = Path(__file__).resolve().parents[1] / 'tools' / 'benchmark_tax_engine.py'
spec = importlib.util.spec_from_file_location('benchmark_tax_engine', TOOL)
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)


class BenchmarkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()

    def test_workloads_are_deterministic(self):
        self.assertEqual(bench.build_workload(3, 30), bench.build_workload(3, 30))
        opening, events, _ = bench.build_workload(20, 600)
        self.assertEqual((len(opening['lots']), len(events)), (20, 600))
        self.assertEqual(len({e['event_id'] for e in events}), 600)

    def test_checksums_are_stable_across_repeats_and_match_the_recorded_values(self):
        for name, expected in (('small', '006475d2aa91b67f'), ('medium', '38275074cf103bdf')):
            with self.subTest(workload=name):
                report = bench.run_workload(self.engine, name, 3, False)       # raises if repeats disagree
                self.assertEqual(report['checksum'], expected)
                self.assertEqual(report['result']['status'], 'provisional')
                self.assertGreater(report['stages']['event_processing']['median_ms'], 0)

    def test_statistics_helper(self):
        s = bench.stats([1.0, 2.0, 3.0, 4.0, 100.0])
        self.assertEqual((s['median_ms'], s['min_ms'], s['max_ms'], s['p95_ms']), (3.0, 1.0, 100.0, 100.0))


if __name__ == '__main__':
    unittest.main()

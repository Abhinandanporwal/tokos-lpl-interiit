"""Tests of the v3 policy load cache and lookup index (annual_tax/policy.py).  WRITTEN 20 Nov 2026 BEFORE THEY WERE RUN: see docs/CHANGES.md.

Run from the project folder:  python -B -m unittest tests.test_policy_2
The cache must change nothing the engine returns: a cached policy equals an uncached (v2) one, policies never share mutable rows, and a changed byte of a data file is always seen."""
import csv
import os
import shutil
import tempfile
import threading
import unittest
from pathlib import Path

from annual_tax import policy as policy_module
from annual_tax.engine import AnnualTaxEngine, source_root
from annual_tax.policy import Policy, PolicyError

DATA = source_root() / 'TAX_DATA_STANDARD'
COPY_DIRS = ('tables', 'evidence', 'schemas', 'coverage', 'reference', 'docs', 'verification')
COPY_FILES = ('00_TAX_DATA_GUIDE.md',)


def make_copy(dest: Path) -> Path:
    """a private copy of the data folder (without its archive) that a test may edit"""
    for name in COPY_DIRS:
        if (DATA / name).is_dir():
            shutil.copytree(DATA / name, dest / name)
    for name in COPY_FILES:
        shutil.copy2(DATA / name, dest / name)
    return dest


def scan(pol, **filters):
    rows = pol.rows
    for key, value in filters.items():
        rows = [r for r in rows if r.get(key) == value]
    return list(rows) if not filters else rows


class CacheEqualsV2(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cached = Policy(DATA, cache=True)
        cls.plain = Policy(DATA, cache=False)

    def test_tables_hashes_and_snapshot_are_identical(self):
        self.assertEqual(self.cached.rows, self.plain.rows)
        self.assertEqual(self.cached.law_index, self.plain.law_index)
        self.assertEqual(self.cached.law_text, self.plain.law_text)
        self.assertEqual(self.cached._hashes, self.plain._hashes)
        self.assertEqual(self.cached.snapshot(), self.plain.snapshot())
        self.assertEqual(list(self.cached._by_id), list(self.plain._by_id))

    def test_evidence_and_reference_are_identical(self):
        def outcome(pol, row):
            try:
                return ('ok', pol.evidence(row), pol.reference(row))
            except Exception as e:                                             # a row without the reference columns must fail the same way in both
                return ('error', type(e).__name__)
        for i in range(0, len(self.plain.rows), 997):
            self.assertEqual(outcome(self.cached, self.cached.rows[i]), outcome(self.plain, self.plain.rows[i]))
        self.assertEqual(self.cached._evidence, self.plain._evidence)

    def test_find_equals_the_linear_scan_with_the_same_row_objects(self):
        for f in ({'jurisdiction': 'FED'}, {'jurisdiction': 'FED', 'param': 'ss_base_amount'}, {'param': 'standard_deduction', 'filing_status': 'single'}, {'jurisdiction': 'ZZ'}, {}):
            got, want = self.cached.find(**f), scan(self.cached, **f)
            self.assertEqual(len(got), len(want), f)
            self.assertTrue(all(a is b for a, b in zip(got, want)), f)
            self.assertIsNot(got, self.cached.rows)

    def test_the_engine_snapshot_is_the_same_with_the_cache_on_and_off(self):
        self.assertEqual(AnnualTaxEngine(policy_cache=True).policy.snapshot(), AnnualTaxEngine(policy_cache=False).policy.snapshot())


class IsolationAndLaziness(unittest.TestCase):
    def test_policies_do_not_share_mutable_rows(self):
        a, b = Policy(DATA, cache=True), Policy(DATA, cache=True)
        self.assertIsNot(a.rows[0], b.rows[0])
        original = b.rows[0]['value_std']
        a.rows[0]['value_std'] = 'EDITED'
        col = next(iter(a.law_index[0]))
        a.law_index[0][col] = 'EDITED'
        self.assertEqual(b.rows[0]['value_std'], original)
        c = Policy(DATA, cache=True)                                           # a later policy sees the parsed original, not the edit
        self.assertEqual(c.rows[0]['value_std'], original)
        self.assertNotEqual(c.law_index[0][col], 'EDITED')

    def test_the_evidence_table_is_loaded_only_when_it_is_asked_for(self):
        p = Policy(DATA, cache=True)
        self.assertNotIn('_evidence_value', p.__dict__)
        p.evidence(p.rows[0])
        self.assertIn('_evidence_value', p.__dict__)

    def test_the_cache_switch_off_gives_the_v2_constructor(self):
        p = Policy(DATA, cache=False)
        self.assertIn('_evidence_value', p.__dict__)                           # eager, as in v2
        self.assertNotIn('_cache_key', p.__dict__)

    def test_the_environment_switch(self):
        old = os.environ.get('ANNUAL_TAX_POLICY_CACHE')
        os.environ['ANNUAL_TAX_POLICY_CACHE'] = '0'
        try:
            self.assertNotIn('_cache_key', Policy(DATA).__dict__)
        finally:
            if old is None:
                del os.environ['ANNUAL_TAX_POLICY_CACHE']
            else:
                os.environ['ANNUAL_TAX_POLICY_CACHE'] = old
        self.assertIn('_cache_key', Policy(DATA).__dict__)


class ChangedFilesAreSeen(unittest.TestCase):
    def test_a_one_byte_edit_with_the_same_size_and_timestamp_is_seen(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_copy(Path(tmp) / 'data')
            before = Policy(root, cache=True)
            path = root / 'tables' / 'rules_text.csv'
            raw = path.read_bytes()
            stat = path.stat()
            j = raw.find(b' the ', len(raw) // 2)
            if j < 0:
                j = raw.index(b' the ')                                         # none after the middle: use the first
            i = j + 1                                                           # the 't' of a word inside a text cell
            edited = bytearray(raw)
            edited[i] = ord('T')
            path.write_bytes(bytes(edited))
            os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))          # same size, same timestamp: only the content differs
            after = Policy(root, cache=True)
            self.assertNotEqual(before._hashes['tables/rules_text.csv'], after._hashes['tables/rules_text.csv'])
            self.assertNotEqual(before.snapshot()['snapshot_id'], after.snapshot()['snapshot_id'])
            self.assertEqual(after.rows, Policy(root, cache=False).rows)

    def test_an_invalid_table_is_refused_every_time_and_never_cached(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_copy(Path(tmp) / 'data')
            path = root / 'tables' / 'federal_facts.csv'
            with path.open(encoding='utf-8-sig', newline='') as stream:
                records = list(csv.reader(stream))                              # whole records: a quoted cell may contain line breaks
            records.append(records[1])                                          # the first fact repeated: a duplicate fact_id
            with path.open('w', encoding='utf-8', newline='') as stream:
                csv.writer(stream).writerows(records)
            for _ in range(2):
                with self.assertRaises(PolicyError):
                    Policy(root, cache=True)
                with self.assertRaises(PolicyError):
                    Policy(root, cache=False)

    def test_an_evidence_file_changed_after_loading_is_refused_when_it_is_first_used(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_copy(Path(tmp) / 'data')
            path = root / 'evidence' / 'evidence_taxteam_sources.csv'
            path.write_bytes(path.read_bytes() + bytes([10]))                    # a private content (a blank line is ignored by the CSV reader), so no other policy has parsed its evidence
            p = Policy(root, cache=True)
            path.write_bytes(path.read_bytes() + bytes([10]))                    # changed again AFTER loading
            with self.assertRaises(PolicyError):
                p.evidence(p.rows[0])


class ThreadsAndLimits(unittest.TestCase):
    def test_policies_built_in_threads_are_equal(self):
        results = []

        def work():
            results.append(Policy(DATA, cache=True).snapshot()['snapshot_id'])
        threads = [threading.Thread(target=work) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(results), 4)
        self.assertEqual(len(set(results)), 1)

    def test_the_cache_holds_a_bounded_number_of_parses(self):
        self.assertLessEqual(len(policy_module._PARSE_CACHE), policy_module._CACHE_MAX)


class IndexKeepsTheV2Contract(unittest.TestCase):
    def test_legacy_find_reflects_row_and_list_mutation(self):
        policy = Policy.__new__(Policy)
        first = {'jurisdiction': 'FED', 'param': 'rate', 'value': '1'}
        second = {'jurisdiction': 'IL', 'param': 'rate', 'value': '2'}
        policy.rows = [first, second]
        self.assertEqual(policy.find(jurisdiction='FED'), [first])
        first['jurisdiction'] = 'IL'
        policy.rows.append({'jurisdiction': 'FED', 'param': 'rate', 'value': '3'})
        self.assertEqual([r['value'] for r in policy.find(jurisdiction='FED')], ['3'])
        self.assertEqual([r['value'] for r in policy.find(jurisdiction='IL', param='rate')], ['1', '2'])
        self.assertEqual(len(policy.find()), 3)

    def test_a_swap_hands_out_the_scaled_copy_and_leaves_the_base_alone(self):
        pol = Policy(DATA, cache=True)
        row = pol.find(param='ss_base_amount')[0]
        key = {k: row[k] for k in ('param', 'jurisdiction', 'filing_status') if row.get(k) is not None}
        copy = dict(row, value_std='1.00')
        try:
            pol._swap, pol._swap_base = {id(row): copy}, pol.rows
            hit = [r for r in pol.find(**key) if r.get('fact_id') == row.get('fact_id')]
            self.assertTrue(hit and hit[0] is copy)
        finally:
            pol._swap = None
        again = [r for r in pol.find(**key) if r.get('fact_id') == row.get('fact_id')]
        self.assertTrue(again and again[0] is row)


if __name__ == '__main__':
    unittest.main()

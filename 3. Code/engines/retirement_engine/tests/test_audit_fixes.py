"""Tests of the fixes made after the two audits of  (design and code, 20 Nov 2026): cache, parallel, stock layer, contract check, bank lifecycle."""
import copy
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

import numpy as np

from retirement import path_bank as B
from retirement import path_generator as G

ROOT = pathlib.Path(__file__).resolve().parent.parent
CASE5 = ROOT / "test_cases" / "case_5_rich_single_concentrated_stocks"


def _case5():
    return json.loads((CASE5 / "ci.json").read_text(encoding="utf-8")), json.loads((CASE5 / "persona.json").read_text(encoding="utf-8"))


def _gen(ci, pr, seed=1, **kw):
    return G.generate_for_portfolio(ci, pr, 100, 97, 12, seed, output="arrays", **kw)["scenario_set"]      # start age 97: 48 months


class CacheFixes(unittest.TestCase):
    def setUp(self):
        G.clear_path_cache()
        self.ci, self.pr = _case5()

    def tearDown(self):
        G.clear_path_cache()

    def test_an_edited_configuration_file_is_never_answered_from_the_cache(self):
        tmp = pathlib.Path(tempfile.mkdtemp())
        old_root = G.ROOT
        try:
            shutil.copytree(ROOT / "config", tmp / "config")
            G.ROOT = tmp
            a = _gen(self.ci, self.pr, cache=True)
            f = tmp / "config" / "monthly_adjustment.json"
            m = json.loads(f.read_text(encoding="utf-8"))
            m["real_max_abs_21day"] = [v * 0.5 for v in m["real_max_abs_21day"]]                     # tighter monthly caps: the set changes
            f.write_text(json.dumps(m), encoding="utf-8")
            b = _gen(self.ci, self.pr, cache=True)
            fresh = G.generate_monthly(48, 12, 1, first_month=(2027, 1), as_arrays=True)
            self.assertFalse(np.array_equal(a["class_return"], b["class_return"]))
            self.assertTrue(np.allclose(b["class_return"], fresh["class_return"], rtol=0, atol=1e-14))
        finally:
            G.ROOT = old_root
            shutil.rmtree(tmp, ignore_errors=True)

    def test_a_custom_calibration_bypasses_the_cache(self):
        cal1 = G.load_calibration()
        cal2 = copy.deepcopy(cal1)
        first = cal2["classes_order"][0]
        cal2["classes"][first]["params"]["alpha"] *= 1.3
        a = _gen(self.ci, self.pr, calibration=cal1, cache=True)
        b = _gen(self.ci, self.pr, calibration=cal2, cache=True)
        self.assertFalse(np.array_equal(a["class_return"], b["class_return"]))
        self.assertEqual(len(G._PATH_CACHE), 0)

    def test_a_consumer_cannot_corrupt_the_cached_set(self):
        a = _gen(self.ci, self.pr, cache=True)
        with self.assertRaises(ValueError):
            a["inflation"][:] = 0.0
        with self.assertRaises(ValueError):
            a["class_return"].setflags(write=True)                                               # a view of a read-only array
        a["settings"]["copula"] = "t"
        a["notes"].append("x")
        a["income_yield"]["x"] = 1
        b = _gen(self.ci, self.pr, cache=True)
        self.assertEqual(b["settings"]["copula"], "gaussian")
        self.assertNotIn("x", b["notes"])
        self.assertNotIn("x", b["income_yield"])

    def test_the_cache_is_least_recently_used_and_can_be_cleared(self):
        for seed in (1, 2, 1, 3):
            _gen(self.ci, self.pr, seed=seed, cache=True)
        self.assertEqual({k[2] for k in G._PATH_CACHE}, {1, 3})                                  # 2 was the least recently used
        G.clear_path_cache()
        self.assertEqual(len(G._PATH_CACHE), 0)

    def test_a_cached_set_does_not_leak_the_other_requests_notes(self):
        a = _gen(self.ci, self.pr, cache=True)
        b = _gen(self.ci, self.pr, cache=True, bank=pathlib.Path(tempfile.gettempdir()) / "no_such_bank_folder")
        self.assertIsNot(a, b)
        self.assertTrue(len(G._PATH_CACHE) == 2)                                                 # another bank argument is another entry


class ParallelFixes(unittest.TestCase):
    def test_small_jobs_are_serial_and_bad_settings_fail_before_any_process_starts(self):
        real = G.ProcessPoolExecutor

        def boom(*a, **k):
            raise AssertionError("a pool was started")
        G.ProcessPoolExecutor = boom
        try:
            out = G.generate_parallel(24, 20, 1)                                                 # automatic workers, 480 path-months: serial
            self.assertEqual(out["class_return"].shape[0], 20)
            with self.assertRaises(ValueError):
                G.generate_parallel(24, 400, 1, settings={"copula": "x"}, workers=4)
        finally:
            G.ProcessPoolExecutor = real

    def test_an_explicit_worker_count_is_capped(self):
        out = G.generate_parallel(12, 220, 1, workers=500, min_chunk=100)                        # 2 chunks, however many workers are asked for
        self.assertEqual(out["class_return"].shape[0], 220)
        self.assertTrue(np.array_equal(out["class_return"], G.generate_monthly(12, 220, 1, as_arrays=True)["class_return"]))

    def test_workers_without_the_main_guard_give_a_clear_error(self):
        script = pathlib.Path(tempfile.mkdtemp()) / "no_guard.py"
        script.write_text("import sys\nsys.path.insert(0, %r)\nfrom retirement import path_generator as G\n"
                          "try:\n    G.generate_parallel(24, 400, 1, workers=2)\nexcept RuntimeError as e:\n    print('RuntimeError', e)\n" % str(ROOT), encoding="utf-8")
        r = subprocess.run([sys.executable, "-B", str(script)], capture_output=True, text=True, timeout=120)   #: not -I, which hides a user-site numpy
        self.assertIn("RuntimeError", r.stdout)
        self.assertIn("__main__", r.stdout)


class StockAndContractFixes(unittest.TestCase):
    def test_stock_shocks_follow_the_paths_own_index_in_a_chunk(self):
        full = G.generate_monthly(12, 10, 4, as_arrays=True, first_month=(2027, 1))
        chunk = G.generate_monthly(12, 4, 4, as_arrays=True, first_month=(2027, 1), first_path=5)
        hs = [{"id": "H1", "ticker": "AAPL"}]
        a, _ = G.stock_paths(chunk, hs, 4, 1.2)
        b, _ = G.stock_paths(full, hs, 4, 1.2)
        self.assertTrue(np.allclose(a["H1"], b["H1"][5:9], rtol=0, atol=1e-14))

    def test_the_array_contract_check_has_no_gaps(self):
        s = G.generate_monthly(12, 3, 1, as_arrays=True)
        for bad in (dict(s, class_return=s["class_return"].astype(np.float32)), dict(s, classes=[s["classes"][0]] * len(s["classes"])),
                    dict(s, inflation=np.full(12, -1.0)), dict(s, inflation=np.array(["a"] * 12, dtype=object))):
            with self.assertRaises(ValueError):
                G.check_scenario_set(bad)

    def test_to_arrays_accepts_an_array_set(self):
        s = G.generate_monthly(12, 3, 1, as_arrays=True)
        arr, classes = G.to_arrays(s)
        self.assertEqual(classes, s["classes"])
        self.assertEqual(arr["inflation"].shape, (3, 12))

    def test_paths_zero_with_a_bank_gives_the_standard_message(self):
        ci, pr = _case5()
        with self.assertRaises(ValueError) as cm:
            G.generate_for_portfolio(ci, pr, 100, 97, 0, 1, output="arrays", bank=pathlib.Path(tempfile.gettempdir()) / "no_bank")
        self.assertIn("at least 1", str(cm.exception))


class BankLifecycleFixes(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_no_chunk_has_a_single_path_and_the_bank_equals_live_generation(self):
        self.assertEqual(B._edges(41, 20), [0, 20, 41])
        B.build_bank(self.tmp / "b", paths=41, months=24, seed=1, workers=2, chunk=20)
        scen, why = B.serve(self.tmp / "b", 24, 41, 1, first_month=(2027, 1))
        self.assertIsNone(why)
        live = G.generate_monthly(24, 41, 1, first_month=(2027, 1), as_arrays=True)
        self.assertTrue(np.allclose(scen["class_return"], live["class_return"], rtol=0, atol=1e-14))

    def test_a_failed_build_leaves_no_temporary_file_no_lock_and_the_old_bank_valid(self):
        folder = self.tmp / "b"
        B.build_bank(folder, paths=10, months=12, seed=1, workers=2, chunk=5)
        with self.assertRaises(Exception):
            B.build_bank(folder, paths=10, months=0, seed=1, workers=2, chunk=5)                 # the workers fail
        left = [f.name for f in folder.iterdir()]
        self.assertFalse([n for n in left if n.endswith(".tmp") or n == B.LOCK], left)
        self.assertEqual(B.verify(folder), [])

    def test_two_builds_cannot_run_in_one_folder(self):
        folder = self.tmp / "b"
        folder.mkdir()
        (folder / B.LOCK).write_text("1", encoding="utf-8")
        with self.assertRaises(RuntimeError) as cm:
            B.build_bank(folder, paths=10, months=12, workers=2, chunk=5)
        self.assertIn("another build", str(cm.exception))
        self.assertTrue((folder / B.LOCK).exists())                                              # the other build's lock is not removed

    def test_a_rebuild_works_while_a_reader_has_the_old_file_mapped(self):
        folder = self.tmp / "b"
        m1 = B.build_bank(folder, paths=10, months=12, seed=1, workers=2, chunk=5)
        held = np.load(folder / m1["data_file"], mmap_mode="r")                                  # a reader keeps the file open
        m2 = B.build_bank(folder, paths=10, months=12, seed=2, workers=2, chunk=5)
        self.assertNotEqual(m1["data_file"], m2["data_file"])
        self.assertTrue(B.serve(folder, 12, 10, 2)[0] is not None)
        self.assertEqual(held.shape, (10, 12, len(m1["classes"])))                               # the mapped reader still reads its version
        del held

    def test_messages_never_hold_an_absolute_path(self):
        scen, why = B.serve(self.tmp / "nobank", 12, 5, 1)
        self.assertIsNone(scen)
        self.assertIn("nobank", why)
        self.assertNotIn(str(self.tmp), why)
        ci, pr = _case5()
        out = G.generate_for_portfolio(ci, pr, 100, 97, 6, 1, output="arrays", bank=self.tmp / "nobank")["scenario_set"]
        self.assertFalse(any(str(self.tmp) in n for n in out["notes"]))
        self.assertTrue(any("stored bank not used" in n for n in out["notes"]))

    def test_a_different_numpy_version_is_noted_and_a_bank_needs_two_paths(self):
        folder = self.tmp / "b"
        B.build_bank(folder, paths=10, months=12, seed=1, workers=2, chunk=5)
        m = B.info(folder)
        m["numpy"] = "0.0.0"
        (folder / B.META).write_text(json.dumps(m), encoding="utf-8")
        scen, why = B.serve(folder, 12, 5, 1, first_month=(2027, 1))
        self.assertIsNone(why)
        self.assertTrue(any("numpy" in n and "0.0.0" in n for n in scen["notes"]))
        with self.assertRaises(ValueError):
            B.build_bank(self.tmp / "c", paths=1, months=12)


if __name__ == "__main__":
    unittest.main()

"""Tests of the stored path bank (retirement/path_bank.py): equality with live generation, read-time settings, refusal and fallback rules, tamper detection."""
import json
import pathlib
import shutil
import tempfile
import unittest

import numpy as np

from retirement import path_bank as B
from retirement import path_generator as G

ROOT = pathlib.Path(__file__).resolve().parent.parent
CASE5 = ROOT / "test_cases" / "case_5_rich_single_concentrated_stocks"


class PathBankTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = pathlib.Path(tempfile.mkdtemp())
        cls.folder = cls.tmp / "bank"
        cls.meta = B.build_bank(cls.folder, paths=40, months=60, seed=1, workers=2, chunk=15)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @staticmethod
    def _data(folder):
        return folder / B.info(folder)["data_file"]

    def _copy(self):
        d = self.tmp / ("copy_%d" % len(list(self.tmp.iterdir())))
        shutil.copytree(self.folder, d)
        return d

    def test_served_numbers_equal_live_generation_exactly(self):
        scen, why = B.serve(self.folder, 48, 25, 1, first_month=(2027, 1))
        self.assertIsNone(why)
        live = G.generate_monthly(48, 25, 1, first_month=(2027, 1), as_arrays=True)
        self.assertEqual(scen["classes"], live["classes"])
        self.assertTrue(np.array_equal(scen["class_return"], live["class_return"]))
        self.assertTrue(np.array_equal(scen["inflation"], live["inflation"]))
        self.assertTrue(any("stored bank" in n for n in scen["notes"]))
        self.assertTrue(G.check_scenario_set(scen))

    def test_volatility_scale_return_table_and_client_inflation_are_served_at_read_time(self):
        for kw in ({"settings": {"volatility_scale": 1.3}}, {"settings": {"return_table": "ten_year_window"}}, {"inflation": 0.03}, {"settings": {"inflation_seasonality": False}}):
            scen, why = B.serve(self.folder, 36, 10, 1, first_month=(2027, 1), **kw)
            self.assertIsNone(why, kw)
            live = G.generate_monthly(36, 10, 1, kw.get("settings"), None, None, kw.get("inflation"), (2027, 1), as_arrays=True)
            self.assertTrue(np.allclose(scen["class_return"], live["class_return"], rtol=0, atol=1e-14), kw)
            self.assertTrue(np.allclose(scen["inflation"], live["inflation"], rtol=0, atol=1e-15), kw)

    def test_requests_the_bank_cannot_serve_are_refused_with_a_reason(self):
        for args, kw, word in (((48, 25, 2), {}, "seed"), ((61, 10, 1), {}, "larger"), ((48, 41, 1), {}, "larger"),
                               ((48, 10, 1), {"settings": {"copula": "t"}}, "copula"), ((48, 10, 1), {"settings": {"dependence_weight": 1.0}}, "dependence_weight"),
                               ((48, 10, 1), {"settings": {"yearly_cap_sd": None}}, "yearly_cap_sd"), ((48, 10, 1), {"calibration": G.load_calibration()}, "calibration")):
            scen, why = B.serve(self.folder, *args, first_month=(2027, 1), **kw)
            self.assertIsNone(scen)
            self.assertIn(word, why)

    def test_a_changed_configuration_is_refused(self):
        d = self._copy()
        m = json.loads((d / B.META).read_text(encoding="utf-8"))
        m["config_sha256"]["calibration.json"] = "0" * 64                      # as if the bank had been built for another calibration
        (d / B.META).write_text(json.dumps(m), encoding="utf-8")
        scen, why = B.serve(d, 48, 10, 1, first_month=(2027, 1))
        self.assertIsNone(scen)
        self.assertIn("configuration changed", why)

    def test_damage_in_any_served_path_is_refused_and_damage_elsewhere_is_found_by_verify(self):
        d = self._copy()
        mm = np.load(self._data(d), mmap_mode="r+")
        mm[7, 5, 1] += 1e-6                                                    # a path the live spot check does not sample (it looks at the first, middle and last): the per-path crc32 does
        mm.flush()
        del mm
        scen, why = B.serve(d, 48, 10, 1, first_month=(2027, 1))
        self.assertIsNone(scen)
        self.assertIn("crc32", why)
        self.assertIn("path 7", why)
        scen, why = B.serve(d, 48, 5, 1, first_month=(2027, 1))                 # paths 0..4 are intact: served
        self.assertIsNone(why)
        self.assertTrue(any("crc32" in p for p in B.verify(d)))
        self.assertEqual(B.verify(self.folder), [])

    def test_a_stale_bank_with_intact_crcs_is_caught_by_the_live_spot_check(self):
        d = self._copy()
        mm = np.load(self._data(d), mmap_mode="r+")
        raw = np.array(mm[0])                                                  # a "model change": the data and its crc32 are rewritten consistently, so only live generation disagrees
        mm[0] = raw * 1.001
        mm.flush()
        del mm
        m = B.info(d)
        L = np.load(self._data(d), mmap_mode="r")
        m["path_crc32"][0] = B._crcs(np.asarray(L[:1]))[0]
        del L
        (d / B.META).write_text(json.dumps(m), encoding="utf-8")
        scen, why = B.serve(d, 48, 10, 1, first_month=(2027, 1))
        self.assertIsNone(scen)
        self.assertIn("spot check failed", why)

    def test_damaged_headers_and_unreadable_files_return_a_reason_instead_of_raising(self):
        d = self._copy()
        f = self._data(d)
        raw = bytearray(f.read_bytes())
        raw[:8] = b"\0" * 8                                                    # zeroed magic string: np.load would raise
        f.write_bytes(bytes(raw))
        scen, why = B.serve(d, 48, 10, 1)
        self.assertIsNone(scen)
        self.assertIn("could not be read", why)
        self.assertEqual(B.serve(self.folder, 0, 10, 1)[0], None)              # paths and months below 1
        d2 = self._copy()
        (d2 / B.META).write_text("{not json", encoding="utf-8")
        self.assertIn("cannot be read", B.serve(d2, 48, 10, 1)[1])

    def test_a_truncated_file_or_missing_metadata_is_refused(self):
        d = self._copy()
        (d / B.META).unlink()
        scen, why = B.serve(d, 48, 10, 1)
        self.assertIsNone(scen)
        self.assertIn("no bank", why)
        d2 = self._copy()
        with open(self._data(d2), "ab") as f:
            f.write(b"\0" * 16)
        scen, why = B.serve(d2, 48, 10, 1)
        self.assertIsNone(scen)
        self.assertIn("another size", why)

    def test_generate_for_portfolio_uses_the_bank_when_it_can_and_falls_back_with_a_note_when_it_cannot(self):
        ci = json.loads((CASE5 / "ci.json").read_text(encoding="utf-8"))
        pr = json.loads((CASE5 / "persona.json").read_text(encoding="utf-8"))
        pr["valuation_date"] = pr["valuation_date"]
        # the bank holds 60 months; this persona needs more, so it falls back; a short horizon (last_age) is served
        out = G.generate_for_portfolio(ci, pr, 100, None, 20, 1, output="arrays", bank=self.folder)
        self.assertTrue(any("stored bank not used" in n for n in out["scenario_set"]["notes"]))
        live = G.generate_for_portfolio(ci, pr, 100, None, 20, 1, output="arrays")
        self.assertTrue(np.array_equal(out["scenario_set"]["class_return"], live["scenario_set"]["class_return"]))
        with self.assertRaises(ValueError):
            G.generate_for_portfolio(ci, pr, 100, None, 5, 1, output="lists", bank=self.folder)
        months, first = G.horizon_months(pr, 100, None, None, None)
        self.assertGreater(months, 60)
        short = G.generate_for_portfolio(ci, pr, 100, 97, 20, 1, output="arrays", bank=self.folder)       # a start age near the last age: a short horizon the bank holds
        self.assertTrue(short["scenario_set"]["months"] <= 60)
        self.assertTrue(any("stored bank (" in n for n in short["scenario_set"]["notes"]))
        live_short = G.generate_for_portfolio(ci, pr, 100, 97, 20, 1, output="arrays")
        self.assertTrue(np.array_equal(short["scenario_set"]["class_return"], live_short["scenario_set"]["class_return"]))

    def test_stock_paths_follow_the_bank_path_ids(self):
        scen, why = B.serve(self.folder, 36, 12, 1, first_month=(2027, 1))
        self.assertIsNone(why)
        live = G.generate_monthly(36, 12, 1, first_month=(2027, 1), as_arrays=True)
        hs = [{"id": "H1", "ticker": "AAPL"}]
        a, _ = G.stock_paths(scen, hs, 1, 1.2)
        b, _ = G.stock_paths(live, hs, 1, 1.2)
        self.assertTrue(np.array_equal(a["H1"], b["H1"]))


if __name__ == "__main__":
    unittest.main()

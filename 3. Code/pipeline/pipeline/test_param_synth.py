""" (30 Nov 2026): tests of param_synth.py (the synthetic annuity package on Param) and of the guards in the builders. No cluster, no package needed.
    python -m unittest pipeline.test_param_synth        (from the folder that holds pipeline/)"""
import json
import os
import pathlib
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import param_synth as PS  # noqa: E402


def fake_root(base):
    for d in PS.FOLDERS:
        (base / d).mkdir(parents=True)
        (base / d / "a.csv").write_text("x,y" + chr(10) + "1,2" + chr(10), encoding="utf-8")
    (base / "ASSET_DATA_FINAL" / "ASSET_DATA_V2").mkdir()
    (base / "ASSET_DATA_FINAL" / "ASSET_DATA_V2" / "b.csv").write_text("z", encoding="utf-8")
    return base


def fake_pkg(base):
    (base / "annuity_synth").mkdir(parents=True)
    (base / "annuity_synth" / "__init__.py").write_text("", encoding="utf-8")
    (base / "config").mkdir()
    (base / "config" / "assumptions.json").write_text("{}", encoding="utf-8")
    return base


class Resolve(unittest.TestCase):
    def test_missing_arguments_and_variables_stop_the_build_with_the_reason(self):
        keep = {k: os.environ.pop(k, None) for k in ("LPL_ANNUITY_SYNTH_PKG", "LPL_ANNUITY_SYNTH_DATA_ROOT")}
        try:
            with self.assertRaises(SystemExit) as c:
                PS.resolve(None, None)
            self.assertIn("--no-synth", str(c.exception))
        finally:
            for k, v in keep.items():
                if v is not None:
                    os.environ[k] = v

    def test_a_folder_without_annuity_synth_or_a_root_without_the_asset_data_is_refused(self):
        with tempfile.TemporaryDirectory() as t:
            t = pathlib.Path(t)
            with self.assertRaises(SystemExit) as c:
                PS.resolve(t, t)
            self.assertIn("annuity_synth", str(c.exception))
            pkg = fake_pkg(t / "pkg")
            with self.assertRaises(SystemExit) as c:
                PS.resolve(pkg, t / "nowhere")
            self.assertIn("ASSET_DATA_FINAL", str(c.exception))
            root = fake_root(t / "root")
            self.assertEqual(PS.resolve(pkg, root), (pkg, root))
            (root / "ASSET_DATA_FINAL" / "ASSET_DATA_V2" / "b.csv").unlink()
            (root / "ASSET_DATA_FINAL" / "ASSET_DATA_V2").rmdir()
            with self.assertRaises(SystemExit) as c:
                PS.resolve(pkg, root)
            self.assertIn("ASSET_DATA_V2", str(c.exception))


class DataZip(unittest.TestCase):
    def test_the_zip_holds_the_three_folders_and_is_reused_while_nothing_changes(self):
        os.environ["LPL_STAYOUT_CHECK"] = str(HERE / "no_such_checker.py")        # the checker of the project is not under test here
        with tempfile.TemporaryDirectory() as t:
            t = pathlib.Path(t)
            root = fake_root(t / "root")
            z1, s1 = PS.data_zip(root, t / "cache")
            names = set(zipfile.ZipFile(z1).namelist())
            self.assertIn("ASSET_DATA_FINAL/ASSET_DATA_V2/b.csv", names)
            self.assertIn("COSTS_FINAL/a.csv", names)
            self.assertIn("CI_FINAL/a.csv", names)
            z2, s2 = PS.data_zip(root, t / "cache")
            self.assertEqual((z1, s1), (z2, s2))
            (root / "COSTS_FINAL" / "a.csv").write_text("a longer file", encoding="utf-8")
            z3, _ = PS.data_zip(root, t / "cache")
            self.assertNotEqual(z1, z3)

    def test_add_synth_puts_the_package_the_helpers_and_the_data_where_the_sbatch_block_looks(self):
        os.environ["LPL_STAYOUT_CHECK"] = str(HERE / "no_such_checker.py")
        with tempfile.TemporaryDirectory() as t:
            t = pathlib.Path(t)
            pkg, root = fake_pkg(t / "pkg"), fake_root(t / "root")
            put_names = []
            info = PS.add_synth(lambda arc, data: put_names.append(arc), lambda arc, p: put_names.append(arc), "suite/", pkg, root, t / "cache")
            for want in ("suite/synth/pkg/annuity_synth/__init__.py", "suite/synth/pkg/config/assumptions.json", "suite/synth/synth_check.py", "suite/synth/horizon_rule.py",
                         "suite/synth/synth_link.py", "suite/synth/data.zip", "suite/synth/data.sha256"):
                self.assertIn(want, put_names)
            self.assertEqual(info["package_files"], 2)


class SbatchBlock(unittest.TestCase):
    def test_the_block_exports_both_variables_checks_on_the_node_and_stops_the_job_on_failure(self):
        b = PS.sbatch_block(True)
        for need in ("LPL_ANNUITY_SYNTH_PKG=", "LPL_ANNUITY_SYNTH_DATA_ROOT=", "LPL_REQUIRE_SYNTH=1", "synth_check.py", "SYNTH_CHECK_FAILED", "exit 4", "_synth_check.json", "$W/synth_data/"):
            self.assertIn(need, b)

    def test_without_the_package_the_job_says_so(self):
        self.assertIn("SYNTH_NOT_SHIPPED", PS.sbatch_block(False))
        self.assertNotIn("exit 4", PS.sbatch_block(False))

    def test_the_block_is_valid_bash_and_stops_when_the_check_fails(self):
        with tempfile.TemporaryDirectory() as t:
            t = pathlib.Path(t)
            syn = t / "synth"
            syn.mkdir()
            (syn / "data.zip").write_bytes(b"")
            (syn / "data.sha256").write_text("0123456789abcdef0123" + chr(10), encoding="utf-8")
            (syn / "synth_check.py").write_text("import sys; sys.exit(2)", encoding="utf-8")
            with zipfile.ZipFile(syn / "data.zip", "w") as z:
                z.writestr("ASSET_DATA_FINAL/ASSET_DATA_V2/x.csv", "x")
            script = t / "run.sh"
            script.write_text("W=%s; OUT=%s; mkdir -p $OUT; cd %s" % (t.as_posix(), (t / "out").as_posix(), t.as_posix()) + chr(10) + PS.SBATCH_BLOCK + "echo REACHED_THE_WORKERS" + chr(10), encoding="utf-8")
            try:
                r = subprocess.run(["bash", str(script)], capture_output=True, text=True, timeout=60)
            except FileNotFoundError:
                self.skipTest("bash is not available")
            self.assertEqual(r.returncode, 4, r.stdout + r.stderr)
            self.assertIn("SYNTH_CHECK_FAILED", r.stdout)
            self.assertNotIn("REACHED_THE_WORKERS", r.stdout)
            self.assertTrue((t / "synth_data" / "0123456789abcdef" / ".ready").is_file())


class OverlayGuard(unittest.TestCase):
    def test_only_files_that_replace_the_base_are_reported(self):
        base = {"comparison_engine/cmpengine/dominance.py": 1, "comparison_engine/cmpengine/metrics.py": 2}
        ov = {"comparison_engine/cmpengine/dominance.py": b"old", "comparison_engine/tests/test_new.py": b"new"}
        self.assertEqual(PS.overlay_conflicts(base, ov), ["comparison_engine/cmpengine/dominance.py"])
        self.assertEqual(PS.overlay_conflicts(base, {"x/new.py": b""}), [])

    def test_the_stage_b_script_lays_no_overlay_and_the_builder_refuses_one_over_the_base(self):
        sh = (HERE / "run_stage_b.sh").read_text(encoding="utf-8")
        self.assertNotIn("overlay_loop_", sh.replace("overlay_loop_r2..r11", ""))
        py = (HERE / "build_loop_package.py").read_text(encoding="utf-8")
        self.assertIn("--allow-overlay-over-base", py)
        self.assertIn("REFUSED", py)

    def test_v7_the_income_floor_is_wired_into_stage_b_and_the_control_arm_is_left_alone(self):
        py = (HERE / "build_loop_package.py").read_text(encoding="utf-8")
        sh = (HERE / "run_stage_b.sh").read_text(encoding="utf-8")
        self.assertIn('"--income-floor"', py)
        self.assertIn('arm != "v15k1"', py)                                    # the one-proposal control arm does not get the floor
        self.assertIn("comparison_engine_V34", py)
        self.assertIn("LPL_CMP_REF", py)
        self.assertIn("LPL_INCOME_FLOOR:-0", sh)                                 # OFF by default
        self.assertIn("$FL", sh)

    def test_stage_a_uses_the_branch_optimiser_and_not_the_old_overlay(self):
        sh = (HERE / "run_end_to_end.sh").read_text(encoding="utf-8")
        self.assertIn("optimiser_transition_engine_V25", sh)
        self.assertIn("LPL_ENGINES", sh)
        self.assertNotIn("LPL_OPT_OVERLAY=$W/overlay_opt_r5", sh)


Path = pathlib.Path


class CiSchemaPreflightTests(unittest.TestCase):
    """: the preflight says which CI schema versions the data root knows (it only reports; a missing schema never stops the check)."""

    def _root(self, versions):
        import tempfile
        d = Path(tempfile.mkdtemp())
        (d / "CI_FINAL" / "CI_FINAL" / "schema").mkdir(parents=True)
        (d / "CI_FINAL" / "CI_FINAL" / "schema" / "ci.schema.json").write_text(json.dumps({"properties": {"schema_version": {"enum": versions}}}), encoding="utf-8")
        return d

    def _report(self, root):
        import synth_check as SC
        old = SC.synth_link
        try:
            class _Stub:
                def reset(self):
                    pass

                def synth(self):
                    return object()

                def last_error(self):
                    return None
            SC.synth_link = _Stub()
            (Path(root) / "ASSET_DATA_FINAL" / "ASSET_DATA_V2").mkdir(parents=True, exist_ok=True)
            os.environ["LPL_ANNUITY_SYNTH_PKG"], os.environ["LPL_ANNUITY_SYNTH_DATA_ROOT"] = str(root), str(root)
            return SC.check()
        finally:
            SC.synth_link = old

    def test_a_data_root_with_0_1_2_is_reported_as_knowing_it(self):
        r = self._report(self._root(["0.1.0", "0.1.1", "0.1.2"]))
        self.assertTrue(r["ci_schema_knows_0_1_2"])
        self.assertEqual(r["ci_schema_versions"], ["0.1.0", "0.1.1", "0.1.2"])

    def test_an_older_data_root_is_reported_and_not_stopped(self):
        r = self._report(self._root(["0.1.0", "0.1.1"]))
        self.assertFalse(r["ci_schema_knows_0_1_2"])
        self.assertTrue(r["ok"])

    def test_a_missing_schema_file_is_reported_and_not_stopped(self):
        import tempfile
        d = Path(tempfile.mkdtemp())
        r = self._report(d)
        self.assertIsNone(r["ci_schema_versions"])
        self.assertFalse(r["ci_schema_knows_0_1_2"])
        self.assertTrue(r["ok"])


class StageACiPackageTests(unittest.TestCase):
    """: the stage-A package ships the CI_FINAL package that knows CI 0.1.2 instead of the one of the old data root."""

    def test_the_replacing_package_is_used_for_the_ci_files_only(self):
        import build_param_package as BP
        d = pathlib.Path(tempfile.mkdtemp())
        (d / "CI_FINAL" / "schema").mkdir(parents=True)
        (d / "CI_FINAL" / "schema" / "ci.schema.json").write_text("{}", encoding="utf-8")
        got = BP.data_source("CI_FINAL/CI_FINAL/schema/ci.schema.json", "/old/root", d)
        self.assertEqual(got, d / "CI_FINAL" / "schema" / "ci.schema.json")
        self.assertEqual(BP.data_source("TAX_DATA_FINAL/x.csv", "/old/root", d), pathlib.Path("/old/root") / "TAX_DATA_FINAL/x.csv")

    def test_a_cache_file_of_the_old_package_is_left_out(self):
        import build_param_package as BP
        d = pathlib.Path(tempfile.mkdtemp())
        (d / "CI_FINAL").mkdir()
        self.assertIsNone(BP.data_source("CI_FINAL/CI_FINAL/validators/__pycache__/rules.cpython-311.pyc", "/old/root", d))

    def test_without_a_replacing_package_nothing_changes(self):
        import build_param_package as BP
        self.assertEqual(BP.data_source("CI_FINAL/CI_FINAL/schema/ci.schema.json", "/old/root", None), pathlib.Path("/old/root") / "CI_FINAL/CI_FINAL/schema/ci.schema.json")

    def test_the_run_script_sets_the_directory_and_checks_the_version(self):
        sh = (HERE / "run_end_to_end.sh").read_text(encoding="utf-8")
        self.assertIn("LPL_CI_FINAL_DIR", sh)
        self.assertIn("0.1.2", sh)
        self.assertLess(sh.index("LPL_CI_FINAL_DIR"), sh.index("build_param_package.py"))


class InterimCheckWiringTests(unittest.TestCase):
    """: comparison 's interim-value check is passed to every deciding client task, except the one-proposal control arm; it can be switched off."""

    def test_the_flag_is_in_the_builder_and_the_stage_b_script(self):
        py = (HERE / "build_loop_package.py").read_text(encoding="utf-8")
        sh = (HERE / "run_stage_b.sh").read_text(encoding="utf-8")
        self.assertIn('"--interim-check"', py)
        self.assertIn("default=True", py)
        self.assertIn('arm != "v15k1"', py)
        self.assertIn("--no-interim-check", py)
        self.assertIn("LPL_INTERIM_CHECK:-1", sh)
        self.assertIn("$IC", sh)

    def test_the_client_command_carries_the_flag_only_on_deciding_arms(self):
        import re
        py = (HERE / "build_loop_package.py").read_text(encoding="utf-8")
        m = re.search(r'if (?:a\.)?interim_check and arm != "v15k1":[^\n]*\n\s+args \+= \["--interim-check"\]', py)
        self.assertIsNotNone(m)


class QueueIdTests(unittest.TestCase):
    """: an unreadable Param queue (gateway down) must not look like a finished job."""

    def _run(self, fake_stdout, fake_rc=0):
        with tempfile.TemporaryDirectory() as d:
            d = pathlib.Path(d)
            (d / "queue_id.py").write_text((HERE / "queue_id.py").read_text(encoding="utf-8"), encoding="utf-8")
            (d / "param_cli.py").write_text("import sys\nsys.stdout.write(%r)\nsys.exit(%d)\n" % (fake_stdout, fake_rc), encoding="utf-8")
            r = subprocess.run([sys.executable, str(d / "queue_id.py"), "LPL_x_cpu"], capture_output=True, text=True, encoding="utf-8")
            return r.returncode, r.stdout.strip()

    def test_a_gateway_that_is_down_exits_2_and_prints_nothing(self):
        self.assertEqual(self._run("", 1), (2, ""))
        self.assertEqual(self._run("not json at all", 0), (2, ""))
        self.assertEqual(self._run('{"ok": false, "error": "gateway down"}', 0), (2, ""))

    def test_a_readable_queue_without_the_job_exits_0_with_nothing(self):
        self.assertEqual(self._run('{"ok": true, "ours": [{"id": "9", "name": "LPL_other_cpu"}]}', 0), (0, ""))

    def test_a_readable_queue_with_the_job_prints_its_id(self):
        self.assertEqual(self._run('{"ok": true, "ours": [{"id": "815300", "name": "LPL_x_cpu"}]}', 0), (0, "815300"))

    def test_the_wait_loops_retry_on_an_unreadable_queue(self):
        for f in ("run_end_to_end.sh", "run_stage_b.sh"):
            sh = (HERE / f).read_text(encoding="utf-8")
            self.assertIn("wait_gone", sh)
            self.assertIn("-eq 2", sh)


if __name__ == "__main__":
    unittest.main()

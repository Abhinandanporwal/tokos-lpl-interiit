"""BUILD a SMALL tar that re-runs only some test modules on Param, using the payload already uploaded (job/tests_job/payload.tgz). 18 Nov 2026.

    python pipeline/build_param_tests_rerun.py "tax default test_cost_cli" "tr default test_cost_many"... [--procs 8] [--wall 00:40:00]

Writes loop/param_pkg/lpl_tests_rerun.tar with param/only.txt (the job list), a fresh param/run_tests.sh and param/LPL_tests.sbatch, param/bootstrap.sh and SHA256SUMS (the upload checks for them).
Upload it with `param_cli.py upload loop/param_pkg/lpl_tests_rerun.tar`, then `param_cli.py sbatch param/LPL_tests.sbatch`. It overwrites only those small files in job/; the payload and the venv stay."""
import argparse
import hashlib
import io
import sys
import tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_param_package as B  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("jobs", nargs="+")
ap.add_argument("--procs", type=int, default=8)
ap.add_argument("--wall", default="00:40:00")
a = ap.parse_args()
sbatch = B.TESTS_SBATCH.replace("__WALL__", a.wall).replace("--ntasks=44", "--ntasks=%d" % a.procs).replace("NPROC=40", "USE_ONLY=1 NPROC=%d" % a.procs)
files = {"param/only.txt": "\n".join(a.jobs) + "\n", "param/run_tests.sh": B.RUN_TESTS, "param/LPL_tests.sbatch": sbatch, "param/bootstrap.sh": B.BOOTSTRAP}
sums = "".join("%s  %s\n" % (hashlib.sha256(v.encode()).hexdigest(), k) for k, v in files.items())
files["SHA256SUMS"] = sums
out = HERE.parent / "loop" / "param_pkg" / "lpl_tests_rerun.tar"
with tarfile.open(out, "w") as tf:
    for name, text in files.items():
        data = text.replace("\r\n", "\n").encode("utf-8")
        ti = tarfile.TarInfo(name)
        ti.size = len(data)
        ti.mode = 0o755 if name.endswith((".sh", ".sbatch")) else 0o644
        tf.addfile(ti, io.BytesIO(data))
print("written", out, "jobs:", len(a.jobs))

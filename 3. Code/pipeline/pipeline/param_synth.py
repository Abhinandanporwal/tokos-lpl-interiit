""" (30 Nov 2026): put the synthetic annuity and longevity package ON PARAM, and make every job fail at once when it is not usable.

Why:  and  made the engines read the package through two environment variables, and  refuses to start a run on the laptop without them, but nothing carried the package or the variables to the
compute nodes. A job without them silently falls back to the planning age 100 of  and the old annuity terms. This module is used by the package builders (build_loop_package.py, build_param_package.py,
build_synth_test_package.py):

    add_synth(put, put_file, base, pkg, root, cache_dir)   puts <base>synth/pkg/... (the SYNTHETIC_ANNUITY_LONGEVITY folder), <base>synth/{synth_check,horizon_rule,synth_link}.py and
                                                 <base>synth/data.zip (the data root: ASSET_DATA_FINAL, COSTS_FINAL, CI_FINAL) into the package tar
    SBATCH_BLOCK                                 bash that goes into the sbatch file after the output folder exists: unpacks the data ONCE per checksum into $W/synth_data/<sha>,
                                                 exports LPL_ANNUITY_SYNTH_PKG, LPL_ANNUITY_SYNTH_DATA_ROOT and LPL_REQUIRE_SYNTH=1, runs synth_check.py on the compute node (exit 4 and
                                                 the line SYNTH_CHECK_FAILED if the package is not usable) and writes _synth_check.json (package hash, rule hash) next to the results
    overlay_conflicts(base_paths, overlay)       the files an overlay would REPLACE in the base tree ( silently laid the old loop overlays over comparison)

The data zip is built from the local data root (a folder holding ASSET_DATA_FINAL), cached by the names and sizes of its files, and checked with the zip stay-out check before it is used.
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OPTIONAL_FOLDERS = ("client_sets",)        # shipped only when the data root holds them (the back-test unit tests read client_sets/CLIENTS_100_2026-11-16/all_personas.json)
FOLDERS = ("ASSET_DATA_FINAL", "COSTS_FINAL", "CI_FINAL")        # the folders of the data root the package and its checks read (catalogue.json data_map)
HELPERS = ("synth_check.py", "horizon_rule.py", "synth_link.py")
STAYOUT = Path(os.environ.get("LPL_STAYOUT_CHECK") or ROOT.parent / "COSTS_V2" / "_build" / "zip_stayout_check.py")

SBATCH_BLOCK = r'''# V4: the synthetic annuity and longevity package for every task (end age, annuity terms). The job stops here if it is not usable: a silent fallback would give the old numbers.
SYN="$PWD/synth"
if [ -f "$SYN/data.zip" ]; then
  SYH=$(cut -c1-16 "$SYN/data.sha256")
  SYD="$W/synth_data/$SYH"
  if [ ! -f "$SYD/.ready" ]; then
    rm -rf "$SYD.tmp" "$SYD"; mkdir -p "$SYD.tmp" && python -c "import sys,zipfile;zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])" "$SYN/data.zip" "$SYD.tmp" && touch "$SYD.tmp/.ready" && mv "$SYD.tmp" "$SYD" && echo "synthetic data root unpacked as $SYH"
  fi
  export LPL_ANNUITY_SYNTH_PKG="$SYN/pkg" LPL_ANNUITY_SYNTH_DATA_ROOT="$SYD" LPL_REQUIRE_SYNTH=1
  python "$SYN/synth_check.py" --out "$OUT/_synth_check.json" || { echo "SYNTH_CHECK_FAILED: the synthetic annuity package is not usable on this node"; exit 4; }
else
  echo "SYNTH_NOT_SHIPPED: this package carries no synthetic annuity package: end age and annuity terms are the old ones"
fi
'''


NOT_SHIPPED = 'echo "SYNTH_NOT_SHIPPED: this package was built with --no-synth: end age and annuity terms are the old ones (planning age 100, V11 annuity terms)"'


def sbatch_block(shipped=True):
    """The text that replaces __SYNTH__ in an sbatch file."""
    return SBATCH_BLOCK if shipped else NOT_SHIPPED


def sha256_file(p, block=1 << 20):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(block), b""):
            h.update(b)
    return h.hexdigest()


def resolve(pkg=None, root=None):
    """The package folder and the data root: the arguments, else the two environment variables of the engines. Raises SystemExit with the reason when one is missing."""
    pkg = pkg or os.environ.get("LPL_ANNUITY_SYNTH_PKG")
    root = root or os.environ.get("LPL_ANNUITY_SYNTH_DATA_ROOT")
    if not pkg or not root:
        raise SystemExit("the synthetic annuity package is not given: set LPL_ANNUITY_SYNTH_PKG (the SYNTHETIC_ANNUITY_LONGEVITY folder) and LPL_ANNUITY_SYNTH_DATA_ROOT (a folder holding ASSET_DATA_FINAL), "
                         "or pass --synth-pkg and --synth-root, or build with --no-synth to run on the old rules on purpose")
    pkg, root = Path(pkg), Path(root)
    if not (pkg / "annuity_synth").is_dir():
        raise SystemExit("%s holds no annuity_synth folder: give the SYNTHETIC_ANNUITY_LONGEVITY folder" % pkg)
    for d in FOLDERS:
        if not (root / d).is_dir():
            raise SystemExit("the data root %s has no %s folder" % (root, d))
    if not (root / "ASSET_DATA_FINAL" / "ASSET_DATA_V2").is_dir():
        raise SystemExit("the data root has no ASSET_DATA_FINAL/ASSET_DATA_V2 (unzip ASSET_DATA_FINAL.zip into a folder named ASSET_DATA_FINAL)")
    return pkg, root


def _files(root):
    for d in FOLDERS + tuple(x for x in OPTIONAL_FOLDERS if (root / x).is_dir()):
        for f in sorted((root / d).rglob("*")):
            if f.is_file() and "__pycache__" not in f.parts:
                yield f


def data_zip(root, cache_dir):
    """Zip the data root folders (cached by the list of file names and sizes); returns (zip path, sha256 of the zip). Runs the zip stay-out check on a new zip."""
    root, cache_dir = Path(root), Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256()
    for f in _files(root):
        key.update(("%s|%d\n" % (f.relative_to(root).as_posix(), f.stat().st_size)).encode())
    zp = cache_dir / ("synth_data_%s.zip" % key.hexdigest()[:16])
    if not zp.exists():
        tmp = zp.with_suffix(".tmp")
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for f in _files(root):
                z.write(f, f.relative_to(root).as_posix())
        if not STAYOUT.exists():
            print("WARNING: the zip stay-out check (COSTS_V2/_build/zip_stayout_check.py) was not found next to the project: the data root zip was NOT checked", file=sys.stderr)
        else:
            r = subprocess.run([sys.executable, "-I", str(STAYOUT), "--zip", str(tmp)], capture_output=True, text=True)
            if r.returncode != 0:
                tmp.unlink()
                raise SystemExit("the zip stay-out check refused the data root zip:\n" + (r.stdout + r.stderr)[-800:])
        tmp.replace(zp)
    return zp, sha256_file(zp)


def add_synth(put, put_file, base, pkg, root, cache_dir):
    """Hand every file of the synthetic package to the builder. put(arcname, bytes) and put_file(arcname, path) write into the package (a tar or a staging folder);
    base = the folder inside the package that is the job's working folder ('' or 'suitename/'). Returns what was shipped (for the build log)."""
    pkg, root = Path(pkg), Path(root)
    n = 0
    for f in sorted(pkg.rglob("*")):
        if f.is_file() and "__pycache__" not in f.parts and f.suffix != ".pyc":
            put("%ssynth/pkg/%s" % (base, f.relative_to(pkg).as_posix()), f.read_bytes())
            n += 1
    for h in HELPERS:
        put("%ssynth/%s" % (base, h), (HERE / h).read_bytes())
    zp, zs = data_zip(root, cache_dir)
    put_file("%ssynth/data.zip" % base, zp)
    put("%ssynth/data.sha256" % base, (zs + chr(10)).encode())
    return {"package_files": n, "data_zip": zp.name, "data_zip_bytes": zp.stat().st_size, "data_zip_sha256": zs}


def overlay_conflicts(base_paths, overlay_paths):
    """The overlay files that REPLACE a file of the base tree (not the ones that only add)."""
    base = set(base_paths)
    return sorted(p for p in overlay_paths if p in base)

"""One Param task of the tax-suite job: rebuild ONE engine tree from the package's hash-named blobs into a private temp folder, run the suite there (tax_suite_runner.py in a child process), remove the folder.

    python tax_suite_task.py --pkg PKG_DIR --label LABEL --out OUT.json [--keep-seconds N]

PKG_DIR has blobs/<sha1> and trees.json = {label: [[path, sha1, executable?],...]}.  A private copy per task, because several tests write into outputs/ and create git repositories."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pkg", required=True)
    ap.add_argument("--label", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--subdir", default="", help="folder inside the rebuilt tree that is the suite's root (default: the whole tree)")
    ap.add_argument("--exec-json", default="", help="instead of the unittest runner: run this command (a JSON list; {ROOT} = the rebuilt folder) inside the folder and pass its output and status through")
    a, rest = ap.parse_known_args()       # everything else (--start, --pattern, --top, --pythonpath...) goes to tax_suite_runner.py
    pkg = Path(a.pkg)
    entries = json.loads((pkg / "trees.json").read_text(encoding="utf-8"))[a.label]
    work = Path(tempfile.mkdtemp(prefix="LPL_taxsuite_%s_" % a.label, dir=os.environ.get("TMPDIR") or "/tmp"))
    try:
        root = work / "engine"
        for path, sha, exe in entries:
            dest = root / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(pkg / "blobs" / sha, dest)
            if exe:
                dest.chmod(0o755)
        print("materialised %d files for %s in %s" % (len(entries), a.label, root), flush=True)
        suite_root = (root / a.subdir) if a.subdir else root
        if a.exec_json:
            cmd = [x.replace("{ROOT}", str(suite_root)) for x in json.loads(a.exec_json)]
            p = subprocess.run(cmd, env=dict(os.environ, PYTHONHASHSEED="0", PYTHONDONTWRITEBYTECODE="1"), cwd=str(suite_root))
            raise SystemExit(p.returncode)
        extra = [str((suite_root / rest[i + 1]).resolve()) for i, x in enumerate(rest) if x == "--pythonpath" and i + 1 < len(rest)]
        env = dict(os.environ, PYTHONHASHSEED="0", PYTHONDONTWRITEBYTECODE="1")
        if extra:
            env["PYTHONPATH"] = os.pathsep.join(extra + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else []))
        p = subprocess.run([sys.executable, "-B", str(Path(__file__).with_name("tax_suite_runner.py")), str(suite_root), a.out] + rest, env=env, cwd=str(suite_root))
        print("runner exit status", p.returncode, flush=True)
        raise SystemExit(0 if p.returncode == 0 else p.returncode)
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()

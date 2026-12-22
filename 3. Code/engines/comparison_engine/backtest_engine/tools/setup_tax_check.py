"""Put the team's tax engine v2 where the back-test finds it: copies branch tax-engine-v2-latest, folder annual_tax_engine/,
into backtest_engine/external/tax_engine/ (git-ignored) with `git archive`. Read-only on git. (B52: v2 computes every tax
figure of a run; without it the run falls back to the transition engine's tax model and says so in tax_source.)
After the merge, when annual_tax_engine/ sits at the repo root, this is not needed: it is found there.

    python tools/setup_tax_check.py [git-ref] [repo-dir]
        git-ref   default origin/tax-engine-v2-latest
        repo-dir  default: the repo this folder sits in (or BT_REPO), for a back-test folder kept outside the clone

The commit used is written to external/tax_engine/SOURCE.txt and reported on every run (tax_source.commit).
"""
import io
import os
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "external" / "tax_engine"


def main(ref="origin/tax-engine-v2-latest", repo=None):
    repo = repo or os.environ.get("BT_REPO") or ROOT
    try:
        top = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=repo, capture_output=True, text=True, check=True).stdout.strip()
        sha = subprocess.run(["git", "rev-parse", "--short", ref], cwd=top, capture_output=True, text=True, check=True).stdout.strip()
        data = subprocess.run(["git", "archive", "--format=tar", ref, "annual_tax_engine"], cwd=top, capture_output=True, check=True).stdout
    except (subprocess.CalledProcessError, FileNotFoundError) as e:
        print(f"could not read {ref} from git in {repo}: {getattr(e, 'stderr', e)}\n"
              f"Fetch it first (git fetch origin {ref.split('/', 1)[-1]}), pass the repo folder, or set BT_TAX_ENGINE to a copy.")
        return 1
    DEST.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(data)) as t:
        for m in t.getmembers():
            if m.name.startswith("/") or ".." in Path(m.name).parts:
                raise SystemExit(f"unsafe path in archive: {m.name}")
        t.extractall(DEST)
    (DEST / "SOURCE.txt").write_text(f"{ref} {sha}\n", encoding="utf-8")
    print(f"tax engine v2 {sha} -> {DEST / 'annual_tax_engine'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))

"""Re-record the integrity baseline of the supplied source material.

`outputs/source_material_manifest_current.json` is the hash of every file under
`CI_PI/`, `Persona/` and `TAX_DATA_STANDARD/`. `tools/generate_reports.py`
compares the working tree against it, and `tools/prepare_git_push.py` refuses to
export material that differs from it. That makes it a tripwire: it must not be
rewritten to silence a surprise.

Rebaselining is legitimate in exactly one case -- a **new supplied release** was
laid down deliberately. Prove it before writing: each package ships its own
`MANIFEST.csv` of publisher hashes, and this program verifies those first. If a
package manifest does not match its files, nothing is written.

    python -I tools/rebaseline_source_manifest.py --check   # verify only
    python -I tools/rebaseline_source_manifest.py           # verify, then write
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / 'outputs' / 'source_material_manifest_current.json'
BASELINE_FOLDERS = ('CI_PI', 'Persona', 'TAX_DATA_STANDARD')
#: Package root -> its own manifest of publisher hashes, relative to that root.
PACKAGE_MANIFESTS = {'CI_PI/ci': 'MANIFEST.csv', 'Persona': 'MANIFEST.csv',
                     'TAX_DATA_FINAL': 'MANIFEST.csv'}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_packages():
    """Check each supplied package against the hashes its publisher shipped."""
    problems = []
    for folder, manifest_name in sorted(PACKAGE_MANIFESTS.items()):
        base = ROOT / folder
        manifest = base / manifest_name
        if not manifest.is_file():
            problems.append('%s: no %s' % (folder, manifest_name))
            continue
        with manifest.open(encoding='utf-8-sig', newline='') as stream:
            rows = list(csv.DictReader(stream))
        for row in rows:
            path = base.joinpath(*row['path'].replace('\\', '/').split('/'))
            if not path.is_file():
                problems.append('%s/%s: missing' % (folder, row['path']))
            elif digest(path) != row['sha256']:
                problems.append('%s/%s: hash differs from the shipped manifest' % (folder, row['path']))
        print('%s: %d manifest entries checked' % (folder, len(rows)))
    return problems


def current_baseline():
    # A compiled cache is a product of whichever interpreter last imported the
    # file, not supplied material: hashing it makes the baseline fail on a
    # Python upgrade for no reason.
    return {path.relative_to(ROOT).as_posix(): digest(path)
            for folder in BASELINE_FOLDERS
            for path in sorted((ROOT / folder).rglob('*'))
            if path.is_file() and '__pycache__' not in path.parts}



def write_lf(path, text):
    """Write with LF endings whatever the platform.

    `state_income_tax_2026.json` is hashed to produce `ruleset_id`, and the
    engine's `.gitattributes` stores it with LF. Letting the platform choose
    would make the same content hash differently on Windows and Linux.
    """
    with open(path, 'w', encoding='utf-8', newline='\n') as stream:
        stream.write(text)

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--check', action='store_true', help='verify and report; write nothing')
    args = parser.parse_args(argv)

    problems = verify_packages()
    if problems:
        print('Supplied packages do not match their own manifests; nothing written:')
        for line in problems[:20]:
            print('  ' + line)
        return 1

    current = current_baseline()
    recorded = json.loads(TARGET.read_text(encoding='utf-8')) if TARGET.is_file() else {}
    changed = sorted(name for name in set(recorded) | set(current)
                     if recorded.get(name) != current.get(name))
    if not changed:
        print('Baseline already matches the working tree (%d files).' % len(current))
        return 0
    print('%d of %d files differ from the recorded baseline.' % (len(changed), len(current)))
    for name in changed[:20]:
        state = 'new' if name not in recorded else 'gone' if name not in current else 'changed'
        print('  %-7s %s' % (state, name))
    if len(changed) > 20:
        print('  ... and %d more' % (len(changed) - 20))
    if args.check:
        return 1
    write_lf(TARGET, json.dumps(current, indent=2, sort_keys=True) + '\n')
    print('Rewrote %s (%d files).' % (TARGET.relative_to(ROOT).as_posix(), len(current)))
    return 0


if __name__ == '__main__':
    sys.exit(main())

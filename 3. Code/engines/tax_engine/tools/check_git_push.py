"""Check the actual staged commit for this project before commit/push."""
from __future__ import annotations

import csv
import hashlib
import os
from pathlib import Path
import subprocess

from prepare_git_push import selected_files

PROJECT = Path(__file__).resolve().parents[1]


def run(*args, input=None):
    result = subprocess.run(['git', '-C', str(PROJECT), *args], input=input, capture_output=True)
    if result.returncode:
        raise ValueError('Git preflight could not read the index')
    return result.stdout


def main():
    repo = Path(run('rev-parse', '--show-toplevel').decode().strip()).resolve()
    branch = run('branch', '--show-current').decode().strip()
    expected = os.environ.get('TAX_PUSH_BRANCH', 'tax_person2')
    if branch != expected:
        raise ValueError('The current branch must be ' + expected)
    prefix = PROJECT.relative_to(repo).as_posix()
    if prefix == '.':
        raise ValueError('Use the annual_tax_engine subfolder in the existing repository clone')
    allowed = {prefix + '/' + name for name in selected_files(PROJECT)}
    names = run('diff', '--cached', '--name-only', '-z', '--diff-filter=ACMR').decode('utf-8').split('\0')
    names = [name for name in names if name]
    if not names:
        raise ValueError('Nothing is staged; run git add -- annual_tax_engine first')
    forbidden_hashes = set()
    path = PROJECT / 'annual_tax/COSTS_V2/ZIP_STAY_OUT_LIST.csv'
    with path.open(encoding='utf-8-sig', newline='') as stream:
        for row in csv.DictReader(stream):
            if row.get('sha256'):
                forbidden_hashes.add(row['sha256'])
    failures = []
    for name in names:
        if name not in allowed:
            failures.append(name + ': outside the reviewed export allowlist')
            continue
        entry = run('ls-files', '--stage', '--', name)
        if entry.startswith(b'120000 '):
            failures.append(name + ': staged symlinks are not part of this export')
            continue
        blob = run('show', ':' + name)
        if hashlib.sha256(blob).hexdigest() in forbidden_hashes:
            failures.append(name + ': content matches a local-only source document')
    deleted = run('diff', '--cached', '--name-only', '-z', '--diff-filter=D').decode('utf-8').split('\0')
    failures.extend(name + ': deletion was not part of this export' for name in deleted if name)
    diff = subprocess.run(['git', '-C', str(repo), 'diff', '--cached', '--check'], capture_output=True, text=True)
    if diff.returncode:
        failures.append('git diff --cached --check reported whitespace/conflict-marker problems')
    if failures:
        raise ValueError('Push preflight STOP:\n' + '\n'.join(failures))
    print(f'PASS: {len(names)} staged files are within the reviewed allowlist; no listed local-only source hashes or deletions.')
    print('This does not certify tax completeness, licensing of additional data, or remote branch freshness.')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError) as error:
        raise SystemExit(str(error))

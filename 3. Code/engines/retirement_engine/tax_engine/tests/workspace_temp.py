"""Temporary test directories with inherited workspace permissions.

Python 3.14's Windows mode 0700 can create inaccessible ACLs inside the
restricted test runner. These test-only directories inherit their parent's ACL.
Only files directly created in the fresh directory are removed, not subtrees.
"""
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4


@contextmanager
def TemporaryDirectory(*, dir):
    parent = Path(dir).resolve(strict=True)
    path = parent / ('test-' + uuid4().hex)
    path.mkdir(mode=0o777)
    try:
        yield str(path)
    finally:
        if path.is_symlink() or path.resolve().parent != parent:
            raise RuntimeError('temporary test directory moved outside its parent')
        for child in path.iterdir():
            if child.is_dir() and not child.is_symlink():
                raise RuntimeError('unexpected directory in temporary test directory')
            child.unlink()
        path.rmdir()

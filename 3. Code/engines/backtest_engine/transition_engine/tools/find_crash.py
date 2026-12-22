"""Find a seed whose run kills the interpreter (a native crash, which no `try` can catch):  python tools/find_crash.py [START=5000] [N=300] [BATCH=10] [WORKERS=8]
Runs batches of seeds of tests/run_generated.py's per-seed job in separate processes; a batch whose process dies is bisected down to the seed(s)."""
import os, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
CODE = ("import sys; sys.path.insert(0, r'%s'); sys.path.insert(0, r'%s'); import run_generated as rg\n"
        "for s in map(int, sys.argv[1:]):\n    rg.one((s, True))\n") % (os.path.join(HERE, '..', 'src'), os.path.join(HERE, '..', 'tests'))


def run(seeds):
    p = subprocess.run([sys.executable, '-c', CODE] + [str(s) for s in seeds], capture_output=True, text=True, timeout=1800)
    return p.returncode, p.stderr[-300:]


def bisect(seeds):
    rc, err = run(seeds)
    if rc == 0:
        return []
    if len(seeds) == 1:
        return [(seeds[0], rc, err.strip().splitlines()[-1] if err.strip() else '')]
    h = len(seeds) // 2
    return bisect(seeds[:h]) + bisect(seeds[h:])


if __name__ == '__main__':
    start = int(sys.argv[1]) if len(sys.argv) > 1 else 5000
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 300
    b = int(sys.argv[3]) if len(sys.argv) > 3 else 10
    w = int(sys.argv[4]) if len(sys.argv) > 4 else 8
    batches = [list(range(s, min(s + b, start + n))) for s in range(start, start + n, b)]
    with ThreadPoolExecutor(max_workers=w) as ex:
        bad = [x for r in ex.map(bisect, batches) for x in r]
    print('seeds that kill or fail the process:', bad if bad else 'none')

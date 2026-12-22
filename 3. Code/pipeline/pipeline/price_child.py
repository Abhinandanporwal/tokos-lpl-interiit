"""CHILD PROCESS: prices one request with the transition engine and writes the answer. A separate process because HiGHS can segfault (limitation 121): the parent survives and retries.

    python price_child.py REQUEST.json ANSWER.json
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for p in (os.path.join(ROOT, "site"), os.path.join(ROOT, "engines", "transition", "src"), os.path.join(ROOT, "engines", "transition")):
    if os.path.isdir(p) and p not in sys.path:
        sys.path.insert(0, p)


def main():
    req = json.load(open(sys.argv[1], encoding="utf-8"))
    from transition.gateway import price
    ans = price(req)
    json.dump(ans, open(sys.argv[2], "w", encoding="utf-8"), default=str)
    print("PRICED")


if __name__ == "__main__":
    main()

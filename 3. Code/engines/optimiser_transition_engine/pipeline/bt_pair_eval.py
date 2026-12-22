"""BACK-TEST of the chosen PIs against their CIs (master-engine track, D-042).  Reads result rows (hub / Param / local jsonl) that carry `best_pi`, runs the back-test engine's run_pair(ci, pi) on the DESIGN period only
(Dec 2016 to Oct 2024: the 24-month holdout is not touched, MASTER_ENGINE_2026-11-19/PROTOCOL.md) and writes one jsonl line per client.

    python pipeline/bt_pair_eval.py ROWS.jsonl --arm C --clients-dir loop/campaign/J83 --out loop/logs/bt_pairs_J83.jsonl [--limit 50]

The CI / persona of a generated client are read from <clients-dir>/c/<id>.json and p/<id>.json; real clients (CLxxx) from CLIENTS_100_2026-11-16.  The back-test engine is the branch copy in REPO_BRANCHES_2026-11-19 (read only)."""
from __future__ import annotations

import argparse
import json
import os
import sys
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parent.parent
PROJECT = ROOT.parent
BTR = PROJECT / "REPO_BRANCHES_2026-11-19" / "backtest-engine"
sys.path[:0] = [str(BTR / "backtest_engine"), str(ROOT / "engines" / "transition" / "src")]      # the CURRENT transition engine (D-034..D-037: SE tax, QBI, passive pool), not the older copy inside the back-test branch (VERSION_MAP)
CL = PROJECT / "CLIENTS_100_2026-11-16"


def find(d, key):
    if isinstance(d, dict):
        if key in d:
            return d[key]
        for v in d.values():
            r = find(v, key)
            if r is not None:
                return r
    return None


_BT = {}


def pair(ci, pi, persona, span=("2016-12", "2024-10"), _allow_holdout=False):
    """CI against PI on the design period; returns the back-test engine's comparison dict (refuses a window that ends after the design period)"""
    cwd = os.getcwd()
    os.chdir(BTR / "backtest_engine")
    try:
        from btengine.api import Backtester, PROPOSED_FEE
        bt = _BT.get("bt") or _BT.setdefault("bt", Backtester())
        st = {"mode": "full", "tax_audit": False, "span": list(span)}
        cs = bt.common_span([(ci, persona, None, dict(st)), (pi, persona, None, dict(st))])     # the months BOTH portfolios cover (a product that starts late shortens the pair), then cut at the design end
        if cs is not None:
            st["span"] = [max(cs[0], span[0]), min(cs[1], span[1])]
        fee = PROPOSED_FEE["base"]
        ci_res = bt.run(ci, persona, None, dict(st, fee_for_unstated=fee))              # ci_fee 'same' (B50): the CI's unstated fees equal the PI's
        pi_res = bt.run(pi, persona, None, dict(st, fee_for_unstated=fee))
        cmp = bt.compare(ci_res, pi_res)
        w = (cmp.get("window") or {})
        if w.get("end") and w["end"] > span[1]:
            raise RuntimeError("the window ends after the requested span: " + str(w))
        if not _allow_holdout and w.get("end") and w["end"] > "2024-10":
            raise RuntimeError("the window reads holdout months (after 2024-10): use holdout_eval.py, once (PROTOCOL entry 2)")
        return cmp
    finally:
        os.chdir(cwd)


def pair_many(ci, pis, persona, span=("2016-12", "2024-10"), _allow_holdout=False):
    """CI against SEVERAL PIs ({label: doc}) with the CI run ONCE; the comparison of each is the back-test engine's own. Returns {label: cmp or {'error':...}}"""
    cwd = os.getcwd()
    os.chdir(BTR / "backtest_engine")
    out = {}
    try:
        from btengine.api import Backtester, PROPOSED_FEE
        bt = _BT.get("bt") or _BT.setdefault("bt", Backtester())
        fee = PROPOSED_FEE["base"]
        for lab, pi in pis.items():
            try:
                st = {"mode": "full", "tax_audit": False, "span": list(span)}
                cs = bt.common_span([(ci, persona, None, dict(st)), (pi, persona, None, dict(st))])
                if cs is not None:
                    st["span"] = [max(cs[0], span[0]), min(cs[1], span[1])]
                key = (id(ci), tuple(st["span"]))
                ci_res = _BT.setdefault("ci_cache", {}).get(key)
                if ci_res is None:
                    ci_res = bt.run(ci, persona, None, dict(st, fee_for_unstated=fee))
                    _BT["ci_cache"] = {key: ci_res}                       # one cached CI run per client and span
                pi_res = bt.run(pi, persona, None, dict(st, fee_for_unstated=fee))
                cmp = bt.compare(ci_res, pi_res)
                w = (cmp.get("window") or {})
                if w.get("end") and w["end"] > span[1]:
                    raise RuntimeError("window ends after the requested span: " + str(w))
                if not _allow_holdout and w.get("end") and w["end"] > "2024-10":
                    raise RuntimeError("holdout months")
                out[lab] = cmp
            except Exception as e:  # noqa: BLE001
                out[lab] = {"error": repr(e)[:200]}
        return out
    finally:
        os.chdir(cwd)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("rows")
    ap.add_argument("--arm", default="C")
    ap.add_argument("--clients-dir", default="")
    ap.add_argument("--out", required=True)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--span", default="2016-12,2024-10")
    a = ap.parse_args()
    a.rows, a.out = str(Path(a.rows).resolve()), str(Path(a.out).resolve())
    if a.clients_dir:
        a.clients_dir = str(Path(a.clients_dir).resolve())
    os.chdir(BTR / "backtest_engine")
    from btengine.api import Backtester
    bt = Backtester()
    span = a.span.split(",")
    rows = [json.loads(l) for l in open(a.rows, encoding="utf-8")]
    rows = [r for r in rows if r.get("kind") == "client" and r["client"].endswith("__" + a.arm) and r.get("best_pi")]
    if a.limit:
        rows = rows[: a.limit]
    done = set()
    outp = Path(a.out)
    if outp.exists():
        done = {json.loads(l)["client"] for l in outp.read_text(encoding="utf-8").splitlines() if l.strip()}
    with open(outp, "a", encoding="utf-8") as f:
        for r in rows:
            base = r["client"].rsplit("__", 1)[0]
            if base in done:
                continue
            try:
                if base.startswith("CL"):
                    ci = json.load(open(CL / "ci" / f"{base}_ci.json", encoding="utf-8"))
                    persona = json.load(open(CL / "personas" / f"{base}.json", encoding="utf-8"))
                else:
                    d = Path(a.clients_dir)
                    d = d if d.is_absolute() else ROOT / d
                    ci = json.load(open(d / "c" / f"{base}.json", encoding="utf-8"))
                    persona = json.load(open(d / "p" / f"{base}.json", encoding="utf-8"))
                # NOT bt.run_pair: it replaces `span` by the full common span of the two records, which would read the holdout (found 19 Nov). The same two calls, with our span:
                from btengine.api import PROPOSED_FEE
                st = {"mode": "full", "tax_audit": False, "span": span}
                cs = bt.common_span([(ci, persona, None, dict(st)), (r["best_pi"], persona, None, dict(st))])     # the months BOTH portfolios cover (a product that starts late shortens the pair), then cut at the design end
                if cs is not None:
                    first, last = max(cs[0], span[0]), min(cs[1], span[1])
                    st["span"] = [first, last]
                fee = PROPOSED_FEE["base"]
                ci_res = bt.run(ci, persona, None, dict(st, fee_for_unstated=fee))          # ci_fee 'same' (B50): the CI's unstated fees equal the PI's
                pi_res = bt.run(r["best_pi"], persona, None, dict(st, fee_for_unstated=fee))
                cmp = bt.compare(ci_res, pi_res)
                w = (cmp.get("window") or {})
                if w.get("end") and w["end"] > span[1]:
                    raise RuntimeError("the window ends after the design period: " + str(w))
                rec = {"client": base, "choice": (r.get("choice") or {}).get("best"), "advantage10": (r.get("choice") or {}).get("best_advantage"), "cmp": cmp}
            except Exception as e:  # noqa: BLE001
                rec = {"client": base, "error": repr(e)[:300]}
            f.write(json.dumps(rec, default=str) + "\n")
            f.flush()


if __name__ == "__main__":
    main()

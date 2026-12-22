"""Phase 6: invariants on whole runs. Three SYNTHETIC generator  households of different shapes are run end to end
(`run_cli`, one process each, in parallel through tools/robustness.py) and every file they wrote is re-checked from the
files alone: run.json always written; every strategy ok / skipped / infeasible with a reason; no absolute path in any
file (the harness's own `clean` mark, which scans every.json /.csv);
per book: check_book clean (total identity, book = held - sold + bought, per-pot self-financing, locked and unsellable lots
untouched, caps, A4 floor, max tax), the PI's total = the CI's + outside cash used - tax - cost (recomputed here, not read
from the writer), held-away accounts unchanged, and the PI round trip <= $1 per instrument x pot and x account.

Run: python tests/test_invariants.py   (about 8 minutes: three households in parallel)
"""
from __future__ import annotations

import json
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "tools"))

from _gen import GEN_DATA_ROOT, GEN_DIR  # noqa: E402
from _harness import run_tests, skip  # noqa: E402

SHAPES = [("auto", 7201), ("acct_all_ten", 7202), ("annuity_yes", 7203)]
_S: dict = {}


def runs() -> list[dict]:
    """[{label, dir, row}] for the three households (generated and run once)."""
    if "r" in _S:
        return _S["r"]
    if not (GEN_DIR / "generator_V2_3.py").exists() or not GEN_DATA_ROOT.exists():
        skip("generator V2.3 or its data root is not next to this package")
    import robustness as R
    R.OUT = Path(tempfile.mkdtemp(prefix="optengine_inv_"))
    by_name = {s["name"]: s for s in R.shapes()}
    plan = [{**by_name[n], "seed": seed, "label": f"I{seed}_{n}"} for n, seed in SHAPES]
    gen = R.generate(plan, "inv")
    assert all(g["gen"] == "ok" for g in gen), [g.get("gen_error") for g in gen]
    (R.OUT / "inv" / "runs").mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(3) as ex:
        rows = list(ex.map(lambda g: R.run_one(g, "inv"), gen))
    _S["r"] = [{"label": r["label"], "dir": R.OUT / "inv" / "runs" / r["label"], "row": r} for r in rows]
    return _S["r"]


def ci_total(doc: dict) -> float:
    return sum(float(h["market_value"]) for a in doc["accounts"] for h in a["holdings"])


def books(r) -> list:
    """[(actions dict, PI dict | None)] of every book the run wrote."""
    out = []
    for f in sorted((r["dir"] / "pis").glob("*_actions.json")):
        pi = f.with_name(f.name.replace("_actions.json", ".json"))
        out.append((json.loads(f.read_text(encoding="utf-8")), json.loads(pi.read_text(encoding="utf-8")) if pi.exists() else None))
    return out


def test_run_json_is_written_and_every_strategy_is_typed():
    for r in runs():
        run = json.loads((r["dir"] / "run.json").read_text(encoding="utf-8"))
        assert run["strategies"], r["label"]
        for s in run["strategies"]:
            assert s["status"] in ("ok", "skipped", "infeasible"), (r["label"], s)
            assert s["status"] == "ok" or s.get("reason"), (r["label"], s)


def test_whole_run_has_no_problem_by_the_harness_rules():   # includes: no absolute path in any file written
    for r in runs():
        assert r["row"]["clean"], (r["label"], r["row"]["problems"])


def test_every_book_passes_check_book_and_round_trips():
    n = 0
    for r in runs():
        for a, _ in books(r):
            n += 1
            flags = [x for x in (a.get("flags") or {}).get("check_book", []) if not x.startswith(("solver status", "exact-tax loop", "liquidity reserve short", "tax refund"))]
            assert not flags, (r["label"], a["label"], flags)
            rt = a.get("roundtrip") or {}
            if a.get("placement_status") in (None, "ok", "written"):
                assert rt.get("ok") and rt["max_gap_pot"] <= 1.0 and rt["max_gap_account"] <= 1.0, (r["label"], a["label"], rt)
    assert n >= 3, "fewer than three books were written in total"


def test_each_pi_total_is_the_ci_total_less_tax_and_cost():
    for r in runs():
        ci = json.loads(Path(r["row"]["ci"]).read_text(encoding="utf-8"))
        total0 = ci_total(ci)
        for a, pi in books(r):
            if pi is not None:
                want = total0 + a["tax"]["cash_for_taxes_used"] - a["tax"]["exact_tax"] - a["cost"]["total"]
                assert abs(ci_total(pi) - want) <= 1.0 + 1e-6 * total0, (r["label"], a["label"], ci_total(pi), want)


def test_held_away_and_restricted_accounts_are_never_touched():
    for r in runs():
        ci = json.loads(Path(r["row"]["ci"]).read_text(encoding="utf-8"))
        fixed = {a["account_id"]: sorted((h["holding_id"], round(float(h["market_value"]), 2)) for h in a["holdings"])
                 for a in ci["accounts"] if a.get("scope") != "in_scope"}
        for a, pi in books(r):
            if pi is None:
                continue
            got = {x["account_id"]: sorted((h["holding_id"], round(float(h["market_value"]), 2)) for h in x["holdings"])
                   for x in pi["accounts"] if x.get("scope") != "in_scope"}
            assert got == fixed, (r["label"], a["label"], "an out-of-scope account changed")


def test_candidates_csv_gives_every_ok_book_a_feasibility_and_every_gap_a_reason():
    for r in runs():
        c = pd.read_csv(r["dir"] / "candidates.csv")
        assert {"feasible", "status", "flags", "placement_status"} <= set(c.columns), r["label"]
        ok = c[c.status == "ok"]
        assert ok.feasible.notna().all(), (r["label"], "a book without a feasible mark")
        gaps = c[c.status != "ok"]
        assert gaps["flags"].fillna("").str.len().gt(0).all(), (r["label"], gaps.strategy.tolist(), "a gap without a reason")


if __name__ == "__main__":
    run_tests(globals())

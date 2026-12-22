"""Back-test one or more CI-shaped portfolios on the same market history.

    python run_backtest.py JOB_DIR

JOB_DIR holds `input.json` ({persona, portfolios, years, fee_for_unstated})
and receives `progress.jsonl`, then `result.json` or `error.json`.

WHY THIS EXISTS SEPARATELY
The comparison engine already back-tests, but it does so inside its own
pipeline on one fixed window, and our adapter keeps two fields out of the
sixty it produces. Problem statement 3.1 asks for back-testing in its own
right, over "configurable periods such as 1, 3, 5, and 10 years" -- so it gets
its own lane, like the projection does, and the numbers survive.

Nothing in the engine's tree is edited: this imports `btengine.api` and
nothing more. The engine lives inside the comparison engine's checkout
because that is where the team ships it, together with the price panel it
needs.
"""
from __future__ import annotations

import json
import os
import sys
import time
import traceback
from pathlib import Path

JOB = Path(sys.argv[1]).resolve()
OUT = JOB / "backtest"
ROOT = Path(os.environ["BACKTEST_ENGINE_ROOT"]).resolve()


def emit(log, stage: str, **fields) -> None:
    log.write(json.dumps({"t": round(time.time(), 3), "stage": stage, **fields}) + "\n")
    log.flush()
    os.fsync(log.fileno())


def _load():
    """The engine's own sys.path, assembled the way cmpengine.paths does it.

    The tax engine is found through BT_TAX_ENGINE (btengine/tax_v2.py reads
    it), so the back-test uses the same tax provider the comparison engine
    gives it rather than whatever happens to be importable.
    """
    for sub in ("backtest_engine", "comparison_engine", "retirement_engine",
                "retirement_engine/tax_engine", "transition_engine/src"):
        p = ROOT / sub
        if p.is_dir() and str(p) not in sys.path:
            sys.path.insert(0, str(p))
    tax = ROOT / "retirement_engine" / "tax_engine"
    if tax.exists():
        os.environ.setdefault("BT_TAX_ENGINE", str(tax))
    os.chdir(ROOT / "backtest_engine")
    from btengine.api import Backtester, PROPOSED_FEE      # noqa: PLC0415
    from btengine.report import strip_internal             # noqa: PLC0415
    # The flat view -- cagr_net_tax, volatility, max_drawdown and the other
    # sixty fields -- is assembled by the comparison engine, not the back-test
    # engine. Reuse theirs rather than writing a second reading of the same
    # nested result that can drift from it.
    from cmpengine.metrics import backtest_metrics          # noqa: PLC0415
    return Backtester, PROPOSED_FEE, strip_internal, backtest_metrics


def _span_for(full, years: int | None):
    """The last `years` whole years of the common window, or all of it.

    PS 3.1 wants 1, 3, 5 and 10-year periods. The engine takes a span as
    ("YYYY-MM", "YYYY-MM"); shortening the end is never right -- a back-test
    that stops early is not a shorter back-test, it is an older one -- so the
    start moves and the end stays put.
    """
    if not full or not years:
        return full
    end = full[1]
    y, m = (int(x) for x in end.split("-"))
    start = f"{y - years:04d}-{m:02d}"
    return [max(start, full[0]), end]


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    log = (OUT / "progress.jsonl").open("a", encoding="utf-8")
    spec = json.loads((JOB / "input.json").read_text(encoding="utf-8"))
    persona = spec["persona"]
    portfolios: dict = spec["portfolios"]
    periods = spec.get("years") or [None]

    emit(log, "start", portfolios=len(portfolios), periods=[p or "full" for p in periods])
    try:
        Backtester, PROPOSED_FEE, strip_internal, backtest_metrics = _load()
        bt = Backtester()
        fee = spec.get("fee_for_unstated", PROPOSED_FEE["base"])
        base = {"tax_provider": "v2", "walk_forward": None, "proxy_run": False,
                "use_proxies": bool(spec.get("use_proxies", False))}

        # One common window across every portfolio, so the comparison is
        # like for like. Without it each is tested on its own months and the
        # differences are partly calendar, not portfolio.
        full = bt.common_span([(rec, persona, None, dict(base))
                               for rec in portfolios.values()])
        flags = []
        if full is None:
            flags.append("no common window covers every portfolio: each is tested on its "
                         "own months, so the comparison between them is not like for like")
        emit(log, "window", span=full)

        out: dict = {"window": full, "flags": flags, "by_period": {}}
        done = 0
        total = len(portfolios) * len(periods)
        for years in periods:
            span = _span_for(full, years)
            key = f"{years}y" if years else "full"
            out["by_period"][key] = {"span": span, "by_portfolio": {}}
            for name, record in portfolios.items():
                st = dict(base, fee_for_unstated=fee)
                if span:
                    st["span"] = span
                try:
                    r = bt.run(record, persona, None, st)
                    flat = backtest_metrics(strip_internal(r), None)
                    # The flattener keeps the engine's one-line message and
                    # drops its `details`, which is where the actual complaint
                    # is -- "ci.persona_id differs from the persona" and the
                    # like, up to forty of them. A refusal nobody can act on
                    # is barely better than no refusal at all, so carry them.
                    if flat.get("status") not in (None, "ok"):
                        flat = dict(flat, details=_details(r))
                    out["by_period"][key]["by_portfolio"][name] = flat
                except Exception as e:                              # noqa: BLE001
                    # One portfolio that cannot be tested is a gap in the
                    # table, not the end of the run.
                    out["by_period"][key]["by_portfolio"][name] = {
                        "status": "failed", "error": f"{type(e).__name__}: {e}"[:300]}
                done += 1
                emit(log, "portfolio", id=name, period=key, done=done, total=total)

        out["engine_version"] = _engine_version()
        out["seconds"] = round(time.time() - _T0, 1)
        (OUT / "result.json").write_text(json.dumps(out, default=str), encoding="utf-8")
        emit(log, "complete", seconds=out["seconds"])
        log.close()
        return 0
    except BaseException as e:                                      # noqa: BLE001
        (OUT / "error.json").write_text(json.dumps(
            {"error": f"{type(e).__name__}: {e}"[:500],
             "trace": traceback.format_exc()[-3000:]}), encoding="utf-8")
        emit(log, "failed", error=f"{type(e).__name__}: {e}"[:200])
        log.close()
        return 1


def _details(r) -> list[str]:
    """The engine's own list of what is wrong with the record.

    `btengine.intake.read` returns {'code', 'message', 'details'} and the
    result carries it through; where exactly depends on how far the run got,
    so look rather than assume a path, and return nothing rather than guess.
    """
    seen: list[str] = []

    def walk(o, depth=0):
        if depth > 4 or len(seen) >= 40:
            return
        if isinstance(o, dict):
            d = o.get("details")
            if isinstance(d, list):
                seen.extend(str(x)[:300] for x in d)
            for v in o.values():
                walk(v, depth + 1)
        elif isinstance(o, list):
            for v in o[:40]:
                walk(v, depth + 1)

    walk(r)
    return seen[:40]


def _engine_version() -> str:
    try:
        import btengine                                              # noqa: PLC0415
        return str(getattr(btengine, "__version__", "") or "btengine")
    except Exception:                                                # noqa: BLE001
        return "btengine"


_T0 = time.time()

if __name__ == "__main__":
    raise SystemExit(main())

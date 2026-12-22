"""Price each move of the advisor's proposal on its own.

    python run_moves.py JOB_DIR

JOB_DIR holds `moves/input.json` ({persona, ci, moves}). This writes, into
JOB_DIR/moves:

    progress.jsonl   one line per move, as it is priced
    result.json      every move with its own bill
    error.json       only when the stage could not run at all

WHY

The client is told the proposal costs one number. It is usually three or four
independent decisions, and the expensive one is rarely the one the advisor is
thinking about: on a real client here, 90% of the money moved sat inside the
employer plans, where it costs nothing in tax, while the visible trades in the
taxable account carried the whole bill. Splitting the proposal shows which
part is worth defending.

Each move was built by `app/moves.py` as a complete gateway proposal, so this
file only sends them. The transition engine is reached through the back-test
engine's bridge (`btengine.te.gateway`), which is how the comparison engine
reaches it too -- the same engine, the same tax tables, so these costs can sit
on the same page as the comparison's without reconciling two models.

Nothing in any engine tree is touched. This reads them.
"""
from __future__ import annotations

import json
import os
import sys
import time
import traceback
from pathlib import Path

JOB = Path(sys.argv[1]).resolve()
OUT = JOB / (sys.argv[2] if len(sys.argv) > 2 else "moves")
ENGINE_ROOT = Path(os.environ["COMPARISON_ENGINE_ROOT"]).resolve()


def _only(ci: dict, keep: list[str]) -> dict:
    """The client's portfolio with every account but `keep` put out of reach.

    An account whose `scope` is not `in_scope` stays in the portfolio but
    leaves the engine's weight base (model.py), so the engine may not trade
    it. That is the only way to ask "what does THIS part of the proposal
    cost": weights are proportions of everything tradeable and the engine
    chooses the placement, so against the full portfolio it answers a
    different question -- on the client here it reached the advisor's
    proportions by selling $200k of SWPPX in the taxable account, which the
    advisor never proposed.

    This changes a COPY, and only the `scope` field. Nothing is added,
    removed or revalued, and the client's own file is untouched. `held_away`
    is one of the three values the CI schema allows.
    """
    if not keep:
        return ci
    import copy as _copy
    out = _copy.deepcopy(ci)
    want = set(keep)
    for a in out.get("accounts") or []:
        # Scope is only ever REMOVED, never granted: an account the client's
        # own record puts out of reach stays out of reach.
        if a.get("account_id") not in want:
            a["scope"] = "held_away"
    # `value_by_scope` is a derived total and intake checks it against the
    # accounts: changing a scope without it makes the record illegal
    # ("value_by_scope.in_scope is 275692.94, accounts give 47768.22"). It is
    # recomputed from the accounts rather than adjusted, so it cannot drift.
    if isinstance(out.get("value_by_scope"), dict):
        totals = {"in_scope": 0.0, "held_away": 0.0, "restricted": 0.0}
        for a in out.get("accounts") or []:
            scope = str(a.get("scope") or "in_scope")
            if scope in totals:
                totals[scope] += float(a.get("value") or 0.0)
        out["value_by_scope"] = {k: round(v, 2) for k, v in totals.items()}
    return out


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    log = (OUT / "progress.jsonl").open("a", encoding="utf-8")

    def say(**line):
        try:
            log.write(json.dumps({"t": round(time.time(), 3), **line}, default=str) + "\n")
            log.flush()
            os.fsync(log.fileno())
        except OSError:
            pass

    try:
        spec = json.loads((OUT / "input.json").read_text(encoding="utf-8"))
    except OSError as e:
        (OUT / "error.json").write_text(
            json.dumps({"code": "no_input", "message": str(e)}), encoding="utf-8")
        return 1

    sys.path.insert(0, str(ENGINE_ROOT))
    os.chdir(ENGINE_ROOT)

    t0 = time.time()
    persona, ci = spec["persona"], spec["ci"]
    wanted = spec.get("moves") or []
    say(stage="start", moves=len(wanted), labels=[m.get("label") for m in wanted])

    try:
        from cmpengine import paths as _paths
        _paths.backtest()
        from btengine import te

        out_moves = []
        for i, mv in enumerate(wanted, 1):
            key, label = mv.get("key"), mv.get("label")
            say(stage="move", n=i, of=len(wanted), key=key, label=label,
                kind=mv.get("kind"))
            req = {
                "request_id": f"move-{key}",
                "ci": _only(ci, mv.get("trade_only") or []), "persona": persona,
                # Exactly what app/moves.py built: `pi`, or `moves` + a
                # proposal that changes nothing.
                **(mv.get("request") or {}),
                "options": {"mode": "exact", "detail": "full", "record": False},
            }
            one = {"key": key, "kind": mv.get("kind"), "label": label,
                   "accounts": mv.get("accounts") or [],
                   "value_moved": mv.get("value_moved"),
                   "changes": mv.get("changes") or [],
                   "note": mv.get("note") or ""}
            if not (mv.get("request") or {}):
                # Nothing to price: the account is outside what this engine
                # trades. Reported with its reason, because a change the
                # advisor proposed and nobody can execute is the most
                # important thing on the page, not an omission.
                one.update(status="not_priced", error=mv.get("note") or "not tradeable")
                out_moves.append(one)
                say(stage="move.skipped", key=key, reason="not tradeable")
                continue
            try:
                ans = te.gateway.price(req)
            except BaseException as e:                          # noqa: BLE001
                one.update(status="failed",
                           error=f"{type(e).__name__}: {str(e)[:300]}")
                out_moves.append(one)
                say(stage="move.failed", key=key, code=type(e).__name__)
                continue

            r0 = ((ans.get("results") or [{}])[0]) or {}
            res = r0.get("result") or {}
            if ans.get("status") not in ("ok", "partial") or r0.get("status") != "ok":
                # The engine's own refusal, kept whole. A move it will not
                # price is a finding about the proposal, not a gap in this
                # report.
                one.update(
                    status="refused",
                    error=((ans.get("error") or {}).get("message")
                           or (r0.get("error") or {}).get("message")
                           or r0.get("status") or ans.get("status")),
                )
            else:
                summary = r0.get("summary") or {}
                one.update(
                    status="ok",
                    trusted=bool(r0.get("trusted")),
                    cost=summary.get("grand_total_cost"),
                    cost_share_of_base=summary.get("grand_cost_fraction_of_base"),
                    weights_cost=summary.get("weights_cost"),
                    moves_cost=summary.get("moves_cost"),
                    by_category=summary.get("by_category") or {},
                    # The itemised bill: the lines are what make a cost
                    # explicable rather than merely stated.
                    ledger=[x for x in (res.get("ledger") or [])
                            if isinstance(x, dict)][:40],
                    flags=[str(f) for f in (res.get("flags") or [])][:12],
                    warnings=[w.get("message") for w in (r0.get("warnings") or [])
                              if isinstance(w, dict)][:6],
                )
            out_moves.append(one)
            say(stage="move.done", key=key, status=one.get("status"),
                cost=one.get("cost"))

        total = sum(float(m.get("cost") or 0.0)
                    for m in out_moves if m.get("status") == "ok")
        result = {
            "moves": out_moves,
            "notes": spec.get("notes") or [],
            # The separate costs do NOT have to add up to the cost of doing
            # everything at once: done together the moves share one tax year,
            # and a bracket filled by one move is paid for by the next. The
            # sum is reported so a reader can see the difference rather than
            # assume there is none.
            "sum_of_separate_costs": round(total, 2),
            "n_ok": sum(1 for m in out_moves if m.get("status") == "ok"),
            "status": ("ok" if out_moves and all(m.get("status") == "ok" for m in out_moves)
                       else "partial" if any(m.get("status") == "ok" for m in out_moves)
                       else "unavailable"),
            "seconds": round(time.time() - t0, 1),
        }
        (OUT / "result.json").write_text(json.dumps(result, default=str), encoding="utf-8")
        say(stage="complete", n=len(out_moves), ok=result["n_ok"],
            sum_of_separate_costs=result["sum_of_separate_costs"],
            seconds=result["seconds"])
        log.close()
        return 0
    except BaseException as e:                                  # noqa: BLE001
        (OUT / "error.json").write_text(json.dumps({
            "code": type(e).__name__, "message": str(e)[:600],
            "trace": traceback.format_exc()[-3000:]}), encoding="utf-8")
        say(stage="failed", code=type(e).__name__, message=str(e)[:300])
        log.close()
        return 1


if __name__ == "__main__":
    sys.exit(main())

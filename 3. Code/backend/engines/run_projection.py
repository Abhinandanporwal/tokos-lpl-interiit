"""Project every portfolio of one client through one shared set of market paths.

    python run_projection.py JOB_DIR

JOB_DIR holds `projection/input.json` ({persona, portfolios, paths, seed,
last_age}). This writes, into JOB_DIR/projection:

    progress.jsonl       one line per portfolio finished
    result.json          {comparison_key, paths, by_candidate, ...}
    error.json           only when the stage itself could not start

WHY THE WORK IS ARRANGED THIS WAY

The engine's own generator says it plainly: "the class paths do not depend on
the portfolio (only the horizon does), so two portfolios of the same client
share identical paths." So one scenario set serves every candidate, which is
both far cheaper and the only way the answers are comparable -- the engine
publishes a `comparison_key` precisely so a reader can check that they were
measured against the same future.

Three measured facts shape the rest:

  * Paths batch. The tax cache lives on the engine's RealTax instance for a
    whole `project()` call, so it is shared across paths: the average tax call
    falls from 3.49 ms at one path to 0.86 ms at forty. All paths therefore go
    in ONE call per portfolio, never one call per path.
  * Portfolios are independent, so the parallelism goes there. Each worker
    rebuilds the identical set from the same seed (about four seconds,
    concurrent) rather than pickling a million dicts between processes;
    determinism across processes was verified before this was written.
  * The policy lookup index is worth ~13x on the tax engine and is on by
    default. Nothing here may unset ANNUAL_TAX_POLICY_INDEX.

Nothing in the engine's own tree is read-modified or written to. It is another
team's repository: this file imports it and nothing more.
"""
from __future__ import annotations

import json
import math
import os
import sys
import time
import traceback
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

JOB = Path(sys.argv[1]).resolve()
OUT = JOB / "projection"
ENGINE_ROOT = Path(os.environ["PROJECTION_ENGINE_ROOT"]).resolve()

# Checkpoints the problem statement names; plus 100, where the projection ends.
CHECKPOINT_AGES = (70, 80, 90, 100)


def _engine():
    """Import the projection engine, once per process."""
    for p in (str(ENGINE_ROOT), str(ENGINE_ROOT / "tax_engine")):
        if p not in sys.path:
            sys.path.insert(0, p)
    # It resolves its own data relative to its folder.
    os.chdir(ENGINE_ROOT)
    import retirement                                      # noqa: PLC0415
    from retirement import path_generator                  # noqa: PLC0415
    return retirement, path_generator


_STATE: dict = {}


def _resolve_last_age(persona: dict, last_age):
    """Turn the word "auto" into the number the engine would have chosen.

    `project()` understands "auto" -- it resolves it through the shared
    horizon rule -- but the PATH GENERATOR does not: it has to know how many
    months to build, and it reached `int("auto")`. Every candidate came back
    `ValueError: invalid literal for int() with base 10: 'auto'`, 0 of 15,
    and the stage reported `unavailable`.

    So resolve it here by CALLING the engine's own `horizon_rule` -- the same
    two functions `project()` calls, in the same order, with the same fallback
    -- and hand the number to both. Re-deriving the rule ourselves would be a
    second opinion about the client's lifetime living next to the engine's;
    this is the engine's own opinion, asked once and early.

    Nothing in the engine's tree is changed. What IS taken over is the moment
    of the decision, and that has a cost: `project()` also records
    `last_age_source` when it resolves "auto" itself, and a caller who hands
    it a number never sees that line. So the source is rebuilt here from the
    same facts and returned, to be written into our own output -- a number on
    a page with no account of where it came from is the thing this codebase
    is least willing to ship.

    -> (last_age, H or None, source sentence)
    """
    if last_age != "auto":
        return int(last_age), None, "given by the caller"
    try:
        _engine()                                          # sys.path and cwd first
        from retirement import horizon_rule as _hr, synth_link as _sl   # noqa: PLC0415
        H = _hr.horizon(_sl.synth(), persona)
        if H is not None:
            return (int(_hr.last_age(H)), int(H),
                    "mortality horizon %s (%s)" % (H, _hr.LABEL))
    except Exception as e:                                 # noqa: BLE001
        # Said, not swallowed: falling back to 100 silently would look like a
        # decision rather than a missing package.
        return 100, None, "default 100 (horizon rule unavailable: %s)" % (
            type(e).__name__,)
    return 100, None, "default 100 (package not configured)"


def _scenario(persona: dict, any_portfolio: dict, paths: int, seed: int, last_age: int):
    """The shared paths. Built once per process and kept."""
    if "scen" not in _STATE:
        retirement, pg = _engine()
        _STATE["retirement"] = retirement
        # output='lists' is not a preference: project() reads lists of dicts,
        # and the faster 'arrays' form raises inside monthly_to_yearly.
        _STATE["scen"] = pg.generate_for_portfolio(
            any_portfolio, persona, last_age=last_age, paths=paths, seed=seed,
            output="lists",
        )["scenario_set"]
    return _STATE["retirement"], _STATE["scen"]


def _pct(sorted_vals: list[float], q: float) -> float:
    """Linear-interpolated percentile of an already sorted list."""
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    i = q * (len(sorted_vals) - 1)
    lo = int(i)
    hi = min(lo + 1, len(sorted_vals) - 1)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (i - lo)


def _wealth_by_age(res: dict) -> dict:
    """Money by age: the tenth, the middle and the ninetieth of every path.

    The summary answers "will it last" -- a probability by age -- and "how much
    is left" only at the very end. Neither says how the money gets there, which
    is the shape an advisor actually reads: whether a portfolio drains steadily,
    holds flat, or grows a long tail.

    It is all in `res["path"]` already: one row per path per year, carrying
    `age_primary` and `wealth_end`. The comparison engine builds the same fan
    from the same numbers; this keeps it on our own projection lane so the
    panel that runs a projection can show it without a decision stage.

    Percentiles across paths at each age -- NOT one path's line. The p10 curve
    is "the tenth-worst outcome at each age", which is not any single life.
    """
    rows = res.get("path") or []
    by_age: dict[int, list[float]] = {}
    for r in rows:
        age, w = r.get("age_primary"), r.get("wealth_end")
        if age is None or w is None:
            continue
        by_age.setdefault(int(age), []).append(float(w))
    if not by_age:
        return {}
    ages = sorted(by_age)
    out: dict[str, list] = {"ages": ages, "p10": [], "p50": [], "p90": []}
    for a in ages:
        v = sorted(by_age[a])
        out["p10"].append(round(_pct(v, 0.10), 2))
        out["p50"].append(round(_pct(v, 0.50), 2))
        out["p90"].append(round(_pct(v, 0.90), 2))
    # How many paths stood behind each age, so a reader can tell a thin tail
    # from a thick one rather than assume every age was measured alike.
    out["n"] = [len(by_age[a]) for a in ages]
    return out


def _summarise(res: dict, paths: int) -> dict:
    """The engine's summary, reduced to what a reader is shown."""
    s = res.get("summary") or {}
    shortfall = s.get("share_of_paths_with_any_shortfall")
    p = None if shortfall is None else 1.0 - float(shortfall)

    # How uncertain that share is, given it was counted over `paths` draws.
    # The textbook sqrt(p(1-p)/n) collapses to EXACTLY ZERO at p = 0 or 1,
    # which would claim perfect certainty from a finite sample -- "no path ran
    # out of money" is not the same statement as "no path ever could". Where
    # no event was observed, the rule of three gives the 95% upper bound
    # instead (3/n: about 1.5 points at 200 paths).
    se = None
    if p is not None:
        se = (math.sqrt(p * (1.0 - p) / paths) if 0.0 < p < 1.0
              else 3.0 / max(1, paths))

    # The engine keys this by int age; JSON will stringify it on the way out,
    # so look up both forms rather than assume either.
    by_age = s.get("share_of_paths_with_money_left_by_age") or {}
    checkpoints = {}
    for a in CHECKPOINT_AGES:
        v = by_age.get(a, by_age.get(str(a)))
        if v is not None:
            checkpoints[str(a)] = float(v)
    # The whole curve, not just the checkpoints. "How long will it last" is a
    # shape -- the age where the line starts to fall is the answer, and four
    # points cannot show where that is. About forty floats.
    curve = {str(k): float(v) for k, v in sorted(
        by_age.items(), key=lambda kv: int(kv[0]))}

    depletion = [v for v in (s.get("depletion_age_by_path") or {}).values() if v is not None]
    depletion_median = None
    if depletion:
        depletion.sort()
        depletion_median = float(depletion[len(depletion) // 2])

    wealth = s.get("wealth_at_last_age") or {}
    tax = s.get("lifetime_tax") or {}
    return {
        "status": "ok",
        "p_success": p,
        "p_success_stderr": se,
        # True when the bound above is the rule of three rather than a
        # standard error, so the page can say "at most" instead of "+/-".
        "p_success_bound_is_one_sided": p is not None and p in (0.0, 1.0),
        "wealth_p10": wealth.get("lowest_tenth"),
        "wealth_median": wealth.get("middle"),
        "wealth_p90": wealth.get("highest_tenth"),
        "lifetime_tax_median": tax.get("middle"),
        # None means no path ran out, which is a different statement from
        # "ran out at age 0" and must not be rendered as a number.
        "depletion_age_median": depletion_median,
        "money_left_by_age": checkpoints,
        "money_left_curve": curve,
        # Money by age, not the chance of having some. See _wealth_by_age.
        "wealth_by_age": _wealth_by_age(res),
        "comparison_key": (res.get("run_record") or {}).get("comparison_key"),
    }


def _one(args) -> tuple[str, dict]:
    """Project one portfolio. Runs in a worker process."""
    cid, portfolio, persona, paths, seed, last_age, spending_mode = args
    t0 = time.time()
    try:
        # `last_age` is already a number here: main() resolves "auto" once,
        # before the work is fanned out. Resolving it inside the worker let
        # the two users of it disagree -- the scenario set is built once per
        # worker process and kept, so a worker that resolved 100 on its first
        # candidate and 104 on a later one asked the engine for 41 years of a
        # 37-year scenario. Six of fourteen portfolios were skipped that way,
        # and the stage reported `partial` on a run with nothing wrong in it.
        retirement, scen = _scenario(persona, portfolio, paths, seed, last_age)
        # RE-172: the engine has two independent spending modes, and only the
        # figure the chosen one names is read. `withdrawal_rate` spends
        # `rate x wealth` and merely REPORTS income_need; `income_need` spends
        # the stated yearly amount and never reads the rate. Leaving this to
        # the engine's default meant an advisor who answered "$148,000 a year"
        # had that converted to a rate and the rate spent -- their answer was
        # reported back to them and never simulated. The mode now follows the
        # question they actually answered.
        res = retirement.project(persona, portfolio,
                                 settings={"last_age": last_age,
                                           "spending_mode": spending_mode},
                                 scenario_set=scen)
        status = res.get("status")
        if status != "ok":
            # A refusal is an answer: the engine says why it will not compute,
            # and that sentence is more useful than any number we could pick.
            why = res.get("reason") or res.get("problems") or res.get("missing")
            text = why if isinstance(why, str) else json.dumps(why, default=str)
            return cid, {"status": "skipped", "engine_status": status,
                         "reason_text": text[:400],
                         "seconds": round(time.time() - t0, 1)}
        out = _summarise(res, paths)
        out["seconds"] = round(time.time() - t0, 1)
        return cid, out
    except BaseException as e:                              # noqa: BLE001
        return cid, {"status": "failed", "reason_text": f"{type(e).__name__}: {e}"[:400],
                     "seconds": round(time.time() - t0, 1)}


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    emit = (OUT / "progress.jsonl").open("a", encoding="utf-8")

    def say(**line):
        try:
            emit.write(json.dumps({"t": round(time.time(), 3), **line}, default=str) + "\n")
            emit.flush()
            os.fsync(emit.fileno())
        except OSError:
            pass

    try:
        spec = json.loads((OUT / "input.json").read_text(encoding="utf-8"))
    except OSError as e:
        (OUT / "error.json").write_text(json.dumps({"code": "no_input", "message": str(e)}),
                                        encoding="utf-8")
        return 1

    persona = spec["persona"]
    portfolios: dict[str, dict] = spec["portfolios"]
    paths = int(spec.get("paths", 200))
    seed = int(spec.get("seed", 1))
    # From V15 the engine also accepts the word "auto": the projection then
    # runs to the later of 100 and the client's own mortality horizon H, and
    # the summary carries a `horizon` block with the checkpoints 60, 70, 80,
    # 90 and H. `int()` would have turned that into a crash, so it is passed
    # through untouched. Without the synthetic package "auto" gives 100, which
    # is what this used to force anyway.
    # Resolved HERE, once, in the parent: the horizon depends only on the
    # persona, which every candidate shares, and one number for the whole run
    # is the only way the scenario set and the engine can agree.
    last_age, horizon_H, last_age_source = _resolve_last_age(
        persona, spec.get("last_age", 100))
    workers = max(1, int(spec.get("workers", 8)))
    # Which of the two spending figures the engine is to act on. Unknown
    # values are not silently corrected: `project()` refuses them with
    # `spending_mode must be one of ...`, which is the right answer to a
    # caller that asked for something the engine cannot do.
    spending_mode = str(spec.get("spending_mode") or "withdrawal_rate")

    t0 = time.time()
    say(stage="start", portfolios=len(portfolios), paths=paths, seed=seed,
        workers=workers, spending_mode=spending_mode, engine_root=str(ENGINE_ROOT))

    jobs = [(cid, doc, persona, paths, seed, last_age, spending_mode)
            for cid, doc in portfolios.items()]
    done: dict[str, dict] = {}
    try:
        if workers == 1 or len(jobs) == 1:
            for j in jobs:
                cid, out = _one(j)
                done[cid] = out
                say(stage="portfolio", id=cid, status=out["status"], seconds=out.get("seconds"),
                    done=len(done), total=len(jobs))
        else:
            with ProcessPoolExecutor(max_workers=workers) as pool:
                futures = {pool.submit(_one, j): j[0] for j in jobs}
                for fut in as_completed(futures):
                    cid, out = fut.result()
                    done[cid] = out
                    say(stage="portfolio", id=cid, status=out["status"],
                        seconds=out.get("seconds"), done=len(done), total=len(jobs))
    except BaseException as e:                              # noqa: BLE001
        (OUT / "error.json").write_text(json.dumps({
            "code": type(e).__name__, "message": str(e)[:600],
            "trace": traceback.format_exc()[-3000:]}), encoding="utf-8")
        say(stage="failed", code=type(e).__name__, message=str(e)[:300])
        return 1

    # Every projection must have been measured against the same future. The
    # engine gives us the key to prove it; a mismatch means the comparison is
    # meaningless, so the whole set is withheld rather than quietly shown.
    keys = {v.get("comparison_key") for v in done.values() if v.get("comparison_key")}
    ok = sum(1 for v in done.values() if v["status"] == "ok")
    status = "ok" if ok == len(jobs) else ("partial" if ok else "unavailable")
    reasons = []
    if len(keys) > 1:
        status = "unavailable"
        reasons.append({"code": "projection.paths_differ", "params": {"keys": sorted(keys)[:4]}})

    result = {
        "comparison_key": (sorted(keys)[0] if len(keys) == 1 else ""),
        "paths": paths,
        "status": status,
        "reasons": reasons,
        "seconds": round(time.time() - t0, 1),
        # How long the projection ran, and on whose authority. `project()`
        # writes `last_age_source` when it resolves "auto" itself; a caller
        # that hands it a number never sees that, so it is stated here.
        "last_age": last_age,
        "horizon": horizon_H,
        "last_age_source": last_age_source,
        # Which figure was actually spent. Two runs of the same persona can
        # differ by more than any other single setting -- CP33 is $8,550 a
        # year under `withdrawal_rate` and $148,000 under `income_need` --
        # so a stored projection has to say which question it answered.
        "spending_mode": spending_mode,
        "by_candidate": done,
    }
    (OUT / "result.json").write_text(json.dumps(result, default=str), encoding="utf-8")
    say(stage="complete", status=status, ok=ok, total=len(jobs),
        seconds=result["seconds"], comparison_key=result["comparison_key"])
    emit.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

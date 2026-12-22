"""STAGE A for one client: candidate generation, reporting progress as it goes.

    python run_stage_a.py CLIENT_DIR

CLIENT_DIR/stage_a holds `persona.json`, `ci.json`, `options.json`.
This writes, into CLIENT_DIR/stage_a:

    progress.jsonl   one JSON object per line, flushed as it happens
    row.json         the row `solve_client` returned          (on success)
    error.json       {code, message, trace}                   (on failure)

WHAT THIS REPRODUCES

`run_end_to_end.sh` builds its stage-A package with `--arms C:transition:on`
and `LPL_STORE_ALL=1`, then runs `cluster_worker.py`, which for each client
calls `integrated.solve_client`. The cluster worker's other job -- splitting a
few hundred clients across cores and sharing one loaded Engine between them --
is the batch's business, so the loop lives in our own worker and this file
runs exactly one client.

WHY THIS FILE EXISTS, RATHER THAN CALLING solve_client DIRECTLY

The engine reports nothing while it runs: the row carries per-stage seconds
only once it is finished, and a client takes 3 to 20 minutes. So the stage
boundaries are taken by WRAPPING the engine's own methods here. Nothing in the
vendored tree is edited -- it is another team's code, and a patch there would
silently diverge from what they test. Everything restores itself in `finally`.

THE CLIENT CAP IS NOT A TIMEOUT ON THE SERVER'S SIDE

`cluster_worker.py` raises a BaseException from a SIGALRM handler, on purpose:
an `except Exception` inside the engines would swallow an ordinary one. SIGALRM
does not exist on Windows, so the cap here is enforced by the parent killing
the process; the row is then absent and the client is reported capped, not
silently kept.

This runs under the engines' interpreter (3.13, numpy 2.3.4 + cvxpy + highspy),
never the API's. The two cannot share a virtualenv.
"""
from __future__ import annotations

import json
import os
import sys
import time
import traceback
from pathlib import Path

JOB = Path(sys.argv[1]).resolve()
OUT = JOB / "stage_a"
ROOT = Path(os.environ["STAGE_A_ROOT"]).resolve()

# `integrated.py` does `from income_basis import income_basis` on its first
# line, before it extends sys.path itself, so the pipeline folder has to be
# importable before it is imported at all. The order is the one
# `cluster_worker.py` uses.
for _p in (ROOT / "pipeline",
           ROOT / "engines" / "optimiser",
           ROOT / "engines" / "transition" / "src"):
    if _p.is_dir():
        sys.path.insert(0, str(_p))


class Emit:
    """Append-only progress sink. One JSON object per line.

    Flushed and fsynced per line: the reader is a different process, and a
    line still sitting in this process's buffer is a stage nobody ever sees. A
    write failure is swallowed -- a broken listener must not kill a 20-minute
    run.
    """

    def __init__(self, path: Path):
        self.t0 = time.time()
        self.fh = path.open("a", encoding="utf-8")

    def __call__(self, stage: str, **info):
        try:
            self.fh.write(json.dumps(
                {"t": round(time.time(), 3),
                 "elapsed_s": round(time.time() - self.t0, 1),
                 "stage": stage, **info}, default=str) + "\n")
            self.fh.flush()
            os.fsync(self.fh.fileno())
        except OSError:
            pass

    def close(self):
        try:
            self.fh.close()
        except OSError:
            pass


def _engine_config(patch):
    """Deep-merge overrides into the engine's OWN defaults.

    Empty by default: the pipeline runs the branch optimiser plain, and its
    results were produced that way. This exists for one known failure --
    the history guard can evict SGOV from the universe for a portfolio with
    pre-2020 lots while the same config still names SGOV as the cash sweep
    proxy, and intake then dies on KeyError -- so that a batch can be rescued
    without anyone editing the engine.

    The engine's own `merged()` replaces a nested block wholesale, so naming
    one leaf without this would silently drop its siblings and kill the run
    later on a missing key.
    """
    if not patch:
        return None
    import copy
    from optengine import config as _cfg                        # noqa: PLC0415
    base = None
    for name in dir(_cfg):
        v = getattr(_cfg, name)
        if isinstance(v, dict) and "screening" in v and "market_data" in v:
            base = copy.deepcopy(v)
            break
    if base is None:
        return patch

    def deep(dst, src):
        for k, v in src.items():
            if isinstance(v, dict) and isinstance(dst.get(k), dict):
                deep(dst[k], v)
            else:
                dst[k] = v
        return dst

    return deep(base, patch)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    emit = Emit(OUT / "progress.jsonl")
    try:
        opts = json.loads((OUT / "options.json").read_text(encoding="utf-8"))
        persona = json.loads((OUT / "persona.json").read_text(encoding="utf-8"))
        ci = json.loads((OUT / "ci.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        (OUT / "error.json").write_text(json.dumps(
            {"code": "no_input", "message": str(e)[:2000]}), encoding="utf-8")
        emit("failed", code="no_input", message=str(e)[:300])
        emit.close()
        return 1

    # D-044. The selection needs the document of EVERY eligible PI, not only
    # the best one, so the row must be stored whole. `integrated.py` reads
    # this from the environment at call time, so it is set here rather than
    # passed -- and set before the import, not after.
    if opts.get("store_all", True):
        os.environ["LPL_STORE_ALL"] = "1"
    if opts.get("child_timeout"):
        os.environ["LPL_CHILD_TIMEOUT"] = str(int(opts["child_timeout"]))

    import optengine                                            # noqa: F401
    from optengine.engine import Engine
    from optengine.steps import s7_output_validation as s7
    import integrated
    import scoring

    data_root = os.environ["LPL_DATAROOT"]
    emit("start", client=opts.get("client_id"), data_root=data_root,
         tax_model=opts.get("tax_model"), feedback=bool(opts.get("feedback")),
         synth=bool(os.environ.get("LPL_ANNUITY_SYNTH_PKG")))

    originals: dict = {}

    def wrap(owner, name, make):
        originals[(owner, name)] = getattr(owner, name)
        setattr(owner, name, make(originals[(owner, name)]))

    # ---- the optimiser ----------------------------------------------------
    def w_market_data(orig):
        def f(self):
            if self._market_data is None:        # the real load, not a cache hit
                emit("market_data", note="loading scenarios and covariance")
                out = orig(self)
                emit("market_data.done", seconds=self.timings.get("s2_market_data"))
                return out
            return orig(self)
        return f

    def w_prepare(orig):
        def f(self, persona_, ci_):
            emit("intake", note="reading the persona and the portfolio",
                 accounts=len(ci_.get("accounts") or []))
            out = orig(self, persona_, ci_)
            emit("intake.done", tax_model=type(out.models.tax).__name__)
            return out
        return f

    def w_a1(orig):
        def f(self, ctx, core, ci_eval, finisher):
            emit("strategy", name="a1_cvar_options",
                 note="CVaR grid at the client's loss limit")
            cands, deps, t = orig(self, ctx, core, ci_eval, finisher)
            emit("strategy.done", name="a1_cvar_options",
                 candidates=len(cands), seconds=t)
            return cands, deps, t
        return f

    def w_build(orig):
        def f(self, ctx, mod, deps):
            name = getattr(mod, "NAME", getattr(mod, "__name__", "?")).split(".")[-1]
            emit("strategy", name=name, kind=getattr(mod, "KIND", None))
            r = orig(self, ctx, mod, deps)
            emit("strategy.done", name=name, status=getattr(r, "status", None),
                 candidates=len(getattr(r, "candidates", ()) or ()),
                 seconds=getattr(r, "seconds", None))
            return r
        return f

    def w_validate(orig):
        def f(self, ctx, run):
            emit("validate", note="checking every candidate against the client's rules")
            out = orig(self, ctx, run)
            emit("validate.done",
                 candidates=sum(len(r.candidates) for r in out.results))
            return out
        return f

    def w_write(orig):
        def f(out_dir, ctx, run):
            emit("write_pis", note="writing the proposed portfolios")
            r = orig(out_dir, ctx, run)
            emit("write_pis.done")
            return r
        return f

    # ---- the transition engine (priced in a child process) ----------------
    def w_price(orig):
        def f(request, work, tag, timeout=integrated.CHILD_TIMEOUT_S):
            n = len(request.get("pis")
                    or ([request["pi"]] if request.get("pi") else []))
            emit("pricing", note="the transition engine prices each proposal exactly",
                 n=n, tag=tag)
            ans, err, secs = orig(request, work, tag, timeout)
            results = (ans or {}).get("results") or []
            emit("pricing.done", tag=tag, seconds=round(secs, 1),
                 priced=len(results),
                 trusted=sum(1 for r in results if isinstance(r, dict) and r.get("trusted")),
                 error=err)
            return ans, err, secs
        return f

    def w_score(orig):
        def f(row, years=scoring.HORIZON_YEARS):
            emit("scoring", note=f"ranking by advantage over {int(years)} years")
            out = orig(row, years)
            emit("scoring.done", best=out.get("best"),
                 best_advantage=out.get("best_advantage"),
                 keep_beats_all=out.get("keep_beats_all"))
            return out
        return f

    wrap(Engine, "market_data", w_market_data)
    wrap(Engine, "prepare", w_prepare)
    wrap(Engine, "_a1", w_a1)
    wrap(Engine, "_build", w_build)
    wrap(Engine, "validate", w_validate)
    wrap(s7, "write", w_write)
    wrap(integrated, "_price_child", w_price)
    wrap(scoring, "score_client", w_score)

    try:
        eng = Engine(data_root, config=_engine_config(opts.get("config")))
        eng.market_data()                  # pay the load before the clock matters
        row = integrated.solve_client(
            eng, persona, ci, OUT / "work", opts.get("client_id", "client"),
            tax_model=opts.get("tax_model", "transition"),
            feedback=bool(opts.get("feedback", True)),
        )
        (OUT / "row.json").write_text(json.dumps(row, default=str), encoding="utf-8")
        emit("complete", ok=bool(row.get("ok")),
             best=(row.get("choice") or {}).get("best"),
             n_pis=row.get("n_pis"),
             eligible=sum(1 for p in (row.get("pis") or []) if p.get("eligible")),
             seconds=(row.get("stages") or {}).get("total_s"))
        return 0
    except BaseException as e:          # noqa: BLE001  the row is lost either way; say why
        (OUT / "error.json").write_text(json.dumps({
            "code": type(e).__name__,
            "message": str(e)[:2000],
            "trace": traceback.format_exc()[-4000:],
        }), encoding="utf-8")
        emit("failed", code=type(e).__name__, message=str(e)[:300])
        return 1
    finally:
        for (owner, name), orig in originals.items():
            setattr(owner, name, orig)
        emit.close()


if __name__ == "__main__":
    sys.exit(main())

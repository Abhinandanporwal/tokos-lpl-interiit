"""Run one client through the integrated engine, reporting progress as it goes.

    python run_integrated.py JOB_DIR

JOB_DIR holds `input/persona.json`, `input/ci.json`, `input/options.json`.
This writes, into JOB_DIR:

    progress.jsonl   one JSON object per line, flushed as it happens
    result.json      the row `solve_client` returned          (on success)
    error.json       {code, message, trace}                   (on failure)

WHY THIS FILE EXISTS, RATHER THAN CALLING solve_client DIRECTLY
The integrated engine reports nothing while it runs: `solve_client` returns a
row with per-stage seconds only once it is finished, and a client takes 3 to 20
minutes. The overlay would have nothing to show for the whole run.

So the stage boundaries are taken by WRAPPING the engine's own methods here --
`Engine.market_data`, `prepare`, `_a1`, `_build`, `validate`, `s7.write`,
`integrated._price_child`, `scoring.score_client`. Nothing in the engine's own
tree is edited: it is another team's branch, and a patch there would have to be
re-applied after every pull. Everything below restores itself in `finally`.

This runs under the engine's interpreter (3.13, numpy 2.3.4 + cvxpy + highspy),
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
ENGINE_ROOT = Path(os.environ["INTEGRATED_ENGINE_ROOT"]).resolve()

# `integrated.py` does `from income_basis import income_basis` at its first line,
# before it extends sys.path itself, so the pipeline folder has to be importable
# before it is imported at all.
for p in (
    ENGINE_ROOT / "pipeline",
    ENGINE_ROOT / "engines" / "optimiser",
    ENGINE_ROOT / "engines" / "transition" / "src",
):
    if p.is_dir():
        sys.path.insert(0, str(p))


class Emit:
    """Append-only progress sink. One JSON object per line.

    Flushed and fsynced per line: the reader is a different process, and a line
    that is still in this process's buffer is a stage the overlay never shows.
    A write failure is swallowed -- a broken listener must not kill a 20-minute
    run.
    """

    def __init__(self, path: Path):
        self.path = path
        self.t0 = time.time()
        self.fh = path.open("a", encoding="utf-8")

    def __call__(self, stage: str, **info):
        try:
            line = {"t": round(time.time(), 3),
                    "elapsed_s": round(time.time() - self.t0, 1),
                    "stage": stage, **info}
            self.fh.write(json.dumps(line, default=str) + "\n")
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
    """Deep-merge our overrides into the engine's OWN defaults.

    The engine's `merged()` replaces a nested block wholesale, so sending
    {"screening": {"history_guard": ...}} silently drops min_history_months and
    every other sibling key, and the run dies later on a missing key. Reading
    the defaults here -- inside the engine's interpreter, where they are
    importable -- means a patch can name one leaf and change only that leaf.

    Nothing in the engine's tree is modified; this only chooses what to hand
    Engine(config=...), which is a parameter it already offers.
    """
    if not patch:
        return None
    import copy
    from optengine import config as _cfg                     # noqa: PLC0415
    base = None
    for name in dir(_cfg):
        v = getattr(_cfg, name)
        if isinstance(v, dict) and "screening" in v and "market_data" in v:
            base = copy.deepcopy(v)
            break
    if base is None:                 # defaults not found: pass the patch through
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
    opts = json.loads((JOB / "input" / "options.json").read_text(encoding="utf-8"))
    persona = json.loads((JOB / "input" / "persona.json").read_text(encoding="utf-8"))
    ci = json.loads((JOB / "input" / "ci.json").read_text(encoding="utf-8"))
    emit = Emit(JOB / "progress.jsonl")

    import optengine
    from optengine.engine import Engine
    from optengine.steps import s7_output_validation as s7
    import integrated
    import scoring

    data_root = os.environ["OPTENGINE_DATA_ROOT"]
    emit("start", engine="integrated", data_root=data_root,
         tax_model=opts.get("tax_model", "transition"),
         feedback=bool(opts.get("feedback", False)))

    originals = {}

    def wrap(owner, name, make):
        originals[(owner, name)] = getattr(owner, name)
        setattr(owner, name, make(originals[(owner, name)]))

    # ---- the optimiser ----------------------------------------------------
    def w_market_data(orig):
        def f(self):
            if self._market_data is None:          # only the real load, not the cache hit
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
            emit("strategy.done", name="a1_cvar_options", candidates=len(cands), seconds=t)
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
            n = len(request.get("pis") or ([request["pi"]] if request.get("pi") else []))
            emit("pricing", note="the transition engine prices each proposal exactly",
                 n=n, tag=tag)
            ans, err, secs = orig(request, work, tag, timeout)
            results = (ans or {}).get("results") or []
            emit("pricing.done", tag=tag, seconds=round(secs, 1), priced=len(results),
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
        eng.market_data()                                   # pay the load before the clock matters
        row = integrated.solve_client(
            eng, persona, ci, JOB / "work", opts.get("client_id", "web"),
            finisher=opts.get("finisher", "relax_round"),
            strategies=opts.get("strategies"),
            use_blend=opts.get("use_blend", True),
            relax_limit=opts.get("relax_limit", True),
            tax_model=opts.get("tax_model", "transition"),
            feedback=bool(opts.get("feedback", False)),
        )
        (JOB / "result.json").write_text(json.dumps(row, default=str), encoding="utf-8")
        emit("complete", ok=bool(row.get("ok")), best=(row.get("choice") or {}).get("best"),
             n_pis=row.get("n_pis"), seconds=(row.get("stages") or {}).get("total_s"))
        return 0
    except BaseException as e:            # noqa: BLE001  the row is lost either way; say why
        (JOB / "error.json").write_text(json.dumps({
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

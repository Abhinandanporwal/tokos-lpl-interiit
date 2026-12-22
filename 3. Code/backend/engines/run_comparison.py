"""Decide between a client's current portfolio and a shortlist of proposals.

    python run_comparison.py JOB_DIR

JOB_DIR holds `comparison/input.json` ({persona, ci, proposals, paths, seed,
last_age, mode}). This writes, into JOB_DIR/comparison:

    progress.jsonl       the engine's own log lines, as they happen
    result.json          the comparison engine's full output
    error.json           only when the stage could not run at all

WHY A SHORTLIST

The optimiser offers 18 to 28 candidates. This engine costs roughly 85 seconds
each, because it back-tests every one over the same 119 months AND projects it
over the same simulated paths. Putting all of them in would take hours.

Taking the top N by advantage would be worse than useless: the top of that
ranking is frequently the SAME BOOK under different strategy names -- in a
real run "Growth" and "A6 goals-DP" scored identically at $81,678, to the
cent. So the shortlist takes the best of each FAMILY, which is what actually
makes the choices different from one another.

The caller passes proposals already built; this file only runs them. Nothing
in the engine's own tree is touched -- it is another team's repository.
"""
from __future__ import annotations

import json
import os
import sys
import time
import traceback
from pathlib import Path

JOB = Path(sys.argv[1]).resolve()
# The output folder is named by the caller, because three seeds are three runs
# over the same job and they must not share one. Defaults to the plain
# "comparison" so every earlier invocation still works.
OUT = JOB / (sys.argv[2] if len(sys.argv) > 2 else "comparison")
ENGINE_ROOT = Path(os.environ["COMPARISON_ENGINE_ROOT"]).resolve()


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
    proposals = spec["proposals"]
    say(stage="start", proposals=len(proposals), paths=spec.get("paths"),
        mode=spec.get("mode"), labels=[p.get("label") for p in proposals])

    try:
        from cmpengine import compare_client, ENGINE_VERSION

        # Which spending figure the projections inside this comparison act on.
        # `cmpengine` has no setting for it, so it is wrapped from here --
        # see engines/spending_mode.py for why that is a wrap and not a patch.
        # Without it a client whose advisor answered with a yearly amount is
        # decided on a rate derived from that amount, which is a different
        # client.
        import spending_mode as _sm
        _mode = str(spec.get("spending_mode") or "withdrawal_rate")
        say(stage="spending_mode", mode=_mode, applied=_sm.apply(_mode))

        # The engine logs its own progress in sentences; keep them, they are
        # better than anything this file could invent about its internals.
        def engine_log(text):
            say(stage="engine", text=str(text)[:300])

        out = compare_client(
            spec["persona"], spec["ci"], proposals,
            {"mode": spec.get("mode", "persona"),
             "paths": int(spec.get("paths", 500)),
             # "auto" passes through: the team's shared horizon rule says the
             # projection runs to the later of 100 and the client's horizon H
             # and the comparison decides at that same last age. int() would
             # crash on it, and a number here that differs from the
             # projection's is two engines answering about different lives.
             "last_age": (lambda v: v if v == "auto" else int(v))(
                 spec.get("last_age", 95)),
             "seed": int(spec.get("seed", 20261120))},
            log=engine_log,
        )
        out["engine_version"] = out.get("engine_version") or ENGINE_VERSION
        # The incumbency hurdle is a public constant of the scoring module but
        # never lands in the output -- it appears only inside the prose of the
        # reason. Carry it, so the page can draw the decision line where the
        # decision was actually made instead of inferring it from the margin.
        try:
            from cmpengine import scoring as _sc
            out.setdefault("decision", {})["hurdle_points"] = float(_sc.HURDLE_POINTS)
        except Exception:                                       # noqa: BLE001
            pass
        (OUT / "result.json").write_text(json.dumps(out, default=str), encoding="utf-8")

        sel = ((out.get("decision") or {}).get("selected") or {})
        conf = ((out.get("decision") or {}).get("confidence") or {})
        say(stage="complete", verdict=sel.get("verdict"), winner=sel.get("winner"),
            confidence=conf.get("grade"), modes_agreeing=conf.get("modes_agreeing"),
            seconds=round(time.time() - t0, 1))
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

"""Re-derive a finished run's artifacts from the engine output already on disk.

    .venv-api/Scripts/python.exe tools/rebuild_artifacts.py [run_id ...]

Artifacts are the adapter's TRANSLATION of the engine's answer, not the answer
itself: the engine's own `result.json` and its portfolio documents stay in the
job folder untouched. So when the translation improves -- a new field mapped, a
mislabelled one corrected -- every finished run can be re-read without spending
another three to twenty minutes of compute.

The engine is never re-run and no input is touched. If the numbers change, the
translation changed; if they do not, nothing did.
"""

from __future__ import annotations

import json
import sys
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config                                            # noqa: E402
from app.adapters.integrated import _to_result                    # noqa: E402
from app.adapters.comparison import _to_set as _decision_from     # noqa: E402
from app.adapters.retirement import _to_set as _projection_from   # noqa: E402
from app.jobs import Store, _agree                                        # noqa: E402


def _relay(d: pathlib.Path, store: Store, name: str) -> str:
    """Re-translate one later stage from the engine output already on disk.

    The projection and the decision are translations too, and until now this
    tool rebuilt only the optimiser's. That meant a fix to either adapter
    needed the engine re-run -- two minutes for the projection and a hundred
    seconds for the decision, per run, to re-read a file that had not changed.
    Worse, a run left with the old translation looks like a run with a worse
    answer: a decision whose scorecard had gone empty showed "0 compared" on
    a page whose numbers were all there in comparison/result.json.
    """
    src = d / name / "result.json"
    if not src.exists():
        return ""
    raw = json.loads(src.read_text(encoding="utf-8"))
    if name == "comparison":
        # Every seed, not just the first.
        #
        # Three seeds write to `comparison/`, `comparison_s<seed>/` ... and
        # the run's verdict is what `_agree` makes of all of them: a move
        # needs every seed to pick the same winner. Reading only
        # `comparison/` silently re-derived the run from ONE seed, which on
        # a run whose seeds disagreed turned a "keep, LOW confidence" into
        # that seed's "switch" -- the opposite recommendation, written into
        # the client's proposal, with nothing on the page to show a seed had
        # been dropped.
        sets = []
        for folder in sorted(d.glob("comparison*")):
            f = folder / "result.json"
            if not f.exists():
                continue
            try:
                one = json.loads(f.read_text(encoding="utf-8"))
            except ValueError:
                continue
            seed = int((one.get("settings") or {}).get("seed") or 0)
            sets.append((seed, _decision_from(one)))
        if not sets:
            return ""
        sets.sort(key=lambda s: s[0])
        dset = _agree(sets) if len(sets) > 1 else sets[0][1]
        store.write_decision(d.name, dset)
        dec = dset.decision
        seeds = f"{len(sets)} seed{'s' if len(sets) > 1 else ''}"
        return (f"decision {dset.status}: {dec.verdict if dec else '-'} "
                f"({seeds}) {len(dset.scorecard)} on the scorecard")
    pset = _projection_from(raw)
    store.write_projection(d.name, pset)
    return f"projection {pset.status}"


def main(argv: list[str]) -> int:
    store = Store(config.JOBS_DIR)
    wanted = argv[1:]
    jobs = [d for d in sorted(config.JOBS_DIR.glob("r_*")) if d.is_dir()]
    if wanted:
        jobs = [d for d in jobs if d.name in wanted]
    if not jobs:
        print("no matching runs"); return 1

    done = 0
    for d in jobs:
        res = d / "engine" / "result.json"
        if not res.exists():
            print(f"  {d.name}  skipped (never produced a result)")
            continue
        state = store.read(d.name) or {}
        if state.get("status") != "complete":
            print(f"  {d.name}  skipped (status {state.get('status')})")
            continue
        try:
            row = json.loads(res.read_text(encoding="utf-8"))
            result = _to_result(row, d / "engine")
        except Exception as e:                       # noqa: BLE001
            print(f"  {d.name}  FAILED: {type(e).__name__}: {e}")
            continue
        elapsed = float((state.get("finished_at") or 0) - (state.get("started_at") or 0))
        store.write_result(d.name, result, elapsed)
        alloc = next((c.allocation for c in result.candidates if c.is_chosen), {})
        mix = "  ".join(f"{k} {v:.0%}" for k, v in
                        sorted(alloc.items(), key=lambda kv: -kv[1]) if v >= 0.005)
        print(f"  {d.name}  {result.verdict:<8} {len(result.candidates):>3} candidates   {mix or '(no allocation)'}")
        for stage in ("projection", "comparison"):
            try:
                note = _relay(d, store, stage)
            except Exception as e:                   # noqa: BLE001
                note = f"{stage} FAILED: {type(e).__name__}: {e}"
            if note:
                print(f"            {note}")
        done += 1

    print(f"\n{done} run(s) re-read. The engine was not re-run.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

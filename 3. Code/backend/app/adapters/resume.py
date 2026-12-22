"""Pick up a stage that a previous server left behind, instead of redoing it.

WHY THIS EXISTS
The projection and decision stages are spawned subprocesses, and both
adapters poll purely by reading files -- `result.json`, `error.json`,
`progress.jsonl`. Nothing about polling needs the handle that started the
process. So a stage whose server went away is not lost: its engine keeps
running, keeps writing, and any later server can read the answer.

`recover()` used to declare such a stage `unavailable` on sight. Watched
once: a run's projection was marked "server restarted while the stage was in
flight" 46 seconds in, while its engine went on to finish all 15 portfolios
and write a perfectly good `result.json` that was then never read. The
decision stage behind it was failed in the same sweep, 0.02s after starting,
while its own engine ran on to 12 of 125 tasks. Three minutes of correct
work thrown away, and a page that said the numbers were unavailable while
they sat on disk.

So: before spawning, ask whether this exact work is already done or still
being done, and if it is, attach to it.

LIVENESS, WITHOUT TOUCHING THE PID
`os.kill(pid, 0)` is not a liveness probe on Windows -- Python maps os.kill
to TerminateProcess, so asking whether the engine is alive would kill it.
The engine's own progress file answers the question safely: a process that
wrote a line recently is running. Both engines tick far more often than the
window below (the retirement engine per portfolio, the comparison engine per
stage and per task batch), so quiet for this long means gone.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

# Generous on purpose. The longest gap observed between ticks is the
# comparison engine's back-test phase at 77s; a stage wrongly judged dead
# costs a duplicate engine process, which is worse than waiting.
STALE_AFTER_S = 240.0


def _same_work(out: Path, payload: dict) -> bool:
    """Is what is on disk an answer to the question being asked now?

    Without this, a stale `result.json` from different inputs would be polled
    as "done" and collected as though it were this run's answer.
    """
    try:
        return json.loads((out / "input.json").read_text(encoding="utf-8")) == payload
    except (OSError, ValueError):
        return False


def _fresh(p: Path) -> bool:
    try:
        return (time.time() - p.stat().st_mtime) < STALE_AFTER_S
    except OSError:
        return False


def adoptable(out: Path, payload: dict) -> str | None:
    """"finished", "running", or None if this stage must be started.

    Returns a word rather than a bool so the caller can log which of the two
    happened -- adopting a finished result and adopting a live engine look
    identical from the outside and are worth telling apart in the log.
    """
    if not _same_work(out, payload):
        return None
    if (out / "result.json").exists() or (out / "error.json").exists():
        return "finished"
    if _fresh(out / "progress.jsonl"):
        return "running"
    return None


def stalled(out: Path) -> bool:
    """Has an engine we did not start gone quiet long enough to call dead?

    WEB-35 answers this for an engine we spawned, by checking its pid. An
    adopted one has no pid -- it belongs to a server that is gone -- and
    `_process_alive(None)` assumes alive, so without this an adopted stage
    whose engine died silently would hang until its budget ran out: an hour
    for the projection, ninety minutes for the decision. The progress file is
    the same evidence `adoptable()` used to decide it was alive, read again.
    """
    return not _fresh(out / "progress.jsonl")


def clear(out: Path) -> None:
    """Remove the previous attempt's verdict files before starting a new one.

    `poll()` reads whichever of these exists, so one left over from different
    inputs would be reported as this attempt's outcome the instant it began.

    `progress.jsonl` goes with them, and that is not housekeeping. The
    runners open it with "a", and `poll()` counts its lines -- so a respawn
    inherited the previous attempt's ticks and reported 14 of 15 portfolios
    done two seconds in, on a run that had just started. Worse, the file's
    age is what `adoptable()` reads as liveness, so a dead attempt's progress
    file kept a fresh start from happening at all for four more minutes.
    """
    for name in ("result.json", "error.json", "cancelled", "progress.jsonl"):
        (out / name).unlink(missing_ok=True)

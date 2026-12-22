"""One workbook of every decision this server has made.

The artifacts under `jobs/<run_id>/` are the record, and they always will be:
this is a convenience on top of them, not a second source of truth. A reader
who wants to look across runs -- which clients were told to switch, how often
the seeds agreed, what the decision cost -- should not have to open forty JSON
files to do it.

Two sheets, both append-only:

  runs        one row per completed decision
  candidates  one row per candidate in that decision's scorecard

Rules this file follows, because the rest of the server does:

- **It never breaks a run.** Every call is wrapped by the caller, and the
  writer itself refuses rather than raises: no openpyxl, a locked file, a
  read-only disk -- the run still finishes and the artifacts are still there.
- **Unknown is empty, never zero.** A `Quantity` with `value=None` could not
  be computed; writing `0` into a spreadsheet cell would make it look like a
  measured zero, which is the one thing `Quantity` exists to prevent. The
  caveat goes in its own column so the blank has a reason beside it.
- **A run appears once.** Resume and re-queue can reach the decision stage
  twice for the same id (see `adapters/resume.py`); the second write is
  dropped rather than appended, so the sheet stays one row per run.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

from . import config
from .ports import DecisionSet, Quantity

# One process writes this file (the single decision worker), but a reload or a
# future second writer would interleave a read-modify-write of the whole
# workbook. Cheap insurance.
_LOCK = threading.Lock()

RUNS_SHEET = "runs"
CANDIDATES_SHEET = "candidates"

_RUN_COLUMNS = [
    "finished_at", "run_id", "status", "verdict", "winner", "confidence",
    "modes_agreeing", "deciding_mode", "margin", "hurdle", "clearance_points",
    "candidates", "seeds", "paths", "last_age", "engine_version", "seconds",
    "not_computed",
]

_CANDIDATE_COLUMNS = [
    "run_id", "rank", "candidate_id", "label", "eligible", "score", "outcome",
    "better_on", "worse_on", "sentence", "status", "gates_failed",
]


def _number(q: Quantity | None) -> tuple[float | str | None, str]:
    """A Quantity as (cell value, caveat).

    Returns `None` for the cell when the engine could not compute it. The
    string value is parsed to a float so the column can be summed in Excel;
    anything that will not parse is written through unchanged rather than
    dropped.
    """
    if q is None or q.value is None:
        return None, (getattr(q, "caveat", None) or "")
    try:
        return float(q.value), (q.caveat or "")
    except (TypeError, ValueError):
        return q.value, (q.caveat or "")


def _rows(run_id: str, dset: DecisionSet,
          state: dict[str, Any] | None) -> tuple[list, list[list]]:
    d = dset.decision
    settings = dset.settings or {}
    margin, margin_why = _number(d.margin if d else None)
    hurdle, _ = _number(d.hurdle if d else None)
    clearance, _ = _number(d.clearance_points if d else None)

    # The engine's own settings carry `seeds_run` (a count); the seeds
    # themselves are ours, so they come from config.
    seeds = config.COMPARISON_SEEDS
    finished = (state or {}).get("decision_finished_at") or time.time()

    run = [
        time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(finished)),
        run_id,
        dset.status,
        (d.verdict if d else ""),
        (d.winner_label if d else ""),
        (d.confidence if d else ""),
        (d.modes_agreeing if d else ""),
        (d.mode if d else config.COMPARISON_MODE),
        margin,
        hurdle,
        clearance,
        len(dset.scorecard),
        ",".join(str(s) for s in (seeds if isinstance(seeds, (list, tuple)) else [seeds])),
        settings.get("paths", config.COMPARISON_PATHS),
        settings.get("last_age", config.COMPARISON_LAST_AGE),
        dset.engine_version,
        round(dset.seconds, 1) if dset.seconds else None,
        margin_why,
    ]

    candidates = []
    for s in dset.scorecard:
        score, score_why = _number(s.score)
        candidates.append([
            run_id,
            s.rank,
            s.id,
            s.label,
            bool(s.eligible),
            score,
            s.outcome or ("" if score is not None else score_why),
            "; ".join(s.better_on or []),
            "; ".join(s.worse_on or []),
            s.sentence,
            s.status,
            "; ".join(g.code for g in (s.gates_failed or []) if getattr(g, "code", None)),
        ])
    return run, candidates


def _sheet(wb, title: str, columns: list[str]):
    if title in wb.sheetnames:
        return wb[title]
    # openpyxl makes an empty "Sheet" with every new workbook; take it over
    # for the first of ours rather than leaving a blank tab in the file.
    ws = wb["Sheet"] if wb.sheetnames == ["Sheet"] else wb.create_sheet(title)
    ws.title = title
    ws.append(columns)
    ws.freeze_panes = "A2"
    return ws


def append_decision(run_id: str, dset: DecisionSet,
                    state: dict[str, Any] | None = None,
                    path: Path | None = None) -> bool:
    """Append one decision to the workbook. True if a row was written.

    False means "not written, and that is fine": no openpyxl, the file is open
    in Excel, or this run is already in the sheet.
    """
    path = path or config.RESULTS_XLSX
    if path is None:
        return False
    try:
        from openpyxl import Workbook, load_workbook
    except ImportError:
        return False

    run_row, candidate_rows = _rows(run_id, dset, state)

    with _LOCK:
        try:
            if path.exists():
                wb = load_workbook(path)
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                wb = Workbook()

            runs = _sheet(wb, RUNS_SHEET, _RUN_COLUMNS)
            # Column B is run_id. `values_only` so a 2,000-row sheet is a scan
            # of strings rather than 2,000 cell objects.
            already = any(
                row[1] == run_id
                for row in runs.iter_rows(min_row=2, min_col=1,
                                          max_col=2, values_only=True))
            if already:
                return False

            runs.append(run_row)
            cands = _sheet(wb, CANDIDATES_SHEET, _CANDIDATE_COLUMNS)
            for row in candidate_rows:
                cands.append(row)
            wb.save(path)
            return True
        except Exception:                                   # noqa: BLE001
            # Includes PermissionError: the file is open in Excel. The run's
            # artifacts are already on disk, so losing the spreadsheet row is
            # an inconvenience and must not be an error.
            return False

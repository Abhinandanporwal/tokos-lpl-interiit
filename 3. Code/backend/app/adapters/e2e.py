"""The team's end-to-end pipeline, behind the Optimiser and Decider ports.

    ENGINE_OPTIMISER=e2e  ENGINE_DECIDER=e2e

and this server answers exactly the contract it already answers -- same
routes, same job store, same progress and cancellation, same artifacts, same
frontend -- with the pipeline's stages underneath instead of this server's own
shortlist and seed folding. That is what `ports.py` was built for, and it is
why there is no second server here with a forked copy of `jobs.py`.

WHAT THIS FILE OWNS, AND WHAT IT MUST NOT

It owns *which process runs when*: writing each phase's inputs where the
pipeline's own scripts expect them, starting them in order, watching their
progress files, and describing a half-finished client.

It owns none of the decision. `e2e_select.pick` chooses the menu and
`stable_decision` delivers the verdict; both are imported from the vendored
pipeline and called. Reimplementing either would give this server its own
opinion, and the first time the team changed theirs the two would disagree
silently -- with no way to tell which number a report came from.

THE TRANSLATION IS NOT NEW EITHER

The pipeline's stage A row and its per-seed `comparison.json` are the same
documents `adapters/integrated.py` and `adapters/comparison.py` already parse,
so `collect()` reuses `_to_result` and `_to_set` rather than writing a second
reading of the same files that could drift from the first.

WHY THE ARMS LIVE HERE AND NOT IN `jobs.py`

`jobs.py` runs its own three-seed loop and folds the results with `_agree`.
That is this server's rule. The pipeline's rule is `stable_decision` over
arms of 100, 100 and 200 paths -- a different third arm and a different fold.
So the decider here runs all three arms inside one start/poll cycle and folds
them the pipeline's way; `config.COMPARISON_SEEDS` is collapsed to one entry
when this adapter is selected, so the loop above calls it exactly once.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from .. import config, ports
from ..ports import Capabilities, DecisionSet, Handle, Progress, Reason, Result
from .comparison import DECISION_SOURCE as _APP_SOURCE  # noqa: F401  (documented contrast)
from .comparison import _to_set
from .integrated import _to_result

# The pipeline's own phase names, reported as they are. A reader watching the
# run sees the stage the pipeline is actually in, not a translation of it.
PHASES: tuple[tuple[str, float], ...] = (
    ("stage_a", 0.45),
    ("select", 0.01),
    ("stage_b:v15", 0.13),
    ("stage_b:v15s2", 0.13),
    ("stage_b:v15s3", 0.27),
    ("deliver", 0.01),
)

PIPELINE_SOURCE = "pipeline"
PIPELINE_RULE = (
    "the end-to-end pipeline's own menu (e2e_select.pick, K=3) compared on "
    "arms of 100/100/200 paths; a switch only when all three name the same "
    "winner (vendored pipeline/stable_decision.py)"
)


# --------------------------------------------------------------------------
#  shared helpers
# --------------------------------------------------------------------------

def _tail(path: Path) -> list[dict]:
    """Every complete JSON line of a progress file. A line the writer had not
    finished is skipped; the next poll sees it whole."""
    if not path.exists():
        return []
    out: list[dict] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


# Fields the pipeline's own progress lines carry beside `stage`. Reporting
# them is free -- they are already in the file -- and they are the difference
# between "intake, 40 s ago" and "intake, 8 accounts, 40 s ago".
_PROGRESS_FIELDS = ("accounts", "n_pis", "eligible", "best", "note", "seconds",
                    "tax_model", "synth", "feedback")


def _stage_a_note(inner: str, last: dict, lines: list[dict]) -> str | None:
    """What stage A is doing, in a sentence, with its own numbers in it.

    Three parts, each dropped when there is nothing to say: what the stage
    means, whatever the engine put on the line beside the stage name, and how
    far through the known sequence it is. The engine's own figures are never
    reworded -- `accounts=8` is reported as `accounts 8`.
    """
    from ..explain import explain  # noqa: PLC0415  (avoids a cycle at import)

    parts: list[str] = []
    # The engine's own words first when it supplied any: `note` on its
    # progress line names the specific sub-step ("CVaR grid at the client's
    # loss limit"), which is more use than our description of the stage class.
    own = str(last.get("note") or "").strip()
    if own:
        parts.append(own)
    phrase = explain(inner)
    if phrase:
        parts.append(phrase)

    # The engine times some stages to sixteen decimal places. Two is what a
    # reader can use; the engine's own file still has the full figure.
    def _short(v):
        return f"{v:.2f}" if isinstance(v, float) else v

    extras = [f"{k} {_short(last[k])}" for k in _PROGRESS_FIELDS
              if k != "note" and last.get(k) not in (None, "", [], {})]
    if extras:
        parts.append(" · ".join(str(x) for x in extras))

    # How many stage boundaries the engine has announced so far. Not a
    # fraction: the number of stages stage A reports depends on how many
    # strategies survive, so a denominator here would be invented.
    seen = [str(l.get("stage") or "") for l in lines]
    steps = len([s for s in seen if s and not s.endswith(".done")])
    if steps:
        parts.append(f"step {steps} of stage A")
    return " — ".join(parts) if parts else None


def _stage_a(workdir: Path) -> Path:
    """Where stage A actually wrote, from either port's point of view.

    `jobs.py` hands the optimiser `<run>/engine` and the decider `<run>` --
    the two ports genuinely see different roots, because the optimiser's
    workdir is its engine's scratch space and the decider's is the run. The
    decider therefore cannot assume `<workdir>/stage_a`: on a real run that
    folder is empty, selection writes an empty menu, and the verdict comes
    back `unavailable` three seconds in with stage A sitting complete next
    door. Resolve it instead of assuming it.
    """
    for c in (workdir / "stage_a", workdir / "engine" / "stage_a"):
        if (c / "row.json").exists() or c.is_dir():
            if (c / "row.json").exists():
                return c
    # Nothing ran yet: the canonical place, so callers create it consistently.
    return workdir / "stage_a"


def _read(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _alive(pid: int | None) -> bool:
    """Is that process still running? **Unknown counts as alive.**

    This is the single most consequential boolean in the file: a False here
    ends the run. So it may only be False when we positively established that
    the process is gone -- never because the question could not be answered.

    `tasklist` is a process competing for the same machine as eight pricing
    workers. Under that load it can be slow, be killed, or come back empty,
    and the first version read any of those as "dead": a run whose engine was
    a second away from writing `row.json` was failed at 59.7 s with
    `engine_internal`, while the engine went on to finish normally and leave
    a complete 402 KB row behind. Checking `returncode` is what separates
    "the process is not in the list" from "the list never arrived".
    """
    if not pid:
        return False
    if os.name == "nt":
        try:
            out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"],
                                 capture_output=True, text=True, check=False,
                                 timeout=20)
        except (OSError, subprocess.SubprocessError):
            return True                      # could not ask: assume alive
        if out.returncode != 0:
            return True                      # asked, got an error: same
        return str(pid) in (out.stdout or "")
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True                          # it exists; it is not ours to signal
    return True


# A dead process has to be seen dead this many polls running before the run is
# failed. One reading is a measurement of the machine as much as of the
# process; two a second apart are not.
_DEATHS_BEFORE_FAILING = 2


def _confirmed_dead(state: dict, pid: int | None) -> bool:
    """`_alive` twice in a row, so a single bad reading cannot end a run."""
    if _alive(pid):
        state["deaths"] = 0
        return False
    state["deaths"] = int(state.get("deaths", 0)) + 1
    return state["deaths"] >= _DEATHS_BEFORE_FAILING


def _kill(pid: int | None) -> None:
    if not pid:
        return
    if os.name == "nt":
        # /T: stage A spawns the transition engine as its own child.
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                       capture_output=True, check=False)
    else:
        try:
            os.killpg(os.getpgid(pid), signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            pass


def _spawn(cmd: list[str], cwd: Path, log: Path, extra_env: dict[str, str]) -> int:
    log.parent.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "PYTHONUNBUFFERED": "1", **config.engine_env(), **extra_env}
    flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    proc = subprocess.Popen(cmd, cwd=str(cwd), env=env,
                            stdout=log.open("wb"), stderr=subprocess.STDOUT,
                            creationflags=flags)
    return proc.pid


def _pipeline_modules():
    """`e2e_select` and `stable_decision`, from the vendored copy.

    Imported here rather than at module load so that a server whose pipeline
    folder is missing still starts and reports it through /v1/health, instead
    of failing to import and taking every other lane down with it.
    """
    scripts = str(config.PIPELINE_SCRIPTS)
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    import e2e_select  # noqa: PLC0415
    import stable_decision  # noqa: PLC0415
    return e2e_select, stable_decision


def _missing() -> list[Reason]:
    """Whatever the pipeline needs and does not have, as reasons."""
    out: list[Reason] = []
    for what, path in (("pipeline", config.PIPELINE_SCRIPTS),
                       ("stage_a_root", config.STAGE_A_ROOT),
                       ("stage_b_root", config.STAGE_B_ROOT),
                       ("data_root", config.SLOW_DATA_ROOT)):
        if not Path(path).exists():
            out.append(Reason(f"e2e.{what}_missing", {"path": str(path)}))
    for what, runner in (("stage_a_runner", config.STAGE_A_RUNNER),
                         ("stage_b_runner", config.STAGE_B_RUNNER)):
        if not Path(runner).exists():
            out.append(Reason(f"e2e.{what}_missing", {"path": str(runner)}))
    if not Path(config.SLOW_ENGINE_PYTHON).exists():
        out.append(Reason("e2e.interpreter_missing",
                          {"path": str(config.SLOW_ENGINE_PYTHON)}))
    return out


# --------------------------------------------------------------------------
#  stage A, behind the Optimiser port
# --------------------------------------------------------------------------

class E2EOptimiser:
    """The pipeline's stage A: the optimiser proposes, the transition engine
    prices. One process, watched through its own progress file."""

    def capabilities(self) -> Capabilities:
        bad = _missing()
        return Capabilities(
            name="e2e-stage-a",
            version=_pipeline_version(),
            healthy=not bad,
            supports_progress=True,
            supports_cancel=True,
            typical_seconds=300,
            max_seconds=config.E2E_STAGE_A_MAX_SECONDS,
            health_reasons=bad,
        )

    def start(self, req: ports.Request, workdir: Path) -> Handle:
        caps = self.capabilities()
        if not caps.healthy:
            raise ports.EngineError(ports.ENGINE_UNAVAILABLE, caps.health_reasons[0])

        sa = Path(workdir) / "stage_a"
        sa.mkdir(parents=True, exist_ok=True)
        (sa / "persona.json").write_text(json.dumps(req.persona), encoding="utf-8")
        (sa / "ci.json").write_text(json.dumps(req.ci), encoding="utf-8")
        # `_to_result` reads the current portfolio from <workdir>/input/ci.json
        # to give the "keep" row its allocation. Stage A's own copy lives
        # beside the row, so put one where the translation looks for it.
        (sa / "input").mkdir(exist_ok=True)
        (sa / "input" / "ci.json").write_text(json.dumps(req.ci), encoding="utf-8")
        # The advisor's proposals travel to the decider, not to stage A: the
        # optimiser proposes its own. Kept here so the decider finds them
        # without the route having to hand them over a second time.
        (sa / "proposals.json").write_text(
            json.dumps(req.proposals or []), encoding="utf-8")
        (sa / "options.json").write_text(json.dumps({
            "client_id": req.run_id[:12],
            "tax_model": config.SLOW_TAX_MODEL,
            "feedback": config.SLOW_FEEDBACK,
            "config": config.SLOW_ENGINE_CONFIG or None,
            # Written here, read by run_stage_b.py when it starts an arm.
            # Stage A does not use it; the file is simply the one place both
            # halves of a run can agree on without the route handing it over
            # twice (RE-172).
            "spending_mode": getattr(req, "spending_mode", "withdrawal_rate"),
        }), encoding="utf-8")

        pid = _spawn(
            [str(config.SLOW_ENGINE_PYTHON), "-B",
             str(config.STAGE_A_RUNNER), str(workdir)],
            cwd=Path(config.STAGE_A_ROOT),
            log=sa / "stdout.log",
            extra_env={"STAGE_A_ROOT": str(config.STAGE_A_ROOT),
                       "LPL_DATAROOT": str(config.SLOW_DATA_ROOT)},
        )
        return Handle(adapter="e2e", run_id=req.run_id, workdir=str(workdir),
                      state={"pid": pid, "t0": time.time()})

    def poll(self, handle: Handle) -> Progress:
        sa = Path(handle.workdir) / "stage_a"
        total = len(PHASES)
        if (Path(handle.workdir) / "cancelled").exists():
            return Progress("cancelled", "cancelled", 0, total, False)
        if (sa / "row.json").exists():
            return Progress("done", "stage_a", 1, total, False)
        if (sa / "error.json").exists():
            return Progress("failed", "stage_a", 0, total, False)

        lines = _tail(sa / "progress.jsonl")
        last = lines[-1] if lines else None

        # Liveness FIRST, before the "nothing yet" case. It used to come
        # second, so a child that died before writing its first progress line
        # -- the shape every startup failure takes -- was reported as
        # `running` for the whole 40-minute budget. The run log said
        # "importing numpy" eight times about a process that had already
        # exited. There is no state in which a dead pid and no row is
        # anything other than a failure.
        # ...with a short grace period, because `tasklist` does not always
        # show a process in the first moments of its life, and a false
        # "failed" here would be worse than a slow true one.
        started = time.time() - float(handle.state.get("t0") or 0)
        if started > 3.0 and _confirmed_dead(handle.state, handle.state.get("pid")):
            # The row is written as the process ends, so look once more before
            # calling this a failure: the alternative is losing a finished run
            # to the gap between the last write and the final exit.
            if (sa / "row.json").exists():
                return Progress("done", "stage_a", 1, total, False)
            if last is None:
                return Progress(
                    "failed", "stage_a: the engine exited before it started work",
                    0, total, False,
                    note="the process is gone and wrote no progress at all; "
                         "check stage_a/stdout.log, and check that the run "
                         "folder the child was given actually exists from ITS "
                         "working directory")
            return Progress("failed", "stage_a: the engine exited without a result",
                            0, total, False,
                            note=f"last thing the engine said: {last.get('stage')}")
        if last is None:
            # numpy, cvxpy and the data bundle load before the first stage.
            return Progress("running", "stage_a", 0, total, True,
                            note="importing numpy, cvxpy and the data bundle; "
                                 "the engine reports nothing until that is done")
        inner = str(last.get("stage") or "")
        return Progress("running", f"stage_a: {inner}" if inner else "stage_a",
                        0, total, True, note=_stage_a_note(inner, last, lines))

    def collect(self, handle: Handle) -> Result:
        sa = Path(handle.workdir) / "stage_a"
        row = _read(sa / "row.json")
        if row is None:
            err = _read(sa / "error.json") or {}
            raise ports.EngineError(
                ports.ENGINE_INTERNAL,
                Reason("e2e.stage_a_no_row",
                       {"note": str(err.get("message") or err.get("code") or "")[:300]}))
        # The same translation the integrated adapter uses: identical row.
        return _to_result(row, sa)

    def cancel(self, handle: Handle) -> None:
        (Path(handle.workdir) / "cancelled").touch()
        _kill(handle.state.get("pid"))


# --------------------------------------------------------------------------
#  selection + the three arms + delivery, behind the Decider port
# --------------------------------------------------------------------------

class E2EDecider:
    """Selection, the three arms and the delivered decision.

    `poll()` is the pump: it starts the next arm when the current one ends.
    A blocking implementation could not be cancelled, could not say where it
    had got to, and would lose every finished arm when one of them failed.
    """

    def capabilities(self) -> Capabilities:
        bad = _missing()
        return Capabilities(
            name="e2e-decider",
            version=_pipeline_version(),
            healthy=not bad,
            supports_progress=True,
            supports_cancel=True,
            typical_seconds=900,
            max_seconds=config.E2E_STAGE_B_MAX_SECONDS,
            health_reasons=bad,
        )

    # ---- selection -------------------------------------------------------

    def _select(self, workdir: Path, client_id: str) -> None:
        """The K=3 menu selection, by the pipeline's own script.

        Called with the arguments `run_end_to_end.sh` passes it, over a
        one-client rows file, so the folder stage B reads is the folder the
        cluster would have written.
        """
        e2e_select, _ = _pipeline_modules()
        sa = _stage_a(workdir)
        sel = workdir / "selection"
        sel.mkdir(parents=True, exist_ok=True)

        row = _read(sa / "row.json")
        if not row:
            (sel / "selection.json").write_text("[]", encoding="utf-8")
            return

        # `kind` is how the cluster worker frames a row when it writes the
        # jsonl, and `load_rows` filters on it. Ours is written the same way
        # so the pipeline's reader needs no special case.
        rows = sa / "rows.jsonl"
        rows.write_text(json.dumps(dict(row, kind="client"), default=str) + "\n",
                        encoding="utf-8")
        lst = sa / "list.json"
        lst.write_text(json.dumps([{
            "id": client_id,
            "persona_path": str(sa / "persona.json"),
            "ci_path": str(sa / "ci.json"),
        }]), encoding="utf-8")

        argv = ["--rows", str(rows), "--list", str(lst), "--ids", client_id,
                "--out", str(sel), "--k", str(config.SELECT_K),
                "--rule", config.SELECT_RULE,
                "--anchors", str(config.SELECT_ANCHORS)]
        # The advisor's own proposals, none or many, as CI-schema records --
        # the pipeline takes them by folder and labels them in file-name
        # order. Written here so the comparison runs over the whole menu.
        adv = self._advisor_dir(workdir, client_id)
        if adv is not None:
            argv += ["--advisor-dir", str(adv)]
        e2e_select.main(argv)

    def _advisor_dir(self, workdir: Path, client_id: str) -> Path | None:
        """`<client>.advisor_pi<N>.json`, one file per advisor proposal.

        Sorted file names ARE the labels ("Advisor PI 1, 2, ..."), so the
        index is zero-padded: without it a tenth proposal would sort between
        the first and the second and the labels would move between runs.
        """
        props = _read(_stage_a(workdir) / "proposals.json") or []
        if not isinstance(props, list) or not props:
            return None
        out = workdir / "advisor_pis"
        out.mkdir(parents=True, exist_ok=True)
        written = 0
        for i, p in enumerate(props, start=1):
            rec = (p or {}).get("record") if isinstance(p, dict) else None
            if not isinstance(rec, dict) or not rec.get("accounts"):
                continue
            (out / f"{client_id}.advisor_pi{i:02d}.json").write_text(
                json.dumps(rec), encoding="utf-8")
            written += 1
        return out if written else None

    # ---- the arms --------------------------------------------------------

    def _start_arm(self, handle: Handle, arm: str) -> bool:
        """One arm. False when there is nothing to decide.

        The argument list is `build_loop_package.py`'s with its paths made
        absolute: same flags, same order, same `--advisor-model`, same
        `--last-age auto`. The seed and the path count come from the arm.
        """
        wd = Path(handle.workdir)
        cid = handle.state["client_id"]
        inputs = wd / "selection" / "inputs"
        pi = inputs / f"{cid}.pi.json"
        if not pi.is_file():
            return False

        spec = next((a for a in config.E2E_ARMS if a[0] == arm), None)
        if spec is None:
            return False
        _name, paths, seed = spec

        sel = _read(wd / "selection" / "selection.json")
        entries = sel if isinstance(sel, list) else []
        entry = next((e for e in entries if e.get("client") == cid), {})

        argv = ["--persona", str(inputs / f"{cid}.persona.json"),
                "--ci", str(inputs / f"{cid}.ci.json"),
                "--pi", str(pi)]
        # As the pipeline's build_loop_package.client_args: every advisor PI
        # of the client, the plan, our other proposals, the interim check.
        for adv in entry.get("advisor_pis") or []:
            argv += ["--advisor-pi", str(inputs / adv)]
        if entry.get("has_plan") and (inputs / f"{cid}.plan.json").is_file():
            argv += ["--plan", str(inputs / f"{cid}.plan.json")]
        for extra in entry.get("extra_pis") or []:
            argv += ["--extra-pi", str(inputs / extra)]
        argv += ["--interim-check"]
        if config.E2E_ADVISOR_MODEL:
            argv += ["--advisor-model"]
        argv += ["--paths", str(paths),
                 "--last-age", str(config.E2E_LAST_AGE),
                 "--workers", str(config.E2E_WORKERS),
                 "--out", str(wd / "stage_b" / "out" / f"{cid}_{arm}")]
        if seed is not None:
            argv += ["--seed", str(seed)]

        armdir = wd / "stage_b" / arm
        armdir.mkdir(parents=True, exist_ok=True)
        (armdir / "argv.json").write_text(json.dumps(argv), encoding="utf-8")
        pid = _spawn(
            [str(config.SLOW_ENGINE_PYTHON), "-B",
             str(config.STAGE_B_RUNNER), str(wd), arm],
            cwd=Path(config.STAGE_B_ROOT),
            log=armdir / "stdout.log",
            extra_env={"DECIDER_ROOT": str(config.STAGE_B_ROOT)},
        )
        handle.state["pid"] = pid
        handle.state["arm"] = arm
        # A new process: whatever we had concluded about the last one's
        # liveness says nothing about this one.
        handle.state["deaths"] = 0
        return True

    def _arm_doc(self, workdir: Path, client_id: str, arm: str) -> dict | None:
        return _read(workdir / "stage_b" / "out" / f"{client_id}_{arm}" / "comparison.json")

    # ---- the port --------------------------------------------------------

    def start(self, req: ports.DecisionRequest, workdir: Path) -> Handle:
        caps = self.capabilities()
        if not caps.healthy:
            raise ports.EngineError(ports.ENGINE_UNAVAILABLE, caps.health_reasons[0])

        wd = Path(workdir)
        cid = req.run_id[:12]
        handle = Handle(adapter="e2e", run_id=req.run_id, workdir=str(wd),
                        state={"client_id": cid, "t0": time.time(),
                               "phase": "select", "done": 0})
        self._select(wd, cid)
        handle.state["done"] = 2          # stage_a and select behind us
        if not self._start_arm(handle, config.E2E_ARMS[0][0]):
            handle.state["phase"] = "nothing_to_compare"
        else:
            handle.state["phase"] = f"stage_b:{config.E2E_ARMS[0][0]}"
        return handle

    def poll(self, handle: Handle) -> Progress:
        wd = Path(handle.workdir)
        total = len(PHASES)
        st = handle.state
        cid = st["client_id"]

        if (wd / "cancelled").exists():
            return Progress("cancelled", "cancelled", int(st.get("done", 0)), total, False)
        if st.get("phase") == "nothing_to_compare":
            return Progress("done", "deliver", total, total, False)

        arms = [a[0] for a in config.E2E_ARMS]
        docs = {a: self._arm_doc(wd, cid, a) for a in arms}
        have = [a for a in arms if docs[a] is not None]
        st["done"] = 2 + len(have)

        if len(have) == len(arms):
            st["phase"] = "deliver"
            return Progress("done", "deliver", total, total, False,
                            note=_arms_note(arms, docs, None, st))

        current = st.get("arm")
        if current and docs.get(current) is None:
            if not _confirmed_dead(st, st.get("pid")):
                return Progress("running", f"stage_b:{current}", st["done"], total,
                                True, note=_arms_note(arms, docs, current, st))
            # The process is gone and wrote nothing: this arm failed. The
            # pipeline's own rule covers it -- a missing arm makes the
            # delivered answer "keep, incomplete_seeds" rather than a crash --
            # so the remaining arms are still run.
            st["failed"] = sorted(set(st.get("failed", []) + [current]))

        nxt = next((a for a in arms
                    if a not in have and a not in st.get("failed", [])), None)
        if nxt is None:
            st["phase"] = "deliver"
            return Progress("done", "deliver", total, total, False,
                            note=_arms_note(arms, docs, None, st))
        if not self._start_arm(handle, nxt):
            st["phase"] = "nothing_to_compare"
            return Progress("done", "deliver", total, total, False,
                            note="no proposal reached the comparison, so there "
                                 "is nothing to decide")
        st["phase"] = f"stage_b:{nxt}"
        return Progress("running", f"stage_b:{nxt}", st["done"], total, True,
                        note=_arms_note(arms, docs, nxt, st))

    def collect(self, handle: Handle) -> DecisionSet:
        """The three arms, folded the pipeline's way.

        `_to_set` turns one arm's document into the DecisionSet this server's
        artifacts are made of -- the same translation the comparison adapter
        uses, because it is the same document. The verdict on top of it is
        NOT that arm's: it is `stable_decision` over all three, which is the
        only thing the pipeline calls delivered.
        """
        wd = Path(handle.workdir)
        cid = handle.state["client_id"]
        _sel, stable = _pipeline_modules()

        arms = [a[0] for a in config.E2E_ARMS]
        docs = {a: self._arm_doc(wd, cid, a) for a in arms}
        first = next((docs[a] for a in arms if docs[a]), None)
        if first is None:
            return DecisionSet(
                status="unavailable",
                reasons=[Reason("e2e.no_arm_completed", {"arms": len(arms)})],
                provenance={"decision_source": PIPELINE_SOURCE,
                            "decision_rule": PIPELINE_RULE},
                seconds=round(time.time() - float(handle.state.get("t0") or 0), 1))

        ds = _to_set(first)
        delivered = stable.stable_decision([docs[a] for a in arms])

        prov = dict(ds.provenance)
        prov.update({
            "decision_source": PIPELINE_SOURCE,
            "decision_rule": PIPELINE_RULE,
            "arms": [{"arm": a, "paths": p, "seed": s,
                      "available": docs[a] is not None}
                     for a, p, s in config.E2E_ARMS],
            "seeds_run": sum(1 for a in arms if docs[a] is not None),
            "seeds_agree": delivered.get("basis") == "three_seed_agreement",
            "delivered_basis": delivered.get("basis"),
            "delivered_grade": delivered.get("grade"),
            "per_seed": [list(x) for x in (delivered.get("per_seed") or [])],
        })

        decision = ds.decision
        if decision is not None:
            # The engine's own word for the fold, in the fields the page and
            # the artifacts already read.
            agree = delivered.get("basis") == "three_seed_agreement"
            n_ok = sum(1 for a in arms if docs[a] is not None)
            decision = type(decision)(
                verdict=str(delivered.get("verdict") or decision.verdict),
                winner_id=_winner_id(ds, delivered.get("winner")),
                winner_label=str(delivered.get("winner") or ""),
                margin=decision.margin,
                hurdle=decision.hurdle,
                reason=_delivered_reason(delivered),
                mode=decision.mode,
                per_mode={a: _arm_verdict(docs[a]) for a in arms if docs[a]},
                confidence=str(delivered.get("grade") or ("HIGH" if agree else "LOW")),
                modes_agreeing=(f"{n_ok} of {len(arms)} seeds agree" if agree
                                else "seeds disagree"),
                clearance_points=decision.clearance_points,
            )

        missing = [a for a in arms if docs[a] is None]
        reasons = list(ds.reasons)
        if missing:
            reasons.append(Reason("e2e.arms_missing", {"arms": missing}))
        if delivered.get("basis") == "not_reproducible":
            reasons.append(Reason("decision.seeds_disagree",
                                  {"seeds": len(arms),
                                   "detail": "the seeds do not name the same winner"}))

        return DecisionSet(
            decision=decision,
            scorecard=ds.scorecard,
            status=("partial" if missing else ds.status),
            engine_version=ds.engine_version,
            provenance=prov,
            reasons=reasons,
            seconds=round(time.time() - float(handle.state.get("t0") or 0), 1),
        )

    def cancel(self, handle: Handle) -> None:
        (Path(handle.workdir) / "cancelled").touch()
        _kill(handle.state.get("pid"))


# --------------------------------------------------------------------------
#  small readings of the delivered dict
# --------------------------------------------------------------------------

def _arms_note(arms: list[str], docs: dict[str, dict | None],
               current: str | None, state: dict) -> str:
    """Where the three arms stand, in one line.

        arm 2 of 3 running (v15s2, 100 paths, seed 20261121) · v15 keep
        / Current (CI) · still to run: v15s3

    Written every poll rather than only at the end, because an arm that
    finishes at four minutes into a twelve-minute decision is news, and
    because the three arms disagreeing is the single most important thing
    that can happen in this stage -- a reader should see it forming, not
    learn it from the final verdict.
    """
    spec = {a: (p, s) for a, p, s in config.E2E_ARMS}
    parts: list[str] = []

    if current:
        paths, seed = spec.get(current, (None, None))
        where = f"arm {arms.index(current) + 1} of {len(arms)} running ({current}"
        if paths:
            where += f", {paths} paths"
        where += f", seed {seed})" if seed is not None else ", default seed)"
        parts.append(where)

    for a in arms:
        doc = docs.get(a)
        if doc is None:
            continue
        dom = (((doc.get("decision") or {}).get("decisions") or {}).get("dominance") or {})
        verdict = str(dom.get("verdict") or "?")
        winner = str(dom.get("winner") or "")
        parts.append(f"{a} {verdict}" + (f" / {winner}" if winner else ""))

    failed = list(state.get("failed") or [])
    if failed:
        parts.append("no result: " + ", ".join(failed))

    todo = [a for a in arms
            if docs.get(a) is None and a != current and a not in failed]
    if todo:
        parts.append("still to run: " + ", ".join(todo))

    # Two arms in and already disagreeing: say so now, because this is what
    # decides whether the delivered answer can be a switch at all.
    named = {str(((((docs.get(a) or {}).get("decision") or {}).get("decisions") or {})
                  .get("dominance") or {}).get("winner") or "")
             for a in arms if docs.get(a)}
    named.discard("")
    if len(named) > 1:
        parts.append("the arms have named different winners, so the three-seed "
                     "rule can no longer deliver a switch")

    return " · ".join(parts)


def _arm_verdict(doc: dict | None) -> str:
    if not doc:
        return ""
    dom = (((doc.get("decision") or {}).get("decisions") or {}).get("dominance") or {})
    return str(dom.get("verdict") or "")


def _winner_id(ds: DecisionSet, label: str | None) -> str:
    if not label:
        return ""
    return next((s.id for s in ds.scorecard if s.label == label), "")


def _delivered_reason(delivered: dict) -> str:
    basis = str(delivered.get("basis") or "")
    return {
        "three_seed_agreement":
            "every seed named the same winner, which is what earns the move",
        "not_reproducible":
            "a seed said switch but the seeds do not name the same winner, so the "
            "current portfolio is kept",
        "incomplete_seeds":
            "at least one seed has no result, so the three-seed rule cannot be "
            "applied; this is not an endorsement of the current portfolio",
    }.get(basis, basis)


def _pipeline_version() -> str:
    """What is vendored, for /v1/health and for every artifact's provenance."""
    pin = _read(Path(config.PIPELINE_ROOT).parent / "pipeline.json") or {}
    folder = pin.get("folder") or Path(config.PIPELINE_ROOT).parent.name
    return f"e2e-pipeline {folder}"


def build(_config) -> ports.Optimiser:
    """`ENGINE_OPTIMISER=e2e`."""
    return E2EOptimiser()


def build_decider(_config) -> ports.Decider:
    """`ENGINE_DECIDER=e2e`."""
    return E2EDecider()

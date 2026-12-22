"""The slow lane: one folder per run, one background worker.

File-backed rather than a queue server, because a run that outlives the
process has to be readable afterwards and a demo should be shippable as a
folder. `state.json` is the single source of truth and is replaced
atomically; nothing infers status from which files happen to exist.

The honesty rule lives here too. optengine reports no progress at all, so the
bar is a clock, and a clock is never allowed to claim the work is finished:
`done` saturates one stage short, and only a real completion moves it to the
end.
"""

from __future__ import annotations

import asyncio
import csv
import hashlib
import json
import os
import sys
import threading
import time
import traceback
import uuid
from dataclasses import asdict, replace
from pathlib import Path
from typing import Any

from . import config, excel, ports
from .explain import explain
from .normalise import input_policy
from .ports import (DecisionSet, EngineError, Handle, Progress, ProjectionSet,
                    Reason, Request)

# Bump to invalidate every cached run.
CACHE_EPOCH = 1

BOOT_ID = uuid.uuid4().hex[:12]


def _assumed_fields(d: Path) -> dict:
    """Every leaf the server had to invent, grouped by the document it is in."""
    out: dict[str, list[str]] = {}
    for name, key in (("persona.json", "persona"), ("ci.json", "ci")):
        f = d / "input" / name
        if not f.exists():
            continue
        try:
            doc = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            continue
        out[key] = list(doc.get("unknown_fields") or [])
    return out


def run_id_for(req_payload: dict, caps: ports.Capabilities) -> str:
    """Content-addressed: identical inputs through the identical engine give
    the identical id, so a repeat is a cache hit rather than 7 more minutes.

    The engine name and version are part of the hash on purpose -- swapping
    the optimiser must miss the whole cache, not silently serve another
    engine's answers.
    """
    # WEB-39. Only the optimiser's name and version used to be here, so a
    # change of retirement engine, decision mode, path count or seed left the
    # id untouched and the old artifacts were served as if nothing had moved.
    # A stand-in test returned stale results after the decision engine changed.
    blob = json.dumps(
        {"epoch": CACHE_EPOCH, "engine": caps.name, "engine_version": caps.version,
         "stack": {
             "optimiser_root": config.SLOW_ENGINE_ROOT.name,
             "optimiser_config": config.SLOW_ENGINE_CONFIG,
             "tax_model": config.SLOW_TAX_MODEL,
             "projection_root": config.PROJECTION_ENGINE_ROOT.name,
             "projection_paths": config.PROJECTION_PATHS,
             "projection_seed": config.PROJECTION_SEED,
             "projection_last_age": config.PROJECTION_LAST_AGE,
             "comparison_root": config.COMPARISON_ENGINE_ROOT.parent.name,
             "comparison_paths": config.COMPARISON_PATHS,
             # Every seed is in the hash: a run decided on three seeds is not
             # the same answer as one decided on one, and must not be served
             # from the other's cache entry.
             "comparison_seeds": config.COMPARISON_SEEDS,
             "comparison_mode": config.COMPARISON_MODE,
             # Which candidates reach the decision changes its answer, so a
             # run stored under another rule must not be served from cache.
             "comparison_shortlist": config.COMPARISON_SHORTLIST,
             "comparison_shortlist_rule": "family+risk_anchor",
             "data_root": config.SLOW_DATA_ROOT.name,
         },
         **req_payload},
        sort_keys=True, separators=(",", ":"), default=str,
    ).encode()
    return "r_" + hashlib.sha256(blob).hexdigest()[:16]


def projection_id_for(payload: dict, caps: ports.Capabilities) -> str:
    """The same content-addressing, under its own prefix.

    A projection is its own entity: the same persona and portfolios through
    the same engine, paths and seed give the same answer, so a repeat is a
    cache hit. The prefix keeps the two queues apart in one folder.
    """
    blob = json.dumps(
        {"epoch": CACHE_EPOCH, "engine": caps.name, "engine_version": caps.version,
         **payload},
        sort_keys=True, separators=(",", ":"), default=str,
    ).encode()
    return "p_" + hashlib.sha256(blob).hexdigest()[:16]


def _final_portfolio(job: Path, dset: DecisionSet, won) -> dict | None:
    """What the client ends up holding, and what it is made of.

    The accounts come from the client's own CI -- the engines return weights
    and sleeves, never the account names a client would recognise, and a
    donut labelled "us_large_cap" is not a document anybody can hand over.

    `sleeves_before` / `sleeves_after` are the asset mixes the back-test
    started each portfolio from, which is the only mix both the current and
    the recommended portfolio are stated in on the same basis.
    """
    ci_file = job / "input" / "ci.json"
    if not ci_file.exists():
        return None
    try:
        ci = json.loads(ci_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None

    dec = dset.decision
    keeping = dec is None or dec.winner_id == "CI00" or str(dec.verdict).lower() == "keep"
    current = next((s for s in dset.scorecard if s.kind == "current"), None)

    def alloc(s) -> dict:
        return ((s.figures or {}).get("backtest") or {}).get("allocation_start") or {}

    accounts = []
    for a in (ci.get("accounts") or []):
        value = a.get("value")
        if value in (None, 0):
            continue
        accounts.append({
            "label": str(a.get("account_type") or "account").replace("_", " ").title(),
            "owner": (str(a.get("owner") or "").title() or None),
            "value_before": value,
        })
    if not accounts:
        return None

    return {
        "kind": "current" if keeping else "proposed",
        "total_value": ci.get("total_value"),
        "sleeves_before": alloc(current),
        "sleeves_after": alloc(current if keeping else won),
        "accounts": accounts,
        # The trades that reach the RECOMMENDED portfolio -- not the
        # optimiser's. `plan.json` holds a priced plan for the optimiser's own
        # pick only (integrated.py writes `best_plan` for `choice.best`), so
        # filling this from there named one portfolio and listed another's
        # trades. `portfolios.json` has a trade list for every candidate, and
        # the winner is found in it by label.
        "trades": [] if keeping else _winner_trades(job, dset, ci),
    }


def _winner_trades(job: Path, dset: DecisionSet, ci: dict) -> list[dict]:
    """The lot-level trades that reach the decider's winner.

    Joined by LABEL, not by id. The decider numbers its own candidates
    (`D01`) and the optimiser numbers its (`C02`); the two id spaces never
    meet, but both carry the engine's own label for the portfolio -- the
    decider's winner "Benchmark 1/N" is the optimiser's C02. That is the same
    join the engine team's end-to-end pipeline makes.

    `executed_by` comes from the client's CI, not from the trade: an account
    we do not hold is one the CLIENT has to act on, and a trade list that
    does not say so reads as though the advisor will place all of it.
    """
    dec = dset.decision
    label = (dec.winner_label if dec else "") or ""
    if not label:
        return []
    arts = job / "artifacts"
    try:
        cands = json.loads((arts / "candidates.json").read_text(encoding="utf-8"))
        books = json.loads((arts / "portfolios.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    cid = next((c.get("id") for c in cands
                if isinstance(c, dict) and c.get("label") == label), None)
    trades = ((books.get(cid) or {}).get("trades") or []) if cid else []
    if not trades:
        return []

    # Who places the trade. `scope` is the CI's own word for it: an employer
    # plan or a held-away account is outside our discretion.
    by_id = {a.get("account_id"): a for a in (ci.get("accounts") or [])}

    def who(acc_id: str) -> str:
        scope = str((by_id.get(acc_id) or {}).get("scope") or "")
        return "client" if scope in ("held_away", "restricted") else "advisor"

    def name_of(acc_id: str) -> str | None:
        a = by_id.get(acc_id) or {}
        t = str(a.get("account_type") or "").replace("_", " ").title()
        owner = str(a.get("owner") or "").title()
        return (f"{t} ({owner})" if t and owner else t or None)

    out = []
    for t in trades:
        acc = str(t.get("account") or "")
        out.append({**t,
                    "account_label": name_of(acc),
                    "name": t.get("label"),
                    "executed_by": who(acc)})
    return out


def _stages_disagree(doc: dict, dec) -> bool:
    """Do the optimiser and the decider actually recommend different things?

    Each stage names the current portfolio in its own vocabulary, so the
    labels cannot be compared directly: the optimiser's keep row is "Keep the
    current portfolio" and the decider's winner is "Current (CI)". Comparing
    those as strings called every run a disagreement, including the seven
    where both stages said keep.

    What CAN be compared is whether each stage chose to move, and if both
    did, to what. The optimiser says so in its verdict -- `retain` means it
    picked the keep row. The decider says so in `winner_id`, which is "CI00"
    for the current portfolio whatever the engine version spells the label,
    and that also catches the `no_suitable_candidate` verdict, which is a
    keep by another name.
    """
    optimiser_keeps = str(doc.get("verdict") or "") == "retain"
    decider_keeps = dec.winner_id == "CI00" or str(dec.verdict or "").lower() == "keep"
    if optimiser_keeps != decider_keeps:
        return True
    if optimiser_keeps:                       # both keep: the same answer
        return False
    return bool(dec.winner_label and doc.get("target_label")
                and dec.winner_label != doc.get("target_label"))


class Store:
    # Every reader of state.json lives in THIS process: the run, projection
    # and decision workers all reach it through to_thread, and the routes read
    # it directly. On Windows os.replace() fails with PermissionError(13)
    # while any handle is open on the destination, so a reader in one thread
    # killed a writer in another -- a run died at 451s with nothing but
    # "adapter.raised: PermissionError" while its engine kept going.
    #
    # Retrying was not enough: under sustained reading the replace never wins.
    # Serialising access removes the collision instead of racing it. The files
    # are a few kilobytes and the critical section is microseconds.
    _io = threading.RLock()

    def __init__(self, root: Path):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self._wake = asyncio.Event()

    # --- paths ----------------------------------------------------------
    def dir(self, run_id: str) -> Path:
        return self.root / run_id

    def state_path(self, run_id: str) -> Path:
        return self.dir(run_id) / "state.json"

    def exists(self, run_id: str) -> bool:
        return self.state_path(run_id).exists()

    # --- state ----------------------------------------------------------
    def read(self, run_id: str) -> dict | None:
        p = self.state_path(run_id)
        if not p.exists():
            return None
        # A concurrent os.replace can be caught mid-write. Retry with a little
        # more patience than before: three attempts 20 ms apart was tight
        # enough that real runs lost reads, and a lost read used to mean a lost
        # record (see patch()).
        for i in range(8):
            try:
                with self._io:
                    return json.loads(p.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                time.sleep(0.02 * (i + 1))
        return None

    def write(self, run_id: str, state: dict) -> None:
        """Atomic replace, with Windows' sharing rules allowed for.

        `os.replace` is atomic everywhere, but on Windows it raises
        PermissionError(13) when ANY other handle is open on the destination.
        The worker patches once a second, the browser polls, and the
        projection and decision workers read the same file -- so collisions
        happen, and one used to kill a run seven minutes in with nothing but
        `adapter.raised: PermissionError`. The engine kept running, unwatched.

        Retrying was the first attempt and it did not work: under sustained
        reading the replace never won -- 50 of 50 progress writes AND the
        terminal write were lost in a test. Serialising on the class lock
        removes the collision instead of racing it, since every reader is in
        this process. Measured after: 300 writes against 3,835 concurrent
        reads, all landed, in order.
        """
        d = self.dir(run_id)
        tmp = d / f"state.json.{os.getpid()}.{threading.get_ident()}.tmp"
        target = self.state_path(run_id)
        with self._io:
            tmp.write_text(json.dumps(state, indent=1), encoding="utf-8")
            try:
                os.replace(tmp, target)
            except PermissionError:
                # Something outside this process is holding it. Rare, and the
                # next write will land -- but never silently.
                tmp.unlink(missing_ok=True)
                print(f"[store] could not write {run_id} state: file is held open",
                      file=sys.stderr, flush=True)

    def patch(self, run_id: str, **fields: Any) -> dict:
        """Read-modify-write one state file.

        `self.read() or {}` used to stand in here, and it destroyed runs: read()
        returns None both when there is no state yet AND when it caught the file
        mid-write, so a single unlucky read replaced the whole record with just
        the fields being patched. A run that had been going for twenty minutes
        came back as `{"decision_stage": "...140/200 tasks"}` and every
        subsequent GET 500'd on the missing `status`.

        An existing file that will not parse is a failure, not an empty state.
        Patching is best-effort by design -- it is progress reporting, and the
        engine keeps running -- so this gives up on that one write rather than
        taking the run down with it.
        """
        existing = self.state_path(run_id).exists()
        state = self.read(run_id)
        if state is None:
            if existing:
                return {}          # unreadable: skip this write, keep the record
            state = {}
        state.update(fields)
        self.write(run_id, state)
        return state

    # --- lifecycle ------------------------------------------------------
    def create(self, run_id: str, req: Request, caps: ports.Capabilities) -> dict:
        d = self.dir(run_id)
        (d / "artifacts").mkdir(parents=True, exist_ok=True)
        (d / "input").mkdir(parents=True, exist_ok=True)
        # A retry of a cancelled run reuses its folder (the id is a content
        # hash): clear the old cancel markers (the run's and each engine
        # adapter's), or the new run is cancelled at once.
        (d / "cancel").unlink(missing_ok=True)
        for marker in d.rglob("cancelled"):
            if marker.is_file():
                marker.unlink(missing_ok=True)

        # The engine's input policy, applied once so every lane agrees. The
        # optimiser does this to the persona and the CI inside `solve_client`
        # whatever we send; the decision, projection and back-test lanes read
        # these files, and the advisor's proposal is ours to conform. Doing it
        # anywhere but here would leave two of the four comparing portfolios
        # of different sizes. Nothing moves for a client with no spot gold or
        # crypto, which today is every client.
        persona, ci, proposals, policy = input_policy.apply(
            req.persona, req.ci, req.proposals)
        if policy:
            # The submitted inputs are kept whole: the trimmed ones are what
            # the engines read, and a reader has to be able to see both.
            (d / "input" / "submitted").mkdir(parents=True, exist_ok=True)
            (d / "input" / "submitted" / "persona.json").write_text(
                json.dumps(req.persona, indent=1), encoding="utf-8")
            (d / "input" / "submitted" / "ci.json").write_text(
                json.dumps(req.ci, indent=1), encoding="utf-8")
            if req.proposals:
                (d / "input" / "submitted" / "proposals.json").write_text(
                    json.dumps(req.proposals, indent=1), encoding="utf-8")
            (d / "input" / "input_policy.json").write_text(
                json.dumps(policy, indent=1), encoding="utf-8")

        (d / "input" / "persona.json").write_text(json.dumps(persona, indent=1), encoding="utf-8")
        (d / "input" / "ci.json").write_text(json.dumps(ci, indent=1), encoding="utf-8")
        if proposals:
            (d / "input" / "proposals.json").write_text(json.dumps(proposals, indent=1), encoding="utf-8")

        # Created empty so a GET while queued is an empty 200, not a 404.
        (d / "stream.jsonl").touch()
        (d / "events.jsonl").touch()

        state = {
            "run_id": run_id, "status": "queued", "stage": "queued",
            "done": 0, "total": max(1, len(caps.stage_model) or 1),
            "progress_is_estimate": not caps.supports_progress,
            "created_at": time.time(), "started_at": None, "finished_at": None,
            "engine": {"name": caps.name, "version": caps.version},
            "mode": req.mode, "proposals": len(proposals),
            # RE-172. The run's answer to "what does this client spend?",
            # decided once at creation and read by every later stage, so the
            # projection and the decision cannot disagree about it.
            "spending_mode": req.spending_mode,
            "boot_id": BOOT_ID, "cancel_requested": False, "error": None,
        }
        if policy:
            state["input_policy"] = policy
        self.write(run_id, state)
        self.log(run_id, "queued", engine=caps.name, engine_version=caps.version,
                 accounts=len(ci.get("accounts") or []), proposals=len(proposals),
                 mode=req.mode, spending_mode=req.spending_mode)
        if policy:
            self.log(run_id, "input_policy",
                     set_aside_usd=policy["set_aside_usd"],
                     holdings=len(policy["items"]),
                     proposals_conformed=len(policy.get("proposals") or []))
        self._wake.set()
        return state

    def queued(self) -> list[str]:
        out = []
        for d in sorted(self.root.glob("r_*")):
            s = self.read(d.name)
            if s and s.get("status") == "queued":
                out.append(d.name)
        return out

    async def next_queued(self) -> str:
        while True:
            q = self.queued()
            if q:
                return q[0]
            self._wake.clear()
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=2.0)
            except asyncio.TimeoutError:
                pass



    def create_projection(self, proj_id: str, persona: dict, portfolios: dict[str, dict],
                          paths: int, seed: int, last_age: int,
                          caps: ports.Capabilities) -> dict:
        """A projection asked for on its own, not as a stage of a run."""
        d = self.dir(proj_id)
        (d / "artifacts").mkdir(parents=True, exist_ok=True)
        (d / "input").mkdir(parents=True, exist_ok=True)
        (d / "input" / "persona.json").write_text(json.dumps(persona, indent=1), encoding="utf-8")
        (d / "input" / "portfolios.json").write_text(json.dumps(portfolios, indent=1), encoding="utf-8")
        (d / "events.jsonl").touch()

        state = {
            "run_id": proj_id, "kind": "projection",
            # `status` is the projection's own, so one GET answers either kind.
            "status": "queued", "stage": "queued",
            "done": 0, "total": max(1, len(portfolios)),
            "progress_is_estimate": False,
            "created_at": time.time(), "started_at": None, "finished_at": None,
            "engine": {"name": caps.name, "version": caps.version},
            "paths": paths, "seed": seed, "last_age": last_age,
            "portfolios": len(portfolios),
            "boot_id": BOOT_ID, "cancel_requested": False, "error": None,
        }
        self.write(proj_id, state)
        self.log(proj_id, "queued", engine=caps.name, engine_version=caps.version,
                 portfolios=len(portfolios), paths=paths, seed=seed)
        self._wake.set()
        return state

    def queued_projections(self) -> list[str]:
        out = []
        for d in sorted(self.root.glob("p_*")):
            s = self.read(d.name)
            if s and s.get("status") == "queued":
                out.append(d.name)
        return out


    def decidable(self) -> list[str]:
        """Runs that finished and have not been decided yet.

        Waits for the projection stage to settle first -- not because the
        decision needs it, but because both engines take eight workers and a
        laptop only has so many.
        """
        out = []
        for d in sorted(self.root.glob("r_*")):
            st = self.read(d.name)
            # WEB-33. This waited for the projection to settle, but when the
            # projection worker is not running at all its status stays empty
            # for ever and the decision never starts: `complete`, both later
            # statuses blank, comparison.json 404, health cheerfully ok.
            proj = st.get("projection_status") if st else None
            proj_settled = (proj not in (None, "", "queued", "running")
                            or not config.PROJECTION_ENABLED)
            if (st and st.get("status") == "complete"
                    and proj_settled
                    # "queued" for the same reason as in projectable().
                    and st.get("decision_status") in (None, "", "queued")):
                out.append(d.name)
        return out

    def write_decision(self, run_id: str, dset: DecisionSet) -> None:
        d = self.dir(run_id) / "artifacts"
        d.mkdir(parents=True, exist_ok=True)
        (d / "comparison.json").write_text(
            json.dumps(asdict(dset), indent=1, default=str), encoding="utf-8")
        self._name_the_recommendation(d, dset)

    @staticmethod
    def _name_the_recommendation(d: Path, dset: DecisionSet) -> None:
        """Record WHICH portfolio is recommended, and which stage said so.

        `decision.json` is written by the optimiser stage, long before the
        decider runs, so every field in it describes the OPTIMISER's pick --
        `target_label`, `net_benefit`, `cost_to_switch`. When the decider then
        chooses a different portfolio, as it did on 6 of the 6 runs here that
        have both, the page showed the decider's headline above the
        optimiser's money: "Switch to Benchmark 1/N" over a $143 cost that
        belongs to A5 glide, whose real cost is $29,293.

        These fields are ADDED, never substituted. The optimiser's view stays
        exactly as it was and keeps its own name -- it is a real answer to a
        different question (highest 10-year advantage), and the engine review
        asks for it to remain visible, labelled as the optimiser's. A reader
        picks `recommended_*` when present and falls back to `target_label`,
        so artifacts written before this change still read.
        """
        f = d / "decision.json"
        if not f.exists() or dset.decision is None:
            return
        try:
            doc = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(doc, dict):
            return
        dec = dset.decision
        won = next((s for s in dset.scorecard if s.id == dec.winner_id
                    or s.label == dec.winner_label), None)
        doc.update({
            # P5. This file carries TWO verdicts and they legitimately
            # disagree: `verdict` is the OPTIMISER stage's own call about its
            # `target_label`, `recommended_verdict` is the decider's answer
            # about the run. On the 4 Dec reverification CP32 read
            # `verdict: full` / `recommended_verdict: keep` and CP33
            # `partial` / `keep` -- so a reader taking `verdict` alone
            # reported a switch for two clients the app recommends keeping.
            #
            # `verdict` is NOT renamed: it is in every stored artifact and in
            # the end-to-end test kit, and breaking those to fix a naming
            # problem would cost more than it saves. Instead it is aliased
            # under a name that says whose call it is, and the artifact now
            # states outright which field is the answer, so nobody has to
            # know the convention to read it correctly.
            "optimiser_verdict": doc.get("verdict"),
            "authoritative_verdict_field": "recommended_verdict",
            "recommended_id": dec.winner_id or None,
            "recommended_label": dec.winner_label or None,
            "recommended_verdict": dec.verdict or None,
            "recommended_source": "decider",
            "recommended_reason": dec.reason or None,
            "recommended_confidence": dec.confidence or None,
            # True when the two stages disagree. The page needs to know
            # without re-deriving it, because that is exactly when the
            # optimiser's money figures must not sit under the headline.
            #
            # Compared by SUBSTANCE, not by label. The two stages spell
            # keeping differently -- the optimiser's candidate is "Keep the
            # current portfolio", the decider's winner is "Current (CI)" --
            # so a string comparison called every run a disagreement,
            # including the seven where both stages said keep.
            "recommendation_differs_from_optimiser": _stages_disagree(doc, dec),
            # The criteria the decider actually won or lost on, so a reader
            # can see the basis of the recommendation without opening
            # comparison.json.
            "recommended_better_on": list(won.better_on) if won else [],
            "recommended_worse_on": list(won.worse_on) if won else [],
        })
        # The investor proposal's page 1 donut and page 5 "final portfolio"
        # are written from this. Built from the client's own CI, which is the
        # only place the accounts and their values exist.
        fp = _final_portfolio(d.parent, dset, won)
        if fp:
            doc["final_portfolio"] = fp
        f.write_text(json.dumps(doc, indent=1, default=str), encoding="utf-8")

    def projectable(self) -> list[str]:
        """Runs that finished and have not been projected yet.

        A run qualifies once its artifacts exist: the projection reads the
        portfolio documents the optimiser wrote, so it cannot start earlier,
        and there is no reason for it to start later.
        """
        out = []
        for d in sorted(self.root.glob("r_*")):
            st = self.read(d.name)
            # "queued" counts as not yet projected. The worker claims a run by
            # writing "queued" and only then spawns, so a server that died in
            # that gap -- or `recover()` re-queueing an orphan -- leaves a run
            # nothing would ever pick up again if this read `not status`.
            if (st and st.get("status") == "complete"
                    and st.get("projection_status") in (None, "", "queued")):
                out.append(d.name)
        return out

    def write_projection(self, run_id: str, pset: ProjectionSet) -> None:
        """One more artifact beside the run's own, written once and immutable."""
        d = self.dir(run_id) / "artifacts"
        d.mkdir(parents=True, exist_ok=True)
        (d / "projection.json").write_text(
            json.dumps(asdict(pset), indent=1, default=str), encoding="utf-8")

    # --- the log --------------------------------------------------------
    def log(self, run_id: str, event: str, **fields: Any) -> None:
        """Append one line to the run's log.

        The status endpoint only ever says where the run is *now*; this is the
        record of how it got there. Append-only and on disk, so the log of a
        run that finished last week reads the same as one happening now -- and
        so a browser that was closed mid-run can still show what happened.
        """
        line = {"t": round(time.time(), 3), "event": event, **fields}
        with (self.dir(run_id) / "events.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(line) + "\n")

    def events(self, run_id: str, since: int = 0) -> list[dict]:
        p = self.dir(run_id) / "events.jsonl"
        if not p.exists():
            return []
        lines = [l for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
        return [json.loads(l) for l in lines[since:]]

    def request_cancel(self, run_id: str) -> None:
        (self.dir(run_id) / "cancel").touch()
        self.patch(run_id, cancel_requested=True)

    def cancel_requested(self, run_id: str) -> bool:
        return (self.dir(run_id) / "cancel").exists()

    # --- results --------------------------------------------------------
    def write_result(self, run_id: str, result: ports.Result, elapsed: float) -> None:
        d = self.dir(run_id) / "artifacts"
        cands = [asdict(c) for c in result.candidates]

        (d / "candidates.json").write_text(json.dumps(cands, indent=1), encoding="utf-8")

        # How to reach the recommendation, and what each line of the bill is
        # for. Written whenever the engine produced one -- an engine that
        # cannot say how to get there simply omits it.
        if result.plan is not None:
            (d / "plan.json").write_text(
                json.dumps(asdict(result.plan), indent=1), encoding="utf-8")

        # What every other candidate holds, so a reader can open any row of
        # the table rather than only the one that won.
        if result.portfolios:
            (d / "portfolios.json").write_text(
                json.dumps({k: asdict(v) for k, v in result.portfolios.items()}),
                encoding="utf-8")

        chosen = next((c for c in result.candidates if c.is_chosen), None)
        retain = next((c for c in result.candidates if c.family == "retain"), None)
        (d / "decision.json").write_text(json.dumps({
            "run_id": run_id,
            "verdict": result.verdict,
            "target_label": chosen.label if chosen else None,
            "feasible": bool(chosen and chosen.feasible),
            "no_feasible_candidate": chosen is None,
            "p_success_current": retain.p_success if retain else None,
            "p_success_recommended": chosen.p_success if chosen else None,
            "delta_pts": chosen.delta_pts if chosen else None,
            # Nothing in either engine produces a standard error today, and a
            # fabricated one would be worse than an absent one.
            "standard_errors": None,
            "net_benefit": asdict(chosen.net_benefit) if chosen else None,
            "cost_to_switch": asdict(chosen.cost_to_switch) if chosen else None,
            "reasons": [asdict(r) for r in result.reasons],
        }, indent=1), encoding="utf-8")

        (d / "manifest.json").write_text(json.dumps({
            "run_id": run_id,
            "mode": (self.read(run_id) or {}).get("mode", "full"),
            "lane": "live",
            "engine": result.engine_version,
            "data_version": result.data_version,
            "completed_at": time.time(),
            "candidate_count": len(result.candidates),
            "proposal_count": sum(1 for c in result.candidates if c.is_proposal),
            "seconds": round(elapsed, 1),
            # WEB-07. The normalisers invent a value for every non-nullable
            # leaf the form does not collect -- every holding "sellable",
            # product type "etf", owner "primary", and 0 for most numbers --
            # and record each one in unknown_fields. 147 of them on the sample
            # client. They were written into the input documents and then
            # never shown to anyone, while the form says blanks are "recorded
            # as unknown, never zero". They are recorded; the engines still
            # use the 0. Carrying the list here is what lets the page say so.
            "assumed": _assumed_fields(d),
        }, indent=1), encoding="utf-8")

        # One tick per candidate. optengine produces candidates only at the
        # end, so this is a burst rather than a drip -- pollRun re-reads the
        # whole file each time, so a late burst still animates correctly.
        with (self.dir(run_id) / "stream.jsonl").open("w", encoding="utf-8") as fh:
            for seq, c in enumerate(result.candidates):
                fh.write(json.dumps({
                    "seq": seq, "id": c.id, "family": c.family, "label": c.label,
                    "volatility": float(c.volatility) if c.volatility else None,
                    "p_success": float(c.p_success) if c.p_success else None,
                    "risk_rule": c.risk_rule,
                    "t_ms": int(elapsed * 1000 * (seq + 1) / max(1, len(result.candidates))),
                }) + "\n")


def estimate(elapsed: float, stage_model, typical_s: float) -> tuple[str, int, int, int]:
    """Where a silent engine probably is, by the clock.

    Clamped one stage short of the end: progress is a guess, completion is a
    fact, and only the engine actually finishing may show the last stage.
    """
    stages = list(stage_model) or [("working", 1.0)]
    total = len(stages)
    share = min(0.999, elapsed / typical_s) if typical_s > 0 else 0.0
    acc = 0.0
    for i, (name, weight) in enumerate(stages):
        acc += weight
        if share < acc:
            eta = max(0, int(typical_s - elapsed))
            return name, min(i, total - 1), total, eta
    return stages[-1][0], total - 1, total, 0


class Ticker:
    """Decides when a stage is worth a log line.

    A log that only speaks when the stage NAME changes goes silent for the
    whole of a long stage -- and silence is indistinguishable from a hang.
    A log that speaks on every poll is unreadable and drowns the lines that
    matter. So three triggers, in the order a reader cares about them:

      the stage changed      the run moved on          -> "stage"
      the note changed       same stage, new news      -> "stage"
      the timer expired      neither, but time passed  -> "heartbeat"

    `heartbeat` is a separate event name on purpose: a reader filtering for
    what *happened* can drop them with one predicate, and a reader asking
    whether anything is alive can keep only them.
    """

    __slots__ = ("_stage", "_note", "_last", "_every")

    def __init__(self, every: float | None = None) -> None:
        self._stage: str | None = None
        self._note: str | None = None
        self._last = 0.0
        self._every = config.LOG_HEARTBEAT_SECONDS if every is None else every

    def due(self, stage: str, note: str | None) -> str | None:
        """`"stage"`, `"heartbeat"` or None -- the event to log, if any."""
        now = time.monotonic()
        if stage != self._stage or note != self._note:
            self._stage, self._note, self._last = stage, note, now
            return "stage"
        if self._every > 0 and now - self._last >= self._every:
            self._last = now
            return "heartbeat"
        return None


def _note_for(p: Progress, stage: str) -> str | None:
    """What the adapter said, else what we know the stage name to mean.

    The adapter's own note wins: it knows which arm is running and how many
    paths it has, which no table here could. `explain()` is the fallback for
    the engines that report a bare stage name and nothing else.
    """
    return p.note or explain(stage)


async def worker(store: Store, optimiser: ports.Optimiser) -> None:
    """One run at a time: a real optengine run is about 1.15 GB."""
    loop = asyncio.get_running_loop()

    async def to_thread(fn, *a):
        return await loop.run_in_executor(None, fn, *a)

    while True:
        try:
            run_id = await store.next_queued()
        except asyncio.CancelledError:
            return

        caps = optimiser.capabilities()
        state = store.read(run_id) or {}

        # Cancelled while it was still waiting its turn. Without this the job
        # is started anyway -- a two-gigabyte engine spawned purely to be
        # killed a second later, while the queue behind it waits.
        if state.get("cancel_requested"):
            store.patch(run_id, status="failed", finished_at=time.time(),
                        stage="cancelled",
                        error={"code": ports.CANCELLED,
                               "reason": {"code": "run.cancelled_in_queue", "params": {}}})
            store.log(run_id, "cancelled", elapsed_s=0)
            continue

        if not caps.healthy:
            store.patch(run_id, status="failed", finished_at=time.time(),
                        error={"code": ports.ENGINE_UNAVAILABLE,
                               "reason": {"code": "engine.not_installed", "params": {}}})
            continue

        req = Request(
            run_id=run_id,
            persona=json.loads((store.dir(run_id) / "input" / "persona.json").read_text(encoding="utf-8")),
            ci=json.loads((store.dir(run_id) / "input" / "ci.json").read_text(encoding="utf-8")),
            proposals=json.loads((store.dir(run_id) / "input" / "proposals.json").read_text(encoding="utf-8"))
            if (store.dir(run_id) / "input" / "proposals.json").exists() else [],
            mode=state.get("mode", "full"),
            spending_mode=state.get("spending_mode") or "withdrawal_rate",
        )

        t0 = time.time()
        first_stage = caps.stage_model[0][0] if caps.stage_model else "working"
        store.patch(run_id, status="running", started_at=t0, stage=first_stage)
        store.log(run_id, "started", engine=caps.name,
                  estimated=not caps.supports_progress,
                  typical_seconds=caps.typical_seconds)
        store.log(run_id, "stage", stage=first_stage, done=0,
                  total=max(1, len(caps.stage_model) or 1),
                  note=explain(first_stage))
        tick = Ticker()

        try:
            handle = await to_thread(optimiser.start, req, store.dir(run_id) / "engine")
            (store.dir(run_id) / "handle.json").write_text(
                json.dumps(handle.json(), indent=1), encoding="utf-8")

            while True:
                await asyncio.sleep(1.0)
                elapsed = time.time() - t0

                if store.cancel_requested(run_id):
                    await to_thread(optimiser.cancel, handle)
                    store.patch(run_id, status="failed", finished_at=time.time(),
                                error={"code": ports.CANCELLED,
                                       "reason": {"code": "run.cancelled", "params": {}}})
                    store.log(run_id, "cancelled", elapsed_s=round(elapsed, 1))
                    break

                if elapsed > caps.max_seconds:
                    await to_thread(optimiser.cancel, handle)
                    store.patch(run_id, status="failed", finished_at=time.time(),
                                error={"code": ports.TIMEOUT,
                                       "reason": {"code": "run.timed_out",
                                                  "params": {"seconds": int(elapsed)}}})
                    store.log(run_id, "failed", code=ports.TIMEOUT,
                              reason="run.timed_out", elapsed_s=round(elapsed, 1))
                    break

                p: Progress = await to_thread(optimiser.poll, handle)

                if p.state == "running":
                    if caps.supports_progress:
                        stage, done, total, eta = p.stage, p.done, p.total, p.eta_s
                    else:
                        stage, done, total, eta = estimate(
                            elapsed, caps.stage_model, caps.typical_seconds)
                    note = _note_for(p, stage)
                    store.patch(run_id, stage=stage, done=done, total=total,
                                eta_s=eta, elapsed_s=round(elapsed, 1),
                                note=note)
                    event = tick.due(stage, note)
                    if event:
                        store.log(run_id, event, stage=stage, done=done,
                                  total=total, eta_s=eta,
                                  elapsed_s=round(elapsed, 1), note=note)
                    continue

                if p.state == "cancelled":
                    store.patch(run_id, status="failed", finished_at=time.time(),
                                error={"code": ports.CANCELLED,
                                       "reason": {"code": "run.cancelled", "params": {}}})
                    break

                if p.state == "failed":
                    store.patch(run_id, status="failed", finished_at=time.time(),
                                error={"code": ports.ENGINE_INTERNAL,
                                       "reason": {"code": "engine.failed", "params": {}}})
                    break

                # done: only now may the bar reach the end.
                result = await to_thread(optimiser.collect, handle)
                store.write_result(run_id, result, time.time() - t0)
                total = max(1, len(caps.stage_model) or 1)
                store.patch(run_id, status="complete", stage="complete",
                            done=total, total=total, eta_s=0,
                            finished_at=time.time(),
                            elapsed_s=round(time.time() - t0, 1),
                            artifacts=["manifest.json", "decision.json", "candidates.json"])
                store.log(run_id, "candidates", count=len(result.candidates))
                store.log(run_id, "complete", verdict=result.verdict,
                          chosen=result.chosen_id,
                          seconds=round(time.time() - t0, 1),
                          artifacts=["manifest.json", "decision.json", "candidates.json"])
                break

        except EngineError as e:
            store.patch(run_id, status="failed", finished_at=time.time(),
                        error={"code": e.code, "reason": asdict(e.reason)})
            store.log(run_id, "failed", code=e.code, reason=e.reason.code)
        except Exception as e:  # noqa: BLE001 - an adapter bug must not kill the worker
            store.patch(run_id, status="failed", finished_at=time.time(),
                        error={"code": ports.ENGINE_INTERNAL,
                               "reason": {"code": "adapter.raised",
                                          "params": {"type": type(e).__name__}}})
            store.log(run_id, "failed", code=ports.ENGINE_INTERNAL,
                      reason="adapter.raised", type=type(e).__name__)
            # WEB-40. repr(e) alone cost an hour of digging through job
            # folders for a PermissionError with no stack. Keep the trace.
            (store.dir(run_id) / "engine.log").write_text(
                repr(e) + chr(10) + chr(10) + traceback.format_exc(),
                encoding="utf-8")


def recover(store: Store) -> int:
    """A job marked running by a server that is no longer alive cannot be
    polled back to life: its handle belongs to a dead process.

    All three stages, not just the first. The projection and the decision
    each keep their own status field, and an orphan in either one used to
    stay "running" for ever -- harmless while the page read the run once, a
    hang now that it waits for the whole pipeline before showing a result.
    """
    fixed = 0
    now = time.time()
    for d in sorted(store.root.glob("r_*")):
        s = store.read(d.name)
        if not s or s.get("boot_id") == BOOT_ID:
            continue

        if s.get("status") == "running":
            store.patch(d.name, status="failed", finished_at=now,
                        error={"code": ports.ENGINE_INTERNAL,
                               "reason": {"code": "run.server_restarted", "params": {}}})
            store.log(d.name, "failed", detail="server restarted while the run was in flight")
            fixed += 1

        # A stage that had been claimed but never finished. "queued" is left
        # alone deliberately: nothing was spawned for it, so the worker can
        # still pick it up on this boot.
        for field, started, finished, event in (
            ("projection_status", "projection_started_at", "projection_finished_at", "projection_requeued"),
            ("decision_status", "decision_started_at", "decision_finished_at", "decision_requeued"),
        ):
            if s.get(field) in ("running", "claimed"):
                # Re-queued, not failed. Both stages are spawned subprocesses
                # that a dead server does not take with it, and both adapters
                # poll by reading files rather than a process handle -- so the
                # engine either already wrote its answer or is still writing
                # it, and `start()` attaches to it instead of spawning a second
                # one (app/adapters/resume.py).
                #
                # Declaring it unavailable here threw that away: seen once, a
                # projection marked dead 46s in went on to finish all 15
                # portfolios, and the page reported no numbers while
                # result.json sat on disk beside it.
                store.patch(d.name, **{field: "queued"},
                            **({} if s.get(started) else {started: now}))
                store.log(d.name, event, detail="server restarted while the stage was "
                                                "in flight; re-queued to pick it back up")
                fixed += 1
    return fixed


async def projection_worker(store: "Store", projector: ports.Projector) -> None:
    """The second stage: project every portfolio of a finished run.

    Separate from `worker` and from a run's own `status` on purpose. The
    optimiser's artifacts are already written and the page already renders by
    the time this starts, so a projection that is slow, refused or broken
    costs a reader nothing -- it fills in, or it explains why it did not.
    """
    loop = asyncio.get_running_loop()

    async def to_thread(fn, *a):
        return await loop.run_in_executor(None, fn, *a)

    while True:
        try:
            kind, run_id = await _next_projection_work(store)
        except asyncio.CancelledError:
            return

        # A standalone projection owns its whole job, so its outcome is its
        # `status`. A run's projection is a stage of something already
        # finished, so it lands in `projection_status` and cannot disturb it.
        key = "status" if kind == "standalone" else "projection_status"

        def fail(code: str, reason: dict) -> None:
            store.patch(run_id, **{key: "unavailable" if kind == "run" else "failed"},
                        **({"error": {"code": code, "reason": reason}} if kind == "standalone"
                           else {"projection_error": {"code": code, "reason": reason}}))

        caps = projector.capabilities()
        if not caps.healthy:
            fail(ports.ENGINE_UNAVAILABLE, asdict(caps.health_reasons[0]))
            continue

        d = store.dir(run_id)
        try:
            persona = json.loads((d / "input" / "persona.json").read_text(encoding="utf-8"))
            if kind == "standalone":
                portfolios = json.loads(
                    (d / "input" / "portfolios.json").read_text(encoding="utf-8"))
            else:
                portfolios = _portfolios_to_project(d)
        # Broad for the same reason as the decision worker: a surprise here
        # kills this task and with it the projection stage for every later
        # run, silently. One bad run must cost that run only.
        except Exception as e:                                   # noqa: BLE001
            fail("inputs_missing", {"code": "projection.no_inputs",
                                    "params": {"detail": f"{type(e).__name__}: {e}"[:200]}})
            continue

        if not portfolios:
            fail("nothing_to_project", {"code": "projection.no_portfolios", "params": {}})
            continue

        st = store.read(run_id) or {}
        paths = int(st.get("paths") or config.PROJECTION_PATHS)
        seed = int(st.get("seed") or config.PROJECTION_SEED)
        # "auto" is a legal last age from V15 on: the shared horizon rule.
        last_age = config.as_last_age(st.get("last_age"))

        t0 = time.time()
        store.patch(run_id, **{key: "running"}, projection_started_at=t0)
        store.log(run_id, "projection_started", engine=caps.name,
                  portfolios=len(portfolios), paths=config.PROJECTION_PATHS)
        req = ports.ProjectionRequest(
            run_id=run_id, persona=persona, portfolios=portfolios,
            paths=paths, seed=seed, last_age=last_age,
            spending_mode=(st or {}).get("spending_mode") or "withdrawal_rate")
        try:
            handle = await to_thread(projector.start, req, d)
            last = -1
            tick = Ticker()
            while True:
                await asyncio.sleep(2.0)
                if time.time() - t0 > caps.max_seconds:
                    await to_thread(projector.cancel, handle)
                    raise TimeoutError("projection exceeded its budget")
                if store.cancel_requested(run_id):
                    await to_thread(projector.cancel, handle)
                    store.patch(run_id, **{key: "cancelled"},
                                projection_finished_at=time.time())
                    store.log(run_id, "projection_cancelled", stage="projection")
                    break

                p = await to_thread(projector.poll, handle)
                moved = p.done != last
                if moved:
                    last = p.done
                    store.patch(run_id, projection_done=p.done, projection_total=p.total,
                                **({"done": p.done, "total": p.total}
                                   if kind == "standalone" else {}))
                # Into the RUN's log, not just the engine's own progress
                # file. Without this the pipeline log jumps straight from
                # "projection_started" to "projection_complete" with
                # twenty minutes of silence between them, and a reader
                # cannot tell a slow stage from a hung one.
                # The ETA is only meaningful once a full wave of workers
                # has reported. Before that the first finisher implies a
                # rate for all of them and the estimate swings wildly --
                # "~95 min left" followed by "~10 min" a second later,
                # which is worse than no number at all.
                el = time.time() - t0
                eta = None
                if p.done >= config.PROJECTION_WORKERS and p.done < p.total:
                    per = el / p.done
                    waves = -(-(p.total - p.done) // config.PROJECTION_WORKERS)
                    eta = round(per * config.PROJECTION_WORKERS * waves, 1)
                # The count is the news here, so it is what the ticker
                # watches -- a wave that takes thirty seconds still reports
                # on the timer, and says which portfolio it is on.
                note = _note_for(p, p.stage or "projecting")
                where = f"{p.done} of {p.total} portfolios projected"
                event = tick.due(f"projection:{p.done}/{p.total}", note)
                if moved or event:
                    store.log(run_id,
                              "projection_progress" if moved else "heartbeat",
                              stage="projection", done=p.done, total=p.total,
                              elapsed_s=round(el, 1), eta_s=eta,
                              detail=where, note=note)
                if p.state in ("done", "failed", "cancelled"):
                    break
            if p.state != "done":
                raise RuntimeError(f"projection {p.state}")
            pset = await to_thread(projector.collect, handle)
            store.write_projection(run_id, pset)
            store.patch(run_id, **{key: pset.status},
                        projection_finished_at=time.time(),
                        projection_seconds=round(time.time() - t0, 1),
                        **({"stage": "complete", "finished_at": time.time(),
                            "elapsed_s": round(time.time() - t0, 1),
                            "artifacts": ["projection.json"]}
                           if kind == "standalone" else {}))
            store.log(run_id, "projection_complete", status=pset.status,
                      paths=pset.paths, comparison_key=pset.comparison_key,
                      seconds=round(time.time() - t0, 1))
        except asyncio.CancelledError:
            # Shutdown, not failure. Same reasoning as the decision worker:
            # left "running", recover() re-queues it and the adapter adopts
            # the engine's own result rather than redoing the minutes.
            raise
        except BaseException as e:                              # noqa: BLE001
            # A failed projection must never disturb the run it belongs to.
            fail("projection_failed", {"code": "projection.failed",
                                       "params": {"detail": str(e)[:200]}})
            store.patch(run_id, projection_finished_at=time.time())
            store.log(run_id, "projection_failed", detail=str(e)[:200])


def _portfolios_to_project(d: Path) -> dict[str, dict]:
    """{candidate id: CI-shaped portfolio} for one finished run.

    The current investment is included under the id the artifacts give it, so
    it is measured exactly as the proposals are rather than by a separate
    route. The documents are the ones the optimiser already wrote; nothing is
    rebuilt.
    """
    out: dict[str, dict] = {}
    ci = d / "input" / "ci.json"
    if ci.exists():
        out["CI00"] = json.loads(ci.read_text(encoding="utf-8"))

    # WEB-18. Only the current portfolio and the optimiser's own candidates
    # were projected, so the advisor's proposal -- the one the problem
    # statement is actually about -- had no retirement figures at all and the
    # side-by-side section on the results page never appeared.
    #
    # The proposal as typed is projected, not the post-transition record: the
    # priced version lives inside the decision stage, which has not run yet
    # when this does. It is labelled PI00 so the page can tell it apart.
    props = d / "input" / "proposals.json"
    if props.exists():
        try:
            entries = json.loads(props.read_text(encoding="utf-8"))
        except ValueError:
            entries = []
        for i, entry in enumerate(entries):
            rec = entry.get("record") if isinstance(entry, dict) and "record" in entry else entry
            if isinstance(rec, dict) and rec.get("accounts"):
                out[f"PI{i:02d}"] = rec

    opt = d / "engine" / "work" / "opt"
    index = opt / "candidates.csv"
    cands = d / "artifacts" / "candidates.json"
    if not (index.exists() and cands.exists()):
        return out

    by_label = {}
    with index.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            if row.get("label") and str(row.get("file") or "").endswith(".json"):
                by_label[row["label"]] = row["file"]

    for c in json.loads(cands.read_text(encoding="utf-8")):
        name = by_label.get(c.get("label"))
        if not name:
            continue
        f = opt / name
        if f.exists():
            try:
                out[c["id"]] = json.loads(f.read_text(encoding="utf-8"))
            except ValueError:
                continue
    return out


async def _next_projection_work(store: "Store") -> tuple[str, str]:
    """The next thing to project, from either queue.

    Standalone requests go first: somebody asked for one directly and is
    waiting on it, where a run's projection is a background upgrade to a page
    that already renders.
    """
    while True:
        q = store.queued_projections()
        if q:
            store.patch(q[0], status="claimed")
            return "standalone", q[0]
        r = store.projectable()
        if r:
            store.patch(r[0], projection_status="queued")
            return "run", r[0]
        store._wake.clear()
        try:
            await asyncio.wait_for(store._wake.wait(), timeout=3.0)
        except asyncio.TimeoutError:
            pass


def _agree(sets: list[tuple[int, DecisionSet]]) -> DecisionSet:
    """Three seeds, one verdict: move only if every seed picked the same winner.

    The engine answers on one set of simulated markets, and on one seed a
    winner can be the seed's rather than the client's. In the run the engine
    team reviewed, every candidate sat at 46-48% success with a standard error
    near 5 points and the page still said "Switch". Re-drawing the market and
    asking again is the cheapest check there is on that.

    The rule, deliberately asymmetric: agreement on a move is required;
    agreement on keeping is not. Keeping is the default, so a seed that says
    keep is already consistent with keeping. A move has to be earned, and
    three answers that differ have not earned it.

    Disagreement is NOT averaged. Averaging three verdicts would invent a
    fourth answer that no seed gave. It is reported as what it is, the verdict
    falls back to keep, and every seed's own result is carried so a reader can
    see the spread rather than take this function's word for it.

    The first seed's set is the one returned -- its scorecard, provenance and
    engine version are the body of the answer; only the verdict and the
    confidence are decided here.
    """
    if not sets:
        return DecisionSet(status="unavailable",
                           reasons=[Reason("decision.no_seeds", {})])
    base_seed, base = sets[0]
    if len(sets) == 1 or base.decision is None:
        return base

    per_seed = [{"seed": sd, "verdict": (st.decision.verdict if st.decision else None),
                 "winner": (st.decision.winner_label if st.decision else None)}
                for sd, st in sets]
    winners = {x["winner"] for x in per_seed}
    verdicts = {x["verdict"] for x in per_seed}
    unanimous = len(winners) == 1 and len(verdicts) == 1

    prov = dict(base.provenance or {})
    prov["seeds"] = per_seed
    # The output contract reads the seed facts off `provenance`; ours have
    # always been on `settings`. Both now say the same thing, because a
    # reader following the contract should not find a three-seed run
    # described as one.
    prov["seeds_run"] = len(sets)
    prov["seeds_agree"] = unanimous
    prov["seed_rule"] = ("a move is recommended only when every seed picks the "
                         "same winner; otherwise the current portfolio is kept")

    reasons = list(base.reasons)
    if unanimous:
        decision = replace(base.decision,
                           confidence="HIGH" if base.decision.confidence != "LOW" else "LOW",
                           modes_agreeing=f"{len(sets)} of {len(sets)} seeds agree")
    else:
        # Named in full: which seed wanted what. A reader who is told only
        # "the seeds disagreed" cannot judge how close it was.
        spread = "; ".join(f"seed {x['seed']}: {x['verdict']} {x['winner']}"
                           for x in per_seed)
        reasons.append(Reason("decision.seeds_disagree",
                              {"seeds": len(sets), "detail": spread}))
        # Falling back to keep means the CURRENT portfolio wins. Carrying a
        # proposal's name beside verdict "keep" would name one thing and
        # recommend another, which is the fault item B of the engine review
        # is about; it is not reintroduced here.
        current = next((r.label for r in base.scorecard
                        if r.outcome == "current" or r.label.startswith("Current")),
                       "Current (CI)")
        decision = replace(
            base.decision,
            verdict="keep",
            winner_id="CI00",
            winner_label=current,
            confidence="LOW",
            modes_agreeing=f"seeds disagree ({len(winners)} different winners)",
            reason=("the seeds did not agree, so the current portfolio is kept: "
                    + spread + ". A move is recommended only when every seed "
                    "picks the same winner."),
        )
    # The settings come from the first seed's own run, which by construction
    # describes ONE seed. The combined answer was built from all of them, and
    # the proposal's assumptions block states this to the client -- left
    # alone it told the reader a three-seed verdict had been "run 1 time
    # independently", which understates the only check we have on the seed.
    settings = dict(base.settings or {})
    n = len(sets)
    settings["seeds_run"] = n
    settings["seeds"] = {
        "basis": ("a single simulation seed" if n <= 1
                  else f"{n} independent simulation seeds"),
    }
    return replace(base, decision=decision, provenance=prov, reasons=reasons,
                   settings=settings,
                   seconds=round(sum(st.seconds or 0 for _, st in sets), 1))


async def decision_worker(store: "Store", decider: ports.Decider) -> None:
    """The last stage: one recommendation from the shortlist.

    Runs after the projection stage of the same run, and never at the same
    time as it: both engines want eight worker processes, and the machine
    this demos on has eight cores.
    """
    loop = asyncio.get_running_loop()

    async def to_thread(fn, *a):
        return await loop.run_in_executor(None, fn, *a)

    while True:
        try:
            run_id = await _next_decision(store)
        except asyncio.CancelledError:
            return

        caps = decider.capabilities()
        if not caps.healthy:
            store.patch(run_id, decision_status="unavailable",
                        decision_error={"code": ports.ENGINE_UNAVAILABLE,
                                        "reason": asdict(caps.health_reasons[0])})
            continue

        d = store.dir(run_id)
        try:
            persona = json.loads((d / "input" / "persona.json").read_text(encoding="utf-8"))
            ci = json.loads((d / "input" / "ci.json").read_text(encoding="utf-8"))
            proposals = _proposals_for_decision(d)
        # Deliberately broad. This used to catch OSError and ValueError only,
        # and `_proposals_for_decision` reaches into the shortlist arithmetic,
        # where an OverflowError on a candidate with an infinite advantage
        # escaped -- killing this task outright. A worker task that dies takes
        # the decision stage down for every later run on the server, with no
        # log line and no failed status: two runs sat at "queued" for ever.
        # One unreadable run must cost that run, and nothing else.
        except Exception as e:                                   # noqa: BLE001
            store.patch(run_id, decision_status="unavailable",
                        decision_error={"code": "inputs_missing",
                                        "reason": {"code": "decision.no_inputs",
                                                   "params": {"detail":
                                                              f"{type(e).__name__}: {e}"[:200]}}})
            store.log(run_id, "decision_failed", stage="decision",
                      detail=f"{type(e).__name__}: {e}"[:200])
            continue

        if len(proposals) < 1:
            store.patch(run_id, decision_status="unavailable",
                        decision_error={"code": "nothing_to_compare",
                                        "reason": {"code": "decision.no_proposals",
                                                   "params": {}}})
            continue

        # Anything the weights form could not carry (holdings with no ticker:
        # annuities, some cash, private assets). Said out loud rather than
        # dropped -- the proposal the engine priced is not quite the one the
        # advisor typed.
        for prop in proposals:
            unplaced = prop.pop("_unplaced", 0.0)
            if unplaced > 0:
                store.log(run_id, "decision_warning", stage="decision",
                          label=prop.get("label"), code="weights.untickered_excluded",
                          excluded_value=round(unplaced, 2))

        t0 = time.time()
        store.patch(run_id, decision_status="running", decision_started_at=t0)
        store.log(run_id, "decision_started", engine=caps.name,
                  proposals=len(proposals), paths=config.COMPARISON_PATHS,
                  labels=[p.get("label") for p in proposals])
        seeds = list(config.COMPARISON_SEEDS) or [config.COMPARISON_SEED]
        try:
            # One comparison per seed, in turn. In turn and not at once: each
            # one asks for eight worker processes, and three of those on an
            # eight-core machine would make all three slower than running them
            # one after another.
            sets: list[tuple[int, "DecisionSet"]] = []
            cancelled = False
            for n, seed in enumerate(seeds, 1):
                req = ports.DecisionRequest(
                    run_id=run_id, persona=persona, ci=ci, proposals=proposals,
                    paths=config.COMPARISON_PATHS, seed=seed,
                    last_age=config.COMPARISON_LAST_AGE, mode=config.COMPARISON_MODE,
                    spending_mode=(store.read(run_id) or {}).get("spending_mode")
                    or "withdrawal_rate")
                handle = await to_thread(decider.start, req, d)
                tick = Ticker()
                while True:
                    await asyncio.sleep(3.0)
                    if time.time() - t0 > caps.max_seconds * len(seeds):
                        await to_thread(decider.cancel, handle)
                        raise TimeoutError("the decision exceeded its budget")
                    if store.cancel_requested(run_id):
                        await to_thread(decider.cancel, handle)
                        store.patch(run_id, decision_status="cancelled",
                                    decision_finished_at=time.time())
                        store.log(run_id, "decision_cancelled", stage="decision")
                        cancelled = True
                        break

                    p = await to_thread(decider.poll, handle)
                    # "seed 1 of 1" is noise, and worse than noise under the
                    # e2e decider: that one runs its three arms INSIDE a
                    # single call, so a reader seeing "seed 1 of 1" next to
                    # "stage_b:v15s3" could reasonably conclude two of the
                    # three arms had been skipped. Say it only when this loop
                    # really is iterating.
                    stage = (f"seed {n} of {len(seeds)} · {p.stage}"
                             if p.stage and len(seeds) > 1 else p.stage)
                    note = _note_for(p, p.stage)
                    event = tick.due(stage or "", note)
                    if event:
                        store.log(run_id,
                                  "decision_progress" if event == "stage" else "heartbeat",
                                  stage="decision", detail=stage, note=note,
                                  elapsed_s=round(time.time() - t0, 1))
                    store.patch(run_id, decision_stage=stage, decision_note=note)
                    if p.state in ("done", "failed", "cancelled"):
                        break
                if cancelled:
                    break
                if p.state != "done":
                    raise RuntimeError(f"decision {p.state} on seed {seed}")
                one = await to_thread(decider.collect, handle)
                sets.append((seed, one))
                store.log(run_id, "decision_seed_done", seed=seed,
                          verdict=(one.decision.verdict if one.decision else None),
                          winner=(one.decision.winner_label if one.decision else None),
                          elapsed_s=round(time.time() - t0, 1))
            if cancelled:
                raise RuntimeError("decision cancelled")

            dset = _agree(sets)
            store.write_decision(run_id, dset)
            store.patch(run_id, decision_status=dset.status,
                        decision_finished_at=time.time(),
                        decision_seconds=round(time.time() - t0, 1))
            # The spreadsheet of every decision, appended here because this is
            # the one place a complete answer exists. Best-effort by design:
            # append_decision() swallows its own failures and returns False,
            # so a locked workbook costs a row and never the run.
            if excel.append_decision(run_id, dset, store.read(run_id)):
                store.log(run_id, "results_xlsx", path=str(config.RESULTS_XLSX))

            dec = dset.decision
            store.log(run_id, "decision_complete", status=dset.status,
                      verdict=(dec.verdict if dec else None),
                      winner=(dec.winner_label if dec else None),
                      confidence=(dec.confidence if dec else None),
                      seconds=round(time.time() - t0, 1))
        except asyncio.CancelledError:
            # The server is going down, not the stage. Leaving it "running"
            # is what lets recover() re-queue it on the next boot, and the
            # adapter then adopts the engine's own result instead of spending
            # the minutes again (app/adapters/resume.py).
            #
            # This used to fall into the handler below, which wrote
            # "unavailable" with an empty detail -- CancelledError stringifies
            # to "" -- and a finished comparison.json was thrown away with a
            # complete engine result.json sitting beside it on disk. Seen on
            # r_057e717fffcdc961: the engine had produced its verdict at 393s
            # and the restart turned it into a permanent failure.
            raise
        except BaseException as e:                              # noqa: BLE001
            store.patch(run_id, decision_status="unavailable",
                        decision_finished_at=time.time(),
                        decision_error={"code": "decision_failed",
                                        "reason": {"code": "decision.failed",
                                                   "params": {"detail": str(e)[:200]}}})
            store.log(run_id, "decision_failed", detail=str(e)[:200])


async def _next_decision(store: "Store") -> str:
    while True:
        q = store.decidable()
        if q:
            store.patch(q[0], decision_status="queued")
            return q[0]
        store._wake.clear()
        try:
            await asyncio.wait_for(store._wake.wait(), timeout=4.0)
        except asyncio.TimeoutError:
            pass


def _advisor_weights(record: dict) -> tuple[dict[str, float] | None, float]:
    """A proposal as {ticker: share of total}, plus the value we could not place.

    WEB-17. Sent as a `record`, the comparison engine takes the day-0 cost to
    be max(0, current value - proposal value), because a record is expected to
    be already net of costs. Ours is the advisor's typed holdings, so the cost
    came out $0 and a switch looked free.

    Sent as `weights`, the engine prices it through the transition engine and
    returns the real bill -- tax, spreads, charges -- and the post-transition
    record. The form is ticker-only, so anything without a ticker (an annuity,
    some cash, private assets) cannot be expressed; its value is returned so
    the caller can say so rather than drop it quietly.
    """
    by_ticker: dict[str, float] = {}
    placed = unplaced = 0.0
    for a in record.get("accounts") or []:
        for h in a.get("holdings") or []:
            value = float(h.get("market_value") or 0.0)
            ticker = (h.get("product_ref") or {}).get("ticker")
            if ticker and value > 0:
                by_ticker[ticker] = by_ticker.get(ticker, 0.0) + value
                placed += value
            else:
                unplaced += value
    if placed <= 0:
        return None, unplaced
    return {t: round(v / placed, 6) for t, v in by_ticker.items()}, unplaced


def _proposals_for_decision(d: Path) -> list[dict]:
    """The shortlist, in the decision engine's own proposal vocabulary.

    The advisor's proposal goes first, because the question the problem
    statement asks is whether THEIRS is any good; the optimiser's shortlist
    follows. When no advisor proposal was uploaded the engine's own
    illustrative model stands in, labelled as such -- so the three-way
    comparison always exists, and nobody is left guessing what "no advisor
    column" meant.
    """
    from .adapters.comparison import shortlist, ADVISOR_LABEL

    out: list[dict] = []

    advisor = d / "input" / "proposals.json"
    if advisor.exists():
        try:
            records = json.loads(advisor.read_text(encoding="utf-8"))
        except ValueError:
            records = []
        for i, entry in enumerate(records):
            # WEB-16 put the label outside the record; older runs have it in.
            rec = entry.get("record") if isinstance(entry, dict) and "record" in entry else entry
            label = (entry.get("label") if isinstance(entry, dict) else None) or ADVISOR_LABEL
            if i:
                label = f"{label} ({i + 1})"          # WEB-19: keep them apart
            weights, unplaced = _advisor_weights(rec or {})
            if weights:
                # `kind` is echoed back by the engine's candidate builder, so
                # the investor proposal can tell the advisor's portfolio from
                # the optimiser's without guessing at send order.
                out.append({"label": label, "kind": "advisor",
                            "weights": weights, "_unplaced": unplaced})
            else:
                # Nothing with a ticker: the weights form cannot carry it, so
                # fall back to the record and let the cost be what it is.
                out.append({"label": label, "kind": "advisor", "record": rec})
    if not out:
        # WEB-20. This asked the engine to invent an illustrative mix from
        # the client's age and loss limit, and it came back scored under the
        # advisor's own label -- an advisor who skipped the step saw a
        # proposal they never made, presented as theirs. If they proposed
        # nothing, nothing is proposed.
        pass

    cands_file = d / "artifacts" / "candidates.json"
    opt = d / "engine" / "work" / "opt"
    index = opt / "candidates.csv"
    if not (cands_file.exists() and index.exists()):
        return out

    by_label: dict[str, str] = {}
    with index.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            if row.get("label") and str(row.get("file") or "").endswith(".json"):
                by_label[row["label"]] = row["file"]

    # The lot-level priced plan exists only for the portfolio the optimiser
    # chose; for the rest the engine derives the cost from the records, which
    # it documents as the back-test's B-compare rule.
    plan = None
    res = d / "engine" / "result.json"
    if res.exists():
        try:
            row = json.loads(res.read_text(encoding="utf-8"))
            plan, chosen = row.get("best_plan"), (row.get("choice") or {}).get("best")
        except ValueError:
            plan, chosen = None, None
    else:
        chosen = None

    cands = json.loads(cands_file.read_text(encoding="utf-8"))
    for c in shortlist(cands, config.COMPARISON_SHORTLIST):
        name = by_label.get(c.get("label"))
        if not name:
            continue
        f = opt / name
        if not f.exists():
            continue
        try:
            record = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            continue
        p = {"label": c.get("label") or name, "kind": "optimiser", "record": record}
        if plan and c.get("label") == chosen:
            p["plan"] = plan
        out.append(p)
    return out

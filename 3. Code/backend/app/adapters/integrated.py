"""The real slow lane: the integrated engine (optimiser + transition engine).

One client takes 3 to 20 minutes and about 2 GB, and needs Python 3.13 with
numpy 2.3.4, cvxpy and highspy -- none of which this process has or should
have. So the engine runs as a SUBPROCESS under its own interpreter and this
file only writes its inputs, watches its progress file and reads its answer.

That is the whole adapter: nothing engine-shaped crosses `ports.py`. The HTTP
contract, the job store, cancellation, artifacts and the frontend are the same
as they were under the mock.

Two things this engine does that the mock could not:

  * it REPORTS PROGRESS. `engines/run_integrated.py` wraps the engine's own
    methods and appends a line per stage boundary, so `supports_progress` is
    True and the overlay shows what is actually happening -- each strategy by
    name -- instead of a clock.
  * its numbers are different. There is no simulation anywhere in this
    pipeline, so `p_success` has no source and stays None. What it does give is
    the exact Day-0 cost from the transition engine and an ADVANTAGE over
    keeping the current portfolio at 5, 10 and 20 years, plus the break-even
    year. Those go in `metrics`, which exists for exactly this.
"""

from __future__ import annotations

import csv
import json
import re
import os
import signal
import subprocess
import time
from pathlib import Path

from .. import config, ports
from ..ports import (
    Candidate, Capabilities, CostLine, Handle, Holding, Plan, Portfolio, Progress,
    Quantity, Reason, Request, Result, Trade,
)

# Shares of wall clock, measured over 100 clients in the engine's own
# `reports/CORES_NEEDED.md`. Used only to label an estimate when the engine's
# progress file has not been written to yet.
STAGES = (
    # market_data first: the runner loads it once before the client's own work
    # begins, so this is the order the stages actually occur in. Listing intake
    # first made `done` count 1 then 0, which reads as the run going backwards.
    ("market_data", 0.06),
    ("intake", 0.01),
    ("strategies", 0.59),
    ("blend", 0.04),
    ("write_pis", 0.09),
    ("pricing", 0.19),
    ("scoring", 0.02),
)
_ORDER = {name: i for i, (name, _) in enumerate(STAGES)}

# The engine's strategy names are its own vocabulary and must not reach the UI.
FAMILY = {
    "ci_retain": "retain",
    "a1_cvar_options": "risk_target",
    "a3_hrp": "diversify",
    "a3_erc": "diversify",
    "a4_tips_floor": "goal_driven",
    "a5_glide_path": "glide",
    "a6_goals_dp": "goal_driven",
    "benchmark_60_40": "benchmark",
    "benchmark_equal_weight": "benchmark",
    "benchmark_target_date": "benchmark",
    "staged_transition": "staged",
    "staged_half_split": "staged",
    "blend_to_risk": "risk_target",
    # The feedback round's part-way books: the same destination, a smaller step.
    "feedback_shrink": "staged",
    # WEB-41. V11 added four strategies. Unlisted they all became "other", and
    # the decision shortlist keeps one per family -- so four different ideas
    # competed for a single slot. All three were skipped in the 29 Nov run.
    "a7_risk_matched": "risk_target",   # caps at the CI's own CVaR
    "a8_fee_swap": "cost",              # same exposure, cheaper funds
    "a9_location": "cost",              # same holdings, better account placement
    "a10_inplan": "in_plan",            # confined to the workplace plan menu
}
KEEP_LABEL = "CI (keep)"
# "Blend 84% of Balanced" / "Shrink 60% of Growth" -- a move of part of the money.
PART_WAY = re.compile(r"^(Blend|Shrink)\s+\d+%\s+of\s+", re.I)


def _q(value, *, caveat: str | None = None, tier: int = 3) -> Quantity:
    """A money Quantity, or an honest unknown. Never zero for 'don't know'."""
    if value is None:
        return Quantity.unknown(caveat or "metric.not_computed")
    return Quantity(f"{float(value):.2f}", basis="usd_nominal", tier=tier, caveat=caveat)


def _process_alive(pid) -> bool:
    """WEB-35. poll() looked only at files, so an engine that had already
    exited without writing a result stayed "running" until its budget ran out
    -- 3600 s for the optimiser and the projection, 5400 s for the decision.
    A dead process is a failed stage, and the page should say so in seconds.
    """
    if not pid:
        return True                      # nothing to check: assume alive
    try:
        out = subprocess.run(["tasklist", "/FI", f"PID eq {int(pid)}", "/NH"],
                             capture_output=True, text=True, timeout=5)
        return str(pid) in (out.stdout or "")
    except Exception:                                       # noqa: BLE001
        return True                      # cannot tell: do not kill the run

class IntegratedOptimiser:
    def capabilities(self) -> Capabilities:
        reasons: list[Reason] = []
        root, py = config.SLOW_ENGINE_ROOT, Path(config.SLOW_ENGINE_PYTHON)
        if not (root / "pipeline" / "integrated.py").exists():
            reasons.append(Reason("engine.root_missing", {"path": str(root)}))
        if not py.exists():
            reasons.append(Reason("engine.python_missing", {"path": str(py)}))
        if not config.SLOW_DATA_ROOT.exists():
            reasons.append(Reason("engine.data_missing", {"path": str(config.SLOW_DATA_ROOT)}))
        if not config.SLOW_RUNNER.exists():
            reasons.append(Reason("engine.runner_missing", {"path": str(config.SLOW_RUNNER)}))
        return Capabilities(
            name="integrated",
            # Bumped whenever the mapping below changes: the run id hashes this,
            # so a stale cached run is never served to a newer reader.
            # 1.1.0 -- candidates carry `allocation`, read from the portfolio
            # documents the engine writes; sleeves come from exposure_class.
            # 1.3.0 -- the engine's input policy is applied at intake, so the
            # same submitted payload now analyses a different portfolio for a
            # client holding spot gold or crypto. Serving the cached answer
            # would hand back a run built on money that is no longer in scope.
            version="1.3.0",
            healthy=not reasons,
            supports_progress=True,     # the runner writes real stage boundaries
            supports_cancel=True,
            typical_seconds=config.SLOW_TYPICAL_SECONDS,
            max_seconds=config.SLOW_MAX_SECONDS,
            stage_model=STAGES,
            health_reasons=reasons,
        )

    # ---- lifecycle --------------------------------------------------------

    def start(self, req: Request, workdir: Path) -> Handle:
        caps = self.capabilities()
        if not caps.healthy:
            raise ports.EngineError(ports.ENGINE_UNAVAILABLE, caps.health_reasons[0])

        inp = workdir / "input"
        inp.mkdir(parents=True, exist_ok=True)
        (inp / "persona.json").write_text(json.dumps(req.persona), encoding="utf-8")
        (inp / "ci.json").write_text(json.dumps(req.ci), encoding="utf-8")
        (inp / "options.json").write_text(json.dumps({
            "client_id": req.run_id[:12],
            "tax_model": config.SLOW_TAX_MODEL,
            "feedback": config.SLOW_FEEDBACK,
            # Engine config overrides, as JSON in SLOW_ENGINE_CONFIG. The
            # runner already forwards this to Engine(config=...); the adapter
            # simply never filled it in. It exists so the engine can be tuned
            # from our side instead of by editing another team's tree.
            "config": config.SLOW_ENGINE_CONFIG or None,
            # 'quick' can disagree with 'full' on the verdict itself, so it is
            # never offered as a recommendation -- only as a smoke test.
            "strategies": ["benchmark_60_40"] if req.mode == "quick" else None,
        }), encoding="utf-8")

        env = {**os.environ,
               "INTEGRATED_ENGINE_ROOT": str(config.SLOW_ENGINE_ROOT),
               "OPTENGINE_DATA_ROOT": str(config.SLOW_DATA_ROOT),
               "PYTHONUNBUFFERED": "1",
               # The synthetic annuity and longevity package. Silent when
               # absent, so it is passed here rather than hoped for.
               **config.engine_env()}
        # Its own process group, so cancelling kills the engine AND the
        # transition engine's own child rather than orphaning them.
        flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        proc = subprocess.Popen(
            [config.SLOW_ENGINE_PYTHON, str(config.SLOW_RUNNER), str(workdir)],
            cwd=str(config.SLOW_ENGINE_ROOT), env=env,
            stdout=(workdir / "engine.log").open("wb"),
            stderr=subprocess.STDOUT,
            creationflags=flags,
        )
        return Handle(adapter="integrated", run_id=req.run_id, workdir=str(workdir),
                      state={"pid": proc.pid, "t0": time.time()})

    def poll(self, handle: Handle) -> Progress:
        w = Path(handle.workdir)
        if (w / "cancelled").exists():
            return Progress("cancelled", "cancelled", 0, len(STAGES), False)

        lines = _tail(w / "progress.jsonl")
        last = lines[-1] if lines else None

        if (w / "result.json").exists():
            return Progress("done", "complete", len(STAGES), len(STAGES), False)
        if (w / "error.json").exists() or (last and last.get("stage") == "failed"):
            return Progress("failed", "failed", 0, len(STAGES), False)

        if last is None:
            # Started but nothing written yet: importing numpy/cvxpy and opening
            # the data bundle takes a few seconds before the first stage.
            return Progress("running", "intake", 0, len(STAGES), True)

        stage, done = _coarse(last)
        # `stage` carries the strategy's own neutral name so the log feed has
        # something to say on every one of the thirteen, not just the group.
        # WEB-35. The files say nothing yet -- but if the process is gone,
        # nothing will ever write them.
        if not _process_alive(handle.state.get("pid")):
            return Progress("failed", "engine exited without a result", 0,
                            int(handle.state.get("total") or 1), False)

        return Progress("running", stage, done, len(STAGES), False)

    def cancel(self, handle: Handle) -> None:
        (Path(handle.workdir) / "cancelled").touch()
        pid = handle.state.get("pid")
        if not pid:
            return
        if os.name == "nt":
            # /T: the engine spawns the transition engine as its own child.
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                           capture_output=True, check=False)
        else:
            try:
                os.killpg(os.getpgid(pid), signal.SIGTERM)
            except (ProcessLookupError, PermissionError):
                pass

    # ---- the translation --------------------------------------------------

    def collect(self, handle: Handle) -> Result:
        w = Path(handle.workdir)
        err = w / "error.json"
        if err.exists() and not (w / "result.json").exists():
            e = json.loads(err.read_text(encoding="utf-8"))
            raise ports.EngineError(
                ports.ENGINE_INTERNAL,
                Reason("engine.failed", {"code": e.get("code", "?")}),
            )
        row = json.loads((w / "result.json").read_text(encoding="utf-8"))
        return _to_result(row, w)


def _tail(path: Path) -> list[dict]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return []
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except ValueError:
            # A line the writer had not finished when we read it. The next
            # poll will see it whole.
            continue
    return out


def _coarse(line: dict) -> tuple[str, int]:
    """One progress line -> (stage shown, stages finished)."""
    raw = str(line.get("stage") or "")
    base = raw.split(".")[0]
    if base == "strategy":
        name = str(line.get("name") or "")
        return (f"strategy:{name}" if name else "strategies"), _ORDER["strategies"]
    if base in ("start", "intake"):
        return "intake", _ORDER["intake"]
    if base == "market_data":
        return "market_data", _ORDER["market_data"]
    if base in ("validate", "write_pis"):
        return "write_pis", _ORDER["write_pis"]
    if base == "pricing":
        return "pricing", _ORDER["pricing"]
    if base == "scoring":
        return "scoring", _ORDER["scoring"]
    return base or "working", 0


# Product type -> sleeve. The same table the frontend uses, because the
# current portfolio is derived there and the engine's portfolios here, and the
# two are drawn on one axis: a different mapping would make them incomparable.
SLEEVE_OF = {
    "stock": "Equity", "etf": "Equity", "mutual_fund": "Equity",
    "individual_treasury": "Bonds",
    "money_market_fund": "Cash", "bank_deposit": "Cash", "cd": "Cash",
    "fixed_annuity": "Annuity", "variable_annuity": "Annuity",
    "income_annuity": "Annuity", "indexed_annuity": "Annuity",
    "crypto_spot": "Alternatives", "gold_spot": "Alternatives",
}


# What a holding is actually exposed to. Preferred over product_type, which
# cannot tell a Treasury fund from an equity fund -- both are `mutual_fund`.
# Using it, the engine's own portfolios read 97% equity when most of the money
# is in bond and TIPS funds.
SLEEVE_OF_EXPOSURE = {
    "individual_stock": "Equity", "us_large_cap": "Equity",
    "us_growth_nasdaq": "Equity", "us_total_mid_small": "Equity",
    "international_equity": "Equity", "real_estate_listed": "Equity",
    "bonds_nominal": "Bonds", "tips": "Bonds",
    "cash_and_t_bills": "Cash", "bank_deposit_cd": "Cash",
    "gold_and_commodities": "Alternatives", "crypto": "Alternatives",
    "annuity": "Annuity",
    # A target-date fund holds both and the record does not say in what
    # proportion, so it counts as equity and overstates that row. This is the
    # residual the page's "upper bound" note refers to.
    "balanced_target_date": "Equity",
}


def _allocation(doc: dict) -> dict[str, float]:
    """Sleeve shares of one CI-shaped portfolio, as fractions summing to 1."""
    totals: dict[str, float] = {}
    grand = 0.0
    for acc in doc.get("accounts") or []:
        for h in acc.get("holdings") or []:
            sleeve = (SLEEVE_OF_EXPOSURE.get(h.get("exposure_class") or "")
                      or SLEEVE_OF.get(h.get("product_type") or "", "Alternatives"))
            v = float(h.get("market_value") or 0.0)
            totals[sleeve] = totals.get(sleeve, 0.0) + v
            grand += v
    if grand <= 0:
        return {}
    return {s: round(v / grand, 4) for s, v in totals.items()}


def _pi_documents(workdir: Path) -> dict[str, dict]:
    """{candidate label: its portfolio}, read from what the engine wrote.

    The engine writes one CI-shaped document per candidate and indexes them in
    `candidates.csv`. Deriving the filename from the label instead would break
    the first time a strategy is renamed, so the index is read.
    """
    opt = workdir / "work" / "opt"
    index = opt / "candidates.csv"
    if not index.exists():
        return {}
    out: dict[str, dict] = {}
    try:
        with index.open(encoding="utf-8", newline="") as fh:
            for row in csv.DictReader(fh):
                label, name = row.get("label"), row.get("file")
                if not label or not name or not name.endswith(".json"):
                    continue
                f = opt / name
                if f.exists():
                    try:
                        out[label] = json.loads(f.read_text(encoding="utf-8"))
                    except ValueError:
                        continue
    except OSError:
        return {}
    return out


def _holdings_of(doc: dict) -> list[Holding]:
    out: list[Holding] = []
    for acc in doc.get("accounts") or []:
        for h in acc.get("holdings") or []:
            label = ((h.get("product_ref") or {}).get("ticker")
                     or h.get("holding_name") or "cash")
            sleeve = (SLEEVE_OF_EXPOSURE.get(h.get("exposure_class") or "")
                      or SLEEVE_OF.get(h.get("product_type") or ""))
            out.append(Holding(account=acc.get("account_id") or "", label=label,
                               sleeve=sleeve, value=_q(h.get("market_value"), tier=2)))
    return out


def _trades_of(actions: dict) -> list[Trade]:
    """The optimiser's own trade list for a candidate.

    Unpriced, unlike the chosen candidate's plan: the transition engine prices
    one portfolio in full, not all of them. So these say what would be done,
    not what it would cost.
    """
    out: list[Trade] = []
    for s in actions.get("sells_by_lot") or []:
        out.append(Trade(action="sell", account=str(s.get("account_id") or ""),
                         label=str(s.get("instrument") or "holding"),
                         value=_q(s.get("dollars"), tier=2),
                         lot=s.get("lot_id")))
    for account, info in (actions.get("buys_by_account") or {}).items():
        for instrument, dollars in ((info or {}).get("buys") or {}).items():
            out.append(Trade(action="buy", account=str(account),
                             label=str(instrument), value=_q(dollars, tier=2)))
    return out


def _portfolios(workdir: Path, candidates: list[Candidate],
                docs: dict[str, dict]) -> dict[str, Portfolio]:
    """{candidate id: its portfolio and trades}, for every candidate that has one."""
    opt = workdir / "work" / "opt"
    index = opt / "candidates.csv"
    files: dict[str, str] = {}
    if index.exists():
        try:
            with index.open(encoding="utf-8", newline="") as fh:
                for row in csv.DictReader(fh):
                    if row.get("label") and str(row.get("file") or "").endswith(".json"):
                        files[row["label"]] = row["file"]
        except OSError:
            pass

    out: dict[str, Portfolio] = {}
    for c in candidates:
        doc = docs.get(c.label)
        if doc is None:
            continue
        actions: dict = {}
        name = files.get(c.label)
        if name:
            f = opt / name.replace(".json", "_actions.json")
            if f.exists():
                try:
                    actions = json.loads(f.read_text(encoding="utf-8"))
                except ValueError:
                    actions = {}
        out[c.id] = Portfolio(holdings=_holdings_of(doc), trades=_trades_of(actions))
    return out


def _lot_index(ci: dict) -> dict[str, tuple[str, str]]:
    """{lot id: (account, what it is)} -- the engine sells lots by id, and an
    id on its own tells an advisor nothing."""
    out: dict[str, tuple[str, str]] = {}
    for acc in ci.get("accounts") or []:
        for h in acc.get("holdings") or []:
            name = ((h.get("product_ref") or {}).get("ticker")
                    or h.get("holding_name") or "holding")
            for lot in h.get("lots") or []:
                if lot.get("lot_id"):
                    out[lot["lot_id"]] = (acc.get("account_id") or "", name)
    return out


def _plan(row: dict, ci: dict, best_doc: dict | None) -> Plan | None:
    """The recommended portfolio and the trades that reach it."""
    bp = row.get("best_plan") or {}
    raw = bp.get("plan") or {}
    if not (bp or best_doc):
        return None

    holdings: list[Holding] = []
    for acc in (best_doc or {}).get("accounts") or []:
        for h in acc.get("holdings") or []:
            label = ((h.get("product_ref") or {}).get("ticker")
                     or h.get("holding_name") or "cash")
            sleeve = (SLEEVE_OF_EXPOSURE.get(h.get("exposure_class") or "")
                      or SLEEVE_OF.get(h.get("product_type") or ""))
            holdings.append(Holding(
                account=acc.get("account_id") or "", label=label, sleeve=sleeve,
                value=_q(h.get("market_value"), tier=2)))

    lots = _lot_index(ci)
    trades: list[Trade] = []
    for lot_id, amount in (raw.get("sells") or {}).items():
        acc, what = lots.get(lot_id, ("", lot_id))
        trades.append(Trade(action="sell", account=acc, label=what,
                            value=_q(amount, tier=2), lot=lot_id))
    for key, amount in (raw.get("buys") or {}).items():
        acc, _, what = str(key).partition("/")
        trades.append(Trade(action="buy", account=acc, label=what or key,
                            value=_q(amount, tier=2)))

    ledger = [
        CostLine(category=str(e.get("category") or "other"),
                 amount=_q(e.get("amount_usd"), tier=2),
                 rule=e.get("rule_id"), basis=e.get("basis"), scope=e.get("scope"))
        for e in (bp.get("ledger") or []) if isinstance(e, dict)
    ]
    return Plan(
        holdings=holdings, trades=trades, ledger=ledger,
        flags=[str(f) for f in (bp.get("flags") or [])],
        checks={k: v for k, v in (bp.get("checks") or {}).items()
                if isinstance(v, (bool, int, float, str))},
    )


def _candidate(p: dict, i: int, chosen: str | None,
               docs: dict[str, dict] | None = None) -> Candidate:
    strategy = str(p.get("strategy") or "")
    label = str(p.get("label") or strategy or f"candidate {i}")
    trusted = bool(p.get("trusted"))
    adv = p.get("advantage") or {}

    # The exact Day-0 cost, but only when the engine says the number may be
    # used: status ok, its own checks pass, and the independent recomputation
    # agrees. Otherwise it is not a number, it is a gap with a reason.
    if p.get("cost") is None or not trusted:
        cost = Quantity.unknown(
            "cost.untrusted" if p.get("cost") is not None else "cost.not_priced")
    else:
        cost = _q(p["cost"])

    # The advantage is computed FROM the cost, so an untrusted cost makes an
    # untrusted advantage. Showing a confident net benefit on top of a number
    # the engine refused to vouch for is exactly the error this type exists to
    # prevent -- and scoring already refuses to pick such a candidate.
    benefit = (_q(adv.get("10"), tier=6) if (trusted and adv.get("10") is not None)
               else Quantity.unknown(cost.caveat or "metric.not_scored"))

    metrics: dict[str, Quantity] = {}
    for years in ("5", "10", "20"):
        if adv.get(years) is not None:
            metrics[f"advantage_{years}y"] = _q(adv[years], tier=6)
    if p.get("break_even_years") is not None:
        be = float(p["break_even_years"])
        metrics["break_even_years"] = (
            Quantity.unknown("break_even.never") if be == float("inf")
            else Quantity(f"{be:.2f}", basis="years", tier=6))
    if p.get("cvar") is not None:
        metrics["cvar95_loss_1y"] = Quantity(f"{float(p['cvar']):.6f}",
                                             basis="fraction", tier=6)
    if p.get("r_net") is not None:
        metrics["expected_return_net_1y"] = Quantity(f"{float(p['r_net']):.6f}",
                                                     basis="fraction", tier=6)
    if p.get("tax_total") is not None:
        metrics["tax_total"] = _q(p["tax_total"])

    reasons = [Reason("candidate.warning", {"code": c}) for c in (p.get("warnings") or [])[:6]]
    if p.get("time_limited"):
        reasons.append(Reason("cost.time_limited", {}))
    if p.get("status") and p["status"] != "ok":
        reasons.append(Reason("candidate.not_priced", {"status": p["status"]}))

    return Candidate(
        id=f"C{i:02d}",
        family=FAMILY.get(strategy, "other"),
        label=label,
        feasible=bool(p.get("feasible")),
        risk_rule="pass" if p.get("feasible") else "fail",
        cost_to_switch=cost,
        # The advantage at the horizon IS the net benefit: what the move is
        # worth after it has paid for itself.
        net_benefit=benefit,
        # No simulation runs anywhere in this pipeline, so there is no
        # probability of meeting the need and none is invented.
        p_success=None,
        delta_pts=None,
        volatility=None,          # the engine reports CVaR, not volatility
        is_chosen=bool(chosen and label == chosen),
        allocation=_allocation((docs or {}).get(label) or {}),
        metrics=metrics,
        reasons=reasons,
    )


def _to_result(row: dict, workdir: Path | None = None) -> Result:
    choice = row.get("choice") or {}
    chosen = choice.get("best")
    pis = row.get("pis") or []

    # No `choice` means the engine never got as far as scoring -- a rejected
    # persona, an illegal CI, a crash. That is a FAILED run, and it must say
    # so. Falling through would publish verdict "retain", which reads as
    # "stay where you are" -- advice, from a run that computed nothing.
    if not choice:
        note = next((str(e) for e in (row.get("errors") or [])), "")
        code = (ports.INPUT_INVALID if "IntakeError" in note or "Schema validation" in note
                else ports.ENGINE_INTERNAL)
        raise ports.EngineError(code, Reason("engine.no_decision", {"note": note[:300]}))

    docs = _pi_documents(workdir) if workdir else {}
    candidates = [_candidate(p, i, chosen, docs) for i, p in enumerate(pis)]

    # The current portfolio is a real candidate, always: cost 0, advantage 0.
    # Rule v2 makes "keep" the answer whenever nothing beats it, and that is a
    # recommendation, not a failure to find one.
    # The current portfolio, read from the record the engine was given, so the
    # "keep" column is built by the same code path as every other column.
    ci_doc: dict = {}
    if workdir is not None:
        f = workdir / "input" / "ci.json"
        if f.exists():
            try:
                ci_doc = json.loads(f.read_text(encoding="utf-8"))
            except ValueError:
                ci_doc = {}

    keep = Candidate(
        id="CI00",
        family="retain",
        label="Keep the current portfolio",
        allocation=_allocation(ci_doc),
        feasible=row.get("ci_feasible") is not False,
        risk_rule="pass" if row.get("ci_feasible") is not False else "fail",
        cost_to_switch=_q(0.0, tier=1),
        net_benefit=_q(0.0, tier=1),
        is_chosen=chosen == KEEP_LABEL,
        # Keeping is the baseline every advantage is measured against, so it
        # is worth exactly zero -- not unknown. Without this the row sorts
        # below candidates that LOSE money, which inverts the whole table.
        metrics={
            # So a run opened by its URL can state what the portfolio is
            # worth without the browser session that created it.
            "portfolio_value": _q(row.get("v0"), tier=2),
            "advantage_5y": _q(0.0, tier=1),
            "advantage_10y": _q(0.0, tier=1),
            "advantage_20y": _q(0.0, tier=1),
            **{k: v for k, v in {
                "cvar95_loss_1y": (Quantity(f"{float(row['cvar_ci']):.6f}",
                                            basis="fraction", tier=6)
                                   if row.get("cvar_ci") is not None else None),
                "expected_return_net_1y": (Quantity(f"{float(row['r_ci']):.6f}",
                                                    basis="fraction", tier=6)
                                           if row.get("r_ci") is not None else None),
            }.items() if v is not None},
        },
        # NOT necessarily a loss-limit breach. The rule compares each book with
        # the current one against the client's stated appetite, so a client who
        # asked for less risk -- or the same risk, measured with an interval --
        # can have their own portfolio fail it. Naming a cause we have not been
        # given would misreport it, so this says only that the rule failed.
        reasons=([] if row.get("ci_feasible") is not False
                 else [Reason("ci.fails_risk_rule", {})]),
    )
    candidates.insert(0, keep)

    # retain / partial / full. Two of the engine's strategies produce part-way
    # books and label them so: "Blend 84% of Balanced" (the largest step toward
    # a better book that still passes the risk rule) and "Shrink 60% of X" (the
    # feedback round's cheaper smaller step). Both move only part of the money,
    # which is exactly what `partial` means here.
    # WEB-24. A run where nothing could be priced is not a recommendation to
    # stay put. The engine reports `ok` per row even when every proposal
    # failed pricing, so "0 of 19 priced" used to surface as verdict `retain`,
    # status ok, no error -- "we could not compare anything" rendered as
    # "stay where you are".
    movers = [x for x in pis if str(x.get("label")) != KEEP_LABEL]
    priced = [x for x in movers if x.get("cost") is not None and x.get("trusted")]
    if movers and not priced:
        # A12. `note` used to be filled from `row["errors"]` alone, and for
        # this failure that list is EMPTY -- so CL007 surfaced as a bare
        # `engine_internal / pricing.none_succeeded`, 371 s in, with nothing
        # to act on. The engine had in fact said plenty: all 8 proposals
        # priced at $74-$134 but none `trusted`, each warning
        # `pi_not_faithful` / `pi_placement_differs`, the book flagging a
        # short liquidity reserve, `ci_feasible: false`, and its own fallback
        # sentence "no PI could be priced with a trusted verdict". All of it
        # was already on `row`; it was simply never read.
        #
        # Counting priced-but-untrusted separately matters: "we could not
        # price anything" and "we priced everything and trusted none of it"
        # are different failures with different fixes.
        warnings = sorted({str(w) for x in movers for w in (x.get("warnings") or [])})
        flags = [str(f) for f in ((row.get("best_plan") or {}).get("flags") or [])]
        raise ports.EngineError(
            ports.ENGINE_INTERNAL,
            Reason("pricing.none_succeeded",
                   {"proposals": len(movers),
                    "priced": sum(1 for x in movers if x.get("cost") is not None),
                    "untrusted": sum(1 for x in movers
                                     if x.get("cost") is not None and not x.get("trusted")),
                    "warnings": warnings[:6],
                    "flags": flags[:4],
                    "ci_feasible": row.get("ci_feasible"),
                    # The engine's own words first; its `errors` list stays as
                    # the fallback for a failure that does populate it.
                    "note": (str(choice.get("fallback") or "")
                             or next((str(e) for e in (row.get("errors") or [])), ""))[:300]}))

    if not chosen or chosen == KEEP_LABEL:
        verdict = "retain"
    elif PART_WAY.match(str(chosen)):
        verdict = "partial"
    else:
        verdict = "full"

    # WEB-23. "Full switch" is a claim about trades, not about a name. The
    # chosen "A6 goals-DP" was byte-for-byte the current portfolio -- 0 trades,
    # $0 cost, $0 benefit, reason `scoring.keep_beats_all` -- and the app
    # announced a full switch. Ask the plan how many trades there actually are.
    plan_obj = _plan(row, ci_doc, row.get("best_pi"))
    trade_count = len(plan_obj.trades) if plan_obj else None
    if verdict in ("full", "partial") and trade_count == 0:
        verdict = "no_change_today"
        reasons_extra = Reason("plan.no_trades_today",
                               {"chosen": str(chosen),
                                "note": "the chosen portfolio is the one already held; "
                                        "any difference is a later-year policy, not a trade now"})
    else:
        reasons_extra = None

    reasons = [Reason("scoring.rule", {"rule": choice.get("rule"),
                                       "horizon_years": choice.get("horizon_years")})]
    if reasons_extra is not None:
        reasons.append(reasons_extra)
    if choice.get("fallback"):
        reasons.append(Reason("scoring.fallback", {"text": choice["fallback"]}))
    if choice.get("keep_beats_all"):
        reasons.append(Reason("scoring.keep_beats_all", {}))

    # A move is recommended, yet keeping would have been better -- which only
    # happens when the current portfolio fails the client's own risk rule, so
    # "keep" was not available to recommend. Without this the page would show
    # "Move." beside a negative benefit and no reason for the contradiction.
    adv = choice.get("best_advantage")
    if (chosen and chosen != KEEP_LABEL and choice.get("keep_beats_all")
            and isinstance(adv, (int, float)) and adv < 0):
        reasons.append(Reason("scoring.forced_move", {
            "shortfall": f"{float(adv):.2f}",
            "horizon_years": choice.get("horizon_years"),
        }))
    if row.get("limit_relaxed"):
        reasons.append(Reason("risk.limit_relaxed", row["limit_relaxed"]))
    ib = row.get("income_basis") or {}
    if ib.get("complete") is False:
        reasons.append(Reason("income.upper_bound",
                              {"unconfirmed": (ib.get("unconfirmed") or [])[:6]}))
    for e in (row.get("errors") or [])[:4]:
        reasons.append(Reason("engine.note", {"text": str(e)[:200]}))

    status = "ok" if row.get("ok") else ("infeasible" if row.get("unoptimisable") else "partial")
    return Result(
        status=status,
        candidates=candidates,
        plan=plan_obj,
        portfolios=_portfolios(workdir, candidates, docs) if workdir else {},
        chosen_id=next((c.id for c in candidates if c.is_chosen), None),
        verdict=verdict,
        reasons=reasons,
        engine_version=f"integrated-{IntegratedOptimiser().capabilities().version}",
        # WEB-29. This used to fall back to a hardcoded "final-2026-11-15"
        # whatever data the run actually used, so the report asserted a
        # version nobody had checked. Unknown is a fact; a wrong date is not.
        data_version=str(row.get("data_version") or "unknown"),
    )


def build(_config) -> ports.Optimiser:
    return IntegratedOptimiser()

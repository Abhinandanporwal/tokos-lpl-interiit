"""The last stage: many candidates in, one recommendation out.

Behind the `Decider` port, spawned as a subprocess like the other two engines.
What it adds is a judgement the optimiser never makes: the optimiser maximises
an advantage, this weighs six pillars -- suitability, downside, income
security, legacy, wealth, cost -- under three independent decision modes, and
reports how many of them agreed. That agreement IS the confidence.

It also applies an INCUMBENCY HURDLE: a proposal must beat the current
portfolio by a margin, not merely edge it, because moving costs money and
certainty. So "the proposal scores higher" and "the client should move" are
different statements, and only the second is a recommendation.

A caution worth keeping in view: this engine bundles its own copies of the
back-test, retirement and tax engines -- V33 carries back-test V18, retirement
V26 and tax engine V13. Those are NOT the versions behind
`adapters/retirement.py`, which runs retirement V27 from its own checkout. The
two are kept on separate screens on purpose, and `DecisionSet.provenance`
carries which produced what.
"""

from __future__ import annotations

import json
import math
import re
import os
import signal
import subprocess
import time
from pathlib import Path

from . import resume
from .. import config, ports
from ..ports import (
    Capabilities, CriterionRow, Decision, DecisionRequest, DecisionSet, Handle,
    Progress, Quantity, Reason, Scorecard,
)

STAGES = (("deciding", 1.0),)

# The engine's own label for the current portfolio.
KEEP_LABEL = "Current (CI)"
ADVISOR_LABEL = "Advisor PI"

# Stamped into every DecisionSet's provenance. The end-to-end pipeline server
# answers the same HTTP contract and writes "pipeline" with its own rule here,
# so a reader of a stored comparison.json can always tell which produced it.
DECISION_SOURCE = "app"
DECISION_RULE = (
    "this server's own shortlist, compared on COMPARISON_SEEDS; a move only "
    "when every seed names the same winner (app/jobs.py:_agree)"
)


def _as_float(v) -> float:
    """A weight that cannot be read is not 0 -- 0 is a real weight, and two
    candidates would then fingerprint alike. -inf is not a weight at all, so
    it keeps them apart and never pretends to be data.
    """
    try:
        return float(v)
    except (TypeError, ValueError):
        return float("-inf")


# The end-to-end pipeline's K, from its own selection rule
# (end_to_end_pipeline/pipeline/e2e_select.py, `pick`, rule "menu").
_ANCHOR_TOP_K = 3


def _parent(label: str) -> str:
    """The strategy a label descends from: e2e_select.parent."""
    base = re.sub(r"^(Shrink \d+% of |Blend \d+% of )+", "", label or "")
    return re.sub(r"\(.*?\)|S\d+ to \d+%", "", base).strip()


def _metric(c: dict, name: str) -> float | None:
    v = _as_float(((c.get("metrics") or {}).get(name) or {}).get("value"))
    return v if math.isfinite(v) else None


def risk_anchor(candidates: list[dict]) -> dict | None:
    """The pipeline's risk anchor: one candidate picked on risk, not on the
    ten-year advantage.

    Outside the parents of the top three by advantage, the feasible candidate
    with no more one-year tail risk than the client has today and the highest
    net expected return. The optimiser's ten-year advantage and the decision
    engine's lifetime projection can disagree, and without this pick the
    candidate the decision engine prefers may never reach it.
    """
    ci = next((c for c in candidates if c.get("family") == "retain"), None)
    cap = _metric(ci or {}, "cvar95_loss_1y")
    if cap is None:
        return None
    eligible = [c for c in candidates
                if c.get("family") != "retain" and c.get("feasible")
                and _metric(c, "advantage_10y") is not None]
    eligible.sort(key=lambda c: _metric(c, "advantage_10y"), reverse=True)
    top: set[str] = set()
    for c in eligible:
        top.add(_parent(c.get("label")))
        if len(top) == _ANCHOR_TOP_K:
            break
    pool = [c for c in eligible
            if _parent(c.get("label")) not in top
            and _metric(c, "expected_return_net_1y") is not None
            and (_metric(c, "cvar95_loss_1y") is not None
                 and _metric(c, "cvar95_loss_1y") <= cap + 1e-9)]
    return max(pool, key=lambda c: _metric(c, "expected_return_net_1y"), default=None)


def shortlist(candidates: list[dict], limit: int) -> list[dict]:
    """The optimiser's candidates, reduced to genuinely different choices.

    One per family, best by ten-year advantage. Families are the neutral
    vocabulary `ports.FAMILIES` -- risk_target, benchmark, diversify, glide,
    staged, goal_driven -- so the decision sees six different ideas rather
    than six spellings of one. The retain row is excluded: the engine always
    carries the current portfolio itself.
    """
    def advantage(c: dict) -> float:
        q = (c.get("metrics") or {}).get("advantage_10y") or {}
        try:
            return float(q.get("value"))
        except (TypeError, ValueError):
            return float("-inf")

    best: dict[str, dict] = {}
    for c in candidates:
        if c.get("family") == "retain" or not c.get("feasible"):
            continue
        fam = c.get("family") or "other"
        if fam not in best or advantage(c) > advantage(best[fam]):
            best[fam] = c

    # Family is not enough. Two strategies in DIFFERENT families regularly
    # arrive at the same book -- "Growth" (risk_target) and "A6 goals-DP"
    # (goal_driven) came back at $81,678.21 and $81,678.20 in a real run,
    # which is one portfolio wearing two names. Spending 85 seconds and a
    # scorecard row on the second teaches a reader nothing.
    def bucket(x: float, dp: int = 0):
        """round(), except that a number which is not finite keeps a stable
        label instead of raising.

        `advantage()` returns -inf on purpose for a candidate whose advantage
        Quantity could not be read, so that it sorts last. round(-inf) is an
        OverflowError, and this was outside every except clause on the path:
        one such candidate killed the decision worker task outright, silently,
        for that run and every run after it on the same server. Two runs sat
        at decision_status "queued" for ever with no log line and no engine.
        """
        return round(x, dp) if math.isfinite(x) else repr(x)

    def fingerprint(c: dict) -> tuple:
        alloc = tuple(sorted((k, bucket(_as_float(v), 3))
                             for k, v in (c.get("allocation") or {}).items()))
        return (alloc, bucket(advantage(c)))

    seen: set[tuple] = set()
    ranked = []
    for c in sorted(best.values(), key=advantage, reverse=True):
        fp = fingerprint(c)
        if fp in seen:
            continue
        seen.add(fp)
        ranked.append(c)
    picked = ranked[:limit]

    # The risk anchor takes the last slot when the list is full, so the cost of
    # a run stays bounded by `limit`.
    anchor = risk_anchor(candidates)
    if anchor is not None and limit > 0:
        if fingerprint(anchor) not in {fingerprint(c) for c in picked}:
            picked = picked[:limit - 1] + [anchor]
    return picked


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

class ComparisonDecider:
    def capabilities(self) -> Capabilities:
        reasons: list[Reason] = []
        root, py = config.COMPARISON_ENGINE_ROOT, Path(config.COMPARISON_PYTHON or "")
        if not (root / "cmpengine" / "pipeline.py").exists():
            reasons.append(Reason("decision.root_missing", {"path": str(root)}))
        if not py.exists():
            reasons.append(Reason("decision.python_missing", {"path": str(py)}))
        if not config.COMPARISON_RUNNER.exists():
            reasons.append(Reason("decision.runner_missing",
                                  {"path": str(config.COMPARISON_RUNNER)}))
        # Without the cached panel the back-test silently falls back to a
        # different tax model, so its absence is a health problem, not a
        # detail: the answer would be quietly worse.
        panel = root.parent / "backtest_engine" / "cache" / "panel.npz"
        if not panel.exists():
            reasons.append(Reason("decision.panel_missing", {"path": str(panel)}))
        return Capabilities(
            name="comparison",
            version="1.1.0",
            healthy=not reasons,
            supports_progress=False,     # the engine logs sentences, not counts
            supports_cancel=True,
            typical_seconds=max(120, config.COMPARISON_PATHS // 2),
            max_seconds=config.COMPARISON_MAX_SECONDS,
            stage_model=STAGES,
            health_reasons=reasons,
        )

    # ---- lifecycle --------------------------------------------------------

    def start(self, req: DecisionRequest, workdir: Path) -> Handle:
        caps = self.capabilities()
        if not caps.healthy:
            raise ports.EngineError(ports.ENGINE_UNAVAILABLE, caps.health_reasons[0])

        out = _outdir(workdir, req.seed)
        out.mkdir(parents=True, exist_ok=True)
        payload = {
            "persona": req.persona, "ci": req.ci, "proposals": req.proposals,
            "paths": req.paths, "seed": req.seed, "last_age": req.last_age,
            "mode": req.mode,
            # The comparison runs its own projections; `cmpengine` has no
            # setting for this, so run_comparison.py wraps it (RE-172).
            "spending_mode": req.spending_mode,
        }

        # Same reasoning as the projection: see app/adapters/resume.py.
        found = resume.adoptable(out, payload)
        if found:
            return Handle(adapter="comparison", run_id=req.run_id, workdir=str(workdir),
                          state={"pid": None, "t0": time.time(), "seed": req.seed,
                                 "proposals": len(req.proposals), "adopted": found})

        resume.clear(out)
        (out / "input.json").write_text(json.dumps(payload), encoding="utf-8")

        env = {**os.environ,
               "COMPARISON_ENGINE_ROOT": str(config.COMPARISON_ENGINE_ROOT),
               "ANNUAL_TAX_POLICY_INDEX": "1",
               "PYTHONUNBUFFERED": "1",
               # The synthetic annuity and longevity package. Silent when
               # absent, so it is passed here rather than hoped for.
               **config.engine_env()}
        flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        proc = subprocess.Popen(
            [config.COMPARISON_PYTHON, str(config.COMPARISON_RUNNER),
             str(workdir), out.name],
            cwd=str(config.COMPARISON_ENGINE_ROOT), env=env,
            stdout=(out / "engine.log").open("wb"), stderr=subprocess.STDOUT,
            creationflags=flags,
        )
        return Handle(adapter="comparison", run_id=req.run_id, workdir=str(workdir),
                      state={"pid": proc.pid, "t0": time.time(), "seed": req.seed,
                             "proposals": len(req.proposals)})

    def poll(self, handle: Handle) -> Progress:
        out = _outdir(Path(handle.workdir), handle.state.get("seed"))
        if (out / "cancelled").exists():
            return Progress("cancelled", "cancelled", 0, 1, False)
        if (out / "result.json").exists():
            return Progress("done", "complete", 1, 1, False)
        if (out / "error.json").exists():
            return Progress("failed", "failed", 0, 1, False)
        # The engine reports in sentences ("back-test: window ...", "2/3
        # tasks"), so the stage name is the last thing it said rather than a
        # fraction we would have to invent.
        stage = "deciding"
        for line in _lines(out / "progress.jsonl"):
            if line.get("stage") == "engine" and line.get("text"):
                stage = str(line["text"])[:60]
        # WEB-35. The files say nothing yet -- but if the process is gone,
        # nothing will ever write them.
        if not _process_alive(handle.state.get("pid")):
            return Progress("failed", "engine exited without a result", 0,
                            int(handle.state.get("total") or 1), False)
        # An adopted engine has no pid of ours to check, so judge it by
        # whether it is still writing (app/adapters/resume.py).
        if handle.state.get("adopted") == "running" and resume.stalled(out):
            return Progress("failed", "the adopted engine stopped writing", 0, 1, False)

        return Progress("running", stage, 0, 1, True)

    def cancel(self, handle: Handle) -> None:
        out = _outdir(Path(handle.workdir), handle.state.get("seed"))
        out.mkdir(parents=True, exist_ok=True)
        (out / "cancelled").touch()
        pid = handle.state.get("pid")
        if not pid:
            return
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                           capture_output=True, check=False)
        else:
            try:
                os.killpg(os.getpgid(pid), signal.SIGTERM)
            except (ProcessLookupError, PermissionError):
                pass

    # ---- the translation --------------------------------------------------

    def collect(self, handle: Handle) -> DecisionSet:
        out = _outdir(Path(handle.workdir), handle.state.get("seed"))
        err = out / "error.json"
        if err.exists() and not (out / "result.json").exists():
            e = json.loads(err.read_text(encoding="utf-8"))
            raise ports.EngineError(
                ports.ENGINE_INTERNAL,
                Reason("decision.failed", {"code": e.get("code", "?"),
                                           "message": str(e.get("message"))[:200]}))
        return _to_set(json.loads((out / "result.json").read_text(encoding="utf-8")))


def _lines(path: Path) -> list[dict]:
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
            continue
    return out


def _n(value, *, basis: str, tier: int = 5) -> Quantity:
    if value is None:
        return Quantity.unknown("decision.not_scored")
    return Quantity(f"{float(value):.2f}", basis=basis, tier=tier)


# The engine's own unit rule, `cmpengine.dominance._fmt`: these two criteria
# are money, every other one is a fraction rendered as points -- including its
# fallback branch, so mirroring the fallback here means a criterion added in a
# later engine version is read in the same unit the engine would print it in,
# rather than silently becoming dollars.
_MONEY_CRITERIA = {"wealth", "tax_costs"}
# What the retirement engine measures end wealth in; the comparison runs the
# same engine as the projection stage, so the basis is the projection's.
_MONEY_BASIS = "usd_2026"


def _crit_q(value, crit: str, tier: int = 5) -> Quantity:
    """One criterion figure, in the unit that criterion is measured in.

    Not `_n`: that formats to two decimals, and the fraction criteria are
    routinely smaller than 0.01 -- an unfunded-share difference of -0.00121
    came back as the string "-0.00", which is not a rounded number but a
    deleted one. Fractions keep six decimals; the page multiplies by 100.
    """
    if value is None:
        return Quantity.unknown("decision.not_scored")
    if crit in _MONEY_CRITERIA:
        return Quantity(f"{float(value):.2f}", basis=_MONEY_BASIS, tier=tier)
    return Quantity(f"{float(value):.6f}", basis="fraction", tier=tier)


# Reported by the engine on every row; anything else it adds is kept in
# `detail` rather than dropped.
_ROW_KNOWN = {"crit", "status", "d", "se", "a", "b", "n", "paired_by"}


# ---- the investor proposal's contract (PROPOSAL_FIELDS.md) ---------------
#
# The engine already computes everything the proposal needs -- `rt` holds the
# retirement figures, `bt` the back-test, `day0_cost` the switching bill, and
# `per_pi[].rows` the criteria. `_to_set` simply never carried them, so the
# document had nothing to read and told the reader the run "predates the
# format" when in fact the numbers were on disk all along.
#
# These build the contract's shape from what the engine returns today. When
# comparison V31 emits it directly, these can go and the document will not
# change: it is written against the contract, not against this.

def _kinds(cands: list[dict]) -> dict[str, str]:
    """{label: current | advisor | optimiser}, the contract's vocabulary.

    The engine marks the client's own portfolio `current` and calls every
    other candidate `proposal` -- it has no reason to care which one came
    from the advisor. We do: the proposal document treats the advisor's
    proposal and the optimiser's differently on all five pages.

    So `_proposals_for_decision` now sends `kind` with each proposal and the
    engine echoes it back (its `candidates.build` keeps `p["kind"]`). Runs
    made before that carry no kind, and for those the first non-current
    candidate is the advisor's: that is the documented order the proposal
    list is built in -- "The advisor's proposal goes first".
    """
    out: dict[str, str] = {}
    seen_proposal = False
    for c in cands:
        label = str(c.get("label") or "")
        kind = str(c.get("kind") or "")
        if kind == "current":
            out[label] = "current"
            continue
        if kind in ("advisor", "optimiser"):
            out[label] = kind
            seen_proposal = seen_proposal or kind == "advisor"
            continue
        # No kind from the engine: fall back to the send order.
        out[label] = "optimiser" if seen_proposal else "advisor"
        seen_proposal = True
    return out


def _band(v, key: str = "middle", extra: tuple[str, ...] = ()):
    """A three-point band from the engine, or a bare number made into one.

    V33 answers most of these as {lowest_tenth, middle, highest_tenth}; V22
    answered with a single median under a different name. Both are read, so an
    artifact rebuilt from an older run still renders.

    `extra` names counts that travel with the band rather than being part of
    it -- `if_it_runs_out_age.paths` is the number of simulated lives the age
    was measured over, and dropping it left the document unable to say how
    many.
    """
    if isinstance(v, dict):
        out = {k: v.get(k) for k in ("lowest_tenth", "middle", "highest_tenth")
               if v.get(k) is not None}
        out.update({k: v[k] for k in extra if v.get(k) is not None})
        return out or None
    return {key: v} if v is not None else None


def _fan(f: dict | None) -> dict | None:
    """The engine's percentile fan, in the contract's words."""
    if not f:
        return None
    # V33 names them as the contract does; V22 used p10/p50/p90.
    ages = f.get("ages")
    lo = f.get("lowest_tenth", f.get("p10"))
    mid = f.get("middle", f.get("p50"))
    hi = f.get("highest_tenth", f.get("p90"))
    if not ages or mid is None:
        return None
    return {"ages": ages, "middle": mid, "lowest_tenth": lo, "highest_tenth": hi}


def _retirement_figures(rt: dict) -> dict:
    fan = rt.get("fan") or {}
    return {
        "paths": rt.get("paths"),
        "last_age": rt.get("last_age"),
        # V33 returns BOTH fans: `wealth_fan` gross and `wealth_fan_after_tax`
        # net of the tax owed on the IRA money. V22 returned one, named `fan`,
        # already after tax -- so that one is read as the after-tax fan and the
        # gross one left absent rather than filled with a copy, which would
        # draw two identical lines on page 3 and imply the tax costs nothing.
        "wealth_fan_after_tax": _fan(rt.get("wealth_fan_after_tax") or fan),
        "wealth_fan": _fan(rt.get("wealth_fan")),
        "success_by_age": rt.get("success_by_age") or rt.get("money_left_at"),
        "cashflow_by_age": rt.get("cashflow_by_age"),
        # The engine's OWN `yearly_amount`, which is a band. This used to be
        # built from `avg_spendable_median`, a different measure that happened
        # to be the only one V22 had: on one run it read $86,619 where the
        # engine's yearly_amount.middle was $58,575, and the client document
        # prints this as "yearly spending supported". A number 48% high under
        # someone else's name is worse than a gap.
        "yearly_amount": _band(rt.get("yearly_amount")
                               or rt.get("avg_spendable_median")),
        "need_covered_share": rt.get("need_covered_share"),
        "essential_spending_met": rt.get("essential_spending_met"),
        # V33: one meaning of running out -- the first year with unpaid
        # spending, among the paths that ran short. V22's own measure was the
        # age an account emptied, which is not the same event; it is read only
        # so an older artifact still shows something.
        # `paths` is kept beside the ages: it is how many of the simulated
        # lives ran short, and the document shows it as a share of all of
        # them. Without it "it runs out at 95" has no weight behind it.
        "if_it_runs_out_age": _band(rt.get("if_it_runs_out_age")
                                    or rt.get("depletion_age_median"),
                                    extra=("paths",)),
        "withdrawals_by_pool_median": rt.get("withdrawals_by_pool_median"),
        "lifetime_tax_median": rt.get("lifetime_tax_median"),
        "lifetime_tax_federal_median": rt.get("lifetime_tax_federal_median"),
        "lifetime_tax_state_median": rt.get("lifetime_tax_state_median"),
        "lifetime_costs_median": rt.get("lifetime_costs_median"),
        "lifetime_tax_and_costs_median": rt.get("lifetime_tax_and_costs_median"),
        "success_probability": rt.get("success_probability"),
        "success_probability_se": rt.get("success_probability_se"),
        "unfunded_share": rt.get("unfunded_share_mean"),
        "lifetime_unfunded_spending": rt.get("lifetime_unfunded_spending"),
        # Survival-weighted: the chance over a life, not over a fixed age.
        "lifetime_success": rt.get("lifetime_success"),
        "lifetime_success_note": rt.get("lifetime_success_note"),
        # Gross, beside the after-tax band below.
        "wealth_at_last_age": _band(rt.get("wealth_at_last_age")),
        # Goes BELOW zero when the money ran out, which is the only figure
        # that says how badly rather than merely whether.
        "wealth_net_of_unfunded": rt.get("wealth_net_of_unfunded"),
        # The band, not just its middle: the client document shows the tenth
        # worst beside the median, and V22 could only give the median.
        "wealth_at_last_age_after_tax": _band(
            rt.get("wealth_at_last_age_after_tax") or rt.get("terminal_wealth_median")),
    }


# What we keep of the back-test. The engine writes about eighty fields; this
# is the list the output contract and the investor proposal name, plus the
# ones a reader needs to check a headline against what it is made of.
#
# It was thirteen names. The document asks for "growth before fees, after
# fees, after tax" in one row and could print only the middle one; it asks
# for the recovery of a fall and had the depth but not the length. Widening
# a whitelist is cheaper than explaining why the engine measured something
# the page could not show.
_BT_KEEP = (
    "window", "start_value", "allocation_start", "charts",
    # The three headline rates and the three end values they produce.
    "cagr_gross", "cagr_net_fees", "cagr_net_tax",
    "end_value_gross", "end_value_pre_tax", "end_value_after_tax",
    "cumulative_net_tax",
    # What it cost to get them.
    "fees_paid", "fee_and_cost_drag", "tax_drag", "trade_costs",
    # The falls: how deep, from where, to where, and how long back.
    "max_drawdown", "drawdown_peak", "drawdown_trough", "months_to_recover",
    "volatility", "worst_12m", "best_12m",
    # Periods and episodes.
    "calendar_years", "stress",
    # Money the client cannot move yet.
    "locked_share", "locked_frees_on",
)


_PAIRED_KEEP = (
    "terminal_after_tax_difference_median", "terminal_after_tax_difference_p10",
    "terminal_after_tax_difference_p90", "terminal_after_tax_difference_se",
    "terminal_after_tax_win_share", "lifetime_tax_difference_median",
    "lifetime_tax_lower_share", "success_difference", "success_difference_se",
    "break_even_age", "break_even_years", "break_even_rule", "paths",
)


def _contract_entry(c: dict, kind: str, pi: dict) -> dict:
    """`figures`, `criteria` and the paired comparison for one portfolio."""
    rt, bt = c.get("rt") or {}, c.get("bt") or {}
    day0 = c.get("day0_cost") or {}
    by_cat = day0.get("by_category") or {}
    # Everything measured path-by-path against the current portfolio. The
    # current portfolio itself has none: there is nothing to pair it with.
    paired = c.get("paired_vs_ci") or {}
    return {
        "kind": kind,
        # From `paired_vs_ci`, where the engine writes them -- NOT from the
        # top of the candidate, where they have never existed.
        "break_even_age": paired.get("break_even_age", c.get("break_even_age")),
        "break_even_years": paired.get("break_even_years"),
        "wealth_vs_current_median": paired.get("terminal_after_tax_difference_median"),
        "wealth_difference_by_age": paired.get("wealth_difference_by_age") or {},
        "paired_vs_ci": {k: paired[k] for k in _PAIRED_KEEP if k in paired},
        "criteria": [
            {k: r.get(k) for k in
             ("crit", "status", "a", "b", "d", "se", "worst_age", "best_age")}
            for r in (pi.get("rows") or []) if isinstance(r, dict)
        ],
        "figures": {
            "day0": {
                "amount": day0.get("amount"),
                "share_of_value": day0.get("share_of_value"),
                "by_category": by_cat,
            },
            # Any category whose name begins "tax" is the tax on the switch;
            # the engine splits it federal / state / NIIT / penalty, and the
            # document's first basis row wants the total.
            "tax": {"day0_tax": sum(
                float(v) for k, v in by_cat.items()
                if str(k).startswith("tax") and isinstance(v, (int, float))
            ) or None},
            "placement_gap_usd": c.get("placement_gap_usd"),
            # The risk badge: G1 is the worst back-tested fall against the
            # client's own stated limit, G2 whether the proposal moves risk
            # the way the client asked. The engine carries each with its
            # numbers AND its sentence, so the badge can show why it passed
            # rather than only that it did.
            "suitability": (c.get("gate") or {}).get("gates") or {},
            # An income guarantee the switch would surrender. An empty list
            # is an answer -- nothing is given up -- and is not a gap.
            "value_given_up": c.get("value_given_up"),
            "retirement": _retirement_figures(rt) if rt else {},
            "backtest": {k: bt.get(k) for k in _BT_KEEP if k in bt} if bt else {},
        },
    }


def _settings_of(raw: dict) -> dict:
    """The run's own settings, for the proposal's assumptions block.

    `seeds_run` counts what the combined answer was actually built from, and
    `seeds.basis` says it in words, because "100 scenarios" and "100
    scenarios run three times independently" are very different claims and
    the page must not have to guess which it is looking at.
    """
    st = raw.get("settings") or {}
    # One engine result is one seed. A run combined across three seeds is
    # assembled upstream in jobs.py, which overrides this; here the floor is
    # 1, never 0 -- "run 0 times independently" is not a thing that can have
    # produced the numbers beside it.
    seeds = raw.get("seeds_run") or raw.get("seeds")
    if isinstance(seeds, (list, tuple)):
        n = len(seeds) or 1
    else:
        try:
            n = max(1, int(seeds))
        except (TypeError, ValueError):
            n = 1
    window = None
    for c in (raw.get("candidates") or []):
        window = ((c.get("bt") or {}).get("window") or {}).get("label")
        if window:
            break
    return {
        "paths": st.get("paths"),
        "last_age": st.get("last_age"),
        "last_age_source": st.get("last_age_source"),
        "seeds_run": n,
        "seeds": {"basis": ("a single simulation seed" if n <= 1
                            else f"{n} independent simulation seeds")},
        "backtest_window": window,
        "mode": st.get("mode"),
    }


def _rows_of(pi: dict) -> list[CriterionRow]:
    """`per_pi[label].rows` as typed rows, differences and errors intact."""
    out: list[CriterionRow] = []
    for r in (pi.get("rows") or []):
        if not isinstance(r, dict):
            continue
        crit = str(r.get("crit") or "")
        out.append(CriterionRow(
            crit=crit,
            status=str(r.get("status") or ""),
            difference=_crit_q(r.get("d"), crit),
            standard_error=_crit_q(r.get("se"), crit),
            # `a` IS THE PROPOSAL AND `b` IS THE CURRENT PORTFOLIO, not the
            # other way round. `Evidence.pair(self, a, b, ...)` returns
            # {"a": median(x_a), "b": median(y_b)}, and dominance.py:313 calls
            # it as `ev.rows(c["label"], ci["label"], k)` -- the CANDIDATE
            # first, the CI second. Reading `a` as "current" put every
            # criterion the wrong way round in the stored scorecard of all 34
            # clients of the 4 Dec run (APP_PROBLEMS A23).
            #
            # `difference` and `status` were right throughout: they come from
            # the engine's own `d` and `status`, which are already stated
            # proposal-against-current. That is why no printed PDF was wrong
            # and only a direct reader of comparison.json saw it.
            current=_crit_q(r["b"], crit) if r.get("b") is not None else None,
            proposal=_crit_q(r["a"], crit) if r.get("a") is not None else None,
            n=int(r["n"]) if isinstance(r.get("n"), (int, float)) else None,
            paired_by=str(r.get("paired_by") or ""),
            detail={k: v for k, v in r.items() if k not in _ROW_KNOWN},
        ))
    return out


def _outdir(workdir: Path, seed: int | None) -> Path:
    """Where one seed's run writes.

    Three seeds are three engine runs over the same inputs, and they cannot
    share `comparison/`: the second would overwrite the first's result.json
    and poll() would read whichever landed last. The first seed keeps the
    plain folder so every run written before the three-seed protocol still
    reads back.
    """
    if seed is None or seed == config.COMPARISON_SEEDS[0]:
        return workdir / "comparison"
    return workdir / f"comparison_s{seed}"


def _gates_for(c: dict) -> list[Reason]:
    """Every reason this candidate is out, in the engine's own words.

    WEB-26. Only gates_failed/status/reason used to be read, so a refused
    proposal arrived eligible:false with no reason, no failed rule and status
    "ok" -- the "Why a candidate is out" box stayed empty and the run still
    called itself ok. The engine says far more than that; all of it is carried
    through here. Shared by both readings of the scorecard, scored and
    dominance, so the box cannot be full under one and empty under the other.
    """
    gates = [Reason("gate.failed", {"gate": g}) for g in (c.get("gates_failed") or [])]
    for name, g in ((c.get("gate") or {}).get("gates") or {}).items():
        if isinstance(g, dict) and g.get("pass") is False:
            gates.append(Reason("gate.failed",
                                {"gate": name, "text": str(g.get("text") or "")[:200]}))
    bt, rt = c.get("bt") or {}, c.get("rt") or {}
    if bt.get("status") and bt["status"] != "ok":
        gates.append(Reason("backtest.refused",
                            {"status": bt["status"], "text": str(bt.get("error") or "")[:200]}))
    if rt.get("status") and rt["status"] != "ok":
        gates.append(Reason("retirement.refused",
                            {"status": rt["status"],
                             "text": "; ".join(str(x) for x in (rt.get("problems") or []))[:200]}))
    for note in (c.get("notes") or [])[:4]:
        gates.append(Reason("candidate.note", {"text": str(note)[:200]}))
    return gates


def _to_set(raw: dict) -> DecisionSet:
    dec = raw.get("decision") or {}
    sel = dec.get("selected") or {}
    conf = dec.get("confidence") or {}
    cands = raw.get("candidates") or []
    by_label = {c.get("label"): c for c in cands}

    ranking = sel.get("ranking") or []
    kinds = _kinds(cands)
    scorecard: list[Scorecard] = []
    for i, r in enumerate(ranking):
        label = r.get("label") or ""
        c = by_label.get(label) or {}
        gates = _gates_for(c)
        status = c.get("status") or "ok"
        scorecard.append(Scorecard(
            id=("CI00" if label == KEEP_LABEL else f"D{i:02d}"),
            label=label,
            score=_n(r.get("score"), basis="points"),
            eligible=bool(r.get("eligible")),
            rank=i + 1,
            gates_failed=gates,
            status=status,
            # A candidate the engine could not price is kept with its reason
            # rather than dropped: its absence would look like a judgement.
            reason=(None if status == "ok"
                    else Reason("candidate.not_compared",
                                {"text": str(c.get("reason") or status)[:300]})),
            # A weighted mode (persona / fixed / goals) takes this branch,
            # and the investor proposal needs the same figures whichever mode
            # decided. Only the per-criterion rows differ: a scored mode
            # publishes them under the deciding mode rather than in
            # `per_pi`, so `criteria` comes back empty here and the document
            # says so rather than inventing one.
            **_contract_entry(c, kinds.get(label, "optimiser"), {}),
        ))

    # Dominance decides without scoring, so `selected.ranking` comes back
    # empty and the shortlist above is empty with it: the page said "0 scored"
    # and drew no bars, on a run where the engine had in fact compared five
    # portfolios in detail. The reading is there, in a different shape --
    # `per_pi[label]` holds the criterion-by-criterion verdict and `flips`
    # holds the engine's own sentence for the trade. Read that instead.
    #
    # `score` stays null. Borrowing the persona mode's numbers to fill the
    # column would put a figure on the page that did not decide anything.
    if not scorecard and isinstance(sel.get("per_pi"), dict):
        flips = {f.get("label"): f for f in (sel.get("flips") or []) if isinstance(f, dict)}
        # Not a ranking -- there is no order under dominance -- but a reader
        # should meet the proposals that earned the move before the ones that
        # did not.
        order = {"dominates": 0, "trade_off": 1, "dominated": 2}
        rows = sorted((sel["per_pi"] or {}).items(),
                      key=lambda kv: order.get((kv[1] or {}).get("class"), 3))
        # `per_pi` holds the proposals only -- the current portfolio is what
        # each was compared against, so it has no better/worse of its own.
        # It still belongs on the shortlist: it is the thing being kept, and
        # the page looks it up by name to anchor the comparison.
        if KEEP_LABEL in by_label and KEEP_LABEL not in dict(rows):
            rows.insert(0, (KEEP_LABEL, {"class": "current"}))
        for i, (label, pi) in enumerate(rows):
            c = by_label.get(label) or {}
            pi = pi or {}
            flip = flips.get(label) or {}
            klass = str(pi.get("class") or "")
            better = [str(x) for x in (flip.get("better") or [])]
            worse = [str(x) for x in (flip.get("worse") or [])]
            if not better and not worse:
                # No sentence for this one: fall back to the raw criteria.
                for r in (pi.get("rows") or []):
                    if r.get("status") == "better":
                        better.append(str(r.get("crit")))
                    elif r.get("status") == "worse":
                        worse.append(str(r.get("crit")))
            scorecard.append(Scorecard(
                id=("CI00" if label == KEEP_LABEL else f"D{i:02d}"),
                label=label,
                score=_n(None, basis="points"),     # -> unknown/decision.not_scored
                # Under this rule "eligible" means exactly one thing: it
                # dominated the current portfolio. A trade-off did not.
                eligible=(klass == "dominates"),
                rank=0,                       # no order; 0 says so
                gates_failed=_gates_for(c),
                status=str(c.get("status") or "ok"),
                outcome=klass,
                better_on=better[:6],
                worse_on=worse[:6],
                sentence=str(flip.get("sentence") or "")[:400],
                # The evidence the sentence is a summary of. Without it a
                # reader is told a proposal is "better on funded" and has no
                # way to see whether that was by 2 points or by 0.02.
                rows=_rows_of(pi),
                # The investor proposal's contract. The advisor's proposal is
                # whichever candidate came in under the advisor label; every
                # other non-current candidate is the optimiser's.
                **_contract_entry(c, kinds.get(label, "optimiser"), pi),
            ))

    # Run-wide warnings -- "no common back-test window" is one -- were dropped
    # entirely. They belong to the set, not to any one candidate.
    run_reasons = [Reason("run.flag", {"text": str(f)[:200]})
                   for f in (raw.get("flags") or [])][:6]

    winner = sel.get("winner") or ""
    decision = None
    if winner:
        decision = Decision(
            verdict=str(sel.get("verdict") or ""),
            winner_id=("CI00" if winner == KEEP_LABEL
                       else next((s.id for s in scorecard if s.label == winner), "")),
            winner_label=winner,
            margin=_n(sel.get("margin"), basis="points"),
            hurdle=_n(dec.get("hurdle_points"), basis="points"),
            reason=str(sel.get("reason") or "")[:600],
            mode=str(dec.get("mode") or ""),
            per_mode={m: str((v or {}).get("verdict") or "")
                      for m, v in (dec.get("decisions") or {}).items()},
            confidence=str(conf.get("grade") or ""),
            modes_agreeing=str(conf.get("modes_agreeing") or ""),
            clearance_points=_n(conf.get("clearance_points"), basis="points"),
        )

    # Which engines produced these numbers. Carried because the projection
    # service on the same server runs a different tax engine, and a reader
    # must be able to tell them apart.
    bt = next((c.get("bt") or {} for c in cands if (c.get("bt") or {}).get("tax_source")), {})
    tax = bt.get("tax_source") or {}
    provenance = {
        "engine": raw.get("engine_version") or "",
        "tax_provider": str(tax.get("provider") or "")[:200],
        "tax_by_engine": tax.get("by_v2"),
        "tax_by_fallback": tax.get("by_fallback"),
        "backtest_window": raw.get("backtest_window") or {},
        "paths": (raw.get("settings") or {}).get("paths"),
        "last_age": (raw.get("settings") or {}).get("last_age"),
        "seed": (raw.get("settings") or {}).get("seed"),
        "mode": (raw.get("settings") or {}).get("mode"),
        # The client's mortality horizon and the checkpoint ages that follow
        # from it. The proposal's checkpoint table asks for ages past 90 on
        # an older client and had no way to know which.
        "horizon": raw.get("horizon") or {},
        # WHICH ENGINE ANSWERED.
        #
        # Two servers now speak this same contract: this one, which builds its
        # own shortlist and folds the seeds with `jobs._agree`, and the
        # end-to-end pipeline server, which compares the pipeline's own menu
        # and folds with `stable_decision`. They are measured differently and
        # legitimately disagree -- on one 34-client check, for 14 of them. A
        # stored artifact must therefore say for itself which rule produced
        # its verdict, or a PDF and a result.json can disagree with nothing
        # on either to explain why.
        "decision_source": DECISION_SOURCE,
        "decision_rule": DECISION_RULE,
    }

    reasons: list[Reason] = []
    if tax.get("by_fallback"):
        # The back-test quietly substitutes another tax model when its panel
        # or the tax engine is missing. Quiet is the problem.
        reasons.append(Reason("decision.tax_fallback",
                              {"calls": tax.get("by_fallback")}))
    failed = [s for s in scorecard if s.status != "ok"]
    if failed:
        reasons.append(Reason("decision.candidates_refused",
                              {"count": len(failed),
                               "labels": [s.label for s in failed][:4]}))
    # Count the scorecard, not the ranking: under dominance the ranking is
    # empty by design and this fired "nothing to compare, candidates: 0" on a
    # run that had compared five.
    if len(scorecard) < 2:
        reasons.append(Reason("decision.nothing_to_compare", {"candidates": len(scorecard)}))

    # WEB-26. A refused back-test or retirement check is a degraded answer,
    # not a clean one. The set used to report "ok" with the refusals hidden
    # inside the rows.
    degraded = any(
        (c.get("bt") or {}).get("status") not in (None, "ok")
        or (c.get("rt") or {}).get("status") not in (None, "ok")
        for c in cands
    ) or bool(raw.get("flags"))
    status = ("unavailable" if not decision
              else "partial" if (failed or degraded) else "ok")
    return DecisionSet(
        decision=decision,
        scorecard=scorecard,
        status=status,
        # WEB-29. The adapter's own number was shown as the engine's. Use
        # what the engine reported, and fall back only when it said nothing.
        engine_version=str(raw.get("engine_version")
                           or f"comparison-{ComparisonDecider().capabilities().version}"),
        provenance=provenance,
        # What the run was given, for the proposal's "Assumptions and data".
        settings=_settings_of(raw),
        # The engine's own sentences, and how it rebalanced. Both are written
        # by the engine from the same numbers the tables are built from, so
        # they cannot drift from them the way a sentence of ours would.
        narrative=raw.get("narrative") or {},
        rebalancing_rule=str(raw.get("rebalancing_rule") or ""),
        reasons=reasons + run_reasons,
        seconds=float(((raw.get("seconds") or {}).get("total")) or 0.0),
    )


def build(_config) -> ports.Decider:
    return ComparisonDecider()

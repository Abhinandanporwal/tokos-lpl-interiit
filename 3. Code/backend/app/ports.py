"""The swap boundary.

Everything above this file speaks the frontend's vocabulary (types.ts).
Everything below it speaks some engine's vocabulary. Nothing engine-shaped is
allowed to cross: no run.json, no candidates.csv column, no strategy name, no
dotted config key, and above all no traceback -- optengine's failure reasons
carry its own filenames and line numbers, and those belong in a log, not in a
browser.

Replacing the optimiser means writing one class with four methods and setting
ENGINE_OPTIMISER. The HTTP contract, the job store, progress, cancellation,
artifacts and the frontend all stay exactly as they are.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal, Protocol, Sequence, runtime_checkable

Verdict = Literal["retain", "partial", "full", "no_change_today"]
RiskRule = Literal["pass", "fail"]


@dataclass(frozen=True)
class Reason:
    """A machine-readable cause. The frontend owns the sentence, so this
    carries a code and its parameters, never prose."""
    code: str
    params: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Quantity:
    """types.ts Quantity. `value` is a decimal STRING or None.

    None means "could not be computed". It is never a stand-in for zero --
    that distinction is the whole reason this type exists.
    """
    value: str | None
    basis: str | None = None
    tier: int | None = None
    caveat: str | None = None       # a reason code, not a sentence
    source_ref: str | None = None

    @staticmethod
    def unknown(caveat: str, *, tier: int = 9) -> "Quantity":
        return Quantity(value=None, tier=tier, caveat=caveat)


# A closed vocabulary. An adapter maps its own strategy names into it, so a
# replacement optimiser's names never reach the UI. "other" is always legal.
FAMILIES = ("retain", "risk_target", "diversify", "tax_aware", "glide",
            "goal_driven", "benchmark", "staged", "other")

# The axis every portfolio is compared on. Coarse on purpose: it is the finest
# split the frontend can derive from what the form collects today.
SLEEVES = ("Equity", "Bonds", "Cash", "Annuity", "Alternatives")


@dataclass(frozen=True)
class Candidate:
    id: str
    family: str
    label: str
    feasible: bool
    risk_rule: RiskRule | None
    cost_to_switch: Quantity
    net_benefit: Quantity
    p_success: str | None = None      # strings: see types.ts money rule
    delta_pts: str | None = None
    volatility: str | None = None
    is_chosen: bool = False
    is_proposal: bool = False
    # Share of the portfolio by sleeve, as fractions summing to 1. The sleeve
    # names are a closed vocabulary (SLEEVES) so a candidate can be compared
    # with the client's current portfolio on the same axis.
    allocation: dict[str, float] = field(default_factory=dict)
    # Escape hatch: numbers a future engine produces that nobody anticipated.
    # The UI renders what it recognises and ignores the rest.
    metrics: dict[str, Quantity] = field(default_factory=dict)
    reasons: list[Reason] = field(default_factory=list)


@dataclass(frozen=True)
class Progress:
    state: Literal["running", "done", "failed", "cancelled"]
    stage: str
    done: int
    total: int
    is_estimate: bool          # True when this is a clock, not a fact
    eta_s: int | None = None
    # Whatever the adapter knows about this moment that `stage` cannot carry:
    # which arm is running and how many paths it has, how many candidates
    # exist so far, what the engine's own progress line said. Goes into the
    # run log beside the stage, and a change to it is worth a log line on its
    # own -- a stage that lasts two minutes still has news in it. Developer
    # text, never UI copy: the frontend still owns every sentence a user
    # reads. Optional, so an adapter that has nothing to add says nothing.
    note: str | None = None


@dataclass(frozen=True)
class Holding:
    """One position in a portfolio, in the vocabulary the screen uses."""
    account: str
    label: str                      # a ticker, or a name when there is none
    sleeve: str | None
    value: Quantity


@dataclass(frozen=True)
class Trade:
    """One instruction. `lot` is set when the engine chose a specific tax lot,
    which is the whole game in a taxable account: which lot is sold decides
    the gain, and therefore the cost."""
    action: Literal["sell", "buy"]
    account: str
    label: str
    value: Quantity
    lot: str | None = None


@dataclass(frozen=True)
class CostLine:
    """One priced line of the bill. `rule` and `basis` are what make the total
    checkable rather than merely stated -- the problem statement asks for
    transparent calculations, and this is where that lives."""
    category: str
    amount: Quantity
    rule: str | None = None
    basis: str | None = None
    scope: str | None = None


@dataclass(frozen=True)
class Plan:
    """How to get to the recommended portfolio, and what it costs.

    Separate from Candidate because it exists only for the one portfolio that
    was actually recommended: pricing a full lot-level plan for every
    candidate would cost far more than it is worth.
    """
    holdings: list[Holding] = field(default_factory=list)
    trades: list[Trade] = field(default_factory=list)
    ledger: list[CostLine] = field(default_factory=list)
    # Every assumption the engine had to make, in its own words. Shown, not
    # hidden: an unstated assumption is indistinguishable from a fact.
    flags: list[str] = field(default_factory=list)
    # The engine's own arithmetic checks (money conserved, no wash sale, the
    # proposal actually reached). A failed check invalidates the number.
    checks: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Portfolio:
    """What one candidate holds, and the trades that reach it.

    Every candidate has one -- an optimiser that proposes a portfolio knows
    what is in it. Kept out of `Candidate` so the candidate list stays small
    enough to render a table from; this is fetched alongside and read only
    when a row is opened.
    """
    holdings: list[Holding] = field(default_factory=list)
    trades: list[Trade] = field(default_factory=list)


@dataclass(frozen=True)
class Result:
    status: Literal["ok", "partial", "infeasible"]
    candidates: list[Candidate]
    plan: Plan | None = None
    # {candidate id: what it holds}. The priced, lot-level plan in `plan` is
    # only ever produced for the one that was recommended.
    portfolios: dict[str, Portfolio] = field(default_factory=dict)
    chosen_id: str | None = None
    verdict: Verdict | None = None
    reasons: list[Reason] = field(default_factory=list)
    engine_version: str = ""
    data_version: str = ""


@dataclass(frozen=True)
class Projection:
    """What becomes of one portfolio over the client's remaining life.

    A different kind of number from everything above it. The optimiser's
    advantage compounds two expected rates in closed form; this is simulated
    over many market paths, through a full annual tax return each year. So it
    carries an error bar, and the two can legitimately disagree.
    """
    paths: int
    # 1 - the share of paths with any shortfall. None when the projection did
    # not run: an unprojected portfolio is unknown, not certain to succeed.
    p_success: Quantity = field(default_factory=lambda: Quantity.unknown("projection.absent"))
    # sqrt(p(1-p)/n). The first honest source for the error bar the decision
    # band has always had to leave empty.
    p_success_stderr: Quantity = field(default_factory=lambda: Quantity.unknown("projection.absent"))
    wealth_p10: Quantity = field(default_factory=lambda: Quantity.unknown("projection.absent"))
    wealth_median: Quantity = field(default_factory=lambda: Quantity.unknown("projection.absent"))
    wealth_p90: Quantity = field(default_factory=lambda: Quantity.unknown("projection.absent"))
    lifetime_tax_median: Quantity = field(default_factory=lambda: Quantity.unknown("projection.absent"))
    depletion_age_median: Quantity = field(default_factory=lambda: Quantity.unknown("projection.absent"))
    # {age: share of paths still holding money}. The problem statement asks
    # for 70, 80 and 90 by name.
    money_left_by_age: dict[str, float] = field(default_factory=dict)
    # The same, for every projected age: the shape of "how long it lasts".
    money_left_curve: dict[str, float] = field(default_factory=dict)
    status: Literal["ok", "skipped", "failed"] = "failed"
    reason: Reason | None = None


@dataclass(frozen=True)
class ProjectionSet:
    """Projections for one run, and the proof they may be compared.

    `comparison_key` identifies the market paths every portfolio was run
    through. Two projections with different keys were measured against
    different futures and must not be put on one axis -- the engine publishes
    the key precisely so a reader can refuse.
    """
    comparison_key: str
    paths: int
    engine_version: str = ""
    # {candidate id: its projection}. "CI00" is the current portfolio.
    by_candidate: dict[str, Projection] = field(default_factory=dict)
    status: Literal["ok", "partial", "unavailable"] = "unavailable"
    reasons: list[Reason] = field(default_factory=list)
    seconds: float = 0.0


@dataclass(frozen=True)
class CriterionRow:
    """One criterion of the dominance comparison, with its own measured noise.

    The engine decides by asking, criterion by criterion, whether the paired
    difference clears one standard error. Carrying only the NAMES of the
    better and worse criteria -- which is all `better_on` / `worse_on` hold --
    throws away the two numbers that let a reader check the call: by how much,
    and how noisy. A proposal that wins "Plan funded" by 2.0 points with a
    standard error of 1.4 has barely cleared the line; one that wins by 2.0
    with an error of 0.2 has not. On the page they looked identical.

    `difference` is the proposal MINUS the current portfolio, so positive is
    always better for the client, including for tax and costs (the engine
    signs it that way). Units follow the engine's own rule, `dominance._fmt`:
    money criteria in dollars, every other criterion a fraction -- including
    the fallback, so a criterion added later cannot silently acquire the wrong
    unit here.

    `detail` carries whatever else the criterion reported (the curve's
    `worst_age`, `best_age`, `ages_worse`, `ages_better`), unread and
    unreshaped, rather than dropping it.
    """
    crit: str
    status: str                       # better | worse | same
    difference: Quantity
    standard_error: Quantity
    current: Quantity | None = None   # the engine's `a`
    proposal: Quantity | None = None  # the engine's `b`
    n: int | None = None
    paired_by: str = ""
    detail: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Scorecard:
    """One candidate as the decision engine saw it."""
    id: str
    label: str
    score: Quantity
    eligible: bool
    rank: int = 0
    # Which suitability gates it failed. A candidate is out for a reason, and
    # the reason is more useful than its absence.
    gates_failed: list[Reason] = field(default_factory=list)
    status: str = "ok"
    reason: Reason | None = None

    # Dominance mode does not score. It compares each proposal with the
    # current portfolio criterion by criterion, using one standard error of
    # the paired difference as the only tolerance, and asks whether the
    # proposal is worse on none and better on at least one. There is no
    # number to put on a bar, so `score` stays null with caveat
    # `decision.not_scored` and these carry the reading instead:
    #
    #   outcome   "dominates" | "dominated" | "trade_off"
    #   better_on / worse_on   the criteria, in the engine's own words
    #   sentence  the engine's one-line summary of the trade
    #
    # Under a weighted mode (persona / fixed / goals) these are empty and
    # `score` carries the answer. Both are filled in from whichever mode
    # actually decided, never from a mode that did not.
    outcome: str = ""
    better_on: list[str] = field(default_factory=list)
    worse_on: list[str] = field(default_factory=list)
    sentence: str = ""
    # The criteria themselves, with their differences and standard errors.
    # `better_on` / `worse_on` stay as they are -- they are the summary a
    # sentence is built from; this is the evidence under it.
    rows: list[CriterionRow] = field(default_factory=list)

    # ---- the investor proposal's contract (PROPOSAL_FIELDS.md) ----------
    #
    # Which of the three portfolios this is. The proposal document keys every
    # figure on it, so without it the document can find nothing at all.
    kind: str = ""
    # The engine's own numbers, passed through unreshaped: `retirement`,
    # `backtest`, `day0`, `tax`. Deliberately plain dicts -- typing them here
    # would copy the engines' schema into ours for no gain, and these are
    # read by one document against a written contract, not by our own code.
    figures: dict[str, Any] = field(default_factory=dict)
    # The same criteria as `rows`, in the contract's own shape: plain numbers
    # rather than Quantity, because that is what the engine will emit when
    # comparison V31 lands and the document should not need changing then.
    criteria: list[dict[str, Any]] = field(default_factory=list)
    # When the switch pays for itself. BOTH of these live in the engine's
    # `paired_vs_ci` block, not at the top of the candidate -- reading them
    # from the wrong place left `break_even_age` null, and the client
    # document does not say "not available" for it: page 1 says the proposal
    # "never makes this back" and page 5 says "Never". A missing number was
    # printing as a false statement.
    break_even_age: float | None = None
    break_even_years: float | None = None
    # The headline tile: the median paired after-tax difference against the
    # current portfolio at the last age. Paired means path by path, which is
    # why it is not the difference of the two medians.
    wealth_vs_current_median: float | None = None
    # The break-even chart: proposal minus current, after tax, by age. It
    # crosses zero at `break_even_age`.
    wealth_difference_by_age: dict[str, Any] = field(default_factory=dict)
    # Everything else the engine measured pair-wise: the p10/p90 of that
    # difference, the share of paths the proposal wins, the tax difference.
    paired_vs_ci: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Decision:
    """The single answer: which portfolio, and how sure.

    `verdict` is the engine's own word (keep / switch). `winner` names the
    portfolio; `margin` is how far clear it is of the decision line, which for
    a proposal means the current portfolio's score plus an incumbency hurdle:
    a move must be better by enough to be worth making, not merely better.
    """
    verdict: str
    winner_id: str
    winner_label: str
    margin: Quantity
    hurdle: Quantity
    reason: str = ""
    # Each mode decides independently; agreement between them IS the
    # confidence, so all three are carried rather than just the one that won.
    mode: str = ""
    per_mode: dict[str, str] = field(default_factory=dict)
    confidence: str = ""
    modes_agreeing: str = ""
    clearance_points: Quantity = field(
        default_factory=lambda: Quantity.unknown("decision.not_scored"))


@dataclass(frozen=True)
class DecisionSet:
    decision: Decision | None = None
    scorecard: list[Scorecard] = field(default_factory=list)
    status: Literal["ok", "partial", "unavailable"] = "unavailable"
    engine_version: str = ""
    # What the back-test and projection were run on, so a reader can see which
    # tax engine produced these numbers rather than assume ours.
    provenance: dict[str, Any] = field(default_factory=dict)
    # What the run was actually computed with: paths, last age, how many
    # seeds and on what basis, the back-test window, the deciding mode. The
    # investor proposal's "Assumptions and data" block is written from this.
    # Separate from `provenance`, which names the ENGINES rather than the
    # settings they were given.
    settings: dict[str, Any] = field(default_factory=dict)
    # The engine's own sentences about the decision: `headline`, `why[]`,
    # `gives_up[]`, `watch[]`. Built from the numbers by the engine, so they
    # can never disagree with the table beneath them -- which is exactly the
    # risk of writing them on our side.
    narrative: dict[str, Any] = field(default_factory=dict)
    # How the engines rebalanced, in words, for the assumptions block.
    rebalancing_rule: str = ""
    reasons: list[Reason] = field(default_factory=list)
    seconds: float = 0.0


@dataclass(frozen=True)
class Capabilities:
    name: str
    version: str
    healthy: bool
    # False means the core may show a time-based estimate and must label it.
    supports_progress: bool = False
    supports_cancel: bool = True
    typical_seconds: int = 60
    max_seconds: int = 3600
    # [(stage, share of wall clock)], used only when supports_progress is False.
    stage_model: Sequence[tuple[str, float]] = ()
    health_reasons: list[Reason] = field(default_factory=list)


@dataclass(frozen=True)
class Request:
    run_id: str
    persona: dict
    ci: dict
    proposals: list[dict] = field(default_factory=list)
    mode: Literal["quick", "full"] = "full"
    # Not used by the optimiser itself, which does not project. Carried so
    # the e2e adapter can write it beside stage A's inputs, where the arm
    # that runs later reads it -- one run, one answer to "what does this
    # client spend?" (RE-172).
    spending_mode: str = "withdrawal_rate"


@dataclass(frozen=True)
class Handle:
    """Opaque to the core, but it MUST survive a JSON round trip: the store
    writes it to disk so a job can be reconciled after the server restarts."""
    adapter: str
    run_id: str
    workdir: str
    state: dict = field(default_factory=dict)

    def json(self) -> dict:
        return asdict(self)


class EngineError(Exception):
    """The only exception allowed to cross this boundary."""

    def __init__(self, code: str, reason: Reason, retryable: bool = False):
        super().__init__(code)
        self.code = code
        self.reason = reason
        self.retryable = retryable


# Error codes an adapter may raise. Anything else is a bug in the adapter.
INPUT_INVALID = "input_invalid"
INFEASIBLE = "infeasible"
TIMEOUT = "timeout"
CANCELLED = "cancelled"
ENGINE_UNAVAILABLE = "engine_unavailable"
ENGINE_INTERNAL = "engine_internal"


@runtime_checkable
class Optimiser(Protocol):
    """Four verbs, deliberately synchronous: a replacement team should not
    have to learn asyncio. The worker runs them in a thread.

    start/poll/collect rather than one blocking call, because a blocking call
    cannot be cancelled, cannot report progress, and cannot survive a restart.
    This shape works unchanged for a subprocess, a thread, a remote HTTP
    optimiser or a cloud batch job.
    """

    def capabilities(self) -> Capabilities: ...
    def start(self, req: Request, workdir: Path) -> Handle: ...
    def poll(self, handle: Handle) -> Progress: ...
    def collect(self, handle: Handle) -> Result: ...
    def cancel(self, handle: Handle) -> None: ...


@dataclass(frozen=True)
class ProjectionRequest:
    """Every portfolio of one client, to be run through one set of paths.

    `portfolios` is {candidate id: a CI-shaped portfolio}. The current
    investment is one of them, so it is measured the same way as the
    proposals rather than by a separate route.
    """
    run_id: str
    persona: dict
    portfolios: dict[str, dict]
    paths: int = 200
    seed: int = 1
    # int, or "auto" = the later of 100 and the client's mortality
    # horizon H (the shared horizon rule; see config._last_age).
    last_age: int | str = 100
    # Which of the persona's two spending figures the engine is to act on
    # (RE-172). "withdrawal_rate" spends `rate x wealth` and only reports
    # income_need; "income_need" spends the stated yearly amount and never
    # reads the rate. The default matches the engine's own, so an adapter
    # that ignores this keeps behaving exactly as it did.
    spending_mode: str = "withdrawal_rate"


@runtime_checkable
class Projector(Protocol):
    """The same four verbs as `Optimiser`, for the same reasons.

    Separate from `Optimiser` because it answers a different question --
    "what becomes of this portfolio" rather than "what should this portfolio
    be" -- and because either can be replaced without the other.
    """

    def capabilities(self) -> Capabilities: ...
    def start(self, req: ProjectionRequest, workdir: Path) -> Handle: ...
    def poll(self, handle: Handle) -> Progress: ...
    def collect(self, handle: Handle) -> ProjectionSet: ...
    def cancel(self, handle: Handle) -> None: ...


@dataclass(frozen=True)
class DecisionRequest:
    """A client, their current portfolio, and the shortlist to decide between.

    `proposals` is the engine's own vocabulary on purpose: each is
    {"label", "record", "plan"} or {"label", "weights"} or
    {"label", "advisor_model": true}. The adapter builds them; nothing above
    the port needs to know the difference.
    """
    run_id: str
    persona: dict
    ci: dict
    proposals: list[dict] = field(default_factory=list)
    paths: int = 500
    seed: int = 20261120
    last_age: int | str = 95
    mode: str = "persona"
    # As ProjectionRequest. The decision runs its own projections inside the
    # comparison, so the two stages of one run must be told the same thing or
    # they answer about different clients.
    spending_mode: str = "withdrawal_rate"


@runtime_checkable
class Decider(Protocol):
    """The last stage: many candidates in, one recommendation out.

    Separate from `Optimiser` (which builds portfolios) and `Projector` (which
    says what becomes of one). This one chooses, and says how sure it is.
    """

    def capabilities(self) -> Capabilities: ...
    def start(self, req: DecisionRequest, workdir: Path) -> Handle: ...
    def poll(self, handle: Handle) -> Progress: ...
    def collect(self, handle: Handle) -> DecisionSet: ...
    def cancel(self, handle: Handle) -> None: ...

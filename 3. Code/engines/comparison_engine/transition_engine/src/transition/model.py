"""Normalise (CI record, PI weights, persona, config) into the arrays the solver and the evaluator share.

What is IN the base (the 100% the PI weights apply to): movable holdings of in_scope, transferable accounts (after the MOVES have been applied; see moves.py).
What is OUT of the base (kept as is, reported, never touched): held_away / restricted accounts; deferred annuities unless a surrender BRANCH is asked for (engine.cost(annuity=...),
then their proceeds join the base; exchanges are moves); employer plans unless a rollover move is given (in kind, or liquidate-and-roll when the plan is not transferable in kind);
accounts not transferable in kind; unsellable or locked holdings; holdings whose product has no cost row. The RMD of an in-base IRA is taken before the base is built (rmd.py).
(constraints 1, 2; decisions D42, D57, D58, D66-D68)
"""
import dataclasses
import datetime as dt
from dataclasses import dataclass, field

from . import annuity_exit as _annuity_exit
from . import collectibles as _collectibles
from .costs import CASH, CostBook, split_flags
from .taxmodel import Events, TaxParams, baseline_from_persona

ANNUITY_TYPES = {"fixed_annuity", "variable_annuity", "income_annuity", "indexed_annuity"}        # indexed_annuity: fixed_indexed / index_linked contracts of the final CI schema (15 Nov)
PLAN_TYPES = {"plan_401k_traditional", "plan_401k_roth", "plan_403b", "plan_457b_governmental", "plan_457b_nongovernmental"}


@dataclass
class Config:
    scenario: str = "base"                 # favours | base | against
    unknown_basis_ratio: float = 0.70      # ASSUMPTION (Q8 default): basis = 70% of value when a taxable lot's basis is unknown; flagged every time
    unknown_acq_long_term: bool = True     # ASSUMPTION: unknown acquisition date treated as long-term; flagged
    min_trade: float = 1.0                 # dollars below which a trade is treated as dust and removed
    use_outside_cash_for_tax: bool = False # user 14 Nov: NO outside cash, tax comes out of the investable portfolio. True = the old path (persona.liquidity.cash_available_for_taxes pays first)
    free_withdrawal_unknown: float = 0.0   # share of an annuity assumed free of surrender charge when the CI does not say (leans AGAINST the transition): base and against
    free_withdrawal_favours: float = 0.10  # R4 band: the favours case uses the standard 10% penalty-free share of all six catalogue products
    basis_favours: float = 1.0             # R4 band: an UNKNOWN basis (annuity investment in contract, taxable lot) is 100% of value in the favours case (no gain)...
    basis_against: float = 0.0             #...and 0% in the against case (the whole value is gain); base = unknown_basis_ratio
    pi_tolerance_weight: float = 2e-4      # ASSUMPTION (open question Q4): a product may deviate from its PI weight by max(this x value, pi_tolerance_usd)
    pi_tolerance_usd: float = 100.0        #...so rounding/fee dust does not trigger a trade; the achieved deviation is reported
    milp: bool = True                      # exact fixed trade charges (binaries); False = LP relaxation (fast, then repriced exactly)
    roth_last_price: float = 10.0          # D63 "taxable first, then a pre-tax distribution, Roth LAST": a solver-only price per dollar of Roth cash used to pay tax (never in the ledger). 10 = a strict order (the Roth pays only when nothing else can). An IRA distribution that pays tax on itself costs t/(1-t) per dollar of tax due (0.75 at a 43% marginal rate): at a price of 0.5 the Roth wins above a ~33% marginal rate (seed 9029: ledger $126 against $220,220). The user decides (Q47)
    full_band_pass: bool = True            # ON by default since 14 Nov (user: 'do whatever helps in saving cost', no latency budget now; D101). Measured on 870 generated PI rows when it was off: it doubles the median latency, 0.08 -> 0.16 s, and saves $70 in total, the worst row $28. Set False for speed. A second stage-1 run at the FULL PI band next to the (faster, more robust) margin run; costs about one more stage 1, finds a cheaper plan on a minority of hard cases
    stage2_reuse_pattern: bool = True      # stage 2 first reuses stage 1's trade-charge pattern (an LP: milliseconds) and frees the pattern only if that is infeasible; the free MILP over the charge pattern was the whole latency tail
    time_budget: float = 6.0              # seconds of MILP time per solve call IN TOTAL (6 s since 15 Nov, was 12: D112, a realistic latency cap; a hard cap on latency: after it, each further solve gets at most 0.5 s and the best incumbent is used). Machine dependent.
    report_roth_order: bool = True         # D115 (Q47, user: 'let the optimiser choose'): when the Roth could pay a tax earlier than D63 allows, ALSO price that order and report both; the returned plan stays the strict D63 order
    auto_ban: bool = True                  # D119 (ON by default: the user asked for no misses): after the solver's pick, forbid in turn each of the `deep_cells` (4) traded cells with the largest fixed charge against its proceeds (sales and purchases) and re-solve, keeping any exactly cheaper plan (time cap max(2 s, 0.4 x time_budget)). Costs about +0.25 s per PI on average and found $8 on 2 of 299 fresh clients that the earlier ratio filter (charge >= 0.25% of the proceeds) skipped. auto_ban=False is the fast path
    deep_search: bool = False              # D119: the DEEP layer: forbid each expensive traded cell in turn, re-solve everything and keep a cheaper plan (seconds per try; the dashboard's test runs and a client who asks for the most accurate answer turn it on)
    deep_cells: int = 4
    deep_time: float = 20.0
    blind_pass: bool = False                # D119 (OFF by default: on 80 generated cases it found nothing the merge search did not, and cost 6% more time; ON in the 'maximum accuracy' mode): one more proposal from a MILP that ignores the tax (it keeps the fixed-charge structure the tax tangents can hide); stage 2 prices it exactly
    relinearize: bool = False               # D119 (OFF by default, see blind_pass; ON in the 'maximum accuracy' mode): after the first proposals, linearise the tax AT the best exact plan and propose again (the tax bends; the MILP's belief about a plan can be far from its exact price)
    relinearize_rounds: int = 2
    merge_search: bool = True              # D115: after the solver's pick, try selling a product from FEWER accounts (one fixed trade charge per sold cell) and keep any exactly-cheaper plan
    descent_search: bool = True           # D133: after the lot search, a descent on the plan's sales priced exactly (scale all / one cell, move dollars between a product's gain and loss lots): the tax bends where the solver's straight lines cannot see
    lot_search: bool = True               # D114: after the solver's pick, try other LOT ORDERS inside each partly sold product and keep any exactly-cheaper plan (the tax bends, so the straight-line solver can pick the wrong lot)
    progress: object = None                # optional callable fn(stage, **info): live progress events at the stage boundaries (progress.py); never changes a result
    time_limit: float = 4.0                # seconds per MILP solve (the best incumbent is used when it is reached: stage 2 re-prices every candidate exactly)
    stage2_gap: float = 1e-6               # relative MIP gap of the exact re-pricing (objective is in dollars; 1e-9 made 25+ products take tens of seconds)
    stage1_gap: float = 1e-4               # relative MIP gap of the stage-1 proposer (stage 2 re-prices exactly, so a tiny gap buys nothing); 1e-7 was far too tight for many products
    presolve: object = None                # D141 (stress round 2): HiGHS's PRESOLVE segfaults (a native crash, signal 11, which no try/except can catch) on some stage-1 models with scipy 1.18.1 (8 of 233,580 clients; deterministic; the same models solve with presolve off). None = automatic: presolve OFF below $100 million of portfolio value (19,102 paired clients: the same cost within $0.50 on 99.7%, median latency +0.11 s, no crash), ON above it (a few clients of $100 million to $1 billion were priced only with it). True / False = forced
    rescale_above_usd: float = 1.0e8       # D149: above this portfolio value the MILP is solved in scaled units (S = value / this); 0 = never (the engine of 16 Nov, for comparison). Below it nothing changes
    time_budget_auto: bool = True         # D153 (user, 17 Nov: 'it should'): clients with many lots get a longer MILP budget (see auto_time); never lowers an explicit setting. The gateway turns it off when the request sets time_budget or time_limit itself
    rescue_fixed_point: bool = True       # D147: when the stage-2 tax fixed point does not settle, freeze the solver's choices and bisect on the assumed tax (False = the engine of 16 Nov, for comparison)
    baseline_override: dict = None
    annuity_surrender: bool = False      # legacy path: surrender transitionable annuities into the base. DEFAULT OFF: annuities only move annuity -> annuity, by an explicit move (user, 14 Nov)
    annuitised_unknown_as: str = "not_movable"  # R3: `annuitised` = null -> "not_movable" (not surrenderable, not exchangeable, flagged needs_input; Q&A 43) | "accumulating" (the disclosed alternative)
    placement: str = "household"          #  (trial): "household" =: a portfolio record is read as household proportions and the engine places them; "follow_record" = each account's own mix of the record is the target
    collectibles: bool = True              # D155: apply the 28% cap to long-term gains on collectibles (False = the engine of 17 Nov, for comparison)
    collectible_levels: tuple = ("documented", "product_type_only")    # D155: which evidence levels of reference/collectibles_tags.json count when the CI is silent (tax_flags.collectible = null)
    tax_audit: object = None               # D92: a provider for the tax-engine AUDIT (taxaudit.py); reports a difference, never changes a decision
    annuity_synth: bool = True             #  (29 Nov 2026, the lead's order): use the SYNTHETIC annuity package (synth_link.py) for annuity exit terms the CI lacks (default by contract type, bonus recapture, MVA, rider forfeit); inert when the package is not configured
    validate_intake: bool = True           # R1: reject an illegal CI (schema + rules.check) in prepare. Off only for a caller that has already validated the record (it is a speed switch, not a policy one)


def unknown_free(cfg):
    """free-withdrawal share used when the CI does not give one: favours 10% / base 0% / against 0% (R4)"""
    return cfg.free_withdrawal_favours if cfg.scenario == "favours" else cfg.free_withdrawal_unknown


def unknown_basis(cfg):
    """basis as a share of value used when the CI does not give one: favours 100% / base 70% / against 0% (R4)"""
    return {"favours": cfg.basis_favours, "base": cfg.unknown_basis_ratio, "against": cfg.basis_against}[cfg.scenario]


def contract_flags(fa, hid, action, counted=False, rider_reported=False):
    """R5: things a surrender or an exchange can cost that the CI gives no amount for. FLAGGED, never costed, never zero-and-silent (spec section 3).
    bonus recapture: the insurer takes back a purchase bonus on an early exit (true, or unknown = null). Forfeited guarantee: an income rider or guaranteed payout is lost when the
    contract is broken; that is value, not a one-off cost, so it is for the back-test (the tax engine's own docs call it an economic benefit lost)."""
    out = []
    br = fa.get("bonus_recapture")
    pb, inv_ = fa.get("premium_bonus_rate"), fa.get("investment_in_contract")
    upto = (" (the bonus was %.2f%% of the premium, up to about $%.0f of the investment in contract; the vesting schedule is not in the CI)" % (100 * pb, pb * inv_)) if (pb is not None and inv_ is not None) else ""
    if counted:
        pass                                            #  T2: the bonus recapture is counted (the caller adds its own flag), so no "unpriced" flag
    elif br is True:
        out.append("unpriced:bonus recapture may apply to the %s of %s (the CI says true; no amount in the CI): the insurer can take back a purchase bonus%s, the cost is NOT counted" % (action, hid, upto))
    elif br is None:
        out.append("unpriced:bonus recapture is unknown for %s (null in the CI): a %s may trigger it, the cost is NOT counted" % (hid, action))
    rider = (fa.get("annual_charges") or {}).get("rider")
    if (fa.get("income_rider_value") or 0) > 0 or fa.get("guaranteed_payout_rate") is not None or (rider or 0) > 0:
        bits = []
        if fa.get("income_rider_value") is not None:
            bits.append("income rider value $%.0f" % fa["income_rider_value"])
        if fa.get("guaranteed_payout_rate") is not None:
            bits.append("guaranteed payout rate %.2f%%" % (100 * fa["guaranteed_payout_rate"]))
        if rider:
            bits.append("rider charge %.2f%% a year" % (100 * rider))
        if fa.get("rider_rollup_rate") is not None:
            bits.append("rider roll-up %.2f%% a year" % (100 * fa["rider_rollup_rate"]))
        if rider_reported:                              #  T3: the value given up is reported in `value_given_up` next to the cost (never inside it, D68)
            out.append("info:forfeited guarantee: %s is lost by the %s of %s (%s); its value is reported in value_given_up (synthetic estimate), not added to the transition cost" % ("the rider / guaranteed payout", action, hid, ", ".join(bits)))
        else:
            out.append("unpriced:forfeited guarantee: %s is lost by the %s of %s (%s); a value loss for the back-test, not a transition cost, NOT counted" % ("the rider / guaranteed payout", action, hid, ", ".join(bits)))
    if fa.get("annuity_type") in ("fixed_indexed", "index_linked"):
        out.append("info:%s is an indexed annuity (%s): its return is NOT modelled from data (client-supplied terms), it only has an exit price here" % (hid, fa["annuity_type"]))
        out.append("unpriced:a %s of the indexed annuity %s before the end of its crediting term may forfeit interim index credits and any buffer / floor protection; the insurer's interim value is NOT modelled (see the range flag; the CI field interim_surrender_value takes the insurer's quote), NOT counted unless a quote is given" % (action, hid))
    return out


def band_text(what, cfg, fav, base, ag):
    return "band:%s: favours %.0f%% / base %.0f%% / against %.0f%%" % (what, 100 * fav, 100 * base, 100 * ag)


@dataclass
class Acct:
    aid: str
    typ: str
    bucket: str
    owner: str
    value: float
    taxable: bool
    virtual: bool = False
    other_firm: bool = False
    retirement: bool = False
    advisory_rate: float = None
    taxable_share: float = 1.0      # share of a DISTRIBUTION from this account that is taxable: 1 - the owner's Form 8606 ratio for a traditional IRA, 1 elsewhere


@dataclass
class Lot:
    lid: str
    hid: str
    acct: int
    sym: str
    v: float
    basis_ratio: float      # basis / value (1.0 for non-taxable accounts: no gain)
    taxable: bool
    long_term: bool
    exit_rate: float
    free_pct: float
    flags: list = field(default_factory=list)
    ptype: str = ""
    src: tuple = None       # (account dict, holding dict, lot dict) of the CI the lot came from (post-transition record)
    collectible: bool = False    # D155: the holding is a collectible for tax (the CI says so, or our explicit list does: a flagged team assumption); a long-term gain on it is taxed at the ordinary rate capped at 28%


@dataclass
class AnnOpt:
    hid: str
    aid: str
    v: float
    qualified: bool
    basis: float
    charge: float
    gain_after_charge: float
    penalty_base: float
    dest: int
    flags: list = field(default_factory=list)
    # R6 (partial surrender). `v` is the amount that LEAVES the contract in this branch (the whole value when frac = 1); the fields below keep what is needed to re-derive it for a fraction.
    full_v: float = 0.0         # the contract's current value
    frac: float = 1.0
    rate: float = 0.0           # surrender-charge rate on the valuation date
    free: float = 0.0           # penalty-free share of the CURRENT value
    young: bool = False         # under 59.5 (10% additional tax on the taxable part)
    inv_known: bool = True      # False: the basis is the scenario's default, the record keeps it unknown
    bonus_rate: float = 0.0     #  T2: bonus recapture as a share of the amount that leaves the contract (synthetic package; 0 without it)
    mva_factor: float = 0.0     #  T4: market value adjustment as a share of the amount above the free share (+ credit limited to the surrender charge, - cost)
    given_up: object = None     #  T3: value of a forfeited income rider, reported beside the cost, never added to it (D68)
    quote: object = None        #: the insurer's QUOTED cash surrender value when the CI gives one (it replaces the schedule estimate: charge = value - quote), else None
    interim: object = None      #: inside an index crediting term, the RANGE of the amount received {base, low, high, index_return, credit, term_start,...}, reported beside the cost, never inside it


@dataclass
class Problem:
    accounts: list
    lots: list
    annuities: list
    out_of_base: list
    pi: dict
    cost: CostBook
    tp: TaxParams
    base: object
    cfg: Config
    valuation_date: str
    cash_avail: float
    flags: list
    acct_fixed: dict            # account index -> fixed account cost (transfer / termination), with rule id
    ci_id: str = ""
    persona_id: str = ""
    move_events: object = None      # tax events of the MOVES (conversion income...): already in the baseline stack of every weights call
    moves_tax: dict = None          # tax of the moves alone (components); a fixed cash due the weights stage funds
    acct_src: list = None           # CI account dict of every base account index (None for virtual accounts)
    ci_after: dict = None           # the CI after the moves (what the weights stage trades)
    moves_result: object = None
    acct_outflow: dict = None       # account index -> dollars that LEAVE the portfolio as a fixed, non-cost outflow (D113: the premium of a new annuity bought from that taxable account)
    base_pre: object = None         # D151: the baseline BEFORE the moves (with the RMD): the IRMAA information line compares the income with and without the transition
    medicare_persons: int = 0       # D151: people of the return aged 63 or more (on Medicare when this year's income sets the premium)
    pi_accounts: dict = None        #: placement=follow_record only: account index -> {product: share of THAT account's value after the plan}; None = household targets 

    @property
    def v_base(self):
        return sum(l.v for l in self.lots)

    @property
    def outflow_total(self):
        return sum((self.acct_outflow or {}).values())


class Infeasible(Exception):
    pass


class SolverTimeout(Infeasible):
    """the time limit was reached with no plan found: the PI may well be feasible (status 'solver_timeout', never 'infeasible'); results that hit the limit depend on the machine"""


def pi_weights(pi):
    """accept {'weights': {...}} (placement free) or a CI-schema record (proportions by ticker). Returns {sym: weight} summing to 1."""
    if "weights" in pi:
        w = dict(pi["weights"])
        if "cash_weight" in pi:
            w[CASH] = w.get(CASH, 0.0) + pi["cash_weight"]
    elif "accounts" in pi:
        w = {}
        for a in pi["accounts"]:
            for h in a["holdings"]:
                sym = h["product_ref"]["ticker"] or (CASH if h["product_type"] in ("bank_deposit", "cd") else None)
                if sym is None:
                    raise Infeasible("PI holding without a ticker: " + h["holding_id"])
                w[sym] = w.get(sym, 0.0) + h["market_value"]
    else:
        raise Infeasible("PI must be {'weights': {...}} or a CI-schema record")
    bad = []
    for k, v in w.items():
        try:
            fv = float(v)
        except (TypeError, ValueError):
            bad.append("%s=%r (not a number)" % (k, v))
            continue
        if fv != fv or fv in (float("inf"), float("-inf")):
            bad.append("%s=%r (not finite)" % (k, v))
        elif fv < 0:
            bad.append("%s=%g (negative: a short position cannot be proposed)" % (k, fv))
    if bad:
        raise Infeasible("PI weights refused: " + "; ".join(bad[:6]))                  # a negative weight used to be DROPPED silently (found by the scenario catalogue); a bad weight is a refusal with the product named
    w = {k: float(v) for k, v in w.items() if v and float(v) > 0}
    tot = sum(w.values())
    if tot <= 0:
        raise Infeasible("PI weights sum to zero")
    return {k: v / tot for k, v in w.items()}


def _long_term(acq, val, cfg):
    if acq is None:
        return cfg.unknown_acq_long_term, True
    return dt.date.fromisoformat(val) > _anniversary(dt.date.fromisoformat(acq)), False          # held MORE than a year: the sale date is after the first anniversary (a lot bought on 29 Feb has its anniversary on 28 Feb)


def _anniversary(d):
    try:
        return d.replace(year=d.year + 1)
    except ValueError:
        return d.replace(year=d.year + 1, day=28)


def auto_time(n_lots):
    """D153: (time_budget, time_limit) in seconds for a client with this many tax lots. Measured on 280 stored clients of 180 to 850 lots, 4 budgets (cluster job bc1, 17 Nov):
    6 s left 32 of 280 unpriced (solver_timeout), 12 s left 8, 20 s left 3, 40 s left 0 (and the cheapest plan in 275 of 279). Below 300 lots 6 s priced all 16 test clients; 300 to 599 lots: 12 s
    left 4 of 103 unpriced against 9 at 6 s; 600 lots or more: only 40 s left none (24 of 161 at 6 s, 5 at 12 s, 1 at 20 s). Machine dependent, like every budget."""
    if n_lots >= 600:
        return 40.0, 24.0
    if n_lots >= 300:
        return 12.0, 8.0
    return 6.0, 4.0


def build_state(ci, persona, cfg=None, cost=None, tp=None, move_events=None, moves_tax=None, baseline_add=0.0, ratios=None, purchases=None):
    cfg = cfg or Config()
    cost = cost or CostBook()
    tp = tp or TaxParams()
    val = ci["valuation_date"]
    base = baseline_from_persona(tp, persona, cfg.baseline_override)
    if baseline_add:                                   # income that is due whatever the client does (RMDs): part of the baseline, not of any cost
        base.ordinary += baseline_add
        from .retirement_exclusion import add_kinds as _add_kinds                                       # D166 (M-071): the RMD is `ira` income of the owner the moves recorded (else of no known owner)
        _by = dict(getattr(move_events, "rmd_taxable", None) or {})
        base.ret_streams = _add_kinds(base.ret_streams, {"ira": _by if abs(sum(_by.values()) - baseline_add) < 0.01 else baseline_add})
        base.flags.append("baseline includes the RMD income still to be taken this year ($%.2f)" % baseline_add)
    base_pre = dataclasses.replace(base)             # D151: the baseline BEFORE the moves (with the RMD): the IRMAA information line compares the income with and without the transition
    if move_events is not None:                       # the baseline stack of the weights stage already contains the moves' income (tax does not add across stages)
        base.ordinary += move_events.ordinary
        if getattr(move_events, "ret_kinds", None):                                               # D166 (M-071): the typed part of the income of the moves (the Roth conversion)
            from .retirement_exclusion import add_kinds as _add_kinds2
            base.ret_streams = _add_kinds2(base.ret_streams, move_events.ret_kinds)
        base.nii += move_events.nii_extra
        base.flags.append("baseline includes the income of the moves (conversion / annuity events)")
    flags = list(base.flags)
    w = {}
    accounts, lots, anns, oob, acct_fixed = [], [], [], [], {}
    cash_avail = (persona.get("liquidity") or {}).get("cash_available_for_taxes") or 0.0
    cash_unknown = "/liquidity/cash_available_for_taxes" in set(persona.get("unknown_fields", []))
    if cash_unknown:
        flags.append("range:cash_available_for_taxes unknown (counted as 0)")
    ann_raw = []
    n_unknown_basis = 0
    for a in ci["accounts"]:
        reason = None
        if a["scope"] != "in_scope":
            reason = a["scope"]
        elif a["account_type"] in PLAN_TYPES:
            reason = "employer plan: stays out of the base unless a rollover move is given (retention is the default; rollover needs a separation date)"
        elif a.get("transferable_in_kind") is False and a["account_type"] not in ("annuity_qualified", "annuity_nonqualified"):          # an annuity never moves in kind: its exits are surrender and 1035 exchange
            reason = "not_transferable_in_kind: kept as is (for an employer plan give a rollover move: it is liquidated and rolled)"
        if reason:
            oob.append({"account_id": a["account_id"], "value": a["value"], "reason": reason})
            continue
        if a.get("transferable_in_kind") is None:
            flags.append("assumed:transferable_in_kind unknown, treated as True (%s)" % a["account_id"])
        taxable = a["tax_bucket"] == "taxable"
        retirement = a["account_type"] in ("traditional_ira", "rollover_ira", "sep_ira", "simple_ira", "plan_401k_traditional", "plan_403b", "plan_457b_governmental",
                                           "plan_457b_nongovernmental", "roth_ira", "plan_401k_roth", "annuity_qualified")
        ai = None
        for h in a["holdings"]:
            ptype = h["product_type"]
            hv = h["market_value"]
            if ptype in ANNUITY_TYPES:
                ann_raw.append((a, h))
                continue
            sym = h["product_ref"]["ticker"] or (CASH if (ptype in ("bank_deposit", "cd") or h["product_ref"].get("catalog_id") == "CASH") else None)
            hreason = None
            if sym is None:
                hreason = "no ticker and not a deposit"
            elif not cost.known(sym):
                hreason = "product has no cost row: " + sym
            elif not h["liquidity"]["sellable"]:
                hreason = "not sellable"
            elif h["liquidity"]["lockup_end_date"] and h["liquidity"]["lockup_end_date"] > val:
                hreason = "locked until " + h["liquidity"]["lockup_end_date"]
            if hreason:
                oob.append({"account_id": a["account_id"], "holding_id": h["holding_id"], "value": hv, "reason": hreason})
                continue
            if ai is None:
                accounts.append(Acct(a["account_id"], a["account_type"], a["tax_bucket"], a["owner"], 0.0, taxable, False, bool(a.get("custodian_other_firm")), retirement,
                                     a["advisory_fee"]["rate"], 1.0 - ((ratios or {}).get(("primary" if a["owner"] not in ("primary", "spouse") else a["owner"])) or {}).get("ratio", 0.0)
                                     if a["account_type"] in ("traditional_ira", "rollover_ira", "sep_ira", "simple_ira") else 1.0))
                ai = len(accounts) - 1
            exit_rate, f1 = cost.exit_rate(h["exit_terms"], val, cfg.scenario)
            free = h["exit_terms"].get("free_withdrawal_pct")
            fl = split_flags(f1)
            if ptype == "cd":
                bk = (a["account_facts"].get("bank") or {})
                if bk.get("maturity_date") and bk["maturity_date"] > val and bk.get("early_withdrawal_penalty_months") and bk.get("rate"):
                    exit_rate = max(exit_rate, bk["rate"] * bk["early_withdrawal_penalty_months"] / 12.0)
                    fl.append("assumed:CD early-withdrawal penalty = rate x months/12 of the amount")
            is_coll, coll_flag = (False, None)
            if taxable and cfg.collectibles:
                is_coll, coll_flag = _collectibles.classify(h, sym, cfg.collectible_levels)
            for l in h["lots"]:
                if not taxable:
                    br, lt, bf = 1.0, True, False
                else:
                    lt, af = _long_term(l["acquisition_date"], val, cfg)
                    if af:
                        fl.append("assumed:acquisition date unknown (long-term)")
                    if l["basis_status"] == "known" and l["basis_total"] is not None and l["market_value"] > 0:
                        br, bf = l["basis_total"] / l["market_value"], False
                    else:
                        br, bf = unknown_basis(cfg), True
                        n_unknown_basis += 1
                        fl.append("range:basis unknown, %.0f%% of value assumed (%s)" % (100 * br, l["lot_id"]))
                    if sym == CASH:
                        br = 1.0
                lot_flags = list(fl) + ([coll_flag] if (coll_flag and lt) else [])
                lots.append(Lot(l["lot_id"], h["holding_id"], ai, sym, l["market_value"], br, taxable, lt, exit_rate, free or 0.0, lot_flags, ptype, (a, h, l), bool(is_coll)))
                accounts[ai].value += l["market_value"]
    if n_unknown_basis:
        flags.append(band_text("basis unknown on %d taxable lot(s), as a share of value" % n_unknown_basis, cfg, cfg.basis_favours, cfg.unknown_basis_ratio, cfg.basis_against))
    # ----- annuities: each deferred contract may be exited (full surrender) or kept out of the base; enumerated by the solver
    for a, h in ann_raw:
        fa = a["account_facts"].get("annuity") or {}
        hv = h["market_value"]
        unknown_ann = fa.get("annuitised") is None and h["product_type"] != "income_annuity"
        if unknown_ann and cfg.annuitised_unknown_as == "accumulating":
            flags.append("assumed:annuitised unknown for %s, treated as ACCUMULATING (the disclosed alternative, Config.annuitised_unknown_as); an annuitised contract cannot be surrendered or exchanged (Q&A 43)" % h["holding_id"])
        elif unknown_ann:
            flags.append("needs_input:annuitised unknown for %s: the contract is NOT surrendered or exchanged (an annuitised contract cannot be, Q&A 43); fill account_facts.annuity.annuitised" % h["holding_id"])
        if not cfg.annuity_surrender:
            oob.append({"account_id": a["account_id"], "holding_id": h["holding_id"], "value": hv, "reason": "annuity kept: annuities move only annuity -> annuity by an explicit move"})
            continue
        if fa.get("annuitised") or h["product_type"] == "income_annuity" or (unknown_ann and cfg.annuitised_unknown_as != "accumulating"):
            oob.append({"account_id": a["account_id"], "holding_id": h["holding_id"], "value": hv,
                        "reason": "annuitisation status unknown: not surrenderable (needs input, Q&A 43)" if unknown_ann else "annuitised or income annuity: not surrenderable (Q&A 43)"})
            continue
        if a["scope"] != "in_scope":                         # `transferable_in_kind` is NOT a test here: an annuity can never move in kind (found with the optimiser team's generator: all 137 generated annuities say False);
            oob.append({"account_id": a["account_id"], "holding_id": h["holding_id"], "value": hv, "reason": "annuity account out of scope"})        # it leaves by surrender (cash) or 1035 exchange, neither needs an in-kind transfer
            continue
        ax = _annuity_exit.terms(cost, cfg, a, h, fa, val, persona)                                     #: the CI's own terms, then the synthetic package's defaults, labelled
        rate, fl, free = ax["rate"], ax["flags"], ax["free"]
        if free is None:
            free = unknown_free(cfg)
            fl.append("assumed:free-withdrawal share unknown, %.0f%% applied (leans against the transition)" % (100 * free))
            fl.append(band_text("free-withdrawal share unknown for %s" % h["holding_id"], cfg, cfg.free_withdrawal_favours, cfg.free_withdrawal_unknown, cfg.free_withdrawal_unknown))
        else:
            fl.append("assumed:the free-withdrawal share is applied to a FULL surrender on current value (prior-anniversary value not in the record)")
        if h["exit_terms"].get("market_value_adjustment") and not ax["mva_factor"]:
            fl.append("range:market value adjustment may add or subtract, not costed")
        inv = fa.get("investment_in_contract")
        if inv is None:
            inv = unknown_basis(cfg) * hv
            fl.append("range:annuity investment in contract unknown, %.0f%% of value assumed" % (100 * unknown_basis(cfg)))
            fl.append(band_text("investment in contract unknown for %s, as a share of value" % h["holding_id"], cfg, cfg.basis_favours, cfg.unknown_basis_ratio, cfg.basis_against))
        bonus_rate = (ax["bonus_frac"] * inv / hv) if (ax["bonus_frac"] and hv > 0) else 0.0          #  T2: the recaptured bonus is a share of the PREMIUM (the investment in contract)
        charge = rate * max(0.0, hv - free * hv) + bonus_rate * hv - ax["mva_factor"] * max(0.0, hv - free * hv)
        quote_used, interim = None, None                                                               #  (CI 0.1.2): the insurer's quoted cash surrender value, else a range inside an index crediting term
        _q = fa.get("interim_surrender_value")
        if _q is not None:
            if 0 < float(_q) <= hv * (1 + 1e-9):
                quote_used = float(_q)
                fl.append("assumed:the insurer's QUOTED cash surrender value $%.2f (dated %s) is the amount received; it replaces the schedule estimate of $%.2f (charge = stated value - quote = $%.2f)" % (quote_used, fa.get("interim_value_date") or "date not stated", hv - charge, hv - quote_used))
                charge = hv - quote_used
                bonus_rate = 0.0                                                                  # the bonus recapture and the market value adjustment are INSIDE the insurer's quote
            else:
                fl.append("needs_input:the quoted cash surrender value %r of %s is not usable (zero, negative or ABOVE the stated contract value $%.2f): the schedule estimate is used; correct the stated value or the quote" % (_q, h["holding_id"], hv))
        elif ax.get("interim_credit"):
            _ic = ax["interim_credit"]
            _c = float(_ic["credit"])
            if abs(_c) > 1e-9:
                def _chg(v):
                    return rate * max(0.0, v - free * v) + bonus_rate * hv - ax["mva_factor"] * max(0.0, v - free * v)
                _lo_v, _hi_v = hv * (1.0 + min(_c, 0.0)), hv * (1.0 + max(_c, 0.0))
                interim = {"holding_id": h["holding_id"], "base": round(hv - charge, 2), "low": round(_lo_v - _chg(_lo_v), 2), "high": round(_hi_v - _chg(_hi_v), 2), "index_return": round(_ic["index_return"], 6),
                           "credit": round(_c, 6), "term_start": _ic["term_start"], "term_years": _ic["term_years"], "elapsed_years": _ic["elapsed_years"], "label": _annuity_exit.synth_link.LABEL,
                           "what": "amount received on a surrender inside a crediting term: the base is the stated value less the schedule charges; the range adds the credit the index has earned since the term start (or removes the loss beyond a buffer)"}
                fl.append("range:inside a crediting term the insurer's interim value is NOT modelled: the exit is priced on the stated value ($%.2f received); if the index move since %s (%+.1f%%, credit %+.1f%%) were recognised today the amount received would be $%.2f to $%.2f (reported in interim_range, not in the cost); a quote from the insurer (interim_surrender_value) replaces this"
                          % (interim["base"], _ic["term_start"], 100 * _ic["index_return"], 100 * _c, min(interim["low"], interim["high"]), max(interim["low"], interim["high"])))
            else:
                fl.append("info:inside a crediting term the insurer's interim value is not modelled; the index moved %+.1f%% since the term start (%s) and the contract's terms give no credit for that, so the stated value is the best estimate (no range); a quote from the insurer (interim_surrender_value) replaces it"
                          % (100 * _ic["index_return"], _ic["term_start"]))
        fl += contract_flags(fa, h["holding_id"], "surrender", counted=bool(bonus_rate), rider_reported=ax["given_up"] is not None)
        if bonus_rate:
            fl.append("assumed:bonus recapture COUNTED: %.2f%% of the premium is taken back (vesting by contract year, %s)" % (100 * ax["bonus_frac"], "synthetic (SYNTHETIC_ANNUITY_LONGEVITY v2.1)"))
        qualified = bool(fa.get("qualified"))
        gain = 0.0 if qualified else max(0.0, hv - charge - inv)
        age = base.age
        penalty_base = gain if (not qualified and age < 59.5) else 0.0
        anns.append(AnnOpt(h["holding_id"], a["account_id"], hv, qualified, inv, charge, gain, penalty_base, -1, fl, full_v=hv, rate=rate, free=free,
                           young=(not qualified and age < 59.5), inv_known=fa.get("investment_in_contract") is not None,
                           bonus_rate=bonus_rate, mva_factor=(0.0 if quote_used is not None else ax["mva_factor"]), given_up=ax["given_up"], quote=quote_used, interim=interim))
    # destination nodes for annuity proceeds: NQ -> a taxable account, qualified -> a pre-tax account (existing, else virtual)
    for an in anns:
        want_taxable = not an.qualified
        idx = next((i for i, x in enumerate(accounts) if (x.taxable if want_taxable else (x.bucket == "tax_deferred" and x.retirement and x.typ != "annuity_qualified"))), None)
        if idx is None:
            accounts.append(Acct("VIRTUAL_TAXABLE" if want_taxable else "VIRTUAL_ROLLOVER_IRA", "taxable_brokerage" if want_taxable else "rollover_ira",
                                 "taxable" if want_taxable else "tax_deferred", "primary", 0.0, want_taxable, True, False, not want_taxable))
            idx = len(accounts) - 1
            flags.append("assumed:annuity proceeds go to a new %s account" % accounts[idx].typ)
        an.dest = idx
    # fixed account costs: an outside-firm account moved to LPL pays the termination/transfer fee (PROXY, COSTS_V2 C03/C04)
    for i, x in enumerate(accounts):
        if x.other_firm and not x.virtual:
            rid = "C03" if x.retirement else "C04"
            acct_fixed[i] = (rid, cost.rule(rid, cfg.scenario) if cfg.scenario != "favours" else cost.rule(rid, "favours"))
    if not lots and not anns:
        raise Infeasible("nothing movable in the CI")
    by_id = {a["account_id"]: a for a in ci["accounts"]}
    acct_src = [by_id.get(x.aid) for x in accounts]
    outflow = {}
    for pu in purchases or []:                                                  # D113: the premium of an annuity bought from a taxable account leaves THAT account's cash
        idx = next((i for i, x in enumerate(accounts) if x.aid == pu["account_id"] and not x.virtual), None)
        if idx is None or not (accounts[idx].taxable or pu.get("kind") in ("income", "indexed")):       #  T6: a qualified income / indexed contract may be bought inside a pre-tax IRA that is in the base
            raise Infeasible("the annuity purchase is funded from %s, which is not a taxable account in the weight base" % pu["account_id"])
        outflow[idx] = outflow.get(idx, 0.0) + pu["amount"]
    if cfg.milp and cfg.time_budget_auto:
        tb_, tl_ = auto_time(len(lots))
        if tb_ > cfg.time_budget or tl_ > cfg.time_limit:
            cfg = dataclasses.replace(cfg, time_budget=max(cfg.time_budget, tb_), time_limit=max(cfg.time_limit, tl_))
            flags.append("info:time budget raised to %.0f s (%.0f s per solve) for %d tax lots (D153)" % (cfg.time_budget, cfg.time_limit, len(lots)))
    prob = Problem(accounts, lots, anns, oob, w, cost, tp, base, cfg, val, cash_avail, flags, acct_fixed, ci.get("ci_id", ""), persona.get("persona_id", ""),
                   move_events or Events(), moves_tax or {"total": 0.0}, acct_src, ci, acct_outflow=outflow or None)
    from . import irmaa as _irmaa
    prob.base_pre = base_pre
    try:
        prob.medicare_persons = _irmaa.persons_on_medicare(persona, base.fs)
    except Exception:                                # a persona without dates of birth (never a legal record) gets no IRMAA line, nothing else changes
        prob.medicare_persons = 0
    return prob                                      # (both are dataclass fields, so dataclasses.replace(P,...) keeps them)


def scaled_annuity(an, f):
    """R6: the exit of the FRACTION `f` of a contract in one action (spec section 5). f = 1 returns the contract unchanged (the full-surrender rule, to the cent).
    amount a = f x V; charge = rate x max(0, a - free x V); received = a - charge.
    non-qualified, f < 1: INCOME FIRST on the amount received (as the tax engine's annuity withdrawal): taxable = min(received, max(0, V - basis)); 10% additional tax under 59.5 on it.
    The remainder keeps value V - a and basis min(basis, V - a) (the basis is touched only once the gain is used up). A qualified contract: untaxed transfer to a rollover IRA.
    KNOWN JUMP: just below f = 1 the taxable amount is V - basis, at f = 1 it is V - charge - basis (the full-surrender rule), so it falls by the charge."""
    if f >= 1.0 - 1e-12:
        return an
    if not 0.0 < f < 1.0:
        raise Infeasible("fraction %r is outside (0, 1]" % (f,))
    a = f * an.full_v
    charge = an.charge * f if an.quote is not None else an.rate * max(0.0, a - an.free * an.full_v) + an.bonus_rate * a - an.mva_factor * max(0.0, a - an.free * an.full_v)       #: + bonus recapture, +/- MVA (both are 0 without the synthetic package)
    taxable = 0.0 if an.qualified else min(a - charge, max(0.0, an.full_v - an.basis))
    fl = [x for x in an.flags if "FULL surrender" not in x]
    fl.append("assumed:partial surrender of %.4g%% of the contract in ONE action: the free-withdrawal share is applied to the amount against the CURRENT value (prior-anniversary value not in the record)" % (100 * f))
    if not an.qualified:
        fl.append("info:partial surrender is taxed INCOME FIRST on the amount received (not pro rata); the basis of the remainder is untouched until the gain is used up. A FULL surrender uses received less basis, "
                  "so the taxable amount falls by the charge at fraction 1 (a known jump, not smoothed)")
    return dataclasses.replace(an, v=a, charge=charge, gain_after_charge=taxable, penalty_base=taxable if an.young else 0.0, frac=f, flags=fl)


def with_fractions(state, fracs):
    """attach the per-call surrender fractions {index in state.annuities: fraction} (cheap; the cached state is not touched)"""
    if not fracs:
        return state
    ann = [scaled_annuity(an, fracs[i]) if i in fracs else an for i, an in enumerate(state.annuities)]
    return dataclasses.replace(state, annuities=ann)


def with_pi(state, pi):
    """attach PI weights to a prepared state (cheap: no CI parsing). Validates the PI products."""
    w = pi_weights(pi)
    flags = list(state.flags)
    for s in w:
        if not state.cost.known(s):
            raise Infeasible("PI product not in the cost table: " + s)
        if not state.cost.tradable_in_sam(s):
            raise Infeasible("PI product cannot be held in LPL SAM / retirement accounts (cost table): " + s)
        flags += state.cost.flags_for(s)
    pa = None
    if isinstance(pi, dict) and pi.get("account_weights") is not None:
        pa = account_targets(state, w, pi["account_weights"])
    return dataclasses.replace(state, pi=w, flags=flags, pi_accounts=pa)


def account_targets(state, w, account_weights):
    """: {account id: {product: dollars in the record}} -> {account index: {product: share of that account}}.  Money cannot move between accounts, so the record can only be followed when each
    account holds, as a share of the whole, what it can hold: otherwise Infeasible, naming the account (never a silent re-placement). The limit is the one  already uses for a placement gap,
    max($100, 1% of the base); smaller differences are the records' own cost estimates, and each account's MIX is what the plan then reproduces."""
    why = "the record's account choices cannot be followed: "
    index = {a.aid: i for i, a in enumerate(state.accounts)}
    value = [sum(l.v for l in state.lots if l.acct == i) - (state.acct_outflow or {}).get(i, 0.0) for i in range(len(state.accounts))]
    recorded = {aid: sum(d.values()) for aid, d in account_weights.items()}
    foreign = sorted(aid for aid, v in recorded.items() if v > 1.0 and aid not in index)
    if foreign:
        raise Infeasible(why + "it holds money in %s, which the engine does not have among the accounts it adjusts (for example a new account)" % ", ".join(foreign))
    total, total_rec = sum(value), sum(recorded.values())
    if total <= 0 or total_rec <= 0:
        raise Infeasible(why + "nothing to compare")
    limit = max(100.0, 0.01 * total)
    out = {}
    for i, a in enumerate(state.accounts):
        rec = recorded.get(a.aid, 0.0)
        if value[i] <= 1.0 and rec <= 1.0:
            continue
        wanted = rec / total_rec * total
        if rec <= 1.0:                                                    # money on ONE side only is refused whatever the amount: there is no mix to follow
            raise Infeasible(why + "account %s holds $%.2f (after the engine's own moves) but the proposal puts nothing in it" % (a.aid, value[i]))
        if value[i] <= 1.0:
            raise Infeasible(why + "the proposal puts $%.2f in account %s, which holds nothing (after the engine's own moves)" % (wanted, a.aid))
        if abs(wanted - value[i]) > limit:
            raise Infeasible(why + "account %s would have to hold $%.2f and has $%.2f (difference $%.2f, limit $%.2f; amounts after the engine's own moves); money cannot move between accounts" % (a.aid, wanted, value[i], abs(wanted - value[i]), limit))
        shares = {s: v / rec for s, v in account_weights[a.aid].items() if v > 0}
        missing = sorted(set(shares) - set(w))
        if missing:
            raise Infeasible(why + "products of account %s are not among the proposal's products: %s" % (a.aid, ", ".join(missing)))
        out[i] = shares
    return out


def build(ci, pi, persona, cfg=None, cost=None, tp=None, move_events=None, moves_tax=None):
    return with_pi(build_state(ci, persona, cfg, cost, tp, move_events, moves_tax), pi)


def max_accuracy(**kw):
    """the 'maximum accuracy' Config (D119): every extra proposal and the deep layer on. Seconds per PI, not milliseconds; for a final answer, the dashboard's testing tab and a client who asks for it."""
    base = dict(relinearize=True, blind_pass=True, deep_search=True, deep_cells=4, deep_time=25.0, time_budget=40.0, time_limit=12.0)
    base.update(kw)
    return Config(**base)

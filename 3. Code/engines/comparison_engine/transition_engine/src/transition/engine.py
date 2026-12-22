"""Public API of the transition engine (two-call API, advisor reviews 2 and 5).

    prep = prepare(ci, persona, moves=[...], cfg=Config)     # ONCE per (CI, persona, moves): parses the CI, prices the MOVES, builds the moved state
    res  = cost(prep, {"weights": {ticker: w,...}})            # MANY times: one PI weight vector -> minimum-cost route, dollars, ledger, post-transition record

    transition_cost(ci, pi, persona, cfg, prepared=None, moves=None)   # convenience: prepare + cost in one call

MOVES (annuity exchange, rollover, Roth conversion) are decided by the caller/optimiser, are NOT searched, and are priced once; their tax is already in the
baseline stack of every cost call and is a fixed cash due that cost funds OUT OF THE PORTFOLIO (no outside cash unless Config says so). A different move set needs its own prepare.
The RMD still due this year is taken inside prepare (rmd.py). Deferred annuities are priced as BRANCHES: cost(prep, pi, annuity=...) / annuity_branches(prep, pi); the engine never
chooses a branch on cost. rank_annuity_targets helps the optimiser name an exchange target. Status 'solver_timeout' means no plan was found in time (NOT infeasible).
Result keys: `total_one_off_cost` = the WEIGHTS stage only (kept for compatibility); `moves_cost` = the moves (fees, charges, tax); `grand_total_cost` = both.
Immediate transition only (D04). The real tax engine is NOT called: one-off tax is computed here (D05).
"""
import dataclasses
import itertools
import time

from .annuity import AnnuityCatalog
from .costs import CostBook
from .evaluate import evaluate
from .progress import emit
from .events import build_transition_events
from .intake import reason_text, validate_ci
from .model import ANNUITY_TYPES, Config, Infeasible, SolverTimeout, build_state, unknown_free, with_fractions, with_pi
from .moves import MoveError, apply_moves
from .postrecord import build_record
from .solve import Plan, funding_accounts, solve
from .taxaudit import run_audit
from .taxmodel import TaxParams, baseline_from_persona


class Prepared:
    def __init__(self, cost=None, tp=None, catalog=None):
        self.cost = cost or CostBook()
        self.tp = tp or TaxParams()
        self.catalog = catalog or AnnuityCatalog()
        self.state = None
        self.moves_result = None
        self.ci = self.persona = self.cfg = None
        self.moves = []
        self.error = None
        self.intake_notes = []
        self._scn = {}
        self._mr = {}                       # scenario -> MovesResult (or the MoveError) of the moves priced under that scenario: lazily, only when a band is asked for

    def __getitem__(self, k):               # backward compatible with the earlier dict form: prep["cost"], prep["tp"]
        return {"cost": self.cost, "tp": self.tp, "catalog": self.catalog}[k]


def prepare(ci=None, persona=None, moves=None, cfg=None, tables=None):
    t = tables or Prepared()
    prep = Prepared(t.cost, t.tp, t.catalog)
    if ci is None:
        return prep
    cfg = cfg or Config()
    prep.ci, prep.persona, prep.cfg, prep.moves = ci, persona, cfg, moves or []
    emit(cfg, "prepare.start", n_accounts=len(ci.get("accounts", [])), n_moves=len(prep.moves))
    if cfg.validate_intake:                                   # R1: an ILLEGAL record is rejected with reasons; a legal null is handled below (default + band + flag)
        errs, prep.intake_notes = validate_ci(ci, persona)
        emit(cfg, "intake", ok=not errs, n_errors=len(errs), n_notes=len(prep.intake_notes))
        if errs:
            prep.error = {"status": "infeasible", "infeasible_reason": reason_text(errs), "intake_errors": errs, "flags": list(prep.intake_notes)}
            return prep
    try:
        base = baseline_from_persona(prep.tp, persona, cfg.baseline_override)
        prep.moves_result = apply_moves(ci, persona, prep.moves, prep.cost, prep.tp, base, cfg, prep.catalog)
        mr = prep.moves_result
        emit(cfg, "moves", applied=[m.get("type") for m in mr.applied if m.get("type") != "keep"], n_rmd=len(getattr(mr, "rmd_items", []) or []), moves_tax=round(mr.tax.get("total", 0.0), 2), moves_cost=round(mr.nontax_cost, 2))
        prep.state = build_state(mr.ci_after, persona, cfg, prep.cost, prep.tp, mr.events, mr.tax, mr.baseline_add, mr.ratios, mr.purchases)
        prep.state.moves_result = mr
        emit(cfg, "state", n_accounts=len(prep.state.accounts), n_lots=len(prep.state.lots), base_value=round(sum(l.v for l in prep.state.lots), 2), n_out_of_base=len(prep.state.out_of_base))
        prep._scn[cfg.scenario] = prep.state
        prep._mr[cfg.scenario] = mr
    except MoveError as e:
        prep.error = {"status": "infeasible", "infeasible_reason": "move refused: " + str(e), "move_errors": e.reasons}
    except Infeasible as e:
        prep.error = {"status": "infeasible", "infeasible_reason": str(e)}
    return prep


def _moves_for(prep, scn):
    """the MOVES priced under scenario `scn` (R4: the moves' own unknowns - an incomplete exit schedule, a missing free share or basis, the liquidation cost - are banded too).
    The prepare scenario is the one already priced; the others are priced once, on demand. A move legal in one scenario can be refused in another (its premium falls
    below a product minimum): that raises the MoveError."""
    if scn not in prep._mr:
        cfg2 = dataclasses.replace(prep.cfg, scenario=scn)
        base = baseline_from_persona(prep.tp, prep.persona, cfg2.baseline_override)
        try:
            prep._mr[scn] = apply_moves(prep.ci, prep.persona, prep.moves, prep.cost, prep.tp, base, cfg2, prep.catalog)
        except MoveError as e:
            prep._mr[scn] = e
    r = prep._mr[scn]
    if isinstance(r, MoveError):
        raise r
    return r


def _state_for(prep, scn, surrender=False):
    """the prepared state for a scenario; surrender=True is the state in which the deferred annuities are CANDIDATES for exit (their proceeds join the base)"""
    key = (scn, "ann") if surrender else scn
    if key not in prep._scn:
        cfg2 = Config(**{**prep.cfg.__dict__, "scenario": scn, "annuity_surrender": True if surrender else prep.cfg.annuity_surrender})
        mr = _moves_for(prep, scn)
        prep._scn[key] = build_state(mr.ci_after, prep.persona, cfg2, prep.cost, prep.tp, mr.events, mr.tax, mr.baseline_add, mr.ratios, mr.purchases)
        prep._scn[key].moves_result = mr
    return prep._scn[key]


def blocked_annuities(prep):
    """hid -> reason, for the contracts a move of this prepare has already acted on: they may NOT also be surrendered in a cost call (R7, D78: one contract, one action).
    The NEW contract an exchange created. (A partial exchange no longer exists: user 14 Nov, D89.)"""
    out = {}
    if prep.error or prep.moves_result is None:
        return out
    for nc in prep.moves_result.new_contracts:
        out[nc["holding_id"]] = "it is the new contract created by the 1035 exchange of %s in this move set: one contract, one action (D78)" % nc["source_holding_id"]
    for pu in getattr(prep.moves_result, "purchases", []):
        out[pu["holding_id"]] = "it is the new contract bought from %s in this move set: one contract, one action (D78, D113)" % pu["account_id"]
    return out


def surrenderable_annuities(prep):
    """hids of the deferred annuities the engine can price an exit for (not annuitised, in scope, transferable, not already acted on by a move)"""
    if prep.error:
        return []
    blocked = blocked_annuities(prep)
    return [an.hid for an in _state_for(prep, prep.cfg.scenario, True).annuities if an.hid not in blocked]


def _resolve_exit(prep, annuity, annuity_exit):
    """-> (surrender_state?, list of bool aligned with the state's annuities, {state index: fraction} for the PARTIAL exits).
    annuity: None/'keep' | 'surrender_all' | iterable of hids | {hid: bool}  (True = the whole contract; a fraction strictly between 0 and 1 is refused, D100)"""
    legacy = prep.cfg.annuity_surrender
    blocked = blocked_annuities(prep)
    state_hids = [an.hid for an in _state_for(prep, prep.cfg.scenario, True).annuities]          # the order the solver's flags follow
    if annuity_exit is not None:
        ex = list(annuity_exit)
        hit = [h for h, e in zip(state_hids, ex) if e and h in blocked]
        if hit:
            raise Infeasible("cannot surrender %s: %s" % (hit[0], blocked[hit[0]]))
        return (legacy or any(ex)), ex, {}
    hids = state_hids
    fracs = {}
    if annuity is None:
        annuity = "surrender_all" if legacy else "keep"
    if annuity == "keep":
        sel = set()
    elif annuity in ("surrender_all", "all"):
        sel = set(hids)
    elif isinstance(annuity, dict):
        sel = {h for h, v in annuity.items() if v}
        for h, v in annuity.items():
            if v is True or not v:
                continue
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0.0 <= float(v) <= 1.0:
                raise Infeasible("surrender fraction of %s must be True/False or 0 or 1, got %r" % (h, v))
            if 0.0 < float(v) < 1.0:
                raise Infeasible("a partial surrender (%s: %s) is not offered: the user removed it (D100); surrender the whole contract or keep it" % (h, v))
            if float(v) == 1.0:
                sel.add(h)
    else:
        sel = set(annuity)
    hit = sorted(sel & set(blocked))
    if hit:
        raise Infeasible("cannot surrender %s: %s%s" % (hit[0], blocked[hit[0]], " ('surrender_all' includes it: name the contracts to surrender instead)" if annuity in ("surrender_all", "all") or (annuity is None and legacy) else ""))
    unknown = sel - set(hids)
    if unknown:
        raise Infeasible("annuity exit asked for %s, which cannot be surrendered (not found, annuitised, annuitised status unknown, out of scope or not transferable); possible: %s" % (sorted(unknown), [h for h in hids if h not in blocked]))
    ex = [h in sel for h in (hids if (sel or legacy) else [])]
    return bool(sel) or legacy, ex, {i: fracs[h] for i, h in enumerate(hids) if h in fracs and sel}


def _kept_annuity_value(P, ann):
    """value of every deferred/income annuity holding that stays in the contract in this branch: all annuity holdings of the CI the weights stage saw, less what LEAVES the contracts
    (the whole value of a surrendered contract, the withdrawn part of a partly surrendered one). Counted by holding, never by a reason text."""
    held = sum(h["market_value"] for a in P.ci_after["accounts"] for h in a["holdings"] if h["product_type"] in ANNUITY_TYPES)
    return held - sum(an.v for an, e in zip(P.annuities, ann) if e)


def _dollars_by_product(res):
    out = {}
    for (a, s), v in res["post_positions"].items():
        out[s] = out.get(s, 0.0) + v
    return out


def cost(prep, pi, bands=True, record=False, product_meta=None, annuity_exit=None, annuity=None):
    """minimum-cost route for ONE weight vector. `annuity` chooses the BRANCH for the deferred annuities (a surrender never lowers the one-off cost, so the engine cannot choose it by
    cost: the optimiser compares branches after the back-test): None/'keep' (stay out of the base) | 'surrender_all' | iterable of hids | {hid: bool}. See annuity_branches."""
    t0 = time.time()
    if prep.error:
        return dict(prep.error)
    cfg = prep.cfg
    try:
        surr, ann, fracs = _resolve_exit(prep, annuity, annuity_exit)
        P = with_fractions(with_pi(_state_for(prep, cfg.scenario, True) if surr else prep.state, pi), fracs)
    except Infeasible as e:
        return {"status": "infeasible", "infeasible_reason": str(e)}
    if len(ann) != len(P.annuities):
        ann = (ann + [False] * len(P.annuities))[: len(P.annuities)]
    emit(cfg, "attach_pi", n_products=len(P.pi), n_lots=len(P.lots), n_accounts=len(P.accounts), annuity_surrendered=[a.hid for a, e in zip(P.annuities, ann) if e])
    M = max(prep.moves_result.tax["total"], 0.0)
    can = funding_accounts(P)
    by_b = {}
    for a in can:
        by_b[P.accounts[a].bucket] = by_b.get(P.accounts[a].bucket, 0.0) + P.accounts[a].value
    funds = (P.cash_avail if cfg.use_outside_cash_for_tax else 0.0) + sum(by_b.values()) - P.outflow_total          # the premium of a purchased annuity is not available for tax
    if M > funds + 1e-6:
        return {"status": "infeasible", "infeasible_reason": "the moves' tax $%.2f cannot be funded: the portfolio can give $%.2f (taxable $%.2f, pre-tax $%.2f, Roth $%.2f - Roth only from age 59.5; outside cash %s)"
                % (M, funds, by_b.get("taxable", 0.0), by_b.get("tax_deferred", 0.0), by_b.get("tax_free", 0.0), "$%.2f" % P.cash_avail if cfg.use_outside_cash_for_tax else "not used"),
                "flags": sorted(set(P.flags))}
    emit(cfg, "fundable", ok=True, moves_tax=round(M, 2), can_give=round(funds, 2))
    try:
        plan = solve(P, ann)
    except SolverTimeout as e:                       # NOT infeasible: the optimiser must not discard this PI as impossible
        return {"status": "solver_timeout", "infeasible_reason": str(e), "flags": sorted(set(P.flags))}
    except Infeasible as e:
        return {"status": "infeasible", "infeasible_reason": str(e) + _premium_note(P), "flags": sorted(set(P.flags))}
    emit(cfg, "solved", candidate=plan.meta.get("candidate"), polished=bool(plan.meta.get("polished")), solver=plan.meta.get("solver_stats"))
    base = evaluate(P, plan, irmaa=True)
    emit(cfg, "evaluated", checks={k: v for k, v in base["checks"].items() if isinstance(v, bool)}, total_one_off_cost=round(base["total_one_off_cost"], 2))
    mr = prep.moves_result
    moves_cost = mr.nontax_cost + mr.tax["total"]
    v_in_pi = P.v_base + sum(a.v for a, e in zip(P.annuities, ann) if e) - P.outflow_total
    ok = all(base["checks"].get(k, True) for k in ("conservation_ok", "pi_reached", "outside_cash_within_tax_paid", "no_loss_sale_with_rebuy", "tax_funded_by_the_portfolio"))
    out = {"status": "ok" if ok else "check_failed", "ci_id": P.ci_id, "persona_id": P.persona_id, "valuation_date": P.valuation_date, "tax_year": 2026, "scenario": cfg.scenario,
           "total_one_off_cost": base["total_one_off_cost"], "moves_cost": moves_cost, "grand_total_cost": base["total_one_off_cost"] + moves_cost,
           "cost_pct_of_base": base["total_one_off_cost"] / max(v_in_pi, 1e-9), "weights_base_value": v_in_pi,          # the dollars the weights were applied to in THIS branch (a surrendered contract's proceeds are in it)
           "net_value_after_costs": base["net_value_after_costs"], "dollars_by_product": _dollars_by_product(base),
           "by_category": base["by_category"], "ledger": base["ledger"], "checks": base["checks"], "carried_forward": base["carried_forward"], "irmaa_info": base.get("irmaa_info"),
           "outside_cash_used": base["outside_cash_used"], "out_of_base": P.out_of_base + [{"account_id": an.aid, "holding_id": an.hid, "value": an.v, "reason": "annuity kept in this branch"} for an, e in zip(P.annuities, ann) if not e]
                          + [{"account_id": an.aid, "holding_id": an.hid, "value": an.full_v - an.v, "reason": "remainder of a partly surrendered annuity (%.4g%% left the contract)" % (100 * an.frac)}
                             for an, e in zip(P.annuities, ann) if e and an.frac < 1.0],
           "annuity_branch": {"surrender": [an.hid for an, e in zip(P.annuities, ann) if e], "keep": [an.hid for an, e in zip(P.annuities, ann) if not e],
                              "fractions": {an.hid: an.frac for an, e in zip(P.annuities, ann) if e}},
           "value_given_up": [an.given_up for an, e in zip(P.annuities, ann) if e and an.given_up] + list(getattr(mr, "value_given_up", []) or []),     #  T3: what exiting a contract loses (an income rider), REPORTED beside the cost, never inside it (D68); synthetic estimate, [] without the package
           "interim_range": [an.interim for an, e in zip(P.annuities, ann) if e and an.interim],                #: the range of the amount received inside a crediting term, beside the cost, never inside it
           "kept_annuity_value": _kept_annuity_value(P, ann),
           "moves": {"applied": mr.applied, "purchases": mr.purchases, "ledger": mr.ledger, "nontax_cost": mr.nontax_cost, "tax": {k: v for k, v in mr.tax.items() if k != "flag"}, "new_contracts": mr.new_contracts, "flags": mr.flags},
           "plan": {"sells": {P.lots[i].lid: round(v, 4) for i, v in plan.sells.items()},
                    "buys": {"%s/%s" % (P.accounts[a].aid, s): round(v, 4) for (a, s), v in plan.buys.items()},
                    "annuity_exit": {an.hid: ex for an, ex in zip(P.annuities, plan.ann_exit)}, "funding": plan.meta.get("funding"), "fee_paid_from": plan.meta.get("fee_paid_from"),
                    "pretax_distribution": plan.meta.get("pretax_dist", 0.0), "pretax_taxable": plan.meta.get("pretax_taxable", plan.meta.get("pretax_dist", 0.0)), "tax_residual": plan.meta.get("tax_residual", 0.0), "candidate": plan.meta.get("candidate"), "fixed_point_trace": [list(t) for t in (plan.meta.get("fixed_point_trace") or [])][:20], "solver_stats": plan.meta.get("solver_stats"), "n_binaries": plan.meta.get("n_binaries"),
                    "polished": plan.meta.get("polished"), "funding_source_closed": plan.meta.get("funding_source_closed"), "polish_error": plan.meta.get("polish_error")},
           "flags": sorted(set(P.flags + mr.flags + prep.intake_notes + [x["flag"] for x in base["ledger"] if x["category"] == "flag"] + [f for l in P.lots for f in l.flags if f.startswith(("range:", "assumed:", "exit_"))])),
           "post_positions": {"%s/%s" % (P.accounts[a].aid, s): round(v, 4) for (a, s), v in base["post_positions"].items()}}
    exc = base["checks"].get("tax_withheld_excess_usd", 0.0)
    if abs(exc) > 0.01:                                                                              # never silent: the plan's response to the tax can jump, so no exact fixed point may exist
        out["flags"] = sorted(set(out["flags"] + ["info:the plan withholds $%.2f %s the tax due; the difference is %s the portfolio (not a cost, not in the ledger): bounded at $%.0f by the tax_funded_by_the_portfolio check" % (
            abs(exc), "more than" if exc > 0 else "less than", "refunded outside" if exc > 0 else "short", 5.0)]))
    ss_ = plan.meta.get("solver_stats") or {}
    if ss_.get("time_limit_hits") or ss_.get("budget_limited_solves"):
        out["flags"] = sorted(set(out["flags"] + ["info:the MILP time limit/budget was reached in %d solve(s) (%d budget-limited): the plan is the best found within it, NOT proven optimal (Config.time_limit %.0f s, time_budget %.0f s)" % (
            ss_.get("time_limit_hits", 0), ss_.get("budget_limited_solves", 0), cfg.time_limit, cfg.time_budget)]))
    if plan.meta.get("polished") is False:
        out["flags"] = sorted(set(out["flags"] + ["info:the plan could not be LP-polished (sub-dollar solver noise was dropped from it): the PI band is met within the evaluator's tolerance plus half a dollar per account"]))
    out["roth_order"] = _roth_order(prep, P, plan, ann, out, base)
    out["value_incl_kept_annuities"] = out["net_value_after_costs"] + out["kept_annuity_value"]      # comparable across annuity branches
    out["transition_events"] = build_transition_events(prep, P, plan, out)                         # R8: audit / cross-check view in the tax engine's event vocabulary (NOT for the annual run)
    if cfg.tax_audit is not None:                                                                      # AUDIT ONLY (D92): replays on another tax model, reports the difference, decides nothing
        tax_total_ = mr.tax["total"] + base["tax"]["total"]
        out["tax_audit"] = run_audit(cfg.tax_audit, out["transition_events"], prep.persona, None, {"total_one_off_tax": tax_total_, "moves_tax": mr.tax["total"], "by_category": {k: v for k, v in base["by_category"].items() if k.startswith("tax_")}})
    if record:
        tax_total = mr.tax["total"] + base["tax"]["total"]
        drop = out["grand_total_cost"] - tax_total + max(tax_total, 0.0) - base["outside_cash_used"] + max(base["checks"].get("tax_withheld_excess_usd", 0.0), 0.0)       # what actually left the portfolio (a refund arrives outside it; a small over-withholding comes back outside too, so it has left it as well)
        out["post_transition_record"] = build_record(P, plan, product_meta, prep.persona, expected_drop=drop + abs(base["checks"].get("conservation_gap_usd", 0.0)))          # + the (cents) of noise dropped from the plan, already inside the conservation check
    if record:
        emit(cfg, "record", valid=True)
    if bands:
        emit(cfg, "bands.start")
        _add_bands(prep, P, plan, pi, ann, surr, fracs, out, base["total_one_off_cost"], moves_cost)
        emit(cfg, "bands", range=out.get("band_grand_range"), flips=out.get("plan_flips_across_band"))
    out["seconds"] = round(time.time() - t0, 3)
    emit(cfg, "result", status=out["status"], grand_total_cost=round(out["grand_total_cost"], 2), seconds=out["seconds"])
    return out


def _premium_note(P):
    """D113: when a plan is impossible and an annuity premium is due, say which premium and which account (the solver's own reason does not know about it)"""
    if not P.acct_outflow:
        return ""
    parts = ["$%.2f from %s (value $%.2f)" % (v, P.accounts[a].aid, sum(l.v for l in P.lots if l.acct == a)) for a, v in sorted(P.acct_outflow.items())]
    return " | an annuity premium must be raised by selling first: %s; a premium close to the account's value cannot also pay its own sale costs and tax" % "; ".join(parts)


def _roth_order(prep, P, plan, ann, out, base):
    """D115 (Q47): the engine prices BOTH orders for paying a tax and picks neither. `strict` = D63 (taxable, then a pre-tax distribution, Roth last), the plan returned. `roth_earlier` = the same call with the
    Roth allowed to pay earlier (Config.roth_last_price 0.5). The second solve runs only when it can differ: the strict plan pays tax by a pre-tax distribution and a Roth exists in the base. The comparison is on
    LEDGER cost (the day-zero cost; the lifetime difference depends on today's rate against the later rate on IRA money, which the engine does not know: docs D102)."""
    cfg = prep.cfg
    if not cfg.report_roth_order or (plan.meta.get("pretax_dist") or 0.0) <= 0.5 or not any(a.bucket == "tax_free" for a in P.accounts):
        return None
    mr = prep.moves_result
    strict = {"grand_total_cost": round(out["grand_total_cost"], 2), "tax_paid_from": {k: round(v, 2) for k, v in ((plan.meta.get("funding") or {}).get("accounts") or {}).items() if v > 0.005},
              "pretax_distribution": round(plan.meta.get("pretax_dist") or 0.0, 2)}
    try:
        P2 = dataclasses.replace(P, cfg=dataclasses.replace(cfg, roth_last_price=0.5, progress=None, report_roth_order=False))
        plan2 = solve(P2, ann)
        base2 = evaluate(P2, plan2)
    except (Infeasible, SolverTimeout) as e:
        return {"returned": "strict", "strict": strict, "roth_earlier": {"status": "not priced", "reason": str(e)[:160]}}
    grand2 = base2["total_one_off_cost"] + mr.nontax_cost + mr.tax["total"]
    ok2 = all(base2["checks"].get(k, True) for k in ("conservation_ok", "pi_reached", "no_loss_sale_with_rebuy", "tax_funded_by_the_portfolio"))
    alt = {"status": "ok" if ok2 else "check_failed", "grand_total_cost": round(grand2, 2), "tax_paid_from": {k: round(v, 2) for k, v in ((plan2.meta.get("funding") or {}).get("accounts") or {}).items() if v > 0.005},
           "pretax_distribution": round(plan2.meta.get("pretax_dist") or 0.0, 2)}
    return {"returned": "strict", "strict": strict, "roth_earlier": alt, "ledger_difference": round(grand2 - out["grand_total_cost"], 2),
            "note": "ledger cost only: paying from the Roth spends tax-free dollars, paying by an IRA distribution spends pre-tax dollars and is itself taxed; which is cheaper over a lifetime depends on today's rate against the later rate on IRA money (D102). The engine reports both and does not choose."}


_W = {}


def _worker_init(ci, persona, moves, cfg):
    """one prepare per worker process (the client is the same for every weight vector)"""
    _W["fast"] = prepare(ci, persona, moves, dataclasses.replace(cfg, milp=False, progress=None))
    _W["exact"] = prepare(ci, persona, moves, dataclasses.replace(cfg, milp=True, progress=None))


def _worker_cost(args):
    mode, pi, bands, record, annuity, product_meta = args
    r = cost(_W[mode], pi, bands=bands, record=record, annuity=annuity, product_meta=product_meta)
    r["phase"] = mode
    return r


def cost_max_accuracy(prep, pi, **kw):
    """D119: price ONE weight vector with every extra layer on (`model.max_accuracy`: more candidate plans, relinearised tax, and the deep layer that forbids each expensive trade in turn and solves again). Seconds, not
    milliseconds: for the proposal the optimiser has DECIDED on, after `cost_many` has screened the grid. Same arguments and result as `cost(prep, pi,...)`; the client is prepared again with the same moves and settings
    (scenario, tolerances...) of `prep.cfg`."""
    if prep.error:
        return dict(prep.error)
    cfg = dataclasses.replace(prep.cfg, milp=True, relinearize=True, blind_pass=True, deep_search=True, deep_cells=4, deep_time=25.0, time_budget=40.0, time_limit=12.0)
    return cost(prepare(prep.ci, prep.persona, prep.moves, cfg, tables=prep), pi, **kw)


def cost_many(prep, pis, shortlist=20, bands=False, record=False, annuity=None, product_meta=None, workers=None):
    """MANY weight vectors for ONE client, the fast way (D112; the architecture page's 'FAST for the grid, exact for the shortlist'):
        phase 1  every PI is priced in FAST mode (the MILP relaxed, then every cost re-priced exactly: a FAST number is always the exact price of the plan FAST found, never a guess);
        phase 2  only the `shortlist` PIs (the `shortlist` cheapest by FAST cost, or the indices you pass as a list) are priced again in EXACT mode and replace their FAST result.
    The ranking by FAST cost is a LATENCY device (which PIs deserve the slow call); it does not choose a portfolio, the optimiser still does. Each result carries `phase` ('fast' or 'exact'); an exact one
    also carries `fast_grand_total_cost`. A FAST result can be dearer than exact on a few PIs (about $1,500 in total over 861 generated PIs) and is never cheaper than the true minimum.
    Returns (results aligned with `pis`, {"n", "n_exact", "seconds_fast", "seconds_exact"}). Calls share only `prep`. `workers=N` (N > 1) spreads the PIs over N processes, each preparing the client once (worth it for grids of about 10 PIs or more); the caller's
    script must be import-safe (`if __name__ == "__main__":`) on Windows."""
    import time as _t
    if prep.error:
        return [dict(prep.error) for _ in pis], {"n": len(pis), "n_exact": 0, "seconds_fast": 0.0, "seconds_exact": 0.0}
    t0 = _t.perf_counter()
    if workers and workers > 1 and len(pis) >= 2:
        from concurrent.futures import ProcessPoolExecutor
        wcfg = dataclasses.replace(prep.cfg, progress=None, tax_audit=None)                 # a listener or an audit provider cannot be sent to another process
        with ProcessPoolExecutor(max_workers=workers, initializer=_worker_init, initargs=(prep.ci, prep.persona, prep.moves, wcfg)) as ex:
            res = list(ex.map(_worker_cost, [("fast", pi, False, False, annuity, product_meta) for pi in pis], chunksize=max(1, len(pis) // (4 * workers))))
            t1 = _t.perf_counter()
            if isinstance(shortlist, int):
                order = sorted((i for i, r in enumerate(res) if r.get("status") == "ok"), key=lambda i: res[i]["grand_total_cost"])
                pick = order[: max(shortlist, 0)]
            else:
                pick = [i for i in shortlist if 0 <= i < len(pis)]
            fast_costs = {i: res[i].get("grand_total_cost") for i in pick}
            for i, r in zip(pick, ex.map(_worker_cost, [("exact", pis[i], bands, record, annuity, product_meta) for i in pick])):
                r["fast_grand_total_cost"] = fast_costs[i]
                res[i] = r
        return res, {"n": len(pis), "n_exact": len(pick), "seconds_fast": round(t1 - t0, 3), "seconds_exact": round(_t.perf_counter() - t1, 3), "workers": workers}
    fast_prep = prep if not prep.cfg.milp else prepare(prep.ci, prep.persona, prep.moves, dataclasses.replace(prep.cfg, milp=False, progress=None), tables=prep)
    exact_prep = prep if prep.cfg.milp else prepare(prep.ci, prep.persona, prep.moves, dataclasses.replace(prep.cfg, milp=True), tables=prep)
    res = [cost(fast_prep, pi, bands=False, record=False, product_meta=product_meta, annuity=annuity) for pi in pis]
    for r in res:
        r["phase"] = "fast"
    t1 = _t.perf_counter()
    if isinstance(shortlist, int):
        order = sorted((i for i, r in enumerate(res) if r.get("status") == "ok"), key=lambda i: res[i]["grand_total_cost"])
        pick = order[: max(shortlist, 0)]
    else:
        pick = [i for i in shortlist if 0 <= i < len(pis)]
    for i in pick:
        fast_cost = res[i].get("grand_total_cost")
        r = cost(exact_prep, pis[i], bands=bands, record=record, product_meta=product_meta, annuity=annuity)
        r["phase"] = "exact"
        r["fast_grand_total_cost"] = fast_cost
        res[i] = r
    t2 = _t.perf_counter()
    return res, {"n": len(pis), "n_exact": len(pick), "seconds_fast": round(t1 - t0, 3), "seconds_exact": round(t2 - t1, 3)}


def _clamped(plan, P2):
    """the plan of the base scenario read in another scenario's state: no sale above the lot's value there (a lot can be smaller under another scenario's cost)"""
    return Plan({i: min(v, P2.lots[i].v) for i, v in plan.sells.items() if i < len(P2.lots)}, plan.buys, plan.ann_exit, plan.meta)


def _add_bands(prep, P, plan, pi, ann, surr, fracs, out, own_weights_cost, own_moves_cost):
    """favours / base / against (R4). Three readings, all re-done in each scenario's OWN state (so an unknown field that has a band - incomplete exit schedule, free share, basis - moves the number):
      bands: the BASE-scenario plan priced in the scenario's state (the plan is not re-optimised)
      band_min_cost: the minimum-cost plan re-solved in that state; regret = what keeping the base plan costs over it; `plan_flips_across_band` if regret > $1
      band_grand_cost: moves cost + minimum weights-stage cost per scenario (the number the optimiser deducts), its range and width
    The moves are re-priced per scenario too (`moves.cost_by_scenario`). Nothing here chooses a branch; `band_drivers` lists the unknown fields behind the width."""
    cfg = prep.cfg
    bands, flips, grand, mv_by = {}, {}, {}, {}
    for s in ("favours", "base", "against"):
        if s == cfg.scenario:
            bands[s] = own_weights_cost
            grand[s] = {"moves_cost": own_moves_cost, "weights_cost": own_weights_cost, "grand_total_cost": own_moves_cost + own_weights_cost}
            mv_by[s] = own_moves_cost
            continue
        try:
            mr_s = _moves_for(prep, s)
            P2 = with_fractions(with_pi(_state_for(prep, s, surr), pi), fracs)
            r2 = evaluate(P2, solve(P2, ann))
            same = evaluate(P2, _clamped(plan, P2), scn=s, check=False)["total_one_off_cost"]
            mv_s = mr_s.nontax_cost + mr_s.tax["total"]
            bands[s] = same
            mv_by[s] = mv_s
            grand[s] = {"moves_cost": mv_s, "weights_cost": r2["total_one_off_cost"], "grand_total_cost": mv_s + r2["total_one_off_cost"]}
            if s != "base":
                flips[s] = {"min_cost_under_scenario": r2["total_one_off_cost"], "base_plan_cost_under_scenario": same, "regret_usd": same - r2["total_one_off_cost"]}
        except (Infeasible, MoveError) as e:
            bands[s] = evaluate(P, plan, scn=s, check=False)["total_one_off_cost"]         # the cost-table reading still stands; the re-solve in this scenario failed
            grand[s] = {"error": str(e)}
            mv_by[s] = None
            if s != "base":
                flips[s] = {"error": str(e)}
    out["bands"] = bands
    out["band_min_cost"] = flips
    out["plan_flips_across_band"] = any(v.get("regret_usd", 0.0) > 1.0 for v in flips.values())
    out["band_grand_cost"] = grand
    ok = [v["grand_total_cost"] for v in grand.values() if "grand_total_cost" in v]
    out["band_grand_range"] = {"min": min(ok), "max": max(ok), "width": max(ok) - min(ok)} if ok else None
    out["moves"]["cost_by_scenario"] = mv_by
    out["band_drivers"] = sorted(f for f in out["flags"] if f.startswith("band:"))


def rank_annuity_targets(prep, holding_id, fraction=1.0):
    """every catalogue (product, guarantee years) for the contract's state, with eligibility and the reasons it is refused, sorted best first (user 14 Nov: the optimiser names the
    target; this helps it choose). The exchange COST is the same for every target (the OLD contract's surrender charge; the new contracts carry no load in our data), so the choice
    is guaranteed rate against liquidity (the new contract's own surrender schedule, anchored on the valuation date). `breakeven_years` = charge / (annual rate pick-up on the
    premium), only when the old contract's crediting rate is in the CI. Order: eligible first, higher guaranteed rate, then the shorter guarantee (less lock-in)."""
    from .moves import _find_holding, _age
    ci, persona, cfg, cat = prep.ci, prep.persona, prep.cfg, prep.catalog
    acct, h = _find_holding(ci, holding_id)
    V = h["market_value"]
    exch = fraction * V
    from . import annuity_exit as _ax
    fa_ = acct["account_facts"].get("annuity") or {}
    ax = _ax.terms(prep.cost, cfg, acct, h, fa_, ci["valuation_date"], persona)                      #: the same exit terms as the exchange itself
    rate, free = ax["rate"], ax["free"]
    free = unknown_free(cfg) if free is None else free
    inv_ = fa_.get("investment_in_contract")
    bonus = ax["bonus_frac"] * (inv_ if inv_ is not None else V) * (exch / V if V > 0 else 0.0) if ax["bonus_frac"] else 0.0
    charge = rate * max(0.0, exch - free * V) + bonus - ax["mva_factor"] * max(0.0, exch - free * V)
    premium = exch - charge
    state = persona["household"]["state"]
    age = _age(persona["household"]["primary"]["date_of_birth"], ci["valuation_date"])
    old = (acct["account_facts"].get("annuity") or {}).get("crediting_rate")
    out = []
    for (key, st, years), (base, jumbo) in cat.rates.items():
        if st != state:
            continue
        ok, why = cat.check_exchange(key, state, years, premium, age)
        sched, note = cat.schedule(key, state, years)
        be = None
        if old is not None and base > old and charge > 0:
            be = charge / (premium * (base - old))
        out.append({"product": key, "years": years, "base_rate": base, "jumbo_rate": jumbo, "eligible": ok, "reasons": why, "premium": premium, "exchange_cost": charge,
                    "surrender_schedule": sched, "schedule_note": note, "breakeven_years": be})
    out.sort(key=lambda r: (not r["eligible"], -r["base_rate"], r["years"]))
    return out


def annuity_branches(prep, pi, bands=False, record=False, product_meta=None, max_subsets=16):
    """price EVERY branch of the deferred-annuity decision for one weight vector (user 14 Nov: an annuity can be broken and the money invested better, so it must be inside the engine).
    A branch = the set of contracts surrendered into the base (all subsets when there are at most 4 contracts, else none / all / each alone). The engine returns each branch's cost,
    dollars and record; it does NOT pick one, because surrender only adds cost: the choice needs the back-test (`value_incl_kept_annuities` makes the branches comparable)."""
    hids = surrenderable_annuities(prep)
    if prep.error:
        return [dict(prep.error)]
    if len(hids) <= 4:
        subsets = [set(c) for r_ in range(len(hids) + 1) for c in itertools.combinations(hids, r_)]
    else:
        subsets = [set(), set(hids)] + [{h} for h in hids]
    out = []
    keep_cost = None
    for sub in subsets[:max_subsets]:
        r = cost(prep, pi, bands=bands, record=record, product_meta=product_meta, annuity=sub)
        if not sub and r.get("status") == "ok":
            keep_cost = r["grand_total_cost"]
        out.append(r)
    for r in out:
        if r.get("status") == "ok" and keep_cost is not None:
            r["extra_cost_vs_keep"] = r["grand_total_cost"] - keep_cost
    if bands:
        _rank_branches_across_band(out)
    return out


def _rank_branches_across_band(out):
    """R4 for branches (needs bands=True): every branch's extra cost over KEEP in each scenario, its rank by grand cost in each scenario, and whether the rank changes across the band.
    This is the only 'flip' the engine can report: it never ranks keep against surrender on value (cost alone always favours keeping, D68); it shows how much of the extra cost
    rests on an unknown field and whether the ORDER of the surrender branches depends on it."""
    good = [r for r in out if r.get("status") == "ok" and r.get("band_grand_cost") and all("grand_total_cost" in v for v in r["band_grand_cost"].values())]
    keep = next((r for r in good if not r["annuity_branch"]["surrender"]), None)
    scn = ("favours", "base", "against")
    pos = {}
    for s in scn:
        order = sorted(range(len(good)), key=lambda i: (good[i]["band_grand_cost"][s]["grand_total_cost"], len(good[i]["annuity_branch"]["surrender"])))
        for rank, i in enumerate(order):
            pos.setdefault(i, {})[s] = rank + 1
    for i, r in enumerate(good):
        r["rank_by_scenario"] = pos[i]
        r["rank_flips_across_band"] = len(set(pos[i].values())) > 1
        if keep is not None:
            ex = {s: r["band_grand_cost"][s]["grand_total_cost"] - keep["band_grand_cost"][s]["grand_total_cost"] for s in scn}
            r["extra_cost_vs_keep_by_scenario"] = ex
            r["extra_cost_band_width"] = max(ex.values()) - min(ex.values())


def transition_cost(ci, pi, persona, cfg=None, prepared=None, bands=True, annuity_exit=None, moves=None, record=False, product_meta=None):
    """convenience wrapper: prepare + cost. `prepared` may be the tables-only object from prepare (reused for speed)."""
    cfg = cfg or Config()
    if annuity_exit is not None and any(annuity_exit):
        cfg = Config(**{**cfg.__dict__, "annuity_surrender": True})
    prep = prepare(ci, persona, moves, cfg, tables=prepared)
    return cost(prep, pi, bands=bands, record=record, product_meta=product_meta, annuity_exit=annuity_exit)

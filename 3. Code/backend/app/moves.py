"""The advisor's proposal, broken into the separate moves it is made of.

A client is told "the proposal costs $12,346 and is a trade-off". That is one
answer to several questions: the proposal is usually three or four independent
decisions bundled together, and some of them may be good while others are not.
This module splits the bundle so each piece can be priced and judged on its
own, which is what an advisor actually has to defend.

WHAT A "MOVE" IS

A move is derived, never guessed: it comes from comparing the client's current
portfolio with the advisor's record, holding by holding. Four kinds come out,
and each one can be sent to the transition engine BY ITSELF:

  roth_conversion   an account that is tax-deferred in the CI and a Roth in
                    the proposal -- the engine prices this as a typed move
                    with its own tax, and it is the most expensive thing an
                    advisor can propose
  annuity_exchange  an annuity contract replaced by a different one (1035)
  in_plan           an employer plan whose funds change inside it. These are
                    OUTSIDE the engine's weight base, so they are priced with
                    `plan_weights`, untaxed and in-plan (gateway D134), and
                    each plan is isolable exactly
  reallocation      everything else: the funds that change in the accounts the
                    engine may trade

WHY REALLOCATION IS ONE ROW AND NOT ONE PER ACCOUNT

The transition engine reduces any proposal over the tradeable accounts to
weights over the whole weight base and then CHOOSES THE PLACEMENT ITSELF
(gateway.py: "a portfolio RECORD was read as proportions of the products held
in the accounts the engine may trade (placement is chosen by the engine)").
So "change only this one taxable account" cannot be expressed: ask for it and
the engine may reach those proportions by trading a different account. Rather
than print per-account rows the engine did not honour, the tradeable side is
one move, labelled as one move. Employer plans do not have this problem and
do get a row each.

Nothing here runs an engine. It reads two records and returns a work list.
"""
from __future__ import annotations

from dataclasses import dataclass, field

# The engine's own vocabulary, copied from transition/pireader.py so that this
# module needs no engine import (it runs in the API's interpreter, which
# cannot load the engine's). If the engine adds an account type these lists
# must follow it; an unknown type falls into `reallocation`, which is the
# conservative direction -- it will be priced through the weight base, not
# silently dropped.
PLAN_TYPES = ("plan_401k_traditional", "plan_401k_roth", "plan_403b",
              "plan_457b_governmental", "plan_457b_nongovernmental")
ANNUITY_TYPES = ("fixed_annuity", "variable_annuity", "income_annuity",
                 "indexed_annuity")
# Account types whose money is taxed on the way out; converting one to a Roth
# is a taxable event, which is the whole reason this is a typed move.
PRETAX_TYPES = ("traditional_ira", "rollover_ira", "sep_ira", "simple_ira",
                "plan_401k_traditional", "plan_403b",
                "plan_457b_governmental", "plan_457b_nongovernmental")
ROTH_TYPES = ("roth_ira", "plan_401k_roth", "roth_403b")
# Holdings with no ticker that the engine takes as `cash_weight` rather than
# as a product.
CASH_TYPES = ("bank_deposit", "cash", "money_market", "cash_equivalent")

# Below this, a difference is rounding in the advisor's spreadsheet, not an
# instruction. The engine uses the same dollar tolerance in inplan.TOL_USD.
TOL_USD = 1.0


@dataclass
class Move:
    """One decision inside the advisor's proposal, priceable on its own."""
    key: str
    kind: str                       # roth_conversion | annuity_exchange | in_plan | reallocation
    label: str
    accounts: list[str] = field(default_factory=list)
    # Dollars that change hands: the sum of the buys, which equals the sum of
    # the sells for a move that stays inside its account.
    value_moved: float = 0.0
    # What to send the transition engine to price THIS move and nothing else.
    # Either {"pi": {...}} or {"moves": [{...}]}.
    request: dict = field(default_factory=dict)
    # The only accounts the engine may trade while pricing this move. The
    # runner marks every other account `held_away` in its own copy of the CI,
    # which takes them out of the weight base (model.py: scope != in_scope ->
    # out of base) without removing them from the portfolio.
    #
    # Without this the reallocation row was a different question's answer.
    # Weights are proportions of EVERYTHING tradeable and the engine picks
    # the placement, so asked to reach the advisor's proportions it sold
    # SWPPX in the taxable account and VBIAX in an IRA -- neither of which
    # the advisor proposed touching -- and billed $5,662.74 of mostly
    # capital-gains tax against $4,332.31 the advisor actually moved.
    trade_only: list[str] = field(default_factory=list)
    # The swap in readable terms: [(ticker, dollars)], sells negative.
    changes: list[tuple[str, float]] = field(default_factory=list)
    note: str = ""


def _holdings(account: dict) -> dict[str, float]:
    """{ticker or name: market value} for one account."""
    out: dict[str, float] = {}
    for h in account.get("holdings") or []:
        key = ((h.get("product_ref") or {}).get("ticker")
               or h.get("holding_name") or h.get("holding_id") or "?")
        out[str(key)] = out.get(str(key), 0.0) + float(h.get("market_value") or 0.0)
    return out


def _is_annuity(account: dict) -> bool:
    return any((h.get("product_type") or "") in ANNUITY_TYPES
               for h in account.get("holdings") or [])


def weight_base(record: dict, ci: dict) -> dict:
    """The tradeable side of `record` as a gateway proposal.

    `{"weights": {ticker: share}, "cash_weight": share}` over everything the
    engine may trade -- employer plans and annuities excluded, because they
    are outside its weight base. Cash has no ticker and goes to `cash_weight`
    rather than becoming a pseudo-ticker no catalogue can match.

    Passing the CI's OWN holdings through this gives a proposal that asks for
    nothing: the portfolio it describes is the one already held. That is what
    a typed move needs beside it, because the gateway refuses a request with
    no `pi` at all (`pi_missing`) -- so "do this conversion and leave
    everything else alone" is expressed as the conversion plus a proposal
    that changes nothing.
    """
    ci_by = {a.get("account_id"): a for a in (ci.get("accounts") or [])}
    base: dict[str, float] = {}
    cash = total = 0.0
    for acc in record.get("accounts") or []:
        aid = acc.get("account_id")
        ref = ci_by.get(aid, acc)
        if str(ref.get("account_type") or "") in PLAN_TYPES or _is_annuity(ref):
            continue
        for h in acc.get("holdings") or []:
            v = float(h.get("market_value") or 0.0)
            if v <= 0:
                continue
            ticker = (h.get("product_ref") or {}).get("ticker")
            if ticker:
                base[str(ticker)] = base.get(str(ticker), 0.0) + v
                total += v
            elif str(h.get("product_type") or "") in CASH_TYPES:
                cash += v
                total += v
    if total <= 0:
        return {}
    out: dict = {"weights": {t: round(v / total, 6) for t, v in base.items()}}
    if cash > 0:
        out["cash_weight"] = round(cash / total, 6)
    return out


def _changes(before: dict[str, float], after: dict[str, float]) -> list[tuple[str, float]]:
    rows = []
    for t in sorted(set(before) | set(after)):
        d = after.get(t, 0.0) - before.get(t, 0.0)
        if abs(d) > TOL_USD:
            rows.append((t, round(d, 2)))
    return rows


def _moved(changes: list[tuple[str, float]]) -> float:
    """Dollars that changed hands: the buys. For an intra-account swap the
    sells mirror them, so counting both would double it."""
    return round(sum(d for _, d in changes if d > 0), 2)


def detect(ci: dict, pi: dict) -> tuple[list[Move], list[str]]:
    """-> (moves, notes). The advisor's proposal as its separate decisions."""
    notes: list[str] = []
    ci_by = {a.get("account_id"): a for a in (ci.get("accounts") or [])}
    pi_by = {a.get("account_id"): a for a in (pi.get("accounts") or [])}

    moves: list[Move] = []
    realloc_accounts: list[str] = []
    realloc_changes: list[tuple[str, float]] = []
    # "Leave everything else exactly as it is", in the only form the gateway
    # accepts: the client's own holdings as a proposal. A typed move is sent
    # with this beside it, so its cost is the move's and nothing else's.
    hold_still = weight_base(ci, ci)

    for aid, ci_acc in ci_by.items():
        pi_acc = pi_by.get(aid)
        if pi_acc is None:
            notes.append(f"account {aid} is not in the proposal; it is left as it is")
            continue
        before, after = _holdings(ci_acc), _holdings(pi_acc)
        changes = _changes(before, after)
        ci_type = str(ci_acc.get("account_type") or "")
        pi_type = str(pi_acc.get("account_type") or "")

        # A Roth conversion is a change of account TYPE, not of holdings: it
        # can be the only difference and still be the most expensive thing in
        # the proposal, so it is tested before the holdings are.
        if ci_type in PRETAX_TYPES and pi_type in ROTH_TYPES:
            amount = round(sum(before.values()), 2)
            moves.append(Move(
                key=f"roth:{aid}", kind="roth_conversion",
                label=f"Convert {aid} to a Roth",
                accounts=[aid], value_moved=amount,
                request={"moves": [{"type": "roth_conversion",
                                    "account_id": aid, "amount": amount}],
                         "pi": dict(hold_still)},
                changes=changes,
                note="taxed as income in the year of the conversion",
            ))
            continue

        if not changes:
            continue

        if _is_annuity(ci_acc) and _is_annuity(pi_acc):
            moves.append(Move(
                key=f"annuity:{aid}", kind="annuity_exchange",
                label=f"Exchange the annuity in {aid}",
                accounts=[aid], value_moved=_moved(changes),
                # The engine needs the contract, which it reads from the CI;
                # the runner fills holding_id in, because only it can see
                # which holding the engine matched.
                request={"moves": [{"type": "annuity_exchange", "account_id": aid}],
                         "pi": dict(hold_still)},
                changes=changes,
                note="a 1035 exchange: check what guarantee is given up and what "
                     "surrender period starts",
            ))
            continue

        if str(ci_acc.get("scope") or "in_scope") != "in_scope" and ci_type not in PLAN_TYPES:
            # The client's own record says the engine may not trade this
            # account. The advisor still proposed changing it, so it is
            # reported as a move that cannot be executed rather than folded
            # silently into one that can. An empty `request` tells the runner
            # not to call the engine: there is nothing to price.
            moves.append(Move(
                key=f"outofscope:{aid}", kind="not_tradeable",
                label=f"Change the holdings in {aid}",
                accounts=[aid], value_moved=_moved(changes),
                request={}, changes=changes,
                note=(f"{aid} is marked '{ci_acc.get('scope')}' in the client's record, "
                      "so this engine does not trade it; the change would have to be "
                      "made wherever the account is held"),
            ))
            continue

        if ci_type in PLAN_TYPES:
            # Outside the weight base: priced in-plan, untaxed, and each plan
            # is isolable exactly (gateway D134).
            moves.append(Move(
                key=f"inplan:{aid}", kind="in_plan",
                label=f"Change the funds inside {aid}",
                accounts=[aid], value_moved=_moved(changes),
                request={"pi": {"plan_weights": {aid: {t: round(v, 2)
                                                       for t, v in after.items() if v > 0}}}},
                changes=changes,
                note="inside an employer plan: no tax and no capital gain, "
                     "because nothing leaves the plan",
            ))
            continue

        realloc_accounts.append(str(aid))
        realloc_changes.extend(changes)

    if realloc_changes:
        # One move, because the engine will not honour a per-account request
        # here -- see the module docstring. The weights come from the
        # tradeable accounts ONLY: including employer-plan holdings would
        # push plan money into the IRAs, which is the leak the engine review
        # raised as item A.
        # The weights span only the accounts this move touches, because the
        # runner will narrow the weight base to exactly those accounts
        # (`trade_only`). Sent against the full base these same proportions
        # would have reshaped every tradeable account; sent against a base of
        # three accounts they mean what the advisor wrote.
        base: dict[str, float] = {}
        cash = total = unplaced = 0.0
        unplaced_names: list[str] = []
        for aid in realloc_accounts:
            acc = pi_by[aid]
            for h in acc.get("holdings") or []:
                v = float(h.get("market_value") or 0.0)
                if v <= 0:
                    continue
                ticker = (h.get("product_ref") or {}).get("ticker")
                if ticker:
                    base[str(ticker)] = base.get(str(ticker), 0.0) + v
                    total += v
                elif str(h.get("product_type") or "") in CASH_TYPES:
                    # `weights` is keyed by ticker, and cash has none. The
                    # engine takes it as `cash_weight`; without this the
                    # client's $222,576 of savings went in as a pseudo-ticker
                    # named "Savings and checking" -- 44% of the base under a
                    # key no product catalogue can match.
                    cash += v
                    total += v
                else:
                    unplaced += v
                    unplaced_names.append(str(h.get("holding_name") or "?"))
        if total > 0:
            moves.append(Move(
                key="realloc", kind="reallocation",
                label=("Reallocate " + (", ".join(realloc_accounts) if len(realloc_accounts) <= 3
                                        else f"{len(realloc_accounts)} accounts")),
                accounts=realloc_accounts,
                trade_only=list(realloc_accounts),
                value_moved=_moved(realloc_changes),
                request={"pi": {
                    "weights": {t: round(v / total, 6) for t, v in base.items()},
                    **({"cash_weight": round(cash / total, 6)} if cash > 0 else {}),
                }},
                changes=sorted(realloc_changes, key=lambda r: -abs(r[1]))[:12],
                note=("priced with only these accounts tradeable, so the bill is "
                      "theirs alone; the engine still chooses which of them a "
                      "trade lands in, so they cannot be separated from each other"),
            ))
            if len(realloc_accounts) > 1:
                notes.append(
                    "the changes in " + ", ".join(realloc_accounts) + " are priced together: "
                    "the transition engine chooses which account a trade lands in")
            if unplaced > 0:
                # Said out loud rather than folded in: a holding with no
                # ticker cannot be expressed as a weight, and quietly
                # dropping it would understate the move.
                notes.append(
                    f"${unplaced:,.0f} has no product identifier "
                    f"({', '.join(sorted(set(unplaced_names))[:4])}) and is outside the "
                    "proportions sent to the engine")

    for aid in pi_by:
        if aid not in ci_by:
            notes.append(f"the proposal adds account {aid}, which the client does not hold")

    return moves, notes

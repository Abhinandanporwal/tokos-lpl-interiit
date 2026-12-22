"""Explicit cost of one rebalancing trade (one leg), from inputs/COSTS_V2 (RE-147).

cost of a leg = a per-trade charge + (HALF of the full bid-ask spread + the exchange fee per leg) x the amount (the cost note says a published spread is a FULL
spread and both legs pay).: the rule is the shared one, SR-1 (shared_rebalance.leg_terms, the same as the back-test); bank deposits and CDs cost nothing.
Order of use:
  1. the portfolio's own figures, if the CI record states them (costs.cost_to_sell_per_trade, costs.cost_to_sell_pct);
  2. the row of COST_TABLE_BY_PRODUCT.csv for the holding's ticker, in the chosen case (favours / base / against);
  3. floors, ASSUMED and flagged (RE-147): ETF shown as 0.00% -> 0.01% full spread; no row or no spread data -> 0.05% full spread, no per-trade charge.
A mutual fund or money-market fund trades at its net asset value: no spread (spread_status 'not_applicable'); its per-trade charge comes from the table.
The per-trade charges in the table are those of one LPL programme (SAM). That programme is not known for a client, so applying them to every trade,
including trades inside a retirement account, is an assumption (RE-150, DECISIONS_FOR_RESEARCH.md R-10)."""
import csv
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
_TABLE = None


def _table():
    global _TABLE
    if _TABLE is None:
        path = ROOT / "inputs" / "COSTS_V2" / "COST_TABLE_BY_PRODUCT.csv"
        _TABLE = {r["product_id"]: r for r in csv.DictReader(path.read_text(encoding="utf-8").splitlines())}
    return _TABLE


def _num(text):
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def leg_terms(holding, cfg):
    """(per-trade charge in dollars, share of the amount charged on this leg, notes): the shared rule SR-1's cost of one leg
    (shared_rebalance.leg_terms: trade charge + half spread + exchange fee per leg; bank deposits and CDs free; floors)."""
    from . import shared_rebalance as SR
    return SR.leg_terms(holding, _table().get(holding.get("ticker") or ""), cfg)


def leg_cost(holding, amount, cfg, flags=None):
    fixed, share, notes = leg_terms(holding, cfg)
    if flags is not None:
        flags.update(notes)
    return fixed + share * abs(amount)

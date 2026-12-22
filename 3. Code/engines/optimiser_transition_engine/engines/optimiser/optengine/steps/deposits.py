"""D9 (owner, 15 Nov 2026): every bank deposit / CD is its own instrument DEP_<holding_id>.

Its 12-month return is  r_dep = rate * tau_m + r_FDIC(term) * (1 - tau_m), volatility 0, where
  rate     = account_facts.bank.rate, else the holding's income.trailing_yield, else the FDIC national rate (SYNTHETIC);
  tau_m    = share of the next 12 months before maturity_date (1 for a savings account, or a CD with no maturity date);
  r_FDIC   = latest FDIC national rate (<100M) for the CD's term, from ASSET_DATA_V2 05_Cash_and_T-bills/series.csv;
  term     = O6 (owner, 15 Nov 2026): months between the CD's exit_terms anchor_date and end_date (its life), mapped to the
             nearest FDIC term; 12 months (SYNTHETIC) when the dates are missing. Savings accounts keep their own rate.
Early-withdrawal penalties stay on the lot as exit charges (step 1 / M0). v4.3 mapped these lots to CASH_SWEEP (T-bill proxy),
the flaw of reports/ENGINE_FLAW_DEPOSIT_RATE_2026-11-14.md.
Data-shape dependencies (to revisit when the CI schema changes): docs/DATA_DEPENDENCIES.md.
"""
from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

TERM_WHEN_UNKNOWN = 12          # O6: SYNTHETIC
DAYS_PER_MONTH = 30.44          # same convention as M0's deposit_months


def _holdings(ci: dict) -> dict:
    return {h["holding_id"]: (a, h) for a in ci["accounts"] for h in a["holdings"]}


def cd_term_months(h: dict) -> float | None:
    ex = h.get("exit_terms") or {}
    if ex.get("anchor_date") and ex.get("end_date"):
        return (date.fromisoformat(ex["end_date"]) - date.fromisoformat(ex["anchor_date"])).days / DAYS_PER_MONTH
    return None


def nearest_term(months: float, terms) -> int:
    return min(terms, key=lambda t: (abs(t - months), t))      # ties go to the shorter term


def deposit_terms(lots: pd.DataFrame, ci: dict, fdic: dict) -> pd.DataFrame:
    """One row per deposit lot: instrument, own rate, tau_m, term, FDIC rate, 12-month return and the SYNTHETIC notes."""
    hold = _holdings(ci)
    cds = fdic["cd"]
    rows = []
    for _, l in lots[lots.deposit_kind.notna()].iterrows():
        acct, h = hold[l.holding_id]
        notes = []
        rate = l.deposit_rate if pd.notna(l.deposit_rate) else (h.get("income") or {}).get("trailing_yield")
        src = "account_facts.bank.rate" if pd.notna(l.deposit_rate) else "income.trailing_yield"
        if l.deposit_kind == "cd":
            m = cd_term_months(h)
            term = nearest_term(m, cds) if m is not None else TERM_WHEN_UNKNOWN
            if m is None:
                notes.append(f"SYNTHETIC CD term {TERM_WHEN_UNKNOWN} months for {l.holding_id} (no anchor / end date; O6)")
            r_fdic = cds[term]
            tau = float(np.clip(l.deposit_months / 12.0, 0.0, 1.0)) if pd.notna(l.deposit_months) else 1.0
            if pd.isna(l.deposit_months):
                notes.append(f"{l.holding_id}: CD with no maturity date keeps its own rate for the year")
        else:
            term, r_fdic, tau = None, fdic["savings"], 1.0
        if rate is None or pd.isna(rate):
            rate = r_fdic if l.deposit_kind == "cd" else fdic["savings"]
            src = f"SYNTHETIC: FDIC national rate ({term} month CD)" if l.deposit_kind == "cd" else "SYNTHETIC: FDIC savings rate"
            notes.append(f"SYNTHETIC deposit rate for {l.holding_id}: {src} {rate:.4f}")
        r12 = float(rate) * tau + float(r_fdic if r_fdic is not None else rate) * (1.0 - tau)
        rows.append({"lot_id": l.lot_id, "holding_id": l.holding_id, "instrument": f"DEP_{l.holding_id}",
                     "kind": l.deposit_kind, "rate": float(rate), "rate_source": src, "tau_m": tau, "term_months": term,
                     "fdic_rate": r_fdic, "r12": r12, "notes": "; ".join(notes)})
    return pd.DataFrame(rows)


def apply_d9(intake, ci: dict, fdic: dict, cfg: dict) -> pd.DataFrame:
    """Renames each deposit lot's instrument to DEP_<holding_id> (in place, before any later step reads the lots) and
    returns the deposit table; intake.flags["deposits_d9"] / ["synthetic_deposit_rates"] record it."""
    t = deposit_terms(intake.lots, ci, fdic)
    if t.empty:
        intake.flags["deposits_d9"] = []
        return t
    ids = dict(zip(t.lot_id, t.instrument))
    hit = intake.lots.lot_id.isin(ids)
    intake.lots.loc[hit, "instrument"] = intake.lots.loc[hit, "lot_id"].map(ids)
    intake.lots.loc[hit, "deposit_rate"] = intake.lots.loc[hit, "lot_id"].map(dict(zip(t.lot_id, t.rate)))
    # 4 Dec 2026 (F20): bank deposits and CDs are never sold or moved. The optimiser used to sell them and put the money into the largest brokerage account of the same owner and pot; the transition
    # engine follows the record's own accounts and refuses a plan that moves money between accounts ("account ... would have to hold ..."), so most proposals were never priced.
    if (cfg or {}).get("v4", {}).get("pin_bank_cash", True):
        intake.lots.loc[hit, "sellable"] = False
        intake.lots.loc[hit, "exit_flags"] = (intake.lots.loc[hit, "exit_flags"].fillna("").astype(str) + "; kept: bank deposits and CDs are never sold or moved").str.strip("; ")
    intake.flags["deposits_d9"] = t.to_dict("records")
    intake.flags["synthetic_deposit_rates"] = [n for n in t.notes if n]
    return t


def deposit_returns(intake) -> dict:
    """{instrument: {"r12":...}} for M1 (carry) / M2 (constant return) / the risk rule (constant weekly return)."""
    return {r["instrument"]: {"r12": r["r12"], "kind": r["kind"]} for r in intake.flags.get("deposits_d9", [])}

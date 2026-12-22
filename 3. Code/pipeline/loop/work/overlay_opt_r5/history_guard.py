from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

import pandas as pd


@dataclass(frozen=True)
class GuardResult:
    instruments: pd.DataFrame
    cutoff_month: pd.Timestamp | None
    blocked: tuple[str, ...]
    eligible_count: int
    empty_classes: tuple[str, ...] = ()


def first_return_months(monthly_returns: pd.DataFrame, raw_start_overrides: Mapping[str, str] | None = None) -> dict[str, pd.Timestamp]:
    """First month with an observed return, keyed by instrument.
    raw_start_overrides: instruments whose series the optimiser SPLICES with a longer one (SGOV is joined to BIL before June 2020 in s2_market_data.build_monthly) keep the
    RAW first month here, because the back-test engine uses the raw series and it is the raw start that shortens the common window (LOOP R15, found by test job 812092)."""
    out: dict[str, pd.Timestamp] = {}
    for instrument in monthly_returns.columns:
        valid = monthly_returns[instrument].first_valid_index()
        if valid is not None:
            out[str(instrument)] = pd.Timestamp(valid).to_period("M").to_timestamp()
    for k, v in (raw_start_overrides or {}).items():
        if k in out:
            out[str(k)] = pd.Timestamp(v).to_period("M").to_timestamp()
    return out


def ci_window_start(monthly_returns: pd.DataFrame, held_instruments, raw_start_overrides: Mapping[str, str] | None = None) -> pd.Timestamp | None:
    """The earliest common return month for the CI: latest first-valid month across its holdings."""
    starts = first_return_months(monthly_returns, raw_start_overrides)
    held_starts = [starts[str(t)] for t in held_instruments if str(t) in starts]
    return max(held_starts) if held_starts else None


def filter_buyable(
    instruments: pd.DataFrame,
    monthly_returns: pd.DataFrame,
    cutoff_month,
    held_instruments=(),
    raw_start_overrides: Mapping[str, str] | None = None,
) -> GuardResult:
    """Block only new buys whose first observed return month is later than the CI window.

    Held instruments remain in the instrument table and keep their previous buy flag; the
    caller's existing hold/sell logic is therefore untouched. When a sleeve has no eligible
    substitute, the strategy should skip that sleeve and report the guard reason.
    """
    out = instruments.copy(deep=True)
    if "instrument" not in out or "buy_allowed" not in out:
        raise ValueError("instruments requires instrument and buy_allowed columns")
    if cutoff_month is None:
        return GuardResult(out, None, (), int(out.buy_allowed.fillna(False).astype(bool).sum()), ())
    cutoff = pd.Timestamp(cutoff_month).to_period("M").to_timestamp()
    starts = first_return_months(monthly_returns, raw_start_overrides)
    held = {str(t) for t in held_instruments}
    blocked: list[str] = []
    for idx, row in out.iterrows():
        ticker = str(row.instrument)
        first = starts.get(ticker)
        if bool(row.buy_allowed) and ticker not in held and first is not None and first > cutoff:
            out.at[idx, "buy_allowed"] = False
            blocked.append(ticker)
    allowed = out.buy_allowed.fillna(False).astype(bool)
    count = int(allowed.sum())
    class_col = "exposure_class" if "exposure_class" in out.columns else ("sleeve" if "sleeve" in out.columns else None)
    empty = ()
    if class_col:
        before_classes = set(instruments.loc[instruments.buy_allowed.fillna(False).astype(bool), class_col].astype(str))
        after_classes = set(out.loc[allowed, class_col].astype(str))
        empty = tuple(sorted(before_classes - after_classes))
    return GuardResult(out, cutoff, tuple(sorted(set(blocked))), count, empty)


def history_guard_note(result: GuardResult) -> str:
    """Human-readable reason for a strategy whose buyable universe was emptied."""
    if result.eligible_count:
        return ""
    cutoff = result.cutoff_month.strftime("%Y-%m") if result.cutoff_month is not None else "unknown"
    return f"history guard left no buyable instruments at or before CI window {cutoff}; strategy skipped"


def empty_class_reason(result: GuardResult, exposure_class: str) -> str:
    if str(exposure_class) not in result.empty_classes:
        return ""
    cutoff = result.cutoff_month.strftime("%Y-%m") if result.cutoff_month is not None else "unknown"
    return f"history guard left no buyable substitute in exposure class {exposure_class!r} by CI window {cutoff}; strategy skipped for that class"


def raw_first_return_overrides(prices: pd.DataFrame) -> dict[str, str]:
    """GENERAL form of the raw-start rule (Critic R15): from the long price table (product_id, date,...) the first RETURN month of every product is the month after its first price month
    (the same convention as the Round 15 measurement). The optimiser's own monthly table splices some series (SGOV with BIL, IBIT with spot bitcoin) so that every fund spans the whole
    window; the back-test engine uses the raw series, so the raw first month is the one that shortens a back-test."""
    if prices is None or len(prices) == 0 or "product_id" not in prices or "date" not in prices:
        return {}
    d = pd.to_datetime(prices["date"], errors="coerce")
    first = d.groupby(prices["product_id"].astype(str)).min().dropna()
    return {str(k): (pd.Timestamp(v).to_period("M") + 1).to_timestamp().strftime("%Y-%m") for k, v in first.items()}

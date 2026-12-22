"""Synthetic data for every gap found in the provided files.

Every entry carries `label: SYNTHETIC`, the value, its unit, why it is needed, and what real
source should replace it. The pipeline reads its gap-filling values ONLY from the JSON written
here, so editing `synthetic_data.json` changes the run without touching code.
"""
from __future__ import annotations

import json
from pathlib import Path


def _entry(value, unit, reason, replace_with, used_by):
    return {"label": "SYNTHETIC", "value": value, "unit": unit, "reason": reason,
            "replace_with": replace_with, "used_by": used_by}


def build_synthetic_data() -> dict:
    """Return the synthetic-data dictionary (values are documented placeholders)."""
    return {
        "_about": ("Values generated to fill gaps in the provided persona / CI / PI files and in the "
                   "data folders. Each is labelled SYNTHETIC and must be disclosed (PS: synthetic data "
                   "only where real data is unavailable, clearly labelled)."),
        "vfifx_proxy_weights": _entry(
            {"VTI": 0.54, "VXUS": 0.36, "BND": 0.10}, "weights",
            "VFIFX (Target Retirement 2050, held in the CI 401(k)) has no price or distribution data in "
            "ASSET_DATA_STANDARD; its returns are modelled as a fixed blend of funds that do.",
            "VFIFX NAV and distribution history, or the fund's published glide-path allocation", "M1, M2"),
        "cash_sweep_proxy": _entry(
            {"return_series": "SGOV", "expense_ratio": 0.0}, "mapping",
            "CI holding H03 (High Yield Cash Sweep) has no ticker; its return is modelled with the T-bill "
            "ETF series. It is held but not buyable; new cash is bought as SGOV.",
            "the sweep's actual yield history", "M1, M2, M3"),
        "sgov_history_splice": _entry(
            {"before": "2020-06-30", "use": "BIL"}, "splice",
            "SGOV starts 2020-05-26; months before June 2020 use BIL (also a T-bill ETF) so every fund "
            "has the same 2016-11 to 2026-10 window.",
            "none needed if the window is shortened", "M2"),
        "distribution_character_shares": _entry(
            {"us_equity": {"qualified_share_of_income": 0.95},
             "intl_equity": {"qualified_share_of_income": 0.70},
             "reit": {"qualified_share_of_income": 0.10},
             "us_bonds": {"qualified_share_of_income": 0.0},
             "tips": {"qualified_share_of_income": 0.0},
             "cash": {"qualified_share_of_income": 0.0},
             "muni_bonds": {"tax_exempt_share_of_income": 1.0},
             "gold": {"qualified_share_of_income": 0.0},
             "single_stock": {"qualified_share_of_income": 1.0},
             "multi_asset": {"qualified_share_of_income": 0.45},
             "commodities": {"qualified_share_of_income": 0.0},
             "currency": {"qualified_share_of_income": 0.0},
             "crypto": {"qualified_share_of_income": 0.0},
             "capital_gain_distribution_yield_index_etf": 0.0},
            "share",
            "distributions.csv has amounts but no qualified / ordinary split for most of these funds "
            "(qualified_income blank). Shares are applied to the data's 12-month income yield.",
            "funds' annual tax-character (Form 1099-DIV) reports", "M2"),
        "treasury_interest_share": _entry(
            {"SGOV": 1.0, "BIL": 1.0, "BND": 0.0, "CASH_SWEEP": 0.0,
             "sleeve:tips": 1.0, "sleeve:treasury_short": 1.0, "sleeve:treasury_intermediate": 1.0,
             "sleeve:treasury_long": 1.0},
            "share of income distributions",
            "TAX_DATA_STANDARD ST-04 (IL) exempts US Treasury interest from state tax. Fund-level shares of "
            "income that come from Treasury obligations are not in the data: SGOV (T-bills) and SCHP (TIPS) "
            "are set to 100%, as are all Treasury and TIPS funds (by sleeve); BND and other mixed bond funds are "
            "conservatively 0%; money-market funds and the bank sweep are 0%.",
            "funds' annual 'US government obligations' percentage notices", "M2, M4"),
        "market_risk_premium": _entry(
            0.05, "per year", "Sets the risk-aversion coefficient lambda in Black-Litterman.",
            "team decision documented with a source (e.g. long-run equity premium from the Shiller file)", "M2"),
        "bl_views": _entry(
            {"us_real_earnings_growth": 0.018,
             "intl_minus_us_excess_return": 0.010,
             "confidence": {"BND": 0.60, "SCHP": 0.60, "VTI": 0.50, "VXUS_minus_VTI": 0.30}},
            "per year / share",
            "Views combine data and assumptions: BND view = 5-yr Treasury yield - 3-mo T-bill (DATA); "
            "SCHP view = 5-yr real yield + 5-yr breakeven - T-bill (DATA); VTI view = dividend yield (DATA) "
            "+ real earnings growth (SYNTHETIC) + breakeven inflation (DATA) - T-bill; relative "
            "international-vs-US view and all confidences are SYNTHETIC.",
            "views.csv agreed by the team (building blocks or one published capital-market assumption set)", "M2"),
        "ibit_history_splice": _entry(
            {"fund": "IBIT", "use": "BTC"}, "splice",
            "USER DECISION (12 Nov 2026): IBIT (spot bitcoin ETF, launched Jan 2024) has 33 months of data; months "
            "before its first full month use spot BTC returns from 07_Bitcoin_and_Ethereum so it passes the 36-month screen.",
            "none (a longer IBIT history does not exist)", "M1, M2"),
        "stock_dividend_return": _entry(
            {"method": "monthly total return = price return + trailing 12-month dividend yield / 12"}, "method",
            "01_Equities_and_indices holds split-adjusted prices only (no dividend rows, no adjusted close). Dividends are "
            "added as a constant monthly yield from the S&P 500 financials file (Yahoo data via GitHub, retrieved 12 Nov 2026).",
            "adjusted-close or dividend history per stock", "M1, M2"),
        "trading_cost_per_dollar": _entry(
            0.001, "fraction of dollars traded",
            "Product_Cost_Dataset/transaction_costs.csv is empty (header only). Applied to ETF and stock trades in the taxable account.",
            "broker commission + bid-ask spread data", "M3"),
        "advisory_fee": _entry(
            0.0, "fraction per year",
            "Neither the CI nor the PI states an advisory fee and advisory_fee_schedules.csv is empty; 0 is "
            "used so the comparison is fee-neutral. Change it here to test an advisory program.",
            "advisory fee schedule (team decision)", "M2, M3"),
        "muni_interest_state_taxable_fraction": _entry(
            1.0, "fraction",
            "Fallback only: used when TAX_DATA_STANDARD ST-04 has no 'municipal_bond_out_of_state' row for the persona's state "
            "(v3.1 reads ST-04 first). National muni funds hold mostly out-of-state bonds. Federal: exempt.",
            "state ST-04 rule for municipal interest", "M2, M4"),
        "persona_gaps": _entry(
            {"risk.max_tolerable_loss": {"value_used": 0.20, "note": "listed in unknown_fields; mapped from 'moderate'"},
             "new_investment_from_income.amount": {"value_used": 0.0, "note": "null in persona"},
             "investment_income_on_taxable_holdings": {"note": "estimated from 12-month distribution yields x CI values"}},
            "various", "Persona fields that are null or placeholders but needed by M0-M4.",
            "client answers", "M0, M3, M4"),
        "m5_m6_persona_gaps": _entry(
            {"essential_spending_share": 0.60, "survivor_spending_fraction": 0.70, "checkpoint_ages": [67, 75]},
            "share / ages",
            "USER DECISION (13 Nov 2026): the persona has essential_spending_share = null, survivor_spending_fraction = null and "
            "checkpoint_ages = []; M5 guardrails need a spending floor, M6 needs the survivor fraction after the first death and "
            "checkpoint ages (the horizon age is always added).",
            "client answers", "M5, M6"),
        "state_capital_gains_treatment": _entry(
            {"IL": "as_ordinary_income"}, "rule",
            "TAX_DATA_STANDARD ST-03 has no IL rows; Illinois taxes capital gains at its flat income-tax rate.",
            "an IL ST-03 fact with evidence", "M4"),
    }


def write_synthetic_data(path: str | Path) -> dict:
    data = build_synthetic_data()
    Path(path).write_text(json.dumps(data, indent=2), encoding="utf-8")
    return data


def load_synthetic_data(path: str | Path, rd) -> dict:
    return json.loads(rd.text(path))


def val(syn: dict, key: str):
    """Shortcut: the value of one synthetic entry."""
    return syn[key]["value"]

"""Readers for the team's files: markdown samples (persona, CI, PI) and the standard data folders.

All CSVs are read as text first (TAX_DATA_STANDARD guide, convention 10) and converted only where needed.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

from ._paths import ASSET_DOMAINS


# --------------------------------------------------------------------------- JSON inputs (version 3)
def read_json_file(path: str | Path) -> dict:
    """Read a persona / CI / PI JSON file. A top-level `$schema` key, if present, is dropped."""
    obj = json.loads(Path(path).read_text(encoding="utf-8"))
    obj.pop("$schema", None)
    return obj


def schema_from_md(md_path: str | Path, rd) -> dict:
    """The JSON Schema embedded as the first ```json block of a schema markdown file."""
    text = rd.text(md_path)
    m = re.search(r"```json\s*(.*?)```", text, re.S)
    if not m:
        raise ValueError(f"No ```json schema block found in {md_path}")
    return json.loads(m.group(1))


# --------------------------------------------------------------------------- markdown samples (version 1-2 readers, kept)
def read_json_block(md_path: str | Path) -> dict:
    """Return the first ```json fenced block of a markdown file as a dict."""
    text = Path(md_path).read_text(encoding="utf-8")
    m = re.search(r"```json\s*(.*?)```", text, re.S)
    if not m:
        raise ValueError(f"No ```json block found in {md_path}")
    obj = json.loads(m.group(1))
    obj.pop("$schema", None)
    return obj


def _money(s: str) -> float:
    return float(s.replace("$", "").replace(",", "").strip())


def _pct(s: str) -> float:
    return float(s.replace("%", "").strip()) / 100.0


def read_pi_markdown(md_path: str | Path) -> dict:
    """Parse the bullet-style proposed-investment markdown into the CI schema layout.

    Expected layout (sample_proposed_investment.md):
      #...: PI_P01_001
      * **Persona ID:** P01            (header bullets)
      ### H01_401K                     (one section per holding)
      * **Account Type:** 401k_traditional
...
    """
    text = Path(md_path).read_text(encoding="utf-8")
    title = re.search(r"^#\s.*?:\s*(\S+)\s*$", text, re.M)
    out = {"pi_portfolio_id": title.group(1) if title else "PI_UNKNOWN", "holdings": []}
    header, *sections = re.split(r"^###\s+", text, flags=re.M)
    bullet = re.compile(r"^\*\s+\*\*(.+?):\*\*\s*(.*)$", re.M)
    hmap = {"Persona ID": "persona_id", "Generation Tier": "generation_tier",
            "Valuation Date": "valuation_date", "Total Market Value": "total_market_value"}
    for k, v in bullet.findall(header):
        if k in hmap:
            out[hmap[k]] = _money(v) if k == "Total Market Value" else v.strip()
    fmap = {"Account Type": "account_type", "Product Type": "product_type", "Holding Name": "holding_name",
            "Ticker/ID": "ticker_or_id", "Market Value": "market_value", "Cost Basis": "cost_basis",
            "Acquisition Date": "acquisition_date", "Expense Ratio": "expense_ratio",
            "Exit Fee Pct": "exit_fee_pct", "Is Synthetic": "is_synthetic"}
    for sec in sections:
        lines = sec.strip().splitlines()
        h = {"holding_id": lines[0].strip()}
        for k, v in bullet.findall(sec):
            v = v.strip()
            if k in fmap:
                key = fmap[k]
                if key in ("market_value", "cost_basis"):
                    h[key] = _money(v)
                elif key in ("expense_ratio", "exit_fee_pct"):
                    h[key] = _pct(v)
                elif key == "is_synthetic":
                    h[key] = v.lower() == "true"
                else:
                    h[key] = v
            elif k == "IRA Details":
                atb = re.search(r"After-tax basis:\s*\$([\d,\.]+)", v)
                pye = re.search(r"Prior year end balance:\s*\$([\d,\.]+)", v)
                h["ira_401k_details"] = {"after_tax_basis": _money(atb.group(1)) if atb else None,
                                         "prior_year_end_balance": _money(pye.group(1)) if pye else None}
        out["holdings"].append(h)
    return out


# --------------------------------------------------------------------------- asset data
def _read_csv(path: Path, rd) -> pd.DataFrame:   # optengine: every data read goes through the DataBundle `rd` (hashed for run.json; PROMPT rule 9)
    return rd.csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")


def load_prices(asset_root: str | Path, tickers: list[str], rd) -> pd.DataFrame:
    """Daily closing prices, wide (date x ticker).

    Rules: keep `close_as_published` (fallback `nav_usd`), one row per (ticker, date) taking the
    first source in file order, values converted to float.
    """
    frames = []
    for dom in ASSET_DOMAINS["prices"]:
        p = Path(asset_root) / dom / "prices.csv"
        if not p.exists():
            continue
        df = _read_csv(p, rd)
        df = df[df.product_id.isin(tickers)]
        if len(df):
            frames.append(df[["product_id", "date", "price_field", "close", "source_file"]])
    if not frames:
        raise FileNotFoundError("No price rows found for the requested tickers")
    df = pd.concat(frames)
    df["rank"] = df.price_field.map({"close_as_published": 0, "nav_usd": 1}).fillna(2)
    df = df[df.close != ""].sort_values(["product_id", "date", "rank"])
    df = df.drop_duplicates(["product_id", "date"], keep="first")
    df["close"] = df.close.astype(float)
    wide = df.pivot(index="date", columns="product_id", values="close")
    wide.index = pd.to_datetime(wide.index)
    return wide.sort_index()


def load_distributions(asset_root: str | Path, tickers: list[str], rd) -> pd.DataFrame:
    """One row per (ticker, ex_date) with amount per share and its tax character where known.

    Duplicate sources for the same ex_date are collapsed: rows with a character split
    (income / capital gains filled) win, then `loop_verified` sources, then the first row.
    """
    frames = []
    for dom in ASSET_DOMAINS["prices"]:
        p = Path(asset_root) / dom / "distributions.csv"
        if p.exists():
            d = _read_csv(p, rd)
            frames.append(d[d.product_id.isin(tickers)])
    d = pd.concat(frames) if frames else pd.DataFrame()
    if d.empty:
        return pd.DataFrame(columns=["product_id", "ex_date", "amount", "income", "qualified_income",
                                     "short_term_capital_gain", "long_term_capital_gain", "return_of_capital",
                                     "has_character"])
    num = ["income", "qualified_income", "short_term_capital_gain", "long_term_capital_gain",
           "return_of_capital", "total_per_share"]
    for c in num:
        d[c] = pd.to_numeric(d[c].replace("", np.nan), errors="coerce")
    parts = d[["income", "short_term_capital_gain", "long_term_capital_gain", "return_of_capital"]].sum(axis=1, min_count=1)
    d["amount"] = d.total_per_share.fillna(parts)
    d["has_character"] = d.income.notna() & (d.short_term_capital_gain.notna() | d.long_term_capital_gain.notna())
    d["is_loop"] = d.source_file.str.contains("loop_verified")
    d = d[d.amount.notna() & (d.amount > 0)]
    if "data_status" in d:
        d = d[d.data_status != "excluded_product"]           # ASSET_DATA_V2: flagged rows are skipped
    d = d.sort_values(["product_id", "ex_date", "has_character", "is_loop"], ascending=[True, True, False, False])
    d = d.drop_duplicates(["product_id", "ex_date"], keep="first")
    d["ex_date"] = pd.to_datetime(d.ex_date)
    # v3.2: the same payment recorded by two sources on nearby dates (ex-date vs record date) is kept once:
    # same product, within 5 days, amounts within 2% -> keep the better-ranked row (never add sources together)
    d = d.sort_values(["product_id", "ex_date"]).reset_index(drop=True)
    gap = d.groupby("product_id").ex_date.diff().dt.days
    prev_amt = d.groupby("product_id").amount.shift(1)
    twin = (gap <= 5) & ((d.amount - prev_amt).abs() <= 0.02 * prev_amt)
    d = d[~twin]
    return d[["product_id", "ex_date", "amount", "income", "qualified_income", "short_term_capital_gain",
              "long_term_capital_gain", "return_of_capital", "has_character"]].reset_index(drop=True)


def load_series(asset_root: str | Path, domain: str, series_ids: list[str], rd) -> pd.DataFrame:
    """Long table (series_id, date, value) for the requested series, values as float."""
    s = _read_csv(Path(asset_root) / domain / "series.csv", rd)
    s = s[s.series_id.isin(series_ids)].copy()
    s["value"] = pd.to_numeric(s.value, errors="coerce")
    s["date"] = pd.to_datetime(s.date)
    return s[["series_id", "date", "value"]].dropna().sort_values(["series_id", "date"])


def latest(series: pd.DataFrame, sid: str) -> tuple[float, str]:
    """Latest value and its date for one series id."""
    x = series[series.series_id == sid]
    if x.empty:
        raise KeyError(sid)
    r = x.iloc[-1]
    return float(r.value), r.date.strftime("%Y-%m-%d")


def monthly_total_returns(prices: pd.DataFrame, dists: pd.DataFrame, start: str, end: str) -> pd.DataFrame:
    """Month-end total returns with distributions reinvested: r_t = (P_t + D_t) / P_{t-1} - 1."""
    px = prices.resample("ME").last()
    out = {}
    for t in px.columns:
        p = px[t].dropna()
        d = dists[dists.product_id == t].set_index("ex_date").amount.resample("ME").sum()
        d = d.reindex(p.index).fillna(0.0)
        r = (p + d) / p.shift(1) - 1.0
        out[t] = r
    ret = pd.DataFrame(out)
    return ret.loc[(ret.index >= pd.Timestamp(start)) & (ret.index <= pd.Timestamp(end))]


def trailing_distribution_yield(prices: pd.DataFrame, dists: pd.DataFrame, ticker: str, asof: pd.Timestamp,
                                months: int = 12) -> dict:
    """12-month distributions / latest price, split by character where the data has it."""
    p = prices[ticker].dropna()
    p = p[p.index <= asof]
    if p.empty:
        return {"total": np.nan}
    price = float(p.iloc[-1])
    d = dists[(dists.product_id == ticker) & (dists.ex_date > asof - pd.DateOffset(months=months)) & (dists.ex_date <= asof)]
    total = float(d.amount.sum()) / price
    ch = d[d.has_character]
    res = {"total": total, "price": price, "n_payments": int(len(d)), "character_from_data": bool(len(ch) and len(ch) == len(d))}
    if res["character_from_data"]:
        res.update({
            "income": float(ch.income.fillna(0).sum()) / price,
            "qualified": float(ch.qualified_income.fillna(0).sum()) / price,
            "st_gain": float(ch.short_term_capital_gain.fillna(0).sum()) / price,
            "lt_gain": float(ch.long_term_capital_gain.fillna(0).sum()) / price,
            "roc": float(ch.return_of_capital.fillna(0).sum()) / price,
        })
    return res

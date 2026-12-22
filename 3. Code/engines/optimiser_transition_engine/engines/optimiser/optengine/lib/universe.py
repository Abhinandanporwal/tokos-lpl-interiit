"""Version 2 -- the full instrument universe from ASSET_DATA_STANDARD plus reference data.

Builds one master table with a row per ticker found in any `prices.csv` (domains 01-08):
kind (fund / stock / crypto / index / quote / duplicate), name, sleeve and where the sleeve came
from, expense ratio and its source, 12-month distribution yield and its source, and the monthly
total-return history used by the screens.

Reference data (folder `reference/`, each row carries its source and retrieval date):
  * sp500_constituents_github.csv   GICS sector of S&P 500 stocks (datasets/s-and-p-500-companies)
  * sp500_financials_github.csv     dividend yield and market cap (same project, Yahoo Finance data)
  * financedatabase_*.csv           category / sector fallback (JerBouma/FinanceDatabase)
  * web_expense_ratios.csv          issuer / StockAnalysis expense ratios for funds missing from the data
  * web_distribution_yields.csv     yields for funds with no distribution rows in the data
  * market_weights.json             Black-Litterman market sizes (see m2_inputs)
Fund names, expense ratios and benchmarks come first from the team's own SEC metadata file
(other_tables/.../fund_metadata.csv).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

PRICE_DOMAINS = ["01_Equities_and_indices", "02_ETFs_and_mutual_funds", "03_Bonds_and_nominal_Treasuries", "04_TIPS",
                 "05_Cash_and_T-bills", "06_Gold_and_commodities", "07_Bitcoin_and_Ethereum",
                 "08_Real_estate_listed_REIT_or_fund"]
SEC_META = "other_tables/02_ETFs_and_mutual_funds/facts_and_metadata/fund_metadata_SEC_all_funds__includes_fee_columns/fund_metadata.csv"
YAHOO_DIVS = "other_tables/00_INDEX_and_loop_reports/combined_files/yahoo_dividend_master_files/yahoo_dividend_history.csv"

# Tickers that are not investable instruments (step 1 of the screen)
NON_INSTRUMENTS = {
    "IVV_2": "duplicate price series of IVV",
    "GOLD_PRICE": "spot gold price series, not a fund",
    "USDT": "stablecoin quote currency",
    "BTCUSDT": "exchange trading pair (quote series)",
    "ETHUSDT": "exchange trading pair (quote series)",
    "NDX": "Nasdaq-100 index level, not a security",
    "BTC": "spot bitcoin: not held in brokerage/401(k) accounts; used only to extend IBIT's history",
    "ETH": "spot ether: not held in brokerage/401(k) accounts and no ether ETF in the data",
}

GICS = {"Information Technology": "sector_information_technology", "Health Care": "sector_health_care",
        "Financials": "sector_financials", "Consumer Discretionary": "sector_consumer_discretionary",
        "Consumer Staples": "sector_consumer_staples", "Energy": "sector_energy", "Industrials": "sector_industrials",
        "Materials": "sector_materials", "Utilities": "sector_utilities",
        "Communication Services": "sector_communication_services", "Real Estate": "us_real_estate"}

# Keyword rules on "fund name | benchmark | category" (first match wins).  Order matters.
FUND_RULES = [
    ("bitcoin", r"bitcoin"),
    ("us_large_blend", r"dow jones industrial average|large-cap total stock market"),
    ("us_factor_dividend", r"high yield dividend|dividend aristocrat"),
    ("us_dollar", r"dollar index"),
    ("cash", r"money market|money fund|prime advantage|0-3 month|1-3 month|treasury bill"),
    ("tips", r"inflation"),
    ("muni_bonds", r"\bmuni\b|\bmunicipal\b|tax-exempt|tax-free|tax exempt"),
    ("us_high_yield", r"high[- ]yield|high income|capital & income|capital and income"),
    ("intl_bonds", r"international bond|total international bond|global aggregate|ex-us.*bond|bond.*ex-us"),
    ("treasury_long", r"long-term treasury|long treasury|20\+ year|long-term government"),
    ("treasury_short", r"1-3 year treasury|short-term treasury"),
    ("treasury_intermediate", r"treasury|government income|intermediate-term government"),
    ("us_corporate_ig", r"corporate"),
    ("us_short_bond", r"short-term bond|limited term|1-5 year|short-term investment grade"),
    ("us_aggregate", r"aggregate|total bond|u\.s\. bond index|bond index fund|core bond"),
    ("gold", r"\bgold\b"),
    ("silver", r"silver"),
    ("commodities", r"commodit"),
    ("intl_real_estate", r"(ex-u\.s\.|global|international).*(real estate|reit)"),
    ("us_real_estate", r"real estate|reit"),
    # owner G3 (16 Nov 2026): a target-date fund is a target / retirement / freedom / lifepath name WITH a 20xx vintage year
    ("target_date", r"(target|retirement|freedom|lifepath)\D{0,25}20[2-7]\d|20[2-7]\d\D{0,12}(target|retirement|fund)"),
    ("multi_asset", r"allocation|balanced|target retirement|freedom|puritan|target date"),
    ("us_large_growth", r"nasdaq"),
    ("intl_emerging", r"emerging"),
    ("intl_total", r"total international|all cap ex us|acwi.*ex|ex u\.s\.|ex-u\.s\.|ex us"),
    ("intl_developed", r"eafe|developed|europe|international|ftse developed"),
    ("sector_information_technology", r"technology|semiconductor|software"),
    ("sector_health_care", r"health ?care|healthcare|biotech"),
    ("sector_financials", r"financial"),
    ("sector_energy", r"energy"),
    ("sector_industrials", r"industrial"),
    ("sector_consumer_discretionary", r"consumer discretionary"),
    ("sector_consumer_staples", r"consumer staples"),
    ("sector_utilities", r"utilit"),
    ("sector_materials", r"materials"),
    ("sector_communication_services", r"communication"),
    ("us_factor_dividend", r"dividend|aristocrat|quality|momentum|min vol|minimum volatility|low volatility|equal weight"),
    ("us_small_cap", r"small|russell 2000|\b600\b"),
    ("us_mid_cap", r"mid|\b400\b"),
    ("us_large_growth", r"growth"),
    ("us_large_value", r"value"),
    ("us_total_market", r"total (stock )?market|broad (stock )?market|3000|1500|total market|composite 1500|\btmi\b"),
    ("us_large_blend", r"500|1000|large|mega|s&p 100|dow jones industrial|blue chip"),
]

# which synthetic distribution-character group each sleeve uses
CHAR_GROUP = {"bitcoin": "crypto", "us_dollar": "currency", "cash": "cash", "tips": "tips", "muni_bonds": "muni_bonds",
              "us_high_yield": "us_bonds", "intl_bonds": "us_bonds", "treasury_long": "us_bonds",
              "treasury_short": "us_bonds", "treasury_intermediate": "us_bonds", "us_corporate_ig": "us_bonds",
              "us_short_bond": "us_bonds", "us_aggregate": "us_bonds", "gold": "gold", "silver": "gold",
              "commodities": "commodities", "intl_real_estate": "reit", "us_real_estate": "reit",
              "multi_asset": "multi_asset", "intl_emerging": "intl_equity", "intl_total": "intl_equity",
              "intl_developed": "intl_equity", "target_date": "multi_asset"}


def _rd(p, rd) -> pd.DataFrame:   # optengine: every data read goes through the DataBundle `rd` (hashed for run.json; PROMPT rule 9)
    return rd.csv(p, dtype=str, keep_default_na=False, encoding="utf-8-sig", low_memory=False)


# --------------------------------------------------------------------------- prices and distributions
PRICE_FIELD_RANK = ["close_as_published", "nav_usd", "market_close_usd", "close_usd_yahoo", "nav_per_share_ishares"]
DUPLICATE_LISTINGS = {"IVV_2"}          # ASSET_DATA_V2 limitations 1.7: second listing of IVV, not a product


def load_all_prices(asset_root: str | Path, rd) -> pd.DataFrame:
    """Daily closes, long (product, date), every domain.

    v3.2 (ASSET_DATA_V2 limitations 1.8, 2.4, 5): ONE price field per product (the best-ranked field the product has;
    sources are never mixed across dates), rows labelled `excluded_product` and duplicate listings are skipped, and
    iShares NAV (weekend dates) is used only when a product has nothing else. Exception, as the data documents
    suggest: crypto uses its own series and Yahoo closes only for dates before that series starts.
    """
    frames = []
    for dom in PRICE_DOMAINS:
        p = Path(asset_root) / dom / "prices.csv"
        if not p.exists():
            continue
        cols = rd.csv(p, nrows=0).columns
        use = [c for c in ["product_id", "date", "price_field", "close", "volume", "data_status", "source_file"] if c in cols]
        df = rd.csv(p, usecols=use, dtype=str, keep_default_na=False)
        for c in ("data_status", "source_file"):
            if c not in df:
                df[c] = ""
        df["domain"] = dom[:2]
        frames.append(df)
    df = pd.concat(frames)
    df = df[(df.close != "") & (df.data_status != "excluded_product") & ~df.product_id.isin(DUPLICATE_LISTINGS)]
    rank = {f: i for i, f in enumerate(PRICE_FIELD_RANK)}
    df["rank"] = df.price_field.map(rank).fillna(len(rank))
    best = df.groupby("product_id")["rank"].min()
    df = df[df["rank"] == df.product_id.map(best)].copy()
    # one source file per product too (SGOV, PDBC, GOLD_PRICE have several): the file with the longest history
    n = df.groupby(["product_id", "source_file"]).size().rename("n").reset_index()
    keep = n.sort_values(["product_id", "n"], ascending=[True, False]).drop_duplicates("product_id")
    df = df.merge(keep[["product_id", "source_file"]], on=["product_id", "source_file"])
    # crypto splice (documented): Yahoo closes before the product's own series starts
    crypto = df.domain == "07"
    if crypto.any():
        full = pd.concat(frames)
        y = full[(full.domain == "07") & (full.price_field == "close_usd_yahoo") & (full.close != "")
                 & (full.data_status != "excluded_product")]
        first = df[crypto].groupby("product_id").date.min()
        y = y[y.product_id.isin(first.index) & (y.date < y.product_id.map(first))].assign(rank=rank["close_usd_yahoo"])
        y = y.sort_values("source_file").drop_duplicates(["product_id", "date"])
        df = pd.concat([df, y[df.columns]])
    if df.duplicated(["product_id", "date"]).any():
        raise ValueError("load_all_prices: duplicate (product, date) rows after source selection")
    df["close"] = df.close.astype(float)
    df["volume"] = pd.to_numeric(df.volume, errors="coerce")
    df["date"] = pd.to_datetime(df.date)
    return df[["product_id", "date", "close", "volume", "domain"]].sort_values(["product_id", "date"]).reset_index(drop=True)


def load_all_distributions(asset_root: str | Path, rd) -> pd.DataFrame:
    """Distribution rows from every domain plus the Yahoo dividend history file (amount only)."""
    from .io_utils import load_distributions  # reuse v1 de-duplication rules
    tick = sorted({t for dom in PRICE_DOMAINS[1:] if (Path(asset_root) / dom / "distributions.csv").exists()
                   for t in _rd(Path(asset_root) / dom / "distributions.csv", rd).product_id})
    d = load_distributions(asset_root, tick, rd)
    y = Path(asset_root) / YAHOO_DIVS
    if y.exists():
        yd = _rd(y, rd)
        yd = yd.assign(product_id=yd.ticker, ex_date=pd.to_datetime(yd.date), amount=pd.to_numeric(yd.dividend))
        yd = yd[~yd.set_index(["product_id", "ex_date"]).index.isin(d.set_index(["product_id", "ex_date"]).index)]
        for c in ["income", "qualified_income", "short_term_capital_gain", "long_term_capital_gain", "return_of_capital"]:
            yd[c] = np.nan
        yd["has_character"] = False
        d = pd.concat([d, yd[d.columns]], ignore_index=True)
    return d.sort_values(["product_id", "ex_date"]).reset_index(drop=True)


def monthly_returns(px: pd.DataFrame, dists: pd.DataFrame, start: str, end: str,
                    stock_yield: dict | None = None) -> pd.DataFrame:
    """Month-end total returns. Funds: (P_t + D_t)/P_{t-1} - 1 with distribution rows.
    Stocks (no dividend rows in the data): price return + trailing dividend yield / 12."""
    wide = px.pivot(index="date", columns="product_id", values="close").resample("ME").last()
    dsum = (dists.groupby(["product_id", pd.Grouper(key="ex_date", freq="ME")]).amount.sum()
            .unstack(0).reindex(wide.index).fillna(0.0))
    dsum = dsum.reindex(columns=wide.columns, fill_value=0.0)
    r = (wide + dsum) / wide.shift(1) - 1.0
    r = r.where(wide.notna() & wide.shift(1).notna())
    if stock_yield:
        for t, y in stock_yield.items():
            if t in r and not np.isnan(y):
                r[t] = r[t] + y / 12.0
    return r.loc[(r.index >= pd.Timestamp(start)) & (r.index <= pd.Timestamp(end))]


# --------------------------------------------------------------------------- reference data
def load_reference(ref_dir: str | Path, asset_root: str | Path, rd) -> dict:
    ref = Path(ref_dir)
    out = {
        "sec": _rd(Path(asset_root) / SEC_META, rd).drop_duplicates("ticker").set_index("ticker"),
        "sp500": rd.csv(ref / "sp500_constituents_github.csv").assign(
            Symbol=lambda d: d.Symbol.str.replace(".", "-", regex=False)).set_index("Symbol"),
        "sp500_fin": rd.csv(ref / "sp500_financials_github.csv").assign(
            Symbol=lambda d: d.Symbol.str.replace(".", "-", regex=False)).set_index("Symbol"),
        "fd_eq": rd.csv(ref / "financedatabase_us_equities.csv").drop_duplicates("symbol").set_index("symbol"),
        "fd_etf": rd.csv(ref / "financedatabase_etfs.csv").drop_duplicates("symbol").set_index("symbol"),
        "fd_fund": rd.csv(ref / "financedatabase_funds.csv").drop_duplicates("symbol").set_index("symbol"),
        "web_er": rd.csv(ref / "web_expense_ratios.csv").set_index("ticker"),
        "web_yield": rd.csv(ref / "web_distribution_yields.csv").set_index("ticker"),
        "web_stock_yield": rd.csv(ref / "web_stock_dividend_yields.csv").set_index("ticker"),
        "market_weights": json.loads(rd.text(ref / "market_weights.json")),
    }
    return out


def _fund_text(t, ref) -> tuple[str, str]:
    sec, fe, ff = ref["sec"], ref["fd_etf"], ref["fd_fund"]
    name = bench = cat = ""
    src = []
    if t in sec.index:
        name, bench = sec.loc[t, "fund_name"], sec.loc[t, "benchmark"]
        if name:
            src.append("SEC fund metadata (team data)")
    for db, nm in ((fe, "FinanceDatabase ETFs"), (ff, "FinanceDatabase funds")):
        if t in db.index:
            name = name or str(db.loc[t, "name"])
            cat = f"{db.loc[t, 'category_group']} {db.loc[t, 'category']}"
            src.append(nm)
            break
    return f"{name} | {bench}".lower(), "; ".join(src) or "none", cat.lower().replace("developed markets", "")


def classify(t: str, domain: str, ref: dict, target_date_rule: bool = True) -> dict:
    """Return kind, name, sleeve and the evidence used."""
    if t in NON_INSTRUMENTS:
        return {"kind": "excluded", "name": "", "sleeve": "", "sleeve_source": NON_INSTRUMENTS[t]}
    if domain == "07":
        kind = "crypto"
    elif domain == "01" or (domain == "08" and (t in ref["sp500"].index or t in ref["fd_eq"].index)
                            and t not in ref["fd_etf"].index):
        kind = "stock"
    else:
        kind = "fund"
    if kind == "stock":
        if t in ref["sp500"].index:
            sec_name, name, s = ref["sp500"].loc[t, "GICS Sector"], ref["sp500"].loc[t, "Security"], "S&P 500 constituents (GICS)"
        elif t in ref["fd_eq"].index:
            sec_name, name, s = ref["fd_eq"].loc[t, "sector"], ref["fd_eq"].loc[t, "name"], "FinanceDatabase equities"
        else:
            return {"kind": kind, "name": "", "sleeve": "", "sleeve_source": "no sector found"}
        return {"kind": kind, "name": name, "sleeve": GICS.get(sec_name, ""), "sleeve_source": s}
    text, src, fdcat = _fund_text(t, ref)
    if t == "VFIFX":
        return {"kind": "fund", "name": "Vanguard Target Retirement 2050 (synthetic blend proxy)", "sleeve": "target_date",
                "sleeve_source": "CI holding"}
    if t == "CASH_SWEEP":
        return {"kind": "fund", "name": "High Yield Cash Sweep (CI)", "sleeve": "cash", "sleeve_source": "CI holding"}
    # 1) rules on fund name + benchmark (team SEC data first); 2) FinanceDatabase category as fallback
    for txt, how in ((text, "name/benchmark"), (fdcat, "FinanceDatabase category")):
        for sleeve, pat in FUND_RULES:
            if sleeve == "target_date" and not target_date_rule:      # owner G3 off: v4.3 (multi_asset)
                continue
            if txt and re.search(pat, txt):
                return {"kind": kind, "name": text.split(" | ")[0], "sleeve": sleeve,
                        "sleeve_source": f"{src}; {how} rule '{pat}'"}
    return {"kind": kind, "name": text.split(" | ")[0], "sleeve": "", "sleeve_source": f"{src}; no rule matched"}


def expense_ratio(t: str, kind: str, ref: dict, ci_er: dict, cost_tables: dict, facts_er: dict) -> tuple[float, str]:
    """CI/PI file (when stated) > team SEC metadata > COSTS_V2 product table (display column) > domain facts.csv > web.
    Stocks: 0. A missing value is returned as NaN and handled (flagged) in M2, never as 0."""
    if kind == "stock":
        return 0.0, "n/a (single stock)"
    if t in ci_er and pd.notna(ci_er[t]):
        return float(ci_er[t]), "CI/PI file"
    sec = ref["sec"]
    if t in sec.index:
        v = sec.loc[t, "expense_ratio_net"] or sec.loc[t, "expense_ratio_gross"]
        if v:
            return float(v), "SEC fund metadata (team data, net else gross)"
    prod = cost_tables.get("product")
    if prod is not None and t in prod.index:
        v = prod.loc[t, "expense_ratio_percent_INFO_ONLY_do_not_charge"]
        if v not in ("", None):
            return float(v) / 100, "COSTS_V2/COST_TABLE_BY_PRODUCT (percent / 100)"
    if t in facts_er:
        return facts_er[t], "asset data facts.csv"
    if t in ref["web_er"].index:
        r = ref["web_er"].loc[t]
        return float(r.expense_ratio), f"web: {r.source} (retrieved {r.retrieved_on})"
    return np.nan, "not found"


def facts_expense_ratios(asset_root, rd) -> dict:
    out = {}
    for dom in ["03_Bonds_and_nominal_Treasuries", "04_TIPS", "06_Gold_and_commodities"]:
        p = Path(asset_root) / dom / "facts.csv"
        if not p.exists():
            continue
        f = _rd(p, rd)
        for _, r in f.iterrows():
            if r.field in ("expense_ratio",):
                out[r.product_id] = float(r.value)
            elif r.field in ("total_expense_ratio_pct", "gross_expense_ratio_pct"):
                out[r.product_id] = float(r.value) / 100
    return out


def distribution_yield(t: str, kind: str, dists: pd.DataFrame, px_last: dict, asof: pd.Timestamp, ref: dict) -> tuple[float, str, dict]:
    """12-month yield and its character split where the data has it."""
    if kind == "stock":
        fin = ref["sp500_fin"]
        if t in fin.index and not pd.isna(fin.loc[t, "Dividend Yield"]):
            return float(fin.loc[t, "Dividend Yield"]), "S&P 500 financials (Yahoo via datahub/GitHub)", {}
        d = dists[(dists.product_id == t) & (dists.ex_date > asof - pd.DateOffset(months=12)) & (dists.ex_date <= asof)]
        if len(d) and t in px_last:
            return float(d.amount.sum()) / px_last[t], "dividend rows in data (Yahoo history)", {}
        if t in ref["web_stock_yield"].index:
            r = ref["web_stock_yield"].loc[t]
            return float(r.dividend_yield), f"web: {r.source} (retrieved {r.retrieved_on})", {}
        return np.nan, "not found", {}
    d = dists[(dists.product_id == t) & (dists.ex_date > asof - pd.DateOffset(months=12)) & (dists.ex_date <= asof)]
    if len(d) and t in px_last:
        tot = float(d.amount.sum()) / px_last[t]
        ch = d[d.has_character]
        split = {}
        if len(ch) and len(ch) == len(d):
            p = px_last[t]
            split = {"income": ch.income.fillna(0).sum() / p, "qualified": ch.qualified_income.fillna(0).sum() / p,
                     "st_gain": ch.short_term_capital_gain.fillna(0).sum() / p,
                     "lt_gain": ch.long_term_capital_gain.fillna(0).sum() / p}
        return tot, "distribution rows in data", split
    if t in ref["web_yield"].index:
        r = ref["web_yield"].loc[t]
        return float(r.yield_12m), f"web: {r.source}", {}
    if kind == "crypto":
        return 0.0, "crypto fund pays no distributions", {}
    return np.nan, "not found", {}


def build_master(asset_root, ref, px: pd.DataFrame, dists: pd.DataFrame, ci_er: dict, cost_tables: dict,
                 cfg: dict, rd, target_date_rule: bool = True) -> pd.DataFrame:
    """optengine: step 2 calls this with ci_er = {} (household-independent, cached per Engine); the household's stated
    expense ratios are laid over a copy by apply_ci_expense_ratios (same precedence: the CI/PI file wins)."""
    asof = pd.Timestamp(cfg["asset_window_end"])
    last = px[px.date <= asof].sort_values("date").groupby("product_id").close.last().to_dict()
    dom = px.groupby("product_id").domain.first().to_dict()
    facts_er = facts_expense_ratios(asset_root, rd)
    rows = []
    for t in sorted(dom):
        c = classify(t, dom[t], ref, target_date_rule)
        er, er_src = expense_ratio(t, c["kind"], ref, ci_er, cost_tables, facts_er) if c["kind"] != "excluded" else (np.nan, "")
        if c["kind"] != "excluded":
            y, y_src, split = distribution_yield(t, c["kind"], dists, last, asof, ref)
        else:
            y, y_src, split = np.nan, "", {}
        rows.append({"instrument": t, "domain": dom[t], **c, "expense_ratio": er, "er_source": er_src,
                     "dist_yield": y, "yield_source": y_src, "dist_split": split})
    return pd.DataFrame(rows)


def apply_ci_expense_ratios(master: pd.DataFrame, ci_er: dict) -> pd.DataFrame:
    """optengine: the household part of build_master. expense_ratio returns the CI/PI file's value first for every
    non-stock, non-excluded product, so overlaying it on a master built with ci_er = {} gives the same table."""
    m = master.copy()
    for t, v in ci_er.items():
        if pd.isna(v):
            continue
        hit = (m.instrument == t) & ~m.kind.isin(["stock", "excluded"])
        m.loc[hit, ["expense_ratio", "er_source"]] = [float(v), "CI/PI file"]
    return m

"""D layer, step 1: build the monthly panel from the final asset bundle (ASSET_DATA_V2), once.

Rules (README / LIMITATIONS_AND_CONSTRAINTS of the bundle; ARCHITECTURE section 6):
  * Prices are already split-adjusted; splits.csv only records events and is NEVER applied again.
  * ONE price source per product: the price_field with the most rows (ties: FIELD_ORDER). Same date twice: first row.
    `adjusted_close` is never used (it would count distributions twice).
  * Distributions: one source per payment. The product's primary source is the source_file with the most rows
    (ties: the one with more qualified values); another source fills only an ex-date the primary has no payment
    within +-DIST_MATCH_DAYS of. Rows of one payment in one source are summed (the bundle's rule).
  * Monthly total return  r_m = (P_m + D_m) / P_(m-1) - 1   P = last price of month m, D = distributions with ex-date in m.
  * Income by tax character, each as a fraction of P_(m-1):
        q    qualified dividends                       (qualified_income where known)
        o    ordinary, non-qualified                    (income - qualified; short-term capital gain distributions)
        lt   long-term capital gain distributions       (long_term_capital_gain + capital_gain_unsplit)
        roc  return of capital                          (no tax; lowers basis)
        ex   tax-exempt interest                        (municipal funds: basis rule_tax_exempt_interest)
        unk  dividends whose character is unknown       (qualified status unknown; single stocks; 'other')
    `unk_q_base` per product = the share of `unk` treated as qualified in the BASE case (the band is 0..1).
  * No forward-fill. A month with no price is NaN and so is the next return.
  * Excluded products (7 foreign companies, USDT) and the duplicate listing IVV_2 are skipped.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

import numpy as np
import pandas as pd

FOLDERS = ["01_Equities_and_indices", "02_ETFs_and_mutual_funds", "03_Bonds_and_nominal_Treasuries", "04_TIPS",
           "05_Cash_and_T-bills", "06_Gold_and_commodities", "07_Bitcoin_and_Ethereum", "08_Real_estate_listed_REIT_or_fund"]
FIELD_ORDER = ["close_as_published", "nav_usd", "nav_per_share_ishares", "market_close_usd", "close_usd_yahoo", "nav"]
SKIP = {"IVV_2"}
DIST_MATCH_DAYS = 10
DUP_DAYS, DUP_REL = 3, 0.10        # two payments <= 3 days apart with amounts within 10%: one payment listed twice
BASE_MONTH = "2016-11"
LAST_MONTH = "2026-10"
BIG_MOVE = 0.40
REIT_STOCKS = {"DOC", "O", "REG"}          # REITs filed in folder 01 (bundle catalogue note)
INTEREST_FOLDERS = {"03_Bonds_and_nominal_Treasuries", "04_TIPS", "05_Cash_and_T-bills"}

RF_SERIES = "treasury_bill_rates:bill_13wk_coupon_equiv_pct"
CPI_SERIES = "CPIAUCNS"
DEPOSIT_SERIES = {
    "savings": "Savings | National Rate",
    "interest_checking": "Interest Checking | National Rate",
    "money_market_deposit": "Money Market <100M | National Rate",
    "cd_3m": "3 month CD <100M | National Rate", "cd_6m": "6 month CD <100M | National Rate",
    "cd_12m": "12 month CD <100M | National Rate", "cd_24m": "24 month CD <100M | National Rate",
    "cd_36m": "36 month CD <100M | National Rate", "cd_48m": "48 month CD <100M | National Rate",
    "cd_60m": "60 month CD <100M | National Rate",
}


def month_list(first=BASE_MONTH, last=LAST_MONTH):
    return [str(p) for p in pd.period_range(first, last, freq="M")]


def _num(df, cols):
    for c in cols:
        if c in df:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


def _prices(root: Path, folder: str, keep: set):
    f = root / folder / "prices.csv"
    df = pd.read_csv(f, usecols=["product_id", "date", "price_field", "close"], dtype={"product_id": str, "price_field": str, "date": str})
    df = df[df["product_id"].isin(keep)]
    df["close"] = pd.to_numeric(df["close"], errors="coerce")
    df = df.dropna(subset=["close", "date"])
    df = df[df["close"] > 0]
    return df


def _choose_field(g: pd.DataFrame) -> str:
    c = g["price_field"].value_counts()
    top = c[c == c.max()].index.tolist()
    return sorted(top, key=lambda x: FIELD_ORDER.index(x) if x in FIELD_ORDER else 99)[0]


def _dist_payments(rows: pd.DataFrame, is_stock: bool, exempt_years: set):
    """-> DataFrame per payment (ex_date): total, q, o, lt, roc, ex, unk; plus source notes."""
    if rows.empty:
        return pd.DataFrame(), {}
    rows = rows.dropna(subset=["ex_date"]).copy()
    rows["ex_date"] = pd.to_datetime(rows["ex_date"], errors="coerce")
    rows = rows.dropna(subset=["ex_date"])
    comps = ["income", "qualified_income", "short_term_capital_gain", "long_term_capital_gain", "return_of_capital",
             "other", "capital_gain_unsplit", "total_per_share"]
    _num(rows, comps)
    stats = rows.groupby("source_file").agg(n=("ex_date", "size"), nq=("qualified_income", lambda s: s.notna().sum()))
    order = stats.sort_values(["n", "nq"], ascending=False).index.tolist()
    primary = order[0]
    chosen = [rows[rows["source_file"] == primary]]
    taken = sorted(chosen[0]["ex_date"].unique())
    filled = 0
    for src in order[1:]:
        r = rows[rows["source_file"] == src]
        for d in sorted(r["ex_date"].unique()):
            if taken and min(abs((pd.Timestamp(d) - pd.Timestamp(t)).days) for t in taken) <= DIST_MATCH_DAYS:
                continue
            chosen.append(r[r["ex_date"] == d])
            taken.append(d)
            filled += 1
    r = pd.concat(chosen, ignore_index=True)

    # payment level (one source per payment, rows of a payment summed): a qualified value may sit on another row of the payment
    parts = ["income", "short_term_capital_gain", "long_term_capital_gain", "return_of_capital", "other", "capital_gain_unsplit"]
    r = r.copy()
    r["has_parts"] = r[parts].notna().any(axis=1)
    r["row_total"] = r["total_per_share"].where(r["total_per_share"].notna(), r[parts].sum(axis=1, min_count=1))
    status = r["qualified_income_status"].fillna("")
    r["inc"] = r["income"].fillna(0.0)
    r["inc_unknown"] = np.where(status.eq("unknown") | (r["qualified_income"].isna() & ~status.isin(["on_another_row_of_this_payment"])), r["inc"], 0.0)
    r["qv"] = r["qualified_income"].fillna(0.0)
    r["st"] = r["short_term_capital_gain"].fillna(0.0)
    r["ltc"] = r["long_term_capital_gain"].fillna(0.0) + r["capital_gain_unsplit"].fillna(0.0)
    r["rc"] = r["return_of_capital"].fillna(0.0)
    r["oth"] = r["other"].fillna(0.0) + np.where(r["has_parts"], 0.0, r["row_total"].fillna(0.0))   # only a total printed: unknown
    g = r.groupby("ex_date").agg(total=("row_total", "sum"), inc=("inc", "sum"), inc_unknown=("inc_unknown", "sum"), qv=("qv", "sum"),
                                  st=("st", "sum"), ltc=("ltc", "sum"), rc=("rc", "sum"), oth=("oth", "sum"))
    g = g[g["total"].abs() > 0]
    pay = pd.DataFrame(index=g.index)
    pay["total"] = g["total"]
    yrs = g.index.year
    is_ex = np.array([y in exempt_years for y in yrs], dtype=bool)
    known_inc = (g["inc"] - g["inc_unknown"]).clip(lower=0.0)
    if is_stock:
        q = pd.Series(0.0, index=g.index)
        unk_inc = g["inc"]
    else:
        q = np.minimum(g["qv"], known_inc)
        unk_inc = g["inc_unknown"]
    pay["q"] = np.where(is_ex, 0.0, q)
    pay["o"] = np.where(is_ex, 0.0, (known_inc - q).clip(lower=0.0) if not is_stock else 0.0) + g["st"]
    pay["ex"] = np.where(is_ex, g["inc"], 0.0)
    pay["unk"] = np.where(is_ex, 0.0, unk_inc) + g["oth"]
    pay["lt"] = g["ltc"]
    pay["roc"] = g["rc"]
    gap = pay["total"] - pay[["q", "o", "lt", "roc", "ex", "unk"]].sum(axis=1)
    pay["unk"] = (pay["unk"] + gap.where(gap.abs() > 1e-9, 0.0)).clip(lower=0.0)   # printed total differs from its parts: unknown character
    # the same payment listed twice by a source, a day or so apart (found: VBTLX 2017, month-end AND the 1st): keep the first
    pay = pay.sort_index()
    drop, last_kept = [], None
    for d, tot in pay["total"].items():
        if last_kept is not None and (d - last_kept[0]).days <= DUP_DAYS and abs(tot - last_kept[1]) <= DUP_REL * max(abs(tot), abs(last_kept[1])):
            drop.append(d)
            continue
        last_kept = (d, tot)
    pay = pay.drop(index=drop)
    note = {"primary_source": primary, "sources": len(order), "payments_filled_from_other_sources": filled,
            "duplicate_payments_dropped": [str(d.date()) for d in drop]}
    return pay, note


def _series(root: Path, folder: str, ids: list):
    f = root / folder / "series.csv"
    s = pd.read_csv(f, usecols=["series_id", "date", "value"], dtype=str)
    s = s[s["series_id"].isin(ids)].copy()
    s["value"] = pd.to_numeric(s["value"], errors="coerce")
    s["date"] = pd.to_datetime(s["date"], errors="coerce")
    return s.dropna()


def _monthly_rate(s: pd.Series, months: list):
    """annual % rate observed -> monthly return earned in month m at the rate seen at the end of month m-1."""
    m = s.groupby(s.index.to_period("M")).last()
    m.index = m.index.astype(str)
    lvl = m.reindex(months)
    r = (1 + lvl.shift(1) / 100.0) ** (1 / 12) - 1
    return r.iloc[1:].values


def _spinoff_flags(root: Path):
    txt = (root / "LIMITATIONS_AND_CONSTRAINTS.md").read_text(encoding="utf-8", errors="ignore")
    out = []
    for m in re.finditer(r"^\|\s*([A-Z.]+)\s*\|\s*(\d{4}-\d{2}-\d{2})\s*\|\s*x([\d.]+)", txt, re.M):
        out.append((m.group(1), m.group(2), float(m.group(3))))
    return out


def build(asset_root, out_dir, log=print):
    t0 = time.time()
    root, out = Path(asset_root), Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    cat = pd.read_csv(root / "PRODUCT_CATALOGUE.csv", dtype=str)
    excluded = set(cat.loc[cat["excluded_product"].str.lower() == "yes", "product_id"]) | SKIP
    months = month_list()
    rmonths = months[1:]
    share = pd.read_csv(root / "other_tables/fund_tax_character/fund_qualified_dividend_share.csv", dtype=str)
    exempt = share[share["basis"] == "rule_tax_exempt_interest"].groupby("product_id")["year"].apply(lambda y: {int(v) for v in y}).to_dict()
    spin = _spinoff_flags(root)

    ids, folder_of, P, meta = [], {}, [], {}
    dist_tables = {}
    wanted = set(cat["product_id"]) - excluded
    for folder in FOLDERS:
        keep = wanted - set(ids)              # a product's rows may sit in another folder than its catalogue domain (DOC, O, REG)
        if not keep:
            continue
        px = _prices(root, folder, keep)
        dpath = root / folder / "distributions.csv"
        dist = pd.read_csv(dpath, dtype=str) if dpath.exists() else pd.DataFrame(columns=["product_id"])
        for pid, g in px.groupby("product_id"):
            field = _choose_field(g)
            s = g[g["price_field"] == field].drop_duplicates("date", keep="first")
            s = pd.Series(s["close"].values, index=pd.to_datetime(s["date"])).sort_index()
            mlast = s.groupby(s.index.to_period("M")).last()
            mlast.index = mlast.index.astype(str)
            lastday = s.index.max()
            row = mlast.reindex(months).values.astype(float)
            # part month at the end: months after LAST_MONTH are not in the list; a series that stops early inside the list keeps NaN
            is_stock = folder == "01_Equities_and_indices"
            pay, note = _dist_payments(dist[dist["product_id"] == pid], is_stock, exempt.get(pid, set()))
            ids.append(pid)
            folder_of[pid] = folder
            P.append(row)
            dist_tables[pid] = pay
            meta[pid] = {"folder": folder, "price_field": field, "first_price": str(s.index.min().date()), "last_price": str(lastday.date()),
                         "distributions": note or None, "flags": []}
        log(f"  {folder}: {len(keep)} products, {time.time() - t0:.0f}s")

    N, T = len(ids), len(rmonths)
    P = np.array(P)
    D = {k: np.zeros((N, T)) for k in ("total", "q", "o", "lt", "roc", "ex", "unk")}
    pos = {m: i for i, m in enumerate(rmonths)}
    for i, pid in enumerate(ids):
        pay = dist_tables[pid]
        if pay is None or len(pay) == 0:
            meta[pid]["return_type"] = "price_only"
            continue
        meta[pid]["return_type"] = "total_return"
        pm = pay.groupby(pay.index.to_period("M").astype(str)).sum()
        for m, rowv in pm.iterrows():
            j = pos.get(m)
            if j is not None:
                for k in D:
                    D[k][i, j] = rowv[k]
    prev, cur = P[:, :-1], P[:, 1:]
    with np.errstate(invalid="ignore", divide="ignore"):
        ret = (cur + D["total"]) / prev - 1.0
        inc = {k: D[k] / prev for k in ("q", "o", "lt", "roc", "ex", "unk")}
    bad = np.isnan(prev) | np.isnan(cur)
    ret[bad] = np.nan
    for k in inc:
        inc[k][bad] = np.nan

    # base qualified share of unknown-character dividends, per product
    unk_q_base = np.zeros(N)
    for i, pid in enumerate(ids):
        f = folder_of[pid]
        known_q, known_o = np.nansum(inc["q"][i]), np.nansum(inc["o"][i])
        if f == "01_Equities_and_indices":
            b, why = (0.0, "REIT stock: ordinary") if pid in REIT_STOCKS else (1.0, "US single stock: assumed qualified (holding period met)")
        elif f == "08_Real_estate_listed_REIT_or_fund":
            b, why = 0.0, "real estate: REIT dividends are ordinary"
        elif f in INTEREST_FOLDERS:
            b, why = 0.0, "interest income: ordinary"
        elif known_q + known_o > 0:
            b, why = known_q / (known_q + known_o), "own known payments"
        else:
            b, why = 0.5, "no known payment: midpoint, band 0..1"
        unk_q_base[i] = b
        meta[pid]["unk_q_base"] = {"value": round(float(b), 4), "why": why}
        valid = ~np.isnan(ret[i])
        if valid.any():
            meta[pid]["first_month"] = rmonths[int(np.argmax(valid))]
            meta[pid]["last_month"] = rmonths[len(valid) - 1 - int(np.argmax(valid[::-1]))]
            holes = int((~valid[int(np.argmax(valid)):len(valid) - int(np.argmax(valid[::-1]))]).sum())
            if holes:
                meta[pid]["flags"].append(f"{holes} month(s) without a price inside its history")
        else:
            meta[pid]["first_month"] = meta[pid]["last_month"] = None
            meta[pid]["flags"].append("no monthly return")
        big = [rmonths[j] for j in np.where(np.abs(np.nan_to_num(ret[i])) > BIG_MOVE)[0]]
        if big:
            meta[pid]["flags"].append("monthly move above 40%: " + ", ".join(big))
    for pid, d, x in spin:
        if pid in meta:
            meta[pid]["flags"].append(f"corporate action not resolved in the data on {d} (level step x{x}): returns around it may be false")

    # reference series
    rs = _series(root, "05_Cash_and_T-bills", [RF_SERIES] + list(DEPOSIT_SERIES.values()))
    rf = _monthly_rate(rs[rs["series_id"] == RF_SERIES].set_index("date")["value"].sort_index(), months)
    deps = {k: _monthly_rate(rs[rs["series_id"] == v].set_index("date")["value"].sort_index(), months) for k, v in DEPOSIT_SERIES.items()}
    cs = _series(root, "12_Cross_cutting_inflation_and_reference", [CPI_SERIES]).set_index("date")["value"].sort_index()
    cpi = cs.groupby(cs.index.to_period("M")).last()
    cpi.index = cpi.index.astype(str)
    cpi = cpi.reindex(months).values

    np.savez_compressed(out / "panel.npz", ids=np.array(ids), months=np.array(rmonths), price=P, ret=ret,
                        unk_q_base=unk_q_base, rf=rf, cpi=cpi, **{f"inc_{k}": v for k, v in inc.items()},
                        **{f"dep_{k}": v for k, v in deps.items()})
    info = {"built": time.strftime("%Y-%m-%d %H:%M"), "source": str(root), "base_month": BASE_MONTH, "months": [rmonths[0], rmonths[-1], T],
            "products": N, "rf_series": RF_SERIES, "cpi_series": CPI_SERIES, "deposit_series": DEPOSIT_SERIES,
            "excluded": sorted(excluded), "seconds": round(time.time() - t0, 1)}
    (out / "panel_meta.json").write_text(json.dumps({"info": info, "products": meta}, indent=1))
    log(f"panel: {N} products x {T} months in {time.time() - t0:.0f}s -> {out}")
    return info

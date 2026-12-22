"""Price model, layer 1 (data): monthly real total returns per product from inputs/ASSET_DATA_V2.

Rules taken from the data's README (PRICE_MODEL_SPEC.md section 5):
- prices are already split-adjusted and fund prices already contain the fee: do not adjust again;
- ONE price source and ONE payment source per product (sources overlap, never add them);
- a blank cell is unknown, never zero; a payment date is ex_date, else record_date, else payable_date (O-26);
- a payment is total_per_share, else the sum of its non-blank components (some Vanguard rows carry only components);
  a month the chosen source leaves blank is filled from the second-best source and counted (blank = unknown);
- total return of a month = (month-end close + payments dated in the month) / previous month-end close - 1;
- real return = (1 + nominal) / (1 + CPIAUCSL change of the same month) - 1.
Representatives are the O-27 starting choice (one fund per class); widening to every product is later work.
"""
import csv
import pathlib
from collections import defaultdict

# O-27 start: the representative ticker of each simulated class (same ones as the 15 Nov scratch table).
REPRESENTATIVES = {
    "us_large_cap": "VOO", "us_growth_nasdaq": "QQQ", "us_total_mid_small": "VTI",
    "international_equity": "VXUS", "balanced_target_date": "VBIAX", "bonds_nominal": "BND",
    "tips": "TIP", "cash_and_t_bills": "BIL", "real_estate_listed": "VNQ",
    "gold_and_commodities": "GLD", "crypto": "BTC",
}
# A price series within 5% of the best date count is as good as it; among those the earlier field here wins
# (a market close before a fund NAV, so all products use the same kind of price where they can).
FIELD_ORDER = ("close_as_published", "close_usd_yahoo", "market_close_usd", "nav_usd", "nav")
FIRST_MONTH, LAST_MONTH = "2016-12", "2026-10"  # last full month (CPI ends there)
NEAR_BEST = 0.95
COMPONENTS = ("income", "short_term_capital_gain", "long_term_capital_gain", "return_of_capital", "other")
JUMP = 0.5  # a monthly move beyond +-50% is flagged, not dropped (possible split or source error)


def prev_month(m):
    y, mo = int(m[:4]), int(m[5:7])
    return f"{y - 1}-12" if mo == 1 else f"{y}-{mo - 1:02d}"


def _num(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return None  # blank means unknown, never zero


def month_ends(prices):
    """{date: close} -> {YYYY-MM: close on the last date of that month}."""
    return {d[:7]: prices[d] for d in sorted(prices)}


def monthly_total_returns(prices, payments):
    """prices {date: close}; payments [(date, amount per share)] -> {YYYY-MM: nominal total return}."""
    me, inc = month_ends(prices), defaultdict(float)
    for d, a in payments:
        inc[d[:7]] += a
    return {m: (p + inc.get(m, 0.0)) / me[prev_month(m)] - 1
            for m, p in me.items() if prev_month(m) in me}


def to_real(nominal, cpi):
    """nominal {month: r}, cpi {month: index} -> {month: real r}; months without two CPI points are dropped."""
    return {m: (1 + r) / (cpi[m] / cpi[prev_month(m)]) - 1
            for m, r in nominal.items() if m in cpi and prev_month(m) in cpi}


def _pick_price(cands):
    """cands {(field, source): {date: close}} -> one (field, source): best field among the near-best date counts."""
    rank = lambda f: FIELD_ORDER.index(f) if f in FIELD_ORDER else len(FIELD_ORDER)
    top = max(len(v) for v in cands.values())
    return max((k for k in cands if len(cands[k]) >= NEAR_BEST * top), key=lambda k: (-rank(k[0]), len(cands[k])))


def payment_amount(row):
    """(amount, derived): total_per_share if given, else the sum of the non-blank components; (None, False) if neither."""
    t = _num(row["total_per_share"])
    if t is not None:
        return t, False
    parts = [x for x in (_num(row[c]) for c in COMPONENTS) if x is not None]
    return (sum(parts), True) if parts else (None, False)


def load_cpi(root):
    f = pathlib.Path(root) / "12_Cross_cutting_inflation_and_reference" / "series.csv"
    with open(f, encoding="utf-8", newline="") as fh:
        return {r["date"][:7]: float(r["value"]) for r in csv.DictReader(fh) if r["series_id"] == "CPIAUCSL" and r["value"]}


def load_products(root, tickers):
    """One pass over each needed domain folder. Returns {ticker: dict} with the chosen single sources.

    dict keys: price_field, price_source, prices {date: close}, pay_source, payments [(date, amount)],
    report {price_candidates, pay_candidates, pay_date_fallback, pay_from_components, pay_filled_from_second_source,
            pay_still_blank, pay_dates_with_several_rows, catalogue_payments}.
    """
    root = pathlib.Path(root)
    with open(root / "PRODUCT_CATALOGUE.csv", encoding="utf-8", newline="") as fh:
        cat = {r["product_id"]: r for r in csv.DictReader(fh)}
    missing = [t for t in tickers if t not in cat]
    if missing:
        raise KeyError(f"not in PRODUCT_CATALOGUE.csv: {missing}")
    bad = [t for t in tickers if cat[t]["excluded_product"] == "yes"]
    if bad:
        raise ValueError(f"excluded_product, must be skipped: {bad}")
    by_dom = defaultdict(set)
    for t in tickers:
        by_dom[cat[t]["domain_folder"]].add(t)
    px = {t: defaultdict(dict) for t in tickers}      # (field, source) -> {date: close}
    pay = {t: defaultdict(list) for t in tickers}     # source -> [(kind, date, amount, derived)]
    for dom, ts in by_dom.items():
        with open(root / dom / "prices.csv", encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                if r["product_id"] in ts and (c := _num(r["close"])) is not None:
                    px[r["product_id"]][(r["price_field"], pathlib.PurePath(r["source_file"].replace("\\", "/")).name)][r["date"][:10]] = c
        f = root / dom / "distributions.csv"
        if f.exists():
            with open(f, encoding="utf-8", newline="") as fh:
                for r in csv.DictReader(fh):
                    if r["product_id"] not in ts:
                        continue
                    src = pathlib.PurePath(r["source_file"].replace("\\", "/")).name
                    kind, d = next(((k, r[k][:10]) for k in ("ex_date", "record_date", "payable_date") if r[k]), (None, None))
                    pay[r["product_id"]][src].append((kind, d) + payment_amount(r))
    out = {}
    for t in tickers:
        field, psrc = _pick_price(px[t])
        rep = {"price_candidates": {f"{k[0]} | {k[1]}": len(v) for k, v in px[t].items()},
               "pay_candidates": {s: len(v) for s, v in pay[t].items()},
               "catalogue_payments": int(cat[t]["payments"] or 0)}
        use = lambda s_: [x for x in pay[t][s_] if x[1] and x[2] is not None]
        src = max(pay[t], key=lambda s_: (len(use(s_)), sum(not x[3] for x in use(s_))), default=None)
        rows = pay[t][src] if src else []
        usable = [(d, a) for k, d, a, dv in rows if d and a is not None]
        have = {d[:7] for d, _ in usable}
        alt = max((s_ for s_ in pay[t] if s_ != src), key=lambda s_: len(use(s_)), default=None)
        fill = defaultdict(float)  # month -> amount from the second source, only where the chosen one is blank
        for k, d, a, dv in (pay[t][alt] if alt else []):
            if d and a is not None:
                fill[d[:7]] += a
        gaps = {d[:7]: d for k, d, a, dv in rows if d and a is None and d[:7] not in have}
        filled = [(gaps[m], fill[m]) for m in gaps if m in fill]
        usable += filled
        rep["pay_date_fallback"] = sum(1 for k, d, a, dv in rows if k and k != "ex_date")
        rep["pay_from_components"] = sum(1 for k, d, a, dv in rows if d and a is not None and dv)
        rep["pay_filled_from_second_source"] = len(filled)
        rep["pay_still_blank"] = len(gaps) - len(filled)
        rep["pay_dates_with_several_rows"] = len(usable) - len({d for d, _ in usable})  # components split by type; summed
        out[t] = {"price_field": field, "price_source": psrc, "prices": px[t][(field, psrc)],
                  "pay_source": src, "payments": usable, "report": rep}
    return out


def class_real_returns(root, representatives=REPRESENTATIVES, first=FIRST_MONTH, last=LAST_MONTH):
    """-> ({class: {month: real return}}, {class: product record}, flags [text]). Months outside first..last are cut."""
    prods = load_products(root, sorted(set(representatives.values())))
    cpi, res, flags = load_cpi(root), {}, []
    for cls, t in representatives.items():
        p = prods[t]
        real = to_real(monthly_total_returns(p["prices"], p["payments"]), cpi)
        res[cls] = {m: r for m, r in sorted(real.items()) if first <= m <= last}
        flags += [f"{cls} ({t}): {m} real return {r:+.1%} beyond +-{JUMP:.0%}, check for a split or source error"
                  for m, r in res[cls].items() if abs(r) > JUMP]
    return res, {c: prods[t] for c, t in representatives.items()}, flags

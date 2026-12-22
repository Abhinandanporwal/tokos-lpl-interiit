"""Product-by-product coverage of the fund expense ratio: inventory (ASSET_DATA_V2) x SEC fee file x cost_observations.csv. Nothing is derived by arithmetic: every product is listed.

Usage: python -I coverage_join.py <ASSET_DATA_V2> <COSTS_V2>
Non-fund products (nothing to charge as an expense ratio) are named explicitly below: they are not inferred.
Output COVERAGE_BY_PRODUCT.csv: product_id, domain, kind, er_status, er_source, er_percent, er_note, adv_usd_median, adv_status. Prints the uncovered products per domain.
"""
import sys, os, csv, collections
V2, OUT = sys.argv[1], sys.argv[2]; csv.field_size_limit(10 ** 9)
inv = list(csv.DictReader(open(os.path.join(V2, "DATA_INVENTORY_PRODUCTS.csv"), encoding="utf-8-sig")))
sec = {r["ticker"]: r for r in csv.DictReader(open(os.path.join(V2, "other_tables", "02_ETFs_and_mutual_funds", "facts_and_metadata", "fund_metadata_SEC_all_funds__includes_fee_columns", "fund_metadata.csv"), encoding="utf-8-sig"))}
obs = collections.defaultdict(list)
for r in csv.DictReader(open(os.path.join(OUT, "cost_observations.csv"), encoding="utf-8-sig")):
    if r["applies_to_kind"] == "product": obs[r["applies_to"]].append(r)
adv = {r["product_id"]: r for r in csv.DictReader(open(os.path.join(OUT, "liquidity_spread_estimates.csv"), encoding="utf-8-sig"))}
NOT_FUND = {"GOLD_PRICE": "a gold price series, not a product", "BTC": "spot token", "ETH": "spot token", "BTCUSDT": "spot token pair", "ETHUSDT": "spot token pair", "USDT": "stablecoin token", "IVV_2": "duplicate listing of IVV (takes IVV's figures)"}
REIT_STOCKS = {"AMT", "CUBE", "DLR", "DOC", "EQIX", "EXR", "MAA", "NNN", "O", "PLD", "PSA", "REG", "SPG", "VICI", "VTR", "WELL"}
rows = []; unc = collections.defaultdict(list)
for r in inv:
    p, d = r["product_id"], r["domain"][:2]
    if d == "01": continue
    if p in NOT_FUND or p in REIT_STOCKS:
        kind = "not a fund"; st = "not applicable"; src = ""; val = ""; note = NOT_FUND.get(p, "listed REIT stock: no fund fee, trading costs only")
    else:
        kind = "fund"; m = sec.get(p); o = [x for x in obs.get(p, []) if x["cost_type"] in ("fund_total_operating_expenses", "fund_sponsor_fee", "fund_management_fee")]
        if m and m["expense_ratio_gross"].strip(): st = "HAVE (SEC fee file, gross)"; src = "fund_metadata.csv %s" % m["filing_accession"]; val = "%.4f" % (float(m["expense_ratio_gross"]) * 100); note = ""
        elif o:
            x = [y for y in o if y["cost_type"] != "fund_sponsor_fee_after_waiver"][0]
            full = x["cost_type"] in ("fund_total_operating_expenses", "fund_sponsor_fee")
            st = "HAVE (SEC filing)" if full else "PARTIAL (management fee only, not total expenses)"; src = "cost_observations %s / %s" % (x["obs_id"], x["source_id"]); val = x["value"]; note = x["notes"][:90]
        else: st = "MISSING"; src = ""; val = ""; note = "no source collected"
        if st == "MISSING": unc[d].append(p)
    a = adv.get(p); adv_v = a["adv_usd_median"] if a and a["adv_usd_median"] else ""; adv_st = "ok" if adv_v else ("no exchange price / volume in our data (NAV-only or too few days): no ADV tier" if kind == "fund" else "")
    rows.append([p, r["domain"], kind, st, src, val, note, adv_v, adv_st])
with open(os.path.join(OUT, "COVERAGE_BY_PRODUCT.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["product_id", "domain", "kind", "expense_ratio_status", "expense_ratio_source", "expense_ratio_percent", "note", "adv_usd_median", "adv_status"]); w.writerows(rows)
c = collections.Counter((r[1][:2], r[3].split(" (")[0].split(" ")[0] if r[2] == "fund" else "not-a-fund") for r in rows)
byd = collections.defaultdict(collections.Counter)
for r in rows: byd[r[1]][(r[2], r[3])] += 1
for d, cc in sorted(byd.items()): print(d, dict(cc))
print("UNCOVERED funds by domain:", dict(unc))
print("funds with no ADV tier:", sorted(r[0] for r in rows if r[2] == "fund" and r[8] != "ok"))

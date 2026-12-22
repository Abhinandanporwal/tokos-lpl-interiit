"""Reconcile our payment amounts with each fund's own Financial Highlights, per fund and fiscal year.

Usage: python -I reconcile_highlights_vs_payments.py <ASSET_DATA_V2>
For the ten Fidelity funds whose weights depended on second-source totals: for every fiscal year printed in the fund's highlights,
  highlights total = 'Distributions from net investment income' + 'Distributions from net realized gain' (per share, to the cent)
  our total        = sum over the fiscal year of our payment amounts (one amount per ex-date: income row if present, else the total row)
A fiscal year 'matches' when |our - highlights| <= max(0.015, 2% of the highlights total) (Fidelity prints to the cent; our amounts may differ by rounding and by 'ex-date vs pay-date' falling on either side of a fiscal year end).
The reconciliation is also run on the adjusted weights: income used in weights (total minus the printed gain in the December payment) must add up to the highlights income.
Output pending_fills/qdi_issuer_2026-11-12/reconciliation_highlights_vs_payments.csv; prints the summary and every mismatch.
"""
import sys, os, csv, datetime, collections
V2 = sys.argv[1]; PF = os.path.join(V2, "pending_fills", "qdi_issuer_2026-11-12"); csv.field_size_limit(10 ** 9)
FYEM = {"FENY": 7, "FHLC": 7, "FIDU": 7, "FMAT": 7, "FNCL": 7, "FREL": 7, "FSTA": 7, "FUTY": 7, "FXAIX": 2, "ONEQ": 11, "FCOM": 7, "FDIS": 7, "FTEC": 7}      # FCOM, FDIS, FTEC added 13 Nov 2026 (fiscal year ends July 31 like the other Fidelity sector ETFs)
hl = {}
for r in csv.DictReader(open(os.path.join(PF, "realized_gain_distributions_per_share.csv"), encoding="utf-8")):
    try: hl[(r["product_id"], int(r["fiscal_year"]))] = (float(r["income_per_share"]), float(r["realized_gain_per_share"] or 0))
    except Exception: pass
amt = collections.defaultdict(dict)
for r in csv.DictReader(open(os.path.join(V2, "02_ETFs_and_mutual_funds", "distributions.csv"), encoding="utf-8-sig")):
    p = r["product_id"]
    if p not in FYEM or r.get("excluded_product"): continue
    inc = (r["income"] or "").strip(); tot = (r["total_per_share"] or "").strip(); stg = (r["short_term_capital_gain"] or "").strip(); ltg = (r["long_term_capital_gain"] or "").strip()
    try:
        if inc: amt[p][r["ex_date"]] = max(amt[p].get(r["ex_date"], 0.0), float(inc))
        elif tot and not (stg or ltg): amt[p][r["ex_date"]] = max(amt[p].get(r["ex_date"], 0.0), float(tot))
    except Exception: pass
adj = {(r["product_id"], r["ex_date"]): float(r["income_used_as_weight"]) for r in csv.DictReader(open(os.path.join(PF, "weighting_adjustments.csv"), encoding="utf-8"))}
rows = []; ok = bad = 0
for (p, fy), (inc, gain) in sorted(hl.items()):
    m = FYEM[p]; end = datetime.date(fy, m, 28 if m == 2 else 30 if m in (11,) else 31); start = datetime.date(fy - 1, m, 28 if m == 2 else 30 if m in (11,) else 31) + datetime.timedelta(days=1)
    mine = {ex: a for ex, a in amt[p].items() if start <= datetime.date.fromisoformat(ex) <= end}
    if not mine: continue
    ours = sum(mine.values()); target = inc + gain; used = sum(adj.get((p, ex), a) for ex, a in mine.items())
    match = abs(ours - target) <= max(0.015, 0.02 * target); matchw = abs(used - inc) <= max(0.015, 0.02 * inc)
    partial = start < datetime.date(2016, 11, 10)                                      # the data window starts 2016-11-10: the first fiscal year is incomplete in our data
    presplit = (not match) and target > 0 and 9.0 <= target / max(ours, 1e-9) <= 11.0     # highlights printed before a 10-for-1 split (ONEQ FY2017); our amounts are split-adjusted
    if partial or presplit: match = None
    ok += (match is True); bad += (match is False)
    rows.append([p, fy, "%.3f" % inc, "%.3f" % gain, "%.3f" % target, len(mine), "%.4f" % ours, "%.4f" % (ours - target), ("match" if match else "NOT COMPARED: " + ("first fiscal year is only partly inside our data window (starts 2016-11-10)" if partial else "highlights printed before a 10-for-1 split, ratio %.1f" % (target / max(ours, 1e-9)))) if match is not False else "MISMATCH", "%.4f" % used, "match" if matchw else ("NOT COMPARED" if (partial or presplit) else "MISMATCH")])
with open(os.path.join(PF, "reconciliation_highlights_vs_payments.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["product_id", "fiscal_year", "highlights_income", "highlights_realized_gain", "highlights_total", "payments_in_year", "our_sum", "our_minus_highlights_total", "total_check", "income_used_in_weights", "weights_vs_highlights_income"]); w.writerows(rows)
print("fund-fiscal-years in both:", len(rows), "| compared and equal to the highlights total:", ok, "| compared and NOT equal:", bad, "| not compared (partial first year or pre-split):", len(rows) - ok - bad)
for r in rows:
    if r[8] == "MISMATCH" or r[10] == "MISMATCH": print("  ", r)



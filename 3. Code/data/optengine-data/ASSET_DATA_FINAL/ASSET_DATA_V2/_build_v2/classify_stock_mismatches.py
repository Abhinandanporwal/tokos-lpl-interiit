"""Classify the stock fiscal years where Yahoo's dividend sum differs from the SEC figure by more than 1%.

Usage: python -I classify_stock_mismatches.py <verification_dir>
The class is read from the SIZE of the difference only (no filing was opened): it says what kind of disagreement it is,
not who is right. Writes L_stock_mismatch_classes.csv.
"""
import sys, os, csv, collections
VER = sys.argv[1]
rows = list(csv.DictReader(open(os.path.join(VER, "B_stocks_yahoo_vs_sec_fiscal_years.csv"), encoding="utf-8")))
comp = {r["product_id"]: r for r in csv.DictReader(open(os.path.join(VER, "B_stocks_yahoo_vs_sec_per_company.csv"), encoding="utf-8"))}
out = []; cls = collections.Counter(); bycomp = collections.defaultdict(set)
for r in rows:
    d = float(r["rel_diff"])
    if d <= 0.01: continue
    vals = [float(x.split("=")[1]) for x in r["sec_values"].split(";")]
    y = float(r["yahoo_sum_on_closest_basis"])
    q = min((y / v for v in vals if v), key=lambda t: abs(t - 1)) if y else 0.0
    n = int(r["yahoo_payments_in_year"])
    if y == 0: c = "Yahoo has no payment in the year the SEC figure covers"
    elif any(abs(q - k) < 0.08 * k for k in (4, 2, 4 / 3, 1.5, 3)): c = "Yahoo total is about %s x the SEC figure: the SEC figure looks like part of the year (one quarter, half-year, three quarters)" % ("4" if abs(q - 4) < 0.32 else "2" if abs(q - 2) < 0.16 else "1.33" if abs(q - 4 / 3) < 0.11 else "1.5" if abs(q - 1.5) < 0.12 else "3")
    elif any(abs(q - k) < 0.08 * k for k in (0.5, 0.75, 0.25, 2 / 3)): c = "Yahoo total is a round fraction of the SEC figure (%.2f): payments fall outside the year window or Yahoo misses payments" % q
    elif q > 1.05: c = "Yahoo total is higher than the SEC figure (special / variable dividends not in the SEC tag, or payments that are not this company's)"
    elif q < 0.95: c = "Yahoo total is lower than the SEC figure"
    else: c = "difference of 1 to 5 percent (rounding or one payment near the year end)"
    cls[c.split(":")[0].split("(")[0].strip()] += 1; bycomp[c.split(":")[0].split("(")[0].strip()].add(r["product_id"])
    out.append([r["product_id"], r["sec_period_start"], r["sec_period_end"], r["sec_values"], n, r["yahoo_sum_on_closest_basis"], "%.3f" % q, c, comp.get(r["product_id"], {}).get("verdict", "")])
with open(os.path.join(VER, "L_stock_mismatch_classes.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["product_id", "sec_period_start", "sec_period_end", "sec_values", "yahoo_payments", "yahoo_sum", "yahoo_over_sec", "class", "company_verdict"]); w.writerows(out)
print("fiscal years off by more than 1%%: %d of %d compared" % (len(out), len(rows)))
for k, v in cls.most_common(): print("  %3d years, %2d companies: %s  %s" % (v, len(bycomp[k]), k, sorted(bycomp[k])[:40]))
vc = collections.Counter(r["verdict"].split(":")[0] if r["verdict"] else r["status"] for r in comp.values())
print("per-stock verdicts:", dict(vc))

"""Turn Fidelity's printed qualified-dividend percentages (per fiscal year / per payment month) into a calendar-year share per fund.

Usage: python -I apply_fidelity_designations.py <ASSET_DATA_V2>
For every fund on funds_still_to_collect.BACKUP... whose name is a Fidelity fund name (matched by exact name, case-insensitive, non-ASCII characters removed):
  - each printed percentage is attached to the payment(s) it names: a month-year (table), a month inside the fiscal year (sentence with months),
    or all payments of the fiscal year (one percentage for the year);
  - calendar-year share = sum(percentage x payment) / sum(payment) over the payments of that calendar year, where payment = the ordinary-income amount
    of our own distribution table (several sources of the same payment are counted once);
  - a calendar year is written only if every payment of that year got a percentage; otherwise it goes to the report as incomplete.
Output: pending_fills/qdi_issuer_2026-11-12/other/fidelity_ncsr_shares.csv (product_id, year, share, definition, source) and fidelity_ncsr_coverage.csv (what was and was not covered).
"""
import sys, os, re, csv, collections, datetime, json
V2 = sys.argv[1]; PF = os.path.join(V2, "pending_fills", "qdi_issuer_2026-11-12"); os.makedirs(os.path.join(PF, "other"), exist_ok=True)
csv.field_size_limit(10 ** 9)
MONL = "January February March April May June July August September October November December".split()
norm = lambda s: re.sub(r"\s+", " ", re.sub(r"[^\x20-\x7e]", "", s)).strip().lower()
funds = {norm(r["fund_name"]): r["product_id"] for r in csv.DictReader(open(os.path.join(V2, "other_tables", "fund_tax_character", "funds_still_to_collect.BACKUP_before_issuer_tables.csv"), encoding="utf-8")) if r["fund_name"]}
_extra = os.path.join(V2, "other_tables", "fund_tax_character", "funds_added_after_muni_fix.csv")      # FCOM and XLC were hidden from the first list by the 'muni' substring bug (fixed 13 Nov 2026)
if os.path.exists(_extra): funds.update({norm(r["fund_name"]): r["product_id"] for r in csv.DictReader(open(_extra, encoding="utf-8")) if r["fund_name"]})
# Fidelity prints some Select funds without the word Fidelity; our list prints them the same way (e.g. 'Energy Portfolio'); match both with and without
funds["fidelity nasdaq composite index tracking stock"] = funds.get("fidelity nasdaq composite index etf", "ONEQ")   # the fund's name before it was renamed ETF; same registrant (Fidelity Commonwealth Trust, CIK 205323) and the SEC ticker map gives ONEQ for this series
funds["schwab fundamental emerging markets large company index fund"] = funds.get("schwab fundamental emerging markets equity index fund", "SFENX")   # Schwab's FY2024/FY2025 report: 'Schwab Fundamental Emerging Markets Equity Index Fund (formerly Schwab Fundamental Emerging Markets Large Company Index Fund) Ticker Symbol: SFENX'
des = collections.defaultdict(list)
import glob
for r in [x for fn in sorted(glob.glob(os.path.join(PF, "*_ncsr_designations.csv"))) for x in csv.DictReader(open(fn, encoding="utf-8"))]:
    n = norm(r["fund"]); n2 = re.sub(r"^fidelity ", "", n)
    for cand in (n, n2, "fidelity " + n):
        if cand in funds: des[funds[cand]].append(r); break
# Schwab's dollar-ratio method does not work for funds with foreign income: the designated QDI dollars include the passed-through foreign tax and exceed the ordinary-income dollars in some years (flagged by parse_schwab_ncsr.py). Dropped, listed in not_found_reasons.csv.
# 13 Nov (later): for SFENX only the rows computed WITH the foreign-tax-credit gross-up (parse_sfenx_ncsr.py) are valid; rows from parse_schwab_ncsr.py use the unadjusted ratio and are dropped.
if "SFENX" in des: des["SFENX"] = [d for d in des["SFENX"] if "foreign_tax_credit" in d["form"]]
if not des.get("SFENX"): des.pop("SFENX", None)
# our payments
pay = collections.defaultdict(dict); incdates = set(); totonly = {}; stgsum = {}; usedtotal = set()
rawrows = {}; AUDIT = {"FSPTX"}; audit = []        # per-payment audit file for the funds named here
import itertools      # SCHH is a real-estate product: its payments sit in the 08 table; the funds of the 02 table are read as before
for r in itertools.chain(csv.DictReader(open(os.path.join(V2, "02_ETFs_and_mutual_funds", "distributions.csv"), encoding="utf-8-sig")),
                         csv.DictReader(open(os.path.join(V2, "08_Real_estate_listed_REIT_or_fund", "distributions.csv"), encoding="utf-8-sig"))):
    p = r["product_id"]
    if p not in des: continue
    # weight of a payment = its INCOME (ordinary dividend) amount. Rows of a capital-gain distribution (type 'capital...' or a short/long-term gain filled in) are not income and are skipped;
    # only when no income row exists for the date is the total_per_share of a non-capital-gain row used (fixed 13 Nov: before, a capital-gain row with a blank income column could leak its total into the weight)
    if r.get("excluded_product"): continue
    typ = (r.get("type_as_published") or "").lower()
    is_cg = "capital" in typ or any((r.get(c) or "").strip() not in ("", "0", "0.0", "0.000") for c in ("short_term_capital_gain", "long_term_capital_gain"))
    try:
        inc = float(r["income"]) if (r["income"] or "").strip() != "" else None
        tot = float(r["total_per_share"]) if (r["total_per_share"] or "").strip() != "" else None
    except Exception: continue
    try: stg = float(r["short_term_capital_gain"]) if (r["short_term_capital_gain"] or "").strip() != "" else 0.0
    except Exception: stg = 0.0
    try: ltg_ = float(r["long_term_capital_gain"]) if (r["long_term_capital_gain"] or "").strip() != "" else 0.0
    except Exception: ltg_ = 0.0
    _rw = rawrows.setdefault((p, r["ex_date"]), [None, 0.0, 0.0, None])                     # for the audit file: as printed in our table (max over duplicate rows)
    if inc is not None: _rw[0] = max(_rw[0] or 0.0, inc)
    _rw[1] = max(_rw[1], stg); _rw[2] = max(_rw[2], ltg_)
    if tot is not None and inc is None and not is_cg: _rw[3] = max(_rw[3] or 0.0, tot)
    # Fidelity's percentage is of the ORDINARY dividends of that payment date = income dividend + short-term capital gain distribution (short-term gains are ordinary dividends,
    # Box 1a). Evidence (13 Nov): FISVX Aug 2021 income 0.134 + short-term gain 1.275, printed 8%: 8% of income alone (0.011) would be implausibly small for a value fund,
    # 8% of income+short-term (0.113) is below the income paid (0.134). Long-term gains are not ordinary and are left out.
    if inc is not None and inc > 0: pay[p][r["ex_date"]] = max(pay[p].get(r["ex_date"], 0.0), inc); incdates.add((p, r["ex_date"]))
    if stg > 0 and (r.get("type_as_published") or "").lower().startswith("capital"): stgsum[(p, r["ex_date"])] = max(stgsum.get((p, r["ex_date"]), 0.0), stg)
    if inc is None and tot is not None and tot > 0 and not is_cg: totonly[(p, r["ex_date"])] = max(totonly.get((p, r["ex_date"]), 0.0), tot)
for (p, ex), tot in totonly.items():
    if (p, ex) not in incdates: pay[p][ex] = max(pay[p].get(ex, 0.0), tot); usedtotal.add((p, ex))     # only a total is known (second source): may include long-term gains, counted in the report
for (p, ex), s in stgsum.items():
    if (p, ex) in incdates: pay[p][ex] = pay[p].get(ex, 0.0) + s
    else: pay[p][ex] = s; usedtotal.discard((p, ex))      # a date with only a short-term-gain row in the primary source (ordinary dividends, Box 1a): that amount is the weight; it replaces a second-source total that also holds long-term gains (FBGRX Dec 2020, Sep 2021)
# long-term-gain check from each fund's own Financial Highlights (extract_realized_gain_distributions.py): per-share 'Distributions from net realized gain' per fiscal year.
# 0 for that fiscal year = every payment total of the year is income only (exact weight); > 0 = the December payment (when Fidelity pays gains) carries it, income = total - gain.
FYEM = {"FENY": 7, "FHLC": 7, "FIDU": 7, "FMAT": 7, "FNCL": 7, "FREL": 7, "FSTA": 7, "FUTY": 7, "FXAIX": 2, "ONEQ": 11}
RG = {}
_rg = os.path.join(PF, "realized_gain_distributions_per_share.csv")
if os.path.exists(_rg):
    for r in csv.DictReader(open(_rg, encoding="utf-8")):
        try: RG[(r["product_id"], int(r["fiscal_year"]))] = float(r["realized_gain_per_share"] or 0)
        except Exception: pass
adjusted = []; verified = 0
for (p, ex) in sorted(usedtotal):
    if p not in FYEM or p not in des: continue
    d_ = datetime.date.fromisoformat(ex); fy_ = d_.year if d_.month <= FYEM[p] else d_.year + 1; g_ = RG.get((p, fy_))
    if g_ is None: continue
    if g_ == 0: usedtotal.discard((p, ex)); verified += 1
    elif d_.month == 12 and pay[p].get(ex, 0) > g_: adjusted.append([p, ex, "%.4f" % pay[p][ex], "%.2f" % g_, "%.4f" % (pay[p][ex] - g_), fy_]); pay[p][ex] = pay[p][ex] - g_; usedtotal.discard((p, ex))
print("total-only payments checked against the fund's own highlights: no long-term gain that fiscal year:", verified, "| December payments reduced by the printed long-term gain:", len(adjusted))
with open(os.path.join(PF, "weighting_adjustments.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["product_id", "ex_date", "second_source_total", "long_term_gain_per_share_in_fund_highlights", "income_used_as_weight", "fiscal_year"]); w.writerows(adjusted)
print("payment dates weighted by a total only (income and short-term gain not separable):", len(usedtotal))
def fy_window(fye):
    e = datetime.date.fromisoformat(fye); s = datetime.date(e.year - 1, e.month, e.day) + datetime.timedelta(days=1) if not (e.month == 2 and e.day == 29) else datetime.date(e.year - 1, 3, 1)
    return s, e
out = []; cov = []; wflags = []
RESOLVED = {}
_cr = os.path.join(V2, "other_tables", "fund_tax_character", "conflict_resolutions.csv")
if os.path.exists(_cr):
    for r in csv.DictReader(open(_cr, encoding="utf-8")): RESOLVED[(r["product_id"], r["ex_date"])] = (float(r["percent"]) / 100, r["reason"])
# (13 Nov: a Yahoo-based test for long-term gains was tried and WITHDRAWN: the Yahoo pull holds no capitalGains event for any product, including funds with known long-term gains, so the test had no power)
for p, ds in sorted(des.items()):
    pct = {}; conflicted = set()      # ex_date -> (percent, source)
    for d in ds:
        s, e = fy_window(d["fiscal_year_end"]); v = float(d["qdi_percent"]) / 100
        for ex, amt in pay[p].items():
            x = datetime.date.fromisoformat(ex)
            if not (s <= x <= e): continue
            per = d["period"]; ok = False
            if per == "fiscal_year": ok = True
            elif re.match(r"[A-Za-z]+ \d{4}$", per): ok = (MONL[x.month - 1] + " %d" % x.year) == per
            else: ok = MONL[x.month - 1] == per
            if ok:
                if ex in pct and abs(pct[ex][0] - v) > 1e-9: cov.append([p, ex, "CONFLICT two entries give different percentages for this payment: neither is used (the payment counts as not covered)", pct[ex][0], v]); conflicted.add(ex)
                pct[ex] = (v, "%s FY end %s (%s)" % (d["source_file"].split("_")[0], d["fiscal_year_end"], d["form"]))
    for ex in conflicted:                           # fixed 13 Nov: before, the later of two conflicting entries silently won (FSPTX Dec 2020: 17% vs 100%)
        if (p, ex) in RESOLVED: pct[ex] = (RESOLVED[(p, ex)][0], "conflict resolved by reading the printed table row (conflict_resolutions.csv)")
        else: pct.pop(ex, None)
    if p in AUDIT:
        for ex in sorted(pay[p]):
            rw = rawrows.get((p, ex), [None, 0.0, 0.0, None])
            audit.append([p, ex[:4], ex, "" if rw[0] is None else "%.4f" % rw[0], "%.4f" % rw[1], "%.4f" % rw[2], "" if rw[3] is None else "%.4f" % rw[3], "%.4f" % pay[p][ex],
                          ("%.4f" % pct[ex][0]) if ex in pct else "NO PERCENTAGE FOUND", pct[ex][1] if ex in pct else "", "second-source total" if (p, ex) in usedtotal else "primary income + short-term gain"])
    byyear = collections.defaultdict(lambda: [0.0, 0.0, 0, 0, set()])
    for ex, amt in pay[p].items():
        y = ex[:4]; b = byyear[y]; b[2] += 1; b[1] += amt
        if ex in pct: b[0] += amt * pct[ex][0]; b[3] += 1; b[4].add(pct[ex][1])
    for y, b in sorted(byyear.items()):
        # weighting flag: a year is 'weighting open' when the percentages differ between its payments (weights matter) AND at least one payment is weighted by a total only
        yp = {pct[ex][0] for ex in pay[p] if ex[:4] == y and ex in pct}; tot_only = [ex for ex in pay[p] if ex[:4] == y and (p, ex) in usedtotal]
        if b[2] and b[3] == b[2] and len(yp) > 1 and tot_only:
            # interval: each total-only payment may hold long-term gains, so its true ordinary weight lies in [0, total]; the share is a ratio of linear terms, so its extremes lie at the corners
            import itertools
            fixed = [(pay[p][ex], pct[ex][0]) for ex in pay[p] if ex[:4] == y and (p, ex) not in usedtotal]
            var = [(pay[p][ex], pct[ex][0]) for ex in tot_only]; vals = []
            for mask in itertools.product((0, 1), repeat=len(var)):
                num_ = sum(a * q for a, q in fixed) + sum(m * a * q for m, (a, q) in zip(mask, var)); den_ = sum(a for a, q in fixed) + sum(m * a for m, (a, q) in zip(mask, var))
                if den_ > 0: vals.append(num_ / den_)
            point = b[0] / b[1]; lo, hi = (min(vals), max(vals)) if vals else (point, point)
            wflags.append([p, y, len(tot_only), b[2], "%.4f" % point, "%.4f" % lo, "%.4f" % hi, "%.4f" % (hi - lo), "total-only weights may include long-term gains; interval = every way the true weights could lie between 0 and the printed total"])
        wi = [x for x in wflags if x[0] == p and x[1] == y]
        wtxt = ("; WEIGHTING UNCERTAIN: some payments are known only as a second-source total that may include long-term gains; the true share lies between %s and %s" % (wi[0][5], wi[0][6])) if wi and float(wi[0][7]) > 0.02 else ""
        if b[2] and b[3] == b[2]: out.append([p, y, "%.4f" % (b[0] / b[1]), "issuer annual report (SEC N-CSR): share designated as qualified dividend income in the fund's fiscal-year report (per payment month where printed), weighted by our payment amounts" + wtxt, "SEC N-CSR (sec.gov): " + "; ".join(sorted(b[4]))[:200]])
        else: cov.append([p, y, "incomplete: %d of %d payments covered" % (b[3], b[2]), "", ""])
with open(os.path.join(PF, "audit_by_payment.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["product_id", "calendar_year", "ex_date", "income_in_our_table", "short_term_gain", "long_term_gain_not_in_weight", "second_source_total_only", "weight_used",
                                    "percentage_applied", "percentage_source_report_period_form", "weight_basis"]); w.writerows(audit)
with open(os.path.join(PF, "weighting_open_fund_years.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["product_id", "year", "payments_weighted_by_total_only", "payments_in_year", "share_used", "share_lowest_possible", "share_highest_possible", "interval_width", "note"]); w.writerows(wflags)
print("fund-years with weighting open:", len(wflags), sorted({x[0] for x in wflags}))
with open(os.path.join(PF, "other", "fidelity_ncsr_shares.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["product_id", "year", "share", "definition", "source"]); w.writerows(out)
with open(os.path.join(PF, "fidelity_ncsr_coverage.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["product_id", "year_or_date", "note", "a", "b"]); w.writerows(cov)
c = collections.Counter(o[0] for o in out); print("funds with figures:", len(c), dict(sorted(c.items())))
print("funds in list with designations found:", len(des), "| list funds not found at all in reports:", sorted(set(funds.values()) - set(des))[:80])





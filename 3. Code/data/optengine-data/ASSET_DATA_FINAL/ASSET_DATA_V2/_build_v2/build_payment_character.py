"""Per-payment tax character and qualified-dividend amount for fund and REIT payments (tables 02, 03, 04, 05, 06, 08). A COMPANION table; no distribution table is changed.

Usage: python -I build_payment_character.py <ASSET_DATA_V2>
Output other_tables/fund_tax_character/fund_payment_character.csv (one row per product and ex-date), plus in pending_fills/qdi_issuer_2026-11-12/:
  payment_character_controls.csv   comparisons between independent sources for the same payment
  payment_character_coverage.csv   per product: payments, character known, qualified amount known, and why not
  payment_character_unmatched.csv  per-payment issuer / notice rows that matched none of our payments
Not done by design: table 01 (single stocks: totals only, no share table).

Character fractions are of the payment total: ordinary_fraction (income + short-term gain), long_term_gain_fraction, return_of_capital_fraction, gain_or_roc_unsplit_fraction
(only where a source says 'not ordinary' without splitting gain from return of capital). They are copied or derived by subtraction; nothing is spread over payments.
Evidence, in this order (the first that applies is used and named in character_basis):
  table_components            income / short-term / long-term / return of capital printed in the source row of our table, adding up to the payment total
  company_notice_payment_row  a REIT's year-end tax notice prints this payment's row (parse_reit_notice_character.py)
  issuer_per_payment_file     Invesco ICI, State Street ICI (2025) or ProShares ICI file prints this payment's Box 1a (and Box 2a / Box 3)
  company_notice_year_percentages   Realty Income prints the year's ordinary / return-of-capital percentages for all its common distributions
  fund_highlights_*           Fidelity funds: the fund's Financial Highlights per fiscal year (no realized gain -> every payment is income; gain -> the December payment, see weighting_adjustments.csv)
  annual_report_all_ordinary  the fund's N-CSR table of tax character shows no capital gain and no other character for the year, so every payment of that period is ordinary
  (nothing)                   character_status = unknown; annual_flag says if a year with a non-zero annual capital gain exists
Qualified dividend per share: per-payment issuer / notice Box 1b where printed; else a value already in our table; else the (product, year) share of fund_qualified_dividend_share.csv times the ordinary part
(two shares, one for income and one for short-term gain, each on its own base; a single share applies to income + short-term gain); a share of exactly 0 gives 0 for any character.
"""
import sys, os, csv, re, datetime, collections, glob, calendar
V2 = sys.argv[1]; PF = os.path.join(V2, "pending_fills", "qdi_issuer_2026-11-12"); OUT = os.path.join(V2, "other_tables", "fund_tax_character"); csv.field_size_limit(10 ** 9)
TABLES = [("02", "02_ETFs_and_mutual_funds"), ("03", "03_Bonds_and_nominal_Treasuries"), ("04", "04_TIPS"), ("05", "05_Cash_and_T-bills"), ("06", "06_Gold_and_commodities"), ("08", "08_Real_estate_listed_REIT_or_fund")]
TOL = 0.0011
def fl(x):
    try: return float(str(x).strip()) if str(x).strip() != "" else None
    except Exception: return None
def D(s): return datetime.date.fromisoformat(s)
def mdy(s):
    m, d, y = s.split("/"); return datetime.date(int(y), int(m), int(d)).isoformat()
def xl(v):
    s = str(v).strip()
    if re.match(r"\d{4}-\d\d-\d\d", s): return s[:10]
    if re.match(r"\d{1,2}/\d{1,2}/\d{4}", s): return mdy(s)
    return (datetime.date(1899, 12, 30) + datetime.timedelta(days=int(float(s)))).isoformat()
# ---------------- shares
share = {}
for r in csv.DictReader(open(os.path.join(OUT, "fund_qualified_dividend_share.csv"), encoding="utf-8-sig")):
    share[(r["product_id"], int(r["year"]))] = (fl(r["qualified_share_of_ordinary_dividends"]), fl(r["qualified_share_of_short_term_gain_distributions"]), r["basis"].split(" | ")[0].strip(), r["data_status"], r["basis"], r["source"])
# ---------------- issuer per-payment files: key (ticker, ex_date) -> dict(total, ord, qual, cg, nd, src)
iss = {}
for r in csv.DictReader(open(os.path.join(PF, "invesco", "invesco_payments.csv"), encoding="utf-8-sig")):
    if r["ex_date"].count("/") != 2: continue
    iss[(r["ticker"], mdy(r["ex_date"]))] = dict(total=fl(r["total_per_share"]), ord=fl(r["ordinary_box1a"]), qual=fl(r["qualified_box1b"]), cg=None, nd=None, src="Invesco ICI file " + r["file"])
for r in csv.DictReader(open(os.path.join(PF, "spdr", "spdr_2025_payments.csv"), encoding="utf-8-sig")):
    ex = r["ex_date_serial"]; ex = mdy(ex) if "/" in ex else xl(ex)
    iss[(r["ticker"], ex)] = dict(total=fl(r["total_dist_per_share"]), ord=fl(r["ordinary_dividends_box1a"]), qual=fl(r["qualified_dividends_box1b"]), cg=fl(r["total_capital_gain"]), nd=fl(r["nondividend"]), src="State Street ICI 2025 file")
for r in csv.DictReader(open(os.path.join(PF, "proshares_ici_nobl_rows.csv"), encoding="utf-8-sig")):
    iss[("NOBL", xl(r["ex_or_record_date_cell"]))] = dict(total=None, ord=fl(r["ordinary_box1a"]), qual=fl(r["qualified_box1b"]), cg=None, nd=None, src="ProShares ICI Primary workbook " + r["file"])
# ---------------- notice rows
notice = collections.defaultdict(list)
for r in csv.DictReader(open(os.path.join(PF, "reit_notice_payment_rows.csv"), encoding="utf-8-sig")):
    if r["check_ok"] == "YES": notice[r["ticker"]].append(r)
oyear = {int(r["year"]): r for r in csv.DictReader(open(os.path.join(PF, "reit_notice_year_rows.csv"), encoding="utf-8-sig")) if r["check_ok"] == "YES" and r["ticker"] == "O"}
tenk = collections.defaultdict(dict)
for r in csv.DictReader(open(os.path.join(PF, "reit_10k_character.csv"), encoding="utf-8-sig")):
    tenk[r["ticker"]][int(r["year"])] = (float(r["ordinary_fraction"]), float(r["capital_gain_fraction"]), float(r["return_of_capital_fraction"]), r["evidence"], r["source_10k"])
psaq = {}
for r in csv.DictReader(open(os.path.join(PF, "reit_10k_character_quarterly.csv"), encoding="utf-8-sig")): psaq[(int(r["year"]), r["quarter"])] = [r["ticker"], int(r["year"]), r["quarter"], r["ordinary_fraction"], r["capital_gain_fraction"], r["return_of_capital_fraction"], r["evidence"], r["source_10k"]]
# ---------------- annual all-ordinary from N-CSR tax-character tables
ann = {}                                  # (product, fye date iso) -> dict
rowsA = list(csv.DictReader(open(os.path.join(V2, "sec_annual_filings", "tax_character__tax_character.csv"), encoding="utf-8-sig")))
byacc = collections.defaultdict(list)
for r in rowsA: byacc[(r["product_id"], r["accession"], r["document"], r["match_basis"][:60], r["tables_in_report"])].append(r)
MON = {m: i + 1 for i, m in enumerate("January February March April May June July August September October November December".split())}
for k, rs in byacc.items():
    p = k[0]; md = None; md_year = None
    for r in rs:
        m = re.match(r"([A-Z][a-z]+) (\d{1,2}), (\d{4})", r["fiscal_year_as_printed"])
        if m and (md_year is None or int(m.group(3)) > md_year): md = (MON[m.group(1)], int(m.group(2))); md_year = int(m.group(3))         # the fiscal year end as printed with the latest full date
    if not md: continue
    by = collections.defaultdict(dict)
    for r in rs:
        fy = r["fiscal_year_as_printed"]; m = re.match(r"([A-Z][a-z]+) (\d{1,2}), (\d{4})", fy)
        y = int(m.group(3)) if m else (int(fy) if re.fullmatch(r"\d{4}", fy) else None)
        if y is None: continue
        amt = r["amount"].strip(); by[y][r["line_item"]] = (float(amt) if amt else 0.0 if re.search(r"[—–\-�]", r["amount_as_printed"]) else None)
    for y, d in by.items():
        mo, dd = md; cur_y = md_year                                                         # month-end rule: a fiscal year that ends on the last day of its month ends on the last day of that month in every year (Feb 28 / 29, Aug 31, Nov 30 ...)
        month_end = dd == calendar.monthrange(cur_y, mo)[1]; dd = calendar.monthrange(y, mo)[1] if month_end else min(dd, calendar.monthrange(y, mo)[1])
        key = (p, datetime.date(y, mo, dd).isoformat())
        if "ordinary_income" in d and "total" in d and d["ordinary_income"] is not None and d["total"] is not None:
            ann[key] = dict(ord=d["ordinary_income"], ltcg=d.get("long_term_capital_gains"), ex=d.get("tax_exempt_income"), total=d["total"], acc=k[1], filing=rs[0]["filing_date"], doc=rs[0]["document"])
def prev_end(E):
    ly = calendar.monthrange(E.year - 1, E.month)[1]
    return datetime.date(E.year - 1, E.month, ly if E.day == calendar.monthrange(E.year, E.month)[1] else min(E.day, ly))
ambiguous_periods = []
def annual_for(p, ex):
    """the annual table whose fiscal period (previous fiscal year end + 1 day ... this fiscal year end) contains the ex-date; a date inside two periods is ambiguous and returns nothing"""
    e = D(ex); hits = []
    for (pp, fye), a in ann.items():
        if pp != p: continue
        E = D(fye); S = prev_end(E) + datetime.timedelta(days=1)
        if S <= e <= E: hits.append((fye, a))
    if len(hits) > 1: ambiguous_periods.append((p, ex, [h[0] for h in hits])); return None, None
    return hits[0] if hits else (None, None)
# ---------------- Fidelity highlights evidence
FYEM = {"FENY": 7, "FHLC": 7, "FIDU": 7, "FMAT": 7, "FNCL": 7, "FREL": 7, "FSTA": 7, "FUTY": 7, "FXAIX": 2, "ONEQ": 11, "FCOM": 7, "FDIS": 7, "FTEC": 7}
def fid_period(p, fy):
    m = FYEM[p]; last = lambda y: datetime.date(y, m, 28 if m == 2 else 30 if m == 11 else 31)
    return last(fy - 1) + datetime.timedelta(days=1), last(fy)
fid_ok = {}
for r in csv.DictReader(open(os.path.join(PF, "reconciliation_highlights_vs_payments.csv"), encoding="utf-8")):
    if r["total_check"] == "match" and r["weights_vs_highlights_income"] == "match": fid_ok[(r["product_id"], int(r["fiscal_year"]))] = (fl(r["highlights_realized_gain"]) or 0.0, r)
fid_adj = {(r["product_id"], r["ex_date"]): r for r in csv.DictReader(open(os.path.join(PF, "weighting_adjustments.csv"), encoding="utf-8"))}
# ---------------- our payments
pay = collections.OrderedDict(); nodate = 0; datefallback = set()
for tb, folder in TABLES:
    for r in csv.DictReader(open(os.path.join(V2, folder, "distributions.csv"), encoding="utf-8-sig")):
        k = r["ex_date"] or r["record_date"]
        if len(k) != 10: nodate += 1; continue
        if not r["ex_date"]: datefallback.add((tb, r["product_id"], k))
        pay.setdefault((tb, r["product_id"], k), []).append(r)
print("rows without ex-date and record date (skipped):", nodate, "| payments keyed by record date because the source gives no ex-date:", len(datefallback))
TYPED = re.compile(r"capital gain|capital_gain|\broc\b|return of capital|1250", re.I)
# Are the component columns of a source file REAL (printed) or could the zeros be a loader default? A (product, source file) group is verified when (a) a non-zero short-term / long-term / return-of-capital cell exists in our window,
# (b) the source's own header text names the components (e.g. 'Total Distribution | Income | ST Cap Gains | LT Cap Gains | Return of Capital'), or (c) the full source file in ASSET_DATA_COMPILED (history before our window) has a non-zero cell.
COMPILED = os.path.join(os.path.dirname(os.path.abspath(V2)), "ASSET_DATA_COMPILED"); HEADRX = re.compile(r"ST Cap|LT Cap|Return of Capital|Short|Long", re.I)
_C = ("short_term_capital_gain", "long_term_capital_gain", "return_of_capital")
grp_nz = collections.defaultdict(bool); grp_types = collections.defaultdict(set); _full = {}
for (tb_, p_, k_), rows_ in pay.items():
    for r_ in rows_:
        if any((r_[c] or "").strip() for c in _C):
            key_ = (tb_, p_, r_["source_file"]); grp_types[key_].add(r_["type_as_published"])
            try:
                if any((r_[c] or "").strip() and float(r_[c]) != 0 for c in _C): grp_nz[key_] = True
            except ValueError: pass
def full_file_nonzero(rel):
    if rel in _full: return _full[rel]
    path = os.path.join(COMPILED, rel); res_ = False
    if os.path.exists(path) and path.lower().endswith(".csv"):
        for r_ in csv.DictReader(open(path, encoding="utf-8-sig")):
            try:
                if any((r_.get(c) or "").strip() and float(r_[c]) != 0 for c in _C): res_ = True; break
            except ValueError: pass
    _full[rel] = res_; return res_
def columns_verified(tb_, p_, rows_):
    for r_ in rows_:
        if any((r_[c] or "").strip() for c in _C):
            key_ = (tb_, p_, r_["source_file"])
            if grp_nz[key_]: return "a non-zero gain/return-of-capital cell exists in our window"
            if HEADRX.search(" ".join(grp_types[key_])): return "the source header names the component columns"
            if full_file_nonzero(r_["source_file"]): return "a non-zero cell exists elsewhere in the full source file"
    return "no"
COMPS = ("income", "short_term_capital_gain", "long_term_capital_gain", "return_of_capital")
def rowscore(r): return sum(1 for c in COMPS if (r[c] or "").strip() != "")
out = []; controls = []; used_notice = set(); used_iss = set(); unmatched = []; boundary_rows = []
notice_by_prod = {}
def match_notice(p, ex, tot):
    best = None
    for i, n in enumerate(notice.get(p, [])):
        if i in used_notice and False: continue
        try:
            R = D(n["record_date"]); P = D(n["payment_date"]); cash = fl(n["cash_per_share"])
        except Exception: continue
        if tot is not None and cash is not None and abs(cash - tot) > 0.0051: continue
        e = D(ex); dr = abs((e - R).days)
        if dr <= 6: sc = dr
        elif 0 < (P - e).days <= 40 and abs((e - R).days) <= 12: sc = 6 + abs((P - e).days) / 100
        else: continue
        if best is None or sc < best[0]: best = (sc, n)
    return best[1] if best else None
for (tb, p, ex), rs in pay.items():
    rs = sorted(rs, key=lambda r: -rowscore(r)); yr = int(ex[:4])
    c = {}; conflict = []
    for col in COMPS:
        vals = [fl(r[col]) for r in rs if fl(r[col]) is not None]
        if vals:
            c[col] = vals[0]
            if max(vals) - min(vals) > TOL: conflict.append(col)
    tots = [fl(r["total_per_share"]) for r in rs if fl(r["total_per_share"]) is not None]
    qis = [fl(r["qualified_income"]) for r in rs if fl(r["qualified_income"]) is not None and r.get("qualified_income_status", "as_collected") in ("", "as_collected")]      # 13 Nov: values written by the P11 step come FROM this table and are not read back
    known = sum(c.values()) if c else None
    tot = tots[0] if tots else known
    totconf = (max(tots) - min(tots) > TOL) if len(tots) > 1 else False
    status_comp = "none"
    if c and tot is not None:
        status_comp = "complete" if abs(known - tot) <= max(TOL, 0.002 * abs(tot)) else "incomplete"
    inc, stg, ltg, roc = (c.get("income"), c.get("short_term_capital_gain"), c.get("long_term_capital_gain"), c.get("return_of_capital"))
    ordf = stgf = ltgf = rocf = unsf = None; basis = ""; src = ""; note = []; qdir = None; qbasis = ""; qsrc = ""; qshare_pay = None
    # what the source rows really print: a stg / ltg / return-of-capital CELL (a printed zero counts) = the source has component columns; a lone amount in the 'income' column is a bare amount (the loader's placement)
    explicit = any((r[col] or "").strip() != "" for r in rs for col in COMPS[1:])
    typed_income = any(re.search(r"type:\s*Income\b", r["type_as_published"]) for r in rs if (r["income"] or "").strip())            # Vanguard workbook: the event itself is typed 'Income'
    colspresent = "+".join(col for col in COMPS if any((r[col] or "").strip() for r in rs)); indep_total = "yes" if tots else "no"
    if status_comp == "complete" and not explicit and not typed_income:
        status_comp = "amount_only"; note.append("only a bare amount sits in the income column (the source prints no component columns and no event type): the character is not printed")
    if status_comp == "complete" and tot and tot > 0 and known and known > 0:
        ordf = ((inc or 0) + (stg or 0)) / known; stgf = (stg or 0) / known; ltgf = (ltg or 0) / known; rocf = (roc or 0) / known      # fractions of the component sum (equal to the total within rounding), so they add up to 1
        if explicit:
            colver = columns_verified(tb, p, rs)
            if colver != "no":
                basis = "table_components"; src = "component columns printed in the source row of our table (%s); columns verified: %s" % (rs[0]["source_file"][-60:], colver)
            else:
                basis = "table_components_zero_only_unverified"; src = "the source row shows zeros in its component cells (%s) but no non-zero cell exists anywhere in the file and the header does not name the columns: the zeros cannot be told apart from a loader default; treated as ordinary income, weak" % rs[0]["source_file"][-60:]
            if any(col not in c for col in COMPS): note.append("components not printed in the row are 0 by subtraction (printed ones add up to the total)")
        else:
            basis = "table_income_typed_row"; src = "the source row is typed 'Income' (event type printed in the Vanguard workbook; gains and return of capital are separate typed events)%s (%s)" % ("" if tots else "; no other row prints a total, the total is the income amount", rs[0]["source_file"][-60:])
    elif status_comp == "incomplete": note.append("components printed (sum %.6f) do not add up to the payment total %.6f" % (known, tot))
    if (tb, p, ex) in datefallback: note.append("source gives no ex-date: record date used as the payment date")
    if status_comp != "complete" and any((not any((r[col] or "").strip() for col in COMPS)) and TYPED.search(r["type_as_published"]) and "income" not in r["type_as_published"].lower() for r in rs):
        note.append("a row typed as capital gain / return of capital carries only a total (no component column): the payment is partly typed, not fully characterised")
    if conflict: note.append("sources disagree on " + "/".join(conflict))
    if totconf: note.append("sources disagree on the payment total")
    # ----- notice row
    nrow = match_notice(p, ex, tot) if p in notice else None
    if nrow is not None:
        cash = fl(nrow["cash_per_share"]); o = fl(nrow["ordinary_box1a"]); q = fl(nrow["qualified_box1b"]); g = fl(nrow["capital_gain_box2a"]) or 0.0; nd = fl(nrow["nondividend_box3"]) or 0.0
        nf = (o / cash, g / cash, nd / cash)
        if basis == "table_components": controls.append([p, ex, "table components vs company notice row", "ordinary_fraction %.4f vs %.4f" % (ordf, nf[0]), "agree" if abs(ordf - nf[0]) <= 0.01 else "DISAGREE", nrow["file"]])
        else:
            ordf, ltgf, rocf = nf; stgf = None; basis = "company_notice_payment_row"; src = "%s notice for tax year %s, row record %s / paid %s: %s" % (p, nrow["tax_year_of_notice"], nrow["record_date"], nrow["payment_date"], nrow["file"])
        if q is not None and o and o > 0: qshare_pay = q / o; qdir = (q / cash) * (tot if tot is not None else cash); qbasis = "company_notice_payment_row"; qsrc = "Box 1b %.6f of Box 1a %.6f in " % (q, o) + nrow["file"]
        used_notice.add(nrow["file"] + nrow["record_date"])
    # ----- issuer per-payment file
    ir = iss.get((p, ex))
    if ir is not None:
        used_iss.add((p, ex))
        itot = ir["total"]; io = ir["ord"]; iq = ir["qual"]
        if itot and io is not None:
            iof = io / itot
            if basis in ("table_components", "table_components_zero_only_unverified", "company_notice_payment_row"):
                ref = ordf; agree_ = abs(ref - iof) <= 0.01
                controls.append([p, ex, "%s vs issuer per-payment file" % ("notice row" if basis == "company_notice_payment_row" else "table components"), "ordinary_fraction %.4f vs %.4f" % (ref, iof), "agree" if agree_ else "DISAGREE", ir["src"]])
                if basis == "table_components_zero_only_unverified" and agree_:            # an independent per-payment file prints the same ordinary share: the zeros are corroborated
                    basis = "table_components"; src = src.split(": the zeros cannot")[0].replace("the source row shows zeros in its component cells", "component cells printed as zeros") + "; columns verified: corroborated by the issuer per-payment file (%s: Box 1a / total of this payment agrees within 0.01)" % ir["src"]
            else:
                ordf = iof; basis = "issuer_per_payment_file"; src = ir["src"] + ": Box 1a / total of this payment"
                ltgf = (ir["cg"] / itot) if ir["cg"] is not None else None; rocf = (ir["nd"] / itot) if ir["nd"] is not None else None
                if ltgf is None and rocf is None: unsf = max(0.0, 1.0 - iof)
        if io is not None and iq is not None and io > 0 and qdir is None:
            qshare_pay = iq / io
            if itot: qdir = (iq / itot) * (tot if tot is not None else itot); qbasis = "issuer_per_payment_file"; qsrc = "Box 1b %.6f of Box 1a %.6f in %s" % (iq, io, ir["src"])
            elif ordf is not None and tot: qdir = qshare_pay * ordf * tot; qbasis = "issuer_per_payment_file_share_of_ordinary"; qsrc = "Box 1b / Box 1a = %.4f of this payment (%s) times our ordinary part" % (qshare_pay, ir["src"])
    # ----- company quarterly table (PSA), then company annual percentages (10-K tables / statements; Realty Income notice)
    pay_dates = [r["payable_date"] for r in rs if len(r["payable_date"]) == 10]
    ty = int(pay_dates[0][:4]) if pay_dates else yr
    if basis == "" and p == "PSA":
        qn = (D(ex).month - 1) // 3 + 1
        qr = None
        for (ky, kl), row_ in psaq.items():             # a special dividend column is matched by its payment date (our payable date, or within 14 days after our ex-date)
            if kl.startswith("special:") and ky in (ty, yr):
                S = D(kl[8:])
                if (pay_dates and pay_dates[0] == S.isoformat()) or (not pay_dates and 0 <= (S - D(ex)).days <= 14): qr = row_
        is_special_year = any(kl.startswith("special:") and ky in (ty, yr) and 0 <= (D(kl[8:]) - D(ex)).days <= 14 for (ky, kl) in psaq)
        if qr is None and not is_special_year: qr = psaq.get((ty, str(qn))) or psaq.get((yr, str(qn)))
        if qr:
            ordf = float(qr[3]); ltgf = float(qr[4]); rocf = float(qr[5]); stgf = None; basis = "company_quarterly_table"; src = "PSA 10-K classification table, tax year %d, payable %s: %s (%s)" % (qr[1], pay_dates[0] if pay_dates else "n/a", qr[6], qr[7])
    if basis == "" and p in tenk and (ty in tenk[p]):
        ordf, ltgf, rocf, evid, srcf = tenk[p][ty]; stgf = None; basis = "company_year_percentages"
        src = "%s 10-K (%s) for tax year %d: %s. The company's annual split is applied to every payment of the tax year (year taken as the year of the payable date %s); how the company allocates it to single payments is not published" % (p, srcf, ty, evid, "(ex-date year used: no payable date)" if not pay_dates else "")
    if basis == "" and p == "O" and ty in oyear:
        r_ = oyear[ty]; ordf = float(r_["ordinary_fraction"]); rocf = float(r_["return_of_capital_fraction"]); ltgf = 0.0; stgf = None; basis = "company_year_percentages"
        src = "Realty Income notice for %d (%s): ordinary %s, return of capital %s of all common distributions paid in the year; applied to every payment of the year" % (ty, r_["file"], r_["ordinary_fraction"], r_["return_of_capital_fraction"])
    # a company's annual split is applied only where the tax year of the payment is not in doubt: a December ex-date with no payable date, or an ex-date and a payable date in different calendar years, is flagged and left unknown
    if basis == "company_year_percentages" and ordf is not None and ordf < 0.9999 and ((not pay_dates and D(ex).month == 12) or (pay_dates and int(pay_dates[0][:4]) != yr)):
        note.append("year-boundary payment (December ex-date, January payment or no payable date): which tax year's annual split applies is not determined by any source (VTR: taxable the following year; REG and DLR cut such a payment between two years)")
        boundary_rows.append((p, ex)); basis = ""; src = ""; ordf = ltgf = rocf = stgf = None
    # ----- Fidelity highlights
    ad0 = fid_adj.get((p, ex)) if p in FYEM else None
    if basis == "" and ad0 is not None and tot:            # a December payment reduced by the gain printed in the fund's own highlights (weighting_adjustments.csv): applied directly, also where the fiscal year is only partly inside our data window
        g = float(ad0["long_term_gain_per_share_in_fund_highlights"]); ordf = 1 - g / tot; ltgf = g / tot; rocf = 0.0; stgf = None; basis = "fund_highlights_december_gain"
        src = "fund Financial Highlights: realized gain %.2f per share in fiscal year %s, taken out of the December payment (weighting_adjustments.csv); labelled long-term (confirmed for ONEQ by the fund's tax-character note), approximate if any part is short-term for the others" % (g, ad0["fiscal_year"])
    if basis == "" and p in FYEM:
        for (pp, fy), (gain, rr) in fid_ok.items():
            if pp != p: continue
            S, E = fid_period(p, fy)
            if S <= D(ex) <= E:
                ad = fid_adj.get((p, ex))
                if ad is not None and tot:
                    g = float(ad["long_term_gain_per_share_in_fund_highlights"]); ordf = 1 - g / tot; ltgf = g / tot; rocf = 0.0; stgf = None; basis = "fund_highlights_december_gain"
                    src = "fund Financial Highlights: realized gain %.2f per share in fiscal year %d, taken out of the December payment (weighting_adjustments.csv); labelled long-term, approximate if any part is short-term" % (g, fy)
                elif gain == 0.0 or True:
                    ordf = 1.0; ltgf = 0.0; rocf = 0.0; stgf = None; basis = "fund_highlights_income_only"; src = "fund Financial Highlights fiscal year %d: our payments add up to the highlights total and the gain is %.2f; payments not named in weighting_adjustments.csv are income" % (fy, gain)
                break
    # ----- annual all-ordinary
    afl = ""
    fye, a = annual_for(p, ex)
    if a is not None:
        lt = a["ltcg"] if a["ltcg"] is not None else 0.0; exm = a["ex"] if a["ex"] is not None else 0.0
        if lt == 0 and exm == 0 and abs(a["total"] - a["ord"]) < 0.5:
            if basis == "":
                ordf = 1.0; ltgf = 0.0; rocf = 0.0; stgf = None; basis = "annual_report_all_ordinary"
                src = "N-CSR table of tax character for the period ending %s (filed %s, %s): ordinary income %.0f = total, no capital gain, no other character" % (fye, a["filing"], a["doc"], a["ord"])
        else:
            afl = "annual table for period ending %s shows ordinary %.0f, long-term gain %.0f, tax-exempt %.0f, total %.0f: a part of the year's distributions is not ordinary; which payments it belongs to is not published" % (fye, a["ord"], lt, exm, a["total"])
    # ----- qualified amount
    qty = None; qb = ""; qs = ""; qstat = "unknown"
    ex_q = qis[0] if qis else None
    sh = share.get((p, yr))
    if qdir is not None and ex_q is not None: controls.append([p, ex, "qualified_income already in our table vs issuer per-payment value", "table %.6f vs issuer %.6f" % (ex_q, qdir), "agree" if abs(ex_q - qdir) <= 0.0006 else "DISAGREE", qsrc[-60:]])
    if qdir is not None and sh is not None and sh[0] is not None and ordf is not None and tot and (sh[1] is None or sh[1] == sh[0]):
        alt = sh[0] * ordf * tot
        controls.append([p, ex, "year-share estimate vs issuer per-payment qualified (size of the error of the share method)", "per-payment %.6f vs share-based %.6f (year share %.4f, %s)" % (qdir, alt, sh[0], sh[2]), "within 1% of the payment" if abs(qdir - alt) <= 0.01 * tot else "differs by %.1f%% of the payment" % (100 * abs(qdir - alt) / tot), qsrc[-60:]])
    if qdir is not None: qty = qdir; qb = qbasis; qs = qsrc; qstat = "per_payment_issuer"
    elif ex_q is not None: qty = ex_q; qb = "table_qualified_income"; qs = "value already in the 'qualified_income' column of our table (" + rs[0]["source_file"][-50:] + ")"; qstat = "per_payment_issuer"
    elif sh is not None and sh[0] is not None:
        so, ss = sh[0], sh[1]
        if so == 0.0 and (ss is None or ss == 0.0): qty = 0.0; qb = "share_zero:" + sh[2]; qs = "year share 0 (%s, %s)" % (sh[3], sh[5][:90]); qstat = "zero_by_share"
        elif basis != "" and tot:
            if (inc is not None or stg is not None) and status_comp == "complete" and known and known > 0:
                qty = tot * (so * (inc or 0.0) + (ss if ss is not None else so) * (stg or 0.0)) / known; qb = "share_x_components:" + sh[2]; qs = "year share %.4f%s of fund_qualified_dividend_share.csv (%s)" % (so, "" if ss is None else " (income) and %.4f (short-term gain)" % ss, sh[3]); qstat = "computed_from_year_share"
            elif ordf is not None and (ss is None or abs(ss - so) < 1e-9):
                qty = so * ordf * tot; qb = "share_x_ordinary_part:" + sh[2]; qs = "year share %.4f times ordinary part (%.4f of the payment); share from fund_qualified_dividend_share.csv (%s)" % (so, ordf, sh[3]); qstat = "computed_from_year_share"
            else: note.append("two different shares (income / short-term gain) but the split of the ordinary part is not published")
        else: note.append("character of this payment unknown: ordinary part cannot be separated from the total")
    else:
        if sh is None: note.append("no year share row")
        else: note.append("share not applicable / blank")
    if qty is not None and ordf is not None and tot and qty > ordf * tot + 0.0011: note.append("QUALIFIED EXCEEDS ORDINARY: check"); qstat = "CHECK"
    # ----- character status
    if basis in ("table_components", "company_notice_payment_row", "issuer_per_payment_file", "company_quarterly_table"): cstat = "known_per_payment"
    elif basis == "table_income_typed_row": cstat = "known_by_row_type"
    elif basis == "table_components_zero_only_unverified": cstat = "known_unverified"
    elif basis in ("fund_highlights_income_only", "fund_highlights_december_gain", "annual_report_all_ordinary"): cstat = "known_by_year_logic"
    elif basis == "company_year_percentages": cstat = "known_by_year_logic" if (ordf is not None and ordf > 0.9999) else "allocation_year_percentage"
    else: cstat = "unknown"
    out.append([tb, p, ex, "%.6f" % tot if tot is not None else "", yr,
                "%.6f" % ordf if ordf is not None else "", "%.6f" % stgf if stgf is not None else "", "%.6f" % ltgf if ltgf is not None else "", "%.6f" % rocf if rocf is not None else "", "%.6f" % unsf if unsf is not None else "",
                cstat, basis, src, afl,
                "%.6f" % qty if qty is not None else "", qstat, qb, qs, "%.4f" % qshare_pay if qshare_pay is not None else "", "; ".join(note), colspresent, indep_total])
# per-payment rows that matched nothing
for (p, ex), ir in iss.items():
    if (p, ex) not in used_iss and any(k[1] == p for k in pay): unmatched.append([p, ex, ir["src"], ir["total"], ir["ord"], ir["qual"]])
HDR = ["table_no", "product_id", "ex_date", "total_per_share_in_our_table", "year_used_for_share", "ordinary_fraction", "short_term_gain_fraction_part_of_ordinary", "long_term_gain_fraction", "return_of_capital_fraction", "gain_or_roc_unsplit_fraction",
       "character_status", "character_basis", "character_source", "annual_flag", "qualified_per_share", "qualified_status", "qualified_basis", "qualified_source", "qualified_share_of_ordinary_for_this_payment", "notes", "component_columns_with_a_value_in_our_table", "any_source_row_prints_a_total"]
os.makedirs(OUT, exist_ok=True)
with open(os.path.join(OUT, "fund_payment_character.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(HDR); w.writerows(out)
with open(os.path.join(PF, "payment_character_controls.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["product_id", "ex_date", "comparison", "values", "result", "file"]); w.writerows(controls)
with open(os.path.join(PF, "payment_character_unmatched.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["product_id", "ex_date", "source", "total", "ordinary", "qualified"]); w.writerows(unmatched)
cov = collections.defaultdict(lambda: collections.Counter())
for r in out:
    cov[(r[0], r[1])]["payments"] += 1; cov[(r[0], r[1])]["character_" + r[10]] += 1; cov[(r[0], r[1])]["qualified_" + r[15]] += 1
    if r[13]: cov[(r[0], r[1])]["annual_flag_payments"] += 1
with open(os.path.join(PF, "payment_character_coverage.csv"), "w", encoding="utf-8", newline="") as fh:
    keys = ["payments", "character_known_per_payment", "character_known_unverified", "character_known_by_row_type", "character_known_by_year_logic", "character_allocation_year_percentage", "character_unknown", "qualified_per_payment_issuer", "qualified_computed_from_year_share", "qualified_zero_by_share", "qualified_unknown", "qualified_CHECK", "annual_flag_payments"]
    w = csv.writer(fh); w.writerow(["table_no", "product_id"] + keys)
    for (tb, p), c in sorted(cov.items()): w.writerow([tb, p] + [c.get(k, 0) for k in keys])
tot_ = collections.Counter();
for r in out: tot_[("character", r[10], r[11])] += 1; tot_[("qualified", r[15])] += 1; tot_[("table", r[0], r[10])] += 1
print("payments", len(out))
for k, v in sorted(tot_.items(), key=lambda kv: (kv[0][0], -kv[1])): print(k, v)
print("controls", collections.Counter(c[2] + " -> " + c[4] for c in controls))
# ---- control for the allocation rows: where a company prints per-payment truth (notice rows, Public Storage table), how wrong would 'the annual split applied uniformly to every payment of the year' be?
alloc = []
for tk_, rs_ in notice.items():
    by_file = collections.defaultdict(list)
    for n in rs_: by_file[n["file"]].append(n)
    for fn, ns in by_file.items():
        cash = [fl(n["cash_per_share"]) for n in ns]; tc = sum(cash)
        if len(ns) < 2 or tc <= 0: continue
        cols = {"ordinary": [fl(n["ordinary_box1a"]) or 0.0 for n in ns], "capital_gain": [fl(n["capital_gain_box2a"]) or 0.0 for n in ns], "return_of_capital": [fl(n["nondividend_box3"]) or 0.0 for n in ns]}
        err = {k: max(abs(v[i] / cash[i] - sum(v) / tc) for i in range(len(ns))) for k, v in cols.items()}
        alloc.append([tk_, ns[0]["tax_year_of_notice"], len(ns), "notice", "%.4f" % err["ordinary"], "%.4f" % err["capital_gain"], "%.4f" % err["return_of_capital"], fn])
psa_by_year = collections.defaultdict(list)
for r in out:
    if r[11] == "company_quarterly_table": psa_by_year[r[1] + r[2][:4]].append((float(r[3]), float(r[5]), float(r[7]), float(r[8])))
for k, l in psa_by_year.items():
    tc = sum(x[0] for x in l)
    if len(l) < 2 or tc <= 0: continue
    err = [max(abs(x[j] - sum(y[0] * y[j] for y in l) / tc) for x in l) for j in (1, 2, 3)]
    alloc.append([k[:3], k[3:], len(l), "company table", "%.4f" % err[0], "%.4f" % err[1], "%.4f" % err[2], "PSA 10-K classification table"])
with open(os.path.join(PF, "payment_character_allocation_error.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["ticker", "tax_year", "payments", "source", "max_abs_error_ordinary_fraction", "max_abs_error_capital_gain_fraction", "max_abs_error_return_of_capital_fraction", "file"]); w.writerows(sorted(alloc))
uni = sum(1 for a in alloc if max(float(a[4]), float(a[5]), float(a[6])) <= 0.005)
print("allocation control: company-years with per-payment truth", len(alloc), "| uniform within 0.5 point:", uni, "| worst errors (points):", sorted(((round(100 * max(float(a[4]), float(a[5]), float(a[6])), 1), a[0], a[1]) for a in alloc), reverse=True)[:6])
print("year-boundary payments left unknown:", len(boundary_rows), "| ex-dates inside two annual-table periods (left unknown):", len(ambiguous_periods), ambiguous_periods[:6], collections.Counter(a[0] for a in ambiguous_periods).most_common(6))
with open(os.path.join(PF, "payment_character_build_summary.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["item", "value"])
    for k_, v_ in (("payments", len(out)), ("payments_inside_two_annual_table_periods", len(ambiguous_periods)), ("year_boundary_payments_left_unknown", len(boundary_rows)), ("allocation_control_company_years", len(alloc)),
                   ("allocation_uniform_within_half_point", uni), ("rows_with_sources_disagreeing_on_total_or_component", sum(1 for r in out if "disagree" in r[19]))): w.writerow([k_, v_])
print("notes 'sources disagree':", collections.Counter(r[-3][:60] for r in out if "disagree" in r[-3]).most_common(5), "rows:", sum(1 for r in out if "disagree" in r[-3]))
print("issuer/notice rows matching no payment of ours (for products we hold):", len(unmatched))


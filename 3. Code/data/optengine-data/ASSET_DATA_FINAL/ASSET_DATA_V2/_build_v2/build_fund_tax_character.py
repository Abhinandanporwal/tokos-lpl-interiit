"""Build the fund tax-character table agreed on 2026-11-12: for every fund and every year of the window, the share of its
ordinary dividends that is 'qualified' (taxed at the lower rate).

  published_by_issuer      the issuer's own year-end figure (so far: Vanguard 2020, 2021, 2022, 2024)
  nearest_published_year   no figure published/collected for that year: the same fund's nearest published year (the earlier one on a tie)
  rule_interest_income     bond, Treasury, inflation-bond, T-bill and money-market funds: income is interest, qualified share 0
  rule_tax_exempt_interest municipal bond funds: income is exempt-interest, not ordinary dividends
  not_applicable           gold, silver, commodity-futures, dollar and crypto products
  not_collected            stock, balanced and real-estate funds of other issuers: still to be collected

Usage: python -I build_fund_tax_character.py <ASSET_DATA_V2>
"""
import sys, os, csv, glob, re, zipfile, collections, xml.etree.ElementTree as ET
V2 = sys.argv[1]; PF = os.path.join(V2, "pending_fills")
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
def xlsx_rows(path):
    z = zipfile.ZipFile(path); ss = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", NS): ss.append("".join(t.text or "" for t in si.iter("{%s}t" % NS["m"])))
    for f in sorted(n for n in z.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml", n)):
        for r in ET.fromstring(z.read(f)).iter("{%s}row" % NS["m"]):
            cells = {}
            for c in r.findall("m:c", NS):
                v = c.find("m:v", NS); t = c.get("t"); ref = re.match(r"[A-Z]+", c.get("r")).group(0); n = 0
                for ch in ref: n = n * 26 + ord(ch) - 64
                cells[n - 1] = "" if v is None else (ss[int(v.text)] if t == "s" else v.text)
            if cells: yield [cells.get(k, "") for k in range(max(cells) + 1)]
INV = list(csv.DictReader(open(os.path.join(V2, "DATA_INVENTORY_PRODUCTS.csv"), encoding="utf-8-sig")))
META = {r["ticker"]: r for r in csv.DictReader(open(os.path.join(V2, "other_tables", "02_ETFs_and_mutual_funds", "facts_and_metadata", "fund_metadata_SEC_all_funds__includes_fee_columns", "fund_metadata.csv"), encoding="utf-8-sig"))}
Q = collections.defaultdict(dict)
for f in sorted(glob.glob(os.path.join(PF, "vanguard_qdi_2026-11-12", "raw", "QDI_*.xlsx"))):
    yr = int(os.path.basename(f)[4:8]); hdr = False
    for r in xlsx_rows(f):
        if len(r) >= 3 and r[1].strip().lower() == "symbol": hdr = True; continue
        if hdr and len(r) >= 3 and r[1].strip(): Q[r[1].strip().upper()][yr] = (r[2].strip(), r[3].strip() if len(r) > 3 else "")
def num(s):
    try: return float(s)
    except Exception: return None
# figures from other issuers (collect_issuer_figures.py); the collected table keeps the issuer's definition and source per figure
CI = {}
_ci = os.path.join(V2, "other_tables", "fund_tax_character", "collected_issuer_figures.csv")
if os.path.exists(_ci):
    for r in csv.DictReader(open(_ci, encoding="utf-8")): CI.setdefault(r["product_id"], {})[int(r["year"])] = r
# labelled proxies / derived values (proxy_assignments.csv, written by hand with its evidence; every VALUE is read from a collected figure, never typed)
PX = {}
_px = os.path.join(V2, "other_tables", "fund_tax_character", "proxy_assignments.csv")
if os.path.exists(_px):
    for r in csv.DictReader(open(_px, encoding="utf-8-sig")): PX[r["product_id"]] = r        # utf-8-sig: the file may carry a byte-order mark
DERIVED = {}
_dz = os.path.join(V2, "pending_fills", "qdi_issuer_2026-11-12", "other_own_zero", "own_no_designation_shares.csv")
if os.path.exists(_dz):
    for r in csv.DictReader(open(_dz, encoding="utf-8")): DERIVED.setdefault(r["product_id"], {})[int(r["year"])] = r
YEARS = list(range(2016, 2027)); out = []; cnt = collections.Counter(); todo = []
for r in INV:
    p, dom = r["product_id"], r["domain"]
    if dom.startswith("01"): continue
    name = (META.get(p, {}).get("fund_name") or "")
    low = name.lower()
    if dom[:2] in ("06", "07") or p in ("UUP", "UDN", "USDN"): basis, val = "not_applicable", ""
    elif re.search(r"\bmunicipal\b|\bmuni\b|tax-exempt|tax-free", low) or p == "MUB": basis, val = "rule_tax_exempt_interest", ""      # word boundaries: the plain substring 'muni' also matched 'Communication Services' (fixed 13 Nov 2026: FCOM, VOX, XLC were labelled municipal)
    elif dom[:2] in ("03", "04", "05"): basis, val = "rule_interest_income", "0"
    else: basis, val = None, None
    for y in YEARS:
        if basis:
            out.append([p, y, val, "", basis, "tax rule: TAX_DATA_STANDARD topics CAP-05 / CAP-06; Vanguard's files show no qualified share for its bond and money-market funds" if basis.startswith("rule") else "", "rule" if basis.startswith("rule") else ""]); cnt[basis] += 1; continue
        if p in PX and p not in CI:       # no real figure of its own: labelled proxy / derived / assumed value (never counted as a real figure)
            px = PX[p]; kind = px["method"]
            if kind == "assumed_zero":
                out.append([p, y, "0.0000", "", "assumed_zero_none_printed", "ASSUMPTION: %s | %s" % (px["reason"], px["evidence"]), "assumed_zero_reit"]); cnt["assumed_zero_none_printed"] += 1
            elif kind == "derived_then_nearest":
                dz = DERIVED.get(p, {})
                if y in dz: out.append([p, y, "%.4f" % num(dz[y]["share"]), "", "derived_no_designation_printed", "%s | %s" % (dz[y]["source"], dz[y]["definition"]), "derived_zero_own_reports"]); cnt["derived_no_designation_printed"] += 1
                elif dz:
                    ny = min(dz, key=lambda yy: (abs(yy - y), yy)); out.append([p, y, "%.4f" % num(dz[ny]["share"]), "", "nearest_published_year", "derived figure of %d used for %d (own reports for %d not usable); %s" % (ny, y, y, px["evidence"][-160:]), "proxy_nearest_year"]); cnt["nearest_published_year"] += 1
                else: out.append([p, y, "", "", "not_collected", "", ""]); cnt["not_collected"] += 1
            elif kind == "sibling":
                sib = px["sibling_fund"]; S = CI.get(sib, {})
                if not S: out.append([p, y, "", "", "not_collected", "", ""]); cnt["not_collected"] += 1
                elif y in S: out.append([p, y, "%.4f" % num(S[y]["share"]), "", "proxy_sibling_fund", "PROXY from %s (%d figure): %s | sibling source: %s" % (sib, y, px["reason"], S[y]["source"]), "proxy_sibling_fund"]); cnt["proxy_sibling_fund"] += 1
                else:
                    ny = min(S, key=lambda yy: (abs(yy - y), yy)); out.append([p, y, "%.4f" % num(S[ny]["share"]), "", "proxy_sibling_nearest_year", "PROXY from %s (its %d figure used for %d, no %s figure for %d): %s" % (sib, ny, y, sib, y, px["reason"]), "proxy_sibling_nearest_year"]); cnt["proxy_sibling_nearest_year"] += 1
            if kind == "derived_then_nearest" and not DERIVED.get(p): pass
            continue
        pub = {yy: v for yy, v in Q.get(p, {}).items() if num(v[0]) is not None}
        if not pub and p in CI:        # another issuer's own published figures
            cp = CI[p]
            if y in cp:
                ar = cp[y]["definition"].startswith(("issuer annual report", "company annual report"))     # fiscal-year figure from an SEC annual report: its own basis label
                nt = cp[y]["definition"].startswith("company tax notice")                                   # company's yearly tax-allocation press release / notice: its own basis label
                bs = "published_in_company_tax_notice" if nt else "published_in_annual_report" if ar else "published_by_issuer"
                out.append([p, y, "%.4f" % num(cp[y]["share"]), "", bs, "%s | %s" % (cp[y]["source"], cp[y]["definition"]), "collected_company_notice" if nt else "collected_annual_report" if ar else "collected_issuer"]); cnt[bs] += 1
            else:
                ny = min(cp, key=lambda yy: (abs(yy - y), yy))
                out.append([p, y, "%.4f" % num(cp[ny]["share"]), "", "nearest_published_year", "issuer figure of %d used for %d (no figure collected for %d); %s" % (ny, y, y, cp[ny]["source"]), "proxy_nearest_year"]); cnt["nearest_published_year"] += 1
            continue
        if y in pub: out.append([p, y, "%.4f" % num(pub[y][0]), "%.4f" % num(pub[y][1]) if num(pub[y][1]) is not None else "", "published_by_issuer", "Vanguard 'Qualified dividend income - %d year-end figures' (pending_fills\\vanguard_qdi_2026-11-12\\raw\\QDI_%d.xlsx)" % (y, y), "collected_issuer"]); cnt["published_by_issuer"] += 1
        elif pub:
            ny = min(pub, key=lambda yy: (abs(yy - y), yy))
            out.append([p, y, "%.4f" % num(pub[ny][0]), "%.4f" % num(pub[ny][1]) if num(pub[ny][1]) is not None else "", "nearest_published_year", "Vanguard figure of %d used for %d (no figure collected for %d)" % (ny, y, y), "proxy_nearest_year"]); cnt["nearest_published_year"] += 1
        else:
            out.append([p, y, "", "", "not_collected", "", ""]); cnt["not_collected"] += 1
            if y == 2016: todo.append((p, dom[:2], name[:50]))
d = os.path.join(V2, "other_tables", "fund_tax_character"); os.makedirs(d, exist_ok=True)
with open(os.path.join(d, "fund_qualified_dividend_share.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["product_id", "year", "qualified_share_of_ordinary_dividends", "qualified_share_of_short_term_gain_distributions", "basis", "source", "data_status"]); w.writerows(out)
with open(os.path.join(d, "funds_still_to_collect.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["product_id", "domain", "fund_name"]); w.writerows(todo)
print("fund-year rows:", len(out), dict(cnt)); print("funds with no figure yet:", len(todo))
U46 = "AGG AOK AOM AOR HYG IEF IJH ITOT IVV IWM IYR LQD SHY TLT VNQ BIL BND FXAIX MUB QQQ RWR SPY TIP VBIAX VFIAX VGT VOO VTI VWO VXUS XLRE FBTC GLD IAU IBIT SPAXX DBC EFA FNCMX PDBC QQQM SCHP SGOV VMFXX".split()
st = {}
for r in out:
    if r[0] in U46 and r[1] == 2024: st[r[0]] = r[4]
print("PI list by basis (year 2024):", {b: sorted(p for p, v in st.items() if v == b) for b in sorted(set(st.values()))})

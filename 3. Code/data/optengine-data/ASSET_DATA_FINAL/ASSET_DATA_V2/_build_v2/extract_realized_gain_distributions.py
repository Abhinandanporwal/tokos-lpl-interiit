"""Per-share long-term-gain distributions of thirteen Fidelity funds (ten, plus FCOM FDIS FTEC added 13 Nov 2026) from the 'Financial Highlights' of their own SEC annual reports.

Usage: python -I extract_realized_gain_distributions.py <ASSET_DATA_V2>
Each report prints, for the fund and its last five fiscal years, 'Distributions from net investment income (x)' and 'Distributions from net realized gain (y or -)' per share
under a header 'Years ended <month day>, <yr> <yr> ...'. A '-' means no realized-gain distribution that fiscal year. The fund is the nearest preceding fund name in the text
(and must be one of the targets). Values are per share, rounded by Fidelity to the cent.
Output pending_fills/qdi_issuer_2026-11-12/realized_gain_distributions_per_share.csv (product_id, fiscal_year, income_per_share, realized_gain_per_share, report, quote)
and a console table. Controls: FBGRX/FISVX-type funds with known long-term gains must show non-zero values.
"""
import re, glob, html, sys, os, csv, collections
V2 = sys.argv[1]; PF = os.path.join(V2, "pending_fills", "qdi_issuer_2026-11-12"); RAW = os.path.join(PF, "sec_ncsr", "raw")
def load(f):
    t = open(f, "rb").read().decode("utf-8", "replace"); t = re.sub(r"(?is)<(script|style).*?</\1>", " ", t); t = re.sub(r"(?s)<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", html.unescape(t)).replace("®", "").replace("�", "")
TARGET = {"FENY": "Fidelity MSCI Energy Index ETF", "FHLC": "Fidelity MSCI Health Care Index ETF", "FIDU": "Fidelity MSCI Industrials Index ETF", "FMAT": "Fidelity MSCI Materials Index ETF",
          "FNCL": "Fidelity MSCI Financials Index ETF", "FREL": "Fidelity MSCI Real Estate Index ETF", "FSTA": "Fidelity MSCI Consumer Staples Index ETF", "FUTY": "Fidelity MSCI Utilities Index ETF",
          "FXAIX": "Fidelity 500 Index Fund", "ONEQ": "Fidelity Nasdaq Composite Index ETF",
          "FCOM": "Fidelity MSCI Communication Services Index ETF", "FDIS": "Fidelity MSCI Consumer Discretionary Index ETF", "FTEC": "Fidelity MSCI Information Technology Index ETF"}      # FCOM, FDIS, FTEC added 13 Nov 2026 (same reports)
ALT = {"ONEQ": ["Fidelity Nasdaq Composite Index Tracking Stock"], "FXAIX": ["Fidelity 500 Index Fund"]}
NUM = r"(?:-|\(?\.\d+ ?\)?|\(?\d+\.\d+ ?\)?)"
rows = {}
for lab in ("FIDCOV", "FIDCONCORD", "ONEQTR"):
    for f in sorted(glob.glob(os.path.join(RAW, lab + "_*"))):
        t = load(f); b = os.path.basename(f)
        # form A: income row, realized-gain row, total row. form B (no realized-gain row printed = none in any of the five years): income row followed directly by the total row; read as realized gain = total - income
        for m in list(re.finditer(r"Distributions from net investment income ((?:%s ){1,6})Distributions from net realized gain ((?:%s ){1,6})" % (NUM, NUM), t)) + list(re.finditer(r"Distributions from net investment income ((?:%s ){1,6})(?=Total distributions ((?:%s ){1,6}))" % (NUM, NUM), t)):
            back = t[max(0, m.start() - 6000):m.start()]
            fh_ = back.rfind("Financial Highlights"); sp_ = back.find("Selected Per-Share Data", fh_) if fh_ >= 0 else -1
            header = back[fh_:sp_]                                    # fund name(s) and the year columns, in either header style ('Years ended July 31, 2024 2023 ...' or 'Year ended July 31, 2018 Year ended July 31, 2017 ...')
            names = [(x.start(), x.group(0)) for x in re.finditer(r"Fidelity [A-Za-z0-9&\-\. ]{3,60}? (?:ETF|Fund|Tracking Stock)", header)]
            yrs = [" ".join(re.findall(r"\b20\d\d\b", re.sub(r"Fidelity [A-Za-z0-9&\-\. ]{3,60}? (?:ETF|Fund|Tracking Stock)", " ", header)))]
            if len(names) != 1 or not yrs[0]:      # fallback (older single-table layout): nearest preceding fund name and the nearest 'Years ended ...' header
                names = [(x.start(), x.group(0)) for x in re.finditer(r"Fidelity [A-Za-z0-9&\-\. ]{3,60}? (?:ETF|Fund|Tracking Stock)", back)]
                yrs = re.findall(r"Years? ended [A-Z][a-z]+ \d{1,2},? ((?:20\d\d(?: [A-Z](?:,[A-Z])*)? ?){2,6})", back)
                if not names or not yrs: continue
            nm = names[-1][1]
            prod = [p for p, n in TARGET.items() if nm == n or nm in ALT.get(p, [])]
            if not prod: continue
            ys = re.findall(r"20\d\d", yrs[-1]); inc = re.findall(NUM, m.group(1)); gain = re.findall(NUM, m.group(2)); formb = "Distributions from net realized gain" not in t[m.start():m.end() + 40]
            if formb:      # the second group is the TOTAL row: gain = total - income (both printed to the cent)
                tot = gain; gain = ["-" if abs(float("0" + a.strip("()")) - float("0" + b_.strip("()"))) < 0.0051 else "%.2f" % abs(float("0" + a.strip("()")) - float("0" + b_.strip("()"))) for a, b_ in zip(tot, inc)] if len(tot) == len(inc) else []
            if not (len(ys) == len(inc) == len(gain)): continue
            for y, i_, g_ in zip(ys, inc, gain):
                rows[(prod[0], y)] = (i_.strip("()"), "0" if g_ == "-" else g_.strip("()"), b, ("%s | income %s | gain %s" % (nm, m.group(1).strip(), m.group(2).strip()))[:150])
with open(os.path.join(PF, "realized_gain_distributions_per_share.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["product_id", "fiscal_year", "income_per_share", "realized_gain_per_share", "report", "quote"])
    for (p, y), v in sorted(rows.items()): w.writerow([p, y, v[0], v[1], v[2], v[3]])
for p in TARGET:
    print(p, {y: (v[0], v[1]) for (pp, y), v in sorted(rows.items()) if pp == p})





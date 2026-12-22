"""Read the Schwab ETFs' SEC annual reports (N-CSR, Schwab Strategic Trust): qualified dividends designated per fund and ordinary-income distributions per fund.

Usage: python -I parse_schwab_ncsr.py <pending_fills/qdi_issuer_2026-11-12>
The report prints (a) 'the funds designated the following amounts of the dividend distributions as qualified dividends ... <fund> $<amount> ...' and
(b) 'The tax basis components of distributions paid during the current and prior fiscal years were: <fund names> Current fiscal year end distributions
Ordinary income $<amounts in the same order>'. Share = (a) / (b) for the same fund and fiscal year. A share above 1 is not written (reported instead).
Output schwab_ncsr_designations.csv in the same layout as fidelity_ncsr_designations.csv (period = fiscal_year, qdi_percent = 100 x share), plus the two dollar figures.
"""
import sys, os, re, csv, glob, html
D = sys.argv[1]
def text_of(f):
    t = open(f, "rb").read().decode("utf-8", "replace")
    t = re.sub(r"(?is)<(script|style).*?</\1>", " ", t); t = re.sub(r"(?s)<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", html.unescape(t))
NAME = r"Schwab [A-Za-z0-9\.\-&® ]+?(?:ETF|Fund)"
rows = []; bad = []; seen = set()
for f in sorted(glob.glob(os.path.join(D, "sec_ncsr", "raw", "SCHW*_*"))):
    b = os.path.basename(f); fye = re.match(r"[A-Z0-9]+_(\d{4}-\d{2}-\d{2})_", b).group(1)
    t = text_of(f)
    qd = {}
    for m in re.finditer(r"as qualified dividends for the purposes? of the maximum rate under (?:section )?1\(h\)(?:\(ii\)|\(11\)) of the Internal Revenue Code\.[^.]*\.", t):
        seg = t[m.end():m.end() + 1500]
        for n in re.finditer(r"(%s) \$?([\d,]{5,})(?= |$)" % NAME, seg):
            if re.search(r"Under section 852|For the (?:fiscal year|period)|hereby designate|certain funds designate|foreign tax credit|\d+ Schwab [A-Za-z ]+ \| Annual Report", seg[:n.start()]): break
            qd[n.group(1).strip()] = int(n.group(2).replace(",", ""))
    oi = {}
    for m in re.finditer(r"tax basis components of distributions paid during the current and prior fiscal years were as follows: CURRENT FISCAL YEAR END DISTRIBUTIONS PRIOR FISCAL YEAR END DISTRIBUTIONS ORDINARY INCOME LONG-TERM CAPITAL GAINS ORDINARY INCOME LONG-TERM CAPITAL GAINS (.{0,1800}?) Distributions paid to shareholders", t):
        for n in re.finditer(r"(%s) \$?([\d,]+)" % NAME, m.group(1)): oi[n.group(1).strip()] = int(n.group(2).replace(",", ""))
    for m in re.finditer(r"tax basis components of distributions paid during the current and prior fiscal years were: CURRENT FISCAL YEAR END DISTRIBUTIONS PRIOR FISCAL YEAR END DISTRIBUTIONS ORDINARY INCOME ORDINARY INCOME ((?:%s \$?[\d,]+ \$?[\d,N/A]+ ?)+)" % NAME, t):
        for n in re.finditer(r"(%s) \$?([\d,]+) \$?([\d,]+|N/A)" % NAME, m.group(1)): oi[n.group(1).strip()] = int(n.group(2).replace(",", ""))
    for m in re.finditer(r"tax basis components of distributions paid during the current and prior fiscal years were: (.*?) Current (?:fiscal year end|period) distributions Ordinary income ((?:(?:\$ ?[\d,]+|N/A|—|\?) ?)+)", t):
        names = [x.strip() for x in re.findall(r"(%s)(?= Schwab| $|$)" % NAME, m.group(1) + " ")]
        if not names: names = [x.strip() for x in re.findall(NAME, m.group(1))]
        amts = re.findall(r"\$ ?([\d,]+)|(N/A|—|\?)", m.group(2))
        amts = [(a if a else None) for a, _ in amts] if False else [x[0] if x[0] else None for x in amts]
        if len(names) == len(amts):
            for n, a in zip(names, amts):
                if a: oi[n] = int(a.replace(",", ""))
        else: bad.append([b, "name/amount count differ", len(names), len(amts)])
    # foreign tax credit passed through to shareholders (Box 7). Box 1a / the designated qualified amount are stated GROSS of that tax, while the tax-basis
    # 'ordinary income distributions' are net of it, so for a fund with a pass-through the like-for-like denominator is ordinary income + foreign tax credit.
    ftc = {}
    for m in re.finditer(r"foreign tax credit of \$([\d,]+)", t):
        back = t[max(0, m.start() - 320):m.start()]
        for fn in ("Schwab International Index Fund",):
            if fn in back and fn not in ftc: ftc[fn] = int(m.group(1).replace(",", ""))
    for n, q in qd.items():
        if n in oi and oi[n] > 0:
            k = (n, fye)
            if k in seen: continue
            seen.add(k)
            if n in ftc:
                share = q / (oi[n] + ftc[n]); form = "Schwab_QDI_dollars_over_(ordinary_income_dollars+foreign_tax_credit_dollars)"
                if share > 1.0001: bad.append([b, n, "QDI exceeds ordinary income + foreign tax credit", "%d / %d" % (q, oi[n] + ftc[n])]); continue
                rows.append(["SCHWCAP", fye, n, "fiscal_year", "%.4f" % (share * 100), form, b, q, oi[n] + ftc[n]]); continue
            share = q / oi[n]
            if share > 1.0001: bad.append([b, n, "QDI dollars exceed ordinary income dollars", "%d / %d" % (q, oi[n])]); continue
            rows.append(["SCHWSTRAT", fye, n, "fiscal_year", "%.4f" % (share * 100), "Schwab_QDI_dollars_over_ordinary_income_dollars", b, q, oi[n]])
with open(os.path.join(D, "schwab_ncsr_designations.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["label", "fiscal_year_end", "fund", "period", "qdi_percent", "form", "source_file", "qdi_dollars", "ordinary_income_dollars"]); w.writerows(rows)
print("rows", len(rows), "problems", len(bad))
for x in bad[:10]: print("  ", x)
import collections; print(sorted(collections.Counter(r[2] for r in rows).items()))


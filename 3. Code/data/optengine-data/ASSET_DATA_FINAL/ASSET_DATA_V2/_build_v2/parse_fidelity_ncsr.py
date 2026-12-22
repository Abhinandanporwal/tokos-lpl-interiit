"""Read the 'Distributions (Unaudited)' paragraphs of Fidelity's SEC annual reports (N-CSR) for the qualified-dividend share.

Usage: python -I parse_fidelity_ncsr.py <pending_fills/qdi_issuer_2026-11-12>
Input: sec_ncsr/raw/<LABEL>_<fiscal year end>_<accession>_<document>  (downloaded from sec.gov, see FETCH_LOG.csv).
Fidelity's words for qualified dividend income: 'dividends ... as amounts which may be taken into account as a dividend for the purposes of the
maximum rate under section 1(h)(11) of the Internal Revenue Code'. Three printed forms are read:
  S  sentence  'The fund | <Fund> designates P1%, P2% of the dividends distributed in <months>[, respectively] during the fiscal year as amounts ...'
     or one P% for the whole fiscal year. A sentence without the fund's name belongs to the nearest preceding '1. Organization. <Fund> (the Fund) is a fund of' sentence.
  T1 table  header 'Month YYYY Month YYYY ...' then rows '<Fund name> p % p % ...' ('?' or a dash = no distribution that month)
  T2 table  rows '<Fund name> Month YYYY p% Month YYYY p%'
Anything else (several share classes with different percentages, a sentence that covers several funds, unreadable) goes to fidelity_ncsr_unassigned.csv
and is NOT guessed. Output fidelity_ncsr_designations.csv: label, fiscal_year_end, fund, period, qdi_percent, form, source file.
"""
import sys, os, re, csv, glob, html, collections
D = sys.argv[1]
MON = "January|February|March|April|May|June|July|August|September|October|November|December"
MONL = MON.split("|")
PCTN = r"\d{1,3}(?:\.\d+)?%"
SEP = r"(?:, and |, | and )?"
def text_of(f):
    t = open(f, "rb").read().decode("utf-8", "replace")
    t = re.sub(r"(?is)<(script|style).*?</\1>", " ", t); t = re.sub(r"(?s)<[^>]+>", " ", t)
    t = re.sub(r"\s+", " ", html.unescape(t))
    return re.sub(r"(\d) %", r"\1%", t).replace("Distribu tions", "Distributions")
LABELS = ("FIDCONCORD", "FIDCOV", "FIDSALEM", "FIDSELECT", "FIDSEC", "FIDABER", "FIDPUR", "FIDSUMMER", "FIDDEV", "ONEQTR")
rows = []; un = []
for f in sorted(glob.glob(os.path.join(D, "sec_ncsr", "raw", "*"))):
    b = os.path.basename(f); m = re.match(r"([A-Z]+)_(\d{4}-\d{2}-\d{2})_", b)
    if not m or m.group(1) not in LABELS: continue
    label, fye = m.group(1), m.group(2)
    t = text_of(f)
    orgs = [(x.start(), x.group(1).strip()) for x in re.finditer(r"([A-Z][^.()]{3,80}?) \((?:the )?(?:Fund|Funds)\) (?:is|are) (?:a fund|an exchange-traded fund|funds|a series|series)", t)]
    orgmarks = [x.start() for x in re.finditer(r"\d+\. Organization\.", t)]
    for h in re.finditer(r"1\(h\)\(11\)", t):
        pre = t[max(0, h.start() - 600):h.end()]; quote = pre[-380:]
        prev = [o for o in orgs if o[0] < h.start()]; org = prev[-1][1] if prev else ""
        # a different '<n>. Organization.' sentence between the matched one and this paragraph means the matched fund is not the one this paragraph belongs to
        if prev and any(prev[-1][0] + 25 < p < h.start() for p in orgmarks): org = ""
        a = re.search(r"((?:[A-Z][A-Za-z0-9®&\-\. ]{2,70}?(?:ETF|Fund|Portfolio)|The fund)) designates ((?:%s%s)+) of the dividends? distributed in ((?:(?:%s)%s)+),? ?(?:respectively )?during the fiscal year as amounts which may be taken into account" % (PCTN, SEP, MON, SEP), pre)
        s = re.search(r"((?:[A-Z][A-Za-z0-9®&\-\. ]{2,70}?(?:ETF|Fund|Portfolio)|The fund)) designates (%s) of the dividends? distributed during the fiscal year as amounts which may be taken into account" % PCTN, pre)
        ac = re.search(r"((?:[A-Z][A-Za-z0-9 ®&\-\.]*? designates (?:%s%s)+(?:; ?)?(?:and )?)+)\s*of (?:the )?dividends? distributed in ((?:(?:%s)%s)+),? ?(?:respectively )?during the fiscal year as amounts which may be taken into account" % (PCTN, SEP, MON, SEP), pre)
        if ac and not (a or s) and org and not re.search(r" and |, ", org):
            short = re.sub(r"^Fidelity\W* ", "", org.replace("®", "")).replace(" Fund", "").strip().lower()
            mons = re.findall(MON, ac.group(2)); hit_cls = None
            for sj in re.finditer(r"([A-Z][A-Za-z0-9 ®&\-\.]*?) designates ((?:%s%s)+)" % (PCTN, SEP), ac.group(1)):
                nm = re.sub(r"^(?:and )?", "", sj.group(1).strip()).replace("®", "").strip().lower()
                if nm == short or nm == org.lower().replace("®", "").strip() or nm == short.replace("fidelity ", ""):
                    hit_cls = re.findall(r"(\d{1,3}(?:\.\d+)?)%", sj.group(2))
            if hit_cls and len(hit_cls) == len(mons):
                for mo, p in zip(mons, hit_cls): rows.append([label, fye, org, mo, p, "S_class_main", b])
                continue
        if a or s:
            mm = a or s; subj = mm.group(1).split(" designates")[0]
            fund = org if subj.strip().lower() == "the fund" else subj.strip()
            if not fund or re.search(r" and |, ", fund): un.append([label, fye, fund, "fund not identified uniquely", quote]); continue
            if a:
                pcts = re.findall(r"(\d{1,3}(?:\.\d+)?)%", a.group(2)); mons = re.findall(MON, a.group(3))
                if len(pcts) != len(mons): un.append([label, fye, fund, "months/percentages count differ", quote]); continue
                for mo, p in zip(mons, pcts): rows.append([label, fye, fund, mo, p, "S_per_month", b])
            else: rows.append([label, fye, fund, "fiscal_year", s.group(2).rstrip("%"), "S_single", b])
            continue
        # tables: the block that follows the phrase
        after = t[h.end():h.end() + 7000]; after = re.sub(r"^ ?of the Internal Revenue Code\.?", "", after).strip()
        # the block ends where the next table or paragraph starts. 13 Nov fix: 'The funds hereby designate the percentages noted below of the short-term capital gain dividends ... for nonresident alien shareholders'
        # is a DIFFERENT table with the same column header; it used to be read as qualified-dividend rows (FSPTX Dec 2020: 100% from that table against the QDI row 17%).
        stop = re.search(r"The funds? will notify|A percentage of the dividends|Liquidity Risk|Item \d|The funds? hereby designate|The amounts? per share|nonresident alien|short-term capital gain dividends", after)
        blk = after[:stop.start()] if stop else after[:3000]
        hdr = re.match(r"((?:(?:%s) \d{4} ?)+)" % MON, blk)
        got = 0
        if hdr:                                                                   # T1: columns
            cols = re.findall(r"((?:%s) \d{4})" % MON, hdr.group(1)); body = blk[hdr.end():]
            for r in re.finditer(r"([A-Z][A-Za-z0-9®&\-\. ]{3,80}?(?:ETF|Fund|Portfolio)) ((?:(?:\d{1,3}(?:\.\d+)?%|\?|—|–|-) ?)+)", body):
                vals = re.findall(r"\d{1,3}(?:\.\d+)?%|\?|—|–|-", r.group(2))
                if len(vals) != len(cols): un.append([label, fye, r.group(1), "T1 row has %d values for %d columns" % (len(vals), len(cols)), r.group(0)[:300]]); continue
                for c, v in zip(cols, vals):
                    if v.endswith("%"): rows.append([label, fye, r.group(1).strip(), c, v.rstrip("%"), "T1_table", b]); got += 1
        else:                                                                     # T2: 'Fund Month YYYY p% Month YYYY p%'
            cls1 = bool(re.match(r"\s*Investor Class", blk))      # header 'Investor Class Institutional Premium Class ...': the first value of each month is the Investor Class (the class of the retail ticker)
            one = r"(?:%s|-|—|–|\?)" % PCTN
            for r in re.finditer(r"([A-Z][A-Za-z0-9®&\-\. ]{3,80}?(?:ETF|Fund|Portfolio)) ((?:(?:%s) \d{4} %s(?: %s)* ?)+)" % (MON, one, one), blk):
                for c, vs in re.findall(r"((?:%s) \d{4}) (%s(?: %s)*)" % (MON, one, one), r.group(2)):
                    vals = vs.split()
                    if len(vals) > 1 and not cls1: un.append([label, fye, r.group(1).strip(), "T2 row with several class columns (class not known)", c + " " + vs]); continue
                    if vals[0].endswith("%"): rows.append([label, fye, r.group(1).strip(), c, vals[0].rstrip("%"), "T2_table_investor_class" if len(vals) > 1 else "T2_table", b]); got += 1
        if not got: un.append([label, fye, org, "table with classes or unreadable", blk[:300]])
# de-duplicate (the same report text is repeated in the document several times)
seen = set(); out = []
for r in rows:
    k = tuple(r[:6])
    if k in seen: continue
    seen.add(k); out.append(r)
with open(os.path.join(D, "fidelity_ncsr_designations.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["label", "fiscal_year_end", "fund", "period", "qdi_percent", "form", "source_file"]); w.writerows(out)
with open(os.path.join(D, "fidelity_ncsr_unassigned.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["label", "fiscal_year_end", "fund_guess", "reason", "quote"]); w.writerows(un)
print("designation rows", len(out), "unassigned", len(un))
print(sorted(collections.Counter(r[2] for r in out).items()))
print(collections.Counter(u[3][:40] for u in un).most_common(8))



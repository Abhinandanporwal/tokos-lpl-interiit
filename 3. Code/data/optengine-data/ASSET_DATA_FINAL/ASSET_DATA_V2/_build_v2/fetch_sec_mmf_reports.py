"""Collect the SEC annual reports (N-CSR) of the two money-market funds whose income before 2022 is missing, and print the
financial-highlights passages so that the per-year figures can be read by eye.

Usage: python -I fetch_sec_mmf_reports.py <out_dir>
URLs are the N-CSR documents already listed in sec_annual_filings\tax_character__tax_character.csv. Generic User-Agent.
"""
import sys, os, re, csv, time, html, hashlib, datetime, urllib.request, urllib.error
OUT = sys.argv[1]; RAW = os.path.join(OUT, "raw"); os.makedirs(RAW, exist_ok=True)
UA = "asset-data-research-script/1.0"
if "--contact-from-env" in sys.argv:      # sec.gov/Archives refuses requests without an identity; the value is never printed or saved
    UA = os.environ.get("SEC_CONTACT", "") or sys.exit("SEC_CONTACT is not set")
JOBS = [
    ("SPAXX_NCSR_2017-06-27.htm", "https://www.sec.gov/Archives/edgar/data/917286/000137949117004244/filing912.htm"),
    ("SPAXX_NCSR_2022-06-21.htm", "https://www.sec.gov/Archives/edgar/data/917286/000137949122002357/filing912.htm"),
    ("SPAXX_NCSR_2026-06-22.htm", "https://www.sec.gov/Archives/edgar/data/917286/000091728626000056/filing12083.htm"),
    ("SWVXX_NCSR_2022-03-03.htm", "https://www.sec.gov/Archives/edgar/data/857156/000119312522064062/d254770dncsr.htm"),
    ("SWVXX_NCSR_2018-03-02.htm", "https://www.sec.gov/Archives/edgar/data/857156/000119312518068825/d527973dncsr.htm"),
]
logf = open(os.path.join(OUT, "FETCH_LOG.csv"), "a", encoding="utf-8", newline=""); w = csv.writer(logf)
w.writerow(["file", "url", "status", "bytes", "sha256", "retrieved_utc"])
for name, url in JOBS:
    dest = os.path.join(RAW, name)
    if not os.path.exists(dest):
        status, body = "", b""
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "identity"})
            with urllib.request.urlopen(req, timeout=120) as r: body = r.read()
            status = "ok"
            with open(dest, "wb") as fh: fh.write(body)
        except urllib.error.HTTPError as e: status = "HTTP %s" % e.code
        except Exception as e: status = type(e).__name__
        w.writerow([name, url, status, len(body), hashlib.sha256(body).hexdigest() if body else "", datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")])
        print(name, status, len(body)); time.sleep(0.5)
logf.close()
def text(p):
    t = open(p, "rb").read().decode("utf-8", "replace")
    t = re.sub(r"(?is)<(script|style).*?</\1>", " ", t); t = re.sub(r"(?s)<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", html.unescape(t))
for name, _ in JOBS:
    p = os.path.join(RAW, name)
    if not os.path.exists(p): continue
    t = text(p)
    pat = r"Financial Highlights Fidelity Government Money Market Fund(?! (Capital|Daily|Advisor|Premium|Class))" if name.startswith("SPAXX") else r"(?i)financial highlights (schwab value advantage money fund|schwab prime advantage money fund)[^.]{0,40}investor shares|FINANCIAL HIGHLIGHTS Investor Shares"
    hits = [m.start() for m in re.finditer(pat, t)]
    print("\n=====", name, "chars=%d" % len(t), "passages found=%d" % len(hits))
    for h in hits[:4]:
        print("  ...", t[h:h + 1100].encode("ascii", "replace").decode())

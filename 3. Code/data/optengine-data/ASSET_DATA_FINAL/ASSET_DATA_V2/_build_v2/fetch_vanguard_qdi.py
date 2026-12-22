"""Collect Vanguard's published qualified-dividend-income (QDI) year-end files (issuer source) and the 2025 page.

Usage: python -I fetch_vanguard_qdi.py <out_dir>
Source pages: https://advisors.vanguard.com/tax-center  (links listed there on 2026-11-12). Generic User-Agent, no personal details.
"""
import sys, os, csv, time, hashlib, datetime, urllib.request, urllib.error
OUT = sys.argv[1]; RAW = os.path.join(OUT, "raw"); os.makedirs(RAW, exist_ok=True)
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
BASE = "https://advisors.vanguard.com"
JOBS = [
    ("QDI_2024.xlsx", "/content/dam/fas/pdfs/Qualified%20dividend%20income_2024final.xlsx"),
    ("QDI_2023.xlsx", "/content/dam/fas/pdfs/QDI_2023_year_end_figures.xlsx"),
    ("QDI_2022.xlsx", "/content/dam/fas/pdfs/QDI_2022%20year-end%20figures.xlsx"),
    ("QDI_2021.xlsx", "/content/dam/fas/pdfs/2021QDIarchive.xlsx"),
    ("QDI_2020.xlsx", "/content/dam/fas/pdfs/2020_QDI_Archive_File.xlsx"),
    ("QDI_2025_page.html", "/tax-center/qualified-dividend-income"),
    ("year_end_distributions_2025_page.html", "/tax-center/year-end-distributions"),
]
logf = open(os.path.join(OUT, "FETCH_LOG.csv"), "a", encoding="utf-8", newline=""); w = csv.writer(logf)
w.writerow(["file", "url", "status", "bytes", "sha256", "retrieved_utc"])
for name, path in JOBS:
    url = BASE + path; status, body = "", b""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=60) as r: body = r.read()
        status = "ok"
        with open(os.path.join(RAW, name), "wb") as fh: fh.write(body)
    except urllib.error.HTTPError as e: status = "HTTP %s" % e.code
    except Exception as e: status = type(e).__name__
    w.writerow([name, url, status, len(body), hashlib.sha256(body).hexdigest() if body else "", datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")])
    print(name, status, len(body)); time.sleep(1)
logf.close()

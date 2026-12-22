"""Open the REIT tax-notice links that the plain downloader could not fetch, in a VISIBLE Chrome window, and save each page.

Run it yourself (it opens a Chrome window; leave the window alone until it finishes):
    pip install playwright                      (once; no browser download needed if Chrome is installed)
    python open_and_save_reit_notices.py <reit_notices folder>          (do NOT add -I: it hides the per-user Playwright install)
e.g.  python -I open_and_save_reit_notices.py "D:\\...\\ASSET_DATA_V2\\pending_fills\\qdi_issuer_2026-11-12\\reit_notices"

What it does
  - reads notice_urls.csv; skips every link that already has a file in raw\\ or manual\\ (so it only handles the missing ones)
  - opens each link in Chrome (your installed Chrome; falls back to Edge). It uses the browser exactly as it is: no disguise, no hidden-automation tricks.
  - a page that is a PDF is saved as <TICKER>_<label>.pdf; a normal web page is saved as the rendered page <TICKER>_<label>.html (the parser reads both)
  - waits 4 seconds between pages
  - does NOT log in anywhere and does NOT try to get past a block: if a page shows 'access denied', a captcha or 'verify you are human', or is empty,
    it is skipped and listed at the end ('save by hand'); you can then save that one yourself from your own browser
Files go to <folder>\\manual\\ and every attempt is added to <folder>\\DOWNLOAD_LOG.csv (url, status, bytes, SHA-256, time).
"""
import sys, os, csv, time, hashlib, datetime
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sys.exit("Playwright is not installed. Run:  pip install playwright   and then run this script again.")
D = sys.argv[1]; MAN = os.path.join(D, "manual"); os.makedirs(MAN, exist_ok=True)
rows = list(csv.DictReader(open(os.path.join(D, "notice_urls.csv"), encoding="utf-8")))
log = os.path.join(D, "DOWNLOAD_LOG.csv"); new = not os.path.exists(log)
lw = csv.writer(open(log, "a", newline="", encoding="utf-8"))
if new: lw.writerow(["ticker", "label", "url", "status", "bytes", "sha256", "fetched_utc"])
BLOCK = ("access denied", "captcha", "verify you are human", "are you a robot", "unusual traffic", "request blocked", "errors.edgesuite.net")
def have(stem): return any(os.path.exists(os.path.join(D, sub, stem + ext)) for sub in ("raw", "manual") for ext in (".pdf", ".html"))
def note(tk, lab, url, status, data=b""):
    lw.writerow([tk, lab, url, status, len(data), hashlib.sha256(data).hexdigest() if data else "", datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")])
todo = [r for r in rows if not have("%s_%s" % (r["ticker"], r["label"]))]
print("links still missing:", len(todo))
failed = []
with sync_playwright() as p:
    browser = None
    for channel in ("chrome", "msedge"):
        try: browser = p.chromium.launch(channel=channel, headless=False); print("using", channel); break
        except Exception as e: print("could not start", channel, str(e)[:80])
    if browser is None: sys.exit("No Chrome or Edge could be started. Install Chrome and try again.")
    ctx = browser.new_context(accept_downloads=True)
    for r in todo:
        tk, lab, url = r["ticker"], r["label"], r["url"]; stem = "%s_%s" % (tk, lab)
        page = ctx.new_page()
        try:
            data = None; ext = None
            try:
                resp = page.goto(url, wait_until="domcontentloaded", timeout=60000)
                ctype = (resp.headers.get("content-type", "") if resp else "").lower()
                if resp and ("pdf" in ctype or url.lower().endswith("/pdf")) and resp.status == 200:
                    body = resp.body()
                    if body[:5] == b"%PDF-": data, ext = body, ".pdf"
            except Exception as e:
                if "Download is starting" in str(e):                      # the link is a file download: ask the same browser session for the bytes
                    rr = ctx.request.get(url, timeout=60000)
                    if rr.status == 200 and rr.body()[:5] == b"%PDF-": data, ext = rr.body(), ".pdf"
                else: raise
            if data is None:
                try: page.wait_for_load_state("networkidle", timeout=20000)
                except Exception: pass
                text = (page.inner_text("body") or "") if page.query_selector("body") else ""
                low = text.lower()
                if len(text.strip()) < 400 or any(k in low for k in BLOCK):
                    raise RuntimeError("blocked, empty or captcha page (%d characters of text)" % len(text.strip()))
                data, ext = page.content().encode("utf-8"), ".html"
            open(os.path.join(MAN, stem + ext), "wb").write(data); note(tk, lab, url, "ok (browser)", data); print("ok  ", stem + ext, len(data))
        except Exception as e:
            note(tk, lab, url, "browser failed: " + str(e)[:80]); failed.append((stem, url)); print("FAIL", stem, str(e)[:90])
        finally:
            page.close(); time.sleep(4)
    browser.close()
if failed:
    print("\nSAVE THESE BY HAND from your own browser into the 'manual' folder (same name):")
    for s, u in failed: print("  ", s, "<-", u)
else: print("\nAll missing pages saved.")

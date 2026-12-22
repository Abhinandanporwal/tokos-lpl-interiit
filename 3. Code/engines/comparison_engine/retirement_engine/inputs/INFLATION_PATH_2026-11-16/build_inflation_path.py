"""Builds the single deterministic inflation path (Path A, chosen by the user on 16 Nov 2026) and checks its inputs.

Method (stated assumption): inflation starts from the latest measured rate and settles toward a long-run level,
    rate(n) = LONG_RUN + (START - LONG_RUN) * PERSISTENCE ** n,    n = 1, 2,... (projection year after the valuation date)
  START        = latest measured CPI-W year-on-year change (Sep 2026; Oct 2025 is blank in the series, so Oct 2026 has no year-on-year)
  LONG_RUN     = 2.40 percent: the ultimate annual rate of increase in the CPI-W, alternative II, in the Social Security Trustees' 2026
                 long-range economic assumptions (SSA Actuarial Services, 9 June 2026; fetched with the project's downloader)
  PERSISTENCE  = 0.65: how much of a year's departure from the long-run level carries into the next year, fitted on the annual
                 December-to-December CPI-W changes 1915-2025 (first-order autoregression); the fit is recomputed here and must round to 0.65.
The three numbers above are adopted as written; this script recomputes START and PERSISTENCE from the data and stops if they do not agree.
Output: inflation_path_A_2027_2100.csv. Usage: python -I build_inflation_path.py <project root>
"""
import csv, hashlib, math, os, sys

ROOT = sys.argv[1]; OUT = os.path.join(ROOT, "INFLATION_PATH_2026-11-16")
START_PCT, LONG_RUN_PCT, RHO = 3.93, 2.40, 0.65
N = 74                                       # projection years 1..74 (to the 2100 end of the Trustees' long-range window)
CPI_W = os.path.join(ROOT, "ASSET_DATA_COMPILED", "12_Cross_cutting_inflation_and_reference", "index_series", "cpi_inflation__loop_verified_laptop2", "B0104__V-CPI-R1__cpi_fred_series.csv")
ASSET_ZIP_CHECK = os.path.join(ROOT, "TAX_UPDATE_2026-11-14", "RELEASE_2026-11-15", "ASSET_DATA_FINAL.zip")
SSA_TXT = os.path.join(ROOT, "TAX_UPDATE_2026-11-14", "tax", "workers", "B0934", "raw", "ssa.gov", "2026_Long-Range_Economic_Assumptions.pdf.txt")
csv.field_size_limit(10**9)
sha = lambda p: hashlib.sha256(open(p, "rb").read()).hexdigest()

# ---- inputs from our own data: monthly BLS CPI-W (all items, urban wage earners, not seasonally adjusted), series CWUR0000SA0
s = {}
for r in csv.DictReader(open(CPI_W, encoding="utf-8-sig", newline="")):
    if r["product_id"] == "CWUR0000SA0" and r["value"]: s[r["date"]] = float(r["value"])
def back(d, m): y, mo = int(d[:4]), int(d[5:7]); t = y * 12 + mo - 1 - m; return "%04d-%02d-01" % (t // 12, t % 12 + 1)
yoy = (s["2026-09-01"] / s[back("2026-09-01", 12)] - 1) * 100
print("CPI-W index Sep 2025 %.3f, Sep 2026 %.3f -> year-on-year %.4f%% | Oct 2025 present: %s" % (s["2025-09-01"], s["2026-09-01"], yoy, "2025-10-01" in s))
assert round(yoy, 2) == START_PCT, yoy
dec = {y: s["%d-12-01" % y] for y in range(1913, 2026) if "%d-12-01" % y in s}
pi = {y: (dec[y] / dec[y - 1] - 1) * 100 for y in range(1914, 2026) if y in dec and y - 1 in dec}
ys = [y for y in range(1915, 2026) if y in pi and y - 1 in pi]; x = [pi[y - 1] for y in ys]; z = [pi[y] for y in ys]
mx, mz = sum(x) / len(x), sum(z) / len(z); rho_fit = sum((a - mx) * (b - mz) for a, b in zip(x, z)) / sum((a - mx) ** 2 for a in x); mu_fit = (mz - rho_fit * mx) / (1 - rho_fit)
print("AR(1) on December-to-December CPI-W %d-%d (n=%d): persistence %.4f | implied long-run mean %.2f%% | half-life %.2f years" % (ys[0], ys[-1], len(ys), rho_fit, mu_fit, math.log(0.5) / math.log(rho_fit)))
assert round(rho_fit, 2) == RHO, rho_fit
ssa = open(SSA_TXT, encoding="utf-8").read(); assert "assumed to be 2.4 percent" in " ".join(ssa.split()) or "assumed\nto be 2.4 percent" in ssa
print("SSA text contains the ultimate CPI-W statement; sha256", sha(SSA_TXT)[:16])

# ---- the path
rows = []; level = 1.0
for n in range(1, N + 1):
    rate = LONG_RUN_PCT + (START_PCT - LONG_RUN_PCT) * RHO ** n
    start_level = level; level = level * (1 + rate / 100)
    rows.append({"projection_year": n, "approx_calendar_year": 2026 + n, "annual_inflation_rate_pct": "%.6f" % rate, "annual_inflation_rate": "%.8f" % (rate / 100),
                 "price_level_start_of_year": "%.8f" % start_level, "price_level_end_of_year": "%.8f" % level, "cumulative_inflation_pct": "%.4f" % ((level - 1) * 100)})
os.makedirs(OUT, exist_ok=True)
p = os.path.join(OUT, "inflation_path_A_2027_2100.csv")
with open(p, "w", encoding="utf-8", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()), lineterminator="\n"); w.writeheader(); w.writerows(rows)
print("wrote", p, "| rows", len(rows), "| first rates", [r["annual_inflation_rate_pct"][:5] for r in rows[:6]], "| last", rows[-1]["annual_inflation_rate_pct"][:5], "| price level at 10 / 30 / 74 years:", rows[9]["price_level_end_of_year"][:6], rows[29]["price_level_end_of_year"][:6], rows[-1]["price_level_end_of_year"][:6])
print("csv sha256", sha(p))

# ---- cross-check against the market's expected inflation (breakevens in the final asset zip, latest observation) and against the Trustees' own history statements
import io, zipfile
zf = zipfile.ZipFile(ASSET_ZIP_CHECK); tips = list(csv.DictReader(io.StringIO(zf.read("ASSET_DATA_V2/04_TIPS/series.csv").decode("utf-8-sig"))))
be = {k: sorted([(r["date"], float(r["value"])) for r in tips if r["series_id"] == "breakeven_inflation:" + k and r["value"]])[-1] for k in ("T5YIE_pct", "T10YIE_pct")}
def avg(k): g = 1.0; [g := g * (1 + float(r["annual_inflation_rate"])) for r in rows[:k]]; return (g ** (1 / k) - 1) * 100
print("market breakevens (latest): 5-year %.2f%% on %s, 10-year %.2f%% on %s" % (be["T5YIE_pct"][1], be["T5YIE_pct"][0], be["T10YIE_pct"][1], be["T10YIE_pct"][0]))
print("path average (geometric): next 5 years %.2f%%, next 10 years %.2f%%, next 30 years %.2f%%, all 74 years %.2f%%" % (avg(5), avg(10), avg(30), avg(74)))
print("input files sha256: CPI-W monthly file", sha(CPI_W)[:16], "| asset zip", sha(ASSET_ZIP_CHECK)[:16])

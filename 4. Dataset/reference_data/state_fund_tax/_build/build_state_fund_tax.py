"""Builds the three tables of DATA_STATE_FUND_TAX_2026-11-23 from the four sponsor documents in ../sources (23 Nov 2026).  Needs pypdf.  Run: python -I build_state_fund_tax.py
No value is typed by hand: every number is read from the documents; a product the documents do not name is NOT in the tables (not collected, see SOURCES_AND_LIMITS.md)."""
import csv, json, re, sys
from pathlib import Path
import pypdf

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "sources"
CAT = HERE.parents[1] / "INTEGRATED_ENGINE_2026-11-17" / "engines" / "transition" / "reference" / "PRODUCT_CATALOGUE.csv"
ids = {r["product_id"]: r["domain_folder"] for r in csv.DictReader(open(CAT, encoding="utf-8-sig"))}


def text(name):
    r = pypdf.PdfReader(str(SRC / name))
    return "\n".join((p.extract_text() or "") for p in r.pages)


def flat(t):
    return re.sub(r"\n(?!=====)", " ", t)


# 1. US-government-obligation share of the ordinary dividends, tax year 2025
rows = []
van = flat(text("vanguard_usgo_tax_year_2025.pdf"))
for tic in ids:
    ms = re.findall(r"(\*?)[ ]+" + re.escape(tic) + r"\s+(\d+\.\d+)%", van)
    if ms:
        assert len(set(ms)) == 1, (tic, ms)
        star, pct = ms[0]
        rows.append(dict(product_id=tic, sponsor="Vanguard", usgo_share=round(float(pct) / 100, 6), meets_ca_ct_ny_test=bool(star), document="vanguard_usgo_tax_year_2025.pdf",
                         note="Vanguard marks with * a fund that meets the 50 percent-of-assets threshold of California, Connecticut and New York at each quarter-end"))
fid = flat(text("fidelity_ty25_percentage_us_government_securities.pdf"))
for tic in ids:
    ms = re.findall(r"(\*?)[ ]+" + re.escape(tic) + r"\s+(\d+\.\d+)%", fid)
    if ms:
        assert len(set(ms)) == 1, (tic, ms)
        star, pct = ms[0]
        rows.append(dict(product_id=tic, sponsor="Fidelity", usgo_share=round(float(pct) / 100, 6), meets_ca_ct_ny_test=not bool(star), document="fidelity_ty25_percentage_us_government_securities.pdf",
                         note="Fidelity marks with * a fund that did NOT meet the minimum investment in U.S. government securities required in California, Connecticut and New York"))
m = re.search(r"Fidelity.{0,3} Government Money Market Fund - All Classes(\*?)\s+Various\s+(\d+\.\d+)%", fid)
if m and "SPAXX" in ids:                                           # SPAXX is a class of this fund (listed 'All Classes'); the mapping is by the fund name
    rows.append(dict(product_id="SPAXX", sponsor="Fidelity", usgo_share=round(float(m.group(2)) / 100, 6), meets_ca_ct_ny_test=not bool(m.group(1)), document="fidelity_ty25_percentage_us_government_securities.pdf",
                     note="mapped through the fund name 'Fidelity Government Money Market Fund - All Classes'; star = did NOT meet the California / Connecticut / New York minimum"))
rows.sort(key=lambda r: (r["sponsor"], r["product_id"]))
with open(HERE.parent / "fund_usgo_share_2025.csv", "w", encoding="utf-8", newline="") as f:
    w = csv.DictWriter(f, ["product_id", "sponsor", "tax_year", "usgo_share", "meets_ca_ct_ny_test", "document", "note"])
    w.writeheader()
    for r in rows:
        w.writerow(dict(r, tax_year=2025))
print("usgo rows", len(rows))

# 2. Vanguard High-Yield Tax-Exempt Fund (VWAHX): the share of the tax-exempt interest earned in each state or territory
t = text("vanguard_tax_exempt_by_state_tax_year_2025.pdf")
t = t[t.index("TABLE 2: TAX-EXEMPT"):]
shares, pend = {}, ""
for ln in t.split("\n")[1:]:
    toks = ln.split()
    nums = [x for x in toks if re.fullmatch(r"-|\d+(\.\d+)?%?", x)]
    if len(nums) >= 13:
        name = re.sub(r"\d$", "", (pend + " " + " ".join(x for x in toks if x not in nums)).strip()).replace("Municipal ", "", 1) if pend == "" and ln.startswith("Alabama") is False else (pend + " " + " ".join(x for x in toks if x not in nums)).strip()
        name = re.sub(r"\d$", "", name).strip()
        shares[name] = [0.0 if x == "-" else float(x.rstrip("%")) for x in nums[:13]]
        pend = ""
    elif ln.strip() and not re.search(r"STATE|Fund|Term|Tax|Bond|ETF|Exempt|Money|Market|Balanced|Duration|Core|Limited|Ultra|Short|Long|Intermediate|High|Yield|Managed", ln):
        pend = ln.strip()
shares = {k.replace("Municipal ", ""): v for k, v in shares.items()}
HY = 4                                                            # column 'High-Yield Tax-Exempt Fund' of the document's table 2
terr = ("American Samoa", "Guam", "Northern Mariana Islands", "Puerto Rico", "Virgin Islands")
terr_share = round(sum(shares[x][HY] for x in terr) / 100, 6)
states = [k for k in shares if k not in terr]
with open(HERE.parent / "fund_muni_state_shares_2025.csv", "w", encoding="utf-8", newline="") as f:
    w = csv.writer(f)
    w.writerow(["product_id", "jurisdiction", "state_share", "territory_share_exempt_everywhere", "document"])
    for k in states:
        w.writerow(["VWAHX", k, round(shares[k][HY] / 100, 6), terr_share, "vanguard_tax_exempt_by_state_tax_year_2025.pdf"])
print("muni rows", len(states), "territory share", terr_share, "sum of all", round(sum(v[HY] for v in shares.values()), 2))

# 3. state treatment of municipal interest, tax year 2025 (Fidelity Capital Markets state tax guide, page 7)
g = text("fidelity_capital_markets_state_tax_guide_tax_year_2025.pdf")
seg = g[g.index("Effective tax rate calculations and yield multiplier table"):][:9000]
tab = re.findall(r"^([A-Z][A-Za-z .]+?) ([YN]) ([YN]) ([YN]) (\d+\.\d+)%", seg, re.M)
with open(HERE.parent / "state_muni_treatment_2025.csv", "w", encoding="utf-8", newline="") as f:
    w = csv.writer(f)
    w.writerow(["jurisdiction", "out_of_state_municipal_interest_taxable", "in_state_municipal_interest_taxable", "document", "page"])
    for st, ded, oos, ins, _ in tab:
        w.writerow([st, oos == "Y", ins == "Y", "fidelity_capital_markets_state_tax_guide_tax_year_2025.pdf", 7])
print("states", len(tab))

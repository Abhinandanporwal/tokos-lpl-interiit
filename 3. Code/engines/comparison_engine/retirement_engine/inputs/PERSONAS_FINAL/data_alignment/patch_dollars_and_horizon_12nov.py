"""Patch of 12 Nov 2026 (user decisions 11-12 Nov): schema 0.5.0.

 1. Survey dollars -> 2026 dollars. The SCF summary extract file we hold is in 2025 dollars (checked: its weighted
    medians are 1.09 times the published 2022 medians; the Fed page says "inflation-adjusted to 2025 dollars").
    Factor = CPI-U (not seasonally adjusted) latest month in ASSET_DATA_STANDARD / its 2025 average.
 2. Money fields that come from the survey are scaled and rounded to $1K; fields that are rule-derived are re-derived with
    the same rules (Social Security of workers, liquidity need, itemized components, deduction method);
    synthetic overlays (P15 legacy goal and charity, P17 inheritance) and the $50,000 Social Security cap are NOT scaled.
 3. Deduction method re-derived with the state's marginal rate at the household's income (tax team 2026 brackets incl.
    surtax brackets) instead of the top rate, and with the 2026 SALT cap and its phase-down.
 4. retirement.horizon_age (plan-until age) becomes required: later of the household's life-expectancy ages.
 5. schema_version 0.4.0 -> 0.5.0.

Run:  python patch_dollars_and_horizon_12nov.py <backup_dir>            (dry run, prints the analysis, writes nothing)
      python patch_dollars_and_horizon_12nov.py <backup_dir> --apply    (writes the 54 records and all_personas.json)
<backup_dir> = a copy of personas/records made before the run (used for the leaf-by-leaf proof).
"""
import csv, datetime, glob, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
REC = os.path.join(ROOT, "personas", "records")
TAXT = os.path.join(ROOT, "TAX_DATA_STANDARD", "tables")
ASSET = os.path.join(ROOT, "ASSET_DATA_STANDARD", "12_Cross_cutting_inflation_and_reference", "series.csv")
BACKUP = sys.argv[1]
APPLY = "--apply" in sys.argv


def dump(obj):
    return json.dumps(obj, indent=1, ensure_ascii=False).replace("\n", "\r\n").encode("utf-8")


def rnd(x):
    return float(int(x / 1000.0 + 0.5) * 1000)


# ---------------------------------------------------------------- CPI factor
cpi = {"CPIAUCNS": {}, "CUUR0000SA0": {}}
for r in csv.DictReader(open(ASSET, encoding="utf-8-sig")):
    if r["series_id"] in cpi and r["value"] != "":
        cpi[r["series_id"]][r["date"]] = float(r["value"])
assert cpi["CPIAUCNS"] == cpi["CUUR0000SA0"], "the two CPI-U copies disagree"
c = cpi["CPIAUCNS"]
m25 = sorted(d for d in c if d.startswith("2025"))
latest = max(c)
avg25 = sum(c[d] for d in m25) / len(m25)
F = c[latest] / avg25
print("CPI-U NSA: latest %s = %s; 2025 average of %d months = %.4f (missing: %s); factor = %.5f"
      % (latest, c[latest], len(m25), avg25, [m for m in ["2025-%02d-01" % i for i in range(1, 13)] if m not in c], F))

# ---------------------------------------------------------------- tax-team state brackets (2026)
st = list(csv.DictReader(open(os.path.join(TAXT, "state_facts.csv"), encoding="utf-8-sig")))
pat = re.compile(r"-(ordinary_income(?:_surtax)?)-(.+)-(\d{2})-bracket_(lower|rate)$")
br = {}
for x in st:
    if x["source"] == "tax_team" and x["topic_id"] == "ST-01" and x["tax_year"] == "2026":
        m = pat.search(x["fact_id"])
        if m:
            kind, fs, idx, what = m.groups()
            br.setdefault((x["jurisdiction"], kind, fs), {}).setdefault(idx, {})[what] = float(x["value_std"] or x["value_raw"])
FS = {"married_joint": "married_filing_jointly", "single": "single", "head_of_household": "head_of_household"}


def marginal(state, fs, taxable):
    key = FS[fs]
    out = 0.0
    for kind in ("ordinary_income", "ordinary_income_surtax"):
        tab = br.get((state, kind, key)) or (br.get((state, kind, "single")) if kind == "ordinary_income" else None)
        if not tab:
            continue
        best = None
        for idx, b in sorted(tab.items()):
            if b["lower"] <= taxable:
                best = b["rate"]
        if kind == "ordinary_income":
            out += best if best is not None else 0.0
        elif best is not None:
            out += best
    return out


SD = {"single": 16100, "married_joint": 32200, "head_of_household": 24150}


def salt_cap(magi):
    return max(10000.0, 40400.0 - 0.3 * max(0.0, magi - 505000.0))


def age(p):
    return 2026 - datetime.date.fromisoformat(p["date_of_birth"]).year


def decide(rec):
    """(method, mortgage_interest, salt, detail) with the placeholder rule on the record's current money values."""
    h = rec["household"]
    fs = h["filing_status"]
    ppl = [h["primary"]] + ([h["spouse"]] if h.get("spouse") else [])
    add = sum((2050 if fs in ("single", "head_of_household") else 1650) for p in ppl if age(p) >= 65)
    sd = SD[fs] + add
    earn = sum(p["earned_income"]["annual_gross"] for p in ppl)
    taxable = max(0.0, earn - sd)
    mr = marginal(h["state"], fs, taxable)
    stx = mr * 0.5 * taxable
    w = rec["wealth"]
    cap = salt_cap(earn)
    salt = min(cap, 0.01 * w["home_value"] + stx)
    mi = 0.04 * w["mortgage_balance"]
    return ("itemized" if mi + salt > sd else "standard"), rnd(mi), rnd(salt), dict(sd=sd, earn=earn, mr=mr, cap=cap, item=mi + salt)


NEW_DED_SRC = "team rule vs 2026 standard deduction and 65+ additions (IRS figures, loop-verified 11 Nov 2026, TAX_DATA_STANDARD federal_facts FED-02)"
NEW_DED_NOTE = ("itemized estimate = 4% x mortgage + min(2026 SALT cap, 1% x home value + estimated state income tax). The cap is $40,400 less 30% of earned "
                "income above $505,000, not below $10,000 (loop, GOV records, TAX_DATA_STANDARD FED-06). Estimated state income tax = the state's marginal rate "
                "at (earned income - standard deduction), including surtax brackets, x 0.5 x (earned income - standard deduction); rates are the tax team's 2026 "
                "state brackets (TAX_DATA_STANDARD ST-01, not verified by us). Placeholder rule, re-derived on 12 Nov 2026 after the dollar conversion")
NEW_IC_NOTE = ("mortgage interest = 4% x balance; state and local taxes = min(2026 SALT cap, 1% x home value + estimated state income tax) (see /tax_inputs/deduction_method); "
               "the mortgage rate and property tax are unknown in this record, so these are placeholders; no charity or medical amounts")
FTXT = "%.4f" % F
CONV = ("converted on 12 Nov 2026 from the extract's 2025 dollars to 2026 dollars with CPI-U (not seasonally adjusted), %s / 2025 average = %s, rounded to $1K; "
        "see PERSONAS.md section 12" % (latest[:7], FTXT))


def patch(rec):
    log = {}
    w = rec["wealth"]
    for k in ("investable_wealth", "home_value", "mortgage_balance", "other_debts"):
        w[k] = 0.0 if w[k] == 0 else rnd(w[k] * F)
    w["home_equity"] = max(0.0, w["home_value"] - w["mortgage_balance"])
    h = rec["household"]
    for p in [h["primary"]] + ([h["spouse"]] if h.get("spouse") else []):
        e = p["earned_income"]
        e["annual_gross"] = 0.0 if e["annual_gross"] == 0 else rnd(e["annual_gross"] * F)
        ss = p["social_security"]
        if p["employment_status"] == "retired":
            ss["annual_benefit_at_claim_age"] = 0.0 if ss["annual_benefit_at_claim_age"] == 0 else rnd(ss["annual_benefit_at_claim_age"] * F)
        else:
            ss["annual_benefit_at_claim_age"] = rnd(min(0.35 * e["annual_gross"], 50000.0))
    inc = rec["retirement"]["income_need"]
    inc["annual_amount"] = rnd(inc["annual_amount"] * F)
    for n in rec["liquidity"]["needs"]:
        n["amount"] = rnd(0.08 * w["investable_wealth"])
    old_method = rec["tax_inputs"]["deduction_method"]
    method, mi, salt, det = decide(rec)
    ti = rec["tax_inputs"]
    ti["deduction_method"] = method
    if method == "itemized":
        ti["itemized_components"] = {"mortgage_interest": mi, "state_local_taxes_paid": salt, "charitable_gifts": 0.0,
                                     "medical_expenses": 0.0, "investment_interest": 0.0, "other": 0.0}
    else:
        ti["itemized_components"] = None
    ti["itemized_amount"] = None
    le = [h["primary"]["life_expectancy_age"]] + ([h["spouse"]["life_expectancy_age"]] if h.get("spouse") else [])
    rec["retirement"]["horizon_age"] = max(le)
    rec["schema_version"] = "0.5.0"
    # ---- provenance
    prov = rec["provenance"]
    for p in prov:
        f = p["field"]
        if f == "/tax_inputs/deduction_method":
            p["source"], p["note"] = NEW_DED_SRC, NEW_DED_NOTE
        elif f == "/tax_inputs/itemized_components":
            p["note"] = NEW_IC_NOTE
        elif f == "/wealth/investable_wealth":
            assert p["note"] == "2022 dollars, not inflated"
            p["source"] = "SCF 2022 FIN (the extract is in 2025 dollars), rounded to $1K"
            p["note"] = "survey figure " + CONV
        elif f == "/household/primary/earned_income/annual_gross":
            p["note"] = (p["note"] + "; " if p["note"] else "") + "survey figure " + CONV
        elif f == "/retirement/income_need" and p["source_type"] == "derived":
            p["note"] += "; the amount was scaled by the same CPI-U factor (%s) as the survey figures" % FTXT
        elif f == "/retirement/income_need" and p["source_type"] == "team_assumption":
            old = "All dollar amounts here are as read from the SCF 2022 (2022 dollars, not inflated) and are treated as today's dollars"
            assert old in p["note"]
            p["note"] = p["note"].replace(old, "All survey dollar amounts here were converted on 12 Nov 2026 from the extract's 2025 dollars to 2026 dollars (CPI-U factor %s) and are treated as today's dollars; amounts fixed by rule (the $50,000 Social Security cap, the overlays of P06, P15 and P17) were not scaled" % FTXT)
        elif f in ("/household/primary/social_security", "/household/spouse/social_security"):
            if p["source"].startswith("SCF 2022 SSRETINC") or p["note"].startswith("40% of the household"):
                p["note"] += "; the survey figure was converted to 2026 dollars (CPI-U factor %s)" % FTXT
            elif p["note"].startswith("35% of the person's earned income"):
                p["note"] += "; recomputed on 12 Nov 2026 from the converted earned income; the $50,000 cap is not scaled"
        elif f == "/liquidity/needs":
            p["note"] += "; recomputed on 12 Nov 2026 from the converted wealth"
    has_ic = [p for p in prov if p["field"] == "/tax_inputs/itemized_components"]
    if method == "itemized" and not has_ic:
        i = next(k for k, p in enumerate(prov) if p["field"] == "/tax_inputs/deduction_method")
        prov.insert(i + 1, {"field": "/tax_inputs/itemized_components", "source_type": "team_assumption", "confidence": "low",
                            "source": "team assumption", "note": NEW_IC_NOTE})
    if method == "standard" and has_ic:
        rec["provenance"] = [p for p in prov if p["field"] != "/tax_inputs/itemized_components"]
        prov = rec["provenance"]
    j = next(k for k, p in enumerate(prov) if p["field"] == "/retirement/withdrawal_rate")
    prov.insert(j + 1, {"field": "/retirement/horizon_age", "source_type": "synthetic", "confidence": "low", "source": "team assumption",
                        "note": "plan-until age = the later of the household's life-expectancy ages in this record (the NCHS-based default); in the real tool the client gives this age. No age from the PS example is used"})
    log.update(old_method=old_method, method=method, **det)
    return log


files = sorted(glob.glob(os.path.join(REC, "P[0-9][0-9].json")))
assert len(files) == 54
objs = {}
for f in files + [os.path.join(REC, "all_personas.json")]:
    raw = open(f, "rb").read()
    o = json.loads(raw.decode("utf-8"))
    assert dump(o) == raw, "round trip differs: " + f
    objs[f] = o

logs = {}
for f in files:
    rec = objs[f]
    logs[rec["persona_id"]] = patch(rec)

print("\npersona state  earn(2026$)  marg.rate  cap     std      item     old -> new")
flips = []
for pid, L in logs.items():
    st_ = objs[os.path.join(REC, pid + ".json")]["household"]["state"]
    flag = "" if L["old_method"] == L["method"] else "   <-- CHANGES"
    if flag:
        flips.append(pid)
    if L["old_method"] == "itemized" or L["method"] == "itemized" or flag:
        print("%-5s %-3s %11.0f  %.4f  %6.0f  %6.0f  %7.0f  %s -> %s%s" % (pid, st_, L["earn"], L["mr"], L["cap"], L["sd"], L["item"], L["old_method"], L["method"], flag))
print("method changes:", flips, "| itemizers now:", sum(1 for L in logs.values() if L["method"] == "itemized"))

# all_personas.json = the 54 patched records in order
allp = objs[os.path.join(REC, "all_personas.json")]
if isinstance(allp, list):
    new_all = [objs[f] for f in files]
else:
    allp["personas"] = [objs[f] for f in files]
    new_all = allp
objs[os.path.join(REC, "all_personas.json")] = new_all

if not APPLY:
    print("\nDRY RUN: nothing written")
    sys.exit(0)

for f, o in objs.items():
    open(f, "wb").write(dump(o))

# ---------------------------------------------------------------- proof against the backup
def leaves(o, path=""):
    if isinstance(o, dict):
        for k, v in o.items():
            yield from leaves(v, path + "/" + k)
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from leaves(v, path + "/" + str(i))
    else:
        yield path, o


ALLOWED = re.compile(r"^/(schema_version|retirement/horizon_age|retirement/income_need/annual_amount|tax_inputs/(deduction_method|itemized_components(/.*)?|itemized_amount)|"
                     r"wealth/(investable_wealth|home_value|home_equity|mortgage_balance|other_debts)|liquidity/needs/\d+/amount|"
                     r"household/(primary|spouse)/(earned_income/annual_gross|social_security/annual_benefit_at_claim_age))$")
n_changed = 0
for f in files:
    old = json.loads(open(os.path.join(BACKUP, os.path.basename(f)), "rb").read().decode("utf-8"))
    new = json.loads(open(f, "rb").read().decode("utf-8"))
    assert old["unknown_fields"] == new["unknown_fields"], f
    o = {k: v for k, v in leaves({k: v for k, v in old.items() if k != "provenance"})}
    n = {k: v for k, v in leaves({k: v for k, v in new.items() if k != "provenance"})}
    for k in set(o) | set(n):
        if o.get(k, "<absent>") != n.get(k, "<absent>"):
            assert ALLOWED.match(k), (f, k, o.get(k), n.get(k))
            n_changed += 1
    # provenance: only these fields may differ, and no field may disappear except itemized_components
    of = [p["field"] for p in old["provenance"]]
    nf = [p["field"] for p in new["provenance"]]
    gone = set(of) - set(nf)
    added = set(nf) - set(of)
    assert gone <= {"/tax_inputs/itemized_components"} and added <= {"/tax_inputs/itemized_components", "/retirement/horizon_age"}, (f, gone, added)
    CH = {"/tax_inputs/deduction_method", "/tax_inputs/itemized_components", "/wealth/investable_wealth", "/household/primary/earned_income/annual_gross",
          "/retirement/income_need", "/household/primary/social_security", "/household/spouse/social_security", "/liquidity/needs"}
    for po in old["provenance"]:
        pn = [q for q in new["provenance"] if q["field"] == po["field"] and q["source_type"] == po["source_type"]]
        if pn and pn[0] != po:
            assert po["field"] in CH, (f, po["field"])
print("proof OK: %d changed value leaves in 54 records; unknown_fields identical; provenance changes confined to the expected entries" % n_changed)

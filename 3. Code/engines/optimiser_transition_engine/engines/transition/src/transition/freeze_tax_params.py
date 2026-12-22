"""Freeze the tax parameters the transition engine uses into ONE shared file: reference/tax_params_2026.csv

Run (from transition_engine/):  python src/transition/freeze_tax_params.py <TAX_DATA_STANDARD/tables folder>

Why a frozen file: parameter names drift across years and two sources (loop = verified from documents, tax_team = not
verified) sit side by side in the big tables. The engine and the tax-engine owner must read the SAME numbers (decision D33).
Every row carries the fact_id(s) it came from, the source and whether it is a fallback year. Nothing is estimated.

Rows (kind):
  fed_bracket: filing_status, idx, lower, upper (blank = no top), rate           federal ordinary schedule
  fed_std_ded: filing_status, value
  fed_ltcg: filing_status, lower (=0% ceiling), upper (=15% ceiling)  rates 0 / 0.15 / 0.20   (taxable-income stack)
  fed_niit: filing_status, value = threshold; rate row has filing_status 'all'
  fed_ss: filing_status, lower = base amount, upper = adjusted base amount, value = max taxable share (statute, loop, undated)
  fed_const: name in param (rate or limit), value
  state_bracket: jurisdiction, filing_status, idx, lower, upper, rate              state ordinary schedule (surtax rows idx>=100)
  state_flat: jurisdiction, rate
  state_none: jurisdiction (no individual income tax in the data)
  state_missing: jurisdiction (no usable 2026 income-tax rows: the engine must FLAG, never assume zero)
"""
import csv, hashlib, os, re, sys, collections

FS = ["single", "mfj", "mfs", "hoh", "qss"]
OUT = os.path.join(os.path.dirname(__file__), "..", "..", "reference", "tax_params_2026.csv")
COLS = ["kind", "jurisdiction", "filing_status", "idx", "lower", "upper", "rate", "value", "param", "tax_year", "source", "is_fallback", "fact_ids", "note"]


def rd(path):
    return list(csv.DictReader(open(path, encoding="utf-8-sig", newline="")))


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def main(tables):
    fed = rd(os.path.join(tables, "federal_facts.csv"))
    st = rd(os.path.join(tables, "state_facts.csv"))
    rows = []

    def add(**kw):
        r = {c: "" for c in COLS}
        r.update(kw)
        rows.append(r)

    def pick(rs):
        """prefer loop (verified) over tax_team for the same fact; return the rows of the chosen source"""
        src = {r["source"] for r in rs}
        s = "loop" if "loop" in src else "tax_team"
        return s, [r for r in rs if r["source"] == s]

    # ---------------- federal ordinary brackets (tax_team 2026 only; the loop holds 2025 and older)
    for fs in FS:
        rates = {int(float(r["condition"].split()[-1])): r for r in fed if r["topic_id"] == "FED-01" and r["tax_year"] == "2026"
                 and r["param"] == "ordinary_brackets.rate" and r["filing_status"] == fs}
        ups = {int(float(r["condition"].split()[-1])): r for r in fed if r["topic_id"] == "FED-01" and r["tax_year"] == "2026"
               and r["param"] == "ordinary_brackets.up_to_taxable_income" and r["filing_status"] == fs}
        if not rates:
            continue
        lo = 0.0
        for i in sorted(rates):
            up = num(ups[i]["value_std"]) if i in ups else None
            add(kind="fed_bracket", filing_status=fs, idx=i, lower=lo, upper="" if up is None else up, rate=num(rates[i]["value_std"]),
                param="ordinary_brackets", tax_year=2026, source="tax_team", is_fallback=0,
                fact_ids="|".join(x["fact_id"] for x in (rates[i], ups.get(i)) if x), note="NOT independently verified (tax team file)")
            lo = up if up is not None else lo
    # ---------------- standard deduction
    for fs, name in [("single", "standard_deduction_single"), ("mfj", "standard_deduction_married_filing_jointly"), ("mfs", "standard_deduction_married_filing_separately"),
                     ("hoh", "standard_deduction_head_of_household"), ("qss", "standard_deduction")]:
        rs = [r for r in fed if r["topic_id"] == "FED-02" and r["tax_year"] == "2026" and r["filing_status"] == fs and r["param"] == name]
        if fs == "qss":
            rs = [r for r in rs if r["filing_status"] == "qss"]
        if rs:
            s, rs = pick(rs)
            add(kind="fed_std_ded", filing_status=fs, value=num(rs[0]["value_std"]), param=name, tax_year=2026, source=s, is_fallback=rs[0]["is_fallback"], fact_ids=rs[0]["fact_id"])
    # age-65 / blind additional deduction (loop)
    for r in fed:
        if r["topic_id"] == "FED-02" and r["tax_year"] == "2026" and r["source"] == "loop" and r["param"] in ("additional_standard_deduction_married_filing_jointly", "additional_standard_deduction_single"):
            add(kind="fed_const", filing_status=r["filing_status"], value=num(r["value_std"]), param=r["param"], tax_year=2026, source="loop", is_fallback=r["is_fallback"], fact_ids=r["fact_id"])
    # ---------------- long-term capital gains stack
    for fs in FS:
        z = [r for r in fed if r["topic_id"] == "FED-03" and r["tax_year"] == "2026" and r["filing_status"] == fs and r["param"] in ("ltcg_zero_rate_max_taxable_income", "ltcg_0pct_max_taxable_income")]
        f15 = [r for r in fed if r["topic_id"] == "FED-03" and r["tax_year"] == "2026" and r["filing_status"] == fs and r["param"] in ("ltcg_fifteen_rate_max_taxable_income", "ltcg_15pct_max_taxable_income")]
        if z and f15:
            s, z = pick(z)
            s2, f15 = pick(f15)
            add(kind="fed_ltcg", filing_status=fs, lower=num(z[0]["value_std"]), upper=num(f15[0]["value_std"]), param="ltcg_0_15_ceilings", tax_year=2026, source=s if s == s2 else "mixed",
                is_fallback=0, fact_ids=z[0]["fact_id"] + "|" + f15[0]["fact_id"], note="rates 0% / 15% / 20% above the second ceiling")
    for nm, v, fid in [("ltcg_rate_low", 0.0, ""), ("ltcg_rate_mid", 0.15, ""), ("ltcg_rate_high", 0.20, "")]:
        r = [x for x in fed if x["param"].startswith("long_term_capital_gain_qualified_dividend_rate_cg_rate_") and abs(num(x["value_std"]) - v) < 1e-9 and x["tax_year"] == "2026"]
        add(kind="fed_const", filing_status="all", value=v, param=nm, tax_year=2026, source="tax_team", is_fallback=0, fact_ids=r[0]["fact_id"] if r else "", note="")
    # ---------------- NIIT
    r = [x for x in fed if x["topic_id"] == "FED-04" and x["param"] == "niit_rate" and x["tax_year"] == "2026"]
    add(kind="fed_const", filing_status="all", value=num(r[0]["value_std"]), param="niit_rate", tax_year=2026, source="tax_team", is_fallback=0, fact_ids=r[0]["fact_id"])
    for fs in FS:
        r = [x for x in fed if x["topic_id"] == "FED-04" and x["param"] == "niit_threshold" and x["tax_year"] == "2026" and x["filing_status"] == fs]
        if r:
            add(kind="fed_niit", filing_status=fs, value=num(r[0]["value_std"]), param="niit_threshold", tax_year=2026, source="tax_team", is_fallback=0, fact_ids=r[0]["fact_id"])
    # ---------------- Social Security taxability (26 USC 86, loop, undated rows)
    cap = [x for x in fed if x["topic_id"] == "FED-07" and x["param"] == "taxable_share_max_pct"][0]
    for fs in FS:
        b = [x for x in fed if x["topic_id"] == "FED-07" and x["param"] == "base_amount" and x["filing_status"] == fs]
        a = [x for x in fed if x["topic_id"] == "FED-07" and x["param"] == "adjusted_base_amount" and x["filing_status"] == fs]
        if fs == "mfs":      # married filing separately: the 'lived with spouse' row (base 0) is the default, flagged in the note
            b = [x for x in b if num(x["value_std"]) == 0.0]
        if b and a:
            add(kind="fed_ss", filing_status=fs, lower=num(b[0]["value_std"]), upper=(0.0 if fs == "mfs" else num(a[0]["value_std"])), value=num(cap["value_std"]), param="ss_base_amounts",
                tax_year="undated", source="loop", is_fallback=0, fact_ids=b[0]["fact_id"] + "|" + a[0]["fact_id"] + "|" + cap["fact_id"],
                note="mfs assumes the spouses lived together" if fs == "mfs" else "")
    # ---------------- constants
    for fs in ("single", "mfj", "mfs", "hoh", "qss"):
        r = [x for x in fed if x["topic_id"] == "FED-03" and x["tax_year"] == "2026" and x["filing_status"] == fs and x["param"].startswith("capital_loss_limit")]
        if r:
            add(kind="fed_const", filing_status=fs, value=num(r[0]["value_std"]), param="capital_loss_ordinary_offset_limit", tax_year=2026, source="tax_team", is_fallback=0, fact_ids=r[0]["fact_id"])
    r = [x for x in fed if x["param"] == "early_distribution_rate_all" and x["source"] == "loop"]
    add(kind="fed_const", filing_status="all", value=num(r[0]["value_std"]), param="early_distribution_additional_tax", tax_year="undated", source="loop", is_fallback=0, fact_ids=r[0]["fact_id"], note="IRC 72(t)(1)")
    r = [x for x in fed if x["param"] == "early_distribution_rate_all" and x["source"] == "tax_team"]
    # ---------------- states (ST-01)
    states = sorted({r["jurisdiction"] for r in st if r["topic_id"] == "ST-01" and ":" not in r["jurisdiction"]})
    for j in states:
        rs = [r for r in st if r["topic_id"] == "ST-01" and r["jurisdiction"] == j and r["tax_year"] == "2026"]
        app = [r for r in rs if r["param"] == "individual_income_tax_applicable"]
        br = [r for r in rs if r["param"] in ("bracket_lower", "bracket_upper", "bracket_rate") and (r["condition"].startswith("ordinary_income"))]
        if br:
            groups = collections.defaultdict(dict)
            for r in br:
                m = re.search(r"bracket (\d+)", r["condition"])
                idx = int(m.group(1)) + (100 if "surtax" in r["condition"] else 0) if m else None
                if idx is None:
                    continue
                groups[(r["filing_status"], idx)][r["param"]] = r
            for (fs, idx), g in sorted(groups.items()):
                if "bracket_rate" not in g or "bracket_lower" not in g:
                    continue
                up = num(g["bracket_upper"]["value_std"]) if "bracket_upper" in g else None
                add(kind="state_bracket", jurisdiction=j, filing_status=fs, idx=idx, lower=num(g["bracket_lower"]["value_std"]), upper="" if up is None else up,
                    rate=num(g["bracket_rate"]["value_std"]), param="ordinary_income", tax_year=2026, source="tax_team", is_fallback=0,
                    fact_ids="|".join(x["fact_id"] for x in g.values()), note="NOT independently verified")
            continue
        fl = [r for r in st if r["topic_id"] == "ST-01" and r["jurisdiction"] == j and r["param"] == "flat_rate" and r["tax_year"] == "2026" and num(r["value_std"]) is not None]
        if not fl:
            fl = [r for r in rs if r["param"] in ("ordinary_income_max_rate", "ordinary_income_min_rate") and num(r["value_std"]) is not None]
        if fl:
            s, fl = pick(fl)
            add(kind="state_flat", jurisdiction=j, rate=num(fl[0]["value_std"]), param="flat_rate", tax_year=2026, source=s, is_fallback=0, fact_ids=fl[0]["fact_id"])
            continue
        # no usable rate: no-tax state or missing?
        none_flag = any((r["value_raw"] or "").strip().lower() in ("false", "no", "0") for r in app) or any("none" in (r["value_raw"] or "").lower() for r in rs if r["param"] == "tax_structure")
        add(kind="state_none" if none_flag else "state_missing", jurisdiction=j, param="no_rate_found", tax_year=2026, source="tax_team", is_fallback=0,
            fact_ids="|".join(r["fact_id"] for r in (app or rs)[:2]), note="no individual income tax recorded" if none_flag else "NO USABLE 2026 RATE: engine must flag, never assume 0")
    os.makedirs(os.path.dirname(os.path.abspath(OUT)), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLS)
        w.writeheader()
        w.writerows(rows)
    sha = hashlib.sha256(open(OUT, "rb").read()).hexdigest()
    print("rows:", len(rows), "| by kind:", dict(collections.Counter(r["kind"] for r in rows)))
    print("states:", len(states), "| flat:", sum(r["kind"] == "state_flat" for r in rows), "| none:", sum(r["kind"] == "state_none" for r in rows),
          "| missing:", [r["jurisdiction"] for r in rows if r["kind"] == "state_missing"])
    print("sha256", sha)


if __name__ == "__main__":
    main(sys.argv[1])

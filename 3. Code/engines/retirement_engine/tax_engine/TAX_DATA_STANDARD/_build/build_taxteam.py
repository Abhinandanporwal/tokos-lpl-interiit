"""Tax-team side of the build: their two canonical structured sources -> the same fact columns.
  tax_db_audited/parameters.csv                    (federal + state parameters; list/dict values are exploded)
  state taxes/data/ nine tables (brackets, allowances, investment, retirement, estate, local income, residency, property, profiles)
Skipped on purpose (kept as originals in the archive): sales_use_tax.csv and all sales/use/district-tax parameters (excluded topic),
and every other generation of their files (taxkb, interactive model, age-based, engines, handoff): see CONVERSION_LOG.csv.
The tax team's own verification label is carried unchanged. Nothing here is verified by the loop."""
import json, os, re, collections
from lib_std import *

D = os.path.join(TAXTEAM, "state taxes", "data")
EXC = re.compile(r"overtime|(?<![a-z])tips(?![a-z])|vehicle_loan|passenger_vehicle|casualty|gambl|lottery", re.I)
SALES = re.compile(r"(^|_)sales(_|$)|_tut_|sales/use|use_tax|sales_use|combined_rates_by_location|combined_area_codes|_mgrt_|_special__", re.I)
UNIT_EXC = re.compile(r"sales|gross receipts|at location", re.I)       # unit texts that mark excluded sales/use and gross-receipts rate tables
FED_MAP = [("FED-01", r"bracket|marginal"), ("FED-02", r"standard_deduction|aged|blind|senior|personal_exemption"), ("FED-03", r"ltcg|capital|collectibles|1250"),
           ("FED-05", r"\bamt|amt_"), ("FED-08", r"199a|qbi"), ("FED-10", r"eitc|credit|saver|student_loan|child|dependent_care|education"), ("EST-01a", r"estate|gift|gst"),
           ("HLT-01", r"irmaa|medicare|partb|part_b"), ("HLT-03", r"hsa|hdhp|archer|ltc"), ("RET-01", r"401|ira_|_ira|catch|deferral|simple|457|415|plesa|qlac|contribution_limit|compensation|roth|529"),
           ("FED-11", r"payroll|self_employ|wage_base|ss_taxable|additional_medicare"), ("LAW-03", r"ss_|cola|social"), ("RET-02", r"rmd|uniform_lifetime|qcd"),
           ("FED-06", r"salt|itemized|charitable"), ("FED-04", r"niit")]
ST_MAP = [("LOC-01", r"school_district_income|local_income|city_income|county_income"), ("ST-01", r"bracket|surtax|flat_rate|income_tax_rate"), ("ST-02", r"standard_deduction|exemption|allowance|credit"), ("ST-05", r"retire|pension"),
          ("ST-08", r"^prop_|property|homestead"), ("ST-07", r"estate|inherit"), ("LOC-01", r"local|city|county|muni")]


def topic_for(param, domain):
    for tid, pat in (FED_MAP if domain == "federal" else ST_MAP):
        if re.search(pat, param, re.I):
            return tid, "mapped_by_keyword"
    return ("FED-UNMAPPED" if domain == "federal" else "ST-UNMAPPED"), "unmapped"


def parse_year(s):
    m = re.match(r"\s*(\d{4})", str(s or ""))
    return (int(m.group(1)), str(s).strip()[4:].strip(" ()")) if m else (None, "")


class Builder:
    def __init__(self):
        self.facts, self.log, self.drops, self.fed27, self.evidence = [], [], [], [], []
        self.topics = {t["topic_id"]: t for t in read_csv_rows(os.path.join(TAXLOOP, "taxonomy", "topics.csv"))}

    def add(self, table, rowkey, jur, topic, tmap, param, fs, cond, year, rtype, vraw, uraw, ev, verif, eff_from="", eff_to="", notes="", orig=""):
        if vraw is None or str(vraw).strip() == "":
            return
        v = lead_num(vraw) if uraw and uraw.lower() not in ("text", "bool", "date") else None
        vs, us, flag = unit_std(vraw, uraw, v)
        if uraw == "bool":
            us = "bool"
        domain = "federal" if jur == "FED" else "state" if jur in STATES else "local" if ":" in jur else "other"
        row = {"fact_id": f"T-{table}-{rowkey}-{param}"[:200], "source": "tax_team", "domain": domain, "jurisdiction": jur, "topic_id": topic,
               "topic_group": self.topics.get(topic, {}).get("domain", ""), "topic_mapping": tmap, "param": param, "filing_status": norm_fs(fs), "condition": cond,
               "tax_year": year if year is not None else "undated", "record_type": rtype, "value_raw": str(vraw).strip(), "value_num": "" if v is None else v,
               "unit_raw": uraw, "value_std": "" if vs is None else vs, "unit_std": us, "unit_flag": flag, "effective_from": eff_from, "effective_to": eff_to,
               "verification": verif, "evidence_id": ev, "n_source_records": 1, "cell_newest_year": "", "older_than_cell_newest": 0, "older_than_topic_newest": 0,
               "is_fallback": 0, "source_value_original": orig, "notes": (notes or "")[:300], "_year": year, "_table": table}
        if year is not None and year > TARGET_YEAR:
            if jur == "FED":
                self.fed27.append(row)
            else:
                self.drops.append((table, rowkey, "state_or_local_future_year", f"{jur} {year} {param}"))
            return
        self.facts.append(row)

    # ------------------------------------------------------------------ parameters.csv
    def parameters(self):
        rows = read_csv_rows(os.path.join(TAXTEAM, "tax_db_audited", "parameters.csv"))
        c = collections.Counter()
        for i, r in enumerate(rows, 1):
            pk = r["param_key"]
            if SALES.search(pk) or UNIT_EXC.search(r["unit"] or ""):
                self.drops.append(("parameters", i, "sales_use_tax_excluded", pk)); c["drop_sales"] += 1; continue
            if EXC.search(pk):
                self.drops.append(("parameters", i, "excluded_topic", pk)); c["drop_excluded"] += 1; continue
            v = (r["value"] or "").strip()
            if v == "":
                self.drops.append(("parameters", i, "empty_value", pk)); c["drop_empty"] += 1; continue
            year, ed = parse_year(r["tax_year"])
            jur = r["state"].strip() or "FED"
            domain = "federal" if jur == "FED" else "state"
            topic, tmap = topic_for(pk, domain)
            fs = r["filing_status"]
            notes = ((("edition: " + ed + "; ") if ed else "") + (r["notes"] or "") + (("; indexed=" + r["indexed"]) if r["indexed"] else ""))
            ev, verif = r["source_id"], r["value_status"]
            if (r["unit"] or "").startswith("PENDING") or verif == "PENDING":
                self.drops.append(("parameters", i, "pending_not_published", pk)); c["drop_pending"] += 1; continue
            if v.startswith("[[") or v.startswith("{") or (v.startswith("[") and v.endswith("]")):
                try:
                    obj = json.loads(v)
                except ValueError:
                    self.drops.append(("parameters", i, "unparsable_structured_value", pk)); c["drop_unparsable"] += 1; continue
                self.explode(i, jur, topic, tmap, pk, fs, year, obj, ev, verif, notes, v, r["unit"] or "")
                c["exploded"] += 1
                continue
            rtype = "parameter" if lead_num(v) is not None and not re.search(r"[A-Za-z]{4,}", v) else ("rule_text" if len(v) > 60 else "category")
            uraw = r["unit"] if rtype == "parameter" else "text"
            self.add("parameters", i, jur, topic, tmap, pk, fs, "", year, rtype, v, uraw, ev, verif, notes=notes, orig=v if rtype != "parameter" else "")
            c["converted"] += 1
        return dict(rows_in=len(rows), **c)

    def explode(self, i, jur, topic, tmap, pk, fs, year, obj, ev, verif, notes, orig, unit=""):
        m = re.match(r"list\[\((.*?)\)\]?", unit)
        names = [x.strip() for x in m.group(1).split(",")] if m else []

        def brackets(cond, lst, f):
            for n, row in enumerate(lst, 1):
                for j, val in enumerate(row):
                    if val is None:
                        continue
                    nm = names[j] if j < len(names) else f"col{j + 1}"
                    low = nm.lower()
                    u = "rate" if "rate" in low else "usd" if re.search(r"upper|lower|monthly|add|magi|income|amount|threshold", low) else "other"
                    self.add("parameters", f"{i}.{cond}.{n}.{j}", jur, topic, tmap, f"{pk}.{nm}", f, f"{cond}; row {n}".strip("; "), year, "table_row", str(val), u, ev, verif, notes=notes, orig=orig)
        if isinstance(obj, list):
            if obj and isinstance(obj[0], list):
                brackets("", obj, fs)
            else:
                for n, x in enumerate(obj, 1):
                    self.add("parameters", f"{i}.{n}", jur, topic, tmap, pk, fs, f"item {n}", year, "parameter", str(x), "other", ev, verif, notes=notes, orig=orig)
        elif isinstance(obj, dict):
            for k, val in obj.items():
                if isinstance(val, list) and val and isinstance(val[0], list):
                    brackets(k, val, fs)
                else:
                    self.add("parameters", f"{i}.{k}", jur, topic, tmap, pk, fs, f"key {k}", year, "table_row", str(val), "ratio" if "lifetime" in pk else "other", ev, verif, notes=notes, orig=orig)

    # ------------------------------------------------------------------ state tables
    def state_tables(self):
        out = {}

        def rows_of(name):
            return read_csv_rows(os.path.join(D, name + ".csv"))

        def ymeta(r):
            y, _ = parse_year(r.get("tax_year"))
            return y, r.get("effective_from", ""), r.get("effective_to", ""), r.get("verification_status", ""), r.get("source_id", "")

        R = rows_of("state_tax_brackets"); out["state_tax_brackets"] = len(R)
        for r in R:
            y, ef, et, vf, sid = ymeta(r)
            cond = f"{r['tax_category']}; bracket {r['bracket_order']}"
            k = r["bracket_id"]
            for p, col, u in (("bracket_lower", "lower_threshold_amount", "usd"), ("bracket_upper", "upper_threshold_amount", "usd"), ("bracket_rate", "marginal_rate", "rate")):
                self.add("brackets", k, r["state_code"], "ST-01", "mapped_by_table", p, r["filing_status"], cond, y, "table_row", r[col], u, sid, vf, ef, et, r["notes"][:200])
        R = rows_of("state_tax_allowances"); out["state_tax_allowances"] = len(R)
        for r in R:
            y, ef, et, vf, sid = ymeta(r)
            self.add("allowances", r["allowance_id"], r["state_code"], "ST-02", "mapped_by_table", r["allowance_type"], r["filing_status"],
                     "eligibility=" + r["eligibility_status"], y, "parameter", r["amount"], "usd", sid, vf, ef, et, r["notes"][:200])
        for name, topic_default in (("investment_tax_rules", "ST-03"), ("retirement_tax_rules", "ST-05")):
            R = rows_of(name); out[name] = len(R)
            for r in R:
                y, ef, et, vf, sid = ymeta(r)
                topic = topic_default
                it = (r["income_type"] + " " + r["account_type"]).lower()
                if name == "investment_tax_rules" and re.search(r"municipal|treasury|us_obligation|government", it):
                    topic = "ST-04"
                if name == "retirement_tax_rules" and "social_security" in it:
                    topic = "ST-06"
                cond = f"{r['income_type']}; {r['account_type']}"
                k = r["rule_id"]
                self.add(name, k, r["state_code"], topic, "mapped_by_table", "treatment", "all", cond, y, "category", r["treatment"], "text", sid, vf, ef, et, r["conditions"][:200])
                for p, col, u in (("taxable_fraction", "taxable_fraction", "rate"), ("exclusion_amount", "exclusion_amount", "usd"), ("minimum_age", "minimum_age", "years")):
                    self.add(name, k, r["state_code"], topic, "mapped_by_table", p, "all", cond, y, "parameter", r[col], u, sid, vf, ef, et, r["conditions"][:200])
        R = rows_of("estate_inheritance_tax"); out["estate_inheritance_tax"] = len(R)
        for r in R:
            y, ef, et, vf, sid = ymeta(r)
            cond = f"{r['tax_category']}; beneficiary {r['beneficiary_class']}"
            k = r["rule_id"]
            self.add("estate", k, r["state_code"], "ST-07", "mapped_by_table", "tax_applicable", "all", cond, y, "category", r["tax_applicable"], "bool", sid, vf, ef, et, r["notes"][:200])
            for p, col, u in (("exemption_amount", "exemption_amount", "usd"), ("minimum_rate", "minimum_rate", "rate"), ("maximum_rate", "maximum_rate", "rate")):
                self.add("estate", k, r["state_code"], "ST-07", "mapped_by_table", p, "all", cond, y, "parameter", r[col], u, sid, vf, ef, et, r["notes"][:200])
        R = rows_of("local_income_taxes"); out["local_income_taxes"] = len(R)
        for r in R:
            y, ef, et, vf, sid = ymeta(r)
            jur = f"{r['state_code']}:{r['locality_name']}"
            cond = f"{r['tax_name']}; {r['taxable_income_category']}; from {ef}"
            k = r["local_tax_id"]
            for p, col, u in (("resident_rate", "resident_rate", "rate"), ("nonresident_rate", "nonresident_rate", "rate"), ("bracket_lower", "lower_threshold_amount", "usd"), ("bracket_upper", "upper_threshold_amount", "usd")):
                self.add("local_income", k, jur, "LOC-01", "mapped_by_table", p, r["filing_status"], cond, y, "table_row", r[col], u, sid, vf, ef, et, r["notes"][:200])
        R = rows_of("residency_rules"); out["residency_rules"] = len(R)
        for r in R:
            y, ef, et, vf, sid = ymeta(r)
            cond = f"{r['rule_category']}; {r['income_type']}; other_state={r['other_state_code']}"
            k = r["rule_id"]
            self.add("residency", k, r["state_code"], "ST-09", "mapped_by_table", "rule_summary", "all", cond, y, "rule_text", r["rule_summary"], "text", sid, vf, ef, et, r["notes"][:200])
            self.add("residency", k, r["state_code"], "ST-09", "mapped_by_table", "days_threshold", "all", cond, y, "parameter", r["days_threshold"], "days", sid, vf, ef, et, "")
        R = rows_of("property_tax"); out["property_tax"] = len(R)
        for r in R:
            y, ef, et, vf, sid = ymeta(r)
            jur = r["state_code"] + (":" + r["locality_id"] if r["locality_id"] else "")
            cond = f"{r['jurisdiction_level']}; {r['property_category']}; {r['rule_category']}"
            k = r["rule_id"]
            for p, col, u in (("statutory_rate", "statutory_rate", "rate"), ("exemption_amount", "exemption_amount", "usd"), ("assessment_cap_rate", "assessment_cap_rate", "rate"), ("minimum_age", "minimum_age", "years")):
                self.add("property", k, jur, "ST-08", "mapped_by_table", p, "all", cond, y, "parameter", r[col], u, sid, vf, ef, et, r["conditions"][:200])
        R = rows_of("state_tax_profiles"); out["state_tax_profiles"] = len(R)
        prof = [("individual_income_tax_applicable", "ST-01", "bool"), ("tax_structure", "ST-01", "text"), ("ordinary_income_min_rate", "ST-01", "rate"), ("ordinary_income_max_rate", "ST-01", "rate"),
                ("long_term_capital_gains_treatment", "ST-03", "text"), ("short_term_capital_gains_treatment", "ST-03", "text"), ("dividend_treatment", "ST-03", "text"),
                ("retirement_income_treatment", "ST-05", "text"), ("social_security_treatment", "ST-06", "text"), ("roth_conversion_treatment", "ST-05", "text"),
                ("estate_tax_applicable", "ST-07", "bool"), ("inheritance_tax_applicable", "ST-07", "bool")]
        for r in R:
            y, ef, et, vf, sid = ymeta(r)
            for p, t, u in prof:
                self.add("profiles", r["profile_id"], r["state_code"], t, "mapped_by_table", p, "all", "", y, "category" if u != "rate" else "parameter", r[p], u, sid, vf, ef, et, "")
        return out


def select_latest(facts):
    """same rule as the loop side: newest year per (jurisdiction, topic, param, filing_status); undated rows kept; flags added."""
    newest_cell, newest_topic = {}, {}
    for f in facts:
        if f["_year"] is not None:
            kc, kt = (f["jurisdiction"], f["topic_id"], f["param"]), (f["jurisdiction"], f["topic_id"])
            newest_cell[kc] = max(newest_cell.get(kc, 0), f["_year"])
            newest_topic[kt] = max(newest_topic.get(kt, 0), f["_year"])
    by2 = collections.defaultdict(list)
    for f in facts:
        by2[(f["jurisdiction"], f["topic_id"], f["param"], f["filing_status"])].append(f)
    sel, n_old = [], 0
    for rows in by2.values():
        ymax = max((f["_year"] for f in rows if f["_year"] is not None), default=None)
        for f in rows:
            if f["_year"] is None or f["_year"] == ymax:
                sel.append(f)
            else:
                n_old += 1
    seen, uniq = {}, []
    for f in sorted(sel, key=lambda f: f["fact_id"]):
        k = (f["jurisdiction"], f["topic_id"], f["param"], f["filing_status"], f["condition"], f["_year"], f["value_raw"])
        if k in seen:
            seen[k]["n_source_records"] += 1
            continue
        seen[k] = f
        uniq.append(f)
    for f in uniq:
        y = f["_year"]
        kc, kt = (f["jurisdiction"], f["topic_id"], f["param"]), (f["jurisdiction"], f["topic_id"])
        f["cell_newest_year"] = newest_cell.get(kc, "")
        f["older_than_cell_newest"] = int(y is not None and y < newest_cell.get(kc, 0))
        f["older_than_topic_newest"] = int(y is not None and y < newest_topic.get(kt, 0))
        f["is_fallback"] = int(y is not None and y < TARGET_YEAR)
    return uniq, n_old, len(sel) - len(uniq)


def build_taxteam():
    b = Builder()
    stats = collections.OrderedDict()
    stats["parameters.csv"] = b.parameters()
    stats["state_tables"] = b.state_tables()
    all_facts = list(b.facts)
    sel, n_old, n_dup = select_latest(all_facts)
    stats["taxteam_facts_converted"] = len(all_facts)
    stats["taxteam_facts_selected"] = len(sel)
    stats["taxteam_older_year_not_selected"] = n_old
    stats["taxteam_duplicates_merged"] = n_dup
    stats["taxteam_fed2027"] = len(b.fed27)
    # evidence (sources)
    ev = []
    S = read_csv_rows(os.path.join(TAXTEAM, "tax_db_audited", "sources.csv"))
    for r in S:
        ev.append({"source_set": "tax_db_audited/sources.csv", "source_id": r["source_id"], "title": r["title"], "url": r["url"], "publisher": r["publisher"],
                   "authority_level": r["authority_level"], "as_of": r["text_as_of"], "retrieved_or_verified": r["retrieved_date"], "verification_status": "", "content_sha256": "", "summary": ""})
    S2 = read_csv_rows(os.path.join(D, "tax_sources.csv"))
    for r in S2:
        ev.append({"source_set": "state taxes/data/tax_sources.csv", "source_id": r["source_id"], "title": r["source_name"], "url": r["source_url"], "publisher": r["publishing_authority"],
                   "authority_level": r["source_type"], "as_of": r["publication_date"], "retrieved_or_verified": r["last_verified_date"], "verification_status": r["verification_status"],
                   "content_sha256": r["content_sha256"], "summary": r["evidence_summary"][:300]})
    return dict(facts=sel, fed2027=b.fed27, evidence=ev, drops=b.drops, stats=stats, all_converted=all_facts)


if __name__ == "__main__":
    o = build_taxteam()
    print(json.dumps(o["stats"], indent=1))
    print("drops:", collections.Counter(d[2] for d in o["drops"]))
    print("topic_mapping:", collections.Counter(f["topic_mapping"] for f in o["facts"]))
    print("topics:", collections.Counter(f["topic_id"] for f in o["facts"]).most_common(14))
    print("unit_std:", collections.Counter(f["unit_std"] for f in o["facts"]).most_common(10))
    print("unit_flag:", collections.Counter(f["unit_flag"] for f in o["facts"]).most_common(5))
    print("years:", collections.Counter(str(f["tax_year"]) for f in o["facts"]).most_common(6))
    print("domains:", collections.Counter(f["domain"] for f in o["facts"]))
    print("verification:", collections.Counter(f["verification"] for f in o["facts"]).most_common(8))

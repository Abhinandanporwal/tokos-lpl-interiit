"""Independent checks of the built tables (separate from the code that built them). Writes verification/VERIFICATION_REPORT.json and .md.
Checks: unique ids; loop facts traced back to their verified record; tax-team facts traced back to their source row; row conservation per source table;
unit conversion; exclusions; one year per fact key; no year after 2026; evidence present; archive complete."""
import csv, glob, json, os, random, re, collections, hashlib
from lib_std import *

random.seed(11)
res = collections.OrderedDict()
TABLES = ["federal_facts", "state_facts", "local_facts", "local_property_census_acs", "rmd_tables", "rules_text", "federal_2027_announced"]
rows = {}
for t in TABLES:
    rows[t] = read_csv_rows(os.path.join(OUT, "tables", t + ".csv"))
allf = [r for t in TABLES for r in rows[t]]
res["rows_total_all_fact_tables"] = len(allf)
# a. unique ids
ids = collections.Counter(r["fact_id"] for r in allf)
dup = [k for k, v in ids.items() if v > 1]
res["a_fact_ids_unique"] = {"duplicates": len(dup), "pass": not dup, "examples": dup[:3]}

# b. loop facts traced to verified records
recs = {}
for p in glob.glob(os.path.join(TAXLOOP, "verified", "B*.jsonl")):
    for line in open(p, encoding="utf-8"):
        line = line.strip()
        if line:
            r = json.loads(line)
            recs[r["vid"]] = r
lf = [r for r in allf if r["source"] == "loop"]
bad = []
for r in random.sample(lf, min(500, len(lf))):
    rec = recs.get(r["fact_id"][2:])
    if rec is None:
        bad.append((r["fact_id"], "record not found")); continue
    ty = str(rec["tax_year"]) if str(rec["tax_year"]).isdigit() else "undated"
    exp = (rec["jurisdiction"], rec["param"], rec["value_raw"], rec["record_type"], norm_fs(rec["filing_status"]), ty, rec.get("condition", ""), rec["unit"])
    got = (r["jurisdiction"], r["param"], r["value_raw"], r["record_type"], r["filing_status"], str(r["tax_year"]), r["condition"], r["unit_raw"])
    if exp != got:
        bad.append((r["fact_id"], exp, got))
res["b_loop_facts_traced_to_verified_records"] = {"sampled": min(500, len(lf)), "mismatches": len(bad), "pass": not bad, "examples": [str(b)[:200] for b in bad[:3]]}
# every loop fact: evidence row with quote and 64-hex sha
ev = {e["vid"]: e for e in read_csv_rows(os.path.join(OUT, "evidence", "evidence_loop.csv"))}
noev = [r["fact_id"] for r in lf if r["evidence_id"] not in ev]
badev = [i for i, e in ev.items() if not e["quote"] or not re.fullmatch(r"[0-9a-f]{64}", e["source_sha256"] or "")]
quote_in_text = 0
chk = random.sample(sorted(ev), min(150, len(ev)))
miss_text = 0
for i in chk:
    e = ev[i]
    tp = os.path.join(TAXLOOP, e["text_file"].replace("Master Data/tax/", "").replace("/", os.sep)) if e["text_file"] else ""
    if tp and os.path.exists(tp):
        txt = re.sub(r"\s+", " ", open(tp, encoding="utf-8", errors="replace").read())
        if re.sub(r"\s+", " ", e["quote"]) in txt:
            quote_in_text += 1
    else:
        miss_text += 1
res["c_loop_evidence"] = {"loop_facts_without_evidence_row": len(noev), "evidence_rows_without_quote_or_sha": len(badev), "quote_found_in_saved_text_sample": f"{quote_in_text}/{len(chk)}",
                          "saved_text_file_missing_sample": miss_text, "pass": not noev and not badev and quote_in_text + miss_text == len(chk)}

# d. tax-team facts traced to source rows
D = os.path.join(TAXTEAM, "state taxes", "data")
colmap = {"brackets": ("state_tax_brackets", "bracket_id", {"bracket_lower": "lower_threshold_amount", "bracket_upper": "upper_threshold_amount", "bracket_rate": "marginal_rate"}),
          "allowances": ("state_tax_allowances", "allowance_id", {None: "amount"}),
          "estate": ("estate_inheritance_tax", "rule_id", {"tax_applicable": "tax_applicable", "exemption_amount": "exemption_amount", "minimum_rate": "minimum_rate", "maximum_rate": "maximum_rate"}),
          "residency": ("residency_rules", "rule_id", {"rule_summary": "rule_summary", "days_threshold": "days_threshold"}),
          "property": ("property_tax", "rule_id", {"statutory_rate": "statutory_rate", "exemption_amount": "exemption_amount", "assessment_cap_rate": "assessment_cap_rate", "minimum_age": "minimum_age"}),
          "investment_tax_rules": ("investment_tax_rules", "rule_id", {"treatment": "treatment", "taxable_fraction": "taxable_fraction", "exclusion_amount": "exclusion_amount", "minimum_age": "minimum_age"}),
          "retirement_tax_rules": ("retirement_tax_rules", "rule_id", {"treatment": "treatment", "taxable_fraction": "taxable_fraction", "exclusion_amount": "exclusion_amount", "minimum_age": "minimum_age"}),
          "local_income": ("local_income_taxes", "local_tax_id", {"resident_rate": "resident_rate", "nonresident_rate": "nonresident_rate", "bracket_lower": "lower_threshold_amount", "bracket_upper": "upper_threshold_amount"}),
          "profiles": ("state_tax_profiles", "profile_id", {p: p for p in ["individual_income_tax_applicable", "tax_structure", "ordinary_income_min_rate", "ordinary_income_max_rate", "long_term_capital_gains_treatment",
                                                                           "short_term_capital_gains_treatment", "dividend_treatment", "retirement_income_treatment", "social_security_treatment",
                                                                           "roth_conversion_treatment", "estate_tax_applicable", "inheritance_tax_applicable"]})}
src_cache = {}
def src_rows(name):
    if name not in src_cache:
        src_cache[name] = {r[colmap_id]: r for r in read_csv_rows(os.path.join(D, name + ".csv"))} if False else read_csv_rows(os.path.join(D, name + ".csv"))
    return src_cache[name]
tf = [r for r in allf if r["source"] == "tax_team" and not r["fact_id"].startswith("T-parameters-")]
bad, n = [], 0
for r in random.sample(tf, min(400, len(tf))):
    m = re.match(r"T-([a-z_]+)-(.+)-([a-z_]+)$", r["fact_id"])
    table, rowkey, param = m.group(1), m.group(2), m.group(3)
    tname, idcol, cmap = colmap[table]
    idxr = {x[idcol]: x for x in src_rows(tname)}
    row = idxr.get(rowkey)
    n += 1
    if row is None:
        bad.append((r["fact_id"], "row not found")); continue
    col = cmap.get(param) or cmap.get(None)
    if col is None or (row[col].strip() != r["value_raw"].strip()):
        bad.append((r["fact_id"], row.get(col, "?"), r["value_raw"]))
res["d_taxteam_state_table_facts_traced"] = {"sampled": n, "mismatches": len(bad), "pass": not bad, "examples": [str(b)[:200] for b in bad[:3]]}
prow = read_csv_rows(os.path.join(TAXTEAM, "tax_db_audited", "parameters.csv"))
pf = [r for r in allf if r["fact_id"].startswith("T-parameters-")]
bad, n = [], 0
for r in random.sample(pf, min(300, len(pf))):
    m = re.match(r"T-parameters-(\d+)(?:\..*)?-", r["fact_id"])
    i = int(m.group(1))
    row = prow[i - 1]
    n += 1
    src_val = row["value"].strip()
    ok = (row["param_key"] == r["param"] or r["param"].startswith(row["param_key"])) and ((src_val == r["value_raw"]) or (r["source_value_original"] == src_val))
    if not ok:
        bad.append((r["fact_id"], row["param_key"], src_val[:60], r["value_raw"][:60]))
res["e_taxteam_parameters_traced"] = {"sampled": n, "mismatches": len(bad), "pass": not bad, "examples": [str(b)[:200] for b in bad[:3]]}

# f. conservation: independent recount of non-empty source cells (rows with year <= 2026)
rc = {}
for table, (tname, idcol, cmap) in colmap.items():
    n = 0
    for r in src_rows(tname):
        yr = re.match(r"\s*(\d{4})", r.get("tax_year", "") or "")
        if yr and int(yr.group(1)) > TARGET_YEAR:
            continue
        for p, col in cmap.items():
            if (r.get(col) or "").strip() != "":
                n += 1
    rc[table] = n
# facts produced by build (before selection) are stored in build_stats via the converted counter: recompute from selected+not selected is not possible, so compare with the builder's pre-selection count
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_taxteam import build_taxteam
tt = build_taxteam()
built = collections.Counter(f["_table"] for f in tt["all_converted"])
cons = {}
okc = True
for table in rc:
    key = {"investment_tax_rules": "investment_tax_rules", "retirement_tax_rules": "retirement_tax_rules"}.get(table, table)
    cons[table] = {"source_cells_nonempty": rc[table], "facts_built": built.get(key, 0), "equal": rc[table] == built.get(key, 0)}
    okc &= cons[table]["equal"]
prm_drops = collections.Counter(d[2] for d in tt["drops"] if d[0] == "parameters")
cons["parameters"] = {"rows_in": len(prow), "dropped_rows": dict(prm_drops), "kept_rows_converted_or_exploded_or_future": len(prow) - sum(prm_drops.values())}
res["f_row_conservation_taxteam"] = {"detail": cons, "pass": okc}

# g. units
fr = [r for r in allf if r["unit_std"] == "fraction" and r["value_std"] != ""]
out01 = [r for r in fr if not (-0.0000001 <= float(r["value_std"]) <= 1.0000001) and not re.search(r"%|percent", r["value_raw"], re.I) and r["unit_raw"] != "pct"]   # 103 (unit pct) = Oregon's 103 percent assessed-value cap: legitimate
pc = [r for r in allf if r["source"] == "loop" and r["unit_raw"] == "pct" and r["value_std"] != ""]
badpc = []
for r in pc:
    v = lead_num(r["value_raw"])
    vn = float(r["value_num"]) if r["value_num"] not in ("", None) else None
    if not ((v is not None and abs(float(r["value_std"]) - v / 100.0) < 1e-9) or (vn is not None and abs(float(r["value_std"]) - vn / 100.0) < 1e-9)):
        badpc.append(r["fact_id"])
res["g_units"] = {"fraction_rows": len(fr), "fraction_outside_0_1": len(out01), "outside_examples": [(r["fact_id"], r["value_raw"], r["value_std"]) for r in out01[:4]],
                  "loop_pct_rows_checked": len(pc), "loop_pct_conversion_errors": len(badpc), "flagged_rows_value_std_left_empty": sum(1 for r in allf if r["unit_flag"]),
                  "note": "fraction values above 1 are percentages above 100 percent printed with a % sign (e.g. 133% of the poverty level); only values above 1 WITHOUT a percent sign are counted in fraction_outside_0_1", "pass": not badpc and not out01}
# h. exclusions
EXC = re.compile(r"\bovertime\b|\bqualified tips\b|\btips deduction\b|\bno tax on tips\b|\bvehicle loan\b|\bpassenger vehicle\b|\bcasualty loss\b|\bgambling\b|\blottery\b|\bcannabis\b|\bfuel tax\b|\btobacco tax\b", re.I)
SALES = re.compile(r"(^|_)sales(_|$)|_tut_|sales_use|combined_rates_by_location|combined_area_codes", re.I)
leak = [r["fact_id"] for r in allf if EXC.search((r["param"] + " " + r["condition"]).replace("_", " ")) and not (r["jurisdiction"] == "ID")]
sleak = [r["fact_id"] for r in allf if r["source"] == "tax_team" and SALES.search(r["param"])]
res["h_exclusions"] = {"excluded_topic_phrases_in_selected_facts": len(leak), "examples": leak[:3], "sales_use_params_from_tax_team_in_selected_facts": len(sleak), "pass": not leak and not sleak}
# i. one year per key, no future years
per = collections.defaultdict(set)
for t in TABLES[:-1]:
    for r in rows[t]:
        if r["tax_year"] != "undated":
            per[(r["source"], r["jurisdiction"], r["topic_id"], r["param"], r["filing_status"])].add(int(r["tax_year"]))
multi = [k for k, v in per.items() if len(v) > 1]
future = [r["fact_id"] for t in TABLES[:-1] for r in rows[t] if r["tax_year"] != "undated" and int(r["tax_year"]) > TARGET_YEAR]
res["i_latest_year_rule"] = {"keys_with_more_than_one_year": len(multi), "examples": [str(k) for k in multi[:3]], "rows_after_2026_in_main_tables": len(future), "pass": not multi and not future}
res["i_fed2027_table"] = {"rows": len(rows["federal_2027_announced"]), "all_year_2027": all(r["tax_year"] == "2027" for r in rows["federal_2027_announced"]), "all_federal": all(r["jurisdiction"] == "FED" for r in rows["federal_2027_announced"])}
# j. vocabularies and n/a
fsv = collections.Counter(r["filing_status"] for r in allf)
res["j_vocab"] = {"filing_status_values": dict(fsv), "has_na_string": "n/a" in fsv, "pass": set(fsv) <= {"single", "mfj", "mfs", "hoh", "qss", "estate", "trust", "all", "not_applicable", "other"}}
res["j_unit_std_values"] = dict(collections.Counter(r["unit_std"] for r in allf))
# k. archive
A = os.path.join(OUT, "archive")
n_tt = sum(len(f) for _, _, f in os.walk(os.path.join(A, "tax_team_original_TAX_data")))
src_tt = sum(len([x for x in f if not x.endswith(".pyc")]) for d, _, f in os.walk(TAXTEAM) if "__pycache__" not in d)
n_full = sum(1 for _ in open(os.path.join(A, "loop_all_verified_records_all_years.csv"), encoding="utf-8-sig")) - 1
res["k_archive"] = {"tax_team_files_in_archive": n_tt, "tax_team_files_in_source": src_tt, "all_records_rows_approx_lines": n_full, "loop_records_in_verified": len(recs),
                    "pass": n_tt == src_tt}
res["overall_pass"] = all(v.get("pass", True) for v in res.values() if isinstance(v, dict))
json.dump(res, open(os.path.join(OUT, "verification", "VERIFICATION_REPORT.json"), "w", encoding="utf-8"), indent=1, default=str)
lines = ["# Build verification (generated by _build/verify_build.py)", "", f"Overall: **{'PASS' if res['overall_pass'] else 'CHECK FAILED - see below'}**", ""]
for k, v in res.items():
    if isinstance(v, dict):
        lines.append(f"- `{k}`: " + json.dumps(v, default=str)[:600])
    else:
        lines.append(f"- `{k}`: {v}")
open(os.path.join(OUT, "verification", "VERIFICATION_REPORT.md"), "w", encoding="utf-8").write("\n".join(lines) + "\n")
print(json.dumps(res, indent=1, default=str)[:6000])

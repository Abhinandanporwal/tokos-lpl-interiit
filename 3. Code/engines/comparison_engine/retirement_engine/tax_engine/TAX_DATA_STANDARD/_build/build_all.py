"""Build the tables of TAX_DATA_STANDARD from the live loop folder and the tax team's folder (nothing there is modified).
Run:  python build_all.py        (then verify_build.py, make_guide.py, make_zip.py)
Output folders: tables/ evidence/ coverage/ reference/ logs/ schemas/ docs/ archive/ ; build_stats.json (every number the guide quotes)."""
import csv, json, os, re, shutil, collections, datetime, sys
from lib_std import *
from build_loop import build_loop, TEXT_TYPES, RMD_PARAMS
from build_taxteam import build_taxteam

T0 = datetime.datetime.now()
os.makedirs(OUT, exist_ok=True)
for d in ("tables", "evidence", "coverage", "reference", "logs", "schemas", "docs", "archive", "verification"):
    os.makedirs(os.path.join(OUT, d), exist_ok=True)

loop = build_loop()
team = build_taxteam()
stats = {"built_at": T0.strftime("%Y-%m-%d %H:%M"), "loop": loop["stats"], "tax_team": team["stats"]}


def table_of(f):
    p = f["param"]
    if f["topic_id"] == "LOC-02":
        return "local_property_census_acs"
    if p in RMD_PARAMS or p.startswith("uniform_lifetime_table"):
        return "rmd_tables"
    if f["record_type"] in TEXT_TYPES or (f["unit_std"] == "text" and len(str(f["value_raw"])) > 80):
        return "rules_text"
    return {"federal": "federal_facts", "state": "state_facts", "local": "local_facts"}.get(f["domain"], "other_facts")


facts = loop["facts"] + team["facts"]
tabs = collections.defaultdict(list)
for f in facts:
    tabs[table_of(f)].append(f)
fed27 = loop["fed2027"] + team["fed2027"]
tabs["federal_2027_announced"] = fed27
order = ["federal_facts", "state_facts", "local_facts", "local_property_census_acs", "rmd_tables", "rules_text", "federal_2027_announced", "other_facts"]
tabcounts = {}
for name in order:
    rows = sorted(tabs.get(name, []), key=lambda f: (f["jurisdiction"], f["topic_id"], f["param"], f["filing_status"], str(f["condition"]), f["source"], f["fact_id"]))
    if not rows and name == "other_facts":
        continue
    write_csv_rows(os.path.join(OUT, "tables", name + ".csv"), FACT_COLS, rows)
    tabcounts[name] = {"rows": len(rows), "loop": sum(1 for r in rows if r["source"] == "loop"), "tax_team": sum(1 for r in rows if r["source"] == "tax_team")}
stats["tables"] = tabcounts

# ---- evidence
EV_COLS = ["vid", "record_id", "batch_id", "item_id", "jurisdiction", "tax_year", "param", "doc_type", "authority_class", "needs_primary_confirmation", "source_url", "original_url",
           "archive_timestamp", "archive_digest_check", "locator", "quote", "source_file", "text_file", "source_sha256", "verified_at_utc", "compares_to"]
ev_ids = {f["evidence_id"] for f in loop["facts"]} | {f["evidence_id"] for f in loop["fed2027"]}
ev = {e["vid"]: e for e in loop["evidence"]}
write_csv_rows(os.path.join(OUT, "evidence", "evidence_loop.csv"), EV_COLS, [ev[i] for i in sorted(ev)])
used_src = collections.Counter(f["evidence_id"] for f in team["facts"])
for e in team["evidence"]:
    e["used_by_n_selected_facts"] = used_src.get(e["source_id"], 0)
write_csv_rows(os.path.join(OUT, "evidence", "evidence_taxteam_sources.csv"),
               ["source_set", "source_id", "title", "url", "publisher", "authority_level", "as_of", "retrieved_or_verified", "verification_status", "content_sha256", "summary", "used_by_n_selected_facts"],
               team["evidence"])
stats["evidence"] = {"loop_rows": len(ev), "taxteam_sources": len(team["evidence"]),
                     "taxteam_facts_without_source_row": sum(1 for f in team["facts"] if f["evidence_id"] not in {e["source_id"] for e in team["evidence"]})}

# ---- parameter catalogue
cat = collections.OrderedDict()
for f in facts:
    k = (f["source"], f["domain"], f["topic_id"], f["param"], f["unit_std"])
    c = cat.setdefault(k, {"source": f["source"], "domain": f["domain"], "topic_id": f["topic_id"], "param": f["param"], "unit_std": f["unit_std"], "n_facts": 0, "years": set(), "example": ""})
    c["n_facts"] += 1
    c["years"].add(str(f["tax_year"]))
    if not c["example"]:
        c["example"] = f"{f['jurisdiction']}|{f['filing_status']}|{f['value_raw']}"[:80]
write_csv_rows(os.path.join(OUT, "reference", "param_catalog.csv"), ["source", "domain", "topic_id", "param", "unit_std", "n_facts", "years", "example"],
               [dict(c, years=",".join(sorted(c["years"]))) for c in cat.values()])
stats["param_catalog_rows"] = len(cat)

# ---- topics reference
topics = read_csv_rows(os.path.join(TAXLOOP, "taxonomy", "topics.csv"))
write_csv_rows(os.path.join(OUT, "reference", "topics.csv"), ["topic_id", "queue_group", "domain", "engine_function", "title", "scope", "priority"], topics)
write_csv_rows(os.path.join(OUT, "reference", "filing_status_vocabulary.csv"), ["code", "meaning"],
               [{"code": c, "meaning": m} for c, m in [("single", "single filer"), ("mfj", "married filing jointly"), ("mfs", "married filing separately"), ("hoh", "head of household"),
                                                         ("qss", "qualifying surviving spouse"), ("estate", "estates"), ("trust", "trusts"), ("all", "document says the figure applies to every filing status"),
                                                         ("not_applicable", "no filing status applies (replaces the old 'n/a' code, which pandas reads as missing)"),
                                                         ("other", "source value not in the vocabulary (kept in the original columns of the source)")]])
write_csv_rows(os.path.join(OUT, "reference", "unit_vocabulary.csv"), ["unit_std", "meaning"],
               [{"unit_std": u, "meaning": m} for u, m in [("usd", "US dollars"), ("fraction", "a rate as a fraction: 0.0475 = 4.75 percent"), ("years", "years"), ("age", "age in years"),
                                                           ("months", "months"), ("days", "days"), ("count", "a count"), ("ratio", "a ratio or divisor"), ("multiplier", "a multiplier"),
                                                           ("date", "a date as printed"), ("bool", "true / false"), ("text", "text: the fact is in value_raw"), ("other", "not standardised: see unit_raw")]])

# ---- coverage
st_topics = [t["topic_id"] for t in topics if t["topic_id"].startswith("ST-")] + ["LOC-01"]
by = collections.defaultdict(lambda: {"loop": set(), "tax_team": set(), "n": collections.Counter()})
for f in facts:
    jur = f["jurisdiction"].split(":")[0]
    if jur not in STATES and jur != "FED":
        continue
    y = f["tax_year"] if f["tax_year"] != "undated" else 0
    c = by[(jur, f["topic_id"])]
    c[f["source"]].add(int(y))
    c["n"][f["source"]] += 1


def status(c):
    ys = c["loop"] | c["tax_team"]
    if not ys:
        return "none"
    if max(ys) >= TARGET_YEAR:
        return "2026"
    return "fallback_" + (str(max(ys)) if max(ys) else "undated")


cov_rows = []
for s in STATES:
    for t in st_topics:
        c = by.get((s, t), {"loop": set(), "tax_team": set(), "n": collections.Counter()})
        yl = (max(c["loop"]) or "undated") if c["loop"] else ""
        yt = (max(c["tax_team"]) or "undated") if c["tax_team"] else ""
        cov_rows.append({"jurisdiction": s, "topic_id": t, "title": next((x["title"] for x in topics if x["topic_id"] == t), "")[:70], "status": status(c),
                         "loop_newest_year": yl, "loop_facts": c["n"]["loop"], "taxteam_newest_year": yt, "taxteam_facts": c["n"]["tax_team"]})
write_csv_rows(os.path.join(OUT, "coverage", "coverage_state_topic.csv"), list(cov_rows[0].keys()), cov_rows)
write_csv_rows(os.path.join(OUT, "coverage", "gaps_state_topic_no_2026.csv"), list(cov_rows[0].keys()), [r for r in cov_rows if r["status"] != "2026"])
fed_rows = []
for t in topics:
    tid = t["topic_id"]
    if tid.startswith("ST-") or tid.startswith("LOC-"):
        continue
    c = by.get(("FED", tid), {"loop": set(), "tax_team": set(), "n": collections.Counter()})
    fed_rows.append({"jurisdiction": "FED", "topic_id": tid, "title": t["title"][:70], "status": status(c), "loop_newest_year": ((max(c["loop"]) or "undated") if c["loop"] else ""),
                     "loop_facts": c["n"]["loop"], "taxteam_newest_year": ((max(c["tax_team"]) or "undated") if c["tax_team"] else ""), "taxteam_facts": c["n"]["tax_team"]})
write_csv_rows(os.path.join(OUT, "coverage", "coverage_federal_topic.csv"), list(fed_rows[0].keys()), fed_rows)
sc = collections.defaultdict(collections.Counter)
for r in cov_rows:
    sc[r["topic_id"]][r["status"].split("_")[0]] += 1
stats["coverage_state_topic"] = {t: dict(c) for t, c in sc.items()}
stats["coverage_federal"] = dict(collections.Counter(r["status"].split("_")[0] for r in fed_rows))
stats["facts_flags"] = {"is_fallback": sum(f["is_fallback"] for f in facts), "older_than_cell_newest": sum(f["older_than_cell_newest"] for f in facts),
                        "older_than_topic_newest": sum(f["older_than_topic_newest"] for f in facts), "undated": sum(1 for f in facts if f["tax_year"] == "undated"),
                        "year_2026": sum(1 for f in facts if f["tax_year"] == 2026), "year_2025": sum(1 for f in facts if f["tax_year"] == 2025),
                        "older_than_2025": sum(1 for f in facts if isinstance(f["tax_year"], int) and f["tax_year"] < 2025), "total_facts": len(facts)}
stats["facts_by_source"] = dict(collections.Counter(f["source"] for f in facts))
stats["facts_by_year_source"] = {s: dict(collections.Counter(str(f["tax_year"]) for f in facts if f["source"] == s)) for s in ("loop", "tax_team")}
# unit anomalies / flagged
anom = [f for f in facts + fed27 if f["unit_flag"]]
write_csv_rows(os.path.join(OUT, "logs", "UNIT_ANOMALIES.csv"), FACT_COLS, anom)
stats["unit_anomalies"] = len(anom)

# ---- law database (tax team) -> tables
LAW_IDX = [("law_id", "law_id"), ("area_code", "area_code"), ("area_name", "area_name"), ("sub_area", "sub_area"), ("law_name", "law_name"), ("citation", "citation"),
           ("jurisdiction", "jurisdiction"), ("state", "state"), ("verification_status", "verification_status"), ("confidence", "confidence"), ("source_url", "source_url"),
           ("tax_year_applicability", "tax_year_applicability"), ("effective_date", "effective_date"), ("sunset_date", "sunset_date")]
idx = read_csv_rows(os.path.join(TAXTEAM, "tax_db_audited", "master_index.csv"))
write_csv_rows(os.path.join(OUT, "tables", "law_index.csv"), [a for a, _ in LAW_IDX], [{a: r[b] for a, b in LAW_IDX} for r in idx])
lt = read_csv_rows(os.path.join(TAXTEAM, "tax_db_audited", "law_text.csv"))
write_csv_rows(os.path.join(OUT, "tables", "law_text_verbatim.csv"), list(lt[0].keys()), lt)
stats["law_index_rows"], stats["law_text_rows"] = len(idx), len(lt)
stats["law_index_verification"] = dict(collections.Counter(r["verification_status"] for r in idx))

# ---- logs
drops = [("loop",) + d[1:] for d in loop["dropped"]] + [("tax_team",) + tuple(d) for d in team["drops"]]
with open(os.path.join(OUT, "logs", "DROPPED_ROWS.csv"), "w", encoding="utf-8-sig", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["source", "table_or_record", "row_or_id", "reason", "detail"])
    for d in drops:
        if d[0] == "loop":
            w.writerow(["loop", "verified", d[1], d[2], d[3]])
        else:
            w.writerow(["tax_team", d[1], d[2], d[3], d[4]])
stats["dropped_rows"] = dict(collections.Counter((d[0], d[2] if d[0] == "loop" else d[3]) .__str__() for d in drops))

# conversion log: every source file of the tax team
converted = {"tax_db_audited/parameters.csv", "state taxes/data/state_tax_brackets.csv", "state taxes/data/state_tax_allowances.csv", "state taxes/data/investment_tax_rules.csv",
             "state taxes/data/retirement_tax_rules.csv", "state taxes/data/estate_inheritance_tax.csv", "state taxes/data/local_income_taxes.csv", "state taxes/data/residency_rules.csv",
             "state taxes/data/property_tax.csv", "state taxes/data/state_tax_profiles.csv", "tax_db_audited/master_index.csv", "tax_db_audited/law_text.csv",
             "tax_db_audited/sources.csv", "state taxes/data/tax_sources.csv"}
rows = []
for dp, dn, fn in os.walk(TAXTEAM):
    for f in fn:
        rel = os.path.relpath(os.path.join(dp, f), TAXTEAM).replace("\\", "/")
        ext = os.path.splitext(f)[1].lower()
        if rel in converted:
            status_ = "converted to the standard tables"
            reason = ""
        elif rel == "state taxes/data/sales_use_tax.csv":
            status_, reason = "not converted", "sales and use tax is on the exclusion list (user, 7 Nov 2026)"
        elif ext in (".csv", ".json", ".md", ".txt", ".xlsx", ".py", ".zip", ".pdf", ".docx", ".html"):
            status_, reason = "kept as original only", "another generation / duplicate / scenario or engine file; its facts overlap the converted canonical tables or are not parameters"
        else:
            status_, reason = "kept as original only", "other file type"
        rows.append({"file": rel, "bytes": os.path.getsize(os.path.join(dp, f)), "status": status_, "reason": reason})
write_csv_rows(os.path.join(OUT, "logs", "CONVERSION_LOG_taxteam_files.csv"), ["file", "bytes", "status", "reason"], rows)
stats["taxteam_files"] = {"total": len(rows), "converted": sum(1 for r in rows if r["status"].startswith("converted")), "total_mb": round(sum(r["bytes"] for r in rows) / 1e6, 1)}

# ---- schemas
desc = {
    "fact_id": "unique id: L-<loop record_id> or T-<tax-team table>-<row key>-<param>", "source": "loop (verified by the loop's tools) | tax_team (their own files, not verified by the loop)",
    "domain": "federal | state | local", "jurisdiction": "FED, a 2-letter state code (DC included) or STATE:Locality (e.g. OH:Akron)", "topic_id": "topic of the loop's taxonomy (reference/topics.csv); VER-records are mapped to a topic",
    "topic_group": "domain text of that topic", "topic_mapping": "native | mapped_from_VER | mapped_by_table | mapped_by_keyword | unmapped_VER | unmapped (approximate for tax-team keyword mappings)",
    "param": "parameter name as the source gives it (names drift between years and sources: see reference/param_catalog.csv)", "filing_status": "see reference/filing_status_vocabulary.csv",
    "condition": "free text that identifies the row inside the parameter (bracket n, age, MAGI band ...)", "tax_year": "integer year the document names, or 'undated' for rules that carry no year",
    "record_type": "parameter | table_row | rule_text | definition | negative_finding | calendar_event | category", "value_raw": "the value exactly as printed (text)", "value_num": "number parsed by the source tool (loop) or by this build (tax team)",
    "unit_raw": "unit field of the source", "value_std": "numeric value in unit_std (rates as fractions)", "unit_std": "see reference/unit_vocabulary.csv", "unit_flag": "non-empty when the unit could not be standardised safely (value_std left empty)",
    "effective_from": "date or empty", "effective_to": "date or empty", "verification": "loop_verified:<authority class> or the tax team's own label (OFFICIAL, SECONDARY, SOURCE_VERIFIED, STATUTORY, verified_primary, verified_secondary, derived_secondary, unverified)",
    "evidence_id": "loop: record_id in evidence/evidence_loop.csv; tax team: source_id in evidence/evidence_taxteam_sources.csv", "n_source_records": "identical facts merged into this row",
    "cell_newest_year": "newest year held for (jurisdiction, topic, param) in this build", "older_than_cell_newest": "1 when this row's year is older than cell_newest_year (e.g. a filing status that only has an older value)",
    "older_than_topic_newest": "1 when older than the newest year of the whole (jurisdiction, topic); informational: different parameters come from different documents",
    "is_fallback": "1 when tax_year < 2026 (the latest earlier year was used because no 2026 value was found)", "source_value_original": "tax team list/dict values: the original string that was exploded into this row",
    "notes": "source notes (truncated)"}
json.dump({"title": "tax facts (all fact tables share these columns)", "columns": [{"name": c, "description": desc[c]} for c in FACT_COLS]},
          open(os.path.join(OUT, "schemas", "facts.schema.json"), "w", encoding="utf-8"), indent=1)
json.dump({"title": "evidence_loop.csv", "columns": EV_COLS, "note": "one row per loop record cited by a fact; quote is verbatim from source_file; source_sha256 is the hash of the downloaded document (documents are not in the zip)"},
          open(os.path.join(OUT, "schemas", "evidence_loop.schema.json"), "w", encoding="utf-8"), indent=1)

# ---- archive: everything else
A = os.path.join(OUT, "archive")
recs = loop["all_records"]
FULL = ["record_id", "batch_id", "item_id", "topic_id", "jurisdiction", "tax_year", "param", "filing_status", "condition", "record_type", "value_raw", "value_num", "unit",
        "effective_from", "effective_to", "doc_type", "authority_class", "needs_primary_confirmation", "completeness", "source_url", "original_url", "archive_timestamp",
        "archive_digest_check", "locator", "quote", "source_file", "source_sha256", "text_file", "notes", "extracted_at_utc", "verified_at_utc", "compares_to", "vid"]
write_csv_rows(os.path.join(A, "loop_all_verified_records_all_years.csv"), FULL, recs)
stats["archive_all_records"] = len(recs)
os.makedirs(os.path.join(A, "loop_logs_and_config"), exist_ok=True)
for rel in ["logs/NOT_FOUND_LOG.csv", "logs/DOWNLOAD_REGISTRY.csv", "LOOP_SPEC.md", "reports/FINAL_REPORT.md", "reports/PROGRESS.md", "reports/spotcheck_results.csv",
            "prompts/WORKER_RULES.md", "prompts/SPAWN_REMINDERS.md", "taxonomy/EXCLUDED.md", "taxonomy/topics.csv", "taxonomy/groups.csv", "state/queue_state.csv"]:
    src = os.path.join(TAXLOOP, rel.replace("/", os.sep))
    if os.path.exists(src):
        shutil.copy2(src, os.path.join(A, "loop_logs_and_config", rel.replace("/", "__")))
for sub in ("quarantine", "rejected", "registry"):
    sp = os.path.join(TAXLOOP, sub)
    if os.path.isdir(sp):
        shutil.copytree(sp, os.path.join(A, "loop_logs_and_config", sub), dirs_exist_ok=True)
tt_dst = os.path.join(A, "tax_team_original_TAX_data")
if not os.path.isdir(tt_dst):
    shutil.copytree(TAXTEAM, tt_dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
c_src = os.path.join(ROOT, "Costs")
if os.path.isdir(c_src) and not os.path.isdir(os.path.join(A, "costs_from_teammates")):
    shutil.copytree(c_src, os.path.join(A, "costs_from_teammates"), ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
# earlier work products
comp = os.path.join(ROOT, "TAX_DATA_COMPILED")
for name in ("TAX_DATA_DECISIONS_AND_LIMITATIONS.md", "LINKS_FOR_MISSING_DATA.csv", "RUN_GUIDE.md"):
    if os.path.exists(os.path.join(comp, name)):
        shutil.copy2(os.path.join(comp, name), os.path.join(OUT, "docs", name))
cand = os.path.join(comp, "COLLECT_529_ABLE_HSA")
if os.path.isdir(cand):
    shutil.copytree(cand, os.path.join(A, "529_able_hsa_collection"), dirs_exist_ok=True)
bd = os.path.join(comp, "_build")
if os.path.isdir(bd):
    shutil.copytree(bd, os.path.join(A, "earlier_scripts"), dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
stats["build_seconds"] = round((datetime.datetime.now() - T0).total_seconds())
json.dump(stats, open(os.path.join(OUT, "build_stats.json"), "w", encoding="utf-8"), indent=1, default=str)
print(json.dumps({k: stats[k] for k in ("tables", "facts_flags", "facts_by_source", "coverage_federal", "unit_anomalies", "evidence", "taxteam_files", "build_seconds")}, indent=1, default=str))

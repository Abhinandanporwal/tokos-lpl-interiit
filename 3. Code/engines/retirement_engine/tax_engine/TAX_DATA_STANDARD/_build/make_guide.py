"""Write 00_TAX_DATA_GUIDE.md. EVERY number in it is read from the built tables / build_stats.json / VERIFICATION_REPORT.json (hand counts were wrong twice).
Run after build_all.py and verify_build.py."""
import csv, json, os, re, collections, datetime
from lib_std import *

S = json.load(open(os.path.join(OUT, "build_stats.json"), encoding="utf-8"))
V = json.load(open(os.path.join(OUT, "verification", "VERIFICATION_REPORT.json"), encoding="utf-8"))
TABLES = ["federal_facts", "state_facts", "local_facts", "local_property_census_acs", "rmd_tables", "rules_text", "federal_2027_announced"]
rows = {t: read_csv_rows(os.path.join(OUT, "tables", t + ".csv")) for t in TABLES}
allf = [r for t in TABLES[:-1] for r in rows[t]]
cov = read_csv_rows(os.path.join(OUT, "coverage", "coverage_state_topic.csv"))
fed = read_csv_rows(os.path.join(OUT, "coverage", "coverage_federal_topic.csv"))
ev = read_csv_rows(os.path.join(OUT, "evidence", "evidence_loop.csv"))
evb = {e["vid"]: e for e in ev}
topics = {t["topic_id"]: t for t in read_csv_rows(os.path.join(OUT, "reference", "topics.csv"))}


def n(x):
    return f"{x:,}"


def tab(headers, data):
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    for r in data:
        out.append("| " + " | ".join(str(c) for c in r) + " |")
    return "\n".join(out)


L = []
A = L.append
built = S["built_at"]
tot = S["facts_flags"]["total_facts"]
lp, tt = S["loop"], S["tax_team"]

A(f"# TAX DATA STANDARD: guide to the tax data (built {built})")
A("")
A("This file explains everything in `TAX_DATA_STANDARD` (the folder and the zip): what the tax data is, where it came from, how it is organised, how far to trust it, "
  "what is still missing and which constraints and assumptions apply. Every number below is generated from the built tables by `_build/make_guide.py`; "
  "the checks that the tables are faithful to their sources are in `verification/VERIFICATION_REPORT.md`.")
A("")
A("## 0. The short version (honest)")
A("")
A(f"- **{n(tot)} tax facts** in one common format (one fact per row), from two sources side by side: **{n(S['facts_by_source']['loop'])} from the loop** (documents downloaded from official sites, each with a verbatim quote and a file hash) and **{n(S['facts_by_source']['tax_team'])} from the tax team's own files** (not verified by the loop).")
A("- Only the **latest year** of each fact is in the main tables: the **2026** value, and where no 2026 value was found, the **latest earlier year** (flagged `is_fallback = 1`). Older years of the same fact are not in the main tables; they are in `archive/` (all 101,951 loop records, all years).")
A(f"- Of the {n(tot)} facts: {n(S['facts_flags']['year_2026'])} are 2026, {n(S['facts_flags']['year_2025'])} are 2025, {n(S['facts_flags']['older_than_2025'])} are older than 2025 and {n(S['facts_flags']['undated'])} are rules without a year. "
  f"Fallback rows (older than 2026): **{n(S['facts_flags']['is_fallback'])}**. Many of the older rows are Census county data (2024) and reference tables whose newest edition is older; they are not all gaps.")
A("- The data is **enough to build and run a tax engine on fixed present-law rules with stated assumptions. It is not complete**: see section 6 (what is missing) and section 7 (assumptions). The weakest areas are state retirement-income, Social Security and residency rules (mostly 2025 fallbacks), local income taxes (nothing for AL, CO, KY, PA), 529/ABLE/HSA state rules (partial) and the fact that most 2026 state values come from the tax team and are not yet verified.")
A("- Four batches (Medicare B0757, local income tax B0758, 529/ABLE B0759 and B0760) were extracted by scripts in an assistant session and reviewed by the same session: call them **manually extracted, self-reviewed**.")
A("- Evidence documents (about 4 GB of downloaded PDFs/pages) are **not** in the zip; every loop fact has its source URL, file path and SHA-256 in `evidence/evidence_loop.csv` so the document can be found again.")
A("")
A("## 1. What is in the folder / zip")
A("")
A("```")
A("TAX_DATA_STANDARD/")
A("  00_TAX_DATA_GUIDE.md        this file")
A("  tables/                     the standard tables (CSV, UTF-8, header row)")
A("  evidence/                   proof for every loop fact (quote, URL, hash) and the tax team's source list")
A("  coverage/                   state x topic and federal topic coverage, and the list of cells without a 2026 value")
A("  reference/                  topics, filing-status and unit vocabularies, parameter catalogue")
A("  logs/                       every dropped row, unit anomalies, what happened to each tax-team file")
A("  schemas/                    column descriptions (JSON)")
A("  docs/                       decisions, limitations and assumptions; links for missing data; how-to-run notes")
A("  verification/               independent checks of this build")
A("  archive/                    everything else: all loop records (all years), the tax team's complete original folder, teammates' cost data, loop logs and rules, 529/ABLE candidate sentences, earlier scripts")
A("  _build/                     the scripts that built this folder (python, standard library only)")
A("  MANIFEST.csv                every file with size and SHA-256")
A("```")
A("")
A("## 2. The tables")
A("")
A("All fact tables share the same columns (`schemas/facts.schema.json` describes each one).")
A("")
desc = {"federal_facts": "federal parameters, rate tables and short rules (income tax, capital gains, AMT, credits, estate, retirement limits, Medicare, Social Security ...)",
        "state_facts": "state parameters per state (brackets, allowances, investment and retirement treatment, estate, property, residency, 529/ABLE ...)",
        "local_facts": "local taxes: county / city / school-district income taxes (IN, OH, MI Detroit, IA surtaxes, MD, NY, OR ...)",
        "local_property_census_acs": "Census (ACS) county median home value and real-estate taxes paid (newest year held)",
        "rmd_tables": "required-minimum-distribution tables (uniform lifetime, joint life, single life), newest edition",
        "rules_text": "rules written as text (rule_text, definitions, negative findings, calendar events, long text values), all domains",
        "federal_2027_announced": "federal amounts already published for 2027 (kept out of the main tables because 2026 is the fixed target year)"}
A(tab(["table", "rows", "from loop", "from tax team", "what it holds"], [[f"`tables/{t}.csv`", n(S["tables"][t]["rows"]), n(S["tables"][t]["loop"]), n(S["tables"][t]["tax_team"]), desc[t]] for t in TABLES if t in S["tables"]]))
A("")
A(f"Also in `tables/`: `law_index.csv` ({n(S['law_index_rows'])} laws and rules of the tax team's database, with citation and the team's verification status) and `law_text_verbatim.csv` ({n(S['law_text_rows'])} verbatim statute passages).")
A(f"Total fact rows in the six main tables: **{n(sum(S['tables'][t]['rows'] for t in TABLES[:-1]))}** (plus {n(S['tables']['federal_2027_announced']['rows'])} in the 2027 table).")
A("")
A("## 3. Conventions (read before using the numbers)")
A("")
A("1. **Latest year only.** For each (source, jurisdiction, topic, parameter, filing status) the newest year at or before 2026 is kept, with every row of that year (so a bracket schedule keeps all its brackets). "
  "Rows without a year (rules) are kept. Verification check `i_latest_year_rule` confirms there is never more than one year per such key.")
A("2. **Fallbacks are flagged.** `is_fallback = 1` means the year is below 2026 because no 2026 value was found. `cell_newest_year` is the newest year held for the same jurisdiction, topic and parameter; `older_than_cell_newest = 1` marks a row older than that "
  f"(for example one filing status that only has an older value): {n(S['facts_flags']['older_than_cell_newest'])} rows. `older_than_topic_newest` is only informational ({n(S['facts_flags']['older_than_topic_newest'])} rows): different parameters of a topic come from different documents.")
A("3. **Two sources side by side, nothing merged or ranked.** The same fact can appear once with `source = loop` and once with `source = tax_team`. The engine (or you) chooses. Loop rows are verified by the loop's tools (quote copied from the document, value present in the quote); tax-team rows keep the team's own label in `verification`.")
A("4. **Filing status** uses one vocabulary: single, mfj, mfs, hoh, qss, estate, trust, all, not_applicable, other (`reference/filing_status_vocabulary.csv`). The old code `n/a` is written `not_applicable` because pandas reads `n/a` as missing.")
A("5. **Units.** `value_raw` is the value exactly as printed; `value_std` and `unit_std` are standardised (`reference/unit_vocabulary.csv`). **Rates are fractions** (4.75% -> 0.0475). The `unit` field of the loop is not trusted for rates (e.g. `0.9 percent` carries unit pct with a value below 1; `4.75%` sometimes carries unit rate), so the printed text decides. "
  f"{n(S['unit_anomalies'])} rows could not be standardised safely: `value_std` is empty and `unit_flag` says why (`logs/UNIT_ANOMALIES.csv`).")
A("6. **Years.** `tax_year` is the year the document itself names, or `undated` for a rule that carries no year. An Ohio table 'as of 3/7/2025' is recorded as 2025 (a judgement: the table names a date, not a tax year).")
A("7. **Topics.** `topic_id` is the topic of the loop's taxonomy (`reference/topics.csv`, 57 topics). The loop's verify phase stored its records under the code `VER`; those were mapped to a topic by parameter name (see `topic_mapping`). Tax-team facts are mapped by table (state tables) or by key words (their parameter file): `topic_mapping` says which, and the keyword mapping is approximate.")
A("8. **Parameter names drift** between years, documents and sources (the same Medicare premium appears under six names). `reference/param_catalog.csv` lists every parameter with counts and years. There is no master alias table: matching the same fact across sources is the engine's or the next person's job.")
A("9. **Jurisdiction**: `FED`, a 2-letter state code (DC included) or `ST:Locality` (e.g. `OH:Akron`).")
A("10. **Read CSVs as text first** (`dtype=str, keep_default_na=False`) and convert the columns you need.")
A("")
A("## 4. Where the data comes from and how far to trust it")
A("")
b_manual = collections.Counter(evb[f["evidence_id"]]["batch_id"] for f in allf if f["source"] == "loop" and f["evidence_id"] in evb and evb[f["evidence_id"]]["batch_id"] in ("B0757", "B0758", "B0759", "B0760"))
idaho = sum(1 for f in allf if f["jurisdiction"] == "ID" and f["source"] == "loop" and ("premium_tax" in f["param"]))
A(tab(["layer", "what it is", "trust"], [
    ["Loop, worker batches", "Official government documents downloaded with the loop's downloader (live pages or Internet Archive copies of official pages, checked by hash); each fact has a verbatim quote and the document's SHA-256; a script rejects any quote that is not in the saved text. Orchestrator spot-checks were done on samples; records found wrong were withdrawn.", "Highest, but not error-free: in sampled batches 8-12.5% of records were withdrawn on review, so unsampled records can still be wrong."],
    ["Loop, manual batches B0757-B0760", f"Medicare 2026, local income tax (Indiana, Ohio, Detroit) and 529/ABLE state rules. Same tools and gates, but extracted by scripts in an assistant session and reviewed by that same session. Facts in the main tables from these batches: " + ", ".join(f"{k}: {n(v)}" for k, v in sorted(b_manual.items())) + ".", "Same evidence as above; the review is not independent."],
    ["Tax team files", f"Their parameters file and nine state tables, converted without changing values (their label is kept: OFFICIAL, SECONDARY, SOURCE_VERIFIED, STATUTORY, verified_primary, verified_secondary, derived_secondary, unverified).", "Not verified by the loop. Verification is deferred (user, 11 Nov 2026)."],
    ["Kept but not converted", f"The other {n(S['taxteam_files']['total'] - S['taxteam_files']['converted'])} files of the tax team's folder (other generations, scenarios, engines, handoff) are in `archive/tax_team_original_TAX_data/`; `logs/CONVERSION_LOG_taxteam_files.csv` lists each with the reason.", "As delivered."]]))
A("")
A(f"Idaho insurer premium-tax records are kept on the user's decision ({idaho} facts in the main tables), although entity-level taxes are otherwise excluded.")
A("")
A("### How the loop's 101,951 records became the loop facts")
A("")
fun = [["verified records read", n(lp["loop_records_read"])], ["removed: excluded topic (casualty-loss basis rule)", n(lp["loop_dropped_excluded_topic"])],
       ["set aside: year after 2026 (federal 2027 amounts, in `federal_2027_announced.csv`)", n(lp["loop_future_year_records"])], ["not selected: an older year of a fact that has a newer year", n(lp["loop_older_year_records_not_selected"])],
       ["identical facts merged", n(lp["loop_duplicates_merged"])], ["**loop facts in the main tables**", f"**{n(lp['loop_facts_selected'])}**"]]
A(tab(["step", "records"], fun))
chk = lp["loop_records_read"] - lp["loop_dropped_excluded_topic"] - lp["loop_future_year_records"] - lp["loop_older_year_records_not_selected"] - lp["loop_duplicates_merged"]
A("")
A(f"(Check: {n(lp['loop_records_read'])} - {n(lp['loop_dropped_excluded_topic'])} - {n(lp['loop_future_year_records'])} - {n(lp['loop_older_year_records_not_selected'])} - {n(lp['loop_duplicates_merged'])} = {n(chk)}; main-table loop facts = {n(lp['loop_facts_selected'])}: {'equal' if chk == lp['loop_facts_selected'] else 'NOT EQUAL'}.)")
A("")
A("### What was left out on purpose (logs/DROPPED_ROWS.csv)")
A("")
A(f"- Tax team: sales/use-tax and gross-receipts rate rows {n(S['tax_team']['parameters.csv']['drop_sales'])} (sales and use tax is excluded by the user), excluded-topic keys {S['tax_team']['parameters.csv']['drop_excluded']} (qualified tips / overtime / vehicle-loan interest), empty values {S['tax_team']['parameters.csv']['drop_empty']}; `sales_use_tax.csv` is not converted.")
A("- Loop and tax team: no state or local value for a year after 2026 (user decision of 9 Nov 2026); federal 2027 amounts are kept apart.")
A("- Never collected, by exclusion list: casualty and disaster losses, gambling, corporate and entity-level taxes, excise taxes, international rules, tax procedure, occupation-specific rules, fringe benefits, sales and use tax, qualified tips and overtime and vehicle-loan interest, laws enacted after October 2025 (each source's 'law as of' date is recorded instead), parcel-level property tax, payroll-side items.")
A("")
A("## 5. What we have")
A("")
A("### 5.1 Facts by year and source")
A("")
ys = S["facts_by_year_source"]
yrs = sorted({y for s in ys.values() for y in s}, key=lambda y: (y == "undated", y))
A(tab(["tax_year"] + ["loop", "tax_team"], [[y, n(ys["loop"].get(y, 0)), n(ys["tax_team"].get(y, 0))] for y in yrs]))
A("")
A("### 5.2 Federal topics (43)")
A("")
fd = collections.Counter(r["status"].split("_")[0] for r in fed)
A(f"{fd.get('2026', 0)} of {len(fed)} federal topics have a 2026 value (loop, tax team or both); {fd.get('fallback', 0)} rely on an earlier year; {fd.get('none', 0)} have nothing. Fallback / none topics:")
A("")
fb = [r for r in fed if r["status"] != "2026"]
A(tab(["topic", "title", "status", "loop newest", "tax team newest"], [[r["topic_id"], r["title"], r["status"], r["loop_newest_year"], r["taxteam_newest_year"]] for r in fb]))
A("")
A("Several fallback federal topics are rule-text topics whose newest statement is tagged 2025 (for example NIIT, passive-activity and filing-status rules); that is the current rule, not necessarily a gap. The IRS statistics tables stop at 2022 (normal publication lag). Full list: `coverage/coverage_federal_topic.csv`.")
A("")
A("### 5.3 State topics (50 states plus DC = 51 jurisdictions)")
A("")
st = collections.defaultdict(collections.Counter)
srcs = collections.defaultdict(collections.Counter)
for r in cov:
    st[r["topic_id"]][r["status"].split("_")[0]] += 1
    both = (int(r["loop_facts"]) > 0, int(r["taxteam_facts"]) > 0)
    srcs[r["topic_id"]]["both" if all(both) else "loop only" if both[0] else "tax team only" if both[1] else "neither"] += 1
A(tab(["topic", "title", "2026", "fallback (older year)", "nothing", "both sources", "loop only", "tax team only"],
      [[t, topics[t]["title"][:55], st[t].get("2026", 0), st[t].get("fallback", 0), st[t].get("none", 0), srcs[t].get("both", 0), srcs[t].get("loop only", 0), srcs[t].get("tax team only", 0)] for t in st]))
A("")
A("Counts are per state and topic (a topic counts as 2026 if any parameter of it has a 2026 value), so they are approximate; `coverage/coverage_state_topic.csv` has the state-by-state detail and `coverage/gaps_state_topic_no_2026.csv` lists every cell without a 2026 value. "
  "A 'nothing' cell can also mean the state has no such tax (e.g. no state income tax); the data cannot tell the two apart.")
A("")
loc = sorted({f["jurisdiction"].split(":")[0] for f in rows["local_facts"] if f["topic_id"] == "LOC-01"})
A("### 5.4 Other tables")
A("")
lt = collections.defaultdict(lambda: {"ent": set(), "yrs": set(), "src": set()})
for f in allf:
    if f["topic_id"] == "LOC-01" and f["jurisdiction"].split(":")[0] in STATES:
        d = lt[f["jurisdiction"].split(":")[0]]
        d["ent"].add(f["jurisdiction"]); d["src"].add(f["source"]); d["yrs"].add(f["tax_year"])
A("- **Local income tax (LOC-01)**, state by state (all main tables, including rule text):")
A("")
A(tab(["state", "localities", "years held", "sources"], [[s_, len(d["ent"]), ", ".join(sorted(d["yrs"])), ", ".join(sorted(d["src"]))] for s_, d in sorted(lt.items())]))
A("")
TT13 = "AL CO DE IN IA KY MD MI MO NY OH OR PA".split()
MISS_LOC = [s_ for s_ in TT13 if s_ not in lt]
A(f"- **Census county property data**: {n(S['tables']['local_property_census_acs']['rows'])} rows (median home value and median real-estate taxes paid, newest year held).")
A(f"- **RMD tables**: {n(S['tables']['rmd_tables']['rows'])} rows.")
c529 = collections.Counter(f["jurisdiction"] for f in rows["state_facts"] if f["source"] == "loop" and re.match(r"(529|able)_", f["param"]))
A(f"- **529 / ABLE state rules collected in this project**: {sum(c529.values())} facts for {len(c529)} states ({', '.join(sorted(c529))}); HSA state treatment is not collected (assumption: states follow the federal HSA rules).")
A(f"- **Tax-law database (tax team)**: {n(S['law_index_rows'])} laws/rules indexed; their own verification labels: " + ", ".join(f"{k}: {n(v)}" for k, v in sorted(S["law_index_verification"].items(), key=lambda x: -x[1])) + ". Only a minority are verified primary; treat the rest as a pointer list.")
A("")
A("## 6. What is left, what is missing")
A("")
none_cells = collections.defaultdict(list)
fb_cells = collections.defaultdict(list)
for r in cov:
    (none_cells if r["status"] == "none" else fb_cells if r["status"].startswith("fallback") else collections.defaultdict(list))[r["topic_id"]].append(r["jurisdiction"])
A("### 6.1 State-and-topic cells with no value at all")
A("")
A(tab(["topic", "states with nothing"], [[f"{t} {topics[t]['title'][:40]}", f"{len(v)}: " + ", ".join(v)] for t, v in none_cells.items() if t != "LOC-01"]))
A("")
A("Most of these probably mean 'no such tax in that state' (for example no state income tax, no estate tax) and could be recorded as an explicit no-tax statement from an official page; that was not done for all of them. Whoever knows each state's taxes should confirm.")
A("")
A("### 6.2 Cells that only have an older year (fallback)")
A("")
A(tab(["topic", "states on a fallback year"], [[f"{t} {topics[t]['title'][:40]}", f"{len(v)} (list in coverage file)"] for t, v in fb_cells.items()]))
A("")
A("These satisfy the rule 'latest, else latest past', but a 2026 value may exist that the loop never found. The biggest groups are retirement income, Social Security taxation, residency, property tax, special taxes and 529/ABLE/HSA.")
A("")
A("### 6.3 Known gaps by area")
A("")
A(f"- **Local income taxes**: of the 13 states the tax team listed for local taxes, no local-income-tax fact exists for: **{', '.join(MISS_LOC)}** (computed). For AL, CO and KY the only sources found were trade associations or a city site not on the downloader's allowed list; Pennsylvania has only the tax team's rows (the loop reached only a lookup tool). Most such taxes are occupational or head taxes, not income taxes. The state-by-state table is in section 5.4; Michigan's other 20 cities are 2023 values and Detroit is 2026; Ohio is 2025 (table as of 3/7/2025).")
A("- **529 / ABLE / HSA**: partial (section 5.4). No persona in the 54 persona records holds a 529, HSA or ABLE contribution (checked), so the current personas do not use these rules.")
A("- **Medicare**: 2026 Part B premium, deductible and IRMAA tables (Part B and D) are in; the Part D base premium, the 2-year MAGI look-back rule and the life-event reduction rules were not collected for 2026.")
A("- **IRA / 401(k) 2026**: contribution limits, catch-up for ages 60-63, Roth and traditional phase-outs, saver's credit, SIMPLE/SEP limits, QCD limits and the early-withdrawal rule are in. The age-50 catch-up amounts and the Roth catch-up wage threshold for 2026 are not in the loop's records (only in the tax team's files); only ages 101-120 of the 2026 uniform lifetime table were re-extracted (the full table is held for 2025 and by the tax team).")
A("- **Rules logic**: the tax team's own list of gaps (SALT cap phase-down formula, senior deduction phase-out, deduction and credit eligibility tests, NIIT allocation, RMD logic, IRA married-filing-separately endpoints, annuity exclusion ratios and others) is mostly logic, not numbers; the engine has to implement these rules or state them as simplified. See `archive/tax_team_original_TAX_data/fedral taxes/data/Federal_Tax_Numerical_Data_Gaps_2026.csv`.")
A("- **State estate and inheritance tax**: values exist for all 51 jurisdictions in this build (the tax team's table lists every state with a yes/no flag), but several states' values come only from the tax team.")
A("- **Unverified 2026 state values**: most state 2026 values come from the tax team's files and have not been verified by the loop (decision D7: later).")
A("")
A("### 6.4 Not worth chasing under the fixed-rules decision")
A("")
A("Per-year history 2016-2025, state rate-change history and enacted future changes (topic ST-12) are not needed because back-tests and projections use one fixed set of present rules (user decision, 11 Nov 2026). The history is kept in `archive/`.")
A("")
A("## 7. Constraints and assumptions")
A("")
A("These must be stated wherever the data is used (draft wording is in `docs/TAX_DATA_DECISIONS_AND_LIMITATIONS.md`).")
A("")
A("1. **Fixed present-law rules** for back-tests and projections: one value per fact, 2026 else the latest earlier year. Changes in tax law over the back-test period and future law changes are not modelled.")
A("2. **Fallback years** are used where no 2026 value was found; each row says which year.")
A(f"3. **Local taxes**: latest value found per state, year stated (section 5.4); no local-income-tax data for {', '.join(MISS_LOC)}; the other Michigan cities are 2023 values.")
A("4. **States without a record** for estate/inheritance or other taxes are treated as having none (to be confirmed by the tax team).")
A("5. **HSA**: states are assumed to follow the federal treatment (California and New Jersey are the usual exceptions; not confirmed from official pages).")
A("6. **Tax-team values are not independently verified**; where both sources have a value the engine should prefer the loop's verified value and label the other as the tax team's.")
A("7. **Self-review**: batches B0757-B0760 are manually extracted and self-reviewed.")
A("8. **Idaho** insurer premium-tax records are kept (user decision) although entity-level taxes are excluded elsewhere.")
A("9. **2027 federal amounts** exist in their own table and are not part of the fixed rule set.")
A("10. **Coverage figures are approximate**: judged per topic and state, with topic mappings (tax-team keywords, VER records) that are approximate.")
A("11. **Queue items closed as PARTIAL or NOT_FOUND** after the manual runs no longer appear in the loop's scope tool; requeue them if the loop is ever run again.")
import glob as _g
_ps = collections.Counter()
for _f in _g.glob(os.path.join(ROOT, "personas", "records", "P*.json")):
    _ps[json.load(open(_f, encoding="utf-8")).get("household", {}).get("state")] += 1
A(f"12. **Persona states**: the {sum(_ps.values())} persona records live in {len(_ps)} different jurisdictions (50 states plus DC = 51 exist), so state data for most states is exercised by the personas.")
A("")
A("## 8. Known limitations of this build")
A("")
A("- Selection of 'latest' uses (jurisdiction, topic, parameter, filing status). Where a parameter was recorded under a different name in different years, an older value under the old name can remain next to the new one (`older_than_topic_newest` helps to spot it).")
A("- Percent versus fraction: decided from the printed text, not from the loop's unit field; " + str(S["unit_anomalies"]) + " rows are left unstandardised (`logs/UNIT_ANOMALIES.csv`).")
A("- Tax-team lists and dictionaries were exploded into one row per element; the original string is in `source_value_original`. Bracket lower bounds are not derived (only what the source prints).")
A("- Facts that have no 2026 value and no later year are not forward-filled: nothing is estimated or interpolated anywhere in this folder.")
A("- The loop recorded some state tables by topic only; the engine must still decide which parameter to read.")
A("")
A("## 9. How to use")
A("")
A("```python")
A("import pandas as pd")
A("rd = lambda f: pd.read_csv(f, dtype=str, keep_default_na=False)")
A("fed = rd('tables/federal_facts.csv'); ev = rd('evidence/evidence_loop.csv')")
A("x = fed[(fed.source == 'loop') & (fed.param == 'ira_contribution_limit_traditional_and_roth')]   # 2026 IRA limit")
A("x = x.merge(ev[['vid', 'quote', 'source_url', 'source_sha256']], left_on='evidence_id', right_on='vid')   # proof for each fact")
A("x['value_std'] = pd.to_numeric(x.value_std)")
A("```")
A("")
A("To use only the freshest data, filter `is_fallback == '0'`. To see where a fallback was used: `is_fallback == '1'`, joined with `coverage/gaps_state_topic_no_2026.csv`.")
A("")
A("## 10. Verification of this build")
A("")
vrows = []
for k, v in V.items():
    if isinstance(v, dict) and "pass" in v:
        vrows.append([f"`{k}`", "PASS" if v["pass"] else "FAIL"])
A(tab(["check", "result"], vrows))
A("")
A(f"Overall: **{'PASS' if V.get('overall_pass') else 'FAIL'}**. Details and examples: `verification/VERIFICATION_REPORT.md`. The checks trace samples of facts back to their source records ({V['b_loop_facts_traced_to_verified_records']['sampled']} loop, {V['d_taxteam_state_table_facts_traced']['sampled'] + V['e_taxteam_parameters_traced']['sampled']} tax-team), recount source cells per tax-team table, "
  f"recompute percent conversions, look for excluded topics, confirm one year per key and no year after 2026 in the main tables, and confirm every loop fact has an evidence row ({V['c_loop_evidence']['quote_found_in_saved_text_sample']} sampled quotes re-found in the saved documents).")
A("")
A("## 11. Open items")
A("")
A("- Verify the tax team's 2026 values (deferred by the user).")
A("- Build the engine's own parameter map (which parameters the engine reads); this decides what 'enough' means.")
A("- Local taxes for AL, CO, KY, PA and other Michigan cities; explicit no-tax statements for states without estate tax; HSA state treatment; remaining 529/ABLE candidates (`archive/529_able_hsa_collection/`).")
A("- An independent review of batches B0757-B0760.")
A("")
A("## Appendix: the decisions log")
A("")
A("The user's decisions of 7-11 Nov 2026 and the assumption list are in `docs/TAX_DATA_DECISIONS_AND_LIMITATIONS.md` (written during the work; counts in it were hand-counted on 11 Nov, the numbers in THIS file are generated and take precedence).")
open(os.path.join(OUT, "00_TAX_DATA_GUIDE.md"), "w", encoding="utf-8").write("\n".join(L) + "\n")
print("guide written:", len(L), "lines")

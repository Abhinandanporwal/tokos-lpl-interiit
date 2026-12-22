"""Persona x tax-data coverage (11 Nov 2026).

Reads  : personas/records/P01..P54.json (read only)
         TAX_DATA_STANDARD/coverage/coverage_state_topic.csv   (status per state x topic, both sources)
         TAX_DATA_STANDARD/tables/state_facts.csv, local_facts.csv (only to look up the named localities)
Writes : persona_data_coverage.csv   (one row per persona x state topic)
         persona_data_coverage_summary.md (the tables quoted in PERSONAS.md section 11)
Nothing in the records or in TAX_DATA_STANDARD is modified. Python 3, standard library only.
Run from this folder:  python build_persona_data_alignment.py
"""
import csv, glob, json, os, collections

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
REC = os.path.join(ROOT, "personas", "records")
TAX = os.path.join(ROOT, "TAX_DATA_STANDARD")

TOPICS = ["ST-01", "ST-02", "ST-03", "ST-04", "ST-05", "ST-06", "ST-07", "ST-08", "ST-09", "ST-10", "ST-11", "LOC-01"]
TITLE = {}


def rd(path):
    return list(csv.DictReader(open(path, encoding="utf-8-sig")))


recs = [json.load(open(f, encoding="utf-8")) for f in sorted(glob.glob(os.path.join(REC, "P[0-9][0-9].json")))]
cov = {}
for r in rd(os.path.join(TAX, "coverage", "coverage_state_topic.csv")):
    cov[(r["jurisdiction"], r["topic_id"])] = r
    TITLE[r["topic_id"]] = r["title"]

# LOC-01 trigger states in PARAMETERS.md Table 8 (the team's list)
LOCAL_STATES = ["AL", "CO", "DE", "IN", "IA", "KY", "MD", "MI", "MO", "NY", "OH", "OR", "PA"]

rows = []
for rec in recs:
    h = rec["household"]
    s = h["state"]
    for t in TOPICS:
        c = cov.get((s, t))
        if c is None:
            raise SystemExit("no coverage row for %s %s" % (s, t))
        rows.append({
            "persona_id": rec["persona_id"], "state": s, "topic_id": t,
            "status": c["status"], "loop_newest_year": c["loop_newest_year"], "loop_facts": c["loop_facts"],
            "taxteam_newest_year": c["taxteam_newest_year"], "taxteam_facts": c["taxteam_facts"],
        })
out_csv = os.path.join(HERE, "persona_data_coverage.csv")
with open(out_csv, "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
    w.writeheader()
    w.writerows(rows)

md = []
# Table A: status counts per topic over the 54 persona states
md.append("### Table A. State topics at the 54 personas' states (persona x topic cells)\n")
md.append("A cell is the persona's state and a topic. `2026` = some 2026 value is held (from either source); `fallback` = only an older year is held; `none` = nothing held. `2026 from loop` = the loop (verified) holds a 2026 value; `2026 only from tax team` = only the tax team's (unverified) file does.\n")
md.append("`none` does not always mean a gap: a state that has no such tax (for example no special investor surtax) also shows `none`, and the data cannot tell the two apart. For LOC-01 only the personas in the 13 trigger states of PARAMETERS.md Table 8 are counted (other states are assumed to have no local income tax).\n")
md.append("| Topic | 2026 | of which 2026 from loop | of which 2026 only from tax team | fallback | none |")
md.append("|---|---|---|---|---|---|")
for t in TOPICS:
    rs = [r for r in rows if r["topic_id"] == t and (t != "LOC-01" or r["state"] in LOCAL_STATES)]
    n26 = [r for r in rs if r["status"] == "2026"]
    from_loop = [r for r in n26 if r["loop_newest_year"] == "2026"]
    only_tt = [r for r in n26 if r["loop_newest_year"] != "2026"]
    fb = [r for r in rs if r["status"].startswith("fallback")]
    no = [r for r in rs if r["status"] == "none"]
    md.append("| %s %s | %d | %d | %d | %d | %d |" % (t, TITLE[t], len(n26), len(from_loop), len(only_tt), len(fb), len(no)))
md.append("")

# Table B: personas with at least one 'none' cell, by topic
md.append("### Table B. Persona x topic cells with no data at all\n")
md.append("| Topic | Personas (state) |")
md.append("|---|---|")
for t in TOPICS:
    nn = [r for r in rows if r["topic_id"] == t and r["status"] == "none" and (t != "LOC-01" or r["state"] in LOCAL_STATES)]
    if nn:
        md.append("| %s | %s |" % (t, ", ".join("%s (%s)" % (r["persona_id"], r["state"]) for r in nn)))
md.append("")

# Table C: local jurisdictions in the records
state_facts = rd(os.path.join(TAX, "tables", "state_facts.csv"))
local_facts = rd(os.path.join(TAX, "tables", "local_facts.csv"))


def has(stub_state, key):
    out = collections.Counter()
    for r in state_facts + local_facts:
        if r["topic_id"] == "LOC-01" and r["jurisdiction"].split(":")[0] == stub_state and key.lower() in (r["jurisdiction"] + " " + r["param"]).lower():
            out[(r["source"], r["tax_year"])] += 1
    return dict(out)


md.append("### Table C. Local income-tax data for the personas that name a locality, and for personas in trigger states without one\n")
md.append("| Persona | State | `local_jurisdiction` | Rows found (source, year: count) |")
md.append("|---|---|---|---|")
keymap = {"US-OR-MULTNOMAH": ("OR", "multnomah"), "US-PA-PHILADELPHIA": ("PA", "philadelphia"), "US-NY-NYC": ("NY", "new_york_city")}
for rec in recs:
    h = rec["household"]
    lj = h.get("local_jurisdiction")
    if lj:
        stt, key = keymap.get(lj, (h["state"], lj))
        res = has(stt, key)
        if lj == "US-NY-NYC":
            res = collections.Counter()
            for r in state_facts + local_facts:
                if r["topic_id"] == "LOC-01" and r["jurisdiction"] == "NY:New York City" or (r["topic_id"] == "LOC-01" and r["jurisdiction"] == "NY" and "new_york_city" in r["param"]):
                    res[(r["source"], r["tax_year"])] += 1
            res = dict(res)
        md.append("| %s | %s | %s | %s |" % (rec["persona_id"], h["state"], lj, "; ".join("%s %s: %d" % (k[0], k[1], v) for k, v in sorted(res.items())) or "none"))
md.append("")
md.append("| Trigger state | Personas there without a `local_jurisdiction` | LOC-01 rows held for the state (both tables) |")
md.append("|---|---|---|")
for s in LOCAL_STATES:
    ps = [r["persona_id"] for r in recs if r["household"]["state"] == s and not r["household"].get("local_jurisdiction")]
    n = collections.Counter()
    for r in state_facts + local_facts:
        if r["topic_id"] == "LOC-01" and r["jurisdiction"].split(":")[0] == s:
            n[r["source"]] += 1
    md.append("| %s | %s | %s |" % (s, ", ".join(ps) or "-", ", ".join("%s %d" % (k, v) for k, v in sorted(n.items())) or "none"))
md.append("")
with open(os.path.join(HERE, "persona_data_coverage_summary.md"), "w", encoding="utf-8") as f:
    f.write("\n".join(md))
print("\n".join(md))
print("rows written:", len(rows), "->", out_csv)

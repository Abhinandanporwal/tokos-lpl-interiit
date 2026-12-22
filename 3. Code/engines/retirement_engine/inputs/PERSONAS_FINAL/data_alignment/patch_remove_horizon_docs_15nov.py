"""15 Nov 2026 (latest): persona schema 0.10.0, part 3 of 3 (documents). Part 1 patches the 54 records, part 2 the schema, PERSONA_SCHEMA.md and the tests.
Edits PARAMETERS.md, PERSONAS.md, records/README.md and records/SUMMARY.md so that they no longer say the client is asked the age until which the money must last.
Dated history (change notes of 12 Nov, section 12 of PERSONAS.md, earlier version rows) is left as written; a superseding note is added.
Run with plain `python`. Every replacement asserts that its old text occurs exactly once."""
import os, re

PD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


def read(path):
    raw = open(path, "rb").read()
    return raw.decode("utf-8").replace("\r\n", "\n"), b"\r\n" in raw


def write(path, s, crlf):
    if crlf: s = s.replace("\n", "\r\n")
    open(path, "wb").write(s.encode("utf-8"))


def sub(s, o, n):
    assert s.count(o) == 1, (o[:90], s.count(o)); return s.replace(o, n)


def drop_column(s, header_cell):
    """Remove the column whose header cell is `header_cell` from every markdown table that has it."""
    out, i, L, dropped = [], 0, s.split("\n"), 0
    while i < len(L):
        l = L[i]
        if l.startswith("|") and ("| %s |" % header_cell) in l:
            cells = [c.strip() for c in l.strip().strip("|").split("|")]; k = cells.index(header_cell); n = len(cells)
            while i < len(L) and L[i].startswith("|"):
                c = L[i].strip().strip("|").split("|"); assert len(c) == n, (i, len(c), n)
                del c[k]; out.append("|" + "|".join(c) + "|"); i += 1
            dropped += 1
            continue
        out.append(l); i += 1
    assert dropped >= 1, header_cell
    return "\n".join(out), dropped


# ---------------- PARAMETERS.md ----------------
p = os.path.join(PD, "PARAMETERS.md"); s, crlf = read(p)
s = sub(s, "Version 0.9.0 (15 Nov, tax-engine additions, two disability fields and the education-credit years; the persona schema, its tests and the 54 records are on 0.9.0 too;",
        "Version 0.10.0 (15 Nov, tax-engine additions, two disability fields, the education-credit years, and the removal of the plan-until age question; the persona schema, its tests and the 54 records are on 0.10.0 too;")
L = s.split("\n")
i15 = next(i for i, l in enumerate(L) if l.startswith("**Change note, 15 Nov 2026 (what the tax engine table tests"))
note = ("**Change note, 15 Nov 2026, latest (plan-until age removed, version 0.10.0).** At the user's instruction the question that asked the client the age until which the money must last "
        "(`retirement.horizon_age`, Table 1 #11a, added 12 Nov) is removed: the client would not know it, and it is illogical. The field is deleted from the schema, the 54 records and their provenance; "
        "the old records no longer validate, so the label is 0.10.0. Nothing was lost: in every record the value equalled the primary's age plus the longer years-left of the household's `life_expectancy_age` values, "
        "so it was a derived synthetic value. The user's design replaces it: the engine reports the probability that the money lasts to ages such as 60, 70, 80, 90 and 100 (Monte Carlo or other price simulation); "
        "lasting is a consequence of the withdrawal rate the client chooses, not a goal. Those reporting ages belong to the engine; they are not stored in the records and not set as defaults. "
        "`retirement.checkpoint_ages` (ages at which outcomes are reported) stays and is empty in every record; reading it as the place for the probability reporting ages is my reading [Me, not confirmed]. "
        "`life_expectancy_age` is unchanged. The `derived.funded_ratio` definition no longer has an end age and stays to be agreed. The 12 Nov change note above is history.")
L.insert(i15 + 2, note); L.insert(i15 + 3, "")
s = "\n".join(L)
row54 = next(l for l in s.split("\n") if l.startswith("| 11a | **12 Nov** Plan-until age"))
s = sub(s, row54, "| ~~11a~~ | ~~**12 Nov** Plan-until age (the age until which the assets must last)~~ **REMOVED 15 Nov (0.10.0)** at the user's instruction: the client would not know it; the engine reports the probability that the money lasts to chosen ages instead | ~~`retirement.horizon_age`~~ | removed | - |")
s = sub(s, "| *(Plan-until age moved to Table 1, #11a, on 12 Nov 2026.)* | | | | |", "| *(Plan-until age: moved to Table 1, #11a, on 12 Nov 2026; removed from the persona on 15 Nov 2026, 0.10.0.)* | | | | |")
par228 = next(l for l in s.split("\n") if l.startswith("Life expectancy is the person's expected age at death; the plan-until age (Table 1, #11a"))
s = sub(s, par228, "Life expectancy is the person's expected age at death. There is no plan-until age (removed on 15 Nov 2026, 0.10.0): the client would not know it, and how long the money lasts is an output, not an answer (the engine reports the probability that it lasts to chosen ages). No age from the PS example is a default. For a couple each person has their own life expectancy, which matters for the years after the first death (see the survivor spending fraction in Table 2).")
lon = next(l for l in s.split("\n") if l.startswith("| Longevity | It supplies the default life expectancy."))
assert lon.endswith("|")
s = sub(s, lon, lon[:-1].rstrip() + " **15 Nov** [User]: no plan-until age is asked any more (the client would not know it); the engine reports the probability that the money lasts to ages such as 60, 70, 80, 90 and 100 by simulation, as a consequence of the withdrawal rate. The life expectancy stays as a per-person field. |")
s = sub(s, "schema label 0.9.0 (0.7.0: five new fields;", "schema label 0.10.0 (0.10.0: `retirement.horizon_age` removed with its provenance entry; 0.7.0: five new fields;")
write(p, s, crlf)

# ---------------- PERSONAS.md ----------------
p = os.path.join(PD, "PERSONAS.md"); s, crlf = read(p)
s = sub(s, "version 0.9.0 (bumped from 0.8.0 on 15 Nov 2026, later still:", "version 0.10.0 (bumped from 0.9.0 on 15 Nov 2026, latest: `retirement.horizon_age` removed, section 13; 0.9.0 was bumped from 0.8.0 on 15 Nov 2026, later still:")
s = sub(s, "plan-until age = the later of the household's life-expectancy ages in the primary's age (Table 3), no reporting ages set", "no plan-until age (removed 15 Nov 2026), no reporting ages set")
s = sub(s, " The plan-until age (row 29) is taken from it", "")
r29 = next(l for l in s.split("\n") if l.startswith("| 29  | Plan-until age and reporting ages"))
s = sub(s, r29, "| 29  | Plan-until age and reporting ages | **Removed 15 Nov 2026 (schema 0.10.0).** There is no plan-until age: the client would not know it, and the engine reports the probability that the money lasts to chosen ages. Reporting ages (`retirement.checkpoint_ages`) stay empty in every persona. The text of 12 Nov in section 12.5 is history; see section 13 |")
op = next(l for l in s.split("\n") if l.startswith("- Whether the client-given plan-until age should replace the NCHS life-expectancy default"))
s = sub(s, op, "- ~~Whether the client-given plan-until age should replace the NCHS life-expectancy default (row 24) and the null plan-until age (row 29).~~ Resolved 15 Nov 2026: there is no plan-until age (section 13).")
s, d1 = drop_column(s, "Plan-until age")
s = s.rstrip("\n") + "\n\n" + (
    "## 13. Plan-until age removed (15 Nov 2026, schema 0.10.0)\n\n"
    "At the user's instruction the question that asked the client the age until which the money must last is removed (the client would not know it; it is illogical). "
    "The engine instead reports the probability that the money lasts to ages such as 60, 70, 80, 90 and 100 (Monte Carlo or other price simulation); lasting is a consequence of the withdrawal rate the client chooses, not a goal. "
    "Those reporting ages belong to the engine and are not stored in the records or set as defaults.\n\n"
    "- Records: `retirement.horizon_age` and its provenance entry (synthetic, low confidence) were removed from the 54 records by `data_alignment/patch_remove_horizon_age_15nov.py` (backup outside the project). "
    "Before deleting, the script proved the value was derived: it equalled the primary's age plus the longer years-left of the household's `life_expectancy_age` values in all 54 records (tolerance 0.3 year). "
    "Every other leaf is identical (provenance compared as an ordered list), `unknown_fields` are identical, `all_personas.json` equals the 54 records.\n"
    "- Schema 0.10.0: `persona.schema.json`, `PERSONA_SCHEMA.md` and the tests (27; the plan-until test now checks that a record carrying `horizon_age` is rejected) by `data_alignment/patch_remove_horizon_schema_15nov.py`; documents by `data_alignment/patch_remove_horizon_docs_15nov.py`.\n"
    "- The plan-until age column was removed from the per-persona tables here and in `records/SUMMARY.md`. `data_alignment/regen_doc_tables_12nov.py` would add it back and is historical.\n"
    "- Unchanged: `life_expectancy_age` (the client's own estimate or a documented public life-table default); it is the same kind of question and is listed in the report for the user to decide. `retirement.checkpoint_ages` stays (empty everywhere); that it is the place for the probability reporting ages is my reading [Me, not confirmed].\n")
write(p, s, crlf)

# ---------------- records/README.md and SUMMARY.md ----------------
p = os.path.join(PD, "records", "README.md"); s, crlf = read(p)
s = sub(s, "**15 Nov 2026 (later still) update: schema label 0.9.0**", "**15 Nov 2026 (latest) update: schema label 0.10.0**: `retirement.horizon_age` and its provenance entry removed from every record by `data_alignment/patch_remove_horizon_age_15nov.py`; every other leaf unchanged. **15 Nov 2026 (later still) update: schema label 0.9.0**")
s = sub(s, "every record has a plan-until age;", "no record has a plan-until age (removed on 15 Nov 2026);")
s = sub(s, "plan-until age is null and reporting ages are empty in every record", "there is no plan-until age (removed on 15 Nov 2026) and reporting ages are empty in every record")
write(p, s, crlf)
p = os.path.join(PD, "records", "SUMMARY.md"); s, crlf = read(p)
s = sub(s, "(schema 0.9.0 since 15 Nov, later still:", "(schema 0.10.0 since 15 Nov, latest: `retirement.horizon_age` removed; 0.9.0 since 15 Nov, later still:")
s = sub(s, " Plan-until age = the later of the household's life-expectancy ages, in the primary's age (for a couple the spouse's life expectancy plus the age gap).", "")
s, d2 = drop_column(s, "Plan-until age")
write(p, s, crlf)

# ---------------- historical marker on the regeneration script ----------------
p = os.path.join(PD, "data_alignment", "regen_doc_tables_12nov.py"); s, crlf = read(p)
if not s.startswith("# HISTORICAL"):
    s = "# HISTORICAL (15 Nov 2026): this script writes a plan-until age column that was removed in schema 0.10.0 (see patch_remove_horizon_docs_15nov.py). Do not rerun it on the current records.\n" + s
    write(p, s, crlf)
print("persona documents patched; tables with the column dropped: PERSONAS.md", d1, "SUMMARY.md", d2)

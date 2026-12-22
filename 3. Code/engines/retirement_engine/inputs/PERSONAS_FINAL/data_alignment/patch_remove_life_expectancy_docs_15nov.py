"""15 Nov 2026 (after the plan-until age removal): persona schema 0.11.0, part 3 of 3 (documents). Edits PARAMETERS.md, PERSONAS.md, records/README.md and records/SUMMARY.md
so that they no longer say the client (or the persona) carries a life expectancy. Dated history rows and notes are left as written and a new 0.11.0 note is added.
Every replacement asserts that its old text occurs exactly once. Run with plain `python`."""
import os

PD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


def read(path):
    raw = open(path, "rb").read()
    return raw.decode("utf-8").replace("\r\n", "\n"), b"\r\n" in raw


def write(path, s, crlf):
    if crlf: s = s.replace("\n", "\r\n")
    open(path, "wb").write(s.encode("utf-8"))


def sub(s, o, n):
    assert s.count(o) == 1, (o[:90], s.count(o)); return s.replace(o, n)


def line_starting(s, start):
    c = [l for l in s.split("\n") if l.startswith(start)]; assert len(c) == 1, (start, len(c)); return c[0]


def drop_column(s, header_cell):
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
s = sub(s, "Version 0.10.0 (15 Nov, tax-engine additions, two disability fields, the education-credit years, and the removal of the plan-until age question; the persona schema, its tests and the 54 records are on 0.10.0 too;",
        "Version 0.11.0 (15 Nov, tax-engine additions, two disability fields, the education-credit years, and the removal of the plan-until age question and of the per-person life expectancy; the persona schema, its tests and the 54 records are on 0.11.0 too;")
L = s.split("\n")
i17 = next(i for i, l in enumerate(L) if l.startswith("**Change note, 15 Nov 2026, latest (plan-until age removed, version 0.10.0)."))
note = ("**Change note, 15 Nov 2026 (life expectancy removed, version 0.11.0).** At the user's instruction the per-person life expectancy "
        "(`household.primary.life_expectancy_age`, `household.spouse.life_expectancy_age`, Table 11) is removed as well, because a client may not know it. "
        "It is deleted from the schema, from the 54 records (89 values) and from their 89 provenance entries; the old records no longer validate, so the label is 0.11.0. "
        "It was never a client answer in the records: all 89 values were one public life-table default (NCHS 2024, medium confidence). "
        "The validator rule 'life expectancy above the current age' goes with it. `flags.short_life_expectancy` (the client is disabled or terminally ill) is a different field and stays. "
        "`retirement.checkpoint_ages` stays exactly as it is (the user confirmed). With no life expectancy the persona holds no input for when a first death happens, so the survivor spending fraction (Table 2) "
        "has no timing input from the persona: this is left open for the engine loop. The 12 Nov and the 0.10.0 notes above are history.")
L.insert(i17 + 2, note); L.insert(i17 + 3, "")
s = "\n".join(L)
row = line_starting(s, "| Life expectancy (expected age at death), per person |")
s = sub(s, row, "| ~~Life expectancy (expected age at death), per person~~ **REMOVED 15 Nov (0.11.0)** at the user's instruction: a client may not know it | ~~`household.primary.life_expectancy_age`, `household.spouse.life_expectancy_age`~~ | removed | - | - |")
par = line_starting(s, "Life expectancy is the person's expected age at death. There is no plan-until age")
s = sub(s, par, "There is no plan-until age (removed on 15 Nov 2026, 0.10.0) and no per-person life expectancy (removed on 15 Nov 2026, 0.11.0): the client would not know either, and how long the money lasts is an output, not an answer (the engine reports the probability that it lasts to chosen ages). No age from the PS example is a default. With no life expectancy the persona holds no input for the years after a first death (see the survivor spending fraction in Table 2); that is open for the engine loop.")
lon = line_starting(s, "| Longevity | It supplies the default life expectancy.")
assert lon.endswith("The life expectancy stays as a per-person field. |")
s = sub(s, lon, lon[:-len("The life expectancy stays as a per-person field. |")] + "**15 Nov (0.11.0)** [User]: the per-person life expectancy is removed too (a client may not know it); the persona carries no longevity input at all. How long people live is the engine's matter (its simulation); open for the engine loop. |")
write(p, s, crlf)

# ---------------- PERSONAS.md ----------------
p = os.path.join(PD, "PERSONAS.md"); s, crlf = read(p)
s = sub(s, "version 0.10.0 (bumped from 0.9.0 on 15 Nov 2026, latest: `retirement.horizon_age` removed, section 13;", "version 0.11.0 (bumped from 0.10.0 on 15 Nov 2026, latest: `life_expectancy_age` removed, section 14; 0.10.0 was bumped from 0.9.0 on 15 Nov 2026: `retirement.horizon_age` removed, section 13;")
s = sub(s, "### Table 3. Risk, liquidity, life expectancy and extras", "### Table 3. Risk, liquidity and extras (the life expectancy column was removed on 15 Nov 2026)")
s, d1 = drop_column(s, "Life expectancy age P / S")
s = sub(s, "NCHS United States Life Tables, 2024 (NVSR vol. 75 no. 5, 25 Aug 2026), Table 1, total population (for life expectancy); ", "")
s = sub(s, "retirement age, life expectancy and the defaults.", "retirement age and the defaults.")
s = sub(s, "retired people have a retirement age at or below their current age; separation age not above current age; life expectancy above current age; supported-until", "retired people have a retirement age at or below their current age; separation age not above current age; supported-until")
r24 = line_starting(s, "| 24  | Life expectancy")
s = sub(s, r24, "| 24  | Life expectancy | **Removed 15 Nov 2026 (schema 0.11.0).** There is no per-person life expectancy any more: a client may not know it, and all 89 values were one public life-table default, not client answers. The text of 7 to 12 Nov in the sections below is history; see section 14 |")
b13 = line_starting(s, "- Unchanged: `life_expectancy_age`")
s = sub(s, b13, "- `life_expectancy_age` was unchanged in 0.10.0 and removed in 0.11.0 (section 14). `retirement.checkpoint_ages` stays (empty everywhere); that it is the place for the probability reporting ages was my reading and the user confirmed keeping it as it is.")
s = s.rstrip("\n") + "\n\n" + (
    "## 14. Life expectancy removed (15 Nov 2026, schema 0.11.0)\n\n"
    "At the user's instruction the per-person life expectancy (`household.primary.life_expectancy_age`, `household.spouse.life_expectancy_age`) is removed as well: a client may not know it. "
    "The 12 Nov and earlier text about it (row 24, the NCHS life table, the 7 Nov build notes, section 12.5) is history.\n\n"
    "- Records: the 89 values (54 primaries, 35 spouses) and their 89 provenance entries were removed by `data_alignment/patch_remove_life_expectancy_15nov.py` (backup outside the project). "
    "All 89 entries recorded one public default (NCHS United States Life Tables 2024, research benchmark, medium confidence), so no client-given value was lost. "
    "Every other leaf, `unknown_fields` and `flags` are identical (provenance compared as an ordered list); `all_personas.json` equals the 54 records.\n"
    "- Schema 0.11.0, tests (29, two new: a person carrying the field is rejected, and `flags.short_life_expectancy` stays valid) and documents by `data_alignment/patch_remove_life_expectancy_schema_15nov.py` and `patch_remove_life_expectancy_docs_15nov.py`. "
    "The Life expectancy column was removed from Table 3 here and from `records/SUMMARY.md`; the validator rule 'life expectancy above current age' was dropped.\n"
    "- Unchanged: `flags.short_life_expectancy` (disabled or terminally ill; a different question), `retirement.checkpoint_ages` (the user confirmed keeping it), the survivor spending fraction. "
    "With no life expectancy the persona holds no input for when a first death happens; that is open for the engine loop. The `derived.funded_ratio` definition is open (it needs the end age that no longer exists).\n")
write(p, s, crlf)

# ---------------- records/README.md and SUMMARY.md ----------------
p = os.path.join(PD, "records", "README.md"); s, crlf = read(p)
s = sub(s, "**15 Nov 2026 (latest) update: schema label 0.10.0**:", "**15 Nov 2026 (latest) update: schema label 0.11.0**: `life_expectancy_age` (89 values) and its 89 provenance entries removed from the records by `data_alignment/patch_remove_life_expectancy_15nov.py`; every other leaf unchanged. **15 Nov 2026 (earlier) update: schema label 0.10.0**:")
s = sub(s, "separation age not above current age, life expectancy above current age, supported-until", "separation age not above current age, supported-until")
s = sub(s, "| 18 | Life expectancy (new field, Table 11):", "| 18 | **Removed 15 Nov 2026 (schema 0.11.0): the field no longer exists.** Earlier text: life expectancy (new field, Table 11):")
write(p, s, crlf)
p = os.path.join(PD, "records", "SUMMARY.md"); s, crlf = read(p)
s = sub(s, "(schema 0.10.0 since 15 Nov, latest: `retirement.horizon_age` removed;", "(schema 0.11.0 since 15 Nov, latest: `life_expectancy_age` removed; 0.10.0 since 15 Nov: `retirement.horizon_age` removed;")
s = sub(s, " Life expectancy = current age + expectation of life from the NCHS 2024 US life table (total population).", "")
s, d2 = drop_column(s, "Life expectancy age (P / S)")
write(p, s, crlf)
print("persona documents patched; tables with the column dropped: PERSONAS.md", d1, "SUMMARY.md", d2)

"""NOTE (15 Nov 2026, same task, after review): run this script and then patch_spouse_sole_beneficiary_fix_15nov.py. The fix script corrects two things written below: record P15 names a child as its
beneficiary, so its false is a fact and it carries no pointer (34 records, not 35), and the scope wording 'the primary person's accounts / IRAs' was not supported by the files (the field is a household-level yes/no
of the estate, giving and legacy group; it does not say whose accounts). The text below is the first version.
15 Nov 2026 (latest): the user asked for one field for the sole-beneficiary condition of the Joint and Last Survivor Table (Table II of IRS Publication 590-B, Table 3 of 26 CFR 1.401(a)(9)-9).
I had missed that the persona already holds `estate_and_giving.spouse_is_sole_beneficiary` (boolean, default false in all 54 records); the user chose to REUSE it. So: no new field, no version change (schema 0.12.0).
What this script does:
  * schema: the field gets a description (what it means and how the engine reads it); PERSONA_SCHEMA.md JSON block synced; a change-log row (no version bump);
  * records: for the 35 records with a spouse the default `false` is not a client answer, so `/estate_and_giving/spouse_is_sole_beneficiary` is appended to `unknown_fields` (for a person with no spouse
    `false` is simply true, so the 19 single or head-of-household records are untouched); nothing else in any record changes (asserted before writing);
  * tests: a guard that the description names the Joint and Last Survivor Table, and one that the 35 couples list the pointer and the others do not;
  * documents: PARAMETERS.md (row and change note), PERSONAS.md and records/SUMMARY.md ('Fields unknown' +1 for the 35 couples), records/README.md and PERSONAS.md section 6 (range 8 to 50), PERSONAS.md section 16.
Run with plain `python`."""
import copy, json, os, re

PD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
REC = os.path.join(PD, "records")
PTR = "/estate_and_giving/spouse_is_sole_beneficiary"
DESC = ("True when the primary person's spouse is the sole beneficiary of the person's IRAs. Together with the spouse being more than 10 years younger (from the two dates of birth) it decides whether the Joint and Last Survivor "
        "Table is used for the required distribution. false is the default and, for a record that lists this path in `unknown_fields`, stands for 'not known': the engine must not read it as a client answer. "
        "It describes the primary person's accounts; the beneficiary of the spouse's own IRAs is not asked. Which table the engine uses when the fact is unknown is left for the engine loop.")


def read(path):
    raw = open(path, "rb").read()
    return raw.decode("utf-8").replace("\r\n", "\n"), b"\r\n" in raw


def write(path, s, crlf):
    if crlf: s = s.replace("\n", "\r\n")
    open(path, "wb").write(s.encode("utf-8"))


def dump(o): return json.dumps(o, indent=1, ensure_ascii=False)


def sub(s, o, n):
    assert s.count(o) == 1, (o[:90], s.count(o)); return s.replace(o, n)


def line_starting(s, start):
    c = [l for l in s.split("\n") if l.startswith(start)]; assert len(c) == 1, (start, len(c)); return c[0]


# ---------------- records (proof first) ----------------
files = [os.path.join(REC, "P%02d.json" % i) for i in range(1, 55)]; allf = os.path.join(REC, "all_personas.json")
old = {}
for f in files + [allf]:
    s, crlf = read(f); assert crlf and dump(json.loads(s)) == s, f; old[f] = json.loads(s)
assert old[allf] == [old[f] for f in files]
new = {}
for f in files:
    r = copy.deepcopy(old[f]); assert r["schema_version"] == "0.12.0" and r["estate_and_giving"]["spouse_is_sole_beneficiary"] is False and PTR not in r["unknown_fields"]
    if r["household"]["spouse"] is not None: r["unknown_fields"].append(PTR)
    new[f] = r
couples = [f for f in files if old[f]["household"]["spouse"] is not None]; assert len(couples) == 35
for f in files:
    a, b = old[f], new[f]
    assert {k: v for k, v in a.items() if k != "unknown_fields"} == {k: v for k, v in b.items() if k != "unknown_fields"}, f
    assert b["unknown_fields"][:len(a["unknown_fields"])] == a["unknown_fields"] and len(b["unknown_fields"]) - len(a["unknown_fields"]) == (1 if f in couples else 0), f
for f in files: write(f, dump(new[f]), True)
write(allf, dump([new[f] for f in files]), True)
assert json.loads(read(allf)[0]) == [json.loads(read(f)[0]) for f in files]
cnt = {new[f]["persona_id"]: len(new[f]["unknown_fields"]) for f in files}; cpl = {new[f]["persona_id"] for f in couples}
print("records: pointer appended in %d records with a spouse; every other leaf identical; unknown_fields now %d to %d per record" % (len(couples), min(cnt.values()), max(cnt.values())))

# ---------------- schema ----------------
p = os.path.join(PD, "schema", "persona.schema.json"); s, crlf = read(p); S = json.loads(s)
assert json.dumps(S, indent=2, ensure_ascii=False) + "\n" == s
fld = S["properties"]["estate_and_giving"]["properties"]["spouse_is_sole_beneficiary"]; assert fld == {"type": "boolean"}; fld["description"] = DESC
text = json.dumps(S, indent=2, ensure_ascii=False); write(p, text + "\n", crlf)
p = os.path.join(PD, "PERSONA_SCHEMA.md"); s, crlf = read(p)
m = re.search(r"```json\n(.*?)\n```", s, re.S); s = s[:m.start(1)] + text + s[m.end(1):]
s = s.rstrip("\n") + "\n" + ("| 15 Nov (0.12.0, no version change) | **`estate_and_giving.spouse_is_sole_beneficiary` is reused as the sole-beneficiary input of the Joint and Last Survivor Table (the user chose to reuse it; I had wrongly said no field carried it).** The field existed (boolean, default false in all 54 records) without a description; it now has one (schema file and block above): true when the primary person's spouse is the sole beneficiary of the person's IRAs, which together with the spouse being more than 10 years younger (from the two dates of birth) decides whether Table II of Publication 590-B (Table 3 of 26 CFR 1.401(a)(9)-9) is used. No field was added and no record value changed; the label stays 0.12.0. For the 35 records with a spouse the default false is not a client answer, so the path was appended to `unknown_fields` (`data_alignment/patch_spouse_sole_beneficiary_15nov.py`, backup outside the project); the 19 records without a spouse are untouched. Limit: it describes the primary person's accounts; the beneficiary of the spouse's own IRAs is not asked. Which table the engine uses when the fact is unknown is left for the engine loop. |") + "\n"
write(p, s, crlf)

# ---------------- tests ----------------
p = os.path.join(PD, "tests", "test_schema.py"); s, crlf = read(p)
s = sub(s, "class SyncTests(unittest.TestCase):", '''class SoleBeneficiaryFieldTests(unittest.TestCase):
    """15 Nov 2026: `estate_and_giving.spouse_is_sole_beneficiary` is the sole-beneficiary input of the Joint and Last Survivor Table; it is a required boolean with a description,
    and the records of couples list it as unknown (the default false is not a client answer)."""

    def test_boolean_required_and_described(self):
        d = fixture_couple(); self.assertEqual(errors(d), [])
        d["estate_and_giving"]["spouse_is_sole_beneficiary"] = True; self.assertEqual(errors(d), [])
        for bad in ("yes", None, 1):
            d = fixture_couple(); d["estate_and_giving"]["spouse_is_sole_beneficiary"] = bad; self.assertTrue(errors(d), bad)
        d = fixture_couple(); d["estate_and_giving"].pop("spouse_is_sole_beneficiary"); self.assertTrue(errors(d))
        desc = SCHEMA["properties"]["estate_and_giving"]["properties"]["spouse_is_sole_beneficiary"]["description"]
        self.assertIn("Joint and Last Survivor Table", desc); self.assertIn("unknown_fields", desc)

    def test_couples_list_it_as_unknown(self):
        import glob, os
        n = 0
        for f in sorted(glob.glob(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "records", "P[0-9][0-9].json"))):
            r = json.load(open(f, encoding="utf-8")); has = "/estate_and_giving/spouse_is_sole_beneficiary" in r["unknown_fields"]
            self.assertEqual(has, r["household"]["spouse"] is not None, r["persona_id"]); n += has
        self.assertEqual(n, 35)


class SyncTests(unittest.TestCase):''')
write(p, s, crlf)
print("schema, PERSONA_SCHEMA.md, tests written")

# ---------------- persona documents ----------------
def bump_column(s, header_cell, couples_ids):
    out, i, L, done = [], 0, s.split("\n"), 0
    while i < len(L):
        l = L[i]
        if l.startswith("|") and ("| %s |" % header_cell) in l:
            k = [c.strip() for c in l.strip().strip("|").split("|")].index(header_cell)
            while i < len(L) and L[i].startswith("|"):
                c = L[i].strip().strip("|").split("|")
                if c[0].strip() in cnt:
                    pid = c[0].strip(); want = cnt[pid]; have = int(c[k].strip())
                    assert have == want - (1 if pid in couples_ids else 0), (pid, have, want)
                    if pid in couples_ids: c[k] = " %d " % want; done += 1
                    L[i] = "|" + "|".join(c) + "|"
                i += 1
            out = L; break
        i += 1
    assert done == 35, done
    return "\n".join(L)


p = os.path.join(PD, "PARAMETERS.md"); s, crlf = read(p)
row = line_starting(s, "| Primary beneficiary relationship and age; spouse is sole beneficiary |")
c = [x for x in row.strip().strip("|").split("|")]; assert len(c) == 5, len(c)
c[3] = c[3].rstrip() + "; for `spouse_is_sole_beneficiary` the person has a spouse "; c[4] = c[4].rstrip() + " (the boolean is listed in `unknown_fields` for a person with a spouse) "
c[0] = c[0].rstrip() + " (15 Nov: `spouse_is_sole_beneficiary` = the primary person's spouse is the sole beneficiary of the person's IRAs; with the two birth dates it decides whether the Joint and Last Survivor Table is used) "
s = sub(s, row, "|" + "|".join(c) + "|")
L = s.split("\n"); i = next(k for k, l in enumerate(L) if l.startswith("**Change note, 15 Nov 2026 (funded ratio and label removed, version 0.12.0)."))
L.insert(i + 2, ("**Change note, 15 Nov 2026 (sole-beneficiary input of Table II; no version change).** The user asked for one field that says whether the spouse is the sole beneficiary of the owner's IRAs (the condition, with the spouse being more than 10 years younger, for the Joint and Last Survivor Table of the required-distribution tables). "
                 "The persona already had `estate_and_giving.spouse_is_sole_beneficiary` (default false in all 54 records); I had missed it. The user chose to reuse it: no field was added and no value changed; the schema now describes it, and for the 35 records with a spouse the default false is listed in `unknown_fields` (it is not a client answer). "
                 "It describes the primary person's accounts only. What the engine does when the fact is unknown is left for the engine loop."))
L.insert(i + 3, ""); s = "\n".join(L)
s = sub(s, "Thirteen candidate facts (eleven added, one not asked, one already covered)", "Fourteen candidate facts (eleven added, one not asked, two already covered)")
write(p, s, crlf)

p = os.path.join(PD, "PERSONAS.md"); s, crlf = read(p)
s = bump_column(s, "Fields unknown", cpl)
s = sub(s, "Each record lists 8 to 49 fields in `unknown_fields` (8 to 47 before the update of 15 Nov,", "Each record lists 8 to 50 fields in `unknown_fields` (8 to 49 before the 35 couples gained the sole-beneficiary pointer on 15 Nov, latest; 8 to 47 before the update of 15 Nov,")
s = s.rstrip("\n") + "\n\n" + (
    "## 16. Sole-beneficiary input of the Joint and Last Survivor Table (15 Nov 2026, schema 0.12.0, no version change)\n\n"
    "The user asked for one field for the sole-beneficiary condition of the Joint and Last Survivor Table (Table II of Publication 590-B; Table 3 of 26 CFR 1.401(a)(9)-9). The persona already had `estate_and_giving.spouse_is_sole_beneficiary` (boolean, default false in all 54 records); I had missed it. The user chose to reuse it.\n\n"
    "- Schema: the field has a description now (primary person's spouse is the sole beneficiary of the person's IRAs; with the two dates of birth it decides whether the table is used; a flagged false is not a client answer). No field added; no value changed.\n"
    "- Records: the pointer was appended to `unknown_fields` in the 35 records with a spouse (the default false is not an answer); the 19 records without a spouse are untouched. `data_alignment/patch_spouse_sole_beneficiary_15nov.py`; the 'Fields unknown' column above and in `records/SUMMARY.md` went up by one for those 35.\n"
    "- Limit: the field covers the primary person's accounts; the beneficiary of the spouse's own IRAs is not asked. What the engine does when the fact is unknown is for the engine loop.\n")
write(p, s, crlf)
p = os.path.join(PD, "records", "SUMMARY.md"); s, crlf = read(p); s = bump_column(s, "Unknown fields", cpl)
s = sub(s, "(schema 0.12.0 since 15 Nov, latest:", "(schema 0.12.0 since 15 Nov, latest after it: the sole-beneficiary pointer in `unknown_fields` for the 35 couples; schema 0.12.0 changes:"); write(p, s, crlf)
p = os.path.join(PD, "records", "README.md"); s, crlf = read(p)
s = sub(s, "Each record lists 8 to 49 fields in `unknown_fields` (8 to 47 before the update of 15 Nov,", "Each record lists 8 to 50 fields in `unknown_fields` (8 to 49 before the 35 couples gained the sole-beneficiary pointer on 15 Nov, latest; 8 to 47 before the update of 15 Nov,")
s = sub(s, "**15 Nov 2026 (latest) update: schema label 0.12.0**:", "**15 Nov 2026 (latest, no version change): `/estate_and_giving/spouse_is_sole_beneficiary` appended to `unknown_fields` in the 35 records with a spouse by `data_alignment/patch_spouse_sole_beneficiary_15nov.py`; no value changed.** **15 Nov 2026 (earlier) update: schema label 0.12.0**:")
write(p, s, crlf)
print("persona documents patched")

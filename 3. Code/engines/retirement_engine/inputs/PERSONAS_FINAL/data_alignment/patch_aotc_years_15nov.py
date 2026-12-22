"""15 Nov 2026 (later still): persona schema 0.8.0 -> 0.9.0, at the user's instruction ("add it") for the education-credit years question.
New required field (every record keeps the same shape):
  household.primary / spouse .aotc_years_claimed             integer 0-4: tax years in which the American Opportunity Credit was already claimed for this person as a student
  household.dependents[].aotc_years_claimed                  integer 0-4: the same for a dependant
The credit is limited to four tax years per student (26 U.S.C. 25A(b)(2)); the engine table holds the credit amounts and phase-outs (96 education rows, e.g. `aotc_max_credit`, `aotc_expense_cap_full_rate`)
but NOT the four-year limit as a row: that limit is statute text the engine implements and lists as simplified until a statute record is added to the table.
Values in the 54 records: 0 for everyone (no persona carries the fact); unknown_fields unchanged (default, same convention as `is_blind`).
Run with plain `python`. Leaf-by-leaf proof at the end."""
import copy, json, os, re

PD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
REC = os.path.join(PD, "records")


def read(path):
    raw = open(path, "rb").read()
    return raw.decode("utf-8").replace("\r\n", "\n"), b"\r\n" in raw


def write(path, s, crlf):
    if crlf: s = s.replace("\n", "\r\n")
    open(path, "wb").write(s.encode("utf-8"))


def dump(o): return json.dumps(o, indent=1, ensure_ascii=False)


def flat(o, p=""):
    if isinstance(o, dict):
        for k, v in o.items(): yield from flat(v, p + "/" + k)
    elif isinstance(o, list):
        if not o: yield p, []
        for i, v in enumerate(o): yield from flat(v, p + "/" + str(i))
    else:
        yield p, o


def patch_record(r):
    r = copy.deepcopy(r); r["schema_version"] = "0.9.0"
    for who in ("primary", "spouse"):
        if r["household"][who] is not None: r["household"][who]["aotc_years_claimed"] = 0
    for d in r["household"]["dependents"]: d["aotc_years_claimed"] = 0
    return r


files = [os.path.join(REC, "P%02d.json" % i) for i in range(1, 55)]
allf = os.path.join(REC, "all_personas.json")
old = {}
for f in files + [allf]:
    s, crlf = read(f)
    assert crlf and dump(json.loads(s)) == s, "unexpected format " + f
    old[f] = json.loads(s)
    assert (old[f]["schema_version"] if f != allf else old[f][0]["schema_version"]) == "0.8.0"
new = {f: patch_record(old[f]) for f in files}
for f in files: write(f, dump(new[f]), True)
write(allf, dump([new[f] for f in files]), True)
added = {}
for f in files:
    a, b = dict(flat(old[f])), dict(flat(new[f]))
    for k in set(a) | set(b):
        if a.get(k, "<absent>") != b.get(k, "<absent>"):
            kk = re.sub(r"/dependents/\d+/", "/dependents/N/", k).replace("/spouse/", "/PERSON/").replace("/primary/", "/PERSON/")
            added[kk] = added.get(kk, 0) + 1
    assert all(a[k] == b[k] for k in a if k != "/schema_version"), f
    assert new[f]["unknown_fields"] == old[f]["unknown_fields"]
print("changed or added leaf kinds:", added)
assert set(added) == {"/schema_version", "/household/PERSON/aotc_years_claimed", "/household/dependents/N/aotc_years_claimed"}
print("records patched; every old leaf identical; unknown_fields identical")

p = os.path.join(PD, "schema", "persona.schema.json")
s, crlf = read(p); S = json.loads(s)
assert json.dumps(S, indent=2, ensure_ascii=False) + "\n" == s
fld = {"type": "integer", "minimum": 0, "maximum": 4, "description": "Tax years in which the American Opportunity Credit was already claimed for this student (the credit is limited to four tax years per student); 0 if none or not a student."}
person = S["$defs"]["person"]; person["properties"]["aotc_years_claimed"] = fld; person["required"].append("aotc_years_claimed")
dep = S["properties"]["household"]["properties"]["dependents"]["items"]; dep["properties"]["aotc_years_claimed"] = fld; dep["required"].append("aotc_years_claimed")
assert S["properties"]["schema_version"]["const"] == "0.8.0"; S["properties"]["schema_version"]["const"] = "0.9.0"
S["title"] = S["title"].replace("schema 0.8.0", "schema 0.9.0")
text = json.dumps(S, indent=2, ensure_ascii=False)
write(p, text + "\n", crlf)
p = os.path.join(PD, "PERSONA_SCHEMA.md")
s, crlf = read(p)
m = re.search(r"```json\n(.*?)\n```", s, re.S); s = s[:m.start(1)] + text + s[m.end(1):]
for o, n in (("Schema version 0.8.0. One persona", "Schema version 0.9.0. One persona"), ("| `schema_version` | `0.8.0` |", "| `schema_version` | `0.9.0` |")):
    assert s.count(o) == 1, o; s = s.replace(o, n)
s = s.rstrip("\n") + "\n" + ("| 15 Nov (later still) | **Version label bumped from 0.8.0 to 0.9.0 (the user: \"add it\", for the education-credit years question).** One required field, `aotc_years_claimed` (integer 0-4), on each person and each dependant: the tax years in which the American Opportunity Credit was already claimed for that student (the credit is limited to four tax years per student, 26 U.S.C. 25A(b)(2)). The engine table holds the credit amounts and phase-outs (96 education rows) but not the four-year limit as a row; the engine implements it from the statute and lists it as simplified until a statute record is added. The 54 records were patched by script (`data_alignment/patch_aotc_years_15nov.py`, backup outside the project): 0 for every person and dependant, no `unknown_fields` change, every old leaf identical. The exact field is [Me, recommended; not confirmed]. |") + "\n"
write(p, s, crlf)
p = os.path.join(PD, "tests", "test_schema.py")
s, crlf = read(p)
def sub(s, o, n):
    assert s.count(o) == 1, (o[:70], s.count(o)); return s.replace(o, n)
s = sub(s, "(schema 0.8.0; synced with PERSONA_SCHEMA.md on 15 Nov 2026)", "(schema 0.9.0; synced with PERSONA_SCHEMA.md on 15 Nov 2026)")
s = sub(s, '"schema_version": "0.8.0",', '"schema_version": "0.9.0",')
s = sub(s, '        "disabled_for_state_purposes": False,\n', '        "disabled_for_state_purposes": False,\n        "aotc_years_claimed": 0,\n')
s = sub(s, '            "custody_nights_per_year": None}', '            "custody_nights_per_year": None, "aotc_years_claimed": 0}')
s = sub(s, "class SyncTests(unittest.TestCase):", '''class AotcYearsTests(unittest.TestCase):
    """The education-credit years field added on 15 Nov 2026 (schema 0.9.0)."""

    def test_required_on_person_and_dependant(self):
        d = fixture_couple(); d["household"]["dependents"] = [dependant()]
        self.assertEqual(errors(d), [])
        d["household"]["primary"].pop("aotc_years_claimed"); self.assertTrue(errors(d))
        d = fixture_couple(); d["household"]["dependents"] = [dependant()]; d["household"]["dependents"][0].pop("aotc_years_claimed"); self.assertTrue(errors(d))

    def test_range(self):
        for v in (-1, 5, 1.5, "2"):
            d = fixture_couple(); d["household"]["primary"]["aotc_years_claimed"] = v; self.assertTrue(errors(d), v)
        for v in (0, 4):
            d = fixture_couple(); d["household"]["spouse"]["aotc_years_claimed"] = v; self.assertEqual(errors(d), [], v)


class SyncTests(unittest.TestCase):''')
write(p, s, crlf)
print("schema, PERSONA_SCHEMA.md, tests written")

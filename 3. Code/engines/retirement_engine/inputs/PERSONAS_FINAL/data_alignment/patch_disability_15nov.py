"""15 Nov 2026 (later): persona schema 0.7.0 -> 0.8.0, at the user's instruction ("if we have the data for that, then add it, if it has tax implications").
Two new required person fields (every record keeps the same shape):
  household.primary / household.spouse .disabled_for_state_purposes             boolean: meets the state's own definition of disabled (the engine reads the state's rows for the definition).
                                                                                Engine rows: 57 recommended rows on disability exclusions, credits and property relief (GA, AR, FL, ID, IL, ME, MN, MS, MT, NJ, NY, WV ... see the map file).
  household.primary / household.spouse .service_connected_disability_rating     number 0-100 or null: the veteran's service-connected disability rating in percent (null = no rating or not a veteran).
                                                                                Engine rows: 26 rows on disabled-veteran exemptions and credits (AK threshold 50 percent, DC, DE, GA, ID, KS, ME, MI, NC, NJ, OH ...).
Values in the 54 records: false and null (not asked: no persona carries either fact); unknown_fields unchanged (same convention as `is_blind`).
Run with plain `python`. Edits the schema files, the tests, the 54 records and all_personas.json; leaf-by-leaf proof at the end."""
import copy, json, os, re

PD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
REC = os.path.join(PD, "records")


def read(path):
    raw = open(path, "rb").read()
    return raw.decode("utf-8").replace("\r\n", "\n"), b"\r\n" in raw


def write(path, s, crlf):
    if crlf: s = s.replace("\n", "\r\n")
    open(path, "wb").write(s.encode("utf-8"))


def dump(o):
    return json.dumps(o, indent=1, ensure_ascii=False)


def flat(o, p=""):
    if isinstance(o, dict):
        for k, v in o.items(): yield from flat(v, p + "/" + k)
    elif isinstance(o, list):
        if not o: yield p, []
        for i, v in enumerate(o): yield from flat(v, p + "/" + str(i))
    else:
        yield p, o


def patch_record(r):
    r = copy.deepcopy(r); r["schema_version"] = "0.8.0"
    for who in ("primary", "spouse"):
        p = r["household"][who]
        if p is None: continue
        p["disabled_for_state_purposes"] = False
        p["service_connected_disability_rating"] = None
    return r


files = [os.path.join(REC, "P%02d.json" % i) for i in range(1, 55)]
allf = os.path.join(REC, "all_personas.json")
old = {}
for f in files + [allf]:
    s, crlf = read(f)
    assert crlf and dump(json.loads(s)) == s, "unexpected format " + f
    old[f] = json.loads(s)
    assert (old[f]["schema_version"] if f != allf else old[f][0]["schema_version"]) == "0.7.0"
new = {f: patch_record(old[f]) for f in files}
for f in files: write(f, dump(new[f]), True)
write(allf, dump([new[f] for f in files]), True)
added = {}
for f in files:
    a, b = dict(flat(old[f])), dict(flat(new[f]))
    for k in set(a) | set(b):
        if a.get(k, "<absent>") != b.get(k, "<absent>"): added[k.replace("/spouse/", "/PERSON/").replace("/primary/", "/PERSON/")] = added.get(k.replace("/spouse/", "/PERSON/").replace("/primary/", "/PERSON/"), 0) + 1
    assert all(a[k] == b[k] for k in a if k != "/schema_version"), f
    assert new[f]["unknown_fields"] == old[f]["unknown_fields"]
print("changed or added leaf kinds:", added)
assert set(added) == {"/schema_version", "/household/PERSON/disabled_for_state_purposes", "/household/PERSON/service_connected_disability_rating"}
print("records patched; every old leaf identical; unknown_fields identical")

p = os.path.join(PD, "schema", "persona.schema.json")
s, crlf = read(p); S = json.loads(s)
assert json.dumps(S, indent=2, ensure_ascii=False) + "\n" == s
P = S["$defs"]["person"]
P["properties"]["disabled_for_state_purposes"] = {"type": "boolean", "description": "The person meets the state's own definition of disabled (for example permanently and totally disabled, or certified by the state). Not the federal early-withdrawal meaning of `disabled_or_terminally_ill`. Used by state disability exclusions, credits and property-tax relief rows."}
P["properties"]["service_connected_disability_rating"] = {"type": ["number", "null"], "minimum": 0, "maximum": 100, "description": "A veteran's service-connected disability rating in percent; null = no rating or not a veteran. Used by the disabled-veteran exemption and credit rows of several states."}
P["required"] += ["disabled_for_state_purposes", "service_connected_disability_rating"]
assert S["properties"]["schema_version"]["const"] == "0.7.0"; S["properties"]["schema_version"]["const"] = "0.8.0"
S["title"] = S["title"].replace("schema 0.7.0", "schema 0.8.0")
text = json.dumps(S, indent=2, ensure_ascii=False)
write(p, text + "\n", crlf)
p = os.path.join(PD, "PERSONA_SCHEMA.md")
s, crlf = read(p)
m = re.search(r"```json\n(.*?)\n```", s, re.S); s = s[:m.start(1)] + text + s[m.end(1):]
for o, n in (("Schema version 0.7.0. One persona", "Schema version 0.8.0. One persona"), ("| `schema_version` | `0.7.0` |", "| `schema_version` | `0.8.0` |")):
    assert s.count(o) == 1, o; s = s.replace(o, n)
row = ("| 15 Nov (later) | **Version label bumped from 0.7.0 to 0.8.0 (the user said: \"if we have the data for that, then add that as well, if it has tax implications\"; the two fields are my reading of that, [Me, recommended; not confirmed]).** Two required person fields: `disabled_for_state_purposes` (boolean; the state's own definition; 57 recommended engine rows) and `service_connected_disability_rating` (percent 0-100 or null; 26 disabled-veteran rows). The 54 records were patched by script (`data_alignment/patch_disability_15nov.py`, backup outside the project): false and null for every person, no `unknown_fields` change (same convention as `is_blind`), every old leaf identical. The 0.7.0 additions of the same day are unchanged. |")
s = s.rstrip("\n") + "\n" + row + "\n"
write(p, s, crlf)
p = os.path.join(PD, "tests", "test_schema.py")
s, crlf = read(p)
def sub(s, o, n):
    assert s.count(o) == 1, (o[:70], s.count(o)); return s.replace(o, n)
s = sub(s, "(schema 0.7.0; synced with PERSONA_SCHEMA.md on 15 Nov 2026)", "(schema 0.8.0; synced with PERSONA_SCHEMA.md on 15 Nov 2026)")
s = sub(s, '"schema_version": "0.7.0",', '"schema_version": "0.8.0",')
s = sub(s, '        "disabled_or_terminally_ill": False,\n', '        "disabled_or_terminally_ill": False,\n        "disabled_for_state_purposes": False,\n        "service_connected_disability_rating": None,\n')
s = sub(s, "class SyncTests(unittest.TestCase):", '''class DisabilityFieldTests(unittest.TestCase):
    """Two person fields added on 15 Nov 2026 (schema 0.8.0)."""

    def test_required_and_typed(self):
        for f in ("disabled_for_state_purposes", "service_connected_disability_rating"):
            d = fixture_couple(); d["household"]["primary"].pop(f); self.assertTrue(errors(d), f)
        for label, mutate in (
            ("rating above 100", lambda d: d["household"]["primary"].__setitem__("service_connected_disability_rating", 101)),
            ("negative rating", lambda d: d["household"]["spouse"].__setitem__("service_connected_disability_rating", -1)),
            ("flag as text", lambda d: d["household"]["primary"].__setitem__("disabled_for_state_purposes", "yes")),
        ):
            d = fixture_couple(); mutate(d); self.assertTrue(errors(d), label)

    def test_legal_values(self):
        d = fixture_couple()
        d["household"]["primary"].update(disabled_for_state_purposes=True, military_status="veteran", service_connected_disability_rating=70)
        d["household"]["spouse"].update(service_connected_disability_rating=0)
        self.assertEqual(errors(d), [])


class SyncTests(unittest.TestCase):''')
write(p, s, crlf)
print("schema, PERSONA_SCHEMA.md, tests written")

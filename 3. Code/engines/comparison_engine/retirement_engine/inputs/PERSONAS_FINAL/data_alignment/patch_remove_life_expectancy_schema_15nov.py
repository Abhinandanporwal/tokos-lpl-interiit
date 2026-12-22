"""15 Nov 2026 (after the plan-until age removal): persona schema 0.10.0 -> 0.11.0, part 2 of 3 (schema, PERSONA_SCHEMA.md, tests).
Removes `household.{primary,spouse}.life_expectancy_age` (a client may not know it; user's instruction). `flags.short_life_expectancy` stays.
`retirement.checkpoint_ages` stays exactly as it is (user: "keep this, nothing to change"). Run with plain `python`."""
import json, os, re

PD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
KEY = "life_expectancy_age"


def read(path):
    raw = open(path, "rb").read()
    return raw.decode("utf-8").replace("\r\n", "\n"), b"\r\n" in raw


def write(path, s, crlf):
    if crlf: s = s.replace("\n", "\r\n")
    open(path, "wb").write(s.encode("utf-8"))


def sub(s, o, n):
    assert s.count(o) == 1, (o[:80], s.count(o)); return s.replace(o, n)


p = os.path.join(PD, "schema", "persona.schema.json")
s, crlf = read(p); S = json.loads(s)
assert json.dumps(S, indent=2, ensure_ascii=False) + "\n" == s
person = S["$defs"]["person"]
assert person.get("additionalProperties") is False, "person must reject unknown fields, so the label must change"
assert KEY in person["required"] and KEY in person["properties"]
person["required"].remove(KEY); del person["properties"][KEY]
assert S["properties"]["schema_version"]["const"] == "0.10.0"; S["properties"]["schema_version"]["const"] = "0.11.0"
S["title"] = S["title"].replace("schema 0.10.0", "schema 0.11.0"); assert "0.11.0" in S["title"]
text = json.dumps(S, indent=2, ensure_ascii=False)
assert KEY not in text and "short_life_expectancy" in text
write(p, text + "\n", crlf)

p = os.path.join(PD, "PERSONA_SCHEMA.md")
s, crlf = read(p)
m = re.search(r"```json\n(.*?)\n```", s, re.S); s = s[:m.start(1)] + text + s[m.end(1):]
s = sub(s, "Schema version 0.10.0. One persona", "Schema version 0.11.0. One persona")
s = sub(s, "| `schema_version` | `0.10.0` |", "| `schema_version` | `0.11.0` |")
s = sub(s, "date of birth, tax residency status, employment status, retirement age, life expectancy, earned income,", "date of birth, tax residency status, employment status, retirement age, earned income,")
s = sub(s, "life expectancy, when set, above the person's current age; ", "")
s = s.rstrip("\n") + "\n" + ("| 15 Nov (0.11.0) | **Version label bumped from 0.10.0 to 0.11.0 (the user: remove the per-person life expectancy too; a client may not know it).** The required person field `life_expectancy_age` is deleted from the schema, from the 54 records (89 values: 54 primaries and 35 spouses) and from their 89 provenance entries (`data_alignment/patch_remove_life_expectancy_15nov.py`, backup outside the project). It was never a client answer: all 89 provenance entries record one public life-table default (NCHS United States Life Tables 2024, research benchmark, medium confidence); no value in any record was given by a client. The validator rule 'life expectancy, when set, above the person's current age' is dropped with it. Nothing else in the records changed: `unknown_fields` and `flags` are identical (`flags.short_life_expectancy`, whether the person is disabled or terminally ill, is a different field and stays). `retirement.checkpoint_ages` is kept as it is (the user confirmed). With no life expectancy nothing in the persona says when a first death happens, so the survivor spending fraction has no timing input from the persona; that is left open for the engine loop. Versions 0.4.0 to 0.10.0 above are history and still mention the field. |") + "\n"
write(p, s, crlf)

p = os.path.join(PD, "tests", "test_schema.py")
s, crlf = read(p)
s = sub(s, "(schema 0.10.0; synced with PERSONA_SCHEMA.md on 15 Nov 2026)", "(schema 0.11.0; synced with PERSONA_SCHEMA.md on 15 Nov 2026)")
s = sub(s, '"schema_version": "0.10.0",', '"schema_version": "0.11.0",')
s = sub(s, '        "life_expectancy_age": 85.0,\n', '')
s = sub(s, "class SyncTests(unittest.TestCase):", '''class NoLifeExpectancyTests(unittest.TestCase):
    """Schema 0.11.0: the per-person life expectancy was removed on 15 Nov 2026, so a person carrying it is rejected;
    the unrelated `flags.short_life_expectancy` stays valid."""

    def test_removed_field_is_rejected(self):
        d = fixture_couple(); self.assertEqual(errors(d), [])
        for who in ("primary", "spouse"):
            d = fixture_couple(); d["household"][who]["life_expectancy_age"] = 85.0
            self.assertTrue(errors(d), who)

    def test_short_life_expectancy_flag_stays(self):
        d = fixture_single(); d["flags"]["short_life_expectancy"] = True
        self.assertEqual(errors(d), [])


class SyncTests(unittest.TestCase):''')
write(p, s, crlf)
print("schema, PERSONA_SCHEMA.md, tests written")

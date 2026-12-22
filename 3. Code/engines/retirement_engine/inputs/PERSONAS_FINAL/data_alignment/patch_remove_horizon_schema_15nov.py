"""15 Nov 2026 (latest): persona schema 0.9.0 -> 0.10.0, part 2 of 2 (part 1 = patch_remove_horizon_age_15nov.py patches the 54 records).
Removes `retirement.horizon_age` (the plan-until age question) from persona.schema.json, PERSONA_SCHEMA.md and tests/test_schema.py.
`retirement.checkpoint_ages` stays; its description now says what the user described (the engine reports the probability that the money lasts to
chosen ages). That reading of the field is mine and not confirmed by the user, who did not name it. `derived.funded_ratio` loses the words
'to the plan-until age (or to the tool's maximum age of 120 when none is set)': nothing replaces them, the definition stays 'to be agreed'.
Run with plain `python`."""
import json, os, re

PD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


def read(path):
    raw = open(path, "rb").read()
    return raw.decode("utf-8").replace("\r\n", "\n"), b"\r\n" in raw


def write(path, s, crlf):
    if crlf: s = s.replace("\n", "\r\n")
    open(path, "wb").write(s.encode("utf-8"))


def sub(s, o, n):
    assert s.count(o) == 1, (o[:80], s.count(o)); return s.replace(o, n)


CP_NEW = "Primary person's ages at which outcomes are reported, for example the probability that the money lasts to that age. Empty = none preset; the full year-by-year path is always produced."
FR_NEW = "Present value of guaranteed income plus sustainable withdrawals, divided by present value of the retirement income need. The persona sets no end age for it; the definition is still to be agreed."

# --- schema JSON ---
p = os.path.join(PD, "schema", "persona.schema.json")
s, crlf = read(p); S = json.loads(s)
assert json.dumps(S, indent=2, ensure_ascii=False) + "\n" == s
ret = S["properties"]["retirement"]
assert "horizon_age" in ret["required"] and "horizon_age" in ret["properties"]
ret["required"].remove("horizon_age"); del ret["properties"]["horizon_age"]
assert ret["properties"]["checkpoint_ages"]["description"].startswith("Primary person's ages at which outcomes are reported. Empty")
ret["properties"]["checkpoint_ages"]["description"] = CP_NEW
fr = S["properties"]["derived"]["properties"]["funded_ratio"]
assert "plan-until age" in fr["description"]; fr["description"] = FR_NEW
assert S["properties"]["schema_version"]["const"] == "0.9.0"; S["properties"]["schema_version"]["const"] = "0.10.0"
S["title"] = S["title"].replace("schema 0.9.0", "schema 0.10.0"); assert "0.10.0" in S["title"]
text = json.dumps(S, indent=2, ensure_ascii=False)
assert "horizon_age" not in text and "plan-until" not in text
write(p, text + "\n", crlf)

# --- PERSONA_SCHEMA.md ---
p = os.path.join(PD, "PERSONA_SCHEMA.md")
s, crlf = read(p)
m = re.search(r"```json\n(.*?)\n```", s, re.S); s = s[:m.start(1)] + text + s[m.end(1):]
s = sub(s, "Schema version 0.9.0. One persona", "Schema version 0.10.0. One persona")
s = sub(s, "| `schema_version` | `0.9.0` |", "| `schema_version` | `0.10.0` |")
s = sub(s, "withdrawal start age and rate, plan-until age, checkpoint ages,", "withdrawal start age and rate, checkpoint ages,")
s = sub(s, "covers the retirement income need to the plan-until age; definition still to be agreed |", "covers the retirement income need (no end age is set by the persona); definition still to be agreed |")
s = sub(s, "plan-until age after the current age; reporting ages, when set, between the current age and the plan-until age;", "reporting ages, when set, above the primary person's current age;")
s = sub(s, "**The plan-until age (`retirement.horizon_age`) is required from 0.5.0** (the client gives the age until which the assets must last); the tool's maximum age is 120. No age from the problem statement's example is a default.",
        "**There is no plan-until age (the field `retirement.horizon_age` was removed in 0.10.0).** How long the money lasts is an output, not a client answer: the engine reports the probability that it lasts to chosen ages, as a consequence of the withdrawal rate. No age from the problem statement's example is a default.")
s = s.rstrip("\n") + "\n" + ("| 15 Nov (latest) | **Version label bumped from 0.9.0 to 0.10.0 (the user: the question about the age until which the money must last is removed; the client would not know it, and it is illogical).** The required field `retirement.horizon_age` is deleted from the schema, the 54 records and their provenance (`data_alignment/patch_remove_horizon_age_15nov.py`, backup outside the project). Nothing was lost: in all 54 records the value equalled the primary's age plus the longer years-left of the household's `life_expectancy_age` values (tolerance 0.3 year), so it was a derived synthetic value (synthetic, low confidence), not client information. The user's design: the engine reports the probability that the money lasts to ages such as 60, 70, 80, 90 and 100 (Monte Carlo or other price simulation); lasting is a consequence of the withdrawal rate the client chooses, not a goal. Those reporting ages belong to the engine and are NOT stored in the records or set as defaults. `retirement.checkpoint_ages` stays (all 54 empty) and its description now names the probability reporting: that reading of the field is mine, [Me, not confirmed]. The `derived.funded_ratio` description lost its 'to the plan-until age' wording; nothing replaces it and the definition stays to be agreed. `life_expectancy_age` is unchanged. Versions 0.5.0 to 0.9.0 above are history and still mention the plan-until age. |") + "\n"
write(p, s, crlf)

# --- tests ---
p = os.path.join(PD, "tests", "test_schema.py")
s, crlf = read(p)
s = sub(s, "(schema 0.9.0; synced with PERSONA_SCHEMA.md on 15 Nov 2026)", "(schema 0.10.0; synced with PERSONA_SCHEMA.md on 15 Nov 2026)")
s = sub(s, '"schema_version": "0.9.0",', '"schema_version": "0.10.0",')
s = sub(s, '"horizon_age": 96.5, "checkpoint_ages": [],', '"checkpoint_ages": [],')
old_start = s.index("    def test_horizon_is_required_and_reporting_ages_are_optional(self):")
old_end = s.index("    def test_derived_values_allowed_once_computed(self):")
new_test = '''    def test_no_plan_until_age_and_reporting_ages_are_optional(self):
        """Schema 0.10.0: there is no plan-until age (the question was removed on 15 Nov 2026), so a record carrying `horizon_age` fails;
        reporting ages stay optional (empty is valid)."""
        d = fixture_single()
        self.assertEqual(errors(d), [])                       # fixture: no plan-until age, no reporting ages
        d["retirement"]["checkpoint_ages"] = [65, 72]
        self.assertEqual(errors(d), [])
        d["retirement"]["horizon_age"] = 100                  # the removed field is rejected (unknown field)
        self.assertTrue(errors(d))
        d = fixture_single()
        d["retirement"]["checkpoint_ages"] = [65, 65]         # duplicates
        self.assertTrue(errors(d))
        d["retirement"]["checkpoint_ages"] = [130]            # beyond the tool's maximum age
        self.assertTrue(errors(d))

'''
s = s[:old_start] + new_test + s[old_end:]
write(p, s, crlf)
print("schema, PERSONA_SCHEMA.md, tests written")

"""15 Nov 2026 (after the life expectancy removal): persona schema 0.11.0 -> 0.12.0, one script (records, schema, PERSONA_SCHEMA.md, tests, persona documents).
At the user's instruction ("remove these") the derived fields `derived.funded_ratio` and `derived.funded_label` are removed: the engine's output is now the probability that the money lasts
to chosen ages, and the funded ratio's need side needed an end age that no longer exists. Both fields were null in all 54 records (nothing computed them), so no value is lost.
The other derived fields (risk_capacity, risk_profile_conflict, required_withdrawal_age, marginal_federal_bracket, capital_gains_rate, niit_exposed, state_marginal_rate) are untouched.
The user also said that the timing of a first spouse's death is left for the engine loop: nothing changes for it.
The records are proved BEFORE anything is written. Run with plain `python`."""
import copy, json, os, re

PD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
REC = os.path.join(PD, "records")
KEYS = ("funded_ratio", "funded_label")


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
files = [os.path.join(REC, "P%02d.json" % i) for i in range(1, 55)]
allf = os.path.join(REC, "all_personas.json")
old = {}
for f in files + [allf]:
    s, crlf = read(f)
    assert crlf and dump(json.loads(s)) == s, "unexpected format " + f
    old[f] = json.loads(s)
    assert (old[f]["schema_version"] if f != allf else old[f][0]["schema_version"]) == "0.11.0"
assert old[allf] == [old[f] for f in files]


def patch(r):
    r = copy.deepcopy(r); r["schema_version"] = "0.12.0"
    for k in KEYS:
        assert r["derived"][k] is None, (r["persona_id"], k, r["derived"][k]); del r["derived"][k]
    return r


new = {f: patch(old[f]) for f in files}
for f in files:
    a, b = old[f], new[f]
    assert set(a) == set(b), f
    for k in a:
        if k in ("schema_version", "derived"): continue
        assert a[k] == b[k], (f, k)
    assert {k: v for k, v in a["derived"].items() if k not in KEYS} == b["derived"], f
    assert not re.search("funded", json.dumps(a["provenance"]) + json.dumps(a["unknown_fields"]), re.I), f
for f in files: write(f, dump(new[f]), True)
write(allf, dump([new[f] for f in files]), True)
assert json.loads(read(allf)[0]) == [json.loads(read(f)[0]) for f in files]
print("records patched: %d x 2 null fields removed; every other leaf identical; all_personas.json equals the 54 records" % len(files))

# ---------------- schema ----------------
p = os.path.join(PD, "schema", "persona.schema.json")
s, crlf = read(p); S = json.loads(s)
assert json.dumps(S, indent=2, ensure_ascii=False) + "\n" == s
der = S["properties"]["derived"]
assert der.get("additionalProperties") is False, "derived must reject unknown fields"
for k in KEYS:
    assert k in der["required"] and k in der["properties"]; der["required"].remove(k); del der["properties"][k]
assert S["properties"]["schema_version"]["const"] == "0.11.0"; S["properties"]["schema_version"]["const"] = "0.12.0"
S["title"] = S["title"].replace("schema 0.11.0", "schema 0.12.0"); assert "0.12.0" in S["title"]
text = json.dumps(S, indent=2, ensure_ascii=False)
assert "funded" not in text.lower()
write(p, text + "\n", crlf)

# ---------------- PERSONA_SCHEMA.md ----------------
p = os.path.join(PD, "PERSONA_SCHEMA.md"); s, crlf = read(p)
m = re.search(r"```json\n(.*?)\n```", s, re.S); s = s[:m.start(1)] + text + s[m.end(1):]
s = sub(s, "Schema version 0.11.0. One persona", "Schema version 0.12.0. One persona")
s = sub(s, "| `schema_version` | `0.11.0` |", "| `schema_version` | `0.12.0` |")
for start in ("| Funded ratio | `derived.funded_ratio`", "| Funded label | `derived.funded_label`"):
    s = sub(s, line_starting(s, start) + "\n", "")
s = s.rstrip("\n") + "\n" + ("| 15 Nov (0.12.0) | **Version label bumped from 0.11.0 to 0.12.0 (the user: remove `derived.funded_ratio` and `derived.funded_label`).** Both optional derived fields are deleted from the schema, the 54 records and the derived table above. They were null in all 54 records (nothing computed them), so no value is lost. Reason: the engine's output is now the probability that the money lasts to chosen ages; the funded ratio was a single number comparing guaranteed income plus sustainable withdrawals with the retirement income need, and its need side was summed to an end age that no longer exists (0.10.0). The other derived fields are unchanged. The user also said the timing of a first spouse's death is left for the engine loop; nothing changed for it. Versions 0.4.0 to 0.11.0 above are history and still mention the removed fields. |") + "\n"
write(p, s, crlf)

# ---------------- tests ----------------
p = os.path.join(PD, "tests", "test_schema.py"); s, crlf = read(p)
s = sub(s, "(schema 0.11.0; synced with PERSONA_SCHEMA.md on 15 Nov 2026)", "(schema 0.12.0; synced with PERSONA_SCHEMA.md on 15 Nov 2026)")
s = sub(s, '"schema_version": "0.11.0",', '"schema_version": "0.12.0",')
s, n1 = re.subn(r'"funded_ratio", "funded_label",\s*', "", s); assert n1 == 1
s, n2 = re.subn(r'd\["derived"\]\.update\(risk_capacity="medium", funded_ratio=1\.05, funded_label="on_target",\s+required_withdrawal_age=75\)', 'd["derived"].update(risk_capacity="medium", required_withdrawal_age=75)', s); assert n2 == 1
s = sub(s, "class SyncTests(unittest.TestCase):", '''class NoFundedFieldsTests(unittest.TestCase):
    """Schema 0.12.0: `derived.funded_ratio` and `derived.funded_label` were removed on 15 Nov 2026, so a record carrying either is rejected."""

    def test_removed_fields_are_rejected(self):
        d = fixture_single(); self.assertEqual(errors(d), [])
        for k, v in (("funded_ratio", 1.05), ("funded_label", "on_target")):
            d = fixture_single(); d["derived"][k] = v; self.assertTrue(errors(d), k)


class SyncTests(unittest.TestCase):''')
write(p, s, crlf)

# ---------------- persona documents ----------------
p = os.path.join(PD, "PARAMETERS.md"); s, crlf = read(p)
s = sub(s, "Version 0.11.0 (15 Nov, tax-engine additions, two disability fields, the education-credit years, and the removal of the plan-until age question and of the per-person life expectancy; the persona schema, its tests and the 54 records are on 0.11.0 too;",
        "Version 0.12.0 (15 Nov, tax-engine additions, two disability fields, the education-credit years, the removal of the plan-until age question and of the per-person life expectancy, and the removal of the derived funded ratio and label; the persona schema, its tests and the 54 records are on 0.12.0 too;")
L = s.split("\n"); i = next(k for k, l in enumerate(L) if l.startswith("**Change note, 15 Nov 2026 (life expectancy removed, version 0.11.0)."))
L.insert(i + 2, "**Change note, 15 Nov 2026 (funded ratio and label removed, version 0.12.0).** At the user's instruction the derived fields `derived.funded_ratio` and `derived.funded_label` are removed (schema, 54 records, derived table). They were never asked of the client and were null in all 54 records, so no value is lost; the engine's output is now the probability that the money lasts to chosen ages, and the ratio's need side needed an end age that no longer exists. The other derived fields are unchanged. The timing of a first spouse's death stays open for the engine loop (the user: leave it). The 0.10.0 and 0.11.0 notes above that call the funded-ratio definition open are history.")
L.insert(i + 3, ""); s = "\n".join(L)
write(p, s, crlf)

p = os.path.join(PD, "PERSONAS.md"); s, crlf = read(p)
s = sub(s, "version 0.11.0 (bumped from 0.10.0 on 15 Nov 2026, latest: `life_expectancy_age` removed, section 14; 0.10.0 was bumped from 0.9.0 on 15 Nov 2026:",
        "version 0.12.0 (bumped from 0.11.0 on 15 Nov 2026, latest: `derived.funded_ratio` and `derived.funded_label` removed, section 15; 0.11.0 was bumped from 0.10.0 on 15 Nov 2026: `life_expectancy_age` removed, section 14; 0.10.0 was bumped from 0.9.0 on 15 Nov 2026:")
s = sub(s, "The `derived.funded_ratio` definition is open (it needs the end age that no longer exists).", "The `derived.funded_ratio` was open here and was removed in 0.12.0 (section 15). The timing of a first spouse's death stays open for the engine loop (the user: leave it).")
s = s.rstrip("\n") + "\n\n" + (
    "## 15. Funded ratio and funded label removed (15 Nov 2026, schema 0.12.0)\n\n"
    "At the user's instruction the derived fields `derived.funded_ratio` (a number: guaranteed income plus sustainable withdrawals divided by the retirement income need) and `derived.funded_label` (underfunded, on target or well funded) are removed. "
    "The engine's output is the probability that the money lasts to chosen ages; the ratio needed an end age for its need side, and that age was removed in 0.10.0.\n\n"
    "- Records: both fields were null in all 54 records (asserted before deleting), so no value was lost; every other leaf, `unknown_fields` and the provenance are identical. Script `data_alignment/patch_remove_funded_15nov.py` (backup outside the project); `all_personas.json` equals the 54 records.\n"
    "- Schema 0.12.0, `PERSONA_SCHEMA.md` (the two derived rows removed) and the tests (30; one new: a record carrying either field is rejected).\n"
    "- Unchanged: the other derived fields, `life_expectancy`-free personas of 0.11.0, `retirement.checkpoint_ages`, the survivor spending fraction. The timing of a first spouse's death is left for the engine loop (the user).\n")
write(p, s, crlf)

p = os.path.join(PD, "records", "README.md"); s, crlf = read(p)
s = sub(s, "**15 Nov 2026 (latest) update: schema label 0.11.0**:", "**15 Nov 2026 (latest) update: schema label 0.12.0**: `derived.funded_ratio` and `derived.funded_label` (null in every record) removed by `data_alignment/patch_remove_funded_15nov.py`; every other leaf unchanged. **15 Nov 2026 (earlier) update: schema label 0.11.0**:")
write(p, s, crlf)
p = os.path.join(PD, "records", "SUMMARY.md"); s, crlf = read(p)
s = sub(s, "(schema 0.11.0 since 15 Nov, latest: `life_expectancy_age` removed;", "(schema 0.12.0 since 15 Nov, latest: `derived.funded_ratio` and `derived.funded_label` removed; 0.11.0 since 15 Nov: `life_expectancy_age` removed;")
write(p, s, crlf)
print("schema, PERSONA_SCHEMA.md, tests, documents written")

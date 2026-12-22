"""12 Nov 2026 (later): persona schema 0.5.0 -> 0.6.0.

risk.tolerance (five levels) is replaced by risk.change_vs_current (less / same / more than the current investment).
Mapping of the 54 records (team assumption, low confidence): conservative -> less, moderate -> same, moderately_aggressive -> more.
max_tolerable_loss keeps its placeholder values (now a required question with no default).
Run with plain `python` from the project root. Edits the schema files, the tests, the 54 records, all_personas.json and
the record README/SUMMARY wording. A leaf-by-leaf check against the pre-patch records is done at the end.
"""
import copy, glob, json, os, re, sys

PD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
REC = os.path.join(PD, "records")
MAP = {"conservative": "less", "moderate": "same", "moderately_aggressive": "more"}
OLD_NOTE_LOSS = "mapped from risk tolerance (0.10 / 0.15 / 0.20 / 0.30 / 0.40); placeholder, not decided"


def read(path):
    raw = open(path, "rb").read()
    return raw.decode("utf-8").replace("\r\n", "\n"), b"\r\n" in raw


def write(path, s, crlf):
    if crlf: s = s.replace("\n", "\r\n")
    open(path, "wb").write(s.encode("utf-8"))


def sub(s, o, n):
    assert s.count(o) == 1, (o[:70], s.count(o))
    return s.replace(o, n)


def flat(o, p=""):
    if isinstance(o, dict):
        for k, v in o.items(): yield from flat(v, p + "/" + k)
    elif isinstance(o, list):
        for i, v in enumerate(o): yield from flat(v, p + "/" + str(i))
    else:
        yield p, o


# ----------------------------------------------------------------------------- 1. records
def patch_record(r):
    r = copy.deepcopy(r)
    old = r["risk"]["tolerance"]
    assert old in MAP, old
    r["schema_version"] = "0.6.0"
    r["risk"] = {"change_vs_current": MAP[old], "max_tolerable_loss": r["risk"]["max_tolerable_loss"]}
    seen = 0
    for e in r["provenance"]:
        if e["field"] == "/risk/tolerance":
            e["note"] = ("was /risk/tolerance = %s until schema 0.6.0 (assigned by cell from the SCF 2022 willingness-to-take-risk answers); "
                         "the mapping conservative->less, moderate->same, moderately aggressive->more is a team assumption; placeholder, to be revisited once CIs exist" % old)
            e["field"] = "/risk/change_vs_current"
            e["source_type"] = "team_assumption"
            e["confidence"] = "low"
            e["source"] = "team assumption: mapped from the survey-calibrated five-level label"
            seen += 1
        elif e["field"] == "/risk/max_tolerable_loss":
            assert e["note"] == OLD_NOTE_LOSS, e["note"]
            e["note"] = "placeholder mapped from the old five-level label (0.10 / 0.15 / 0.20 / 0.30 / 0.40); from schema 0.6.0 a required question of its own; not decided"
            seen += 1
    assert seen == 2, seen
    return r


def dump(o):
    return json.dumps(o, indent=1, ensure_ascii=False)


files = [os.path.join(REC, "P%02d.json" % i) for i in range(1, 55)]
old_recs = {}
for f in files + [os.path.join(REC, "all_personas.json")]:
    s, crlf = read(f)
    assert crlf and dump(json.loads(s)) == s, "unexpected format " + f
    old_recs[f] = json.loads(s)
new_recs = {}
for f in files:
    new_recs[f] = patch_record(old_recs[f])
    write(f, dump(new_recs[f]), True)
allf = os.path.join(REC, "all_personas.json")
assert [p["persona_id"] for p in old_recs[allf]] == [old_recs[f]["persona_id"] for f in files]
new_all = [new_recs[f] for f in files]
write(allf, dump(new_all), True)
print("records patched: 54 + all_personas.json")

# leaf-by-leaf proof
changed = {}
for f in files:
    a, b = dict(flat(old_recs[f])), dict(flat(new_recs[f]))
    for k in set(a) | set(b):
        if a.get(k, "<absent>") != b.get(k, "<absent>"):
            kk = re.sub(r"^/provenance/\d+", "/provenance/N", k)
            changed.setdefault(kk, 0); changed[kk] += 1
print("changed leaf kinds (count over 54 records):")
for k, v in sorted(changed.items()): print("  ", k, v)
ok = {"/schema_version", "/risk/tolerance", "/risk/change_vs_current", "/provenance/N/field", "/provenance/N/source_type", "/provenance/N/confidence",
      "/provenance/N/source", "/provenance/N/note"}
assert set(changed) <= ok, set(changed) - ok
assert all(changed[k] == 54 for k in ("/schema_version", "/risk/tolerance", "/risk/change_vs_current"))
assert all(old_recs[f]["unknown_fields"] == new_recs[f]["unknown_fields"] for f in files)
print("only the expected paths changed; unknown_fields identical")

# ----------------------------------------------------------------------------- 2. schema JSON and PERSONA_SCHEMA.md block
OLD_RISK = '''      "required": [
        "tolerance",
        "max_tolerable_loss"
      ],
      "properties": {
        "tolerance": {
          "enum": [
            "conservative",
            "moderately_conservative",
            "moderate",
            "moderately_aggressive",
            "aggressive"
          ],
          "description": "Willingness: how comfortable the client is with losses (the PS's 'risk tolerance'). Risk capacity is derived separately."
        },
        "max_tolerable_loss": {
          "type": "number",
          "exclusiveMinimum": 0,
          "maximum": 1,
          "description": "Largest peak-to-trough fall in the portfolio the client says they can accept (0.25 = 25%). Defaulted from tolerance if not given."
        }'''
NEW_RISK = '''      "required": [
        "change_vs_current",
        "max_tolerable_loss"
      ],
      "properties": {
        "change_vs_current": {
          "enum": [
            "less",
            "same",
            "more"
          ],
          "description": "Does the client want less, the same or more risk than the current investment (CI) they hold? Replaces the five-level risk tolerance of 0.5.0. How each answer is applied (volatility ceiling with a bootstrap tolerance, hard cap on the worst fall) is set in the portfolio-optimisation stage; see PARAMETERS.md. Risk capacity is derived separately."
        },
        "max_tolerable_loss": {
          "type": "number",
          "exclusiveMinimum": 0,
          "maximum": 1,
          "description": "Largest peak-to-trough fall in the portfolio the client says they can accept (0.25 = 25%). Required from 0.6.0; no default (it was defaulted from the five-level label before)."
        }'''

p = os.path.join(PD, "schema", "persona.schema.json")
s, crlf = read(p)
s = sub(s, OLD_RISK, NEW_RISK)
s = sub(s, '"const": "0.5.0"', '"const": "0.6.0"')
write(p, s, crlf); print("ok persona.schema.json")
json.loads(s)

p = os.path.join(PD, "PERSONA_SCHEMA.md")
s, crlf = read(p)
s = sub(s, OLD_RISK, NEW_RISK)
s = sub(s, '      "const": "0.5.0"', '      "const": "0.6.0"')
s = sub(s, "Schema version 0.5.0. One persona", "Schema version 0.6.0. One persona")
s = sub(s, "| `schema_version` | `0.5.0` |", "| `schema_version` | `0.6.0` |")
s = sub(s, '"title": "Client persona (household profile), schema 0.5.0"', '"title": "Client persona (household profile), schema 0.6.0"')
s = sub(s, "| `risk` | risk tolerance, largest tolerable loss | Tables 1, 11 |", "| `risk` | risk direction relative to the current investment (less, same, more), largest tolerable loss | Table 1 |")
s = sub(s, "| mismatch between risk tolerance and risk capacity |", "| mismatch between the client's risk willingness (the loss limit and the direction answer) and risk capacity |")
s = sub(s, "retirement income need, withdrawal rate, tax profile, state of residence, other income, risk tolerance and liquidity need. Inflation is not a persona field;",
        "retirement income need, withdrawal rate, tax profile, state of residence, other income, risk (the direction answer and the loss limit) and liquidity need. Inflation is not a persona field;")
s = s.rstrip("\n") + "\n" + "| 12 Nov (later) | **Version label bumped from 0.5.0 to 0.6.0, at the user's direction.** `risk.tolerance` (five levels) is removed and `risk.change_vs_current` (`less`, `same`, `more`: the client's wish relative to the current investment) is added as a required field; `risk.max_tolerable_loss` is now a required question of its own with no default. Records on 0.5.0 no longer validate. The `schema_version` constant, the title, `persona.schema.json`, the tests and the 54 records were changed to match: `change_vs_current` was mapped from the old label (conservative to less, moderate to same, moderately aggressive to more) by a team assumption, low confidence, and the provenance entries were moved to the new pointer. `max_tolerable_loss` keeps its placeholder values. Script: `data_alignment/patch_risk_direction_12nov.py`. |\n\n"
write(p, s, crlf); print("ok PERSONA_SCHEMA.md")

# ----------------------------------------------------------------------------- 3. tests
p = os.path.join(PD, "tests", "test_schema.py")
s, crlf = read(p)
s = sub(s, "(schema 0.5.0; synced with PERSONA_SCHEMA.md on 12 Nov 2026)", "(schema 0.6.0; synced with PERSONA_SCHEMA.md on 12 Nov 2026)")
s = sub(s, '"schema_version": "0.5.0",', '"schema_version": "0.6.0",')
s = sub(s, '"risk": {"tolerance": "moderate", "max_tolerable_loss": 0.25},', '"risk": {"change_vs_current": "same", "max_tolerable_loss": 0.25},')
s = sub(s, '        del d["risk"]["tolerance"]\n        self.assertTrue(errors(d))', '        del d["risk"]["change_vs_current"]\n        self.assertTrue(errors(d))')
s = sub(s, 'lambda d: d["risk"].__setitem__("tolerance", "yolo"),', 'lambda d: d["risk"].__setitem__("change_vs_current", "yolo"),\n            lambda d: d["risk"].__setitem__("change_vs_current", "moderate"),   # the five-level label of 0.5.0 is gone\n            lambda d: d["risk"].__setitem__("max_tolerable_loss", 0),           # a loss limit of 0 is not allowed')
s = sub(s, '"""Schema 0.5.0: the plan-until age is required', '"""Schema 0.5.0 and later: the plan-until age is required')
write(p, s, crlf); print("ok test_schema.py")

# ----------------------------------------------------------------------------- 4. record README and SUMMARY wording
p = os.path.join(REC, "README.md")
s, crlf = read(p)
s = sub(s, "**12 Nov 2026 update: schema label 0.5.0;", "**12 Nov 2026 (later) update: schema label 0.6.0: the five-level risk label became `risk.change_vs_current` (less / same / more risk than the current investment, mapped from the old label by a team assumption; the Risk column of Table A and the checklist below show the new answer); the rest of this note is the 0.5.0 update. 12 Nov 2026 update: schema label 0.5.0;")
lines = s.split("\n")
A0 = next(i for i, l in enumerate(lines) if l.startswith("### Table A."))
cnt = {"less": 0, "same": 0, "more": 0}
for i in range(A0 + 1, A0 + 60):
    l = lines[i]
    if l.startswith("| # | Segment"):
        lines[i] = l.replace("| Risk |", "| Risk vs current |", 1); continue
    m = re.match(r"^(.*\| )(conservative|moderate|moderately aggressive)( \| [^|]* \|)$", l)
    if m:
        new = {"conservative": "less", "moderate": "same", "moderately aggressive": "more"}[m.group(2)]
        cnt[new] += 1
        lines[i] = m.group(1) + new + m.group(3)
assert cnt == {"less": 9, "same": 43, "more": 2}, cnt
s = "\n".join(lines)
s = sub(s, "| Risk: conservative | 4,9,15,24,25,36,40,41,51 |", "| Risk vs current: less | 4,9,15,24,25,36,40,41,51 |")
s = sub(s, "| Risk: moderate | 1,2,3,", "| Risk vs current: same | 1,2,3,")
s = sub(s, "| Risk: moderately aggressive | 23,50 |", "| Risk vs current: more | 23,50 |")
s = sub(s, "| Risk: moderately conservative / aggressive | NONE (survey cannot separate them) |\n", "")
s = sub(s, "| 10 | Risk: 9 conservative and 2 moderately aggressive of 54,", "| 10 | Risk (12 Nov: now the direction `change_vs_current`, mapped from the old label: conservative to less, moderate to same, moderately aggressive to more, a team assumption): 9 conservative and 2 moderately aggressive of 54,")
s = sub(s, "largest tolerable loss mapped from risk tolerance (0.10 / 0.15 / 0.20 / 0.30 / 0.40);", "largest tolerable loss mapped from the old five-level risk label (0.10 / 0.15 / 0.20 / 0.30 / 0.40);")
s = sub(s, ", part-time or unemployed, the risk levels \"moderately conservative\" and \"aggressive\". These cannot", ", part-time or unemployed. These cannot")
write(p, s, crlf); print("ok README.md")

p = os.path.join(REC, "SUMMARY.md")
s, crlf = read(p)
s = sub(s, "(schema 0.5.0, bumped from 0.4.0 on 12 Nov;", "(schema 0.6.0 since 12 Nov, later; 0.5.0 was bumped from 0.4.0 earlier that day;")
write(p, s, crlf); print("ok SUMMARY.md")
print("done")

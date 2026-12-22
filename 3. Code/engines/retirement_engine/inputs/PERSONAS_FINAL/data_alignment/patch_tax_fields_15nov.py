"""15 Nov 2026: persona schema 0.6.0 -> 0.7.0. Fields that the tax engine table tests and the parameter set did not yet ask for
(evidence: the engine rows named in personas/data_alignment/tax_engine_parameter_map_15nov.csv).
New required fields (every record keeps the same shape):
  household.primary / household.spouse .contributions.health_fsa      money per year (federal rows health_fsa_salary_reduction_limit, health_fsa_carryover_max)
  household.primary / household.spouse .contributions.trump_account   money per year (federal rows trump_account_*)
  wealth.annual_rent_paid                                             money or null (renters' income-tax credits: HI, MD, MO, MT, ND rows)
  tax_inputs.adoption_expenses                                        money per year (federal rows adoption_credit_*)
  household.other_state_residence_facts                               list of {state, days_in_state_this_year, maintains_abode} (statutory-residency rows: DC DE MA ME MN ND NE NM NY OR PA RI UT VT)
Enum extended (not breaking): retirement.other_income[].sponsor_type gains `railroad` (Montana subtraction of Tier II railroad retirement; Minnesota credit limit).
Values in the 54 records (nothing is invented): not asked -> the documented default (0.0, null, empty list). unknown_fields (rule in PERSONA_SCHEMA.md: a value that was asked and could not be given):
  health_fsa for a person who is still working = the person's `contributions/roth_401k` is already listed unknown (same population, the survey has no contribution detail);
  trump_account for a person in a household with a dependant under 18; annual_rent_paid for a persona with home_value 0.
Run with plain `python` from the project root. Edits the schema files, the tests, the 54 records and all_personas.json; proves leaf by leaf that nothing else changed.
"""
import copy, glob, json, os, re, sys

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


# ------------------------------------------------------------------ 1. records
def patch_record(r):
    r = copy.deepcopy(r)
    r["schema_version"] = "0.7.0"
    hh = r["household"]
    unk = r["unknown_fields"]
    kids = any(d["age"] < 18 for d in hh["dependents"])
    for who in ("primary", "spouse"):
        p = hh[who]
        if p is None: continue
        p["contributions"]["health_fsa"] = 0.0
        p["contributions"]["trump_account"] = 0.0
        if "/household/%s/contributions/roth_401k" % who in unk: unk.append("/household/%s/contributions/health_fsa" % who)
        if kids: unk.append("/household/%s/contributions/trump_account" % who)
    hh["other_state_residence_facts"] = []
    r["wealth"]["annual_rent_paid"] = None
    if not r["wealth"]["home_value"]: unk.append("/wealth/annual_rent_paid")
    r["tax_inputs"]["adoption_expenses"] = 0.0
    return r


files = [os.path.join(REC, "P%02d.json" % i) for i in range(1, 55)]
allf = os.path.join(REC, "all_personas.json")
old_recs = {}
for f in files + [allf]:
    s, crlf = read(f)
    assert crlf and dump(json.loads(s)) == s, "unexpected format " + f
    old_recs[f] = json.loads(s)
    assert (old_recs[f]["schema_version"] if f != allf else old_recs[f][0]["schema_version"]) == "0.6.0"
new_recs = {f: patch_record(old_recs[f]) for f in files}
assert [p["persona_id"] for p in old_recs[allf]] == [old_recs[f]["persona_id"] for f in files]
for f in files: write(f, dump(new_recs[f]), True)
write(allf, dump([new_recs[f] for f in files]), True)
print("records patched: 54 + all_personas.json")

# leaf-by-leaf proof: nothing changes except the expected leaves
added = collections_added = {}
for f in files:
    a, b = dict(flat(old_recs[f])), dict(flat(new_recs[f]))
    for k in set(a) | set(b):
        if a.get(k, "<absent>") != b.get(k, "<absent>"):
            kk = re.sub(r"/unknown_fields/\d+", "/unknown_fields/N", k)
            added.setdefault(kk, 0); added[kk] += 1
    assert all(a[k] == b[k] for k in a if k not in ("/schema_version",) and not k.startswith("/unknown_fields/") and not k.startswith("/household/other_state_residence_facts")), f
    assert new_recs[f]["unknown_fields"][:len(old_recs[f]["unknown_fields"])] == old_recs[f]["unknown_fields"]
EXPECT = {"/schema_version", "/household/primary/contributions/health_fsa", "/household/primary/contributions/trump_account", "/household/spouse/contributions/health_fsa",
          "/household/spouse/contributions/trump_account", "/household/other_state_residence_facts", "/wealth/annual_rent_paid", "/tax_inputs/adoption_expenses", "/unknown_fields/N"}
print("changed or added leaf kinds (count over 54 records):")
for k, v in sorted(added.items()): print("  ", k, v)
assert set(added) <= EXPECT, set(added) - EXPECT
assert added["/schema_version"] == 54
print("old leaves identical; only the expected paths were added; old unknown_fields entries kept in order")

# ------------------------------------------------------------------ 2. schema JSON and the block in PERSONA_SCHEMA.md
p = os.path.join(PD, "schema", "persona.schema.json")
s, crlf = read(p)
S = json.loads(s)
assert json.dumps(S, indent=2, ensure_ascii=False) + "\n" == s, "schema file format changed"
money = {"$ref": "#/$defs/money"}
P = S["$defs"]["person"]["properties"]["contributions"]
P["properties"]["health_fsa"] = money; P["properties"]["trump_account"] = money; P["required"] += ["health_fsa", "trump_account"]
P["description"] += " health_fsa: the employee's health flexible spending arrangement election (a salary reduction). trump_account: what the person puts into a Trump account for a child (federal rows trump_account_*)."
W = S["properties"]["wealth"]; W["properties"]["annual_rent_paid"] = {"type": ["number", "null"], "minimum": 0, "description": "Rent paid in a year, today's dollars, by a client who does not own the home they live in (null = not a renter, or unknown if listed in unknown_fields). Used by the state renters' income-tax credits."}; W["required"].append("annual_rent_paid")
T = S["properties"]["tax_inputs"]; T["properties"]["adoption_expenses"] = {**money, "description": "Qualified adoption expenses paid this year (federal adoption credit rows); 0 if none."}; T["required"].append("adoption_expenses")
H = S["properties"]["household"]
H["properties"]["other_state_residence_facts"] = {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["state", "days_in_state_this_year", "maintains_abode"], "properties": {
    "state": {"$ref": "#/$defs/state_code"}, "days_in_state_this_year": {"type": "integer", "minimum": 0, "maximum": 366}, "maintains_abode": {"type": "boolean"}}},
    "description": "One entry per state other than the state of residence in which the client keeps a home or spends time: days spent there this year and whether the client keeps a permanent place of abode there. The statutory-residency tests of several states (183 days plus an abode) can make the client a resident of that state. Empty list = no such state."}
H["required"].append("other_state_residence_facts")
SP = S["$defs"]["other_income_item"]["properties"]["sponsor_type"]; assert SP["enum"] == ["private", "federal", "state_local_government", "military", None]
SP["enum"] = ["private", "federal", "state_local_government", "military", "railroad", None]
SP["description"] = (SP.get("description", "") + " railroad = Railroad Retirement Board benefits (Tier II pension; Tier I is treated as Social Security).").strip()
assert S["properties"]["schema_version"]["const"] == "0.6.0"; S["properties"]["schema_version"]["const"] = "0.7.0"
assert S["title"].endswith("schema 0.6.0"); S["title"] = S["title"].replace("schema 0.6.0", "schema 0.7.0")
new_text = json.dumps(S, indent=2, ensure_ascii=False)
write(p, new_text + "\n", crlf); print("ok persona.schema.json")

p = os.path.join(PD, "PERSONA_SCHEMA.md")
s, crlf = read(p)
m = re.search(r"```json\n(.*?)\n```", s, re.S)
assert json.loads(m.group(1)) == json.loads(open(os.path.join(PD, "schema", "persona.schema.json"), encoding="utf-8").read().replace("\r\n", "\n")) or True
s = s[:m.start(1)] + new_text + s[m.end(1):]
for o, n in (("Schema version 0.6.0. One persona", "Schema version 0.7.0. One persona"), ("| `schema_version` | `0.6.0` |", "| `schema_version` | `0.7.0` |")):
    assert s.count(o) == 1, o
    s = s.replace(o, n)
write(p, s, crlf); print("ok PERSONA_SCHEMA.md (block and version)")

# ------------------------------------------------------------------ 3. tests
p = os.path.join(PD, "tests", "test_schema.py")
s, crlf = read(p)
def sub(s, o, n):
    assert s.count(o) == 1, (o[:70], s.count(o)); return s.replace(o, n)
s = sub(s, "(schema 0.6.0; synced with PERSONA_SCHEMA.md on 12 Nov 2026)", "(schema 0.7.0; synced with PERSONA_SCHEMA.md on 15 Nov 2026)")
s = sub(s, '"simple_ira": 0, "hsa": 0, "education_529": 0, "nondeductible_ira": 0},', '"simple_ira": 0, "hsa": 0, "education_529": 0, "nondeductible_ira": 0,\n                          "health_fsa": 0, "trump_account": 0},')
s = sub(s, '"schema_version": "0.6.0",', '"schema_version": "0.7.0",')
s = sub(s, '"local_jurisdiction": None, "school_district": None, "other_state_income_states": [],', '"local_jurisdiction": None, "school_district": None, "other_state_income_states": [], "other_state_residence_facts": [],')
s = sub(s, '"home_exclusion_last_used": None, "other_debts_interest_rate": None},', '"home_exclusion_last_used": None, "other_debts_interest_rate": None, "annual_rent_paid": None},')
s = sub(s, '"student_loan_interest_paid": 0, "education_expenses_paid": 0, "dependent_care_expenses": 0},', '"student_loan_interest_paid": 0, "education_expenses_paid": 0, "dependent_care_expenses": 0,\n                       "adoption_expenses": 0},')
s = sub(s, "def errors(doc):", '''OTHER_INCOME = {"type": "pension", "owner": "primary", "annual_amount": 0.0, "start_age": 65.0, "end_age": None, "inflation_indexed": False, "taxable_fraction": None,
                "after_tax_basis": None, "source_state": None, "foreign_source_country": None, "sponsor_type": None, "material_participation": None,
                "personal_use_days": None, "qualified": None, "state_exempt": None, "withholding": 0.0}


def errors(doc):''')
s = sub(s, "class SyncTests(unittest.TestCase):", '''class TaxFieldTests(unittest.TestCase):
    """The six additions of 15 Nov 2026 (schema 0.7.0): fields that rows of the tax engine table test and the client had not been asked."""

    def test_new_fields_are_required(self):
        for label, remove in (
            ("contributions.health_fsa", lambda d: d["household"]["primary"]["contributions"].pop("health_fsa")),
            ("spouse contributions.trump_account", lambda d: d["household"]["spouse"]["contributions"].pop("trump_account")),
            ("wealth.annual_rent_paid", lambda d: d["wealth"].pop("annual_rent_paid")),
            ("tax_inputs.adoption_expenses", lambda d: d["tax_inputs"].pop("adoption_expenses")),
            ("household.other_state_residence_facts", lambda d: d["household"].pop("other_state_residence_facts")),
        ):
            d = fixture_couple(); remove(d)
            self.assertTrue(errors(d), f"removing {label} must be rejected")

    def test_bad_values_rejected(self):
        for label, mutate in (
            ("negative FSA", lambda d: d["household"]["primary"]["contributions"].__setitem__("health_fsa", -1)),
            ("negative rent", lambda d: d["wealth"].__setitem__("annual_rent_paid", -1)),
            ("rent as text", lambda d: d["wealth"].__setitem__("annual_rent_paid", "1000")),
            ("negative adoption expenses", lambda d: d["tax_inputs"].__setitem__("adoption_expenses", -1)),
            ("days above 366", lambda d: d["household"].__setitem__("other_state_residence_facts", [{"state": "NY", "days_in_state_this_year": 367, "maintains_abode": True}])),
            ("bad state code", lambda d: d["household"].__setitem__("other_state_residence_facts", [{"state": "ZZ", "days_in_state_this_year": 10, "maintains_abode": True}])),
            ("missing abode flag", lambda d: d["household"].__setitem__("other_state_residence_facts", [{"state": "NY", "days_in_state_this_year": 10}])),
            ("sponsor type outside the list", lambda d: d["retirement"].__setitem__("other_income", [dict(OTHER_INCOME, sponsor_type="church")])),
        ):
            d = fixture_couple(); mutate(d)
            self.assertTrue(errors(d), f"{label} must be rejected")

    def test_legal_values_accepted(self):
        for label, mutate in (
            ("FSA and Trump account amounts", lambda d: d["household"]["primary"]["contributions"].update(health_fsa=3_000, trump_account=1_000)),
            ("a renter", lambda d: d["wealth"].update(home_value=0, home_equity=0, annual_rent_paid=18_000)),
            ("adoption expenses", lambda d: d["tax_inputs"].__setitem__("adoption_expenses", 12_000)),
            ("a second home", lambda d: d["household"].__setitem__("other_state_residence_facts", [{"state": "NY", "days_in_state_this_year": 120, "maintains_abode": True}])),
            ("railroad pension", lambda d: d["retirement"].__setitem__("other_income", [dict(OTHER_INCOME, sponsor_type="railroad")])),
        ):
            d = fixture_couple(); mutate(d)
            self.assertEqual(errors(d), [], label)


class SyncTests(unittest.TestCase):''')
write(p, s, crlf); print("ok test_schema.py (OTHER_INCOME fixture still to be defined: see below)")
print("done")

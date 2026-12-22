"""15 Nov 2026 (latest, same task, after the advisor's review): corrections to patch_spouse_sole_beneficiary_15nov.py.
 1. Record P15 has a spouse AND names a child as its beneficiary (`beneficiary_relationship` = child), so `spouse_is_sole_beneficiary` = false follows from its own data: it is not an unknown default.
    The pointer is removed from P15, so 34 records (spouse and `none_designated`) carry it, not 35.
 2. The scope claim 'the primary person's accounts only / IRAs of the primary person' was not supported by anything in the files. The field belongs to the estate, giving and legacy group (gate 22): 'beneficiary
    relationship and age, spouse sole beneficiary', trigger 'holds retirement accounts or annuities', one household-level yes/no. Its original scope is kept; the text now says that it does not say whose accounts
    (so it cannot describe each spouse's own accounts separately) and that it is also the input for choosing the Joint and Last Survivor Table.
Proof before writing (records); every replacement asserts that its old text occurs exactly once. Run with plain `python`."""
import copy, json, os, re

PD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ROOT = os.path.join(PD, "..")
REC = os.path.join(PD, "records")
PTR = "/estate_and_giving/spouse_is_sole_beneficiary"
DESC = ("True when the spouse is the sole beneficiary of the household's retirement accounts (the field's original scope: the beneficiary of retirement accounts or annuities). Together with the spouse being more than 10 years younger "
        "(from the two dates of birth) it is the input for deciding whether the Joint and Last Survivor Table is used for a required distribution. It is one household-level yes/no: it does not say whose accounts, so it cannot describe "
        "each spouse's own accounts separately. false is the default and, for a record that lists this path in `unknown_fields`, stands for 'not known': the engine must not read it as a client answer. "
        "Which table the engine uses when the fact is unknown is left for the engine loop.")


def read(path):
    raw = open(path, "rb").read()
    return raw.decode("utf-8").replace("\r\n", "\n"), b"\r\n" in raw


def write(path, s, crlf):
    if crlf: s = s.replace("\n", "\r\n")
    open(path, "wb").write(s.encode("utf-8"))


def dump(o): return json.dumps(o, indent=1, ensure_ascii=False)


def rw(path, pairs, tail=None):
    s, crlf = read(path)
    for o, n in pairs:
        assert s.count(o) == 1, (os.path.basename(path), o[:80], s.count(o)); s = s.replace(o, n)
    if tail: s = s.rstrip("\n") + "\n" + tail + "\n"
    write(path, s, crlf)


# ---- records (proof first) ----
files = [os.path.join(REC, "P%02d.json" % i) for i in range(1, 55)]; allf = os.path.join(REC, "all_personas.json")
old = {}
for f in files + [allf]:
    s, crlf = read(f); assert crlf and dump(json.loads(s)) == s, f; old[f] = json.loads(s)
p15 = os.path.join(REC, "P15.json"); r = old[p15]
assert r["persona_id"] == "P15" and r["household"]["spouse"] is not None and r["estate_and_giving"]["beneficiary_relationship"] == "child" and r["unknown_fields"].count(PTR) == 1 and r["unknown_fields"][-1] == PTR
new15 = copy.deepcopy(r); new15["unknown_fields"].remove(PTR)
assert {k: v for k, v in new15.items() if k != "unknown_fields"} == {k: v for k, v in r.items() if k != "unknown_fields"} and new15["unknown_fields"] == r["unknown_fields"][:-1]
write(p15, dump(new15), True)
allr = copy.deepcopy(old[allf]); i15 = next(k for k, x in enumerate(allr) if x["persona_id"] == "P15"); allr[i15] = new15; write(allf, dump(allr), True)
files_now = {f: json.loads(read(f)[0]) for f in files}; assert json.loads(read(allf)[0]) == [files_now[f] for f in files]
flag = [x["persona_id"] for x in files_now.values() if PTR in x["unknown_fields"]]
assert len(flag) == 34 and all(x["household"]["spouse"] is not None and x["estate_and_giving"]["beneficiary_relationship"] == "none_designated" for x in files_now.values() if PTR in x["unknown_fields"])
assert not any(PTR in x["unknown_fields"] for x in files_now.values() if x["household"]["spouse"] is None or x["estate_and_giving"]["beneficiary_relationship"] != "none_designated")
cnt = {x["persona_id"]: len(x["unknown_fields"]) for x in files_now.values()}; lo, hi = min(cnt.values()), max(cnt.values())
print("records: P15 pointer removed; %d records carry it; unknown_fields now %d to %d per record" % (len(flag), lo, hi))

# ---- schema + PERSONA_SCHEMA.md ----
p = os.path.join(PD, "schema", "persona.schema.json"); s, crlf = read(p); S = json.loads(s)
fld = S["properties"]["estate_and_giving"]["properties"]["spouse_is_sole_beneficiary"]; assert fld["type"] == "boolean"; fld["description"] = DESC
text = json.dumps(S, indent=2, ensure_ascii=False); write(p, text + "\n", crlf)
p = os.path.join(PD, "PERSONA_SCHEMA.md"); s, crlf = read(p); m = re.search(r"```json\n(.*?)\n```", s, re.S); s = s[:m.start(1)] + text + s[m.end(1):]; write(p, s, crlf)
rw(p, [("true when the primary person's spouse is the sole beneficiary of the person's IRAs, which together with the spouse being more than 10 years younger (from the two dates of birth) decides whether Table II",
        "true when the spouse is the sole beneficiary of the household's retirement accounts (the field's original scope), which together with the spouse being more than 10 years younger (from the two dates of birth) is the input for deciding whether Table II"),
       ("For the 35 records with a spouse the default false is not a client answer, so the path was appended to `unknown_fields` (`data_alignment/patch_spouse_sole_beneficiary_15nov.py`, backup outside the project); the 19 records without a spouse are untouched. Limit: it describes the primary person's accounts; the beneficiary of the spouse's own IRAs is not asked.",
        "For the 34 records with a spouse whose beneficiary is `none_designated` the default false is not a client answer, so the path was appended to `unknown_fields` (`data_alignment/patch_spouse_sole_beneficiary_15nov.py`, corrected by `patch_spouse_sole_beneficiary_fix_15nov.py`; backup outside the project); the 19 records without a spouse and P15 (its beneficiary is a child, so false is a fact) are untouched. Limit: it is one household-level yes/no; it does not say whose accounts, so it cannot describe each spouse's own accounts separately.")])

# ---- tests ----
rw(os.path.join(PD, "tests", "test_schema.py"), [
    ("and the records of couples list it as unknown (the default false is not a client answer).", "and the records of couples whose beneficiary is `none_designated` list it as unknown (the default false is not a client answer)."),
    ("def test_couples_list_it_as_unknown(self):", "def test_unknown_only_where_false_is_a_default(self):"),
    ('self.assertEqual(has, r["household"]["spouse"] is not None, r["persona_id"]); n += has', 'self.assertEqual(has, r["household"]["spouse"] is not None and r["estate_and_giving"]["beneficiary_relationship"] == "none_designated", r["persona_id"]); n += has'),
    ("self.assertEqual(n, 35)", "self.assertEqual(n, 34)")])

# ---- persona documents ----
def bump(s, header, delta_ids):
    L = s.split("\n"); done = 0
    i = next(k for k, l in enumerate(L) if l.startswith("|") and ("| %s |" % header) in l); k = [c.strip() for c in L[i].strip().strip("|").split("|")].index(header)
    for j in range(i + 2, len(L)):
        if not L[j].startswith("| P"): break
        c = L[j].strip().strip("|").split("|"); pid = c[0].strip()
        if pid in delta_ids: c[k] = " %d " % cnt[pid]; L[j] = "|" + "|".join(c) + "|"; done += 1
        assert int(c[k].strip()) == cnt[pid], (pid, c[k], cnt[pid])
    assert done == len(delta_ids); return "\n".join(L)


rng_old = "8 to 50"; rng_new = "8 to %d" % hi
rw(os.path.join(PD, "PARAMETERS.md"), [
    ("(15 Nov: `spouse_is_sole_beneficiary` = the primary person's spouse is the sole beneficiary of the person's IRAs; with the two birth dates it decides whether the Joint and Last Survivor Table is used) ",
     "(15 Nov: `spouse_is_sole_beneficiary` = the spouse is the sole beneficiary of the household's retirement accounts; with the two birth dates it is also the input for choosing the Joint and Last Survivor Table) "),
    ("(the boolean is listed in `unknown_fields` for a person with a spouse) ", "(the boolean is listed in `unknown_fields` for a household with a spouse and no named other beneficiary) "),
    ("and for the 35 records with a spouse the default false is listed in `unknown_fields` (it is not a client answer). It describes the primary person's accounts only.", "and for the 34 records with a spouse and `none_designated` the default false is listed in `unknown_fields` (it is not a client answer; P15 names a child, so its false is a fact). It is one household-level yes/no and does not say whose accounts.")])
p = os.path.join(PD, "PERSONAS.md"); s, crlf = read(p); s = bump(s, "Fields unknown", {"P15"}); write(p, s, crlf)
rw(p, [("Each record lists 8 to 50 fields in `unknown_fields` (8 to 49 before the 35 couples gained the sole-beneficiary pointer on 15 Nov, latest;", "Each record lists %s fields in `unknown_fields` (8 to 49 before the 34 couples gained the sole-beneficiary pointer on 15 Nov, latest;" % rng_new),
       ("(primary person's spouse is the sole beneficiary of the person's IRAs; with the two dates of birth it decides whether the table is used; a flagged false is not a client answer)", "(the spouse is the sole beneficiary of the household's retirement accounts; with the two dates of birth it is the input for choosing the table; a flagged false is not a client answer)"),
       ("the pointer was appended to `unknown_fields` in the 35 records with a spouse (the default false is not an answer); the 19 records without a spouse are untouched.", "the pointer was appended to `unknown_fields` in the 34 records with a spouse and `none_designated` (the default false is not an answer); the 19 records without a spouse and P15 (a child is named, so false is a fact) are untouched."),
       ("went up by one for those 35.", "went up by one for those 34."),
       ("- Limit: the field covers the primary person's accounts; the beneficiary of the spouse's own IRAs is not asked.", "- Limit: one household-level yes/no; it does not say whose accounts, so it cannot describe each spouse's own accounts separately.")])
p = os.path.join(PD, "records", "SUMMARY.md"); s, crlf = read(p); s = bump(s, "Unknown fields", {"P15"}); write(p, s, crlf)
rw(p, [("(schema 0.12.0 since 15 Nov, latest after it: the sole-beneficiary pointer in `unknown_fields` for the 35 couples; schema 0.12.0 changes:", "(schema 0.12.0 since 15 Nov; later, with no version change, the sole-beneficiary pointer was added to `unknown_fields` for 34 couples; the 0.12.0 change was:")])
rw(os.path.join(PD, "records", "README.md"), [("Each record lists 8 to 50 fields in `unknown_fields` (8 to 49 before the 35 couples gained the sole-beneficiary pointer on 15 Nov, latest;", "Each record lists %s fields in `unknown_fields` (8 to 49 before the 34 couples gained the sole-beneficiary pointer on 15 Nov, latest;" % rng_new),
    ("appended to `unknown_fields` in the 35 records with a spouse by `data_alignment/patch_spouse_sole_beneficiary_15nov.py`; no value changed.", "appended to `unknown_fields` in the 34 records with a spouse and `none_designated` by `data_alignment/patch_spouse_sole_beneficiary_15nov.py` (P15, whose beneficiary is a child, corrected by `patch_spouse_sole_beneficiary_fix_15nov.py`); no value changed.")])

# ---- tax decision log, release scripts, context ----
T = os.path.join(ROOT, "TAX_UPDATE_2026-11-14")
rw(os.path.join(T, "DECISIONS_AND_ASSUMPTIONS.md"), [("For the 35 persona records with a spouse the default false is listed in `unknown_fields` (it is not a client answer). The field describes the primary person's accounts only; the beneficiary of the spouse's own IRAs is not asked.",
     "For the 34 persona records with a spouse and `none_designated` the default false is listed in `unknown_fields` (it is not a client answer; P15 names a child, so its false is a fact). The field is one household-level yes/no and does not say whose accounts, so it cannot describe each spouse's own accounts separately.")])
rb = os.path.join(T, "release_build")
rw(os.path.join(rb, "verify_zips.py"), [('len(couples_) == 35 and all("/estate_and_giving/spouse_is_sole_beneficiary" in r["unknown_fields"] for r in couples_) and not any("/estate_and_giving/spouse_is_sole_beneficiary" in r["unknown_fields"] for r in recs if r["household"]["spouse"] is None)',
     'len(couples_) == 35 and sum(1 for r in recs if "/estate_and_giving/spouse_is_sole_beneficiary" in r["unknown_fields"]) == 34 and all(("/estate_and_giving/spouse_is_sole_beneficiary" in r["unknown_fields"]) == (r["estate_and_giving"]["beneficiary_relationship"] == "none_designated") for r in couples_) and not any("/estate_and_giving/spouse_is_sole_beneficiary" in r["unknown_fields"] for r in recs if r["household"]["spouse"] is None)'),
    ("listed unknown in the 35 couples and not in the others", "listed unknown in the 34 couples with no named beneficiary and not in the others (35 couples, P15 names a child)")])
rw(os.path.join(rb, "make_persona_ci_readmes.py"), [("is listed in unknown_fields for the 35 couples.", "is listed in unknown_fields for the 34 couples with no named beneficiary (one household-level yes/no; it does not say whose accounts).")])
rw(os.path.join(rb, "update_texts_decision50.py"), [("Edits DECISIONS_AND_ASSUMPTIONS.md, the stage CONTEXT_AND_LIMITATIONS.md, verify_zips.py, make_persona_ci_readmes.py,\nContext files/SESSION_CONTEXT.md and MISTAKES_AND_RULES.md.", "Edits DECISIONS_AND_ASSUMPTIONS.md, the stage CONTEXT_AND_LIMITATIONS.md, verify_zips.py, make_persona_ci_readmes.py and\nContext files/SESSION_CONTEXT.md (the mistake-log entry was added by hand; the 35 -> 34 correction is in personas/data_alignment/patch_spouse_sole_beneficiary_fix_15nov.py).")])
rw(os.path.join(ROOT, "Context files", "SESSION_CONTEXT.md"), [("The schema now describes it (the primary person's spouse is the sole beneficiary of the person's IRAs; with the two birth dates it decides whether the Joint and Last Survivor Table is used; a flagged false is not an answer); the 35 couples list it in `unknown_fields` (records now 8 to 50 pointers; the 'Fields unknown' columns +1)",
     "The schema now describes it (the spouse is the sole beneficiary of the household's retirement accounts; with the two birth dates it is the input for choosing the Joint and Last Survivor Table; a flagged false is not an answer); the 34 couples with no named beneficiary list it in `unknown_fields` (P15 names a child, so its false is a fact; records now %s pointers; the 'Fields unknown' columns +1 for those 34)" % rng_new.replace("8 to ", "8 to ")),
     ("Limit: it covers the primary person's accounts only.", "Limit: one household-level yes/no; it does not say whose accounts.")])
pm = os.path.join(ROOT, "Context files", "MISTAKES_AND_RULES.md"); sm = open(pm, "rb").read().decode("utf-8"); Lm = sm.split("\n"); k43 = next(k for k, l in enumerate(Lm) if l.startswith("43. Only for the plan-until age question")); assert not any(l.startswith("44. A search result") for l in Lm)
Lm.insert(k43 + 1, "44. A search result that was cut to its first few lines is not proof that something is absent: before telling the user that no field, row or file carries a fact, read the whole result (15 Nov: I said no field held the sole-beneficiary fact; the persona already had `estate_and_giving.spouse_is_sole_beneficiary`, which my first-six-lines grep had cut off). Also: a scope claim in a description (whose accounts, which accounts) must be backed by the file it describes, not assumed.")
open(pm, "wb").write("\n".join(Lm).encode("utf-8"))
print("fix applied")

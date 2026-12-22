"""Correction of 12 Nov 2026: retirement.horizon_age must be expressed in the PRIMARY person's age (schema description).

The first patch took max(primary life expectancy, spouse life expectancy) although the spouse's life expectancy is in the
spouse's own age. For a couple the money must last to the second death, so
    horizon (primary's age) = max(primary LE, spouse LE + (primary age - spouse age)),  age gap taken from the dates of birth.
Only retirement.horizon_age and its provenance note change; singles do not change at all.
Run: python patch_horizon_fix_12nov.py <backup_dir_of_current_records> [--apply]
"""
import datetime, glob, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
REC = os.path.join(HERE, "..", "records")
BACKUP = sys.argv[1]
APPLY = "--apply" in sys.argv


def dump(o):
    return json.dumps(o, indent=1, ensure_ascii=False).replace("\n", "\r\n").encode("utf-8")


NOTE = ("plan-until age, expressed in the primary person's age, = the later of the household's life-expectancy ages (the NCHS-based default): for a couple "
        "the later of the primary's and the spouse's (spouse's life expectancy plus the age gap from the dates of birth), so the money lasts to the second death; "
        "in the real tool the client gives this age. No age from the PS example is used")
files = sorted(glob.glob(os.path.join(REC, "P[0-9][0-9].json")))
objs, issues, rows = {}, [], []
for f in files:
    raw = open(f, "rb").read()
    r = json.loads(raw.decode("utf-8"))
    assert dump(r) == raw
    h = r["household"]
    p = h["primary"]
    hz = p["life_expectancy_age"]
    gap = 0.0
    if h.get("spouse"):
        s = h["spouse"]
        gap = (datetime.date.fromisoformat(s["date_of_birth"]) - datetime.date.fromisoformat(p["date_of_birth"])).days / 365.2425
        hz = max(hz, s["life_expectancy_age"] + gap)
        spouse_claim_in_primary = s["social_security"]["claim_age"] + gap
        spouse_ret_in_primary = s["retirement_age"] + gap
    else:
        spouse_claim_in_primary = spouse_ret_in_primary = 0
    hz = round(hz, 1)
    ages = {"primary retirement age": p["retirement_age"], "withdrawal start age": r["retirement"]["withdrawal_start_age"],
            "primary SS claim age": p["social_security"]["claim_age"], "spouse SS claim (primary's age)": spouse_claim_in_primary,
            "spouse retirement (primary's age)": spouse_ret_in_primary}
    for k, v in ages.items():
        if v and hz <= v:
            issues.append((r["persona_id"], k, round(v, 1), hz))
    old = r["retirement"]["horizon_age"]
    r["retirement"]["horizon_age"] = hz
    for pr in r["provenance"]:
        if pr["field"] == "/retirement/horizon_age":
            pr["note"] = NOTE
    rows.append((r["persona_id"], bool(h.get("spouse")), old, hz, round(gap, 2)))
    objs[f] = r
changed = [x for x in rows if x[2] != x[3]]
print("couples:", sum(1 for x in rows if x[1]), "| changed:", len(changed), "| singles changed:", sum(1 for x in rows if not x[1] and x[2] != x[3]))
print("range of new horizon ages: %.1f to %.1f" % (min(x[3] for x in rows), max(x[3] for x in rows)))
print("sample:", rows[:3])
print("horizon not above some age in the record (retirement / withdrawal / claim ages):", issues if issues else "none")
if not APPLY:
    print("DRY RUN")
    sys.exit(0)
allp = json.loads(open(os.path.join(REC, "all_personas.json"), "rb").read().decode("utf-8"))
new_all = [objs[f] for f in files] if isinstance(allp, list) else dict(allp, personas=[objs[f] for f in files])
for f in files:
    open(f, "wb").write(dump(objs[f]))
open(os.path.join(REC, "all_personas.json"), "wb").write(dump(new_all))


def leaves(o, path=""):
    if isinstance(o, dict):
        for k, v in o.items():
            yield from leaves(v, path + "/" + k)
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from leaves(v, path + "/" + str(i))
    else:
        yield path, o


n = 0
for f in files:
    b = os.path.basename(f)
    old = dict(leaves(json.loads(open(os.path.join(BACKUP, b), "rb").read().decode("utf-8"))))
    new = dict(leaves(json.loads(open(f, "rb").read().decode("utf-8"))))
    assert old.keys() == new.keys(), f
    for k in old:
        if old[k] != new[k]:
            assert k == "/retirement/horizon_age" or (k.startswith("/provenance/") and k.endswith("/note")), (f, k)
            n += 1
print("proof OK: %d changed leaves, all horizon_age or the horizon provenance note" % n)

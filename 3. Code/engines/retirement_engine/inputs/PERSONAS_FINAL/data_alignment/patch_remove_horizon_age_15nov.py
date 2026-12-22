"""15 Nov 2026 (latest): persona schema 0.9.0 -> 0.10.0, at the user's instruction: remove the question that asks the client
the age until which the money must last (`retirement.horizon_age`, Table 1 #11a, added 12 Nov, schema 0.5.0).
The user's reasons: the client would not know it; it is illogical. The engine will instead report the probability that the money lasts to
ages such as 60, 70, 80, 90, 100 (Monte Carlo or other price simulation); lasting is a consequence of the withdrawal rate, not a goal.

What changes in each record (54 files + all_personas.json):
  - `retirement.horizon_age` removed;
  - its provenance entry (the entry whose `field` is `/retirement/horizon_age`) removed;
  - `schema_version` 0.10.0.
Nothing else changes. Before deleting, the script proves nothing was lost: the removed value equals the primary person's age plus the longer
years-left of the household's `life_expectancy_age` values (age = days between date_of_birth and valuation_date / 365.25; tolerance 0.3 year),
so it was a derived synthetic value, not client information.
`checkpoint_ages` (ages at which outcomes are reported) stays; the reporting ages 60-100 belong to the engine and are NOT written into records.
Run with plain `python`. Leaf-by-leaf proof at the end (provenance compared by `field`, because list positions shift)."""
import copy, datetime, json, os, re

PD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
REC = os.path.join(PD, "records")
FIELD = "/retirement/horizon_age"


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


def age(r, who):
    d = datetime.date.fromisoformat(r["valuation_date"]); b = datetime.date.fromisoformat(r["household"][who]["date_of_birth"])
    return (d - b).days / 365.25


def derived_horizon(r):
    pa = age(r, "primary"); yrs = [r["household"]["primary"]["life_expectancy_age"] - pa]
    if r["household"]["spouse"] is not None: yrs.append(r["household"]["spouse"]["life_expectancy_age"] - age(r, "spouse"))
    return pa + max(yrs)


def patch_record(r):
    exp = derived_horizon(r)
    assert abs(exp - r["retirement"]["horizon_age"]) <= 0.3, (r["persona_id"], exp, r["retirement"]["horizon_age"])
    r = copy.deepcopy(r); r["schema_version"] = "0.10.0"
    del r["retirement"]["horizon_age"]
    n = len(r["provenance"]); r["provenance"] = [e for e in r["provenance"] if e["field"] != FIELD]
    assert len(r["provenance"]) == n - 1, (r["persona_id"], "expected exactly one provenance entry")
    assert not any("horizon" in u for u in r["unknown_fields"])
    return r


files = [os.path.join(REC, "P%02d.json" % i) for i in range(1, 55)]
allf = os.path.join(REC, "all_personas.json")
old = {}
for f in files + [allf]:
    s, crlf = read(f)
    assert crlf and dump(json.loads(s)) == s, "unexpected format " + f
    old[f] = json.loads(s)
    assert (old[f]["schema_version"] if f != allf else old[f][0]["schema_version"]) == "0.9.0"
assert old[allf] == [old[f] for f in files]
new = {f: patch_record(old[f]) for f in files}

# Proof BEFORE anything is written. Provenance `field` names repeat inside a record (for example one entry per dependant), so the
# provenance is compared as an ordered list: the new list must equal the old list with exactly the one horizon entry taken out.
removed_values = 0
for f in files:
    a, b = old[f], new[f]
    assert set(a) == set(b), f
    for k in a:
        if k in ("provenance", "schema_version"): continue
        if k == "retirement":
            x = dict(a[k]); y = dict(b[k]); assert x.pop("horizon_age") is not None and "horizon_age" not in y; assert x == y, f
            removed_values += 1
        else:
            assert a[k] == b[k], (f, k)
    assert [e for e in a["provenance"] if e["field"] != FIELD] == b["provenance"], f
    assert len(a["provenance"]) - len(b["provenance"]) == 1, f
    assert b["unknown_fields"] == a["unknown_fields"] and b["schema_version"] == "0.10.0", f
for f in files: write(f, dump(new[f]), True)
write(allf, dump([new[f] for f in files]), True)
assert json.loads(read(allf)[0]) == [json.loads(read(f)[0]) for f in files]
print("removed retirement.horizon_age values:", removed_values, "| removed provenance entries:", len(files))
print("records patched; every other leaf identical (provenance compared as an ordered list); unknown_fields identical; all_personas.json equals the 54 records")

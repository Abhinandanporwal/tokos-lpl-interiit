"""15 Nov 2026 (after the plan-until age removal): persona schema 0.10.0 -> 0.11.0, part 1 of 3 (the 54 records).
At the user's instruction the per-person `life_expectancy_age` is removed too: a client may not know it.
Per record: `household.primary.life_expectancy_age` and `household.spouse.life_expectancy_age` (spouse only when there is one) are deleted, and so are their provenance
entries (the entries whose `field` ends with exactly `/life_expectancy_age`). `flags.short_life_expectancy` is a different field (the client is disabled or terminally ill) and is untouched.
What the script proves (nothing more is claimed): the 89 provenance entries share one source type, one confidence and one source (a public life-table default, not a client answer),
so no client-given value is lost; the number of removed values equals the number of removed provenance entries; every other leaf is identical (provenance compared as an ordered
list); `unknown_fields` are identical (none pointed at this field); the starting version is 0.10.0 and the end version is 0.11.0.
Run with plain `python`."""
import copy, json, os

PD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
REC = os.path.join(PD, "records")
KEY = "life_expectancy_age"


def read(path):
    raw = open(path, "rb").read()
    return raw.decode("utf-8").replace("\r\n", "\n"), b"\r\n" in raw


def write(path, s, crlf):
    if crlf: s = s.replace("\n", "\r\n")
    open(path, "wb").write(s.encode("utf-8"))


def dump(o): return json.dumps(o, indent=1, ensure_ascii=False)


def is_target(e): return e["field"].endswith("/" + KEY)


def patch_record(r):
    r = copy.deepcopy(r); r["schema_version"] = "0.11.0"
    for who in ("primary", "spouse"):
        p = r["household"][who]
        if p is not None: del p[KEY]
    r["provenance"] = [e for e in r["provenance"] if not is_target(e)]
    return r


files = [os.path.join(REC, "P%02d.json" % i) for i in range(1, 55)]
allf = os.path.join(REC, "all_personas.json")
old = {}
for f in files + [allf]:
    s, crlf = read(f)
    assert crlf and dump(json.loads(s)) == s, "unexpected format " + f
    old[f] = json.loads(s)
    assert (old[f]["schema_version"] if f != allf else old[f][0]["schema_version"]) == "0.10.0"
assert old[allf] == [old[f] for f in files]

# what is removed: one default from one source
tgt = [e for f in files for e in old[f]["provenance"] if is_target(e)]
kinds = {(e["source_type"], e["confidence"], e["source"]) for e in tgt}
assert len(kinds) == 1, kinds
print("provenance entries removed:", len(tgt), "| one source type / confidence / source:", sorted(kinds)[0][:2], "|", sorted(kinds)[0][2][:70])
print("distinct note texts among them:", len({e["note"] for e in tgt}))
nvals = sum(1 for f in files for w in ("primary", "spouse") if old[f]["household"][w] is not None)
assert len(tgt) == nvals == 89, (len(tgt), nvals)

new = {f: patch_record(old[f]) for f in files}
# Proof BEFORE writing.
for f in files:
    a, b = old[f], new[f]
    assert set(a) == set(b), f
    for k in a:
        if k in ("provenance", "schema_version", "household"): continue
        assert a[k] == b[k], (f, k)
    for k in a["household"]:
        if k in ("primary", "spouse"):
            if a["household"][k] is None: assert b["household"][k] is None; continue
            x = dict(a["household"][k]); assert x.pop(KEY) is not None and KEY not in b["household"][k]; assert x == b["household"][k], (f, k)
        else:
            assert a["household"][k] == b["household"][k], (f, k)
    assert [e for e in a["provenance"] if not is_target(e)] == b["provenance"], f
    assert not any(KEY in u for u in a["unknown_fields"]) and a["unknown_fields"] == b["unknown_fields"], f
    assert a["flags"] == b["flags"] and b["schema_version"] == "0.11.0", f
for f in files: write(f, dump(new[f]), True)
write(allf, dump([new[f] for f in files]), True)
assert json.loads(read(allf)[0]) == [json.loads(read(f)[0]) for f in files]
print("removed values:", nvals, "| removed provenance entries:", len(tgt))
print("records patched; every other leaf identical (provenance compared as an ordered list); unknown_fields and flags identical; all_personas.json equals the 54 records")

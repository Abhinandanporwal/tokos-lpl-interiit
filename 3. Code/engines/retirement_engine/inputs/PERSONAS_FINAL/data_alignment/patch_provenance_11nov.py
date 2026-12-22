"""Patch of 11 Nov 2026: provenance text of /tax_inputs/deduction_method in the 54 persona records.

Only the `source` and `note` strings of that one provenance entry change. No value, no schema field and no
other provenance entry is touched. The script
  1. refuses to run unless every file round-trips byte for byte (indent 1, CRLF, no trailing newline),
  2. patches P01..P54.json and all_personas.json,
  3. re-reads the old files from BACKUP_DIR and proves that the only differences are those two strings.
Run:  python patch_provenance_11nov.py <backup_dir>      (backup_dir = a copy of personas/records made before the run)
"""
import glob, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
REC = os.path.join(HERE, "..", "records")
BACKUP = sys.argv[1]

OLD_SOURCE = "team rule vs 2026 standard deduction (IRS) plus 65+ addition (tax team data)"
OLD_NOTE = "itemized estimate = 4% x mortgage + min($40,000, 1% x home value + estimated state income tax); placeholder rates"
NEW_SOURCE = "team rule vs 2026 standard deduction and 65+ additions (IRS figures, loop-verified 11 Nov 2026, TAX_DATA_STANDARD federal_facts FED-02)"
NEW_NOTE = (OLD_NOTE + ". 11 Nov: the 2026 SALT cap is $40,400, reduced by 30% of modified AGI above $505,000 and not below $10,000 "
            "(loop, GOV records, TAX_DATA_STANDARD FED-06); recomputed with that cap and the phase-down (earned income taken as MAGI, as the placeholder rule does), this persona's choice is unchanged. "
            "The $40,000 cap and 'state top rate x 0.5 x earnings' remain placeholders, and the state top rate is the tax team's value")


def dump(obj):
    return json.dumps(obj, indent=1, ensure_ascii=False).replace("\n", "\r\n").encode("utf-8")


def patch_record(rec):
    hits = [p for p in rec["provenance"] if p["field"] == "/tax_inputs/deduction_method"]
    assert len(hits) == 1, rec["persona_id"]
    p = hits[0]
    assert p["source"] == OLD_SOURCE and p["note"] == OLD_NOTE, rec["persona_id"]
    p["source"], p["note"] = NEW_SOURCE, NEW_NOTE


files = sorted(glob.glob(os.path.join(REC, "P[0-9][0-9].json"))) + [os.path.join(REC, "all_personas.json")]
assert len(files) == 55
raws = {}
for f in files:
    raw = open(f, "rb").read()
    obj = json.loads(raw.decode("utf-8"))
    assert dump(obj) == raw, "round trip differs: " + f
    raws[f] = (raw, obj)

for f, (raw, obj) in raws.items():
    if os.path.basename(f) == "all_personas.json":
        recs = obj if isinstance(obj, list) else obj["personas"]
        for r in recs:
            patch_record(r)
    else:
        patch_record(obj)
    open(f, "wb").write(dump(obj))

# proof: compare with the backup, leaf by leaf
changed_total = 0


def leaves(o, path=""):
    if isinstance(o, dict):
        for k, v in o.items():
            yield from leaves(v, path + "/" + k)
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from leaves(v, path + "/" + str(i))
    else:
        yield path, o


for f in files:
    old = dict(leaves(json.loads(open(os.path.join(BACKUP, os.path.basename(f)), "rb").read().decode("utf-8"))))
    new = dict(leaves(json.loads(open(f, "rb").read().decode("utf-8"))))
    assert old.keys() == new.keys(), f
    diff = [k for k in old if old[k] != new[k]]
    per_file = 1 if os.path.basename(f) != "all_personas.json" else 54
    assert len(diff) == 2 * per_file, (f, len(diff))
    assert all(k.endswith("/source") or k.endswith("/note") for k in diff), f
    changed_total += len(diff)
print("patched", len(files), "files; changed strings:", changed_total, "(2 per record, 54 records in 55 files -> 216 expected)")
assert changed_total == 2 * 54 * 2
print("OK")

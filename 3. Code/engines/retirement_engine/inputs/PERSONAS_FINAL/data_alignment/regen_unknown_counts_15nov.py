"""15 Nov 2026: regenerate the 'Fields unknown' column of PERSONAS.md Table 3 and the 'Unknown fields' column of records/SUMMARY.md after the 0.7.0 patch.
Old counts come from the backup records and must equal the text now in the documents (mismatches are listed); new counts come from the current records.
Usage: python regen_unknown_counts_15nov.py <backup_personas_dir> [--apply]"""
import glob, json, os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__)); PD = os.path.abspath(os.path.join(HERE, ".."))
BK = sys.argv[1]; APPLY = "--apply" in sys.argv
def load(d): return {(r := json.load(open(f, encoding="utf-8")))["persona_id"]: len(r["unknown_fields"]) for f in sorted(glob.glob(os.path.join(d, "P[0-9][0-9].json")))}
OLD, NEW = load(os.path.join(BK, "records")), load(os.path.join(PD, "records"))
def fix(path, col_name, offset_from_end):   # only the table whose header line contains col_name is touched
    raw = open(path, "rb").read().decode("utf-8"); crlf = "\r\n" in raw; lines = raw.replace("\r\n", "\n").split("\n"); mism = []; n = 0
    active = False
    for i, l in enumerate(lines):
        if l.startswith("|") and col_name in l and "ID" in l.split("|")[1]: active = True; continue
        if not l.startswith("|"): active = False
        if not active: continue
        m = re.match(r"^\| (P\d\d) \|", l)
        if not m: continue
        cells = l.split(" | "); pid = m.group(1)
        idx = len(cells) - offset_from_end   # index of the count cell
        cur = cells[idx].strip(" |")
        if cur != str(OLD[pid]): mism.append((pid, cur, OLD[pid]))
        cells[idx] = str(NEW[pid]) + (" |" if offset_from_end == 1 else ""); lines[i] = " | ".join(cells); n += 1
    print(os.path.basename(path), "rows", n, "| doc != old record count:", mism)
    if APPLY: open(path, "wb").write(("\r\n" if crlf else "\n").join(lines).encode("utf-8"))
fix(os.path.join(PD, "PERSONAS.md"), "Fields unknown", 2)      # ... | Fields unknown | Real households behind it |
fix(os.path.join(PD, "records", "SUMMARY.md"), "Unknown fields", 1)  # ... | Deduction | Unknown fields |
print("old range", min(OLD.values()), max(OLD.values()), "new range", min(NEW.values()), max(NEW.values()), "| persons changed:", sum(1 for k in OLD if OLD[k] != NEW[k]), "| pointers added:", sum(NEW[k] - OLD[k] for k in OLD))

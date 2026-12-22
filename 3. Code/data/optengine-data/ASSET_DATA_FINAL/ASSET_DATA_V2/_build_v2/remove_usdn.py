"""Remove the product USDN from the LIVE tables of ASSET_DATA_V2 (13 Nov 2026, user decision: identity unknown -> remove).

Usage: python -I remove_usdn.py <ASSET_DATA_V2> [--apply]
Without --apply: dry run (counts only). With --apply: backs up every touched file and the removed rows into
removed_products/USDN_2026-11-13/, rewrites the live files by BYTE-EXACT line filtering (every other line is untouched),
updates table_row_counts.csv and V2_MANIFEST.csv for the touched files, and runs its own proof.
Not touched on purpose: CONVERSION_LOG.csv (history of how the folder was built), ASSET_DATA_STANDARD / ASSET_DATA_COMPILED (frozen), the *.BACKUP_* files, pending_fills (history).
"""
import sys, os, hashlib, shutil, csv, collections
V2 = sys.argv[1]; APPLY = "--apply" in sys.argv
Q = os.path.join(V2, "removed_products", "USDN_2026-11-13")
# file -> function(line_bytes) -> True when the line is a USDN row
def starts(prefix): return lambda b: b.startswith(prefix)
FILES = {
    os.path.join("02_ETFs_and_mutual_funds", "prices.csv"): starts(b"USDN,"),
    "products.csv": lambda b: b.startswith(b"prices,USDN,"),
    "DATA_INVENTORY_PRODUCTS.csv": starts(b"USDN,"),
    "sources.csv": starts(b"02_ETFs_and_mutual_funds\\price_nav\\teammates_dataset_currency_ETFs\\usdn.csv,"),
    os.path.join("other_tables", "fund_tax_character", "fund_qualified_dividend_share.csv"): starts(b"USDN,"),
}
def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for ch in iter(lambda: fh.read(1 << 20), b""): h.update(ch)
    return h.hexdigest()
plan = {}
for rel, is_u in FILES.items():
    p = os.path.join(V2, rel); kept = removed = 0
    with open(p, "rb") as fh:
        for line in fh:
            if is_u(line): removed += 1
            else: kept += 1
    plan[rel] = (kept, removed); print("%-80s kept %8d  removed %5d" % (rel, kept, removed))
if not APPLY: sys.exit("dry run only (add --apply)")
if os.path.exists(Q): sys.exit("quarantine folder already exists: " + Q + " (already applied?)")
os.makedirs(os.path.join(Q, "backups")); os.makedirs(os.path.join(Q, "removed_rows"))
before = {}
for rel, is_u in FILES.items():
    p = os.path.join(V2, rel); name = rel.replace(os.sep, "__")
    shutil.copy2(p, os.path.join(Q, "backups", name + ".BACKUP"))
    before[rel] = sha(p); tmp = p + ".tmp_remove_usdn"
    with open(p, "rb") as src, open(tmp, "wb") as keep, open(os.path.join(Q, "removed_rows", name), "wb") as rem:
        header = None
        for i, line in enumerate(src):
            if i == 0: header = line; keep.write(line); rem.write(line); continue
            (rem if is_u(line) else keep).write(line)
    os.replace(tmp, p)
# row counts for table_row_counts.csv: recompute the 02 prices count from the file itself
n = sum(1 for _ in open(os.path.join(V2, "02_ETFs_and_mutual_funds", "prices.csv"), "rb")) - 1
trc = os.path.join(V2, "table_row_counts.csv"); shutil.copy2(trc, os.path.join(Q, "backups", "table_row_counts.csv.BACKUP"))
lines = open(trc, "rb").read().split(b"\n"); out = []
for l in lines:
    if l.startswith(b"prices,02_ETFs_and_mutual_funds,"):
        nl = b"\r" if l.endswith(b"\r") else b""; l = b"prices,02_ETFs_and_mutual_funds," + str(n).encode() + nl
    out.append(l)
open(trc, "wb").write(b"\n".join(out))
# manifest: refresh bytes + sha256 of the touched files
mf = os.path.join(V2, "V2_MANIFEST.csv"); shutil.copy2(mf, os.path.join(Q, "backups", "V2_MANIFEST.csv.BACKUP"))
touched = set(r.replace(os.sep, "\\") for r in list(FILES) + ["table_row_counts.csv"])
rows = list(csv.reader(open(mf, encoding="utf-8", newline=""))); upd = 0
for r in rows[1:]:
    if r[0] in touched:
        p = os.path.join(V2, r[0].replace("\\", os.sep)); r[1] = str(os.path.getsize(p)); r[2] = sha(p); upd += 1
with open(mf, "w", encoding="utf-8", newline="") as fh: csv.writer(fh, quoting=csv.QUOTE_ALL).writerows(rows)
print("manifest rows updated:", upd, "of", len(touched))
# PROOF
ok = True
for rel, is_u in FILES.items():
    p = os.path.join(V2, rel); data = open(p, "rb").read()
    k, r = plan[rel]; nl = data.count(b"\n") + (0 if data.endswith(b"\n") else 1)
    still = [1 for l in data.split(b"\n") if is_u(l)]
    c1 = (nl == k); c2 = not still; ok &= c1 and c2
    rem_n = sum(1 for _ in open(os.path.join(Q, "removed_rows", rel.replace(os.sep, "__")), "rb")) - 1
    c3 = (rem_n == r); ok &= c3
    # original = kept + removed - 1 header counted twice -> rows add up
    print("PROOF", "PASS" if (c1 and c2 and c3) else "FAIL", rel, "| lines now", nl, "expected", k, "| USDN rows left", len(still), "| removed rows saved", rem_n, "expected", r)
# per-product counts in prices.csv unchanged for every other product
c_new = collections.Counter(); c_bak = collections.Counter()
for l in open(os.path.join(V2, "02_ETFs_and_mutual_funds", "prices.csv"), "rb"): c_new[l.split(b",", 1)[0]] += 1
for l in open(os.path.join(Q, "backups", "02_ETFs_and_mutual_funds__prices.csv.BACKUP"), "rb"): c_bak[l.split(b",", 1)[0]] += 1
diff = {k: (c_bak[k], c_new.get(k, 0)) for k in c_bak if k != b"USDN" and c_bak[k] != c_new.get(k, 0)}
print("PROOF", "PASS" if not diff and b"USDN" not in c_new and c_bak[b"USDN"] == 2511 else "FAIL", "per-product row counts in prices.csv unchanged for all other products;", len(c_new) - 1, "products now,", len(c_bak) - 1, "before")
ok &= (not diff and b"USDN" not in c_new)
print("ALL PASS" if ok else "SOMETHING FAILED: restore from", os.path.join(Q, "backups"))

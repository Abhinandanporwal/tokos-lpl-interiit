"""Final rebuild and zip of the asset data and the cost data (13 Nov 2026).

  python -I build_release.py <project root> <release folder (must not exist)> [--forbid TEXT ...]

What it does, in this order, stopping at the first failed check:
 1. counts the live tables of ASSET_DATA_V2 and checks that LIMITATIONS_AND_CONSTRAINTS.md (asset and cost) names every label that occurs, with the right row counts;
 2. copies an ALLOWLIST of files into <release>/ASSET_DATA_V2 and <release>/COSTS_V2 (no downloaded documents, no backups, no removed products, no frozen _build scripts);
 3. writes the catalogue files of the release from the tables as they are now (products.csv, table_row_counts.csv, PRODUCT_CATALOGUE.csv, README.md) and moves the
    documents that describe the frozen data into frozen_state_documents_2026-11-11/;
 4. replaces the absolute project path by <PROJECT_ROOT> in text files and stops if any forbidden text (given on the command line, never stored here) is left;
 5. checks that the removed product USDN is in no table;
 6. writes RELEASE_MANIFEST.csv (path, bytes, SHA-256), zips each folder, re-reads the zip and compares every entry with the manifest;
 7. runs COSTS_V2/_build/zip_stayout_check.py on each finished zip.
The working folders are only read.
"""
import csv, os, sys, shutil, hashlib, zipfile, collections, re, subprocess, datetime
csv.field_size_limit(10 ** 9)
ROOT = os.path.abspath(sys.argv[1]); REL = os.path.abspath(sys.argv[2])
FORBID = [sys.argv[i + 1] for i, a in enumerate(sys.argv) if a == "--forbid"]
V2 = os.path.join(ROOT, "ASSET_DATA_V2"); CO = os.path.join(ROOT, "COSTS_V2"); DATE = "2026-11-13"
if os.path.exists(REL): raise SystemExit("release folder exists already: " + REL)
T = [("01", "01_Equities_and_indices"), ("02", "02_ETFs_and_mutual_funds"), ("03", "03_Bonds_and_nominal_Treasuries"), ("04", "04_TIPS"), ("05", "05_Cash_and_T-bills"),
     ("06", "06_Gold_and_commodities"), ("07", "07_Bitcoin_and_Ethereum"), ("08", "08_Real_estate_listed_REIT_or_fund"), ("10", "10_Annuities"), ("12", "12_Cross_cutting_inflation_and_reference")]
KEYS = {"prices": ("product_id", "date"), "distributions": ("product_id", "ex_date"), "splits": ("product_id", "date"), "series": ("series_id", "date"),
        "series_annual": ("series_id", "year"), "facts": ("product_id", "as_of_date")}
def n(x): return "{:,}".format(x)
def stop(msg): raise SystemExit("STOP: " + msg)

# ------------------------------------------------------------------ 1. live counts
print("1. counting the live tables ...", flush=True)
rowcount = collections.OrderedDict(); prodstats = collections.OrderedDict(); status = collections.Counter(); qstat = collections.Counter()
cat = collections.OrderedDict()
def C(pid, folder):
    if pid not in cat:
        cat[pid] = dict(product_id=pid, domain_folder=folder, excluded_product="no", price_rows=0, price_sources=set(), price_fields=set(), first_price_date="", last_price_date="",
                        distribution_rows=0, distribution_sources=set(), payments=set(), first_payment_date="", last_payment_date="", payments_with_qualified_value=set(),
                        split_event_rows=0, labels=set())
    return cat[pid]
for tb, folder in T:
    for table, (idc, dc) in KEYS.items():
        p = os.path.join(V2, folder, table + ".csv")
        if not os.path.exists(p): continue
        k = 0
        with open(p, encoding="utf-8-sig", newline="") as fh:
            for r in csv.DictReader(fh):
                k += 1; pid = r[idc]; d = r[dc] or (r.get("record_date", "") if table == "distributions" else "")
                if table == "facts": d = ""          # same convention as the frozen catalogue: a facts row has no date range
                st = prodstats.setdefault((table, pid, r.get("source_file", "")), [0, "", ""])
                st[0] += 1
                if d:
                    if not st[1] or d < st[1]: st[1] = d
                    if not st[2] or d > st[2]: st[2] = d
                ds = r.get("data_status", "")
                if ds: status[(table, ds)] += 1
                if table == "prices":
                    c = C(pid, folder); c["price_rows"] += 1; c["price_sources"].add(r["source_file"]); c["price_fields"].add(r["price_field"])
                    if not c["first_price_date"] or d < c["first_price_date"]: c["first_price_date"] = d
                    if d > c["last_price_date"]: c["last_price_date"] = d
                    if ds: c["labels"].add(ds)
                    if ds == "excluded_product": c["excluded_product"] = "yes"
                elif table == "distributions":
                    c = C(pid, folder); c["distribution_rows"] += 1; c["distribution_sources"].add(r["source_file"]); c["payments"].add(d)
                    if not c["first_payment_date"] or d < c["first_payment_date"]: c["first_payment_date"] = d
                    if d > c["last_payment_date"]: c["last_payment_date"] = d
                    if ds: c["labels"].add(ds)
                    qs = r["qualified_income_status"]; qstat[qs] += 1
                    if r["qualified_income"] != "": c["payments_with_qualified_value"].add(d)
                elif table == "splits":
                    C(pid, folder)["split_event_rows"] += 1
        rowcount[(table, folder)] = k
tc = os.path.join(V2, "other_tables", "fund_tax_character")
share_basis = collections.Counter(r["basis"] for r in csv.DictReader(open(os.path.join(tc, "fund_qualified_dividend_share.csv"), encoding="utf-8-sig")))
comp_rows = list(csv.DictReader(open(os.path.join(tc, "fund_payment_character.csv"), encoding="utf-8-sig")))
char_status = collections.Counter(r["character_status"] for r in comp_rows)
known_char = collections.Counter(r["product_id"] for r in comp_rows if r["character_status"] != "unknown")
tot = collections.Counter()
for (table, folder), k in rowcount.items(): tot[table] += k
print("   rows:", dict(tot)); print("   products with prices:", len([1 for c in cat.values() if c["price_rows"]]))
if any(c["product_id"] == "USDN" for c in cat.values()): stop("USDN is in a live table")

# ---- limitations completeness (asset)
lim = open(os.path.join(V2, "LIMITATIONS_AND_CONSTRAINTS.md"), encoding="utf-8").read()
def need(label, counts=()):
    lines = [l for l in lim.splitlines() if label in l]
    if not lines: stop("asset limitations file does not mention the label " + label)
    for c in counts:
        if not any(n(c) in l for l in lines): stop("asset limitations file: label %s is not given with its count %s" % (label, n(c)))
bylabel = collections.defaultdict(list)
for (table, ds), k in status.items(): bylabel[ds].append(k)
for ds, ks in bylabel.items(): need(ds, ks if ds != "split_adjusted" else [status[("distributions", ds)], status[("prices", ds)]])
for qs, k in qstat.items(): need(qs, [k])
for b, k in share_basis.items(): need(b, [k])
for s_, k in char_status.items(): need(s_, [k])
for must in ("Survivorship", "USDN", "ONEQ", "NOBL", "not checked", "Not a public data set", "frozen_state_documents_2026-11-11"):
    if must not in lim: stop("asset limitations file lacks: " + must)
print("   asset limitations file names all %d data_status labels, %d qualified statuses, %d share bases, %d character statuses with their counts" % (len(bylabel), len(qstat), len(share_basis), len(char_status)))
# ---- limitations completeness (cost)
clim = open(os.path.join(CO, "LIMITATIONS_AND_CONSTRAINTS.md"), encoding="utf-8").read()
rules = list(csv.DictReader(open(os.path.join(CO, "COST_TIERS_RULES.csv"), encoding="utf-8")))
ptab = list(csv.DictReader(open(os.path.join(CO, "COST_TABLE_BY_PRODUCT.csv"), encoding="utf-8")))
obs = list(csv.DictReader(open(os.path.join(CO, "cost_observations.csv"), encoding="utf-8")))
srcs = list(csv.DictReader(open(os.path.join(CO, "source_register.csv"), encoding="utf-8")))
for s_ in {r["status"] for r in rules}:
    if "`%s`" % s_ not in clim: stop("cost limitations file does not explain the status " + s_)
n_asm = sum(1 for r in ptab if r["spread_status"] == "ASSUMPTION_no_own_figure")
for must in ("ASSUMPTION_no_own_figure", "%d of %d" % (n_asm, sum(1 for r in ptab if r["instrument_kind"] == "etf")), "%d rows" % len(obs), "%d sources" % len(srcs)):
    if must not in clim: stop("cost limitations file lacks: " + must)
if any(o["quote_verified_in_saved_file"] != "yes" for o in obs): stop("an observation without a verified quote")
live_ids = {c["product_id"] for c in cat.values() if c["price_rows"]}
if {r["product_id"] for r in ptab} != live_ids: stop("the cost table's products are not the products of the live price tables")
print("   cost limitations file explains all %d rule statuses; cost table covers the %d live products; %d observations, %d sources" % (len({r["status"] for r in rules}), len(live_ids), len(obs), len(srcs)))

# ------------------------------------------------------------------ 2. allowlist copy
print("2. copying the allowlist ...", flush=True)
RA = os.path.join(REL, "ASSET_DATA_V2"); RC = os.path.join(REL, "COSTS_V2"); FZ = "frozen_state_documents_2026-11-11"
copied = []
def cp(src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True); shutil.copyfile(src, dst); copied.append(dst)
def bad_name(rel):
    low = rel.replace("\\", "/").lower()
    return ("backup" in low) or ("__pycache__" in low) or ("/raw/" in "/" + low) or ("/manual/" in "/" + low) or low.endswith(".tmp_p11")
for tb, folder in T:
    for f in sorted(os.listdir(os.path.join(V2, folder))):
        if f.endswith(".csv") and not bad_name(f): cp(os.path.join(V2, folder, f), os.path.join(RA, folder, f))
for sub in ("other_tables", "sec_annual_filings", "schemas"):
    for dp, _, fs in os.walk(os.path.join(V2, sub)):
        for f in sorted(fs):
            rel = os.path.relpath(os.path.join(dp, f), V2)
            if not bad_name(rel): cp(os.path.join(dp, f), os.path.join(RA, rel))
for f in ("FILL_REGISTER.csv", "sources.csv", "README_V2.md", "NOTE_expense_ratio_do_not_double_count.md", "LIMITATIONS_AND_CONSTRAINTS.md"):
    cp(os.path.join(V2, f), os.path.join(RA, f))
for f in sorted(os.listdir(os.path.join(V2, "CHANGES"))):
    p = os.path.join(V2, "CHANGES", f)
    if os.path.isfile(p) and f.lower().endswith((".csv", ".txt")): cp(p, os.path.join(RA, "CHANGES", f))
for f in sorted(os.listdir(os.path.join(V2, "_build_v2"))):
    if f.endswith(".py") and not bad_name(f): cp(os.path.join(V2, "_build_v2", f), os.path.join(RA, "_build_v2", f))
# pending_fills: our own reports and logs only (csv, txt), never a downloaded document
downloaded = set()
for dp, _, fs in os.walk(os.path.join(V2, "pending_fills")):
    for f in fs:
        if f in ("FETCH_LOG.csv", "DOWNLOAD_LOG.csv"):
            for r in csv.reader(open(os.path.join(dp, f), encoding="utf-8-sig", newline="")):
                for cell in r:
                    b = os.path.basename(cell.replace("\\", "/"))
                    if "." in b and len(b) < 200: downloaded.add(b.lower())
skipped_dl = 0
for dp, _, fs in os.walk(os.path.join(V2, "pending_fills")):
    for f in sorted(fs):
        rel = os.path.relpath(os.path.join(dp, f), V2)
        if bad_name(rel) or not f.lower().endswith((".csv", ".txt")): continue
        if f.lower() in downloaded and f not in ("FETCH_LOG.csv", "DOWNLOAD_LOG.csv"): skipped_dl += 1; continue
        cp(os.path.join(dp, f), os.path.join(RA, rel))
for f in ("README.md", "DATA_DECISIONS_AND_LIMITATIONS.md", "DATA_INVENTORY_COMPLETE_vs_INCOMPLETE.md", "DATA_INVENTORY_PRODUCTS.csv", "products.csv", "table_row_counts.csv",
          "VERIFICATION_REPORT.csv", "VERIFICATION_SUMMARY.md", "FINAL_MANIFEST.csv", "CONVERSION_LOG.csv", "duplicate_key_report.csv"):
    cp(os.path.join(V2, f), os.path.join(RA, FZ, f))
n_asset = len(copied)
for dp, _, fs in os.walk(CO):
    for f in sorted(fs):
        rel = os.path.relpath(os.path.join(dp, f), CO)
        if bad_name(rel) or rel.replace("\\", "/").startswith(("sources/raw/", "sources/manual/")): continue
        cp(os.path.join(dp, f), os.path.join(RC, rel))
print("   asset files copied:", n_asset, "| cost files copied:", len(copied) - n_asset, "| pending_fills files skipped because a fetch log names them as downloads:", skipped_dl)

# ------------------------------------------------------------------ 3. catalogue files of the release
print("3. writing the catalogue files ...", flush=True)
def wcsv(path, header, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n"); w.writerow(header); w.writerows(rows)
wcsv(os.path.join(RA, "table_row_counts.csv"), ["table", "domain_folder", "rows"], [[t, f, k] for (t, f), k in sorted(rowcount.items())])
wcsv(os.path.join(RA, "products.csv"), ["table", "product_or_series_id", "source_file", "rows", "first_date", "last_date"], [[t, pid, sf, v[0], v[1], v[2]] for (t, pid, sf), v in sorted(prodstats.items())])
# self-check against the frozen catalogue for the tables that were never changed
frozen = {(r["table"], r["product_or_series_id"], r["source_file"]): (r["rows"], r["first_date"], r["last_date"]) for r in csv.DictReader(open(os.path.join(V2, "products.csv"), encoding="utf-8-sig"))}
mism = [k for k, v in prodstats.items() if k[0] in ("series", "series_annual", "facts") and frozen.get(k) != (str(v[0]), v[1], v[2])]
print("   products.csv: %d rows; unchanged tables (series, series_annual, facts) that differ from the frozen catalogue: %d" % (len(prodstats), len(mism)))
if mism: stop("the regenerated catalogue disagrees with the frozen one on unchanged tables, e.g. %s" % (mism[:3],))
ch = ["product_id", "domain_folder", "excluded_product", "price_rows", "price_sources", "price_fields", "first_price_date", "last_price_date", "distribution_rows", "distribution_sources",
      "payments", "first_payment_date", "last_payment_date", "payments_with_qualified_value", "payments_with_known_tax_character", "split_event_rows", "data_status_labels_present"]
wcsv(os.path.join(RA, "PRODUCT_CATALOGUE.csv"), ch, [[c["product_id"], c["domain_folder"], c["excluded_product"], c["price_rows"], len(c["price_sources"]), ";".join(sorted(c["price_fields"])),
      c["first_price_date"], c["last_price_date"], c["distribution_rows"], len(c["distribution_sources"]), len(c["payments"]), c["first_payment_date"], c["last_payment_date"],
      len(c["payments_with_qualified_value"]), known_char.get(c["product_id"], 0) if c["domain_folder"][:2] != "01" else "", c["split_event_rows"], ";".join(sorted(c["labels"]))] for c in sorted(cat.values(), key=lambda c: (c["domain_folder"], c["product_id"]))])
open(os.path.join(RA, FZ, "READ_ME_FIRST.md"), "w", encoding="utf-8", newline="\n").write(
"# Documents of the FROZEN data set (11 Nov 2026)\n\nThese files were written for `ASSET_DATA_STANDARD`, the data frozen on 2026-11-11, and were NOT regenerated. They are true for the frozen data only. "
"Examples of what is no longer true: stocks now have dividend rows; three money-market funds now have income rows; the product USDN was removed on 13 Nov 2026 (these files may still name it); "
"the distribution tables have four more columns. `products.csv` and `table_row_counts.csv` here are the frozen catalogue; the current ones are in the folder above. "
"`FINAL_MANIFEST.csv` lists the hashes of the frozen files, not of this release (see `RELEASE_MANIFEST.csv`).\n")
readme = """# ASSET DATA - final release of {date}

Read `LIMITATIONS_AND_CONSTRAINTS.md` before using any table. `README_V2.md` is the full history of every correction and fill; `FILL_REGISTER.csv` has one row per correction or fill.

## What is here
| folder / file | content |
|---|---|
| `01_...` to `12_...` | the tables, one folder per asset class: `prices.csv` ({prices} rows in all), `distributions.csv` ({dist}), `splits.csv` ({splits}), `series.csv` ({series}), `series_annual.csv` ({sa}), `facts.csv` ({facts}) |
| `other_tables/` | tables that do not fit the six shapes; `other_tables/fund_tax_character/` holds the tax character of fund payments |
| `sec_annual_filings/` | figures read from SEC annual reports |
| `schemas/` | one JSON schema per table shape (column meanings) |
| `PRODUCT_CATALOGUE.csv` | one row per product, computed from the tables as they are now: {nprod} products with prices, {nexcl} of them flagged `excluded_product` |
| `products.csv`, `table_row_counts.csv` | per source file: rows and date range; rows per table (computed now) |
| `FILL_REGISTER.csv`, `CHANGES/` | what was changed after the freeze, with before / after evidence |
| `pending_fills/` | our own check reports and download logs behind the fills (the downloaded documents themselves are not included) |
| `_build_v2/` | the scripts that made and proved the changes |
| `{fz}/` | documents written for the frozen data of 11 Nov; not regenerated (read its note first) |
| `RELEASE_MANIFEST.csv` | every file of this release with size and SHA-256 |

## How to read a table
- An EMPTY cell means not known, never zero.
- Every row carries `source_file` and `source_row`. The same product can have rows from several sources: choose ONE source per product, never add sources together.
- `data_status` empty = exactly as collected (except the `qualified_income` cell of a distribution row, which has its own `qualified_income_status`); otherwise the label says what was done (list with counts in the limitations file, section 12); `fill_id` points to the register.
- `qualified_income` is filled per payment where known; read it with `qualified_income_status` and `qualified_income_basis`.
- Prices are split-adjusted. `splits.csv` records split events; do not apply them again.
- Fund prices and distributions already contain the fund's expense ratio (`NOTE_expense_ratio_do_not_double_count.md`).
- The product USDN is not in this release. The frozen folders (not part of this release) still contain it.

## Not for publication
The source licences do not allow redistribution of several inputs (see the limitations file, section 9). This archive is for the team's own work.

## Proofs run on the working folder on {date} (all PASS)
`prove_v2_changes.py` (only registered differences from the frozen tables), `prove_qualified_column.py`, `prove_payment_character.py`, `prove_muni_fix.py`, `prove_fund_tax_update.py`, `prove_proxy_step.py`. Paths inside the scripts and reports are relative to the working folder; in text files of this release the absolute project path was replaced by `<PROJECT_ROOT>`.
""".format(date=DATE, prices=n(tot["prices"]), dist=n(tot["distributions"]), splits=n(tot["splits"]), series=n(tot["series"]), sa=n(tot["series_annual"]), facts=n(tot["facts"]),
           nprod=len(live_ids), nexcl=sum(1 for c in cat.values() if c["excluded_product"] == "yes"), fz=FZ)
open(os.path.join(RA, "README.md"), "w", encoding="utf-8", newline="\n").write(readme)

# ------------------------------------------------------------------ 4. scrub paths, forbidden text
print("4. scrubbing absolute paths and scanning ...", flush=True)
variants = []
for v in (ROOT, ROOT.replace("\\", "/"), ROOT.replace("\\", "\\\\")):
    variants += [v.encode("utf-8"), v.lower().encode("utf-8")]
scrubbed = []; allfiles = []
for dp, _, fs in os.walk(REL):
    for f in fs: allfiles.append(os.path.join(dp, f))
TEXT = (".csv", ".md", ".txt", ".py", ".json", ".js")
for p in allfiles:
    if not p.lower().endswith(TEXT): continue
    b = open(p, "rb").read(); b2 = b
    for v in variants: b2 = b2.replace(v, b"<PROJECT_ROOT>")
    if b2 != b: open(p, "wb").write(b2); scrubbed.append(os.path.relpath(p, REL))
print("   files in which the project path was replaced:", len(scrubbed), scrubbed[:6])
hits = []
home = "c:" + "\\" + "users" + "\\"            # written in pieces so that this script does not match its own search
pats = [x.lower().encode("utf-8") for x in FORBID] + [home.encode("utf-8"), home.replace("\\", "/").encode("utf-8")]
for p in allfiles:
    low = open(p, "rb").read().lower()
    for pat in pats:
        if pat in low: hits.append((os.path.relpath(p, REL), "forbidden text #%d" % (pats.index(pat) + 1))); break
# e-mail addresses anywhere in the release: the files are listed, the addresses are NEVER printed
import re as _re
EMAIL = _re.compile(rb"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
mail_files = {}
for p_ in allfiles:
    if p_.lower().endswith(TEXT):
        k_ = len(EMAIL.findall(open(p_, "rb").read()))
        if k_: mail_files[os.path.relpath(p_, REL)] = k_
print("   e-mail-like strings: %d in %d files %s" % (sum(mail_files.values()), len(mail_files), sorted(mail_files)[:6]))
if mail_files and "--allow-email-files" not in sys.argv: stop("e-mail-like strings found; inspect the files listed and pass --allow-email-files if they are only product or address text")
if hits: stop("personal path or forbidden text left in %d files, e.g. %s" % (len(hits), hits[:5]))
print("   forbidden texts given: %d; files scanned: %d; hits: 0" % (len(FORBID), len(allfiles)))

# ------------------------------------------------------------------ 5. USDN
usdn_tables = []; usdn_text = []
for p in allfiles:
    rel = os.path.relpath(p, REL)
    if b"USDN" in open(p, "rb").read():
        usdn_text.append(rel)
        if FZ not in rel and os.path.basename(p) in ("prices.csv", "distributions.csv", "splits.csv", "products.csv", "PRODUCT_CATALOGUE.csv", "COST_TABLE_BY_PRODUCT.csv", "COVERAGE_BY_PRODUCT.csv", "table_row_counts.csv", "liquidity_spread_estimates.csv"):
            usdn_tables.append(rel)
if usdn_tables: stop("USDN found in a table of the release: %s" % usdn_tables)
print("5. USDN is in no table of the release; the name still occurs as text (history, notes) in %d files:" % len(usdn_text)); [print("     ", x) for x in usdn_text]

# ------------------------------------------------------------------ 6. manifest + zip + verify
def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for blk in iter(lambda: fh.read(1 << 20), b""): h.update(blk)
    return h.hexdigest()
zips = []
for name, folder in (("ASSET_DATA_V2", RA), ("COSTS_V2", RC)):
    man = []
    for dp, _, fs in os.walk(folder):
        for f in sorted(fs):
            p = os.path.join(dp, f); man.append([os.path.relpath(p, folder).replace("\\", "/"), os.path.getsize(p), sha(p)])
    man.sort()
    wcsv(os.path.join(folder, "RELEASE_MANIFEST.csv"), ["path", "bytes", "sha256"], man)
    zp = os.path.join(REL, "%s_%s.zip" % (name, DATE))
    with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as z:
        for rel, _, _ in man: z.write(os.path.join(folder, rel.replace("/", os.sep)), name + "/" + rel)
        z.write(os.path.join(folder, "RELEASE_MANIFEST.csv"), name + "/RELEASE_MANIFEST.csv")
    with zipfile.ZipFile(zp) as z:
        if z.testzip() is not None: stop("zip test failed: " + zp)
        names = {i.filename: i for i in z.infolist()}
        if len(names) != len(man) + 1: stop("zip entry count %d, expected %d" % (len(names), len(man) + 1))
        for rel, size, digest in man:
            i = names.get(name + "/" + rel)
            if i is None or i.file_size != size: stop("zip entry missing or wrong size: " + rel)
            h = hashlib.sha256()
            with z.open(i) as fh:
                for blk in iter(lambda: fh.read(1 << 20), b""): h.update(blk)
            if h.hexdigest() != digest: stop("zip entry hash differs: " + rel)
    print("6. %s: %d files, %s bytes -> %s (%s bytes); every entry re-read and equal to the manifest" % (name, len(man), n(sum(m[1] for m in man)), os.path.basename(zp), n(os.path.getsize(zp))))
    zips.append(zp)

# ------------------------------------------------------------------ 7. stay-out check on the finished zips
for zp in zips:
    r = subprocess.run([sys.executable, "-I", os.path.join(CO, "_build", "zip_stayout_check.py"), "--zip", zp], capture_output=True, text=True)
    out = (r.stdout or "").strip().splitlines()
    print("7. stay-out check on %s: exit %d | %s" % (os.path.basename(zp), r.returncode, " | ".join(out[-3:])))
    if r.returncode != 0: stop("the stay-out check stopped the zip " + zp)
print("RELEASE BUILT:", REL)

"""Zip stay-out check (standing rule of 13 Nov 2026, see ../ZIP_STAY_OUT_RULE.md).

Usage (run with python -I):
  python -I zip_stayout_check.py --write-list          regenerate ../ZIP_STAY_OUT_LIST.csv from source_register.csv
  python -I zip_stayout_check.py --zip FILE.zip        read the finished zip's listing; exit 1 if anything restricted is inside
  python -I zip_stayout_check.py --folder DIR          same check on a folder that is about to be zipped

The restricted list is NOT typed by hand: restricted sources are every row of source_register.csv whose
licence_or_terms says local / do not ship / not redistributed, matched by saved-file name AND SHA-256.
Fixed path rules are listed in PATH_RULES below.
"""
import csv, hashlib, os, re, sys, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
COSTS = os.path.dirname(HERE)
REGISTER = os.path.join(COSTS, "source_register.csv")
LIST_CSV = os.path.join(COSTS, "ZIP_STAY_OUT_LIST.csv")

RESTRICT_RE = re.compile(r"keep local|local only|do not ship|not redistribut|limit redistribution", re.I)
# user rule (13 Nov 2026): LPL documents and everything saved by hand stay out as well, whatever the licence column says
USER_RULE_ORG_RE = re.compile(r"^LPL", re.I)

# (regex on the path inside the zip, lower-cased with forward slashes, reason)
PATH_RULES = [
    (r"(^|/)(costs_v2/)?sources/manual/", "saved-by-hand source documents (iShares, State Street, Invesco, Binance, LPL): local only"),
    (r"(^|/)(costs_v2/)?sources/raw/", "saved source documents (incl. LPL, iShares, Binance): local only; numbers + quotes in cost_observations.csv are the citation, SEC files can be re-fetched from the URLs in source_register.csv"),
    (r"(^|/)removed_products/", "quarantined removed products and their 99 MB backups"),
    (r"(^|/)pending_fills/(.*/)?(raw|manual)/", "asset data: downloaded source documents (Yahoo, SEC, issuer files, pages saved by hand): local only"),
    (r"(^|/)pending_fills/.*\.(htm|html|pdf|xlsx|xls|json)$", "asset data: a downloaded document inside pending_fills"),
    (r"__pycache__/", "compiled Python cache"),
    (r"backup", "backup copies (BACKUP in the name)"),
    (r"\.bak$", "backup copies (.bak)"),
]


def restricted_sources():
    out = []
    with open(REGISTER, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if (RESTRICT_RE.search(r["licence_or_terms"] or "")
                    or USER_RULE_ORG_RE.search(r["organisation"] or "")
                    or (r["saved_file"] or "").replace("\\", "/").startswith("manual/")):
                out.append(r)
    return out


def write_list():
    rows = []
    for r in restricted_sources():
        rows.append([
            "source", r["source_id"], r["organisation"], r["saved_file"], r["sha256"],
            "licence column: " + r["licence_or_terms"] + " | organisation: " + r["organisation"],
        ])
    for rx, why in PATH_RULES:
        rows.append(["path_rule", "", "", rx, "", why])
    with open(LIST_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["kind", "source_id", "organisation", "saved_file_or_path_regex", "sha256", "reason"])
        w.writerows(rows)
    print("wrote", LIST_CSV, len(rows), "rows")


def sha256_stream(fobj):
    h = hashlib.sha256()
    for chunk in iter(lambda: fobj.read(1 << 20), b""):
        h.update(chunk)
    return h.hexdigest()


def check_entries(entries):
    """entries: iterable of (path_in_zip, size, opener) ; returns list of problems."""
    restricted = restricted_sources()
    hashes = {r["sha256"].lower(): r for r in restricted if r["sha256"]}
    names = {os.path.basename(r["saved_file"]).lower(): r for r in restricted}
    problems = []
    # every file physically in sources/manual and sources/raw is restricted too (registered or not): hash them live
    sizes = set()
    for sub in ("manual", "raw"):
        folder = os.path.join(COSTS, "sources", sub)
        for dp, _, fs in os.walk(folder):
            for fn in fs:
                p = os.path.join(dp, fn)
                with open(p, "rb") as fo:
                    h = sha256_stream(fo)
                hashes.setdefault(h, {"source_id": "unregistered file " + sub + "/" + fn})
                sizes.add(os.path.getsize(p))
                names.setdefault(fn.lower(), {"source_id": "unregistered file " + sub + "/" + fn})
    for path, size, opener in entries:
        low = path.replace("\\", "/").lower()
        base = os.path.basename(low)
        for rx, why in PATH_RULES:
            if re.search(rx, low):
                problems.append((path, why))
                break
        else:
            if base in names:
                problems.append((path, "file name of restricted source " + names[base]["source_id"]))
                continue
            if size > 0 and not low.endswith("/"):
                # hash only files with the size of a restricted file: catches renamed copies quickly
                if size in sizes:
                    with opener() as fo:
                        d = sha256_stream(fo)
                    if d in hashes:
                        problems.append((path, "same content (SHA-256) as restricted source " + hashes[d]["source_id"]))
    return problems


def main(argv):
    if "--write-list" in argv:
        write_list()
        return 0
    problems = []
    if "--zip" in argv:
        z = zipfile.ZipFile(argv[argv.index("--zip") + 1])
        entries = [(i.filename, i.file_size, (lambda i=i: z.open(i))) for i in z.infolist() if not i.is_dir()]
        problems = check_entries(entries)
        n = len(entries)
    elif "--folder" in argv:
        root = argv[argv.index("--folder") + 1]
        entries = []
        for dp, _, fs in os.walk(root):
            for fn in fs:
                p = os.path.join(dp, fn)
                rel = os.path.relpath(p, os.path.dirname(root)).replace("\\", "/")
                entries.append((rel, os.path.getsize(p), (lambda p=p: open(p, "rb"))))
        problems = check_entries(entries)
        n = len(entries)
    else:
        print(__doc__)
        return 2
    print("checked", n, "files;", len(problems), "restricted")
    from collections import Counter
    for why, c in Counter(w for _, w in problems).most_common():
        print("  STOP x%d: %s" % (c, why[:110]))
    for p, why in problems[:8]:
        print("    e.g.", p)
    if problems:
        print("ZIP BUILD MUST STOP: remove the files above and run this check again.")
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))





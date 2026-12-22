"""Write MANIFEST.csv (size + SHA-256 of every file) and the zip TAX_DATA_STANDARD.zip (next to the folder), then test the zip.
Run last, after build_all.py, verify_build.py and make_guide.py."""
import csv, hashlib, os, zipfile, sys
from lib_std import OUT, ROOT

ZIP = os.path.join(ROOT, "TAX_DATA_STANDARD.zip")
files = []
for dp, dn, fn in os.walk(OUT):
    dn[:] = [d for d in dn if d != "__pycache__"]
    for f in fn:
        if f.endswith(".pyc") or f == "MANIFEST.csv":
            continue
        files.append(os.path.join(dp, f))
files.sort()


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


with open(os.path.join(OUT, "MANIFEST.csv"), "w", encoding="utf-8-sig", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["path", "bytes", "sha256"])
    for p in files:
        w.writerow([os.path.relpath(p, OUT).replace("\\", "/"), os.path.getsize(p), sha(p)])
files.append(os.path.join(OUT, "MANIFEST.csv"))
if os.path.exists(ZIP):
    os.remove(ZIP)
with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as z:
    for p in files:
        z.write(p, "TAX_DATA_STANDARD/" + os.path.relpath(p, OUT).replace("\\", "/"))
with zipfile.ZipFile(ZIP) as z:
    bad = z.testzip()
    n = len(z.namelist())
print("files in manifest + manifest:", len(files), "| files in zip:", n, "| zip test:", "OK" if bad is None else "BAD " + bad, "| zip MB:", round(os.path.getsize(ZIP) / 1e6, 1))
sys.exit(0 if bad is None and n == len(files) else 1)

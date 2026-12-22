"""Pre-push check: lists personal paths, e-mail addresses and repository-owner style names in text files of the project folder.
Run from the project folder: python -I tools/check_names.py   (prints every hit; exit code 1 if any). Skips the data folders that are never pushed.
Add names to NAMES (one per line in a local file `names_to_block.txt`, which is never pushed) to extend the check."""
import os, re, sys, pathlib
ROOT = pathlib.Path(__file__).resolve().parent.parent
SKIP = {"ASSET_DATA_V2", "research_papers", "__pycache__", ".git"}
extra = []
f = ROOT / "names_to_block.txt"
if f.exists():
    extra = [l.strip() for l in f.read_text(encoding="utf-8").splitlines() if l.strip()]
pat = re.compile(r"(?i)(users[\/]+[a-z0-9_.-]+[\/]|/home/[a-z0-9_.-]+/|[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z.]{2,}|github\.com[:/][A-Za-z0-9_.-]+/"
                 + "".join("|(?<![A-Za-z])%s(?![a-z])" % re.escape(n) for n in extra) + ")")
hits = 0
for root, dirs, files in os.walk(ROOT):
    dirs[:] = [d for d in dirs if d not in SKIP]
    for name in files:
        p = pathlib.Path(root) / name
        if p.suffix.lower() in (".pdf", ".png", ".jpg", ".zip", ".pyc"):
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for m in pat.finditer(text):
            hits += 1
            print("%s: %s" % (p.relative_to(ROOT), text[max(0, m.start() - 30):m.end() + 30].replace("\n", " ")))
print("hits:", hits)
sys.exit(1 if hits else 0)

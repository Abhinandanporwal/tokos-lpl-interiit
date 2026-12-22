import re, glob, html, sys, os
raw = os.path.join(sys.argv[1], "sec_ncsr", "raw")
def load(f):
    t = open(f, "rb").read().decode("utf-8", "replace"); t = re.sub(r"(?is)<(script|style).*?</\1>", " ", t); t = re.sub(r"(?s)<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", html.unescape(t)).replace("�", "?").replace("®", "")
t = load(sorted(glob.glob(os.path.join(raw, "FIDSELECT_2021-02-28*")))[0])
i = 1103015
seg = t[i:i + 6500]
j = seg.find("Technology Portfolio 100% 17%")
print("QDI table row at offset", j)
k = seg.find("The funds hereby designate", j)
print("text right after the QDI table:", seg[k:k + 520].encode("ascii", "replace").decode())
rows = [(m.start(), m.group(0)) for m in re.finditer(r"Technology Portfolio (?:\d{1,3}%|-|\?)(?: (?:\d{1,3}%|-|\?))?", seg)]
print("ALL 'Technology Portfolio' rows in the 6500 characters after the 1(h)(11) phrase:", rows)
for st, r in rows: print("   at", st, "context:", seg[max(0, st - 120):st + 60].encode("ascii", "replace").decode())

import re, glob, html, sys, os
raw = os.path.join(sys.argv[1], "sec_ncsr", "raw")
def load(f):
    t = open(f, "rb").read().decode("utf-8", "replace"); t = re.sub(r"(?is)<(script|style).*?</\1>", " ", t); t = re.sub(r"(?s)<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", html.unescape(t)).replace("�", "?").replace("®", "")
STOP = r"The funds? will notify|A percentage of the dividends|Liquidity Risk|Item \d|The funds? hereby designate|The amounts? per share|nonresident alien|short-term capital gain dividends"
for fye in ("2017-02-28", "2020-02-29", "2024-02-29", "2026-02-28"):
    fs = sorted(glob.glob(os.path.join(raw, "FIDSELECT_%s*" % fye)))
    if not fs: print(fye, "no file"); continue
    t = load(fs[0]); k = 0
    for h in re.finditer(r"1\(h\)\(11\)", t):
        after = t[h.end():h.end() + 4000]; st = re.search(STOP, after); blk = after[:st.start()] if st else after[:3000]
        if "Technology Portfolio" in blk or ("Technology" in blk and "Technology Portfolio" not in blk):
            i = blk.find("Technology Portfolio"); print("=====", fye, "block header:", blk[:130].encode("ascii", "replace").decode(), "|| row:", blk[max(0, i - 40):i + 90].encode("ascii", "replace").decode()); k += 1
            if k >= 2: break
    if k == 0: print("=====", fye, "no QDI block mentions Technology Portfolio; sample of first block:", t[t.find("1(h)(11)"):t.find("1(h)(11)") + 400].encode("ascii", "replace").decode())

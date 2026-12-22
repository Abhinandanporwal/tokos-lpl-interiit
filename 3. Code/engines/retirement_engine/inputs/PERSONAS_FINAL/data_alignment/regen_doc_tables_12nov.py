# HISTORICAL (15 Nov 2026): this script writes a plan-until age column that was removed in schema 0.10.0 (see patch_remove_horizon_docs_15nov.py). Do not rerun it on the current records.
"""Regenerates the money columns of the persona tables from the records (12 Nov 2026, after the dollar conversion).

Documents touched: personas/PERSONAS.md (Tables 2 and 3), personas/records/SUMMARY.md, personas/records/README.md (Tables A and B, the Itemizer row).
First every cell is regenerated from the OLD records (backup) and compared with the text now in the documents; mismatches are listed
(they are pre-existing differences). Then the cells are regenerated from the NEW records and written.
Run:  python regen_doc_tables_12nov.py <backup_dir>           (check only)
      python regen_doc_tables_12nov.py <backup_dir> --apply
"""
import csv, datetime, glob, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
REC = os.path.join(ROOT, "personas", "records")
BACKUP = sys.argv[1]
APPLY = "--apply" in sys.argv

# reuse the decision functions of the patch script (everything before the file loop)
src = open(os.path.join(HERE, "patch_dollars_and_horizon_12nov.py"), encoding="utf-8").read().split("files = sorted(glob.glob")[0]
sys.argv = [sys.argv[0], BACKUP]
G = {"__file__": os.path.join(HERE, "patch_dollars_and_horizon_12nov.py")}
exec(compile(src, "patch_module", "exec"), G)
decide_new = G["decide"]
marginal, SD, age = G["marginal"], G["SD"], G["age"]


def load(d):
    return {json.load(open(f, encoding="utf-8"))["persona_id"]: json.load(open(f, encoding="utf-8")) for f in sorted(glob.glob(os.path.join(d, "P[0-9][0-9].json")))}


OLD, NEW = load(BACKUP), load(REC)
top = {r["jurisdiction"]: float(r["value_std"]) for r in csv.DictReader(open(os.path.join(ROOT, "TAX_DATA_STANDARD", "tables", "state_facts.csv"), encoding="utf-8-sig"))
       if r["source"] == "tax_team" and r["param"] == "ordinary_income_max_rate" and r["topic_id"] == "ST-01"}


def decide_old(rec):
    h = rec["household"]; fs = h["filing_status"]
    ppl = [h["primary"]] + ([h["spouse"]] if h.get("spouse") else [])
    sd = SD[fs] + sum((2050 if fs in ("single", "head_of_household") else 1650) for p in ppl if age(p) >= 65)
    earn = sum(p["earned_income"]["annual_gross"] for p in ppl)
    w = rec["wealth"]
    item = 0.04 * w["mortgage_balance"] + min(40000, 0.01 * w["home_value"] + top.get(h["state"], 0) * 0.5 * max(0, earn - sd))
    return item, sd


def k(x):
    return "{:,}".format(int(x / 1000.0 + 0.5))


def ppl(rec):
    h = rec["household"]
    return [("primary", h["primary"])] + ([("spouse", h["spouse"])] if h.get("spouse") else [])


def ss_cell(rec, dagger=True):
    out = []
    for who, p in ppl(rec):
        unk = "/household/%s/social_security/annual_benefit_at_claim_age" % who in rec["unknown_fields"]
        out.append("%s%s @%g" % (k(p["social_security"]["annual_benefit_at_claim_age"]), "†" if (unk and dagger) else "", p["social_security"]["claim_age"]))
    return " / ".join(out)


def earned_cell(rec):
    return " / ".join(k(p["earned_income"]["annual_gross"]) for _, p in ppl(rec))


def liq_cell(rec, years=True):
    n = rec["liquidity"]["needs"]
    if not n:
        return "none"
    x = n[0]
    s = "$%sK %s" % (k(x["amount"]), x["purpose"].replace("_", " "))
    return s + (" in %g yr" % x["years_from_now"] if years else "")


def hh_earn(rec):
    return k(sum(p["earned_income"]["annual_gross"] for _, p in ppl(rec)))


def ded_cell(rec, which):
    if which == "new":
        m, mi, salt, d = decide_new(rec)
        item, sd = d["item"], d["sd"]
    else:
        item, sd = decide_old(rec)
    return "%s (%s vs %s)" % (rec["tax_inputs"]["deduction_method"], k(item), k(sd))


def home_cell(rec, renter):
    w = rec["wealth"]
    if w["home_value"] == 0 and w["mortgage_balance"] == 0:
        return renter
    return "%s / %s" % (k(w["home_value"]), k(w["mortgage_balance"]))


def ss_total(rec):
    return sum(p["social_security"]["annual_benefit_at_claim_age"] for _, p in ppl(rec))


mismatch = []
SSDIFF = []


def cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def rebuild(c):
    return "| " + " | ".join(c) + " |"


def pid_of(first):
    m = re.match(r"^P?(\d+)$", first)
    return "P%02d" % int(m.group(1)) if m else None


def process(path, rules, header_edit=None):
    """rules: function(cells, old_rec, new_rec, doc_name) -> list of (index, old_text_expected, new_text)."""
    raw = open(path, "rb").read()
    s = raw.decode("utf-8")
    crlf = "\r\n" in s
    lines = s.replace("\r\n", "\n").split("\n")
    out = []
    for line in lines:
        if line.startswith("|"):
            c = cells(line)
            pid = pid_of(c[0])
            if pid and pid in OLD:
                changes = rules(c, OLD[pid], NEW[pid], os.path.basename(path))
                for idx, exp_old, new in changes:
                    if exp_old is not None and c[idx] != exp_old:
                        mismatch.append((os.path.basename(path), pid, idx, c[idx], exp_old))
                    c[idx] = new
                line = rebuild(c)
            elif header_edit:
                line = header_edit(line)
        out.append(line)
    text = "\n".join(out)
    if crlf:
        text = text.replace("\n", "\r\n")
    return text


def rules_personas(c, o, n, doc):
    # Table 2 rows have 10 cells, Table 3 rows have 8 (+0 for the new column); Table 1 rows have 9
    if len(c) == 10 and re.match(r"^\d[\d,]*$", c[1]):
        return [(1, k(o["wealth"]["investable_wealth"]), k(n["wealth"]["investable_wealth"])),
                (2, earned_cell(o), earned_cell(n)),
                (4, k(o["retirement"]["income_need"]["annual_amount"]), k(n["retirement"]["income_need"]["annual_amount"])),
                (5, ss_cell(o), ss_cell(n)),
                (7, home_cell(o, "-"), home_cell(n, "-")),
                (8, k(o["wealth"]["other_debts"]), k(n["wealth"]["other_debts"])),
                (9, o["tax_inputs"]["deduction_method"], n["tax_inputs"]["deduction_method"])]
    if len(c) == 8 and re.match(r"^(moderate|conservative|moderately)", c[1]):
        le = c[3]
        return [(2, liq_cell(o), liq_cell(n)), (3, le, "%s | %.1f" % (le, n["retirement"]["horizon_age"]))]
    return []


def hdr_personas(line):
    if line.startswith("| ID | Risk (largest tolerable loss) |"):
        return line.replace("| Life expectancy age P / S |", "| Life expectancy age P / S | Plan-until age |")
    if line.startswith("|---|---|---|---|---|---|---|---|") and line.count("|") == 9:
        return line  # handled below
    return line


def rules_summary(c, o, n, doc):
    if len(c) != 9:
        return []
    le = c[2]
    return [(3, earned_cell(o), earned_cell(n)), (5, ss_cell(o, False), ss_cell(n, False)), (7, o["tax_inputs"]["deduction_method"], n["tax_inputs"]["deduction_method"]),
            (2, le, "%s | %.1f" % (le, n["retirement"]["horizon_age"]))]


def rules_readme(c, o, n, doc):
    if len(c) == 12:
        return [(6, hh_earn(o), hh_earn(n)), (8, k(o["wealth"]["investable_wealth"]), k(n["wealth"]["investable_wealth"])),
                (9, k(o["retirement"]["income_need"]["annual_amount"]), k(n["retirement"]["income_need"]["annual_amount"])),
                (11, liq_cell(o, False), liq_cell(n, False))]
    if len(c) == 10:
        ho, hn = o["wealth"], n["wealth"]
        old_ss = c[6]
        def fix(text, total):
            return re.sub(r"\$\d+K", "$%sK" % k(total), text) if "$" in text else text
        old_num = re.search(r"\$(\d+)K", old_ss)
        if old_num and int(old_num.group(1)) != int(k(ss_total(o)).replace(",", "")):
            SSDIFF.append((o["persona_id"], old_ss, k(ss_total(o))))
        return [(3, home_cell(o, "rents"), home_cell(n, "rents")),
                (5, ded_cell(o, "old"), ded_cell(n, "new")),
                (6, None, fix(old_ss, ss_total(n)))]
    return []


NOTE = []
p = os.path.join(ROOT, "personas", "PERSONAS.md")
t_pers = process(p, rules_personas, hdr_personas)
# separator row of Table 3 needs one more column
t_pers = t_pers.replace("| ID | Risk (largest tolerable loss) | Liquidity need | Life expectancy age P / S | Plan-until age |", "| ID | Risk (largest tolerable loss) | Liquidity need | Life expectancy age P / S | Plan-until age |", 1)
t_pers = re.sub(r"(\| ID \| Risk \(largest tolerable loss\)[^\n]*\n)\|---\|---\|---\|---\|---\|---\|---\|---\|", r"\1|---|---|---|---|---|---|---|---|---|", t_pers, count=1)
t_sum = process(os.path.join(REC, "SUMMARY.md"), rules_summary, lambda l: l.replace("| Life expectancy age (P / S) |", "| Life expectancy age (P / S) | Plan-until age |") if l.startswith("| ID | Primary / spouse") else l)
t_sum = re.sub(r"(\| ID \| Primary / spouse[^\n]*\n)\|---\|---\|---\|---\|---\|---\|---\|---\|---\|", r"\1|---|---|---|---|---|---|---|---|---|---|", t_sum, count=1)
t_read = process(os.path.join(REC, "README.md"), rules_readme)

# Itemizer row of the branch checklist
def item_row(text):
    new_list = ",".join(str(int(pid[1:])) for pid in sorted(NEW) if NEW[pid]["tax_inputs"]["deduction_method"] == "itemized")
    old_list = ",".join(str(int(pid[1:])) for pid in sorted(OLD) if OLD[pid]["tax_inputs"]["deduction_method"] == "itemized")
    key = "| Itemizer | %s |" % old_list
    if key not in text:
        mismatch.append(("README.md", "Itemizer row", 0, "?", key))
        return text
    return text.replace(key, "| Itemizer | %s |" % new_list)


t_read = item_row(t_read)

print("README Table B Social Security text that already differed from the OLD records (stale since the per-person rule):", len(SSDIFF), SSDIFF[:60])
print("cells whose old text differs from what the OLD records give (pre-existing differences, now replaced by the new records' values):", len(mismatch))
for m in mismatch[:40]:
    print("  ", m)
if APPLY:
    for path, text in ((p, t_pers), (os.path.join(REC, "SUMMARY.md"), t_sum), (os.path.join(REC, "README.md"), t_read)):
        open(path, "wb").write(text.encode("utf-8"))
    print("written")
else:
    print("CHECK ONLY")

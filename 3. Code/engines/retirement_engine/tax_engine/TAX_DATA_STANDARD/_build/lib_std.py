"""Shared helpers for the TAX_DATA_STANDARD build (standard library only)."""
import csv, json, os, re, collections

ROOT = r"<project folder>"
TAXLOOP = os.path.join(ROOT, "Master Data", "tax")
TAXTEAM = os.path.join(ROOT, "TAX data")
OUT = os.path.join(ROOT, "TAX_DATA_STANDARD")
TARGET_YEAR = 2026
csv.field_size_limit(50_000_000)

STATES = "AK AL AR AZ CA CO CT DC DE FL GA HI IA ID IL IN KS KY LA MA MD ME MI MN MO MS MT NC ND NE NH NJ NM NV NY OH OK OR PA RI SC SD TN TX UT VA VT WA WI WV WY".split()

FACT_COLS = ["fact_id", "source", "domain", "jurisdiction", "topic_id", "topic_group", "topic_mapping", "param", "filing_status", "condition",
             "tax_year", "record_type", "value_raw", "value_num", "unit_raw", "value_std", "unit_std", "unit_flag", "effective_from", "effective_to",
             "verification", "evidence_id", "n_source_records", "cell_newest_year", "older_than_cell_newest", "older_than_topic_newest", "is_fallback",
             "source_value_original", "notes"]

FS_MAP = {"s": "single", "single": "single", "mfj": "mfj", "married_filing_jointly": "mfj", "joint": "mfj", "mfs": "mfs", "married_filing_separately": "mfs",
          "hoh": "hoh", "head_of_household": "hoh", "qss": "qss", "qualifying_surviving_spouse": "qss", "qualifying_widow(er)": "qss",
          "est": "estate", "estate": "estate", "trust": "trust", "all": "all", "n/a": "not_applicable", "na": "not_applicable", "": "not_applicable",
          "none": "not_applicable", "not_applicable": "not_applicable"}


def norm_fs(v):
    k = (v or "").strip().lower()
    return FS_MAP.get(k, "other")


def num(s):
    """parse a printed number ('$24,800', '1,000.50', '-3', '.0175') -> float or None"""
    if s is None:
        return None
    t = str(s).strip().replace("$", "").replace(",", "").replace("%", "").strip()
    try:
        return float(t)
    except ValueError:
        return None


PCT_WORD = re.compile(r"%|percent", re.I)


LEAD_NUM = re.compile(r"^\s*\$?\s*(-?(?:\d[\d,]*\.?\d*|\.\d+))")


def lead_num(s):
    """first number at the START of a printed value ('10 percent', '4.75%', '.0175', '$1,000')"""
    m = LEAD_NUM.match(str(s or ""))
    if not m:
        return None
    try:
        return float(m.group(1).replace(",", ""))
    except ValueError:
        return None


def unit_std(value_raw, unit_raw, value_num):
    """Return (value_std, unit_std, flag). Rates become FRACTIONS (4.75% -> 0.0475). The loop's 'unit' field is NOT trusted for rates:
    '0.9 percent' is unit pct with a value below 1, '4.75%' sometimes carries unit 'rate'. Decision uses the printed text first."""
    u = (unit_raw or "").strip().lower()
    vr = str(value_raw or "")
    v = value_num
    if u == "text":
        return None, "text", ""
    if u in ("usd", "usd/yr", "usd magi", "usd amti", "usd cash to public charities") or u.startswith("usd"):
        return (v, "usd", "") if v is not None else (None, "usd", "")
    if u in ("pct", "percent") or (u.startswith("rate") or "decimal" in u or u == "rate") and PCT_WORD.search(vr):
        v = lead_num(vr) if lead_num(vr) is not None else v
        if v is None:
            return None, "fraction", "unparsed_percent"
        return round(v / 100.0, 12), "fraction", ""
    if u.startswith("rate") or "decimal" in u or u == "rate":
        v = lead_num(vr) if lead_num(vr) is not None else v
        if v is None:
            return None, "fraction", "unparsed_rate"
        if abs(v) > 1:
            return None, "fraction", "rate_over_1_without_percent_sign"
        return v, "fraction", ""
    if u in ("years", "age", "months", "days", "count", "ratio", "multiplier", "date", "bool", "text"):
        return (v if u not in ("text", "date", "bool") else None), u, ""
    if u == "divisor":
        return v, "ratio", ""
    return (v if v is not None else None), "other", ("unit_not_standardised" if u else "")


def read_csv_rows(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_csv_rows(path, cols, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)

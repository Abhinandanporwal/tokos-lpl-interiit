"""Loop side of the build: verified records -> standard facts (latest year, else latest earlier year), evidence rows, drop log.
Reads the LIVE Master Data/tax/verified/*.jsonl (quarantined / withdrawn records are not in there). Nothing is modified."""
import glob, json, os, re, collections
from lib_std import *

TEXT_TYPES = {"rule_text", "definition", "negative_finding", "calendar_event"}
EXC = re.compile(r"\bovertime\b|\bqualified tips\b|\btips deduction\b|\bno tax on tips\b|\bvehicle loan\b|\bpassenger vehicle\b|\bcasualty loss\b|\bgambling\b|"
                 r"\blottery\b|\bcannabis\b|\bfuel tax\b|\btobacco tax\b", re.I)   # precise phrases only: 'TIPS' (inflation-indexed bonds), the RMD excise tax and state sales-tax credits are IN scope
RMD_PARAMS = {"uniform_lifetime_denominator", "joint_last_survivor_expectancy", "single_life_expectancy", "uniform_lifetime_divisor"}
FED_MAP = [("FED-01", r"bracket|marginal"), ("FED-02", r"standard_deduction|aged|blind|senior"), ("FED-03", r"ltcg|capital|collectibles|1250"),
           ("FED-05", r"\bamt|amt_"), ("FED-08", r"199a|qbi"), ("FED-10", r"eitc|credit|saver|student_loan|child"), ("EST-01a", r"estate|gift|gst|annual_exclusion"),
           ("HLT-01", r"irmaa|medicare|partb|part_b"), ("HLT-03", r"hsa|hdhp|archer|ltc"), ("RET-01", r"401|ira_|_ira|catch|deferral|simple|457|415|plesa|qlac|contribution_limit|compensation"),
           ("FED-11", r"payroll|self_employ|wage_base"), ("RET-02", r"rmd|uniform_lifetime|qcd"), ("FED-06", r"salt|itemized|charitable"), ("FED-04", r"niit")]


def load_records():
    recs = []
    for p in sorted(glob.glob(os.path.join(TAXLOOP, "verified", "B*.jsonl"))):
        for line in open(p, encoding="utf-8"):
            line = line.strip()
            if line:
                recs.append(json.loads(line))
    return recs


def year_of(r):
    t = str(r.get("tax_year", "")).strip()
    return int(t) if t.isdigit() else None


def build_loop():
    recs = load_records()
    assert all(r.get("vid") for r in recs), "a verified record has no vid"
    assert len({r["vid"] for r in recs}) == len(recs), "vid not unique"
    topics = {t["topic_id"]: t for t in read_csv_rows(os.path.join(TAXLOOP, "taxonomy", "topics.csv"))}
    stats = collections.OrderedDict()
    stats["loop_records_read"] = len(recs)
    # ---- map the verify-phase topic code VER to a taxonomy topic (by param name in other records, then by key words)
    pt = collections.defaultdict(collections.Counter)
    for r in recs:
        if r["topic_id"] != "VER":
            pt[r["param"]][r["topic_id"]] += 1
    ver_map = {}
    unmapped = 0
    for r in recs:
        if r["topic_id"] != "VER":
            continue
        t = pt[r["param"]].most_common(1)[0][0] if r["param"] in pt else None
        if not t:
            for tid, pat in FED_MAP:
                if re.search(pat, r["param"], re.I):
                    t = tid
                    break
        if not t:
            unmapped += 1
        ver_map[r["record_id"]] = t
    stats["VER_records"] = sum(1 for r in recs if r["topic_id"] == "VER")
    stats["VER_mapped_to_topic"] = sum(1 for v in ver_map.values() if v)
    stats["VER_unmapped"] = unmapped

    dropped = []   # (source, id, reason, detail)
    keep = []
    for r in recs:
        topic = r["topic_id"]
        mapping = "native"
        if topic == "VER":
            topic = ver_map.get(r["record_id"]) or "VER-UNMAPPED"
            mapping = "mapped_from_VER" if topic != "VER-UNMAPPED" else "unmapped_VER"
        r["_topic"], r["_mapping"] = topic, mapping
        r["_year"] = year_of(r)
        txt = (r["param"].replace("_", " ") + " " + (r.get("condition") or "").replace("_", " "))
        idaho_keep = r["jurisdiction"] == "ID" and ("premium_tax" in r["param"] or "guaranty" in r["param"])
        if EXC.search(txt) and not idaho_keep:
            dropped.append(("loop", r["record_id"], "excluded_topic_leak", f"{r['param']} | {(r.get('condition') or '')[:80]}"))
            continue
        keep.append(r)
    stats["loop_dropped_excluded_topic"] = len(dropped)
    # ---- future years
    future, cur = [], []
    for r in keep:
        if r["_year"] is not None and r["_year"] > TARGET_YEAR:
            future.append(r)
        else:
            cur.append(r)
    stats["loop_future_year_records"] = len(future)
    fut_fed = [r for r in future if r["jurisdiction"] == "FED"]
    for r in future:
        if r["jurisdiction"] != "FED":
            dropped.append(("loop", r["record_id"], "state_or_local_future_year", f"{r['jurisdiction']} {r['_year']}"))

    # ---- newest-year selection
    newest_cell, newest_topic = {}, {}
    for r in cur:
        if r["_year"] is not None:
            kc = (r["jurisdiction"], r["_topic"], r["param"])
            kt = (r["jurisdiction"], r["_topic"])
            newest_cell[kc] = max(newest_cell.get(kc, 0), r["_year"])
            newest_topic[kt] = max(newest_topic.get(kt, 0), r["_year"])
    by2 = collections.defaultdict(list)
    for r in cur:
        by2[(r["jurisdiction"], r["_topic"], r["param"], norm_fs(r["filing_status"]))].append(r)
    selected = []
    n_older_dropped = 0
    for k, rows in by2.items():
        dated = [r for r in rows if r["_year"] is not None]
        und = [r for r in rows if r["_year"] is None]
        ymax = max((r["_year"] for r in dated), default=None)
        for r in dated:
            if r["_year"] == ymax:
                selected.append(r)
            else:
                n_older_dropped += 1
        selected += und
    stats["loop_older_year_records_not_selected"] = n_older_dropped
    # ---- dedupe identical facts (same key, year, value)
    seen, uniq, nsrc = {}, [], collections.Counter()
    for r in sorted(selected, key=lambda r: r["vid"]):
        k = (r["jurisdiction"], r["_topic"], r["param"], norm_fs(r["filing_status"]), r.get("condition", ""), r["_year"], r["value_raw"])
        if k in seen:
            nsrc[seen[k]] += 1
            continue
        seen[k] = r["vid"]
        nsrc[r["vid"]] = 1
        uniq.append(r)
    stats["loop_duplicates_merged"] = len(selected) - len(uniq)

    facts, evidence = [], []
    for r in uniq:
        jur = r["jurisdiction"]
        domain = "federal" if jur == "FED" else "state" if jur in STATES else "local" if ":" in jur else "other"
        vs, us, flag = unit_std(r["value_raw"], r["unit"], num(r["value_num"]) if r.get("value_num") not in ("", None) else num(r["value_raw"]))
        y = r["_year"]
        kc = (jur, r["_topic"], r["param"])
        kt = (jur, r["_topic"])
        facts.append({
            "fact_id": "L-" + r["vid"], "source": "loop", "domain": domain, "jurisdiction": jur, "topic_id": r["_topic"],
            "topic_group": topics.get(r["_topic"], {}).get("domain", ""), "topic_mapping": r["_mapping"], "param": r["param"],
            "filing_status": norm_fs(r["filing_status"]), "condition": r.get("condition", ""), "tax_year": y if y is not None else "undated",
            "record_type": r["record_type"], "value_raw": r["value_raw"], "value_num": r.get("value_num", ""), "unit_raw": r["unit"],
            "value_std": "" if vs is None else vs, "unit_std": us, "unit_flag": flag, "effective_from": r.get("effective_from", ""),
            "effective_to": r.get("effective_to", ""), "verification": "loop_verified:" + (r.get("authority_class") or ""),
            "evidence_id": r["vid"], "n_source_records": nsrc[r["vid"]],
            "cell_newest_year": newest_cell.get(kc, ""), "older_than_cell_newest": int(y is not None and y < newest_cell.get(kc, 0)),
            "older_than_topic_newest": int(y is not None and y < newest_topic.get(kt, 0)), "is_fallback": int(y is not None and y < TARGET_YEAR),
            "source_value_original": "", "notes": ((("orig_topic=VER; " if r["_mapping"] != "native" else "") + (r.get("notes") or "")))[:300]})
        evidence.append({k: r.get(k, "") for k in ["vid", "record_id", "batch_id", "item_id", "jurisdiction", "tax_year", "param", "doc_type", "authority_class",
                                                    "needs_primary_confirmation", "source_url", "original_url", "archive_timestamp", "archive_digest_check",
                                                    "locator", "quote", "source_file", "text_file", "source_sha256", "verified_at_utc", "compares_to"]})
    stats["loop_facts_selected"] = len(facts)
    fed27 = []
    for r in fut_fed:
        vs, us, flag = unit_std(r["value_raw"], r["unit"], num(r.get("value_num")) if r.get("value_num") not in ("", None) else num(r["value_raw"]))
        fed27.append({"fact_id": "L-" + r["vid"], "source": "loop", "domain": "federal", "jurisdiction": "FED", "topic_id": r["_topic"],
                      "topic_group": topics.get(r["_topic"], {}).get("domain", ""), "topic_mapping": r["_mapping"], "param": r["param"],
                      "filing_status": norm_fs(r["filing_status"]), "condition": r.get("condition", ""), "tax_year": r["_year"], "record_type": r["record_type"],
                      "value_raw": r["value_raw"], "value_num": r.get("value_num", ""), "unit_raw": r["unit"], "value_std": "" if vs is None else vs, "unit_std": us,
                      "unit_flag": flag, "effective_from": r.get("effective_from", ""), "effective_to": r.get("effective_to", ""),
                      "verification": "loop_verified:" + (r.get("authority_class") or ""), "evidence_id": r["vid"], "n_source_records": 1,
                      "cell_newest_year": "", "older_than_cell_newest": 0, "older_than_topic_newest": 0, "is_fallback": 0, "source_value_original": "", "notes": ""})
        evidence.append({k: r.get(k, "") for k in ["vid", "record_id", "batch_id", "item_id", "jurisdiction", "tax_year", "param", "doc_type", "authority_class",
                                                    "needs_primary_confirmation", "source_url", "original_url", "archive_timestamp", "archive_digest_check",
                                                    "locator", "quote", "source_file", "text_file", "source_sha256", "verified_at_utc", "compares_to"]})
    return dict(facts=facts, fed2027=fed27, evidence=evidence, dropped=dropped, stats=stats, all_records=recs, ver_map=ver_map)


if __name__ == "__main__":
    o = build_loop()
    for k, v in o["stats"].items():
        print(f"{k:45s} {v}")
    print("domains:", collections.Counter(f["domain"] for f in o["facts"]))
    print("topic_mapping:", collections.Counter(f["topic_mapping"] for f in o["facts"]))
    print("unit_std:", collections.Counter(f["unit_std"] for f in o["facts"]).most_common(10))
    print("unit_flag:", collections.Counter(f["unit_flag"] for f in o["facts"]).most_common(6))
    print("is_fallback:", sum(f["is_fallback"] for f in o["facts"]), "older_than_cell_newest:", sum(f["older_than_cell_newest"] for f in o["facts"]),
          "older_than_topic_newest:", sum(f["older_than_topic_newest"] for f in o["facts"]))
    print("years:", sorted(collections.Counter(str(f["tax_year"]) for f in o["facts"]).items()))
    print("dropped reasons:", collections.Counter(d[2] for d in o["dropped"]))
    print("sample leak drops:", [d[3] for d in o["dropped"] if d[2] == "excluded_topic_leak"][:8])

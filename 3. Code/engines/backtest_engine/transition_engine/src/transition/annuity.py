"""Annuity catalogue for annuity-to-annuity moves (1035 exchange), parsed ONLY from reference/annuity/*.csv (Fidelity Insurance Network pages saved 11 Nov 2026).

What it holds: 6 fixed deferred (MVA) annuities: initial guaranteed rates by state and guarantee period (base and jumbo), surrender schedules by guarantee period
(standard, New York and California variants), minimum premium, maximum issue age, free-withdrawal rule, MVA flag.
What it does NOT hold (limits, see docs/04_LIMITATIONS.md): the jumbo premium threshold (printed nowhere: the BASE rate is used, jumbo shown as information),
renewal rates after the guarantee period, payout rates, indexed/RILA terms, variable-annuity products as exchange targets, any client's own contract.
The source contract's surrender charge is NEVER taken from this table: it comes from the client's CI record (exit_terms).
"""
import csv
import os
import re

REF = os.path.join(os.path.dirname(__file__), "..", "..", "reference", "annuity")

# explicit name map: rate-table names -> catalogue key; compare-table column -> catalogue key (tested: all seven rate names resolve)
RATE_NAMES = {
    "Fidelity Fixed Deferred Retirement Annuity": "FIDELITY_FDRA",
    "Guardian Fixed Target Annuity": "GUARDIAN_FTA",
    "MassMutual Stable Voyage": "MASSMUTUAL_SV",
    "New York Life Secure Term MVA Fixed IV": "NYL_STMVA4",
    "USAA Protected Deferred Annuity": "USAA_PDA",
    "Western Southern SmartSelect": "WS_SMARTSELECT",
    "National Integrity Life SmartSelect": "WS_SMARTSELECT",      # the New York issuer of the Western & Southern product
}
COLUMN_KEYS = {"1": "FIDELITY_FDRA", "2": "GUARDIAN_FTA", "3": "MASSMUTUAL_SV", "4": "NYL_STMVA4", "5": "USAA_PDA", "6": "WS_SMARTSELECT"}
NY_FOOTNOTE = {"NYL_STMVA4": "9", "USAA_PDA": "10", "WS_SMARTSELECT": "11"}      # footnotes 9-11 print the New York schedules
NOT_IN_NY = {"FIDELITY_FDRA"}                                                     # compare-table footnote 5: "Not available in NY"


def _clean(name):
    name = re.sub(r"<.*?>", "", name)
    return re.sub(r"\s+", " ", name.replace("SM", "")).strip() if name.endswith("SM") or "SM" in name.split() else re.sub(r"\s+", " ", name).strip()


def _pct_list(text):
    return [float(x) / 100.0 for x in re.findall(r"(\d+(?:\.\d+)?)\s*%", text)]


class AnnuityCatalog:
    def __init__(self, ref=REF):
        self.products = {k: {"key": k, "mva": True, "schedules": {}, "ny_schedules": {}, "ca_schedules": {}, "min_premium": None, "max_issue_age": None, "free_text": None,
                             "issuer": None, "names": set()} for k in set(RATE_NAMES.values())}
        self.rates = {}                     # (key, state, years) -> (base, jumbo) as decimals
        self.unmapped = []
        for r in csv.DictReader(open(os.path.join(ref, "rates_all_states.csv"), encoding="utf-8-sig")):
            raw = re.sub(r"<.*?>", "", r["issuerProduct"]).strip()
            nm = raw[:-2] if raw.endswith("SM") else raw
            nm = re.sub(r"\s+", " ", nm).strip()
            key = RATE_NAMES.get(nm)
            if key is None:
                self.unmapped.append(nm)
                continue
            self.products[key]["names"].add(nm)
            self.rates[(key, r["state"], int(r["guaranteePeriod"]))] = (float(r["baseRate"]) / 100.0, float(r["jumboRate"]) / 100.0)
        foot = {r["number"]: r["text_as_printed"] for r in csv.DictReader(open(os.path.join(ref, "footnotes.csv"), encoding="utf-8-sig")) if r["number"]}
        ny = {}
        for fn in ("9", "10", "11"):
            d = {}
            for m in re.finditer(r"(\d+)[- ]Years?:?\s*((?:\d+%,?\s*)+)", foot.get(fn, "")):
                d[int(m.group(1))] = [p for p in _pct_list(m.group(2))]
            ny[fn] = {k: [x for x in v if x > 0] for k, v in d.items()}
        ca = {}
        m = re.search(r"CA only:\s*((?:\d+%,?\s*)+)", foot.get("12", ""))
        if m:
            ca[10] = _pct_list(m.group(1))
        for r in csv.DictReader(open(os.path.join(ref, "compare_long.csv"), encoding="utf-8-sig")):
            key = COLUMN_KEYS.get(r["column"])
            if key is None or r["table"] not in ("0", "2", "4", "5"):
                continue
            lab, val = r["row_label"], r["value_as_printed"]
            p = self.products[key]
            if r["section"].startswith("Surrender charges"):
                m = re.search(r"(\d+)-year", lab, re.I)
                if m and val.strip():
                    years = int(m.group(1))
                    head = re.split(r"MVA", val)[0]
                    sched = _pct_list(head)
                    if sched:
                        p["schedules"][years] = sched
            elif lab == "Minimum non-qualified" and val:
                p["min_premium"] = float(re.sub(r"[^\d.]", "", val))
            elif lab == "Maximum issue age (May vary by state)" and val:
                p["max_issue_age"] = int(re.sub(r"\D", "", val))
            elif lab.startswith("Annual penalty") and val:
                p["free_text"] = val
            elif lab == "Issuer":
                p["issuer"] = val
        for key, fn in NY_FOOTNOTE.items():
            self.products[key]["ny_schedules"] = ny.get(fn, {})
        self.products["USAA_PDA"]["ca_schedules"] = ca

    # ---------------------------------------------------------------- queries
    def offered(self, key, state, years):
        return (key, state, years) in self.rates

    def schedule(self, key, state, years):
        p = self.products[key]
        if state == "NY" and years in p["ny_schedules"]:
            return p["ny_schedules"][years], "New York schedule (footnote)"
        if state == "CA" and years in p["ca_schedules"]:
            return p["ca_schedules"][years], "California schedule (footnote 12)"
        return p["schedules"].get(years), "standard schedule"

    def per_year_max(self):
        """(rate in contract year 1, year 2,...): the highest surrender rate any fixed-MVA schedule of the catalogue charges in that contract year, over every product, state and guarantee
        period that has a printed schedule. The default for a client contract whose OWN schedule is incomplete (user 14 Nov: the fixed MVA schedules are the default, whoever issued the
        contract). Derived from the data at load: nothing typed."""
        best = {}
        for (key, st, yrs) in self.rates:
            s = self.schedule(key, st, yrs)[0]
            for i, r in enumerate(s or []):
                best[i + 1] = max(best.get(i + 1, 0.0), r)
        return tuple(best[i] for i in sorted(best))

    def product_for(self, name_or_key):
        if name_or_key in self.products:
            return name_or_key
        return RATE_NAMES.get(re.sub(r"\s+", " ", name_or_key).strip())

    def check_exchange(self, key, state, years, premium, age):
        """returns (ok, reasons[]) for an annuity exchange into catalogue product `key` (refusal reasons, advisor review 5)"""
        why = []
        p = self.products.get(key)
        if p is None:
            return False, ["unknown annuity product: %s" % key]
        if key in NOT_IN_NY and state == "NY":
            why.append("%s is not available in New York" % key)
        if not self.offered(key, state, years):
            why.append("%s with a %d-year guarantee is not offered in %s (no rate row)" % (key, years, state))
        if p["min_premium"] is not None and premium < p["min_premium"]:
            why.append("premium $%.0f is below the product minimum $%.0f" % (premium, p["min_premium"]))
        if p["max_issue_age"] is not None and age > p["max_issue_age"]:
            why.append("age %.0f is above the maximum issue age %d" % (age, p["max_issue_age"]))
        if self.schedule(key, state, years)[0] is None:
            why.append("no surrender schedule in the data for %s %d-year" % (key, years))
        return (not why), why

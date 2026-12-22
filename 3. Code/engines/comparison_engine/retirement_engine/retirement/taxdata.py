"""Reads the few figures the retirement engine's OWN rules need from the project tax table (inputs/TAX_DATA_FINAL):
the required-distribution factors and start ages, and the age and rate of the early-withdrawal rule.
Nothing is typed in by hand. Tax itself is never computed here: it comes only from the tax engine (tax_real.py).

Every lookup is recorded in USED so a result can list the rows it relied on (with their year and tier)."""
import csv
import functools
import pathlib
import datetime

ROOT = pathlib.Path(__file__).resolve().parent.parent
TABLE = ROOT / "inputs" / "TAX_DATA_FINAL" / "tax" / "ENGINE" / "current_values.csv"
USED = {}


@functools.lru_cache(maxsize=1)
def _rows():
    with open(TABLE, encoding="utf-8-sig", newline="") as f:
        return [x for x in csv.DictReader(f) if x["recommended"] == "1" and x["jurisdiction"] == "FED"]


def find(param, filing_status=None, year=None):
    return [x for x in _rows() if x["param"] == param and (filing_status is None or x["filing_status"] == filing_status)
            and (year is None or x["tax_year"] == year)]


def one(param, filing_status=None, year=None):
    """The single value the table gives for this parameter. Raises LookupError when it gives none or several different ones."""
    hits = [x for x in find(param, filing_status, year) if x["value"] not in ("", "null")]
    vals = sorted({float(x["value"]) for x in hits})
    if len(vals) != 1:
        raise LookupError("tax table: %s / %s / %s gives %d values" % (param, filing_status, year, len(vals)))
    x = hits[0]
    USED[(x["param"], x["filing_status"])] = {"param": x["param"], "filing_status": x["filing_status"], "value": vals[0],
                                              "tax_year": x["tax_year"], "tier": x["tier"], "row_id": x["row_id"]}
    return vals[0]


@functools.lru_cache(maxsize=1)
def early_withdrawal():
    return {"rate": one("early_distribution_rate_all", "all"), "age": one("early_distribution_age_all", "all")}


@functools.lru_cache(maxsize=None)
def rmd_factor(age):
    return one("uniform_lifetime_divisor_age_%d" % min(int(age), 120), "all", "2026")


def rmd_start_age(dob):
    """Compatible wrapper around the shared effective-dated start-age rule; accepts a date or ISO date string."""
    from .rmd_rule import start_age
    if isinstance(dob, int):
        dob = datetime.date(dob, 1, 1)
    return start_age(dob)[0]


def rmd_rule(dob):
    """The shared rule as structured output: age, source, assumption, first RMD year."""
    from .rmd_rule import start_age, first_rmd_year
    age, source, assumption = start_age(dob)
    return {"age": age, "source": source, "assumption": assumption, "first_rmd_year": first_rmd_year(dob)}


def joint_rmd_factor_for_household(persona, who, year):
    """Use joint-life table only for a stated sole-beneficiary spouse more than ten calendar years younger."""
    import datetime
    hh = persona.get("household") or {}
    owner, spouse = hh.get(who), hh.get("spouse" if who == "primary" else "primary")
    if not owner or not spouse or (persona.get("estate_and_giving") or {}).get("spouse_is_sole_beneficiary") is not True:
        return None
    od = datetime.date.fromisoformat(owner["date_of_birth"])
    sd = datetime.date.fromisoformat(spouse["date_of_birth"])
    try:
        ten_year = od.replace(year=od.year + 10)
    except ValueError:
        ten_year = od.replace(year=od.year + 10, day=28)
    if sd <= ten_year:
        return None
    return joint_rmd_factor(od, sd, year)


def joint_rmd_factor(owner_dob, spouse_dob, year):
    """Tier-1 Joint and Last Survivor divisor for year-end ages, or None when the table has no value."""
    oa = min(max(int(year) - int(str(owner_dob)[:4]), 0), 120)
    sa = min(max(int(year) - int(str(spouse_dob)[:4]), 0), 120)
    rows = find("joint_last_survivor_expectancy_ages_%d_%d" % (oa, sa), "all", "2026")
    hits = [x for x in rows if x["value"] not in ("", "null")]
    if len(hits) != 1:
        return None
    x = hits[0]
    USED[(x["param"], x["filing_status"])] = {"param": x["param"], "filing_status": x["filing_status"], "value": float(x["value"]),
                                               "tax_year": x["tax_year"], "tier": x["tier"], "row_id": x["row_id"]}
    return float(x["value"])

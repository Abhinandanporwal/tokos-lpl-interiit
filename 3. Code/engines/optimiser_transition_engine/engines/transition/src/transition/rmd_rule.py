"""THE REQUIRED-MINIMUM-DISTRIBUTION START-AGE RULE, ONE FILE FOR EVERY ENGINE (RMD-1, 2 Dec 2026).

The same file, byte for byte, sits in: retirement_engine_V27 (`retirement/rmd_rule.py`), the transition engine of optimiser_transition_engine_V24 (`engines/transition/src/transition/rmd_rule.py`),
the optimiser of the same version (`engines/optimiser/optengine/lib/rmd_rule.py`) and tax_engine_V14 (`annual_tax/rmd_rule.py`). A test in every engine checks the file against `rmd_rule.sha256` next to it,
and `pipeline/test_rmd_parity.py` checks that all four engines give the same age for every birth date. Change this file only by making a new version of ALL four engines.

THE RULE (26 CFR 1.401(a)(9)-2(b)(2) as amended by the final rule TD 10001, 89 FR 58886, 19 July 2024; statute 26 U.S.C. 401(a)(9)(C)(v)). The age is compared by DATE OF BIRTH:
    born before 1 July 1949              70 1/2   (the first required withdrawal fell in 2019 or earlier; the engines take 72, a simplification that changes nothing for anyone alive and projected today)
    1 July 1949 to 31 December 1950      72
    1951 to 1958                         73
    1959                                 NO FINAL RULE: paragraph (b)(2)(v) is "[Reserved]"; the proposed rule (89 FR 58644) says 73. 73 is used and the result is flagged as an ASSUMPTION
    1960 or later                        75
The first required withdrawal is for the calendar year in which the person reaches the age; it may be taken until 1 April of the following year, later ones by 31 December (the engines take every year's
withdrawal in its own year). The "still working" exception for an employer plan (b)(1) is NOT modelled.

    start_age(dob)        -> (age: int, source: str, is_assumption: bool)        dob = datetime.date or "YYYY-MM-DD"
    first_rmd_year(dob)   -> int                                                  birth year + age
    table               -> the rows above as a list of dicts (for documents and tests)
All data are SYNTHETIC in this project; the rule itself is the law's, not data."""
from __future__ import annotations

import datetime as _dt

RULE_ID = "RMD-1"
RULE_DATE = "2026-12-02"
_SRC = {
    "pre1949": ("70 1/2 (simplified to 72): born before 1 July 1949, 26 CFR 1.401(a)(9)-2(b)(2)(ii)", True),
    "72": ("72: born 1 July 1949 to 31 December 1950, 26 CFR 1.401(a)(9)-2(b)(2)(iii)", False),
    "73": ("73: born 1951 to 1958, 26 CFR 1.401(a)(9)-2(b)(2)(iv)", False),
    "1959": ("73 ASSUMED: born 1959, paragraph (b)(2)(v) is reserved (no final rule); the proposed rule 89 FR 58644 says 73", True),
    "75": ("75: born 1960 or later, 26 CFR 1.401(a)(9)-2(b)(2)(vi)", False),
}


def _date(dob) -> _dt.date:
    if isinstance(dob, _dt.datetime):
        return dob.date()
    if isinstance(dob, _dt.date):
        return dob
    return _dt.date.fromisoformat(str(dob)[:10])


def start_age(dob):
    d = _date(dob)
    if d < _dt.date(1949, 7, 1):
        age, key = 72, "pre1949"
    elif d <= _dt.date(1950, 12, 31):
        age, key = 72, "72"
    elif d.year <= 1958:
        age, key = 73, "73"
    elif d.year == 1959:
        age, key = 73, "1959"
    else:
        age, key = 75, "75"
    src, assumption = _SRC[key]
    return age, "%s [%s]" % (src, RULE_ID), assumption


def first_rmd_year(dob) -> int:
    return _date(dob).year + start_age(dob)[0]


def table():
    return [
        {"born_from": "0001-01-01", "born_to": "1949-06-30", "age": 72, "exact_age": "70 1/2", "assumption": True},
        {"born_from": "1949-07-01", "born_to": "1950-12-31", "age": 72, "exact_age": "72", "assumption": False},
        {"born_from": "1951-01-01", "born_to": "1958-12-31", "age": 73, "exact_age": "73", "assumption": False},
        {"born_from": "1959-01-01", "born_to": "1959-12-31", "age": 73, "exact_age": "73 (no final rule)", "assumption": True},
        {"born_from": "1960-01-01", "born_to": "9999-12-31", "age": 75, "exact_age": "75", "assumption": False},
    ]

"""IRMAA exposure: an INFORMATION line, NOT a cost (D151, 17 Nov 2026; the user: 'IRMAA as an info line outside the total').

IRMAA is the income-related surcharge on Medicare Part B and Part D premiums. It is set by the modified AGI of the year TWO YEARS BEFORE and billed in that later year, so the income a transition
creates in 2026 raises premiums in 2028. A cost of a later year belongs to the later-year projection (the annual tax engine), not to the transition cost: under the one-owner rule (D75,
DOUBLE_COUNT_RULES.md) this module only REPORTS the extra annual premium the transition income would cause, in `summary.irmaa_info`, with `included_in_total: false`. The projection charges it.

Rules used: bands and monthly adjustments of 2026 (reference/irmaa_2026.csv, tier-1 rows of HLT-01; the 2028 tables are not published, the 2026 ones are used and said so). MAGI = AGI (the tax-exempt
interest is not in the record). Filing status: single, head of household and qualifying surviving spouse use the single table; married joint the joint table; married separate the separate table
unless the client says the spouses lived apart all year (then the single table). A person counts if aged 63 or more on the valuation date (65 or more in 2028); the surcharge is per person."""
import csv
import os

PATH = os.path.join(os.path.dirname(__file__), "..", "..", "reference", "irmaa_2026.csv")
_T = {}


def tables():
    if not _T:
        with open(PATH, encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                _T.setdefault((r["coverage"], r["filing_status"]), []).append((int(r["band"]), float(r["lower"]), bool(int(r["lower_inclusive"])), float(r["monthly_adjustment"])))
        for v in _T.values():
            v.sort()
    return _T


def _key(fs, lived_apart):
    if fs == "mfj":
        return "mfj"
    if fs == "mfs" and not lived_apart:
        return "mfs"
    return "single"


def band(cov, fs, lived_apart, magi):
    """-> (band number, monthly adjustment) of Part B ('B') or Part D ('D') at this MAGI"""
    got = (1, 0.0)
    for b, lower, inclusive, adj in tables()[(cov, _key(fs, lived_apart))]:
        if b == 1 or (magi >= lower if inclusive else magi > lower):
            got = (b, adj)
    return got


def persons_on_medicare(persona, fs):
    """how many people of the return will be on Medicare when the 2026 income sets the 2028 premium (aged 63 or more now)"""
    import datetime as dt
    hh = persona["household"]
    val = dt.date.fromisoformat(persona["valuation_date"])
    n = 0
    for who in ("primary", "spouse"):
        p = hh.get(who)
        if not p or (who == "spouse" and fs not in ("mfj",)):
            continue
        dob = dt.date.fromisoformat(p["date_of_birth"])
        age = val.year - dob.year - ((val.month, val.day) < (dob.month, dob.day))
        if age >= 63:
            n += 1
    return n


def info(n_persons, fs, lived_apart, magi_before, magi_after, valuation_year):
    """the extra annual Part B + Part D premium the transition income would cause, as an information dict"""
    out = {"included_in_total": False, "owner": "the later-year projection (the annual tax engine): the surcharge of year %d is billed in year %d and must not be added to the transition cost" % (valuation_year, valuation_year + 2),
           "applies_in_year": valuation_year + 2, "persons_on_medicare": n_persons, "magi_before": round(magi_before, 2), "magi_after": round(magi_after, 2),
           "source": "reference/irmaa_2026.csv (HLT-01, 2026 tables, tier 1); the %d tables are not published, the 2026 ones are used" % (valuation_year + 2)}
    if n_persons <= 0:
        out.update(extra_annual_premium_usd=0.0, note="nobody on the return is 63 or older: no IRMAA follows from this income")
        return out
    b0, adj_b0 = band("B", fs, lived_apart, magi_before)
    b1, adj_b1 = band("B", fs, lived_apart, magi_after)
    d0, adj_d0 = band("D", fs, lived_apart, magi_before)
    d1, adj_d1 = band("D", fs, lived_apart, magi_after)
    extra = 12.0 * n_persons * ((adj_b1 + adj_d1) - (adj_b0 + adj_d0))
    out.update(part_b_band_before=b0, part_b_band_after=b1, part_d_band_before=d0, part_d_band_after=d1, extra_annual_premium_usd=round(extra, 2))
    return out

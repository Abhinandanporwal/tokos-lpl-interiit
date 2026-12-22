"""State tax of the income of funds (retirement engine, 23 Nov 2026, round M-072): what the data of DATA_STATE_FUND_TAX_2026-11-23 (the funds' sponsors' own tax-year-2025 documents) allows.
  * US-government-obligation interest inside a bond or money-market fund: the share of the fund's ordinary dividends that is state-exempt (Vanguard, Fidelity).  California, Connecticut and New York
    exempt it only when the fund met their 50 percent-of-assets test (the sponsors mark the funds that did / did not); every other taxing state exempts it pro rata.
  * Tax-exempt (municipal) interest: every income-tax state taxes the interest of OTHER states' bonds (Fidelity Capital Markets state tax guide, page 7); Illinois, Iowa and Wisconsin tax in-state bonds too
    (as the guide states).  A fund that publishes its share by state (VWAHX, Vanguard) is split: the share earned in the resident's state is exempt (unless the state taxes in-state bonds), the share
    earned in the territories is exempt everywhere, the rest is ADDED to the state base.  A municipal fund the data does not cover is left state-exempt (the old behaviour) and the caller flags it.
Everything the data does not name is unknown, never zero-filled silently."""
import csv
import pathlib

DIR = pathlib.Path(__file__).resolve().parent.parent / "inputs" / "STATE_FUND_TAX"
ABBR = {"AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia",
        "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine",
        "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
        "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York", "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon",
        "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia",
        "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming"}
THRESHOLD_STATES = ("CA", "CT", "NY")
_C = {}


def _rows(path):
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _load():
    if "u" in _C:
        return
    _C["u"], _C["m"], _C["s"] = {}, {}, {}
    p = DIR / "fund_usgo_share_2025.csv"
    if p.exists():
        for r in _rows(p):
            _C["u"][r["product_id"]] = (float(r["usgo_share"]), r["meets_ca_ct_ny_test"] == "True")
    p = DIR / "fund_muni_state_shares_2025.csv"
    if p.exists():
        for r in _rows(p):
            _C["m"].setdefault(r["product_id"], {})[r["jurisdiction"]] = (float(r["state_share"]), float(r["territory_share_exempt_everywhere"]))
    p = DIR / "state_muni_treatment_2025.csv"
    if p.exists():
        for r in _rows(p):
            _C["s"][r["jurisdiction"]] = (r["out_of_state_municipal_interest_taxable"] == "True", r["in_state_municipal_interest_taxable"] == "True")


def usgo(ticker):
    """(share of the ordinary dividends, meets the California / Connecticut / New York test) or None when the data does not name the fund"""
    _load()
    return _C["u"].get(ticker)


def exempt_usgo(ticker, state, ordinary_income):
    """the part of a taxable holding's ordinary income that the state exempts as interest on US government obligations"""
    u = usgo(ticker)
    if u is None or not ordinary_income or ordinary_income <= 0:
        return 0.0
    share, meets = u
    if state in THRESHOLD_STATES and not meets:
        return 0.0
    return ordinary_income * share


def muni_added(ticker, state, tax_exempt_interest):
    """-> (amount ADDED to the state base, unknown) for the federally tax-exempt interest of a holding.  unknown = True when the fund has no published split by state (the interest is then left state-exempt)"""
    _load()
    if not tax_exempt_interest or tax_exempt_interest <= 0 or state not in ABBR:
        return 0.0, False
    treat = _C["s"].get(ABBR[state])
    split = _C["m"].get(ticker)
    if treat is None:
        return 0.0, True
    out_taxable, in_taxable = treat
    if not out_taxable:                                                    # a state without an income tax: nothing is added
        return 0.0, False
    if split is None:
        return 0.0, True
    st_share, terr = split.get(ABBR[state], (0.0, next(iter(split.values()))[1]))
    exempt = terr + (0.0 if in_taxable else st_share)
    return tax_exempt_interest * max(0.0, 1.0 - exempt), False

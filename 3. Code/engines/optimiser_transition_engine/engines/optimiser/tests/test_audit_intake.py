"""Regression tests for the intake / data audit (tests/_strat/audit_intake.md): one test per fixed flaw. SYNTHETIC inputs only.

Pure-function tests need no data; the `prepare` tests share ONE Engine (about 10 s per household).
Run: python tests/test_audit_intake.py
"""
from __future__ import annotations

import copy
import json
import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _harness import raises, run_tests  # noqa: E402
from _paths import DATA_ROOT, inputs_of  # noqa: E402
from optengine.lib import m0_intake as M0  # noqa: E402
from optengine.lib.m1_screening import _clusters  # noqa: E402
from optengine.lib.m4_tax import TaxParams, _EMPTY_PARAMS, apply_local_tax, local_rate_for, state_ages  # noqa: E402

_S: dict = {}


def eng():
    if "e" not in _S:
        from optengine import Engine
        _S["e"] = Engine(DATA_ROOT)
    return _S["e"]


def fixture():
    p, c = inputs_of("FIX_4302")
    return json.loads(Path(p).read_text(encoding="utf-8")), json.loads(Path(c).read_text(encoding="utf-8"))


# ------------------------------------------------------------------ pure functions
def test_age_is_exact_on_the_birthday():
    assert M0._age("1976-06-15", "2026-06-15") == 50.0          # days / 365.25 gave 49.9986: the 50+ catch-up was missed
    assert M0._age("1961-11-06", "2026-11-06") == 65.0
    assert 49.99 < M0._age("1976-06-15", "2026-06-14") < 50.0
    assert M0._age("2000-02-29", "2028-02-29") == 28.0


def test_long_term_needs_more_than_one_year():
    d = date.fromisoformat
    assert not M0._is_long(d("2023-03-01"), d("2024-03-01"))   # leap day inside: 366 days, still the anniversary = short
    assert M0._is_long(d("2023-03-01"), d("2024-03-02"))
    assert not M0._is_long(d("2024-03-01"), d("2025-03-01"))
    assert M0._is_long(d("2024-03-01"), d("2025-03-02")) and not M0._is_long(d("2025-03-02"), d("2026-03-01"))


def test_exit_schedule_is_read_by_from_year_not_list_order():
    ex = {"kind": "surrender_charge", "end_date": None, "anchor_date": "2025-11-16",
          "schedule": [{"from_year": 2, "rate": 0.05}, {"from_year": 1, "rate": 0.07}]}   # unsorted
    assert M0.exit_rate_today(ex, "2026-01-01") == 0.07 and M0.exit_rate_today(ex, "2026-12-01") == 0.05
    assert M0.exit_rate_today(ex, "2026-11-16") == 0.05          # the anniversary starts contract year 2


def test_wash_sale_counts_a_purchase_in_another_account():
    lots = pd.DataFrame({"lot_id": ["L1", "L2", "L3", "L4"], "instrument": ["AAA", "AAA", "BBB", "AAA"],
                         "account_id": ["TAX", "IRA", "TAX", "TAX2"], "deposit_kind": [None, None, None, None],
                         "acquisition_date": ["2020-01-02", "2026-11-01", "2020-01-02", "2026-06-01"],
                         "bought_within_30d": [None, None, None, None]})
    hit = M0.wash_sale_from_lots(lots, "2026-11-16")
    assert hit == ["L1", "L4"], hit                              # L2 is the purchase itself (nothing else recent); L3 other security
    assert lots.set_index("lot_id").bought_within_30d.notna().to_dict() == {"L1": True, "L2": False, "L3": False, "L4": True}


def test_clusters_survive_zero_or_one_instrument():
    labels, corr = _clusters(pd.DataFrame({"X": [0.01, 0.02, 0.03]}), 0.9, 2)
    assert list(labels) == [1] and corr.shape == (1, 1)
    labels, corr = _clusters(pd.DataFrame(index=range(3)), 0.9, 2)
    assert len(labels) == 0


def _td(rows):
    return SimpleNamespace(local=pd.DataFrame(rows, columns=["jurisdiction", "param", "tax_year", "value_std"]))


def test_local_rate_takes_a_table_key_and_never_the_nonresident_rate():
    td = _td([("IN:Adams", "county_income_tax_rate", "2026", "0.008"),
              ("IN:Adams", "county_income_tax_rate_nonresident", "2026", "0.016"),     # same year, listed last
              ("NY:New York City", "resident_rate", "2025", "0.03078")])
    for key in ("IN:Adams", "Adams", "in:adams"):
        p = apply_local_tax(TaxParams(**{**_EMPTY_PARAMS, "state": "IN"}), td, "IN", key)
        assert p.local_rate == 0.008 and "nonresident" not in p.local_note, (key, p.local_rate, p.local_note)
    p = apply_local_tax(TaxParams(**{**_EMPTY_PARAMS, "state": "NY"}), td, "NY", "NY:New York City")
    assert p.local_rate == 0.03078
    p = apply_local_tax(TaxParams(**{**_EMPTY_PARAMS, "state": "NY"}), td, "NY", "Nowhere")
    assert p.local_rate == 0.0 and "0 used" in p.local_note       # still logged, never silent


# ------------------------------------------------------------------ one household through steps 1-5
def test_planned_move_new_state_is_read():
    p, c = fixture()
    p["household"]["retirement_state"], p["household"]["planned_move"] = None, {"year": 2030, "new_state": "FL", "new_country": None}
    assert eng().prepare(p, c).profile.household["retirement_state"] == "FL"


def test_unknown_basis_taxable_lot_is_not_sold_and_says_why():
    p, c = fixture()
    n = 0
    for a in c["accounts"]:
        if a["tax_bucket"] == "taxable":
            for h in a["holdings"]:
                if h["product_type"] in ("etf", "mutual_fund", "stock"):
                    for l in h["lots"]:
                        l["basis_status"], l["basis_total"] = "unknown", None
                        n += 1
    assert n, "the fixture has no taxable fund lot"
    L = eng().prepare(p, c).book.lots
    u = L[(L.account_bucket == "taxable") & L.basis.isna() & L.product_type.isin(["etf", "mutual_fund", "stock"])]
    assert len(u) == n and not u.sellable.any() and u.exit_flags.str.contains("basis unknown").all()


def test_need_stated_after_tax_is_not_taxed_again():
    p, c = fixture()
    p["retirement"]["income_need"]["basis"] = "after_tax"
    h = eng().prepare(p, c).profile.household
    assert h["income_need_after_tax"] == h["income_need"]
    p["retirement"]["income_need"]["basis"] = "pre_tax"
    h = eng().prepare(p, c).profile.household
    assert h["income_need_after_tax"] <= h["income_need"]


def test_65_is_judged_at_the_end_of_the_tax_year_and_the_note_says_so():
    p, c = fixture()
    vd = p["valuation_date"]
    # born in December: 64 on the valuation date (November), 65 before the close of the tax year
    p["household"]["primary"]["date_of_birth"] = f"{int(vd[:4]) - 65}-12-20"
    prof = eng().prepare(p, c).profile
    assert prof.household["n_age65plus"] >= 1 and prof.household["age_primary"] < 65
    assert any("65 before the end of tax year" in n for n in prof.flags["intake_assumptions"]), prof.flags["intake_assumptions"]


def test_stated_emergency_reserve_that_is_not_used_is_flagged():
    p, c = fixture()
    p["liquidity"]["emergency_reserve"] = 987654.0
    prof = eng().prepare(p, c).profile
    assert any("emergency reserve" in n for n in prof.flags["intake_assumptions"])


def test_exclusions_that_leave_nothing_buyable_stop_with_a_clear_error():
    p, c = fixture()
    p["profile"]["exclusions"] = ["Equities and indices", "ETFs and mutual funds", "Nominal bonds and treasuries", "TIPS",
                                  "Cash and T-bills", "Gold and commodities", "Bitcoin and Ethereum", "Listed real estate"]
    with raises(M0.IntakeError):
        eng().prepare(p, c)


# ------------------------------------------------------------------ owner decisions of 16 Nov 2026 (Q1-Q8)
def test_q8_nyc_resident_rate_follows_the_household_bracket():
    rows = []
    for i, (r, lo) in enumerate(zip(("0.03078", "0.03762", "0.03819", "0.03876"), ("0", "12000", "25000", "50000"))):
        rows += [("NY:New York City", "resident_rate", "2025", r, "single", f"R{i}"),
                 ("NY:New York City", "bracket_lower", "2025", lo, "single", f"B{i}")]
    td = SimpleNamespace(local=pd.DataFrame(rows, columns=["jurisdiction", "param", "tax_year", "value_std", "filing_status", "row_id"]))
    got = {}
    for inc in (5000, 30000, 80000):
        p = apply_local_tax(TaxParams(**{**_EMPTY_PARAMS, "state": "NY"}), td, "NY", "NY:New York City", "single", inc)
        got[inc] = p.local_rate
        assert "row R" in p.local_note and "16 Nov 2026" in p.local_note
    assert got == {5000: 0.03078, 30000: 0.03819, 80000: 0.03876}, got


def test_q7_iowa_school_district_surtax_replaces_the_median():
    rows = [("IA:A school district", "school_district_surtax_rate", "2024", "0.05", "", "S1"),
            ("IA:A school district", "school_district_surtax_rate", "2025", "0.07", "", "S2"),
            ("IA:B school district", "school_district_surtax_rate", "2025", "0.01", "", "S3")]
    td = SimpleNamespace(local=pd.DataFrame(rows, columns=["jurisdiction", "param", "tax_year", "value_std", "filing_status", "row_id"]))
    rule = {"local": {"mode": "statewide_default", "base": "state_tax"}}
    r, note = local_rate_for(td, "IA", None, rule, "IA:A school district")
    assert r == 0.07 and "S2" in note
    r, note = local_rate_for(td, "IA", None, rule, "IA:Nowhere school district")
    assert "not in the table" in note and 0 <= r < 0.2


def test_q5_state_ages_follow_the_rule_files_age_basis():
    hh = {"age_primary": 64.9, "age_spouse": 66.0, "dob_primary": "1961-12-20", "dob_spouse": "1960-01-01", "tax_year": 2026,
          "filing_status": "mfj"}
    assert state_ages({}, hh) == (64.9, 66.0)
    a = state_ages({"age_basis": "year_end"}, hh)
    assert a[0] >= 65.0 and a[1] > 66.0
    assert state_ages({"age_basis": "year_end"}, dict(hh, ages_at_valuation=True)) == (64.9, 66.0)
    assert state_ages({}, dict(hh, filing_status="mfs"))[1] is None


def test_q6_mfs_gets_no_senior_deduction_and_says_so():
    from optengine.data_bundle import DataBundle
    from optengine.lib.m4_tax import TaxData, load_tax_params
    rd = DataBundle(DATA_ROOT)
    td = TaxData(rd.path("TAX_DATA_FINAL/TAX_DATA_FINAL/tax/ENGINE"), 2026, rd=rd)
    p = load_tax_params(td, "mfs", "IL", None)
    assert p.senior_ded == 0.0 and any("owner-approved reading, 16 Nov 2026" in n for n in p.notes)
    assert load_tax_params(td, "single", "IL", None).senior_ded > 0


def test_q3_the_larger_of_the_stated_reserve_and_the_months_rule_is_kept_back():
    p, c = fixture()
    p["liquidity"]["emergency_reserve"] = 987654.0
    h = eng().prepare(p, c).profile.household
    assert h["emergency_reserve"] == 987654.0
    p["liquidity"]["emergency_reserve"] = 0.0
    h0 = eng().prepare(p, c).profile.household
    assert 0 < h0["emergency_reserve"] < 987654.0 and h0["emergency_reserve"] == round(h0["emergency_reserve"], 6)


def test_q4_mfs_tax_figures_use_the_primary_only():
    from _gen import household
    p, c = household(7301, filing_status="married_separate")
    P = json.loads(Path(p).read_text(encoding="utf-8"))
    h = eng().prepare(p, c).profile.household
    from optengine.lib.m4_tax import is_mfs_return, state_ages
    assert is_mfs_return(h) and h["n_people"] == 2 and state_ages({}, h)[1] is None and h["n_age65plus"] <= 1
    assert h["wages_total"] == float(P["household"]["primary"]["earned_income"]["annual_gross"])


def test_q2_after_tax_need_is_grossed_up_where_it_is_consumed_as_pre_tax():
    p, c = fixture()
    p["retirement"]["income_need"]["basis"] = "pre_tax"
    ctx = eng().prepare(p, c)
    assert ctx.models.tax.income_need_pretax == ctx.profile.household["income_need"]
    p["retirement"]["income_need"]["basis"] = "after_tax"
    ctx = eng().prepare(p, c)
    h, t = ctx.profile.household, ctx.models.tax
    assert h["income_need_after_tax"] == h["income_need"]                      # A6 keeps the stated figure
    assert abs(t.income_need_pretax - (h["income_need"] + t.retirement_need_tax())) < 1.0   # n = need + tax(n)
    assert t.income_need_pretax >= h["income_need"]


if __name__ == "__main__":
    run_tests(globals())

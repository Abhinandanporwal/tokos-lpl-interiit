"""Phase 2 acceptance: steps 1-5 identical to v4.3 before D9, then D9 applied.

Run: python tests/test_phase2.py          (about 1-2 minutes: three households through steps 1-5 + unit tests)
The full 13-household identity check is tools/compare_steps.py; the D9 measurement is tools/d9_effect.py.
"""
from __future__ import annotations

import copy
import json
import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "tools"))

from _harness import raises, run_tests, skip  # noqa: E402
from compare_steps import REF, compare_household, inputs_of  # noqa: E402
from optengine import Engine  # noqa: E402
from optengine.config import DEFAULT_CONFIG, from_v43, to_v43_view  # noqa: E402
from optengine.steps.deposits import deposit_terms, nearest_term  # noqa: E402

DATA_ROOT = ROOT.parents[1]          #: the folder holding the *_FINAL data packages
FDIC = {"savings": 0.0038, "cd": {1: 0.0023, 3: 0.0114, 6: 0.0139, 12: 0.0176, 24: 0.0155}}


def _has_ref(h):
    if not (REF / "main" / h / "reference.json").exists():
        skip(f"no reference for {h}")


def test_identity_before_d9_three_households():
    """ on the upgraded inputs vs the v4.3 oracle (D9 off): GEN_4300 (CD within 12 months), FIX_4302 (locked lots,
    annuity default), GEN_4310 (bracket staging): none has an approved tax-data change, so all must be identical."""
    for h in ("GEN_4300", "FIX_4302", "GEN_4310"):
        _has_ref(h)
        n, diffs = compare_household(h)
        assert n >= 30 and not diffs, f"{h}: {diffs[:5]}"


def test_d9_terms_unit():
    lots = pd.DataFrame([
        {"lot_id": "L1", "holding_id": "H1", "deposit_kind": "cd", "deposit_rate": 0.02, "deposit_months": 3.0},
        {"lot_id": "L2", "holding_id": "H2", "deposit_kind": "cd", "deposit_rate": None, "deposit_months": 18.0},
        {"lot_id": "L3", "holding_id": "H3", "deposit_kind": "savings", "deposit_rate": 0.005, "deposit_months": None},
        {"lot_id": "L4", "holding_id": "H4", "deposit_kind": None, "deposit_rate": None, "deposit_months": None}])
    ci = {"accounts": [{"holdings": [
        {"holding_id": "H1", "exit_terms": {"anchor_date": "2026-05-01", "end_date": "2027-02-01"}, "income": {}},   # 9 months
        {"holding_id": "H2", "exit_terms": {}, "income": {"trailing_yield": None}},
        {"holding_id": "H3", "exit_terms": {}, "income": {}}, {"holding_id": "H4"}]}]}
    t = deposit_terms(lots, ci, FDIC).set_index("lot_id")
    assert list(t.index) == ["L1", "L2", "L3"] and t.loc["L1", "instrument"] == "DEP_H1"
    # L1: life 2026-05-01.. 2027-02-01 = 276 days = 9.07 months -> nearest FDIC term 12 (2.93 away vs 3.07 from 6); tau 3/12
    assert t.loc["L1", "term_months"] == 12 and abs(t.loc["L1", "tau_m"] - 0.25) < 1e-12
    assert abs(t.loc["L1", "r12"] - (0.02 * 0.25 + 0.0176 * 0.75)) < 1e-12
    # L2: no dates -> 12 months SYNTHETIC; no rate anywhere -> FDIC 12-month rate SYNTHETIC; matures after the year -> tau 1
    assert t.loc["L2", "term_months"] == 12 and t.loc["L2", "tau_m"] == 1.0 and abs(t.loc["L2", "rate"] - 0.0176) < 1e-12
    assert "SYNTHETIC CD term" in t.loc["L2", "notes"] and "SYNTHETIC deposit rate" in t.loc["L2", "notes"]
    # L3: savings keeps its own rate
    assert t.loc["L3", "tau_m"] == 1.0 and t.loc["L3", "r12"] == 0.005 and t.loc["L3", "notes"] == ""
    assert nearest_term(18, [12, 24]) == 12 and nearest_term(19, [12, 24]) == 24 and nearest_term(9, [6, 12]) == 6   # tie: shorter


def test_d9_end_to_end_gen4300():
    _has_ref("GEN_4300")
    cfg, _ = from_v43(json.loads((REF / "main" / "GEN_4300" / "reference.json").read_text(encoding="utf-8"))["config"])
    cfg["intake"]["deposits"]["own_instrument"] = True
    ctx = Engine(DATA_ROOT, full_config=cfg).prepare(*inputs_of("GEN_4300"))
    lots, mi, sl = ctx.book.lots, ctx.market.mi, ctx.universe.shortlist.set_index("instrument")
    dep = lots[lots.deposit_kind.notna()]
    assert set(dep.instrument) == {"DEP_H006", "DEP_H007"} and "CASH_SWEEP" not in set(lots.instrument)
    for t in dep.instrument:
        assert not sl.loc[t, "buy_allowed"] and sl.loc[t, "kind"] == "deposit" and sl.loc[t, "is_reserve"]
        k = mi.instruments.index(t)
        assert (mi.B.loc[t] == 0).all() and float(mi.sigma.loc[t, t]) == 0.0
        assert abs(mi.scen[:, k].std()) < 1e-15 and abs(mi.scen[:, k].mean() - mi.mu[t]) < 1e-15   # constant return, vol 0
    r = {d["instrument"]: d for d in ctx.profile.intake.flags["deposits_d9"]}
    assert abs(mi.mu["DEP_H007"] - 0.0038) < 1e-12 and r["DEP_H006"]["term_months"] == 6


def test_no_hidden_state_in_ported_code():
    lib = ROOT / "optengine" / "lib"
    src = {p.name: p.read_text(encoding="utf-8") for p in lib.glob("*.py")}
    assert not [n for n, s in src.items() if "lru_cache" in s], "module-level caches are hidden state"
    assert not [n for n, s in src.items() if re.search(r'cfg\[["\']_', s)], "private keys in cfg"
    assert not [k for k in to_v43_view(DEFAULT_CONFIG) if str(k).startswith("_")]
    for n, s in src.items():   # every pandas read goes through the DataBundle
        assert not re.search(r"pd\.read_csv\(", s), f"{n} reads a CSV outside the DataBundle"


def test_prepare_is_pure_and_records_the_bundle():
    _has_ref("GEN_4301")
    per, ci = inputs_of("GEN_4301")
    p_doc, c_doc = json.loads(per.read_text(encoding="utf-8")), json.loads(ci.read_text(encoding="utf-8"))
    p0, c0 = copy.deepcopy(p_doc), copy.deepcopy(c_doc)
    eng = Engine(DATA_ROOT)
    ctx = eng.prepare(p_doc, c_doc)
    assert p_doc == p0 and c_doc == c0, "prepare must not mutate the caller's dicts"
    files = [f for f, _ in ctx.data_bundle["files"]]
    for want in ("TAX_DATA_FINAL/TAX_DATA_FINAL/tax/ENGINE/current_values.csv", "COSTS_FINAL/COSTS_V2/COST_TABLE_BY_PRODUCT.csv",
                 "ASSET_DATA_FINAL/ASSET_DATA_V2/02_ETFs_and_mutual_funds/prices.csv", "optengine:data/synthetic_data.json",
                 "CI_FINAL/CI_FINAL/validators/rules.py", "PERSONAS_FINAL/PERSONAS_FINAL/PERSONA_SCHEMA.md"):
        assert want in files, f"{want} not recorded in the data bundle"
    assert not [f for f in files if ":" in f.split("/")[0] and not f.startswith("optengine:")], "absolute path recorded"
    with raises(Exception):
        ctx.config = {}            # frozen
    assert ctx.timings and ctx.inputs["persona"]["sha256"]


def test_engine_reuse_a_b_a():
    """One Engine (step 2 cached) serves A, then B, then A again: B matches its reference, the second A matches the first
    (nothing a client run does leaks into the cached market data), and each client's data record is its own."""
    for h in ("GEN_4301", "GEN_4300"):
        _has_ref(h)
    cfg, _ = from_v43(json.loads((REF / "main" / "GEN_4301" / "reference.json").read_text(encoding="utf-8"))["config"])
    eng = Engine(DATA_ROOT, full_config=cfg)
    for h in ("GEN_4301", "GEN_4300", "GEN_4301"):
        n, diffs = compare_household(h, eng=eng)
        assert not diffs, f"{h} through a reused Engine: {diffs[:5]}"
    a1 = eng.prepare(*inputs_of("GEN_4301")).data_bundle
    eng.prepare(*inputs_of("GEN_4300"))
    a2 = eng.prepare(*inputs_of("GEN_4301")).data_bundle
    assert a1 == a2, "a client's data record depends on the clients served before"
    b = eng.prepare(*inputs_of("GEN_4300")).data_bundle
    assert {f for f, _ in b["files"]} != {f for f, _ in a1["files"]}   # inputs (and possibly state rules) differ


def test_team_tax_model_missing_m4_results_fails_loudly():
    class OnlyProtocol:                     # the six protocol methods, nothing else
        def marginal_rates(self): return {}
        def retirement_rate(self): return 0.0
        def price(self, sells, base=None): return {}
        def linearise(self, lots, sells=None): return None
        def bracket_room(self, extra_gain_base, tol): return 0.0
        def drag(self, yield_split): return 0.0
    _has_ref("GEN_4301")
    with raises(TypeError):
        Engine(DATA_ROOT, tax=OnlyProtocol()).prepare(*inputs_of("GEN_4301"))


if __name__ == "__main__":
    run_tests(globals())

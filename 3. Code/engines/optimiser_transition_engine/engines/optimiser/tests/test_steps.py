"""Phase 6: one contract test per step (1, 2, 3, 4, 5, 7) on two households: a SYNTHETIC generator  household (seed 7105,
five accounts) and the locked-lot / annuity fixture (FIX_4302). Nothing here solves an LP: steps 1-5 + step 7 on the CI.

Run: python tests/test_steps.py   (about 1 minute)
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _gen import household  # noqa: E402
from _harness import run_tests, skip  # noqa: E402
from _paths import DATA_ROOT, inputs_of  # noqa: E402
from optengine import Engine  # noqa: E402
from optengine.contracts import RunResult  # noqa: E402
from optengine.core.solver import Core, is_cash  # noqa: E402
from optengine.interfaces.costs import CostModel  # noqa: E402
from optengine.interfaces.tax import TaxModel  # noqa: E402
from optengine import sleeves as SL  # noqa: E402
from optengine.steps import s7_output_validation as s7  # noqa: E402

_S: dict = {}
LOT_COLS = ["lot_id", "holding_id", "account_id", "account_type", "account_bucket", "owner", "instrument", "value", "basis",
            "gain_fraction", "term", "taxable_on_sale", "locked"]


def eng():
    if "e" not in _S:
        _S["e"] = Engine(DATA_ROOT)
    return _S["e"]


def ctxs() -> dict:
    """{name: Context}: the generator household (skipped when the generator is absent) and the fixture."""
    if "c" not in _S:
        _S["c"] = {"fixture FIX_4302": eng().prepare(*inputs_of("FIX_4302"))}
        try:
            _S["c"]["generator 7105"] = eng().prepare(*household(7105))
        except Exception as e:      # the harness Skip when the generator is not next to this package
            if type(e).__name__ != "Skip":
                raise
    return _S["c"]


# ------------------------------------------------------------------ step 1: intake
def test_s1_intake_tables_and_totals():
    for name, c in ctxs().items():
        lots = c.book.lots
        assert set(LOT_COLS) <= set(lots.columns), (name, set(LOT_COLS) - set(lots.columns))
        assert lots.lot_id.is_unique and (lots.value >= 0).all(), name
        assert lots.groupby("account_id").owner.nunique().max() == 1, f"{name}: an account with two owners"
        doc = c.book.raw_ci
        for scope in sorted({a.get("scope") for a in doc["accounts"]}):          # every scope's value is carried (held-away lots are locked)
            ci_total = sum(float(h["market_value"]) for a in doc["accounts"] if a.get("scope") == scope for h in a["holdings"])
            got = float(lots[lots.scope == scope].value.sum())
            assert abs(got - ci_total) <= 1.0 + 1e-6 * ci_total, (name, scope, got, ci_total)
        assert lots[lots.scope != "in_scope"].locked.fillna(False).astype(bool).all(), f"{name}: an out-of-scope lot is sellable"
        assert c.profile.household["filing_status"] and c.profile.household["state"], name


def test_s1_rejects_a_ci_that_breaks_a_hard_rule():
    import copy
    from optengine.lib.m0_intake import IntakeError
    p, ci = inputs_of("FIX_4302")
    import json
    doc = json.loads(ci.read_text(encoding="utf-8"))
    bad = copy.deepcopy(doc)
    bad["accounts"][0]["holdings"][0]["lots"][0]["market_value"] = -5.0
    try:
        eng().prepare(p, bad)
    except IntakeError:
        return
    raise AssertionError("a negative lot value was accepted")


# ------------------------------------------------------------------ step 2: market data
def test_s2_market_data_is_loaded_once_and_complete():
    md = eng().market_data()
    assert md is eng().market_data(), "step 2 must be cached per Engine"
    assert len(md.master) and "instrument" in md.master and md.master.instrument.is_unique
    assert len(md.prices) and len(md.monthly) and len(md.distributions)
    assert "fdic" in md.series and "market_weights" in md.reference


# ------------------------------------------------------------------ step 3: tax and cost models
def test_s3_models_implement_the_documented_protocols():
    for name, c in ctxs().items():
        tax, costs = c.models.tax, c.models.costs
        assert isinstance(tax, TaxModel) and isinstance(costs, CostModel), name
        r = tax.marginal_rates()
        assert {"st_gain", "lt_gain"} <= set(r) and all(0.0 <= v < 1.0 for v in r.values() if isinstance(v, float)), (name, r)
        assert 0.0 <= tax.retirement_rate() < 1.0 and tax.agi() == tax.agi() and tax.federal_bracket_rate() < 1.0, name
        assert c.profile.household["income_need_after_tax"] <= c.profile.household["income_need"] + 1e-6, name


# ------------------------------------------------------------------ step 4: universe and screening
def test_s4_every_instrument_has_a_sleeve_and_the_ci_is_covered():
    for name, c in ctxs().items():
        ins = c.universe.screen.instruments
        assert len(c.universe.shortlist) > 0, name
        assert {"sleeve", "is_stock", "is_crypto", "is_reserve"} <= set(ins.columns), (name, set(ins.columns))
        assert ins.sleeve.notna().all() and not (ins.sleeve == "").any(), (name, "an instrument without a sleeve")
        held = set(c.book.lots.instrument)
        assert held <= set(ins.instrument) | {"CASH_SWEEP"}, (name, held - set(ins.instrument))
    # G2: a sleeve the table does not cover is never dropped silently: each one is reported with its handling
    for line in SL.check(eng().market_data().master):
        assert "SYNTHETIC" in line or "not bought" in line, line


# ------------------------------------------------------------------ step 5: market model
def test_s5_market_inputs_are_finite_and_psd():
    for name, c in ctxs().items():
        mi = c.market.mi
        assert np.isfinite(mi.mu.values).all() and np.isfinite(mi.er.values).all(), name
        S = np.asarray(mi.sigma, dtype=float)
        assert S.shape[0] == S.shape[1] and np.allclose(S, S.T, atol=1e-10), name
        assert np.linalg.eigvalsh((S + S.T) / 2).min() > -1e-9, (name, "covariance is not PSD")
        assert len(c.market.weekly) > 0 and mi.scen.shape[0] > 0 and mi.scen_eval.shape[0] >= mi.scen.shape[0] and np.isfinite(mi.scen).all(), name


# ------------------------------------------------------------------ deposits (D9) as cash
def test_deposits_move_like_cash():
    for name, c in ctxs().items():
        dep = [t for t in c.book.lots.instrument if str(t).startswith("DEP_")]
        if not dep:
            continue
        assert all(is_cash(t) for t in dep), name
        core = Core(c)
        sells = np.where(c.book.lots.instrument.isin(dep), c.book.lots.value, 0.0)
        assert core.ticket_charges(sells, {}) == 0.0, "a deposit must cost no ticket"
        return
    skip("no household here holds a deposit")


# ------------------------------------------------------------------ step 7: output validation on the CI alone
def test_s7_the_ci_alone_round_trips_and_writes_its_files():
    for name, c in ctxs().items():
        core = Core(c)
        base = eng()._baseline(core, core.evaluate("CI (retain)", core.ci_positions(), 0.0, 0.0))
        r = eng().validate(c, RunResult(results=(), pis=(), baseline=base))
        assert len(r.pis) == 1 and r.pis[0].candidate.kind == "retain", name
        assert r.pis[0].roundtrip["ok"], (name, r.pis[0].roundtrip)
        with tempfile.TemporaryDirectory() as d:
            files = s7.write(d, c, r)
            names = {Path(f).name for f in files}
            assert {"candidates.csv", "assumptions_log.json"} <= names and any(n.endswith(".json") and "retain" in n for n in names), names
            for f in files:
                if str(f).endswith((".json", ".csv")):
                    assert str(d) not in Path(f).read_text(encoding="utf-8"), f"an absolute path leaked into {Path(f).name}"


if __name__ == "__main__":
    run_tests(globals())

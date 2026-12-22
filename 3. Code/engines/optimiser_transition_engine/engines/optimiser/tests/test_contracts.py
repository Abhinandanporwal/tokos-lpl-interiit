"""Phase 6: contract tests for the two interfaces other teams replace: TaxModel (interfaces/tax.py) and CostModel
(interfaces/costs.py). What a team's engine must satisfy, checked on the built-in models by rule (no household numbers):
the same 20 sale lists (drawn by rule from a household's lots, seeded) give the same exact tax in any order and on any
repeat; documented result keys; term overrides, bracket room and linearisation behave as documented; the exact-tax loop
converges or reports that it did not; cost charges are non-negative and monotone; and a foreign TaxModel (a stub that only
knows the documented interface) can replace the built-in pricing and the core still runs and uses it.

Run: python tests/test_contracts.py   (about 4 minutes: one A1 grid on the fixture + one tracking solve with the stub)
"""
from __future__ import annotations

import random
import sys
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
from optengine.core.solver import OK  # noqa: E402
from optengine.interfaces.costs import CostModel  # noqa: E402
from optengine.interfaces.tax import TaxModel  # noqa: E402

_S: dict = {}
KEYS = {"realised_st", "realised_lt", "tax_increase", "base_tax", "after_tax"}


def eng():
    if "e" not in _S:
        _S["e"] = Engine(DATA_ROOT)
    return _S["e"]


def ctxs() -> dict:
    if "c" not in _S:
        _S["c"] = {"fixture FIX_4302": eng().prepare(*inputs_of("FIX_4302"))}
        try:
            _S["c"]["generator 7105"] = eng().prepare(*household(7105))
        except Exception as e:                     # the harness Skip: no generator next to this package
            if type(e).__name__ != "Skip":
                raise
    return _S["c"]


def sale_lists(lots: pd.DataFrame, n: int = 20, seed: int = 20261116) -> list[dict]:
    """n seeded sale lists: a random subset of the sellable lots, each sold in a random share of its value."""
    ok = lots[~lots.locked.fillna(False).astype(bool)] if "locked" in lots else lots
    if "sellable" in ok:
        ok = ok[ok.sellable.astype(bool)]
    ids, rng = list(ok.lot_id), random.Random(seed)
    val = dict(zip(ok.lot_id, ok.value))
    out = []
    for _ in range(n):
        pick = rng.sample(ids, rng.randint(1, len(ids))) if ids else []
        out.append({l: round(val[l] * rng.choice([0.1, 0.25, 0.5, 0.75, 1.0]), 2) for l in pick})
    return out


# ------------------------------------------------------------------ TaxModel.price
def test_price_is_deterministic_and_order_independent():
    for name, c in ctxs().items():
        tax = c.models.tax
        assert isinstance(tax, TaxModel), name
        for i, s in enumerate(sale_lists(c.book.lots)):
            a = tax.price(s)
            b = tax.price(dict(reversed(list(s.items()))))
            assert KEYS <= set(a) and "total_tax" in a["tax_increase"], (name, i, set(a))
            assert abs(a["tax_increase"]["total_tax"] - b["tax_increase"]["total_tax"]) < 1e-6, (name, i, "depends on the order")   # floating point only
            assert a["tax_increase"]["total_tax"] == tax.price(s)["tax_increase"]["total_tax"], (name, i, "not repeatable")
            inc = a["tax_increase"]["total_tax"]       # tax(base + gains) - tax(base), plus the 72(q) additional tax on an annuity
            assert abs(a["after_tax"]["total_tax"] - a["base_tax"]["total_tax"] + a["annuity_72q"] - inc) < 1e-6, (name, i)
        z = tax.price({})
        assert abs(z["tax_increase"]["total_tax"]) < 1e-9 and z["realised_st"] == 0.0 and z["realised_lt"] == 0.0, name


def test_price_terms_can_only_lower_the_tax_of_a_short_term_gain():
    done = False
    for name, c in ctxs().items():
        lots, tax = c.book.lots, c.models.tax
        cand = lots[(lots.term == "short") & lots.taxable_on_sale.astype(bool) & (lots.gain_fraction > 0)]
        if not len(cand):
            continue
        lid, v = cand.lot_id.iloc[0], float(cand.value.iloc[0])
        assert tax.price({lid: v}, terms={lid: "long"})["tax_increase"]["total_tax"] <= tax.price({lid: v})["tax_increase"]["total_tax"] + 1e-6
        done = True
    if not done:
        skip("no household here holds a short-term lot with a gain")


# ------------------------------------------------------------------ TaxModel.linearise / bracket_room / rates
def test_linearise_follows_its_documented_columns():
    for name, c in ctxs().items():
        lots, tax = c.book.lots, c.models.tax
        lin = tax.linearise(lots)
        assert list(lin.index) == list(lots.index) and {"gain", "short", "ordinary"} <= set(lin.columns), name
        assert np.isfinite(lin.gain.values.astype(float)).all() and (lin.ordinary.values >= -1e-12).all(), name
        assert (lin.short.values.astype(bool) == (lots.term == "short").values).all(), name
        pd.testing.assert_frame_equal(lin, tax.linearise(lots))                       # repeatable
        nonq = lots.account_bucket != "taxable"
        assert not (lin.gain[nonq.values & ~lots.taxable_on_sale.astype(bool).values].abs() > 0).any(), \
            f"{name}: a gain on a lot that is not taxable on sale"


def test_bracket_room_stays_inside_its_cap_and_grows_with_the_tolerance():
    for name, c in ctxs().items():
        tax = c.models.tax
        assert tax.bracket_room(0.0, 0.0, cap=0.0) == 0.0, name
        prev = -1.0
        for tol in (0.0, 0.01, 0.05, 0.2):
            r = tax.bracket_room(0.0, tol, cap=50_000.0)
            assert isinstance(r, float) and 0.0 <= r <= 50_000.0 and r >= prev - 1e-9, (name, tol, r, prev)
            prev = r


def test_marginal_rates_are_rates():
    for name, c in ctxs().items():
        r = c.models.tax.marginal_rates()
        assert r["lt_gain"] <= r["st_gain"] + 1e-9 and all(0.0 <= v < 1.0 for v in r.values() if isinstance(v, float)), (name, r)
        assert r == c.models.tax.marginal_rates(), "marginal_rates must not change between calls"


# ------------------------------------------------------------------ the exact-tax loop (owned by the core)
def test_exact_tax_loop_converges_or_says_it_did_not():
    c = ctxs()["fixture FIX_4302"]
    g = c.a1_grid()
    core, n_ok = g["core"], 0
    for s in g["solutions"]:
        if s["status"] not in OK:
            continue
        n_ok += 1
        assert isinstance(s.get("tax_loop_converged"), bool), "the loop must report whether it converged"
        if s["tax_loop_converged"]:
            tol = max(core.cfg["engine_tol_abs"], core.cfg["engine_tol_rel"] * max(s["tax_exact"], 1.0))
            assert abs(s["tax_exact"] - s["tax_linear"]) <= tol + 1e-9, "converged, but the linear and exact tax disagree"
        # the book's exact tax is the model's price of the book's own trades
        assert abs(s["tax_exact"] - c.models.tax.price(s["sells"])["tax_increase"]["total_tax"]) < 1e-6
    assert n_ok > 0, "no grid point solved"


# ------------------------------------------------------------------ CostModel
def test_cost_model_charges_are_non_negative_and_repeatable():
    for name, c in ctxs().items():
        cm, lots = c.models.costs, c.book.lots
        assert isinstance(cm, CostModel), name
        for t in sorted(set(lots.instrument) | set(c.universe.shortlist.instrument)):
            assert cm.per_dollar(t) >= 0.0 and cm.ticket(t) >= 0.0, (name, t)
            assert cm.per_dollar(t) == cm.per_dollar(t) and cm.ticket(t) == cm.ticket(t)
        for _, l in lots.iterrows():
            assert cm.exit_fee(l) >= 0.0, (name, l.lot_id)
        assert cm.closure_fee() >= 0.0 and 0.0 <= cm.advisory_fee_new() < 0.05, name
        fee = cm.fee_ci(lots, c.profile.intake.accounts)
        assert all(float(v) >= 0.0 for v in fee.values() if isinstance(v, (int, float))), (name, fee)
        # more dollars sold never cost less (per-dollar charge + a ticket per holding sold)
        t0 = lots.instrument.iloc[0]
        assert cm.per_dollar(t0) * 2000.0 + cm.ticket(t0) >= cm.per_dollar(t0) * 1000.0 + cm.ticket(t0)


# ------------------------------------------------------------------ a foreign TaxModel plugs in
class FlatTax:
    """A stand-in for a team's tax engine: knows only the documented interface. Pricing is flat rates on realised gains
    (short-term gain at the short rate, long-term at the long rate, no wash-sale rule); everything else is read from the
    household's default model, as a team model would compute them from the same household."""

    def __init__(self, lots: pd.DataFrame, base):
        self.lots, self._base = lots.set_index("lot_id"), base
        self._r = base.marginal_rates()

    def marginal_rates(self):
        return dict(self._r)

    def retirement_rate(self):
        return self._base.retirement_rate()

    def agi(self):
        return self._base.agi()

    def base_income(self):
        return self._base.base_income()

    def retirement_need_tax(self):
        return self._base.retirement_need_tax()

    def federal_bracket_rate(self):
        return self._base.federal_bracket_rate()

    def drag(self, yield_split):
        return self._base.drag(yield_split)

    def linearise(self, lots, sells=None):
        gf = lots.gain_fraction.values * lots.taxable_on_sale.values
        return pd.DataFrame({"gain": gf, "short": (lots.term == "short").values, "ordinary": np.zeros(len(lots))}, index=lots.index)

    def price(self, sells, base=None, wash_sale=None, terms=None):
        st = lt = 0.0
        for lid, s in sells.items():
            l = self.lots.loc[lid]
            g = float(l.gain_fraction * s) if l.taxable_on_sale else 0.0
            term = (terms or {}).get(lid, l.term)
            st, lt = (st + g, lt) if term == "short" else (st, lt + g)
        t = self._r["st_gain"] * st + self._r["lt_gain"] * lt
        return {"realised_st": st, "realised_lt": lt, "lots": [], "annuity_ordinary": 0.0, "annuity_72q": 0.0,
                "tax_increase": {"total_tax": t}, "base_tax": {"total_tax": 0.0}, "after_tax": {"total_tax": t}}

    def bracket_room(self, extra_gain_base, tol, *, base=None, cap=None):
        return float(cap or 0.0)


def test_a_foreign_tax_model_replaces_the_built_in_pricing():
    p, ci = inputs_of("FIX_4302")
    default = eng().prepare(p, ci)
    stub = FlatTax(default.book.lots, default.models.tax)
    assert isinstance(stub, TaxModel), "the stub does not satisfy the documented TaxModel protocol"
    e = Engine(DATA_ROOT, tax=stub)
    c = e.prepare(p, ci)
    assert c.models.tax is stub
    x = e.run(c, "benchmark_equal_weight")
    assert x.status in ("ok", "skipped", "infeasible") and (x.status == "ok" or x.reason), x.status
    assert x.status != "ok" or x.candidates
    for cand in x.candidates:      # the book's tax is the plugged-in model's price of its own trades
        assert abs(cand.tax - stub.price(cand.sells)["tax_increase"]["total_tax"]) < 0.01, cand.label


def test_a_model_missing_a_method_is_refused_at_step_3():
    class Half:
        def marginal_rates(self):
            return {}
    p, ci = inputs_of("FIX_4302")
    try:
        Engine(DATA_ROOT, tax=Half()).prepare(p, ci)
    except TypeError as e:
        assert "lacks" in str(e)
        return
    raise AssertionError("an incomplete TaxModel was accepted")


if __name__ == "__main__":
    run_tests(globals())

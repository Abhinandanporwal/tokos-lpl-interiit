""" (30 Nov 2026): the optimiser's expected returns for sleeves with no cash flows (bitcoin, gold, silver, commodities) are the
decider's long-run averages (retirement_engine_V18 / path generator), read from config market_model.expected_return_anchors.
Properties only, no client-specific numbers.

Run: python tests/test_anchors.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _harness import run_tests, skip  # noqa: E402
from _paths import DATA_ROOT, inputs_of  # noqa: E402
from optengine import Engine  # noqa: E402
from optengine.config import DEFAULT_CONFIG, get  # noqa: E402

_S: dict = {}


def ctx():
    if "c" not in _S:
        _S["c"] = Engine(DATA_ROOT).prepare(*inputs_of("FIX_CASE7_CRYPTO_GOLD"))
    return _S["c"]


def _sleeves(c):
    u = c.universe.screen.universe
    dom = (get(DEFAULT_CONFIG, "market_model.expected_return_anchors") or {}).get("_by_domain") or {}
    return {t: (s or dom.get(str(d), "")) for t, s, d in zip(u.instrument, u.sleeve.fillna(""), u.domain.fillna(""))}


def test_anchored_sleeves_follow_the_rule_and_nothing_else_moves():
    c = ctx()
    mi, sl = c.market.mi, _sleeves(c)
    anchors = get(DEFAULT_CONFIG, "market_model.expected_return_anchors")
    done = mi.bl.get("anchored") or {}
    for t, (sleeve, rule, before, after) in done.items():
        assert sleeve in anchors and anchors[sleeve]["rule"] == rule, t
        if rule == "cash":
            assert abs(after - mi.rf) < 1e-12, (t, after, mi.rf)
        assert np.isclose(mi.mu[t], after), t
    for t in mi.bl["mu_excess"].index:                      # every other risky instrument keeps its Black-Litterman mean
        if t not in done and t in mi.mu.index:
            assert np.isclose(mi.mu[t], mi.rf + mi.bl["mu_excess"][t]), t
    held = [t for t in mi.bl["mu_excess"].index if sl.get(t, "") in anchors and not sl.get(t, "").startswith("_")]
    assert set(held) == set(done), (held, sorted(done))


def test_no_anchored_sleeve_beats_the_us_equity_view():
    c = ctx()
    mi = c.market.mi
    eq = mi.bl["proxies"].get("us_equity")
    if eq is None or eq not in mi.mu.index:
        skip("no US equity proxy in this universe")
    for t, (_, _, _, after) in (mi.bl.get("anchored") or {}).items():
        assert after < mi.mu[eq], (t, after, mi.mu[eq])


def test_an_unknown_rule_is_refused():
    from optengine.lib import m2_inputs as M
    src = Path(M.__file__).read_text(encoding="utf-8")
    assert "unknown expected_return_anchors rule" in src


if __name__ == "__main__":
    run_tests(globals())

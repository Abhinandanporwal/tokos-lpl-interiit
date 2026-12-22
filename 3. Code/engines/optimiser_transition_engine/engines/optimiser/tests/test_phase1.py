"""Phase 1 acceptance: skeleton, contracts, config + v4.3 key map, registry, CLI, empty run -> run.json.

Reads the frozen v4.3 reference (tests/reference/main/*/reference.json); never imports v4.3.
Run: python tests/test_phase1.py
"""
from __future__ import annotations

import dataclasses
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _harness import raises, run_tests, skip  # noqa: E402

from optengine import Engine, NotBuiltError, list_strategies  # noqa: E402
from optengine.config import DEFAULT_CONFIG, V43_KEY_MAP, _VIEW_FIXED, _flat_v43, from_v43, get, merged, to_v43_view  # noqa: E402
from optengine.contracts import Context, Recipe  # noqa: E402
from optengine.data_bundle import DataBundle, DataRootError  # noqa: E402
from optengine.strategies import PLANNED  # noqa: E402

DATA_ROOT = Path(__import__("os").environ.get("OPTENGINE_DATA_ROOT") or ROOT.parents[1])   #: the folder holding the *_FINAL data packages (: $OPTENGINE_DATA_ROOT first, as tests/_paths.py)
REF = sorted((ROOT.parent / "Optimization_Engine_V1.0" / "tests" / "reference" / "main").glob("*/reference.json"))   # v4.3 oracle 
GEN = ROOT / "tests" / "fixtures_final"          #: inputs on the FINAL schemas (tools/upgrade_inputs.py)


def _v43_cfg() -> dict:
    if not REF:
        skip("no v4.3 reference (../Optimization_Engine_V1.0/tests/reference, made by V1.0 tools/make_v43_reference.py)")
    return json.loads(REF[0].read_text(encoding="utf-8"))["config"]


def test_key_map_covers_every_v43_key():
    missing = sorted(k for k in _flat_v43(_v43_cfg()) if k not in V43_KEY_MAP)
    assert not missing, f"v4.3 keys without a mapping: {missing}"


def test_key_map_targets_exist():
    bad = []
    for k, tgt in V43_KEY_MAP.items():
        if tgt.startswith(("out of scope", "constant", "replaced by", "finishers.default ==")):
            continue
        for t in tgt.split(" | "):
            try:
                get(DEFAULT_CONFIG, t)
            except (KeyError, TypeError):
                bad.append(f"{k} -> {t}")
    assert not bad, bad


def test_from_v43_reproduces_the_reference_settings():
    v43 = _v43_cfg()
    cfg, notes = from_v43(v43)
    assert not [n for n in notes if "not in V43_KEY_MAP" in n], notes
    flat = _flat_v43(v43)
    # spot checks on values that drive the maths
    assert get(cfg, "strategies.a1_cvar_options.gamma_grid") == flat["gamma_grid"]
    assert get(cfg, "core.less_dispersion_factor") == flat["v4.m3_less_dispersion_factor"]
    assert get(cfg, "strategies.staged_transition.min_tax_usd") == flat["v4x.staged.min_tax_usd"]
    assert get(cfg, "finishers.default") == "relax_round"                  # the main reference: relax_round plugin on
    assert get(cfg, "intake.deposits.own_instrument") is False             # main reference: v4.3 deposit_rate off -> D9 off
    assert get(cfg, "strategies.a3_hrp.on") is True and get(cfg, "strategies.staged_half_split.on") is True
    assert [g["name"] for g in get(cfg, "strategies.a5_glide_path.glide")] == [g["name"] for g in flat["m5.glide"] if g["S"]]


def test_defaults_equal_the_reference_except_documented():
    """With every strategy on, DEFAULT_CONFIG = from_v43(main reference), except the documented differences below."""
    cfg, _ = from_v43(_v43_cfg())
    diffs = []

    def walk(a, b, p=""):
        if isinstance(a, dict) and isinstance(b, dict):
            for k in set(a) | set(b):
                walk(a.get(k), b.get(k), f"{p}.{k}" if p else k)
        elif a != b and not (isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)) and list(map(_t, a)) == list(map(_t, b))):
            diffs.append(p)

    walk(DEFAULT_CONFIG, cfg)
    # intake.critical_checks: v4.3 still lists "Persona, CI and PI refer to the same persona", but its no-PI M0 names the
    # check "Persona and CI refer..." (v4.2 optional-PI change), so in v4.3 no-PI runs that check is NOT critical (v4.3 bug,
    # CHANGES.md). optengine never has a PI and lists the name its intake really uses.
    # intake.deposits.own_instrument: the main reference has v4.3 deposit_rate off, so from_v43 turns D9 off (identical
    # before D9); optengine's default is D9 on (owner decision D9).
    # screening.target_date_rule / exposure_screen: owner G3 / G2 (16 Nov), on by default, off in from_v43 (v4.3 never had them)
    diffs = [d for d in diffs if d not in ("intake.critical_checks", "intake.deposits.own_instrument",
                                           "screening.target_date_rule", "screening.exposure_screen")]
    assert not diffs, f"defaults differ from the v4.3 'all strategies' reference: {diffs}"


def _t(x):
    return list(x) if isinstance(x, tuple) else x


def test_v43_view_round_trip():
    """to_v43_view(from_v43(v4.3 config)) gives the ported code exactly v4.3's settings for every in-scope key."""
    v43 = _v43_cfg()
    cfg, _ = from_v43(v43)
    view, ref = _flat_v43(to_v43_view(cfg)), _flat_v43(v43)
    bad = []
    for k, tgt in V43_KEY_MAP.items():
        if tgt.startswith(("out of scope", "constant", "replaced by")) and k not in _VIEW_FIXED:
            assert k not in view, f"{k} is out of scope but in the view"
            continue
        want = _VIEW_FIXED.get(k, ref.get(k))
        if k in ("v4.enforce_locked",):            # the reference turned it on; the v4.3 default is off (documented)
            want = ref.get(k)
        if json.dumps(view.get(k), default=str) != json.dumps(want, default=str):
            bad.append(f"{k}: view {view.get(k)!r} != v4.3 {want!r}")
    assert not bad, bad


def test_merged_rejects_typos():
    assert merged({"strategies.a3_hrp.on": False})["strategies"]["a3_hrp"]["on"] is False
    with raises(KeyError):
        merged({"strategies.a3_hrp.onn": False})
    assert DEFAULT_CONFIG["strategies"]["a3_hrp"]["on"] is True      # merged never mutates the defaults


def test_registry_lists_the_eleven_planned():
    names = [s["name"] for s in list_strategies()]
    assert sorted(names) == sorted(PLANNED) and len(PLANNED) == len(set(PLANNED))      #: the count grew past phase 1 (15 now; test_strategies checks it)


def test_contracts_are_frozen_and_memo_is_used_once():
    r = Recipe(mode="direct", gamma=1.0, m=0.5)
    with raises(dataclasses.FrozenInstanceError):
        r.gamma = 2.0
    calls = []
    ctx = Context(*([None] * 6), config={})
    g1 = ctx.a1_grid(lambda c: calls.append(1) or "grid")
    g2 = ctx.a1_grid(lambda c: calls.append(1) or "other")
    assert g1 == g2 == "grid" and len(calls) == 1


def test_data_root_is_checked(tmp_path):
    with raises(DataRootError):
        DataBundle(tmp_path)
    b = DataBundle(DATA_ROOT)
    assert b.digest()["n_files"] == 0
    with raises(ValueError):
        b.path("../outside.txt")


def test_engine_run_rejects_unknown_names():
    """phase 4: run is built; an unknown strategy or finisher is refused before any work."""
    with raises(KeyError):
        Engine(DATA_ROOT).run(None, "no_such_strategy")
    with raises(ValueError):
        Engine(DATA_ROOT).run(None, "a1_cvar_options", finisher="both")


def test_cli_help_and_empty_run(tmp_path):
    h = subprocess.run([sys.executable, "-m", "optengine", "--help"], cwd=ROOT, capture_output=True, text=True)
    assert h.returncode == 0 and "persona" in h.stdout
    hh = sorted(GEN.glob("GEN_43*"))
    if not hh:
        skip("no generator households")
    per, ci = next(hh[0].glob("persona_*.json")), next(hh[0].glob("current_investment_*.json"))
    r = subprocess.run([sys.executable, "-m", "optengine", str(per), str(ci), str(tmp_path / "out"),   # one quick strategy
                        "--strategies", "benchmark_equal_weight"], cwd=ROOT,
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    text = (tmp_path / "out" / "run.json").read_text(encoding="utf-8")
    m = json.loads(text)
    src = m["inputs"]["persona"]["source"]
    assert not Path(src).is_absolute() and ":" not in src and src.replace("\\", "/").split("/")[-1] == per.name, src   # relative (: the workspace folder name is not fixed)
    assert str(Path.home()) not in text and str(DATA_ROOT) not in text and "\\\\Users\\\\" not in text
    assert {s["name"] for s in m["strategies"]} == set(PLANNED)
    assert m["solvers"]["cvxpy"] and m["seeds"]["scenarios"] == DEFAULT_CONFIG["run"]["seed"]


if __name__ == "__main__":
    run_tests(globals())

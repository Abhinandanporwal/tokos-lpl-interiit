"""Outputs / tests / docs audit regression tests (step 7, PI writer, CLI, harness, docs). SYNTHETIC fixtures only; no solve.

Run: python tests/test_audit_outputs.py   (about 1-2 minutes: one prepare of the FIX_4302 fixture)
"""
from __future__ import annotations

import contextlib
import io
import re
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import pandas as pd  # noqa: E402

from _harness import run_tests  # noqa: E402
from _paths import DATA_ROOT, inputs_of  # noqa: E402
from optengine import Engine  # noqa: E402
from optengine.__main__ import main  # noqa: E402
from optengine.core.placement import holds_funds  # noqa: E402
from optengine.output import pi_writer  # noqa: E402
from optengine.steps import s7_output_validation as s7  # noqa: E402

_S: dict = {}


def eng():
    if "e" not in _S:
        _S["e"] = Engine(DATA_ROOT)
    return _S["e"]


def ctx():
    if "c" not in _S:
        _S["c"] = eng().prepare(*inputs_of("FIX_4302"))
    return _S["c"]


def _topup_target(c):
    """(account_id, ticker, bucket) of a held fund in a non-taxable, fund-capable account (by rule, not by name)."""
    for a in c.book.raw_ci["accounts"]:
        if a["tax_bucket"] == "taxable" or not holds_funds(c.config["core"]["account_types"], a["account_type"])[0]:
            continue
        for h in a["holdings"]:
            t = (h["product_ref"] or {}).get("ticker")
            if t and h["lots"] and (c.book.lots.instrument == t).any():
                return a["account_id"], t, a["tax_bucket"]
    raise AssertionError("no non-taxable account with a held ticker on the fixture (the test would be vacuous)")


def test_topup_of_a_held_security_outside_a_taxable_account_sets_the_wash_flag():
    """ASSUMPTIONS says a buy into a held security sets purchased_within_30_days; it did so in taxable accounts only."""
    c = ctx()
    aid, t, bucket = _topup_target(c)
    V = 1000.0
    cand = types.SimpleNamespace(sells={}, tax=0.0, cost=0.0, cash_for_taxes_used=V, label="topup", strategy="test")
    pl = {"feasible": True, "flags": [], "annuity_to": {}, "moved": [], "accounts": {aid: {"buys": {t: V}}}}
    doc, log = pi_writer.build(c, cand, pl, "topup")
    h = next(h for a in doc["accounts"] if a["account_id"] == aid for h in a["holdings"]
             if (h["product_ref"] or {}).get("ticker") == t)
    assert h["tax_flags"]["purchased_within_30_days"] is True
    assert log["lineage"] == [{"account_id": aid, "instrument": t, "holding_id": h["holding_id"], "dollars": V, "added_to": True}]
    pos = c.book.lots.groupby(["instrument", "account_bucket"]).value.sum()
    pos.loc[(t, bucket)] = float(pos.get((t, bucket), 0.0)) + V
    rt = s7.roundtrip(eng().bundle.child(), c, doc, pos, s7.expected_by_account(c, cand, log["lineage"]))
    assert rt["ok"], rt


def test_gross_return_uses_the_same_kappa_weights_as_the_net_return():
    mi = types.SimpleNamespace(kappa={"taxable": 1.0, "tax_deferred": 0.5}, mu=pd.Series({"A": 0.10, "B": 0.02}))
    c = types.SimpleNamespace(market=types.SimpleNamespace(mi=mi))
    pos = pd.Series({("A", "taxable"): 100.0, ("B", "tax_deferred"): 200.0})     # after-tax weights 100: 100
    assert abs(s7.gross_return(c, pos) - 0.06) < 1e-12                           # (dollar weights would give 0.0467)
    assert s7.gross_return(c, pos * 0) is None


def test_output_folder_rule(tmp_path):
    from optengine.engine import prepare_out_folder
    prepare_out_folder(tmp_path / "new")                                          # missing: fine
    d = tmp_path / "o"
    d.mkdir()
    prepare_out_folder(d)                                                         # empty: fine
    (d / "pis").mkdir()
    for f in ("run.json", "candidates.csv", "candidates_legend.csv", "assumptions_log.json", "synthetic_used.json",
              "sources_log.csv", "notes.txt", "pis/A.json", "pis/A_actions.json", "pis/keep.txt"):
        (d / f).write_text("x")
    try:
        prepare_out_folder(d)
        raise AssertionError("a non-empty folder was accepted")
    except FileExistsError as e:
        assert "--overwrite" in str(e)
    prepare_out_folder(d, overwrite=True)
    assert sorted(p.relative_to(d).as_posix() for p in d.rglob("*") if p.is_file()) == ["notes.txt", "pis/keep.txt"]
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        assert main(["a.json", "b.json", str(d)]) == 2                            # the CLI refuses it before loading anything
    assert "not empty" in err.getvalue() and "Traceback" not in err.getvalue()


def test_reproducible_run_json_has_no_timestamp(tmp_path):
    from optengine.output import manifest as mf
    e = eng()
    a, b = tmp_path / "a", tmp_path / "b"
    import json
    assert "created" in json.loads(mf.write(a, e.manifest({}, [], None)).read_text(encoding="utf-8"))
    assert "created" not in json.loads(mf.write(b, e.manifest({}, [], None, None, True)).read_text(encoding="utf-8"))


def test_sleeve_rule_for_income_character():
    for sl, (inc, fl) in {k: pi_writer.sleeve_character(k) for k in ("us_aggregate", "muni_bonds", "us_large_blend", "sector_energy",
                                                                       "us_real_estate", "intl_developed", "cash")}.items():
        shares = [inc[k] for k in pi_writer._SHARES]
        assert abs(sum(shares) - 1.0) < 1e-12 and inc["character_source"] == "assumption", sl
        assert fl["k1_reporting"] is False and fl["collectible"] is False and fl["qof"] == {"flag": False}
    assert pi_writer.sleeve_character("muni_bonds")[0]["tax_exempt_interest"] == 1.0
    assert pi_writer.sleeve_character("intl_developed")[1]["foreign_tax_paid"] is None      # unknown, not 0
    assert pi_writer.sleeve_character("us_large_blend")[1]["foreign_tax_paid"] == 0.0
    for sl in ("gold", "silver", "commodities", "bitcoin", "multi_asset", "target_date", "made_up_sleeve"):
        assert pi_writer.sleeve_character(sl) is None, sl


def test_new_fund_without_a_split_gets_a_sleeve_character_labelled_synthetic():
    c = ctx()
    aid, held, bucket = _topup_target(c)
    m = c.data.master
    b = pi_writer._Builder(c, c.book.raw_ci)
    held_in_acct = {(h["product_ref"] or {}).get("ticker") for a in c.book.raw_ci["accounts"] if a["account_id"] == aid
                    for h in a["holdings"]}
    pick = None
    for _, u in m[m.kind.isin(["fund", "etf"]) | ~m.kind.isin(["stock", "crypto"])].iterrows():
        if (u.instrument in held_in_acct or pi_writer.sleeve_character(u.sleeve) is None
                or (isinstance(u.dist_split, dict) and u.dist_split)):
            continue
        try:
            b.price(u.instrument)
            pick = u.instrument
            break
        except pi_writer.PIWriteError:
            continue
    assert pick, "no master fund without a split in an inferable sleeve (the test would be vacuous)"
    V = 1000.0
    cand = types.SimpleNamespace(sells={}, tax=0.0, cost=0.0, cash_for_taxes_used=V, label="new", strategy="test")
    pl = {"feasible": True, "flags": [], "annuity_to": {}, "moved": [], "accounts": {aid: {"buys": {pick: V}}}}
    doc, log = pi_writer.build(c, cand, pl, "new")
    h = next(h for a in doc["accounts"] if a["account_id"] == aid for h in a["holdings"] if (h["product_ref"] or {}).get("ticker") == pick)
    assert h["income"]["character_source"] == "assumption" and abs(sum(h["income"][k] for k in pi_writer._SHARES) - 1.0) < 1e-9
    assert h["tax_flags"]["qof"]["flag"] is False and h["tax_flags"]["k1_reporting"] is False
    assert any(x["field"] and x["field"].endswith("/income") and "sleeve rule" in x["why"] for x in log["synthetic"])
    i = next(i for i, a in enumerate(doc["accounts"]) if a["account_id"] == aid)
    j = next(j for j, x in enumerate(doc["accounts"][i]["holdings"]) if x["holding_id"] == h["holding_id"])
    assert f"/accounts/{i}/holdings/{j}/income" not in log["unknown"]               # inferred, so no longer "unknown"
    assert any(p["source_type"] == "synthetic" and p["field"].endswith("/income") for p in doc["provenance"])
    pos = c.book.lots.groupby(["instrument", "account_bucket"]).value.sum()
    pos.loc[(pick, bucket)] = float(pos.get((pick, bucket), 0.0)) + V
    rt = s7.roundtrip(eng().bundle.child(), c, doc, pos, s7.expected_by_account(c, cand, log["lineage"]))
    assert rt["ok"], rt


def test_actions_file_carries_the_unfloored_tax():
    c = ctx()
    cand = types.SimpleNamespace(label="x", strategy="s", kind="optimizer", parent=None, sells={}, buys={}, tax=0.0, cost=0.0,
                                 cash_for_taxes_used=0.0, solver={"tax_raw": -5.0}, recipe=types.SimpleNamespace(), flags=(),
                                 extras={})
    p = types.SimpleNamespace(candidate=cand, check_flags=(), roundtrip={},
                              placement={"accounts": {}, "flags": [], "risk": {}, "status": "ok", "reason": None,
                                         "writer": {"moved": [], "lineage": [], "notes": [], "synthetic": []}})
    a = s7._actions(p, c)
    assert a["tax"]["exact_tax"] == 0.0 and a["tax"]["tax_raw"] == -5.0


def test_legend_states_each_columns_base():
    t = s7.legend().set_index("column")
    assert "kappa" in t.loc[s7.GROSS[0], "definition"] and "gross >= net" in t.loc[s7.GROSS[0], "definition"]
    assert "floored at 0" in t.loc["transition_tax_usd_nominal", "definition"]
    be = t.loc["break_even_years_nominal_net", "definition"]
    assert "inf" in be and "0 =" in be
    assert len(t) == len(s7.COLUMNS) + 1 + len(s7.FLAT) and t.basis.str.contains("nominal").all()


def test_cli_bad_paths_give_a_message_and_write_nothing(tmp_path):
    for argv in (["nope_persona.json", "nope_ci.json", str(tmp_path / "o1")],
                 ["a.json", "b.json", str(tmp_path / "o2"), "--data-root", str(tmp_path / "no_such_root")]):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rc = main(argv)
        assert rc == 2 and err.getvalue().startswith("error: ") and "Traceback" not in err.getvalue(), err.getvalue()
    assert not (tmp_path / "o1").exists() and not (tmp_path / "o2").exists()
    assert main(["--list", "--finisher", "none"]) == 0          # LATENCY.md says `--finisher none`; it used to be refused


def test_harness_names_skips():
    from _harness import skip
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            run_tests({"test_a": lambda: None, "test_b": lambda: skip("why")})
    except SystemExit as e:
        assert e.code == 0
    s = out.getvalue()
    assert "2/2 passed" in s and "1 SKIPPED" in s, s            # the prefix run_all_gates greps stays; the skip is named


def test_gate_runs_every_test_file():
    gate = (ROOT / "tools" / "run_all_gates.py").read_text(encoding="utf-8")
    listed = set(re.findall(r'"(test_\w+)"', gate))
    on_disk = {f.stem for f in (ROOT / "tests").glob("test_*.py")}
    assert on_disk <= listed, sorted(on_disk - listed)


def test_docs_have_no_drive_path_timing_spec_or_tool_name():
    pat = re.compile(r"(?<![A-Za-z])[A-Za-z]:[\\/]|/(?:Us" + r"ers|ho" + r"me)/|(?i:fa" + r"ble|clau" + r"de|anthro" + r"pic)")
    docs = ["README.md", "LATENCY.md", "CONTEXT.md", "FLAWS.md", "docs/INTERFACES.md", "docs/HOW_TO_ADD_A_STRATEGY.md",
            "docs/ARCHITECTURE_OPTENGINE_2026-11-15.md", "docs/DATA_DEPENDENCIES.md"]
    bad = {d: pat.findall((ROOT / d).read_text(encoding="utf-8"))[:2] for d in docs}
    assert not any(bad.values()), {k: v for k, v in bad.items() if v}
    lat = (ROOT / "LATENCY.md").read_text(encoding="utf-8")
    assert not re.search(r"\d+ cores|\d+ ?GB RAM|Windows", lat), "timing tables say 'a laptop-class machine' only"


if __name__ == "__main__":
    run_tests(globals())

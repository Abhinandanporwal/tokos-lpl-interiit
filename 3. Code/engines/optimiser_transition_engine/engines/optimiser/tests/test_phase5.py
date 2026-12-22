"""Phase 5 acceptance: step 7 (PROMPT section 6: every PI passes the round trip; candidates.csv shows feasible + reason).
One default-config household (GEN_4300: deposits, outside cash for taxes, a staged plan), run_all + step 7 + the files.

Run: python tests/test_phase5.py   (about 9 minutes: one household, run_all)
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "tools"))

from _harness import raises, run_tests  # noqa: E402
from compare_steps import DATA_ROOT, inputs_of  # noqa: E402
from optengine import Engine  # noqa: E402
from optengine.output import pi_writer  # noqa: E402
from optengine.steps import s7_output_validation as s7  # noqa: E402

H = "GEN_4300"
_S = {}


def eng():
    if "e" not in _S:
        _S["e"] = Engine(DATA_ROOT)
    return _S["e"]


def ctx():
    if "c" not in _S:
        _S["c"] = eng().prepare(*inputs_of(H))
    return _S["c"]


def run():
    if "r" not in _S:
        _S["r"] = eng().validate(ctx(), eng().run_all(ctx()))
    return _S["r"]


def out():
    if "o" not in _S:
        d = Path(tempfile.mkdtemp(prefix="optengine_p5_"))
        s7.write(d, ctx(), run())
        _S["o"] = d
    return _S["o"]


def test_every_written_pi_round_trips():
    r = run()
    n_cand = 1 + sum(len(x.candidates) for x in r.results)
    assert len(r.pis) == n_cand and r.pis[0].candidate.kind == "retain"
    written = [p for p in r.pis if p.doc is not None]
    assert written, "no PI written"
    bad = {p.candidate.label: p.roundtrip for p in written if not p.roundtrip["ok"]}
    assert not bad, bad
    assert max(p.roundtrip["max_gap"] for p in written) <= 1.0
    assert all("max_gap_pot" in p.roundtrip and "max_gap_account" in p.roundtrip for p in written)
    for p in r.pis:                                  # a book that is not written has its own status and reason
        if p.doc is None:
            assert p.roundtrip["ok"] is None and p.placement["status"] != "ok" and p.placement["reason"], p.candidate.label
        else:
            assert p.placement["status"] == "ok"
    print("   round trip: %d of %d books written, max gap $%.4f per (instrument, pot), $%.4f per (instrument, account); "
          "not written: %s" % (len(written), len(r.pis), max(p.roundtrip["max_gap_pot"] for p in written),
                               max(p.roundtrip["max_gap_account"] for p in written),
                               [(p.candidate.label, p.placement["status"]) for p in r.pis if p.doc is None]))


def test_record_totals_follow_the_book():
    for p in run().pis:
        if p.doc is None:
            continue
        c, d = p.candidate, p.doc
        assert abs(d["total_value"] - float(c.positions.sum())) <= 1.0, c.label
        wr = d["wealth_reconciliation"]
        if c.kind != "retain":                       # the gap is checked against what the book paid, not self-certified
            w = p.placement["writer"]["wealth_check"]
            assert w["ok"] and abs(w["change"] - (c.cash_for_taxes_used - c.tax - c.cost)) <= 1.0
            assert any(x["field"] == "/wealth_reconciliation/tolerance" for x in d["provenance"])
        assert wr["pass"] and abs(wr["difference"] - (d["total_value"] + wr["excluded_value"] - wr["persona_investable_wealth"])) < 0.02
        assert re.fullmatch(r"[A-Za-z0-9_-]{1,40}", d["ci_id"])


def test_no_dollar_crosses_owners_or_pots():
    lots = ctx().book.lots
    owner = dict(zip(lots.account_id, lots.owner))
    for p in run().pis:
        for m in p.placement["writer"]["moved"]:
            assert owner[m["from"]] == owner[m["to"]], (p.candidate.label, m)


def test_candidates_csv_shows_feasible_and_reason():
    t = pd.read_csv(out() / "candidates.csv")
    cand = t[t.label.notna()]
    assert len(cand) == len(run().pis)
    lg = pd.read_csv(out() / "candidates_legend.csv")
    for col in lg.column:                            # Q&A 26: every metric column carries its nominal / net label
        assert col in t.columns and "nominal" in col, col
    assert lg.basis.str.contains("nominal").all() and "placement_status" in t.columns
    assert cand.feasible.isin([True, False]).all() and cand.risk_rule_note.fillna("").str.len().gt(0).all()
    for r in run().results:
        if not r.candidates:
            row = t[(t.strategy == r.strategy) & t.label.isna()]
            assert len(row) == 1 and row.status.iloc[0] == r.status and str(row["flags"].iloc[0]).strip(), r.strategy


def test_files_and_no_absolute_paths():
    o = out()
    for f in ("candidates.csv", "assumptions_log.json", "synthetic_used.json", "sources_log.csv"):
        assert (o / f).exists(), f
    for p in run().pis:
        fid = p.placement["file_id"]
        assert (o / "pis" / f"{fid}_actions.json").exists()
        assert (p.doc is not None) == (o / "pis" / f"{fid}.json").exists()
        if p.candidate.extras:
            assert (o / "pis" / f"{fid}_extras.json").exists()
    root = str(DATA_ROOT.resolve())
    for f in o.rglob("*"):
        if f.is_file():
            s = f.read_text(encoding="utf-8")
            assert root not in s and root.replace("\\", "/") not in s and not re.search(r"(?<![A-Za-z])[A-Za-z]:[\\/]|/(?:" + "Us" + "ers|ho" + "me)/", s), f.name
    assert json.loads((o / "synthetic_used.json").read_text(encoding="utf-8"))["label"] == "SYNTHETIC"


def test_writer_refuses_an_unplaceable_book():
    c = run().pis[1].candidate
    with raises(pi_writer.PIWriteError):
        pi_writer.build(ctx(), c, {"accounts": {}, "annuity_to": {}, "flags": ["placement_infeasible: test"],
                                   "feasible": False}, "x")
    try:
        pi_writer.build(ctx(), c, {"accounts": {}, "annuity_to": {"A9": "NEW_TAXABLE_primary"}, "flags": [],
                                   "feasible": True}, "x")
        raise AssertionError("no error")
    except pi_writer.PIWriteError as e:
        assert e.status == "needs_new_taxable_account"
    # a placement that leaves money out fails the wealth check instead of widening the tolerance
    p = next(x for x in run().pis if x.doc is not None and x.placement["accounts"] and x.candidate.kind != "retain")
    a0 = max(p.placement["accounts"], key=lambda a: sum(p.placement["accounts"][a]["buys"].values()))
    short = {**p.placement, "accounts": {a0: {**p.placement["accounts"][a0], "buys": {}}}}
    try:
        pi_writer.build(ctx(), p.candidate, short, "x")
        raise AssertionError("no error")
    except pi_writer.PIWriteError as e:
        assert e.status == "wealth_check_failed", e


def test_income_character_and_exposure():
    import types
    b = pi_writer._Builder(ctx(), ctx().book.raw_ci)
    u = types.SimpleNamespace(name="MUNI", kind="fund", sleeve="muni_bonds", dist_yield=0.03,
                              dist_split={"income": 0.03, "qualified": 0.0, "st_gain": 0.01, "lt_gain": 0.0})
    inc = b.income(u)
    assert inc["tax_exempt_interest"] == 0.75 and inc["ordinary_dividend"] == 0.25          # short gains stay ordinary
    u2 = types.SimpleNamespace(name="Q", kind="fund", sleeve="us_large_blend", dist_yield=0.02,
                               dist_split={"income": 0.01, "qualified": 0.012, "st_gain": 0.0, "lt_gain": 0.01})
    inc2 = b.income(u2)
    assert inc2["ordinary_dividend"] >= 0 and inc2["qualified_dividend"] == 0.5 and b.clamps
    assert pi_writer.exposure_of("target_date") == ("balanced_target_date", False)
    assert pi_writer.exposure_of("sector_energy") == ("us_large_cap", False)
    assert pi_writer.exposure_of("new_bond_sleeve", "03") == ("bonds_nominal", True)      # G2 domain fallback
    try:
        pi_writer.exposure_of("us_dollar", "02")
        raise AssertionError("no error")
    except pi_writer.PIWriteError as e:
        assert e.status == "no_exposure_class"


def test_pointer_remap():
    hmap = {"/accounts/0/holdings/1": "/accounts/0/holdings/0", "/accounts/0/holdings/0": None}
    amap = {"/accounts/0": "/accounts/0", "/accounts/1": None}
    assert pi_writer.remap("/accounts/0/holdings/1/income/x", hmap, amap) == "/accounts/0/holdings/0/income/x"
    assert pi_writer.remap("/accounts/0/holdings/0/costs", hmap, amap) is None
    assert pi_writer.remap("/accounts/1/plan_fee", hmap, amap) is None
    assert pi_writer.remap("/wealth_reconciliation", hmap, amap) == "/wealth_reconciliation"
    assert pi_writer.safe_name("A3 HRP (λ25)") == "A3_HRP_lam25"


if __name__ == "__main__":
    run_tests(globals())

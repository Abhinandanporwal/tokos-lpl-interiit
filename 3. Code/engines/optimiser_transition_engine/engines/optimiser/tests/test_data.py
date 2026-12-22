""" acceptance: the FINAL data packages (15 Nov 2026) and the owner's decisions on them.

Run: python tests/test_data.py   (about 2 minutes)
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "tools"))

from _harness import skip, raises, run_tests  # noqa: E402
from compare_steps import DATA_ROOT, inputs_of  # noqa: E402
from optengine import Engine  # noqa: E402
from optengine.lib.m0_intake import IntakeError  # noqa: E402

GEN = ROOT.parent / "generator" / "output"
_ENG = {}


def eng() -> Engine:
    if "e" not in _ENG:
        _ENG["e"] = Engine(DATA_ROOT)
    return _ENG["e"]


def _run(tool, *args):
    import os                                   #: the tools import optengine and read the same data root as the tests
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(ROOT), str(ROOT / "tools"), os.environ.get("PYTHONPATH", "")]), OPTENGINE_DATA_ROOT=str(DATA_ROOT))
    return subprocess.run([sys.executable, str(ROOT / "tools" / tool), *args], capture_output=True, text=True, cwd=ROOT, env=env)


def test_strict_new_schemas_reject_old_inputs():
    """Inputs follow the new data (owner, 15 Nov 2026): a generator  household (persona 0.6.0) is refused."""
    d = sorted(GEN.glob("GEN_4301_2026*"))
    if not d:
        skip("no generator V2.2 household next to the package (generator/output/GEN_4301_2026*)")
    per, ci = next(d[-1].glob("persona_*.json")), next(d[-1].glob("current_investment_*.json"))
    with raises(IntakeError):
        eng().prepare(per, ci)


def test_federal_sweep_only_the_approved_change():
    if not (ROOT.parent / "Optimization_Engine_V1.0").is_dir():
        skip("no Optimization_Engine_V1.0 next to the package: the sweep compares against it")
    r = _run("tax_sweep.py")
    assert r.returncode == 0, r.stdout[-1500:] + r.stderr[-800:]
    assert "2 differences, 0 unexpected" in r.stdout          # hoh senior phase-out start (F1); mfs no senior deduction (Q6, 16 Nov)


def test_state_crosscheck_only_report_only_differences_left():
    r = _run("state_rules_crosscheck.py")
    assert r.returncode == 0, r.stderr[-800:]
    d = pd.read_csv(ROOT / "tests" / "state_rules_crosscheck.csv", keep_default_na=False)
    off = d[(d.result == "DIFFERENT") & d.new_row.str.startswith("official")]
    assert set(off.state) <= {"MN", "MS", "OH"}, f"official-row differences left outside the report-only set: {sorted(set(off.state))}"


def test_state_updates_are_applied_and_idempotent():
    import shutil
    import tempfile
    rules = ROOT / "optengine" / "data" / "reference" / "state_rules"
    keep = Path(tempfile.mkdtemp()) / "state_rules"
    shutil.copytree(rules, keep)                       #: the tool writes the shipped rules; the test never leaves a change behind
    try:
        r = _run("apply_state_updates.py")
    finally:
        shutil.rmtree(rules)
        shutil.copytree(keep, rules)
    if r.returncode == 1 and "REFUSED" in r.stdout:
        skip("this data table's row ids moved (the final table): the full re-apply refuses, as it must; " + r.stdout.splitlines()[1].strip())
    assert r.returncode == 0 and "0 values changed now" in r.stdout, r.stdout[-800:]
    ar = json.loads((ROOT / "optengine" / "data" / "reference" / "state_rules" / "rules" / "AR.json").read_text(encoding="utf-8"))
    assert all(abs(b[-1][1] - 0.037) < 1e-12 for b in ar["brackets"].values())
    ok = json.loads((ROOT / "optengine" / "data" / "reference" / "state_rules" / "rules" / "OK.json").read_text(encoding="utf-8"))
    assert ok["brackets"]["hoh"] == ok["brackets"]["mfj"]       # Oklahoma: heads of household on the joint schedule


def test_state_update_guard_refuses_a_rate_above_one():
    sys.path.insert(0, str(ROOT / "tools"))
    import apply_state_updates as A
    assert A.implausible([{"state": "UT", "path": ["brackets", "single"], "value": [[0.0, 20.2]], "rows": ["X"]}])
    assert not A.implausible([{"state": "UT", "path": ["brackets", "single"], "value": [[0.0, 0.0445]], "rows": ["X"]}])
    assert A.implausible([{"state": "MA", "path": ["surtax", 0, "over", "single"], "value": -1.0, "rows": ["X"]}])


def test_qss_reads_joint_rows_and_hoh_phases_out():
    from optengine.data_bundle import PATHS, DataBundle
    from optengine.lib import m4_tax
    from optengine.lib.synthetic import load_synthetic_data
    rd = DataBundle(DATA_ROOT)
    td = m4_tax.TaxData(rd.path(PATHS["tax_tables"]), 2026, "loop", rd=rd)
    syn = load_synthetic_data(rd.path("optengine:data/synthetic_data.json"), rd)
    q = m4_tax.load_tax_params(td, "qss", "TX", syn)
    h = m4_tax.load_tax_params(td, "hoh", "TX", syn)
    assert q.niit_threshold == 250000.0 and q.loss_limit == 3000.0
    assert h.senior_phaseout_start == 75000.0
    assert [r for _, r in q.brackets] == [0.1, 0.12, 0.22, 0.24, 0.32, 0.35, 0.37]


def test_bracket_assembler_stops_on_a_broken_schedule():
    from optengine.lib import m4_tax
    from optengine.data_bundle import PATHS, DataBundle
    rd = DataBundle(DATA_ROOT)
    td = m4_tax.TaxData(rd.path(PATHS["tax_tables"]), 2026, "loop", rd=rd)
    td.fed = td.fed[~((td.fed.filing_status == "single") & (td.fed.param == "bracket_lower") & (td.fed.value == "640600.0"))]
    with raises(m4_tax.TaxDataError):
        td.schedule("FED-01", "single", "ordinary bracket")


def test_new_fields_qof_indexed_annuity_plan_fee():
    ctx = eng().prepare(*inputs_of("FIX_4309_qof_indexed"))
    lots = ctx.book.lots
    qof = lots[lots.exit_flags.str.contains("qualified opportunity fund")]
    ann = lots[lots.exit_flags.str.contains("return not modelled from data")]
    assert len(qof) and qof.locked.all()
    if not (os.environ.get("LPL_ANNUITY_SYNTH_PKG") and os.environ.get("LPL_ANNUITY_SYNTH_DATA_ROOT")):
        assert len(ann) and ann.locked.all()                      #: only without the package; with it a one-year indexed contract is unlocked (tests/test_annuities.py)
    ctx2 = eng().prepare(*inputs_of("FIX_4301_planfee"))
    fees = {r["account_id"]: ctx2.models.costs.plan_fee(r) for r in ctx2.book.accounts.to_dict("records")}
    assert fees.get("A03_PLAN_401K_TR") == 0.005 and all(v is None for k, v in fees.items() if k != "A03_PLAN_401K_TR")


def test_unmapped_annuity_type_is_refused():
    per, ci = inputs_of("GEN_4302")
    p, c = json.loads(per.read_text(encoding="utf-8")), json.loads(ci.read_text(encoding="utf-8"))
    for a in c["accounts"]:
        for h in a["holdings"]:
            if h["product_type"] == "fixed_annuity":
                h["product_type"] = "future_annuity_kind"
    with raises(IntakeError):
        eng().prepare(p, c)


def test_tax_quality_flags_are_reported():
    ctx = eng().prepare(*inputs_of("GEN_4300"))
    flags = ctx.models.tax.td.quality_flags()
    assert any(f.startswith("SS base amount (FED)") for f in flags), flags     # the one non-recommended row (E011292/6)
    used = ctx.models.tax.provenance()
    assert {"row_ids", "tier", "recommended"} <= set(used.columns)


if __name__ == "__main__":
    run_tests(globals())

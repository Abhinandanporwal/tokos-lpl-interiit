""" data upgrade check: the federal parameters for all five filing statuses and every state's default local rate,
read by  (TAX_DATA_STANDARD) and by  (TAX_DATA_FINAL current_values.csv). Each side runs in its own process
(both packages are called optengine).

python tools/tax_sweep.py            -> prints the differences; writes tests/tax_sweep.json; exit 1 on any difference
python tools/tax_sweep.py --dump <package_dir> <data_root> <out.json>   (internal: one side)
"""
from __future__ import annotations

import json
import math
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
V10 = ROOT.parent / "Optimization_Engine_V1.0"
FS = ["single", "mfj", "mfs", "hoh", "qss"]
# owner-approved differences (F1, 15 Nov 2026): v4.3 had no hoh senior phase-out start (bug); the official row is $75,000
# owner decision Q6 (16 Nov 2026, intake audit): a married-filing-separately filer gets no senior deduction (no table row; confirm against the law)
EXPECTED = {"federal hoh senior_start: V1.0 inf -> V1.1 75000.0", "federal mfs senior: V1.0 6000.0 -> V1.1 0.0"}
STATES = ["AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DC", "DE", "FL", "GA", "HI", "IA", "ID", "IL", "IN", "KS", "KY", "LA", "MA",
          "MD", "ME", "MI", "MN", "MO", "MS", "MT", "NC", "ND", "NE", "NH", "NJ", "NM", "NV", "NY", "OH", "OK", "OR", "PA", "RI",
          "SC", "SD", "TN", "TX", "UT", "VA", "VT", "WA", "WI", "WV", "WY"]


def dump(pkg: Path, data_root: Path, out: Path) -> None:
    sys.path.insert(0, str(pkg))
    from optengine.data_bundle import PATHS, DataBundle
    from optengine.lib import m4_tax
    from optengine.lib.state_tax import load_rule
    from optengine.lib.synthetic import load_synthetic_data
    rd = DataBundle(data_root)
    syn = load_synthetic_data(rd.path("optengine:data/synthetic_data.json"), rd)
    td = m4_tax.TaxData(rd.path(PATHS["tax_tables"]), 2026, "loop", rd=rd)
    res = {"federal": {}, "local": {}}
    for fs in FS:
        try:
            p = m4_tax.load_tax_params(td, fs, "TX", syn)
            res["federal"][fs] = {k: (v if not isinstance(v, float) or math.isfinite(v) else "inf") for k, v in {
                "brackets": [[u if math.isfinite(u) else "inf", r] for u, r in p.brackets], "std": p.std_deduction,
                "add65": p.add65, "ltcg_0_upper": p.ltcg_0_upper, "ltcg_15_upper": p.ltcg_15_upper,
                "ltcg_rates": list(p.ltcg_rates), "senior": p.senior_ded, "senior_rate": p.senior_phaseout_rate,
                "senior_start": p.senior_phaseout_start, "senior_last": p.senior_last_year, "loss": p.loss_limit,
                "niit_rate": p.niit_rate, "niit_threshold": p.niit_threshold, "ss_base": p.ss_base, "ss_adj": p.ss_adj_base,
                "ss_max": p.ss_max_share}.items()}
        except Exception as e:  # noqa: BLE001
            res["federal"][fs] = {"error": f"{type(e).__name__}: {e}"}
    for st in STATES:
        try:
            rule = load_rule(st, rd)
            res["local"][st] = list(m4_tax.local_rate_for(td, st, None, rule))
        except Exception as e:  # noqa: BLE001
            res["local"][st] = ["error", f"{type(e).__name__}: {e}"]
    out.write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")


def main() -> int:
    if sys.argv[1:2] == ["--dump"]:
        dump(Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4]))
        return 0
    tmp = ROOT / "tests"
    a, b = tmp / "_sweep_v10.json", tmp / "_sweep_v11.json"
    for pkg, data_root, out in ((V10, ROOT.parents[0], a), (ROOT, ROOT.parents[1], b)):
        r = subprocess.run([sys.executable, str(Path(__file__)), "--dump", str(pkg), str(data_root), str(out)],
                           capture_output=True, text=True)
        if r.returncode:
            print(r.stderr[-2000:])
            return 1
    A, B = json.loads(a.read_text()), json.loads(b.read_text())
    diffs = []
    for fs in FS:
        for k in sorted(set(A["federal"][fs]) | set(B["federal"][fs])):
            if A["federal"][fs].get(k) != B["federal"][fs].get(k):
                diffs.append(f"federal {fs} {k}: V1.0 {A['federal'][fs].get(k)} -> V1.1 {B['federal'][fs].get(k)}")
    for st in STATES:
        if A["local"][st][0] != B["local"][st][0]:
            diffs.append(f"local {st}: V1.0 {A['local'][st]} -> V1.1 {B['local'][st]}")
    (tmp / "tax_sweep.json").write_text(json.dumps({"differences": diffs, "v10": A, "v11": B}, indent=1, default=str),
                                        encoding="utf-8")
    a.unlink(), b.unlink()
    unexpected = [d for d in diffs if d not in EXPECTED]
    print("\n".join(f"{'expected' if d in EXPECTED else 'UNEXPECTED'}: {d}" for d in diffs) or "no differences")
    print(f"{len(FS)} filing statuses x federal parameters, {len(STATES)} local defaults compared: {len(diffs)} differences, "
          f"{len(unexpected)} unexpected")
    return 1 if unexpected else 0


if __name__ == "__main__":
    sys.exit(main())

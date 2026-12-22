""" (30 Nov 2026): read the result of the Param test job built by build_synth_test_package.py and say whether the synthetic annuity package REALLY reached the compute nodes.

    python pipeline/synth_test_read.py loop/param_pkg/r_<job>/out_<job> [--job-out loop/param_pkg/r_<job>/job/LPL_synthtest_cpu_<job>.out]

Criteria (all must hold):
  C1  the node check ran and passed: _synth_check.json has ok true and a package hash; synth_check_in_task.json has the same hash
  C2  the job output has no SYNTH_CHECK_FAILED and no SYNTH_NOT_SHIPPED
  C3  every syn_on run ended at the later of 100 and its horizon H (horizon block present, H between 90 and 105)
  C4  every syn_off run ended at 100 ( planning age) with no horizon block
  C5  the label SYNTHETIC_ANNUITY_LONGEVITY appears in the files of the syn_on runs and in none of the syn_off runs (annuity flags only with the package)
Exit code 0 = all hold."""
import argparse
import json
import sys
from pathlib import Path


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out_dir")
    ap.add_argument("--job-out", default=None)
    a = ap.parse_args()
    d = Path(a.out_dir)
    res = {}
    chk, task = d / "_synth_check.json", d / "synth_check_in_task.json"
    c1 = False
    if chk.exists() and task.exists():
        x, rec = load(chk), load(task)
        # the worker writes its own record to <task id>.json: the check's JSON is inside its "stdout" (rc 0 = the check passed in that task)
        try:
            y = json.loads(rec.get("stdout") or "{}") if rec.get("rc") == 0 else {}
        except ValueError:
            y = {}
        c1 = bool(x.get("ok") and y.get("ok") and x.get("package_sha256") and x.get("package_sha256") == y.get("package_sha256"))
        res["package_sha256"] = x.get("package_sha256")
        res["horizon_rule_sha256"] = x.get("horizon_rule_sha256")
    res["C1_node_check_passed"] = c1
    c2 = None
    if a.job_out and Path(a.job_out).exists():
        txt = Path(a.job_out).read_text(encoding="utf-8", errors="replace")
        c2 = ("SYNTH_CHECK_FAILED" not in txt) and ("SYNTH_NOT_SHIPPED" not in txt)
    res["C2_job_output_clean"] = c2
    runs = {}
    for f in sorted(d.glob("*_syn_*/comparison.json")):
        cid, arm = f.parent.name.rsplit("_syn_", 1)
        c = load(f)
        st = c.get("settings", {})
        hz = c.get("horizon") or {}
        label_hits = f.read_text(encoding="utf-8").count("SYNTHETIC_ANNUITY_LONGEVITY")
        runs.setdefault(cid, {})[arm] = {"last_age": st.get("last_age"), "H": hz.get("horizon"), "label_hits": label_hits}
    c3 = c4 = c5 = bool(runs)
    for cid, arms in runs.items():
        on, off = arms.get("on"), arms.get("off")
        if not on or not off:
            c3 = c4 = c5 = False
            continue
        c3 &= on["H"] is not None and 90 <= on["H"] <= 105 and on["last_age"] == max(100, on["H"])
        c4 &= off["H"] is None and off["last_age"] == 100
        c5 &= on["label_hits"] > 0 and off["label_hits"] == 0
    res.update({"C3_on_ends_at_later_of_100_and_H": c3, "C4_off_ends_at_100": c4, "C5_label_only_with_the_package": c5, "runs": runs})
    print(json.dumps(res, indent=1))
    ok = all(res[k] for k in ("C1_node_check_passed", "C3_on_ends_at_later_of_100_and_H", "C4_off_ends_at_100", "C5_label_only_with_the_package")) and res["C2_job_output_clean"] is not False
    print("RESULT:", "PASS" if ok else "FAIL")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()

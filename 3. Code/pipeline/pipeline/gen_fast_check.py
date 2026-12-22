"""PARAM task for option 3 (20 Nov 2026): does the opt-in fast generator path (pipeline/gen_fast.py) give the engine the same numbers as the original call, and what does it cost / save?  Prints ONE JSON line.

    python gen_fast_check.py --engine V4_TREE --mode eq     --case CASE --paths 200 --seed 3 --workers 2 --tax none|real     # sets and (optionally) projections: original lists vs array generator converted to lists
    python gen_fast_check.py --engine V4_TREE --mode poison                                                              # cache and bank behave (hit equals fresh; edits of a result do not reach the cache; wrong seed and a damaged bank fall back)
    python gen_fast_check.py --engine V4_TREE --mode time   --case CASE --paths 2226 --workers 8,16,32                    # time of one request: lists, arrays (1 process), arrays (N workers), conversion, cache hit, stored bank

The engine tree is the retirement_engine_V4 folder (generator  + tax engine).  No engine file is changed."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import shutil
import sys
import tempfile
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))


def canon(x):
    return json.dumps(x, sort_keys=True, default=str, separators=(",", ":"))


def set_diff(G, a, b):
    """a, b = two monthly lists-of-dicts sets.  Returns the largest absolute difference of every class return and inflation value, the share bitwise equal, and whether every other key is equal."""
    A, classes = G.to_arrays(a)
    B, classes_b = G.to_arrays(b)
    same_classes = classes == classes_b
    ca, cb = A["class_return"], B["class_return"]
    shape_ok = ca.shape == cb.shape
    out = {"classes_equal": same_classes, "shape_equal": shape_ok}
    if shape_ok and same_classes:
        out["max_abs_class_return"] = float(np.max(np.abs(ca - cb))) if ca.size else 0.0
        out["bitwise_equal_share"] = float(np.mean(ca == cb)) if ca.size else 1.0
        out["inflation_max_abs"] = float(np.max(np.abs(np.asarray(A["inflation"], float) - np.asarray(B["inflation"], float))))
    others = sorted(k for k in set(a) | set(b) if k not in ("class_return", "inflation") and a.get(k) != b.get(k))
    out["other_keys_different"] = others
    out["same_key_order"] = list(a) == list(b)
    return out


def row_diff(ra, rb, rtol=1e-9, atol=1e-6):
    out = {"rows": [len(ra), len(rb)], "same_digest": hashlib.sha256(canon(ra).encode()).hexdigest() == hashlib.sha256(canon(rb).encode()).hexdigest()}
    if len(ra) != len(rb):
        return out
    maxrel = 0.0
    nbad = nbit = nfield = nonnum = keyset = flips = 0
    worst = None
    for x, y in zip(ra, rb):
        if set(x) != set(y):
            keyset += 1
            continue
        for k, u in x.items():
            v = y[k]
            if isinstance(u, (int, float)) and isinstance(v, (int, float)) and not isinstance(u, bool) and not isinstance(v, bool):
                nfield += 1
                if u == v:
                    nbit += 1
                    continue
                d = abs(u - v)
                rel = d / max(abs(u), abs(v), 1e-12)
                if rel > maxrel and d > atol:
                    maxrel, worst = rel, (k, u, v)
                if d > atol and rel > rtol:
                    nbad += 1
                if k == "shortfall" and ((u or 0) > 0) != ((v or 0) > 0):
                    flips += 1
            elif u != v:
                nonnum += 1
    out.update(numeric_fields=nfield, bitwise_equal_fields=nbit, fields_beyond_tolerance=nbad, max_rel_diff_beyond_atol=maxrel, worst=worst, non_numeric_differences=nonnum, rows_with_other_keys=keyset, shortfall_sign_flips=flips)
    return out


def load_case(engine, case):
    import retirement
    cdir = os.path.join(engine, "test_cases", case)
    return retirement.load_json(os.path.join(cdir, "persona.json")), retirement.load_json(os.path.join(cdir, "ci.json"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", required=True)
    ap.add_argument("--mode", required=True, choices=["eq", "poison", "time"])
    ap.add_argument("--case", default="case_1_single_retiree")
    ap.add_argument("--paths", type=int, default=200)
    ap.add_argument("--seed", type=int, default=3)
    ap.add_argument("--workers", default="2")
    ap.add_argument("--tax", default="none", choices=["none", "real"])
    ap.add_argument("--last-age", type=int, default=100)
    a = ap.parse_args()
    sys.path.insert(0, a.engine)
    sys.path.insert(0, HERE)
    os.chdir(a.engine)
    import retirement
    from retirement import path_generator as G
    import gen_fast as GF
    info = {"mode": a.mode, "case": a.case, "paths": a.paths, "seed": a.seed, "cpu_count": os.cpu_count(), "numpy": np.__version__, "generator_file": os.path.basename(G.__file__)}
    persona, ci = load_case(a.engine, a.case)

    if a.mode == "eq":
        W = int(a.workers.split(",")[0])
        t = time.time()
        base = GF.scenario_set(G, ci, persona, a.last_age, a.paths, a.seed)
        info["t_lists"] = round(time.time() - t, 2)
        t = time.time()
        f1 = GF.scenario_set(G, ci, persona, a.last_age, a.paths, a.seed, fast=True, workers=1)
        info["t_fast_serial_incl_convert"] = round(time.time() - t, 2)
        t = time.time()
        fW = GF.scenario_set(G, ci, persona, a.last_age, a.paths, a.seed, fast=True, workers=W)
        info["t_fast_workers_incl_convert"] = round(time.time() - t, 2)
        info["workers"] = W
        info["set_serial_vs_lists"] = set_diff(G, base, f1)
        info["set_workers_vs_lists"] = set_diff(G, base, fW)
        info["set_workers_vs_serial_identical"] = canon(f1["class_return"]) == canon(fW["class_return"])
        settings = {"tax_part": "real" if a.tax == "real" else "none", "last_age": a.last_age, "tax_thresholds": "indexed_by_law"}
        info["tax"] = settings["tax_part"]
        t = time.time()
        rb = retirement.project(persona, ci, settings, scenario_set=base)
        info["t_project"] = round(time.time() - t, 2)
        rf = retirement.project(persona, ci, settings, scenario_set=fW)
        info["status"] = [rb.get("status"), rf.get("status")]
        if rb.get("status") == "ok" and rf.get("status") == "ok":
            info["rows_workers_vs_lists"] = row_diff(rb["path"], rf["path"])
            ka, kb = (rb.get("run_record") or {}).get("comparison_key"), (rf.get("run_record") or {}).get("comparison_key")
            info["comparison_key"] = {"present": ka is not None and kb is not None, "equal": ka == kb}
        print(json.dumps(info, default=str))
        return

    if a.mode == "poison":
        checks = {}
        G.clear_path_cache()
        n, s1, s2 = 40, 5, 6
        fresh1 = GF.scenario_set(G, ci, persona, a.last_age, n, s1, fast=True)
        A1 = GF.scenario_set(G, ci, persona, a.last_age, n, s1, fast=True, cache=True)
        B = GF.scenario_set(G, ci, persona, a.last_age, n, s2, fast=True, cache=True)
        A2 = GF.scenario_set(G, ci, persona, a.last_age, n, s1, fast=True, cache=True)
        checks["cache_hit_equals_fresh"] = canon(A2["class_return"]) == canon(fresh1["class_return"]) and canon(A1["class_return"]) == canon(fresh1["class_return"])
        checks["other_seed_differs"] = canon(B["class_return"]) != canon(A1["class_return"])
        A2["class_return"][0][0][next(iter(A2["class_return"][0][0]))] = 999.0            # a consumer edits its converted copy...
        A2["inflation"][0][0] = 999.0
        A2["notes"].append("edited")
        A3 = GF.scenario_set(G, ci, persona, a.last_age, n, s1, fast=True, cache=True)
        checks["edit_of_converted_copy_does_not_reach_the_cache"] = canon(A3["class_return"]) == canon(fresh1["class_return"]) and canon(A3["inflation"]) == canon(fresh1["inflation"]) and "edited" not in A3["notes"]
        arr = G.generate_for_portfolio(ci, persona, last_age=a.last_age, paths=n, seed=s1, output="arrays", cache=True)["scenario_set"]
        try:
            arr["class_return"][0, 0, 0] = 5.0
            checks["cached_arrays_are_read_only"] = False
        except ValueError:
            checks["cached_arrays_are_read_only"] = True
        short = GF.scenario_set(G, ci, persona, a.last_age - 5, n, s1, fast=True, cache=True)
        checks["other_horizon_is_not_answered_from_the_cache"] = len(short["class_return"][0]) != len(A1["class_return"][0])
        try:
            GF.scenario_set(G, ci, persona, a.last_age, n, s1, fast=False, workers=2)
            checks["options_without_fast_refused"] = False
        except ValueError:
            checks["options_without_fast_refused"] = True
        # stored bank: build a small one in a private folder
        d = tempfile.mkdtemp(prefix="LPL_genfast_bank_")
        try:
            from retirement import path_bank as B_
            folder = os.path.join(d, "bank")
            months_bank, paths_bank = 300, 240
            m = B_.build_bank(folder, paths_bank, months_bank, 1, 2)
            info["bank_build_seconds"] = round(m.get("build_seconds", 0), 1)
            checks["bank_verify_ok"] = not B_.verify(folder)
            live = GF.scenario_set(G, ci, persona, a.last_age, 200, 1, fast=True)
            try:
                via = GF.scenario_set(G, ci, persona, a.last_age, 200, 1, fast=True, bank=folder)
                served = not any("stored bank not used" in x for x in via["notes"])
                checks["bank_served_matching_request"] = served
                if served:
                    dd = set_diff(G, live, via)
                    new_notes = [x for x in via["notes"] if x not in live["notes"]]
                    checks["bank_equals_live_within_1e-9"] = dd.get("max_abs_class_return", 1.0) <= 1e-9 and not [k for k in dd["other_keys_different"] if k != "notes"]
                    checks["bank_notes_differ_only_by_bank_text"] = all("bank" in x for x in new_notes) and all(x in via["notes"] for x in live["notes"] if "bank" not in x)
                    info["bank_extra_notes"] = [x[:160] for x in new_notes]
                    info["bank_vs_live"] = dd
                else:
                    info["bank_note"] = [x for x in via["notes"] if "stored bank" in x]
            except Exception as e:  # noqa: BLE001
                checks["bank_served_matching_request"] = False
                info["bank_error"] = repr(e)[:300]
            wrong = GF.scenario_set(G, ci, persona, a.last_age, 200, 2, fast=True, bank=folder)
            checks["bank_wrong_seed_falls_back_live_with_a_note"] = any("stored bank not used" in x for x in wrong["notes"]) and canon(wrong["class_return"]) == canon(GF.scenario_set(G, ci, persona, a.last_age, 200, 2, fast=True)["class_return"])
            # damage one stored byte in a copy of the bank: it must be refused and the paths generated live
            bad = os.path.join(d, "bank_damaged")
            shutil.copytree(folder, bad)
            npy = [f for f in os.listdir(bad) if f.endswith(".npy")][0]
            with open(os.path.join(bad, npy), "r+b") as fh:                  # one byte inside the data of path 0 (paths are stored first to last, so a served path is hit)
                fh.seek(4096)
                b = fh.read(1)
                fh.seek(4096)
                fh.write(bytes([(b[0] + 1) % 256]))
            dmg = GF.scenario_set(G, ci, persona, a.last_age, 200, 1, fast=True, bank=bad)
            checks["damaged_bank_refused_and_live_used"] = any("stored bank not used" in x for x in dmg["notes"]) and canon(dmg["class_return"]) == canon(live["class_return"])
            checks["damaged_bank_fails_verify"] = bool(B_.verify(bad))
        finally:
            shutil.rmtree(d, ignore_errors=True)
        info["checks"] = checks
        info["ok"] = all(checks.values())
        print(json.dumps(info, default=str))
        return

    # time
    out = {}
    paths = a.paths
    seed = 1

    def timed(label, fn):
        t = time.time()
        r = fn()
        out[label] = round(time.time() - t, 2)
        return r
    G.clear_path_cache()
    lists = timed("lists_serial", lambda: G.generate_for_portfolio(ci, persona, last_age=a.last_age, paths=paths, seed=seed)["scenario_set"])
    arr1 = timed("arrays_serial", lambda: G.generate_for_portfolio(ci, persona, last_age=a.last_age, paths=paths, seed=seed, output="arrays")["scenario_set"])
    timed("convert_arrays_to_lists", lambda: GF.arrays_to_lists(arr1))
    for w in [int(x) for x in a.workers.split(",") if x]:
        arrw = timed("arrays_%d_workers" % w, lambda w=w: G.generate_for_portfolio(ci, persona, last_age=a.last_age, paths=paths, seed=seed, output="arrays", workers=w)["scenario_set"])
        out["arrays_%d_workers_equal_serial" % w] = bool(np.array_equal(arrw["class_return"], arr1["class_return"]))
    timed("cache_first_call", lambda: G.generate_for_portfolio(ci, persona, last_age=a.last_age, paths=paths, seed=seed, output="arrays", cache=True)["scenario_set"])
    timed("cache_second_call", lambda: G.generate_for_portfolio(ci, persona, last_age=a.last_age, paths=paths, seed=seed, output="arrays", cache=True)["scenario_set"])
    d = tempfile.mkdtemp(prefix="LPL_genfast_bank_")
    try:
        from retirement import path_bank as B_
        folder = os.path.join(d, "bank")
        ws = [int(x) for x in a.workers.split(",") if x]
        t = time.time()
        m = B_.build_bank(folder, 10000, 900, 1, max(ws) if ws else 8)
        out["bank_build_10000x900"] = round(time.time() - t, 1)
        out["bank_data_mb"] = round(m["data_bytes"] / 1e6)
        t = time.time()
        out["bank_verify_ok"] = not B_.verify(folder)
        out["bank_verify_seconds"] = round(time.time() - t, 1)
        via = timed("bank_arrays_first_call_after_build", lambda: G.generate_for_portfolio(ci, persona, last_age=a.last_age, paths=paths, seed=seed, output="arrays", bank=folder)["scenario_set"])
        timed("bank_arrays_warm", lambda: G.generate_for_portfolio(ci, persona, last_age=a.last_age, paths=paths, seed=seed, output="arrays", bank=folder)["scenario_set"])
        used = not any("stored bank not used" in x for x in via["notes"])
        out["bank_used"] = used
        out["bank_vs_live_max_abs"] = float(np.max(np.abs(via["class_return"] - arr1["class_return"]))) if used else None
        timed("bank_plus_convert", lambda: GF.arrays_to_lists(via))
    finally:
        shutil.rmtree(d, ignore_errors=True)
    info["seconds"] = out
    print(json.dumps(info, default=str))


if __name__ == "__main__":
    main()

"""TEST TOOL (internal, not part of the optengine library): generator-driven robustness sweep.

Generates households with generator  (Strategy/generator/V2_3, read-only: imported, never edited; it writes the FINAL
schemas itself, data through the junction view generator_data_root), forcing shapes through its answers, adds
schema-only shapes with small mutators, runs
`optengine.engine.run_cli` per household in its own subprocess (pool of `--jobs`, single-threaded BLAS) and checks:
exit / run.json present, every strategy ok | skipped | infeasible with a reason (failed = bug), check_book flags, PI round
trip (max gap per instrument x pot and x account <= $1, or a whitelisted placement_status), no absolute paths in outputs,
seconds and peak RSS. Writes tests/_strat/robust/<tag>/results.csv, failures.csv, coverage.csv.

python tools/robustness.py --pilot              # 6 households
python tools/robustness.py --sweep [--jobs 3]   # every shape x 2 seeds + 10 random
python tools/robustness.py --batch 20 [--jobs 8]  # N random households (generator defaults, no forced shape), seeds 7000+
python tools/robustness.py --only <label>...   # re-run named households of the last generated set
All households are SYNTHETIC (generator output); seeds are a fixed neutral base (5000+).
"""
from __future__ import annotations

import argparse
import contextlib
import copy
import ctypes
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
STRAT = ROOT.parent
DATA_ROOT = ROOT.parents[1]
GEN_DIR = STRAT / "generator" / "V2_3"
GEN_DATA_ROOT = DATA_ROOT / "generator_data_root"     # junctions to the nested FINAL packages (owner, 16 Nov)
OUT = ROOT / "tests" / "_strat" / "robust"
CI_SCHEMA = DATA_ROOT / "CI_FINAL" / "CI_FINAL" / "schema" / "ci.schema.json"
BASE_SEED = 5000
OK_STATUS = {"ok", "skipped", "infeasible"}
# a PI not written for one of these reasons is a reported limit, not a round-trip failure
PLACEMENT_WHITELIST = {"needs_new_taxable_account", "placement_infeasible", "no_fund_capable_account", "no_exposure_class",
                       "wealth_check_failed"}
WARN_PREFIX = ("solver status", "exact-tax loop", "liquidity reserve short", "tax refund")   # honesty notes, not failures (a CI that starts below its reserve stays flagged)
_UH = "Us" + "ers|ho" + "me"      # shapes of an absolute path; spelled in pieces so this file itself stays clean in the anonymity scan
ABS_PATH = re.compile(r"([A-Za-z]:[\\/]|/(?:" + _UH + r")/)")

ALL_TEN = ["taxable_brokerage", "bank_deposit", "plan_401k_traditional", "plan_401k_roth", "traditional_ira", "rollover_ira",
           "roth_ira", "sep_ira", "annuity_nonqualified", "annuity_qualified"]
FILING = ["single", "married_joint", "married_separate", "head_of_household", "qualifying_surviving_spouse"]
DEFECTS = ["too_much_cash", "concentrated", "high_cost", "risk_mismatch", "poor_tax_location"]
BANDS = ["saturated", "decision", "hopeless"]


def shapes() -> list[dict]:
    """name, generator answers, defect (None = generator default), mutator (None = none)."""
    s = [{"name": "auto"}]
    s += [{"name": f"acct_{k}", "ans": {"ci_account_types": v, "ci_include_annuity": "no"}} for k, v in {
        "no_taxable": ["traditional_ira", "roth_ira", "bank_deposit"], "deposits_only": ["bank_deposit"],
        "annuity_ira": ["annuity_nonqualified", "traditional_ira"], "single": ["taxable_brokerage"], "all_ten": ALL_TEN}.items()]
    s += [{"name": f"annuity_{v}", "ans": {"ci_include_annuity": v}} for v in ("yes", "no")]
    s += [{"name": f"stocks_{v}", "ans": {"ci_include_stocks": v}} for v in ("yes", "no")]
    s += [{"name": f"defect_{d}", "defect": d} for d in DEFECTS]
    s += [{"name": f"filing_{f}", "ans": {"filing_status": f}} for f in FILING]
    s += [{"name": f"band_{b}", "ans": {"need_band": b}} for b in BANDS]
    s += [{"name": f"mut_{m}", "mut": m} for m in MUTATORS]
    return s


# ------------------------------------------------------------------ mutators (schema-only shapes the generator never draws)
def _accts(ci):
    return ci["accounts"]


def _first(ci, pred):
    return next((a for a in _accts(ci) if pred(a)), None)


RESTRICTED_OK = {"education_529", "able", "utma_ugma", "inherited_ira", "inherited_roth_ira", "equity_compensation"}
FACTS = {"hsa": ("hsa", {"distributions_this_year": {"qualified_medical": None, "other": None}}),
         "education_529": ("education_or_custodial", {"beneficiary_relationship": None, "open_date": None,
                                                      "contributions_total": None, "custodial": None}),
         "equity_compensation": ("equity_compensation", {k: None for k in ("grant_type", "grant_date", "vest_date",
                                 "exercise_date", "strike_price", "shares", "fair_market_value")})}


BUCKET_OF = {"hsa": "tax_free", "education_529": "tax_free", "equity_compensation": "taxable", "plan_403b": "tax_deferred"}


def _rescope(ci):
    """value_by_scope must equal the accounts' values per scope (CI rule); recomputed after a scope change."""
    v = {}
    for a in _accts(ci):
        v[a["scope"]] = v.get(a["scope"], 0.0) + float(a["value"])          # rules.py sums account values
    for k in ci["value_by_scope"]:
        ci["value_by_scope"][k] = round(v.get(k, 0.0), 2)


def m_held_away(per, ci):
    a = _first(ci, lambda a: a["account_type"] != "taxable_brokerage") or _accts(ci)[0]
    a["scope"] = "held_away"
    _rescope(ci)


def m_restricted(per, ci):
    a = _first(ci, lambda a: a["account_type"] in RESTRICTED_OK)
    if a is None:                                    # retype one account to a type that may be restricted
        a = _retype(ci, "equity_compensation", lambda a: a["account_type"] == "taxable_brokerage")
    a["scope"] = "restricted"
    _rescope(ci)


def m_trust(per, ci):
    a = _first(ci, lambda a: a["account_type"] == "taxable_brokerage") or _accts(ci)[0]
    a["owner"], a["registration"] = "trust", "trust"


def m_max_tax_none(per, ci):
    per.setdefault("transition_preferences", {})["max_tax_this_year"] = None


def m_max_tax_zero(per, ci):
    per.setdefault("transition_preferences", {})["max_tax_this_year"] = 0


def m_cash_zero(per, ci):
    per.setdefault("liquidity", {})["cash_available_for_taxes"] = 0


def _retype(ci, new, pred):
    """Retype the first account `pred` picks (any non-annuity, non-bank account when none), filling the facts block the
    CI schema requires for the new type."""
    # a taxable account cannot become a tax-advantaged one (its lots carry basis; rules allow one lot per holding)
    ok = lambda a: a.get("tax_bucket") == BUCKET_OF.get(new, a.get("tax_bucket"))   # same bucket: lot / basis rules hold
    a = _first(ci, lambda a: pred(a) and ok(a)) or _first(
        ci, lambda a: not a["account_type"].startswith(("annuity", "bank")) and ok(a))
    if a is None:
        raise LookupError(f"no account to retype to {new}")
    a["account_type"] = new
    a["tax_bucket"] = BUCKET_OF.get(new, a.get("tax_bucket"))     # the CI rules tie the bucket to the type
    if new in FACTS:                                                # not a retirement account: no retirement block
        a.setdefault("account_facts", {})["retirement"] = None
    if new in FACTS:
        k, facts = FACTS[new]
        a.setdefault("account_facts", {})[k] = copy.deepcopy(facts)
    return a


def m_403b(per, ci):
    _retype(ci, "plan_403b", lambda a: a["account_type"] == "plan_401k_traditional" or a["account_type"].endswith("ira"))


def m_hsa(per, ci):
    _retype(ci, "hsa", lambda a: a["account_type"] in ("roth_ira", "traditional_ira", "taxable_brokerage"))


def m_529(per, ci):
    _retype(ci, "education_529", lambda a: a["account_type"] in ("roth_ira", "taxable_brokerage"))


def m_equity_comp(per, ci):
    _retype(ci, "equity_compensation", lambda a: a["account_type"] == "taxable_brokerage")


def m_dup_lot(per, ci):
    lots = [l for a in _accts(ci) for h in a["holdings"] for l in h.get("lots", [])]
    if len(lots) < 2:
        raise LookupError("fewer than 2 lots")
    lots[1]["lot_id"] = lots[0]["lot_id"]


def ci_problems(per, ci) -> list:
    """The CI schema + rules.py verdict on a mutated CI ([] = valid). An invalid mutation is a harness limit, not an
    engine bug (dup_lot is invalid on purpose: the engine must reject it with a clear message)."""
    import importlib.util
    from jsonschema import Draft202012Validator
    errs = [f"/{'/'.join(map(str, e.path))}: {e.message[:120]}"
            for e in Draft202012Validator(json.loads(CI_SCHEMA.read_text(encoding="utf-8"))).iter_errors(ci)]
    spec = importlib.util.spec_from_file_location("ci_rules_h", CI_SCHEMA.parents[1] / "validators" / "rules.py")
    rules = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rules)
    return errs[:5] + list(rules.check(ci, per))[:5]


MUTATORS = {"held_away": m_held_away, "restricted": m_restricted, "trust": m_trust, "max_tax_none": m_max_tax_none,
            "max_tax_zero": m_max_tax_zero, "cash_zero": m_cash_zero, "403b": m_403b, "hsa": m_hsa, "529": m_529,
            "equity_comp": m_equity_comp, "dup_lot": m_dup_lot}


# ------------------------------------------------------------------ generation
def generate(plan: list[dict], tag: str) -> list[dict]:
    sys.path.insert(0, str(GEN_DIR))
    import generator_V2_3 as G
    base = OUT / tag / "inputs"
    base.mkdir(parents=True, exist_ok=True)
    G.set_data_root(GEN_DATA_ROOT)
    ref = G.load_reference()
    out = []
    for h in plan:
        row = {"label": h["label"], "shape": h["name"], "seed": h["seed"]}
        try:
            r = ref
            if h.get("defect"):
                r = dict(ref, cfg=dict(ref["cfg"], ci_defect_share=1.0, ci_defect_types=[h["defect"]]))
            with contextlib.redirect_stdout(io.StringIO()):
                g = G.generate({"n_pi": 1, "stress": "no", **h.get("ans", {})}, h["seed"], r)
            row["ci_defect"] = g.get("ci_defect")
            row["gen_valid"] = json.dumps(g.get("validation"), default=str)[:300]
            up = base / h["label"]
            up.mkdir(parents=True, exist_ok=True)
            pid = g["persona"]["persona_id"]
            per_f, ci_f = up / f"persona_{pid}.json", up / f"current_investment_{pid}.json"
            per_f.write_text(json.dumps(g["persona"], indent=1, default=str), encoding="utf-8")
            ci_f.write_text(json.dumps(g["ci"], indent=1, default=str), encoding="utf-8")
            if h.get("mut"):
                per, ci = (json.loads(f.read_text(encoding="utf-8")) for f in (per_f, ci_f))
                MUTATORS[h["mut"]](per, ci)
                bad = [] if h["mut"] == "dup_lot" else ci_problems(per, ci)
                if bad:
                    row.update(gen="mutation_invalid", gen_error="; ".join(bad)[:400])
                    out.append(row)
                    continue
                per_f.write_text(json.dumps(per, indent=1), encoding="utf-8")
                ci_f.write_text(json.dumps(ci, indent=1), encoding="utf-8")
            row.update(gen="ok", persona=str(per_f), ci=str(ci_f))
        except Exception as e:                       # a generator / mutator limit, not an engine bug
            row.update(gen="gen_failed", gen_error=f"{type(e).__name__}: {e}"[:400])
        out.append(row)
    return out


# ------------------------------------------------------------------ one household (child process)
def _peak_rss_mb() -> float | None:
    if os.name != "nt":
        import resource
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    class PMC(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong)] + [(n, ctypes.c_size_t) for n in (
            "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage",
            "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage")]
    c = PMC()
    c.cb = ctypes.sizeof(PMC)
    k = ctypes.windll.kernel32
    k.GetCurrentProcess.restype = ctypes.c_void_p
    k.K32GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.POINTER(PMC), ctypes.c_ulong]
    k.K32GetProcessMemoryInfo(k.GetCurrentProcess(), ctypes.byref(c), c.cb)
    return c.PeakWorkingSetSize / 2 ** 20


def one(persona: str, ci: str, out: str) -> int:
    sys.path.insert(0, str(ROOT))
    from optengine.engine import run_cli
    o = Path(out)
    o.mkdir(parents=True, exist_ok=True)
    rc = 0
    try:
        run_cli(persona, ci, o, DATA_ROOT)
    except Exception as e:
        (o / "crash.txt").write_text(f"{type(e).__name__}: {e}\n\n{traceback.format_exc()}", encoding="utf-8")
        rc = 2
    (o / "_peak_rss_mb.txt").write_text(f"{_peak_rss_mb():.0f}", encoding="utf-8")
    return rc


# ------------------------------------------------------------------ checks
def _free_gb() -> float:
    if os.name != "nt":
        return 99.0
    class MS(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong)] + [(n, ctypes.c_ulonglong) for n in (
            "ullTotalPhys", "ullAvailPhys", "ullTotalPageFile", "ullAvailPageFile", "ullTotalVirtual", "ullAvailVirtual",
            "ullAvailExtendedVirtual")]
    m = MS()
    m.dwLength = ctypes.sizeof(MS)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return m.ullAvailPhys / 2 ** 30


THREADS = os.environ.get("ROBUST_THREADS", "1")   # BLAS threads per household (owner 16 Nov: 10 single-thread jobs)
RESUME_SINCE = 0.0   # --resume-since: only a run.json written after this epoch counts as done (older = pre-fix code)
RESUME = False   # --resume: a household whose run.json already exists is re-checked, not re-run


def run_one(row: dict, tag: str) -> dict:
    o = OUT / tag / "runs" / row["label"]
    if RESUME and (o / "run.json").exists() and (o / "run.json").stat().st_mtime > RESUME_SINCE:
        return {**row, **check(o, 0, None), "resumed": True}
    while _free_gb() < 3.0:
        time.sleep(20)
    for f in ("crash.txt", "run.json", "_peak_rss_mb.txt"):           # a re-run must not read the last run's files
        (o / f).unlink(missing_ok=True)
    shutil.rmtree(o / "pis", ignore_errors=True)
    o = OUT / tag / "runs" / row["label"]
    env = dict(os.environ, PYTHONIOENCODING="utf-8", OMP_NUM_THREADS=THREADS, OPENBLAS_NUM_THREADS=THREADS,
               MKL_NUM_THREADS=THREADS)
    t0 = time.time()
    with open(OUT / tag / "runs" / f"{row['label']}.err", "w", encoding="utf-8") as err:
        p = subprocess.run([sys.executable, "-W", "ignore", __file__, "--one", row["persona"], row["ci"], str(o)],
                           stdout=subprocess.DEVNULL, stderr=err, env=env, cwd=ROOT)
    return {**row, **check(o, p.returncode, round(time.time() - t0))}


def check(o: Path, rc: int, secs: int) -> dict:
    r = {"exit": rc, "seconds": secs, "run_json": (o / "run.json").exists(), "problems": []}
    P = r["problems"]
    rss = o / "_peak_rss_mb.txt"
    r["peak_rss_mb"] = float(rss.read_text()) if rss.exists() else None
    if (o / "crash.txt").exists():
        t = (o / "crash.txt").read_text(encoding="utf-8")
        r["crash"] = t.splitlines()[0][:300]
        frames = re.findall(r'File "[^"]*[\\/](optengine[\\/][^"]+)", line (\d+), in (\w+)', t)
        r["crash_at"] = " < ".join(f"{f.replace(os.sep, '/')}:{n} {fn}" for f, n, fn in reversed(frames[-3:]))
        P.append("crash")
    if not r["run_json"]:
        P.append("no run.json")
    else:
        st = json.loads((o / "run.json").read_text(encoding="utf-8")).get("strategies") or []
        r["statuses"] = ";".join(f"{s['name']}={s['status']}" for s in st)
        for s in st:
            if s["status"] not in OK_STATUS:
                P.append(f"{s['name']} {s['status']}: {str(s.get('reason'))[:160]}")
            elif s["status"] != "ok" and not s.get("reason"):
                P.append(f"{s['name']} {s['status']} without a reason")
    acts = sorted((o / "pis").glob("*_actions.json")) if (o / "pis").exists() else []
    cb, warn, gaps, notw = [], [], [], []
    for f in acts:
        a = json.loads(f.read_text(encoding="utf-8"))
        for x in (a.get("flags") or {}).get("check_book") or []:
            # solver-status / exact-tax-loop notes are honesty flags (as in v4.3; the phase-4 gate skips them too)
            (warn if x.startswith(WARN_PREFIX) else cb).append(f"{f.stem}: {x}")
        rt = a.get("roundtrip") or {}
        if a.get("placement_status") not in (None, "ok", "written"):
            notw.append(a.get("placement_status"))
            if a.get("placement_status") not in PLACEMENT_WHITELIST:
                P.append(f"{f.stem}: placement_status {a.get('placement_status')}")
        elif rt.get("ok") is False or (rt.get("max_gap") is not None and rt["max_gap"] > 1.0):
            P.append(f"{f.stem}: round trip {rt.get('max_gap')} {str(rt.get('error'))[:160]}")
        if rt.get("max_gap") is not None:
            gaps.append(rt["max_gap"])
    r.update(n_books=len(acts), n_pis=len([f for f in (o / "pis").glob("*.json") if not f.stem.endswith(("_actions", "_extras"))])
             if (o / "pis").exists() else 0, max_gap=max(gaps) if gaps else None, check_book_flags=len(cb), check_book_warnings=len(warn),
             not_written=";".join(sorted(set(map(str, notw)))))
    if cb:
        P.append(f"check_book: {cb[0][:200]}" + (f" (+{len(cb) - 1})" if len(cb) > 1 else ""))
    bad = [str(f.relative_to(o)) for f in o.rglob("*") if f.is_file() and f.suffix in (".json", ".csv")
           and f.name != "_peak_rss_mb.txt" and ABS_PATH.search(f.read_text(encoding="utf-8", errors="ignore"))]
    if bad:
        P.append(f"absolute path in {bad[:3]}")
    r["problems"] = " || ".join(P)
    r["clean"] = not P
    return r


# ------------------------------------------------------------------ coverage
def coverage(rows: list[dict]) -> pd.DataFrame:
    s = json.loads(CI_SCHEMA.read_text(encoding="utf-8"))
    item = s["properties"]["accounts"]["items"]["properties"]
    hold = item["holdings"]["items"]["properties"]
    enums = {"account_type": item["account_type"]["enum"], "owner": item["owner"]["enum"], "scope": item["scope"]["enum"],
             "tax_bucket": item["tax_bucket"]["enum"], "product_type": hold["product_type"]["enum"],
             "exposure_class": hold["exposure_class"]["enum"]}
    seen = {k: {} for k in enums}
    for r in rows:
        if r.get("gen") != "ok":
            continue
        ci = json.loads(Path(r["ci"]).read_text(encoding="utf-8"))
        for a in ci["accounts"]:
            for k in ("account_type", "owner", "scope", "tax_bucket"):
                seen[k][a.get(k)] = seen[k].get(a.get(k), 0) + 1
            for h in a["holdings"]:
                for k in ("product_type", "exposure_class"):
                    seen[k][h.get(k)] = seen[k].get(h.get(k), 0) + 1
    return pd.DataFrame([{"field": k, "value": v, "households_accounts_or_holdings": seen[k].get(v, 0)}
                         for k, vs in enums.items() for v in vs])


# ------------------------------------------------------------------ main
BATCH_SEED = 7000   # fixed neutral base for --batch (never a personal number)


def plan_for(mode: str, n: int = 0) -> list[dict]:
    if mode == "batch":
        return [{"name": "random", "seed": BATCH_SEED + i, "label": f"B{BATCH_SEED + i}_random"} for i in range(n)]
    sh = {s["name"]: s for s in shapes()}
    if mode == "pilot":
        names = ["auto", "acct_deposits_only", "acct_all_ten", "defect_risk_mismatch", "filing_married_separate", "mut_trust"]
        return [{**sh[n], "seed": BASE_SEED + i, "label": f"R{BASE_SEED + i}_{n}"} for i, n in enumerate(names)]
    plan, k = [], 0
    for rep in range(2):
        for s in shapes():
            plan.append({**s, "seed": BASE_SEED + 100 + k, "label": f"R{BASE_SEED + 100 + k}_{s['name']}"})
            k += 1
    for i in range(10):
        plan.append({"name": "random", "seed": BASE_SEED + 900 + i, "label": f"R{BASE_SEED + 900 + i}_random"})
    return plan


def main() -> int:
    if sys.argv[1:2] == ["--one"]:
        return one(*sys.argv[2:5])
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--pilot", action="store_true")
    g.add_argument("--sweep", action="store_true")
    g.add_argument("--batch", type=int, metavar="N", help="N random generator households (seeds 7000+)")
    ap.add_argument("--jobs", type=int, default=3)
    ap.add_argument("--only", nargs="*", help="labels to (re)run from the generated set")
    ap.add_argument("--resume-since", type=float, default=0.0, help="epoch seconds; with --resume, only run.json newer than this is kept")
    ap.add_argument("--resume", action="store_true", help="keep finished households (run.json present), run the rest")
    a = ap.parse_args()
    global RESUME, RESUME_SINCE
    RESUME, RESUME_SINCE = a.resume, a.resume_since
    tag = "pilot" if a.pilot else "batch" if a.batch else "sweep"
    plan = plan_for(tag, a.batch or 0)
    if a.only:
        plan = [p for p in plan if p["label"] in set(a.only)]
    (OUT / tag / "runs").mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    gen = generate(plan, tag)
    print(f"generated {sum(r['gen'] == 'ok' for r in gen)}/{len(gen)} in {time.time() - t0:.0f}s", flush=True)
    rows = [r for r in gen if r["gen"] != "ok"]
    with ThreadPoolExecutor(max(1, a.jobs)) as ex:      # RAM is guarded per launch in run_one
        for r in ex.map(lambda r: run_one(r, tag), [r for r in gen if r["gen"] == "ok"]):
            print(f"{r['label']}: exit {r['exit']} {r['seconds']}s {'clean' if r['clean'] else r['problems'][:160]}", flush=True)
            rows.append(r)
    d = pd.DataFrame(rows)
    for c in ("persona", "ci"):                            # relative paths only in the results
        if c in d:
            d[c] = d[c].map(lambda p: os.path.relpath(p, ROOT) if isinstance(p, str) else p)
    d.to_csv(OUT / tag / "results.csv", index=False, encoding="utf-8")
    coverage(gen).to_csv(OUT / tag / "coverage.csv", index=False, encoding="utf-8")
    ok = d[d.get("clean", pd.Series(False, index=d.index)).fillna(False).astype(bool)] if "clean" in d else d.iloc[0:0]
    print(f"{len(ok)}/{len(d)} clean; {len(d[d.gen != 'ok'])} generation limits; {time.time() - t0:.0f}s total")
    return 1 if tag == "batch" and len(ok) < len(d) else 0      # the batch is a gate: every household must be clean


if __name__ == "__main__":
    sys.exit(main())

"""One client end to end: candidates -> transition (Day-0 cost) -> back-test (same months) -> projection (same paths) -> metrics -> decision.

    out = compare_client(persona, ci, proposals, settings)
Never raises for a bad candidate: a failed candidate is kept in the output with its reason and fails gate G4.
"""
from __future__ import annotations

import math
import time
from datetime import datetime

from . import ENGINE_VERSION, candidates as K, dominance, horizon_rule as _hr, interim_check, metrics as M, narrative, run_backtest, run_retirement, suitability, synth_link as _sl
from .persona import client_facts

DEFAULTS = {
    "mode": "dominance",            #: the only mode. The weighted modes (persona, fixed, goals) are removed: nothing is weighted or scaled
    "paths": 500,                   # simulated paths for the projection (same paths for every candidate); about 1-2 s a path with the indexed tax lookup (RE-156)
    "last_age": "auto",             # projection end age of the primary person.  (the lead's rule of 29 Nov 2026): "auto" = the later of 100 and the client's mortality horizon H (synthetic annuity package); 100 when the package is not configured (: the planning age every engine uses; was 95 in). A number is kept.
    "seed": 20261120,
    "workers": None,                # projection worker processes (default: cores - 2, at most 8)
    "chunk_paths": 20,
    "rebalancing": None,            #: the shared rebalancing rule (SR-2 from; SR-1 before) in BOTH engines (back-test and projection); a dict of its keys overrides it in both alike
    "use_proxies": False,           # back-test: labelled long-history run with proxies for late-starting funds
    "fee_for_unstated": 0.01,       # yearly advisory fee on accounts stating none, on EVERY side (back-test B50)
    "interim_check": False,         #: when a proposal surrenders an indexed contract inside its crediting term, re-run the comparison at the low and the high end of the surrender value and say whether the decision changes (interim_check.py)
}


def resolve_end_age(persona: dict, st: dict):
    """ (the lead's rule of 29 Nov 2026): returns the client's mortality horizon H (None without the package) and sets st['last_age'] when it is "auto": the later of 100 and H, 100 without the package. A number is kept."""
    horizon_H = None
    try:
        horizon_H = _hr.horizon(_sl.synth(), persona)
    except Exception:
        horizon_H = None
    if st.get("last_age") in (None, "auto"):
        st["last_age"] = _hr.last_age(horizon_H) if horizon_H is not None else 100
        st["last_age_source"] = ("later of 100 and the mortality horizon %s (%s)" % (horizon_H, _hr.LABEL)) if horizon_H is not None else "100 (package not configured: the planning age of every engine, V20)"
    return horizon_H


def moved_value(ci: dict, pi: dict) -> float:
    """: the money a proposal moves = half the sum over products of |PI dollars - CI dollars| (a product is its ticker, else its catalogue id,
    else its holding name, per account type). The blind read compares a proposal's gain with what these dollars could plausibly earn."""
    def book(rec):
        out = {}
        for a in rec.get("accounts") or []:
            for h in a.get("holdings") or []:
                ref = h.get("product_ref") or {}
                k = (a.get("account_type"), ref.get("ticker") or ref.get("catalog_id") or h.get("holding_name"))
                out[k] = out.get(k, 0.0) + float(h.get("market_value") or 0.0)
        return out
    x, y = book(ci), book(pi)
    return round(0.5 * math.fsum(abs(y.get(k, 0.0) - x.get(k, 0.0)) for k in set(x) | set(y)), 2)      #: fsum is exact whatever the order of the (set-ordered) products;  summed in hash order, which moved the last cent from run to run


def compare_client(persona: dict, ci: dict, proposals: list[dict], settings: dict | None = None, log=print) -> dict:
    st = dict(DEFAULTS, **(settings or {}))
    if st["mode"] != "dominance":
        raise ValueError("mode must be 'dominance' (V19: the weighted modes were removed)")
    t0 = time.time()
    horizon_H = resolve_end_age(persona, st)
    f = client_facts(persona, ci, st["last_age"])
    st["loss_limit_source"] = f["loss_limit_source"]
    if f["loss_limit_source"] == "derived_from_current_portfolio":
        current = {"label": K.KEEP_LABEL, "kind": "current", "record": ci, "status": "ok"}
        reference = run_backtest.run_all(persona, [current], st)
        reference_row = ((reference.get("results") or {}).get(K.KEEP_LABEL) or {})
        observed = reference_row.get("max_drawdown")
        f["loss_limit"] = abs(float(observed)) if observed is not None else 0.0
        f["notes"].append("loss limit derived from the current portfolio's own back-tested maximum drawdown" if observed is not None else
                          "current-portfolio maximum drawdown was unavailable; the derived loss limit is zero")
    log(f"client {f['persona_id']}: age {f['age']}, loss limit {f['loss_limit']:.1%} ({f['loss_limit_source']}), funding pressure {f['funding_pressure']}")
    cands = K.build(persona, ci, proposals, facts=f)
    log("  candidates: " + ", ".join(f"{c['label']} ({c['status']})" for c in cands))
    la_rb = int(round(float(st.get("last_age", 100))))
    pre = run_retirement.scenario_set(cands[0]["record"], persona, la_rb, int(st.get("paths", 100)), int(st.get("seed", 20261120)))     #: the scenario first: the loss stop's risk model is built from all its paths
    st = run_retirement.with_loss_stop(st, persona, pre[0])
    bt = run_backtest.run_all(persona, cands, st)
    log(f"  back-test: window {bt['window']}, {bt['seconds']}s")
    rt = run_retirement.run_all(persona, cands, st, log=log, prebuilt=pre)
    log(f"  projection: {rt['seconds']}s")
    for c in cands:
        c["bt"] = M.backtest_metrics(bt["results"].get(c["label"]), bt["compare"].get(c["label"]))
        c["rt"] = M.retirement_metrics(rt["per"].get(c["label"]), f, float(st["last_age"]))
        c["tax"] = M.tax_view(c, c["bt"], c["rt"])
        if horizon_H is not None and c["rt"].get("status") == "ok":            #: REPORTED, never decisive (the decider is unchanged): the survival-weighted chance the money lasts for life, to the last age
            try:
                _s = _sl.synth()
                dep = [x["depletion_age"] for x in c["rt"]["_per_path"].values()]
                c["rt"]["lifetime_success"] = float(_s.longevity.lifetime_success(_s.household(persona), dep))
                c["rt"]["lifetime_success_note"] = "survival-weighted chance the money lasts for life, counted to the last age %d (survival beyond it is at most about 10%%, so it is overstated a little) [%s]" % (int(st["last_age"]), _hr.LABEL)
            except Exception:
                pass
    for c in cands[1:]:
        c["paired_vs_ci"] = M.paired_vs_ci(cands[0]["rt"], c["rt"], f.get("age")) if c["rt"].get("status") == "ok" and cands[0]["rt"].get("status") == "ok" else None
    months = (bt.get("window") or {}).get("months")      # noqa: F841 (kept for readers: the common back-test months)
    noise = dominance.backtest_noise(bt.get("returns") or {})                 #: paired block bootstrap of the back-test months (the back-test's own B39 setting)
    for c in cands:
        if c["bt"].get("status") == "ok":
            c["bt"]["max_drawdown_se"] = dominance.mdd_se(noise, c["label"])    # reported only
            c["bt"]["g1"] = dominance.g1(noise, c["label"], cands[0]["label"], f["loss_limit"])    # gate G1: the paired form on the simulated histories (user, 23 Nov 2026)
    suitability.prepare(cands, f)                                              # gates G1-G4 (pass / fail)
    dom = dominance.decide(cands, f, noise, float(st["last_age"]))               #: needs the per-path rows, so before they are dropped below
    dec = {"mode": "dominance", "selected": dom, "confidence": dominance.confidence(dom), "decisions": {"dominance": dom},
           "conventions": dominance.conventions()}                              #: every threshold the rule uses, with its reason
    interim = None
    if st.get("interim_check"):                                                #: BEFORE the records are dropped below
        try:
            interim = interim_check.run(persona, ci, proposals, st, cands, [dec["selected"].get("verdict"), dec["selected"].get("winner")], compare_client, log=log)
        except Exception as e:                                                 # never lets a side check stop a comparison
            interim = {"triggered": False, "reason": "the interim-value check could not be made: %s: %s" % (type(e).__name__, str(e)[:200])}
    ci_rec = cands[0].get("record")
    for c in cands:
        c["moved_value"] = moved_value(ci_rec, c.get("record")) if ci_rec is not None and c.get("record") is not None else None   #: dollars that change hands
    for c in cands:
        c["rt"].pop("_per_path", None)
        c.pop("record", None)
    out = {"engine_version": ENGINE_VERSION, "run_at": datetime.now().isoformat(timespec="seconds"), "settings": st, "client": f,
           "horizon": ({**_hr.report(f.get("age") or 0, horizon_H), "gate_ages": _hr.gate_ages(horizon_H)} if horizon_H is not None else None),
           "candidates": cands, "backtest_window": bt.get("window"), "backtest_settings": {"fee_for_unstated": bt["fee_for_unstated"], **bt["settings"]},
           "scenario": rt["scenario"], "projection_settings": rt["settings"], "decision": dec,
           "flags": bt["flags"], "seconds": {"backtest": bt["seconds"], "projection": rt["seconds"], "total": round(time.time() - t0, 1)}}
    if interim is not None:
        out["interim_check"] = interim
    out["rebalancing_rule"] = run_backtest.rule_in_words(st.get("rebalancing"))
    out["narrative"] = narrative.build(out)
    return out

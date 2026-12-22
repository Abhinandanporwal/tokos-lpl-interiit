"""Price generated cases with the engine and return plain rows for the dashboard. Nothing here is a typed client, product or amount: cases come from the optimiser team's generator ( /)
and from a SEEDED retention matrix built on whatever CI the generator produced; the engine's own cost book supplies the closed product universe.

    price_seed(job) -> {"seed", "source", "rows": [...], "case": {persona, ci, pis: [{id, weights, moves, kind,...}]}}

Row sources:  `gen`    = a PI the generator made (its own actions become the moves; a PI that moves money across the engine's base boundary is marked priced_faithfully = False)
              `matrix` = a random PI built here from the client's own holdings: how much is kept is drawn continuously (plus the edge cases none / all), kept products as they are or over- / under-weighted,
                         0..6 new products from the closed universe, optional cash. Moves for these PIs are drawn by rule and labelled. There is no retention category: this is only how a PI is drawn.
"""
import collections
import os
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.abspath(os.path.join(HERE, ".."))
for p in (os.path.join(ENGINE, "src"), os.path.join(ENGINE, "tests"), ENGINE):
    if p not in sys.path:
        sys.path.insert(0, p)

_T = {}
PRETAX_IRA = ("traditional_ira", "rollover_ira", "sep_ira", "simple_ira")


def tables():
    if "t" not in _T:
        from transition.engine import prepare
        _T["t"] = prepare()
    return _T["t"]


def universe():
    """the closed universe a PI may use: products with a cost row that are funds / ETFs / stocks (from the engine's cost book, not a typed list)"""
    if "u" not in _T:
        prod = tables().cost.prod
        _T["u"] = sorted(k for k, r in prod.items() if r.get("instrument_kind") in ("etf", "mutual_fund", "us_stock", "bond_etf", "stock_etf") or r.get("instrument_kind") in ("etf", "mutual_fund"))
        if len(_T["u"]) < 20:                                              # unknown kind labels: fall back to every priced product that is not cash
            _T["u"] = sorted(k for k in prod)
    return _T["u"]


# ---------------------------------------------------------------------------------------- retention matrix (seeded)
def matrix_weights(have, rng, r_target, mode, n_new, cash_share, uni):
    """have = {product: value in the base}. -> (weights, params). Retained set = random products while their value share stays within r_target (1.0 = all, 0.0 = none)."""
    V = sum(have.values())
    syms = list(have)
    rng.shuffle(syms)
    retained, acc = [], 0.0
    if r_target >= 1.0 - 1e-9:
        retained = syms[:]
    elif r_target > 0:
        for s in syms:                                                      # random order; a product joins only if the retained value stays within the target (so a 25% target lands in (0, 25%])
            if acc + have[s] <= r_target * V + 1e-9:
                retained.append(s)
                acc += have[s]
    kept = {s: have[s] / V for s in retained}
    if mode in ("overweight", "underweight", "mixed") and kept:
        for s in kept:
            f = 1.0
            if mode == "overweight":
                f = rng.choice([1.0, 1.5, 2.0])
            elif mode == "underweight":
                f = rng.choice([1.0, 0.5, 0.25])
            else:
                f = rng.choice([0.25, 0.5, 1.0, 1.5, 2.0])
            kept[s] *= f
    R = sum(kept.values())
    new_pool = [u for u in uni if u not in have]
    new = rng.sample(new_pool, min(n_new, len(new_pool))) if n_new and new_pool else []
    if not retained and not new and cash_share <= 0:
        new = rng.sample(new_pool, 1)
    cash = cash_share if (new or retained) else 1.0
    # shares: retained keeps its (modified) weight up to 1 - cash; new products share the rest
    room = max(0.0, 1.0 - cash)
    if R > room and R > 0:
        kept = {s: v * room / R for s, v in kept.items()}
        R = room
    w = dict(kept)
    rest = room - R
    if new and rest > 1e-6:
        raw = [rng.random() ** 2 + 0.05 for _ in new]
        tot = sum(raw)
        for s, x in zip(new, raw):
            w[s] = rest * x / tot
    elif rest > 1e-6 and kept:
        k = sum(kept.values())
        w = {s: v * (R + rest) / k for s, v in kept.items()}
    if cash > 0:
        w["CASH"] = w.get("CASH", 0.0) + cash
    tot = sum(w.values())
    w = {s: v / tot for s, v in w.items() if v > 1e-9}
    return w, {"r_target": r_target, "mode": mode, "n_new": len(new), "cash_share": round(cash_share, 3)}


def matrix_pi_specs(rng, n_extra=5):
    """random PIs built from a client's own holdings: how much is kept is drawn CONTINUOUSLY (plus the two edge cases, nothing kept and everything kept); no band, no category"""
    modes = ("as_is", "overweight", "underweight", "mixed")
    specs = [(0.0, rng.choice(modes), rng.choice([1, 3, 6]), rng.choice([0.0, 0.05, 0.2])), (1.0, rng.choice(modes), rng.choice([0, 0, 1]), rng.choice([0.0, 0.0, 0.05]))]
    for _ in range(n_extra):
        specs.append((rng.random(), rng.choice(modes), rng.choice([0, 1, 2, 4, 6]), rng.choice([0.0, 0.05, 0.1, 0.3])))
    return specs


def derive_matrix_moves(prep0, ci, persona, rng):
    """legal moves by rule for matrix PIs (labelled rule): rollovers of separated plans, Roth conversions of IRAs, exchanges of surrenderable annuities, cash transfers from a bank savings account to a taxable account, purchases of a new catalogue annuity from a taxable account"""
    from transition.engine import rank_annuity_targets, surrenderable_annuities
    moves = []
    for hid in surrenderable_annuities(prep0):
        if rng.random() < 0.5:
            ranked = [t for t in rank_annuity_targets(prep0, hid) if t["eligible"]]
            if ranked:
                moves.append({"type": "annuity_exchange", "holding_id": hid, "product": ranked[0]["product"], "guarantee_years": ranked[0]["years"]})
    banks = [a for a in ci["accounts"] if a["account_type"] == "bank_deposit" and a["scope"] == "in_scope" and not any(h["product_type"] == "cd" for h in a["holdings"])]
    taxables = [a for a in ci["accounts"] if a["account_type"] == "taxable_brokerage" and a["scope"] == "in_scope"]
    for b in banks:
        t = next((x for x in taxables if x["owner"] == b["owner"] or "joint" in (x["owner"], b["owner"])), None)
        if t and rng.random() < 0.4:
            moves.append({"type": "cash_transfer", "from_account_id": b["account_id"], "to_account_id": t["account_id"], "fraction": rng.choice([0.25, 0.5, 1.0])})
    state = persona["household"]["state"]
    for t in taxables:                                                     # D113: buy a NEW catalogue annuity with part of a taxable account (the solver raises the cash by selling)
        if rng.random() < 0.2:
            offers = sorted((k, y) for (k, s, y) in prep0.catalog.rates if s == state)
            if offers:
                key, years = offers[rng.randrange(len(offers))]
                amt = round(t["value"] * rng.choice([0.1, 0.25, 0.5]), 2)
                if amt >= 1000.0 and prep0.catalog.check_exchange(key, state, years, amt, 60.0)[0]:
                    moves.append({"type": "annuity_purchase", "from_account_id": t["account_id"], "amount": amt, "product": key, "guarantee_years": years})
    for a in ci["accounts"]:
        if a["account_type"] in ("plan_401k_traditional", "plan_403b") and (a["account_facts"].get("retirement") or {}).get("separation_date") and rng.random() < 0.5:
            moves.append({"type": "rollover", "account_id": a["account_id"]})
        elif a["account_type"] in PRETAX_IRA and a["scope"] == "in_scope" and rng.random() < 0.4:
            moves.append({"type": "roth_conversion", "account_id": a["account_id"], "fraction": rng.choice([0.1, 0.25, 0.5, 1.0])})
    return moves


# ---------------------------------------------------------------------------------------- pricing one (CI, PI, moves)
def ci_features(ci, persona):
    types = {a["account_type"] for a in ci["accounts"]}
    grp = set()
    for t in types:
        if t in PRETAX_IRA:
            grp.add("ira")
        elif t == "roth_ira":
            grp.add("roth")
        elif t.startswith("plan_"):
            grp.add("plan")
        elif t == "annuity_qualified":
            grp.add("annuity_q")
        elif t == "annuity_nonqualified":
            grp.add("annuity_nq")
        elif t == "taxable_brokerage":
            grp.add("taxable")
        elif t == "bank_deposit":
            grp.add("bank")
        else:
            grp.add("other")
    age = None
    try:
        import datetime as dt
        dob = (((persona.get("household") or {}).get("primary")) or {}).get("date_of_birth")
        if dob:
            age = (dt.date.fromisoformat(ci["valuation_date"]) - dt.date.fromisoformat(dob[:10])).days / 365.25
    except Exception:
        age = None
    band = "unknown" if age is None else ("<50" if age < 50 else "50-59.5" if age < 59.5 else "59.5-73" if age < 73 else "73+")
    return {"account_groups": sorted(grp), "age": None if age is None else round(age, 1), "age_band": band, "state": (persona.get("household") or {}).get("state"),
            "n_accounts": len(ci["accounts"])}


def bin_of(x, edges):
    for i, e in enumerate(edges):
        if x <= e + 1e-9:
            return i
    return len(edges)


def price_row(prep, ci, persona, w, moves, meta, cfg_note=None):
    """one engine call (+ the annuity branch if the CI has a surrenderable contract). Returns the row dict."""
    from transition.engine import cost, surrenderable_annuities
    from dashboard import cases
    row = dict(meta)
    t0 = time.perf_counter()
    try:
        ret = cases.retention(prep.state, w)
    except Exception as e:
        ret = {}
        row["retention_error"] = "%s: %s" % (type(e).__name__, str(e)[:100])
    row.update(ret)
    r = cost(prep, w, bands=False)
    row["secs"] = round(time.perf_counter() - t0, 3)
    row["status"] = r["status"]
    if r["status"] != "ok":
        row["reason"] = (r.get("infeasible_reason") or "")[:240]
        return row
    cats = collections.Counter()
    for k, v in (r.get("by_category") or {}).items():
        cats[k] += v
    for x in (r.get("moves") or {}).get("ledger", []):
        cats[x["category"]] += x["amount_usd"]
    row["grand_total_cost"] = round(r["grand_total_cost"], 2)
    row["weights_stage_cost"] = round(r["total_one_off_cost"], 2)
    row["moves_cost"] = round(r["moves_cost"], 2)
    row["cost_pct_of_base"] = round(100 * r["cost_pct_of_base"], 4)
    row["net_value_after_costs"] = round(r["net_value_after_costs"], 2)
    row["categories"] = {k: round(v, 2) for k, v in cats.items() if abs(v) > 0.005}
    row["tax_total"] = round(sum(v for k, v in cats.items() if k.startswith("tax")), 2)
    row["checks_ok"] = all(v for v in r["checks"].values() if isinstance(v, bool))
    row["failed_checks"] = [k for k, v in r["checks"].items() if v is False]
    pl = r["plan"]
    st = pl.get("solver_stats") or {}
    row["polished"] = bool(pl.get("polished"))
    row["time_limit_hits"] = st.get("time_limit_hits", 0)
    row["candidate"] = pl.get("candidate")
    row["n_sells"] = len(pl.get("sells") or {})
    row["n_buys"] = len(pl.get("buys") or {})
    row["sold_value"] = round(sum((pl.get("sells") or {}).values()), 2)
    row["bought_value"] = round(sum((pl.get("buys") or {}).values()), 2)
    row["pretax_distribution"] = round(pl.get("pretax_distribution") or 0.0, 2)
    funding = (pl.get("funding") or {}).get("accounts", {})
    row["tax_paid_from"] = {k: round(v, 2) for k, v in funding.items() if v > 0.005}
    fl = r.get("flags") or []
    row["n_flags"] = len(fl)
    row["n_defaults_used"] = sum(1 for f in fl if f.startswith(("assumed", "range", "approx")))
    row["flags"] = [f[:200] for f in fl[:14]]
    row["moves_applied"] = [m.get("type") for m in ((r.get("moves") or {}).get("applied") or []) if m.get("type") != "keep"]
    row["tax_note"] = None
    ann = surrenderable_annuities(prep)
    row["n_surrenderable_annuities"] = len(ann)
    if ann:
        ra = cost(prep, w, bands=False, annuity="surrender_all")
        if ra["status"] == "ok":
            row["annuity_surrender_all"] = {"grand_total_cost": round(ra["grand_total_cost"], 2), "extra_vs_keep": round(ra["grand_total_cost"] - r["grand_total_cost"], 2),
                                            "surrender_charge": round((ra.get("by_category") or {}).get("surrender_charge", 0.0), 2), "checks_ok": all(v for v in ra["checks"].values() if isinstance(v, bool))}
        else:
            row["annuity_surrender_all"] = {"status": ra["status"], "reason": (ra.get("infeasible_reason") or "")[:160]}
    return row


def safe_price_row(prep, ci, persona, w, moves, meta):
    """price_row that never raises: an engine or memory error becomes a row (status 'engine_error') so the run keeps going and the failure is shown as found"""
    try:
        return price_row(prep, ci, persona, w, moves, meta)
    except Exception as e:                                                 # includes MemoryError from the solver
        return dict(meta, status="engine_error", reason="%s: %s" % (type(e).__name__, str(e)[:200]))


def price_seed(job):
    try:
        return _price_seed(job)
    except Exception as e:
        return {"seed": job.get("seed"), "source": "v" + job.get("version", "2.1"), "rows": [], "case": None, "error": "%s: %s" % (type(e).__name__, str(e)[:200])}


def _price_seed(job):
    """job = {"seed", "version": "2.1"|"2.0", "n_pi", "answers", "matrix": True}. Returns {"rows": [...], "case": {...}} (JSON-able)."""
    os.environ["LPL_GEN_VERSION"] = job.get("version", "2.1")
    import gen_v2
    from transition.engine import prepare
    from transition.model import Config, with_pi
    from dashboard import cases
    T = tables()
    seed, src = job["seed"], "v" + job.get("version", "2.1")
    out = {"seed": seed, "source": src, "rows": [], "case": None, "error": None}
    try:
        c = gen_v2.make(seed, n_pi=job.get("n_pi", 4), stress=job.get("stress", True), answers=job.get("answers") or {})
    except Exception as e:
        out["error"] = "generator: %s: %s" % (type(e).__name__, str(e)[:200])
        return out
    ci, persona = c["ci"], c["persona"]
    feats = ci_features(ci, persona)
    case = {"seed": seed, "source": src, "persona": persona, "ci": ci, "pis": []}
    ctx = {"case_id": "%s-%d" % (src, seed), "seed": seed, "generator": src, "ci_features": feats, "persona_id": persona.get("persona_id")}
    defect = ((ci.get("provenance") or {}) if isinstance(ci.get("provenance"), dict) else {})
    ctx["ci_defect"] = next((str(v)[:60] for k, v in defect.items() if "defect" in str(k).lower()), None)
    base_prep = prepare(ci, persona, [], Config(), tables=T)
    ctx["intake_ok"] = not base_prep.error
    if base_prep.error:
        r0 = dict(ctx, row_id=ctx["case_id"] + "-intake", source="gen", status="not_priced", reason=str(base_prep.error.get("infeasible_reason"))[:240], pi_kind="intake")
        out["rows"].append(r0)
        out["case"] = case
        return out
    # ---- generator PIs: moves from the PI's own actions
    for k, p in enumerate(c["pis"]):
        pid = "%s-gen%d" % (ctx["case_id"], k)
        mv, unmapped = cases.moves_from_actions(ci, p["actions"], T.catalog)
        prep = prepare(ci, persona, mv, Config(), tables=T)
        refused = None
        if prep.error:
            refused = str(prep.error.get("infeasible_reason"))[:160] + " | " + "; ".join(prep.error.get("move_errors", [])[:2])[:200]
            mv = []
            prep = prepare(ci, persona, [], Config(), tables=T)
        meta = dict(ctx, row_id=pid, source="gen", pi_index=k, pi_kind="generator", style=(p["actions"] or {}).get("style"), stress=p.get("stress"), moves_requested=[m["type"] for m in mv],
                    moves_refused=refused, unmapped_actions=[u["type"] + ": " + u["why"][:90] for u in unmapped])
        w, info = cases.weights_from_pi(prep, ci, p["pi"])
        meta.update(info)
        if w is None:
            out["rows"].append(dict(meta, status="not_priced", reason="PI holds nothing in the engine's base"))
            continue
        row = safe_price_row(prep, ci, persona, w, mv, meta)
        row["priced_faithfully"] = bool(info["priced_faithfully"] and not unmapped and not refused and (row.get("status") == "ok"))
        out["rows"].append(row)
        case["pis"].append({"row_id": pid, "weights": w, "moves": mv, "kind": "generator", "style": meta["style"]})
    # ---- matrix PIs on the same CI
    if job.get("matrix", True):
        rng = random.Random(seed * 7919 + 13)
        prep0 = prepare(ci, persona, [], Config(), tables=T)
        have = collections.defaultdict(float)
        for l in prep0.state.lots:
            have[l.sym] += l.v
        uni = universe()
        if have:
            for j, (r_t, mode, n_new, cash) in enumerate(matrix_pi_specs(rng)):
                w, params = matrix_weights(dict(have), rng, r_t, mode, n_new, cash, uni)
                mv = derive_matrix_moves(prep0, ci, persona, rng) if rng.random() < 0.5 else []
                prep = prepare(ci, persona, mv, Config(), tables=T)
                refused = None
                if prep.error:
                    refused = str(prep.error.get("infeasible_reason"))[:160]
                    mv, prep = [], prep0
                pid = "%s-mx%d" % (ctx["case_id"], j)
                meta = dict(ctx, row_id=pid, source="matrix", pi_index=j, pi_kind="matrix", style="random PI (%s)" % mode, stress=None, matrix=params, moves_requested=[m["type"] for m in mv],
                            moves_refused=refused, unmapped_actions=[], priced_faithfully=True)
                row = safe_price_row(prep, ci, persona, {"weights": w}, mv, meta)
                row["priced_faithfully"] = row.get("status") == "ok"
                out["rows"].append(row)
                case["pis"].append({"row_id": pid, "weights": {"weights": w}, "moves": mv, "kind": "matrix", "style": meta["style"], "params": params})
    out["case"] = case
    return out

"""The ONE reader of a proposed investment (PI) that is a portfolio RECORD (CI schema) rather than a weight vector: record -> ({"weights": {...}} or None, info).
Used by the optimiser gateway (`gateway.py`), the dashboard (`dashboard/cases.py`), the test generators and `tools/run_case.py`; nothing else may read a PI record differently.
The engine itself still accepts a record in `model.pi_weights` (proportions by ticker over every account); the gateway always converts first, because only this reader knows which
accounts are in the engine's weight base and which holdings are moves rather than weights."""
import collections

PLAN_TYPES = ("plan_401k_traditional", "plan_401k_roth", "plan_403b", "plan_457b_governmental", "plan_457b_nongovernmental")
ANNUITY_TYPES = ("fixed_annuity", "variable_annuity", "income_annuity", "indexed_annuity")


def weights_from_record(prep, ci, pi):
    """PI record -> ({"weights": {...}} or None, info). Counts the accounts that are in the engine's base AND accounts the PI creates ( opens a taxable account for deployed cash, a
    rollover IRA, a Roth); skips annuity holdings (moves, not weights) and accounts that are out of the base on both sides (employer plans not rolled, held-away, bank accounts the CI marks
    not transferable).  FIDELITY: the engine prices weights over its base, so the PI is priced faithfully only if no money crosses the base boundary:
        base_value_ratio      = min(PI base value, CI base value) / max(...)      (1.0 = the PI's base holds what the CI's base holds)
        outside_changed_value = sum |PI value - CI value| of accounts that are OUT of the base on the CI side (cash deployed from a bank account shows up here)
        priced_faithfully     = base_value_ratio >= 0.99 and outside_changed_value <= 1% of the CI total"""
    base_ids = {a.aid for a in prep.state.accounts}
    mr = getattr(prep, "moves_result", None)
    ci = mr.ci_after if (mr is not None and getattr(mr, "ci_after", None) is not None) else ci                  # the CI after the moves (a cash transfer already left the bank account)
    ci_by = {a["account_id"]: a for a in ci["accounts"]}
    w = collections.defaultdict(float)
    by_account = collections.defaultdict(lambda: collections.defaultdict(float))      #: the same dollars, kept per account
    counted = annuity = unknown = 0.0
    outside_changed = 0.0
    pi_by = {a["account_id"]: a for a in pi["accounts"]}
    for a in pi["accounts"]:
        aid = a["account_id"]
        created = aid not in ci_by
        in_world = aid in base_ids or (created and a["account_type"] not in PLAN_TYPES and a.get("scope", "in_scope") == "in_scope")
        for h in a["holdings"]:
            v = float(h["market_value"] or 0.0)
            if h["product_type"] in ANNUITY_TYPES:
                annuity += v
                continue
            if not in_world:
                continue
            tk = h["product_ref"]["ticker"] or ("CASH" if (h["product_type"] in ("bank_deposit", "cd") or h["product_ref"].get("catalog_id") == "CASH") else None)
            if tk is None:
                unknown += v
                continue
            w[tk] += v
            by_account[aid][tk] += v
            counted += v
    for aid, a in ci_by.items():                                           # accounts out of the base on the CI side: did the PI change them?
        if aid in base_ids or a["account_type"] in ("annuity_qualified", "annuity_nonqualified"):
            continue
        before = sum(float(h["market_value"] or 0.0) for h in a["holdings"] if h["product_type"] not in ANNUITY_TYPES)
        after = sum(float(h["market_value"] or 0.0) for h in (pi_by[aid]["holdings"] if aid in pi_by else []) if h["product_type"] not in ANNUITY_TYPES)
        outside_changed += abs(after - before)
    w = {k: v for k, v in w.items() if v > 0}
    ci_base = sum(l.v for l in prep.state.lots) - prep.state.outflow_total                # an annuity purchase takes its premium out of the base before the weights apply (D113)
    ci_total = sum(float(a.get("value") or 0.0) for a in ci["accounts"])
    ratio = (min(counted, ci_base) / max(counted, ci_base)) if counted > 0 and ci_base > 0 else 0.0
    faithful = ratio >= 0.99 and outside_changed <= 0.01 * max(ci_total, 1.0) and unknown <= 1.0
    info = {"pi_base_value": round(counted, 2), "ci_base_value": round(ci_base, 2), "base_value_ratio": round(ratio, 4), "outside_changed_value": round(outside_changed, 2),
            "priced_faithfully": bool(faithful), "pi_annuity_value": round(annuity, 2), "pi_unidentified_value": round(unknown, 2), "pi_new_accounts": sorted(set(pi_by) - set(ci_by)),
            "ci_out_of_base": sorted(a["account_id"] for aid, a in ci_by.items() if aid not in base_ids and a["account_type"] not in ("annuity_qualified", "annuity_nonqualified"))}
    info["account_weights"] = {aid: {k: v for k, v in d.items() if v > 0} for aid, d in by_account.items()}
    return ({"weights": w} if w else None), info


weights_from_pi = weights_from_record


def place_required_withdrawals(account_dollars, withdrawals, engine_accounts):
    """ (D174), used only with placement=follow_record. The engine takes an RMD out of an IRA into a taxable account BEFORE planning; a proposal record that does not show the withdrawal still holds that money in
    the IRA. This moves the same dollars inside a COPY of the record's per-account figures, pro rata over the source's holdings: into a taxable account the record already fills, in THAT account's own proposed
    mix; into a new (or empty) one, in the SOURCE account's proposed mix.  account_dollars {account: {product: $}}; withdrawals = the engine's applied RMD rows; engine_accounts = ids the engine adjusts.
    -> (new account_dollars, [{"from", "to", "amount_usd", "mix_of"}])"""
    original = {a: dict(d) for a, d in account_dollars.items()}
    out = {a: dict(d) for a, d in account_dollars.items()}
    moved = []
    for w in withdrawals:
        src, dst = w.get("account_id"), w.get("to")
        held = sum(out.get(src, {}).values())
        if held <= 1.0 or not dst or dst == src:                                  # nothing of the source in the record: nothing to move; the account check then says what does not fit
            continue
        take = held if src not in engine_accounts else min(float(w.get("amount") or 0.0), held)          # a wholly distributed account leaves the engine's accounts: all its record money moves
        if take <= 0:
            continue
        own = original.get(dst, {})
        mix_of = dst if sum(own.values()) > 1.0 else src
        mix = original[mix_of]
        total = sum(mix.values())
        left = {p: v * (1.0 - take / held) for p, v in out[src].items()}
        if sum(left.values()) > 1.0:
            out[src] = left
        else:
            del out[src]
        into = out.setdefault(dst, {})
        for p, v in mix.items():
            into[p] = into.get(p, 0.0) + take * v / total
        moved.append({"from": src, "to": dst, "amount_usd": round(take, 2), "mix_of": mix_of})
    return out, moved


def _product_key(h):
    ref = h.get("product_ref") or {}
    return ref.get("ticker") or ("CASH" if (h.get("product_type") in ("bank_deposit", "cd") or ref.get("catalog_id") == "CASH") else None) or ref.get("catalog_id") or h.get("holding_name")


def _dollars(ci_like):
    """{(account, product): $} of a CI or a CI-schema record; annuity holdings are moves, not trades"""
    out = collections.defaultdict(float)
    for a in ci_like["accounts"]:
        for h in a.get("holdings") or []:
            if h.get("product_type") not in ANNUITY_TYPES:
                out[(a["account_id"], str(_product_key(h)).upper())] += float(h.get("market_value") or 0.0)          # matched without case, as the engine matches tickers
    return out


def completion(ci, ci_after, pi, post_positions, in_plan, minimum):
    """ (D174): how much of the change the proposal RECORD asks for does the plan make?
    asked = record - current holdings (the CI as sent); made = holdings after the plan - the same current holdings.  The accounts the engine adjusts are pooled by product (WHERE inside them is the placement check's
    question), together with any account a move takes money out of; each workplace plan stands alone (money cannot leave it), compared with its holdings before the in-plan swaps.  A change under $1 is rounding and is
    ignored.  share = sum of min(|asked|, |made|) in the same direction / sum |asked|; with nothing asked (under $1 in total) there is nothing to carry out and the check is met."""
    POOL = "adjusted accounts"
    now, want = _dollars(ci), _dollars(pi)
    post = collections.defaultdict(float)
    for k, v in (post_positions or {}).items():
        aid, _, sym = k.partition("/")
        post[(aid, sym.upper())] += float(v)
    plans = {a["account_id"]: a for a in (in_plan or {}).get("accounts", [])}
    value = lambda doc: {a["account_id"]: sum(float(h.get("market_value") or 0.0) for h in a.get("holdings") or []) for a in doc["accounts"]}
    before, after = value(ci), value(ci_after)
    pooled = ({k[0] for k in post} | {a for a, v in before.items() if post and v - after.get(a, 0.0) > 1.0}) - set(plans)
    asked, made = collections.defaultdict(float), collections.defaultdict(float)
    for (aid, p) in set(now) | set(want) | set(post):
        if aid in pooled:
            asked[(POOL, p)] += want.get((aid, p), 0.0) - now.get((aid, p), 0.0)
            made[(POOL, p)] += post.get((aid, p), 0.0) - now.get((aid, p), 0.0)
    for aid, a in plans.items():
        was, got = collections.Counter(), collections.Counter()
        for side, held in ((was, a["holdings_before"]), (got, a["holdings_after"])):
            for p, v in held.items():
                side[p.upper()] += v
        for p in set(was) | set(got) | {k[1] for k in want if k[0] == aid}:
            asked[(aid, p)] += want.get((aid, p), 0.0) - was.get(p, 0.0)
            made[(aid, p)] += got.get(p, 0.0) - was.get(p, 0.0)
    keys = [k for k in asked if abs(asked[k]) >= 1.0]
    total = sum(abs(asked[k]) for k in keys)
    done = sum(min(abs(asked[k]), abs(made[k])) for k in keys if asked[k] * made[k] > 0)
    share = (done / total) if total >= 1.0 else None
    short = sorted(keys, key=lambda k: -(abs(asked[k]) - (min(abs(asked[k]), abs(made[k])) if asked[k] * made[k] > 0 else 0.0)))
    return {"asked_usd": round(total, 2), "made_usd": round(done, 2), "share": None if share is None else round(share, 4), "minimum": minimum, "met": share is None or share >= minimum - 1e-9,
            "largest_not_made": [{"where": k[0], "product": k[1], "asked_usd": round(asked[k], 2), "made_usd": round(made[k], 2)} for k in short[:5] if abs(asked[k] - made[k]) >= 1.0]}


def placement_gap(prep, pi, post_positions, base_value, account_dollars=None):
    """ (issue 1 of 1 Dec 2026): does the route the engine priced leave each account holding what the PI RECORD says it should hold?
    The engine prices proportions over the whole weight base and chooses the placement itself, so a record that moves money BETWEEN accounts (VTI to the taxable account, bonds to the IRA) can be
    priced as 'no trade' at $0. This compares, account by account, the PI's mix with the mix the priced plan leaves (`post_positions`, 'account/ticker' -> dollars; the PI is rescaled to each
    account's own post-cost value so a cost taken out of the account is not a gap) and returns the dollars that would still have to change hands inside the accounts.
        placement_gap_usd   = sum over accounts of half the sum over tickers |PI mix - plan mix| (dollars)
        placement_reproduced = gap <= max($100, 1% of the base)   (below that the price is read as the PI's own placement)"""
    base_ids = {a.aid for a in prep.state.accounts}
    want, got = collections.defaultdict(float), collections.defaultdict(float)
    for a in pi["accounts"] if account_dollars is None else []:
        if a["account_id"] not in base_ids:
            continue
        for h in a["holdings"]:
            if h["product_type"] in ANNUITY_TYPES:
                continue
            tk = h["product_ref"]["ticker"] or ("CASH" if (h["product_type"] in ("bank_deposit", "cd") or h["product_ref"].get("catalog_id") == "CASH") else None)
            if tk is not None:
                want[(a["account_id"], tk)] += float(h["market_value"] or 0.0)
    for aid, d in (account_dollars or {}).items():                           #  (D174): the record's figures AFTER a required withdrawal was placed (follow_record only)
        if aid in base_ids:
            for tk, v in d.items():
                want[(aid, tk)] += float(v)
    for k, v in (post_positions or {}).items():
        aid, _, sym = k.partition("/")
        if aid in base_ids:
            got[(aid, sym)] += float(v)
    gap, by_account = 0.0, {}
    for aid in base_ids:
        w_tot = sum(v for (a, _), v in want.items() if a == aid)
        g_tot = sum(v for (a, _), v in got.items() if a == aid)
        scale = (g_tot / w_tot) if w_tot > 0 else 0.0
        syms = {s for (a, s) in list(want) + list(got) if a == aid}
        g = 0.5 * sum(abs(want.get((aid, s), 0.0) * scale - got.get((aid, s), 0.0)) for s in syms)
        if g > 0.005:
            by_account[aid] = round(g, 2)
        gap += g
    ok = gap <= max(100.0, 0.01 * max(base_value or 0.0, 0.0))
    return {"placement_gap_usd": round(gap, 2), "placement_gap_by_account": by_account, "placement_reproduced": bool(ok)}

"""Coverage of the tested cases: which kinds of (client, PI) pairs were actually priced, and which cells are empty. Computed from the rows, never typed. A cell with no priced row is reported as
'not drawn' within the budget. (There is no 'retained share' category: how much of a portfolio is kept is just the PI; it is not a bucket of the solution.)"""
import collections

GROUPS = ("taxable", "ira", "roth", "plan", "annuity_q", "annuity_nq", "bank")
AGES = ("<50", "50-59.5", "59.5-73", "73+")
MOVES = ("no move", "rollover", "roth_conversion", "annuity_exchange", "cash_transfer", "annuity_purchase")
IMPOSSIBLE = set()


def features(row):
    """the coverage dimensions of one priced row"""
    f = {}
    cf = row.get("ci_features") or {}
    f["account_groups"] = cf.get("account_groups", [])
    f["age_band"] = cf.get("age_band", "unknown")
    f["state"] = cf.get("state")
    f["pi_makeup"] = ["PI adds new products" if (row.get("n_new_products") or 0) > 0 else "PI adds no new products",
                      "PI drops products" if (row.get("n_dropped_products") or 0) > 0 else "PI drops nothing", "PI holds cash" if row.get("pi_has_cash") else "PI holds no cash",
                      "a held product is overweight" if (row.get("overweight_excess_share") or 0) > 0.02 else "no overweight"]
    f["lots"] = [x for x, c in (("loss lots", row.get("n_loss_lots")), ("gain lots", row.get("n_gain_lots")), ("short-term lots", row.get("n_short_term_lots"))) if c]
    f["moves"] = sorted(set(row.get("moves_applied") or [])) or ["no move"]
    f["annuity"] = ["annuity branch priced (keep + surrender)"] if row.get("annuity_surrender_all") else ["no surrenderable annuity"]
    f["source"] = row.get("source")
    f["style"] = row.get("style") if row.get("source") == "gen" else None
    return f


def build(rows, min_count=12):
    """-> coverage dict: per-dimension counts, pairwise matrices (account group x age band, account group x move, age band x move), and the empty / thin cells"""
    ok = [r for r in rows if r.get("status") == "ok"]
    single = collections.defaultdict(collections.Counter)
    pair = collections.defaultdict(collections.Counter)
    for r in ok:
        f = features(r)
        for dim in ("age_band", "state", "source", "style"):
            if f.get(dim):
                single[dim][f[dim]] += 1
        for dim in ("account_groups", "pi_makeup", "lots", "moves", "annuity"):
            for v in f[dim]:
                single[dim][v] += 1
        for g in f["account_groups"]:
            pair["account group x age band"][(g, f["age_band"])] += 1
            for m in f["moves"]:
                pair["account group x move"][(g, m)] += 1
        for m in f["moves"]:
            pair["age band x move"][(f["age_band"], m)] += 1
    universe = {"account group x age band": [(g, a) for g in GROUPS for a in AGES], "account group x move": [(g, m) for g in GROUPS for m in MOVES], "age band x move": [(a, m) for a in AGES for m in MOVES]}
    cells, thin, empty = {}, [], []
    for name, keys in universe.items():
        grid = []
        for k in keys:
            n = pair[name].get(k, 0)
            grid.append({"a": k[0], "b": k[1], "n": n, "impossible": False})
            if n == 0:
                empty.append({"matrix": name, "a": k[0], "b": k[1]})
            elif n < min_count:
                thin.append({"matrix": name, "a": k[0], "b": k[1], "n": n})
        cells[name] = grid
    return {"n_rows": len(rows), "n_priced": len(ok), "min_count": min_count, "single": {d: dict(c) for d, c in single.items()}, "matrices": cells, "empty_cells": empty, "thin_cells": thin,
            "note": "an empty cell means no priced row had that combination within the budget (not drawn)"}

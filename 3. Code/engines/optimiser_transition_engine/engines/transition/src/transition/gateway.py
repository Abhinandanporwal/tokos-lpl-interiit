"""THE ENTRY POINT FOR THE PORTFOLIO OPTIMISER (dict in, dict out; it never raises).

    from transition.gateway import price, describe
    out = price({"ci": ci, "pi": {"weights": {"VTI": 0.6, "AGG": 0.4}}})            # persona found from ci["persona_id"]
    out = price({"ci": ci, "persona": persona, "pis": [pi1, pi2,...], "moves": [...], "annuity": "keep", "options": {...}})
    info = describe({"ci": ci})                                                      # what the engine will trade, and what it will not

The contract is written in `docs/15_OPTIMISER_HANDOVER.md`; this module is its implementation. In short:
  * One client = one CI (final schema) + a persona (sent, or looked up from `ci["persona_id"]` in `reference/personas`).
  * A proposal is `{"weights": {ticker: w}, "cash_weight": optional}` or a portfolio record in the CI schema (read by `pireader`: only the accounts the engine may trade count).
  * The weights are over the engine's WEIGHT BASE, not over the whole portfolio: kept annuities, employer plans (unless rolled over) and held-away accounts are outside it. `describe` says what is inside.
  * Every answer carries a `status`, an `error_code` for a refusal, `warnings` for everything the engine had to assume or change, `versions`, and (default) the independent calculation `verification`.
  * Refusals are final and named: an illegal CI, an old-schema CI (unless `options.upgrade_legacy_ci`, which flags every default), an unknown persona, an unknown ticker (closed universe), a bad weight.
  * The prepared client is cached (CI + persona + moves + settings), so a loop of many proposals for one client pays the parsing once.
"""
import copy
import hashlib
import json
import math
import os
import threading
import time
import traceback
from collections import OrderedDict

from .engine import blocked_annuities, cost, prepare, surrenderable_annuities
from .inplan import InPlanError, apply_to_record, held_by_ticker, price_plans, targets_from_record
from .model import CASH, Config, max_accuracy
from .pireader import ANNUITY_TYPES, PLAN_TYPES, completion, place_required_withdrawals, placement_gap, weights_from_record

API_VERSION = "1.0"
ENGINE_VERSION = "transition-engine round 15 (16 Nov 2026)"
HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE_ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
PERSONA_FILE = os.path.join(ENGINE_ROOT, "reference", "personas", "records", "all_personas.json")

# ------------------------------------------------------------------------------------------ vocabulary
CODES = {
    "bad_request": "the request is not a JSON object, or a field has the wrong type",
    "ci_missing": "no `ci` in the request",
    "ci_invalid": "the CI is not a legal record (schema or business rules); `details` lists every problem",
    "ci_legacy_schema": "the CI is for the earlier schema (it lacks fields the final schema requires); resend it in the final schema, or set options.upgrade_legacy_ci=true (every defaulted field is then flagged)",
    "persona_missing": "no `persona` or `tax_profile` in the request and the CI has no persona_id to look one up with",
    "tax_profile_invalid": "the `tax_profile` is missing a field the tax needs or has an impossible value; `details` lists them",
    "persona_unknown": "no persona with this persona_id exists in reference/personas; send the persona record in the request",
    "persona_invalid": "the persona record is not a legal persona (the reference schema, 0.12.0) or lacks fields the engine reads; `details` lists them",
    "pi_missing": "no `pi` or `pis` in the request",
    "pi_invalid": "the proposal is not usable (a bad weight, an empty proposal, a wrong shape); `message` names the item",
    "pi_unknown_product": "the proposal names a product that is not in the engine's cost table (closed universe: it is never guessed)",
    "move_refused": "a requested move is not legal for this client; `details` gives the reason",
    "infeasible": "the proposal cannot be reached from this client under the rules (see `message`)",
    "solver_timeout": "no plan was found in the time allowed: this is NOT a proof that the proposal is impossible",
    "check_failed": "a plan was found but one of the engine's own checks failed: do not use the number",
    "deadline": "the batch ran out of its `options.max_seconds`; this proposal was not priced",
    "internal_error": "the engine raised an unexpected error; the request was not priced",
}
MODES = ("exact", "fast", "max_accuracy")
CONFIG_ALLOWED = {"placement": str, "scenario": str, "use_outside_cash_for_tax": bool, "annuitised_unknown_as": str, "time_budget": float, "time_limit": float, "auto_ban": bool, "pi_tolerance_usd": float, "presolve": bool, "time_budget_auto": bool, "rescue_fixed_point": bool, "rescale_above_usd": float, "pi_tolerance_weight": float,
                  "unknown_basis_ratio": float, "min_trade": float}
OPTION_KEYS = {"mode": "exact | fast | max_accuracy (default exact)", "bands": "bool: also price the favours / against scenarios (default false)", "record": "bool: include post_transition_record (default false)",
               "verify": "bool: run the independent calculation verification on every priced result (default true)", "detail": "full | summary (default full)", "upgrade_legacy_ci": "bool (default false)",
               "placement_check": "bool: for a portfolio RECORD, compare each account's mix with the plan's and say `pi_placement_differs` (untrusted) when money would have to change hands between products inside an account (default true)", "max_seconds": "number: wall-clock budget for a batch (default none)", "config": "object: %s" % ", ".join(sorted(CONFIG_ALLOWED)), "case_fold": "bool: match tickers ignoring case (default true)",
               "min_completion": "number above 0 and at most 1 (V22, default none = not checked): for a portfolio RECORD, the share of the asked change that the plan must make; below it the result is untrusted with `pi_partly_carried_out` (no trade is added)",
               "held_away_plans": "client_executes | refuse: a proposal that swaps funds inside an employer plan the firm does not hold (held_away) is priced as in-plan trades the client makes (default client_executes, V18) or refused (V17)"}
REQUEST_KEYS = {"api_version", "request_id", "ci", "persona", "tax_profile", "moves", "pi", "pis", "annuity", "options"}

_LOCK = threading.RLock()                                                      # the solver is not re-entrant in memory terms: one engine call at a time
_CACHE = OrderedDict()
_CACHE_MAX = 6
_PERSONAS = {}
_FINGERPRINT = {}
_TABLES = {}


# ------------------------------------------------------------------------------------------ small helpers
def _canon(x):
    return json.dumps(x, sort_keys=True, separators=(",", ":"), default=str)


def _digest(*parts):
    h = hashlib.sha256()
    for p in parts:
        h.update(_canon(p).encode("utf-8"))
    return h.hexdigest()[:16]


def _clean(x, counter):
    """plain JSON: tuples -> lists, non-string keys -> strings, numpy scalars -> numbers, NaN / infinity -> null (counted, never silent)"""
    if x is None or isinstance(x, (str, bool)):
        return x
    if isinstance(x, int):
        return x
    if isinstance(x, float):
        if math.isfinite(x):
            return x
        counter[0] += 1
        return None
    if isinstance(x, dict):
        return {str(k): _clean(v, counter) for k, v in x.items()}
    if isinstance(x, (list, tuple, set, frozenset)):
        return [_clean(v, counter) for v in (sorted(x, key=str) if isinstance(x, (set, frozenset)) else x)]
    if hasattr(x, "item"):
        try:
            return _clean(x.item(), counter)
        except Exception:
            pass
    counter[0] += 1
    return str(x)


def _tables():
    if "t" not in _TABLES:
        _TABLES["t"] = prepare()
    return _TABLES["t"]


def personas():
    """the 54 reference personas by persona_id (read once)"""
    if not _PERSONAS:
        try:
            for p in json.load(open(PERSONA_FILE, encoding="utf-8")):
                _PERSONAS[p["persona_id"]] = p
        except (OSError, ValueError, KeyError):
            _PERSONAS["__error__"] = True
    return _PERSONAS


def fingerprint():
    """hashes of the data and code a result depends on (versions block): the same input and the same fingerprint give the same answer"""
    if _FINGERPRINT:
        return _FINGERPRINT
    ref = os.path.join(ENGINE_ROOT, "reference")
    out = {}
    for rel in ("costs", "annuity", "state", "personas/records", "ci/schema"):
        h = hashlib.sha256()
        base = os.path.join(ref, *rel.split("/"))
        for root, _, files in sorted(os.walk(base)):
            for f in sorted(files):
                if f.lower().endswith((".csv", ".json", ".md")):
                    try:
                        h.update(f.encode())
                        h.update(open(os.path.join(root, f), "rb").read())
                    except OSError:
                        pass
        out[rel.replace("/", "_") + "_sha256"] = h.hexdigest()[:16]
    for f in ("tax_params_2026.csv", "tax_params_2026_mfs_lived_apart.csv", "tax_params_2026_collectibles.csv", "tax_params_2026_deferral_limits.csv", "tax_params_2026_selfemp.csv", "collectibles_tags.json", "local_tax_2026.csv", "rmd_single_life.csv", "rmd_joint_life.csv", "PRODUCT_CATALOGUE.csv", "rmd_uniform_lifetime.csv"):
        try:
            out[f.split(".")[0].lower() + "_sha256"] = hashlib.sha256(open(os.path.join(ref, f), "rb").read()).hexdigest()[:16]
        except OSError:
            pass
    _FINGERPRINT.update(out)
    return _FINGERPRINT


def _versions():
    return {"api": API_VERSION, "engine": ENGINE_VERSION, "data": dict(fingerprint())}


def _err(code, message, details=None, **extra):
    e = {"code": code, "message": message}
    if details:
        e["details"] = details
    e.update(extra)
    return e


def _fail(request_id, code, message, details=None, warnings=None, t0=None, **extra):
    return {"api_version": API_VERSION, "request_id": request_id, "status": "error", "error": _err(code, message, details, **extra), "client": None, "results": [], "warnings": warnings or [],
            "versions": _versions(), "seconds": round(time.time() - t0, 3) if t0 else None}


# ------------------------------------------------------------------------------------------ resolving the client
def _resolve_ci(req, warnings):
    ci = req.get("ci")
    if ci is None:
        return None, _err("ci_missing", CODES["ci_missing"])
    if not isinstance(ci, dict):
        return None, _err("bad_request", "`ci` must be a JSON object (a CI-schema record), got %s" % type(ci).__name__)
    if (req.get("options") or {}).get("upgrade_legacy_ci"):
        from .legacy_ci import upgrade_ci
        before = _canon(ci)
        ci = upgrade_ci(ci)
        if _canon(ci) != before:
            warnings.append({"code": "legacy_ci_upgraded", "message": "the CI was written for the earlier schema: every missing required field was set to a LEGAL NULL (unknown): account plan_fee, holding tax_flags.qof and the annuity income / indexed fields. "
                             "Unknown is never zero: the engine labels every default it then uses. Resend the CI in the final schema to remove these assumptions."})
    return ci, None


def _resolve_persona(req, ci, warnings):
    """the client's TAX HOUSEHOLD, from (in this order): a `persona` record (any persona, any id), a `tax_profile` (a few fields: any state, filing status, age, income), or the reference
    personas by the CI's persona_id. Nothing about the client is assumed: an unknown id with neither a persona nor a tax profile is refused."""
    p = req.get("persona")
    tpf = req.get("tax_profile")
    cid = ci.get("persona_id")
    if p is not None and tpf is not None:
        return None, _err("bad_request", "send `persona` or `tax_profile`, not both"), None
    if tpf is not None:
        p, problems = profile_persona(tpf, ci)
        if problems:
            return None, _err("tax_profile_invalid", CODES["tax_profile_invalid"] + ": " + "; ".join(problems[:3]), problems[:40]), None
        return p, None, "tax_profile"
    if p is not None:
        if not isinstance(p, dict):
            return None, _err("bad_request", "`persona` must be a JSON object, got %s" % type(p).__name__), None
        if cid and p.get("persona_id") and p["persona_id"] != cid:
            warnings.append({"code": "persona_id_differs", "message": "the persona sent is %r and the CI names %r: priced with the persona sent (its household, state and income set the tax)" % (p.get("persona_id"), cid)})
        problems = _persona_problems(p, warnings)
        if problems:
            return None, _err("persona_invalid", CODES["persona_invalid"] + ": " + "; ".join(problems[:3]), problems[:40], n_problems=len(problems)), None
        return p, None, "request"
    if not cid:
        return None, _err("persona_missing", CODES["persona_missing"]), None
    table = personas()
    if table.get("__error__"):
        return None, _err("persona_unknown", "the reference persona file could not be read; send the persona in the request"), None
    if cid not in table:
        return None, _err("persona_unknown", "persona_id %r is not a reference persona and no `persona` or `tax_profile` was sent: the engine needs the client's tax household (state, filing status, age, income) and never guesses it. Send `tax_profile` {state, filing_status, age, earned_income} or a persona record" % cid), None
    warnings.append({"code": "persona_from_reference", "message": "no persona was sent: %s was taken from the reference personas (reference/personas/records/all_personas.json)" % cid})
    return table[cid], None, "reference"


def _warn_rmd_persona_age(persona, warnings):
    from . import rmd_rule
    stated = (persona.get("derived") or {}).get("required_withdrawal_age")
    primary = (persona.get("household") or {}).get("primary") or {}
    if stated is None or not primary.get("date_of_birth"):
        return
    rule_age = rmd_rule.start_age(primary["date_of_birth"])[0]
    if int(stated) != rule_age:
        warnings.append({"code": "rmd_persona_age_differs",
                         "message": "persona states %s, the rule gives %s" % (stated, rule_age)})


STATES = {}


def state_codes():
    """every state the tax data covers (reference/state), read from the data, never listed by hand"""
    if not STATES:
        from .statetax import DATA
        with open(DATA, encoding="utf-8") as f:
            STATES["all"] = sorted(json.load(f)["states"])
    return STATES["all"]


def _num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def profile_persona(tp, ci):
    """a TAX PROFILE -> the persona-shaped dict the engine reads (only the fields the tax and the moves use). Nothing is defaulted silently: a missing required field is a problem.
    Required: state (any state of the tax data), filing_status, age or date_of_birth, earned_income (0 is a value).
    Optional: spouse {age | date_of_birth, earned_income, social_security}, dependents (count), social_security {annual_benefit, claim_age}, other_income [{type, annual_amount, owner, start_age}],
    itemized_deduction (dollars), cash_available_for_taxes, required_withdrawal_age, mfs_lived_with_spouse (true / false; only read for married_separate: false = the spouses lived apart all year, which
    changes the Social Security base amounts; left out = they lived together, D146), spouse_is_sole_beneficiary (true / false; true with a spouse more than 10 years younger: the Joint and Last
    Survivor Table for the RMD; left out = not stated, the Uniform Lifetime Table, D148), locality (text: an id of our local-tax data such as 'IN:Adams' or 'NY:New York City', or the persona
    style 'US-NY-NYC'; left out = no local tax is charged and a flag says so where one exists, D150)."""
    import datetime as _dt
    from .taxmodel import FS_MAP
    probs = []
    if not isinstance(tp, dict):
        return None, ["`tax_profile` must be an object"]
    val = ci.get("valuation_date")
    try:
        vd = _dt.date.fromisoformat(val)
    except (TypeError, ValueError):
        return None, ["the CI has no valid valuation_date to age the household on"]
    st = tp.get("state")
    if not isinstance(st, str) or st.upper() not in state_codes():
        probs.append("state %r is not one of the %d states in the tax data (%s)" % (st, len(state_codes()), ", ".join(state_codes())))
    fs = tp.get("filing_status")
    if fs not in FS_MAP:
        probs.append("filing_status %r must be one of %s" % (fs, sorted(FS_MAP)))

    def person(d, who):
        if not isinstance(d, dict):
            probs.append("%s must be an object" % who)
            return None
        dob = d.get("date_of_birth")
        if dob is None and _num(d.get("age")):
            if not 0 <= d["age"] <= 120:
                probs.append("%s age %r is outside 0-120" % (who, d["age"]))
                return None
            dob = (vd - _dt.timedelta(days=int(round(float(d["age"]) * 365.25)))).isoformat()
        try:
            if dob is None or _dt.date.fromisoformat(dob) >= vd:
                raise ValueError
        except (TypeError, ValueError):
            probs.append("%s needs `age` (years) or a `date_of_birth` before the valuation date" % who)
            return None
        inc = d.get("earned_income")
        if not _num(inc) or inc < 0:
            probs.append("%s earned_income must be a number >= 0 (0 is allowed; it is never assumed)" % who)
        out = {"date_of_birth": dob, "earned_income": {"annual_gross": float(inc) if _num(inc) else 0.0}}
        ss = d.get("social_security")
        if ss is not None:
            if not isinstance(ss, dict) or not _num(ss.get("annual_benefit")) or not _num(ss.get("claim_age")):
                probs.append("%s social_security must be {annual_benefit, claim_age}" % who)
            else:
                out["social_security"] = {"annual_benefit_at_claim_age": float(ss["annual_benefit"]), "claim_age": float(ss["claim_age"])}
        return out
    prim = person(tp, "the client")
    sp = None
    if tp.get("spouse") is not None:
        sp = person(tp["spouse"], "the spouse")
    if fs in ("married_joint", "married_separate") and tp.get("spouse") is None and fs == "married_joint":
        probs.append("filing_status married_joint needs `spouse` {age, earned_income} (0 income is allowed)")
    dep = tp.get("dependents", 0)
    if not isinstance(dep, int) or isinstance(dep, bool) or dep < 0:
        probs.append("dependents must be a whole number >= 0")
    other = tp.get("other_income") or []
    from .taxmodel import ORD_TYPES
    if not isinstance(other, list) or any(not isinstance(o, dict) or o.get("type") not in ORD_TYPES | {"qualified_dividends"} or not _num(o.get("annual_amount")) for o in other):
        probs.append("other_income must be a list of {type (one of %s), annual_amount, owner?, start_age?}" % sorted(ORD_TYPES | {"qualified_dividends"}))
    elif any(o["type"] == "qualified_dividends" and o["annual_amount"] < 0 for o in other):          # D138 (17 Nov stress round 2, seed 20002119): a negative amount reached the tax model and the independent check disagreed 
        probs.append("other_income of type qualified_dividends cannot be negative (a dividend is not a loss; send 0 or leave it out)")
    item = tp.get("itemized_deduction")
    if item is not None and (not _num(item) or item < 0):
        probs.append("itemized_deduction must be a number >= 0")
    cash = tp.get("cash_available_for_taxes", 0.0)
    if not _num(cash) or cash < 0:
        probs.append("cash_available_for_taxes must be a number >= 0")
    mlws = tp.get("mfs_lived_with_spouse")
    if mlws is not None and not isinstance(mlws, bool):
        probs.append("mfs_lived_with_spouse must be true or false (only read when filing_status is married_separate)")
    loc = tp.get("locality")
    if loc is not None and (not isinstance(loc, str) or not loc.strip()):
        probs.append("locality must be a non-empty text: an id of our local-tax data (e.g. 'IN:Adams', 'NY:New York City', 'MD:Calvert') or the persona style ('US-NY-NYC')")
    ssb = tp.get("spouse_is_sole_beneficiary")
    if ssb is not None and not isinstance(ssb, bool):
        probs.append("spouse_is_sole_beneficiary must be true or false (only read when there is a spouse more than 10 years younger: then the Joint and Last Survivor Table is used for the required distribution)")
    known = {"state", "filing_status", "age", "date_of_birth", "earned_income", "social_security", "spouse", "dependents", "other_income", "itemized_deduction", "cash_available_for_taxes", "required_withdrawal_age",
             "mfs_lived_with_spouse", "spouse_is_sole_beneficiary", "locality"}
    extra = sorted(set(tp) - known)
    if extra:
        probs.append("unknown tax_profile keys %s (allowed: %s)" % (extra, sorted(known)))
    if probs:
        return None, probs
    rwa = tp.get("required_withdrawal_age")
    persona = {"schema_version": "tax_profile", "persona_id": ci.get("persona_id") or "tax_profile", "valuation_date": val, "tax_year": ci.get("tax_year"),
               "household": {"state": st.upper(), "filing_status": fs, "primary": prim, "spouse": sp, "dependents": [{} for _ in range(dep)],
                             # D146: the client's statement (true = the spouses lived together, which is also the default when this is left out)
                             "mfs_facts": ({"lived_apart_all_year": not mlws, "spouse_itemizes": None} if (fs == "married_separate" and isinstance(mlws, bool)) else None),
                             "local_jurisdiction": loc.strip() if isinstance(loc, str) else None},      # D150: the client's locality (optional)
               "retirement": {"other_income": [dict(o) for o in other]},
               "tax_inputs": {"deduction_method": "itemized" if item is not None else "standard", "itemized_amount": item},
               "liquidity": {"cash_available_for_taxes": float(cash), "needs": []},
               "wealth": {"investable_wealth": ci.get("total_value")},
               "derived": {"required_withdrawal_age": rwa} if _num(rwa) else {}, "unknown_fields": []}
    if isinstance(ssb, bool):                                           # D148: the client's statement; left out = not stated (the Uniform Lifetime Table, as before)
        persona["estate_and_giving"] = {"spouse_is_sole_beneficiary": ssb}
    return persona, []


_PERSONA_SCHEMA = {}
_PERSONA_NEEDS = (("persona_id",), ("valuation_date",), ("tax_year",), ("household", "state"), ("household", "filing_status"), ("household", "primary", "date_of_birth"), ("household", "primary", "earned_income"), ("wealth", "investable_wealth"))


def _persona_problems(p, warnings):
    """a persona of the reference schema (0.12.0 since 17 Nov 2026) is validated against it in full; an earlier one (0.9.0 to 0.11.0, or the generator's 0.6.0) is accepted with a warning IF it has every field the engine reads"""
    ref = next(iter(personas().values()), {}).get("schema_version") if "__error__" not in personas() else None
    if "v" not in _PERSONA_SCHEMA:
        from jsonschema import Draft202012Validator
        path = os.path.join(ENGINE_ROOT, "reference", "personas", "schema", "persona.schema.json")
        sch = json.load(open(path, encoding="utf-8"))
        _PERSONA_SCHEMA["v"] = Draft202012Validator(sch)
        sv = (sch.get("properties") or {}).get("schema_version") or {}
        _PERSONA_SCHEMA["versions"] = set(sv.get("enum") or ([sv["const"]] if "const" in sv else []))          # 0.13.0 (19 Nov 2026): the schema lists every version it accepts
    if ref and (p.get("schema_version") == ref or p.get("schema_version") in _PERSONA_SCHEMA["versions"]):
        return ["persona schema %s: %s" % ("/" + "/".join(str(x) for x in e.absolute_path), e.message[:140]) for e in _PERSONA_SCHEMA["v"].iter_errors(p)]
    out = []
    for path in _PERSONA_NEEDS:
        cur = p
        for k in path:
            cur = cur.get(k) if isinstance(cur, dict) else None
        if cur is None:
            out.append("the persona has no %s" % ".".join(path))
    if not out:
        warnings.append({"code": "persona_schema_other", "message": "the persona is schema %r, not the reference %r: it is accepted because it has every field the engine reads; fields added later are treated as unknown" % (p.get("schema_version"), ref)})
    return out


def _config(options, warnings):
    """-> (Config, mode, error)"""
    mode = options.get("mode", "exact")
    if mode not in MODES:
        return None, mode, _err("bad_request", "options.mode must be one of %s, got %r" % (list(MODES), mode))
    over = options.get("config") or {}
    if not isinstance(over, dict):
        return None, mode, _err("bad_request", "options.config must be an object")
    kw = {}
    for k, v in over.items():
        if k not in CONFIG_ALLOWED:
            return None, mode, _err("bad_request", "options.config.%s is not a setting this interface allows (allowed: %s)" % (k, sorted(CONFIG_ALLOWED)))
        want = CONFIG_ALLOWED[k]
        if want is float and isinstance(v, int) and not isinstance(v, bool):
            v = float(v)
        if not isinstance(v, want) or (want is float and not math.isfinite(v)):
            return None, mode, _err("bad_request", "options.config.%s must be %s, got %r" % (k, want.__name__, v))
        kw[k] = v
    if "time_budget" in kw or "time_limit" in kw:                 # D153: a client who sets the budget gets exactly that
        kw.setdefault("time_budget_auto", False)
    if kw.get("placement", "household") not in ("household", "follow_record"):
        return None, mode, _err("bad_request", "options.config.placement must be household or follow_record, got %r" % kw.get("placement"))
    if kw.get("scenario", "base") not in ("favours", "base", "against"):
        return None, mode, _err("bad_request", "options.config.scenario must be favours, base or against")
    if kw.get("time_budget", 6.0) > 300 or kw.get("time_limit", 4.0) > 120:
        return None, mode, _err("bad_request", "options.config.time_budget is capped at 300 s and time_limit at 120 s")
    if mode == "max_accuracy":
        cfg = max_accuracy(**kw)
    else:
        cfg = Config(milp=(mode == "exact"), **kw)
    return cfg, mode, None


def _check_moves(moves):
    if moves is None:
        return [], None
    if not isinstance(moves, list) or any(not isinstance(m, dict) or not isinstance(m.get("type"), str) for m in moves):
        return None, _err("bad_request", "`moves` must be a list of objects, each with a string `type`")
    return moves, None


def _prepared(ci, persona, moves, cfg, mode):
    key = _digest(ci, persona, moves, {k: v for k, v in cfg.__dict__.items() if k != "progress"}, mode)
    with _LOCK:
        if key in _CACHE:
            _CACHE.move_to_end(key)
            return _CACHE[key], True
        import dataclasses as _dc
        from .intake import reason_text, validate_ci
        errs, notes = validate_ci(ci, None)                     # the CI on its own must be a LEGAL record (schema + its own rules): strict
        if errs:
            prep = prepare()
            prep.error = {"status": "infeasible", "infeasible_reason": reason_text(errs), "intake_errors": errs, "flags": notes}
            return prep, False
        pers = copy.deepcopy(persona)
        cross = []
        try:                                                     # how the CI and the persona agree (same id, same wealth, same date...): reported, never a refusal: any CI may be priced for any household
            own = set(_rules().check(ci, None))
            cross = [x for x in _rules().check(ci, pers) if x not in own]
        except Exception as e:
            cross = ["the CI-persona consistency rules could not run (%s)" % type(e).__name__]
        if pers.get("valuation_date") != ci.get("valuation_date"):
            pers["valuation_date"] = ci.get("valuation_date")   # the household is aged on the CI's valuation date
        try:
            prep = prepare(copy.deepcopy(ci), pers, copy.deepcopy(moves), _dc.replace(cfg, validate_intake=False), tables=_tables())          # copies: the cached client must not change if the caller edits its own dicts
            prep.intake_notes = list(notes)
            prep.cross_warnings = cross
        except (KeyError, TypeError, ValueError, AttributeError, IndexError) as e:          # a malformed record the schema checks did not catch: a refusal naming the field, never an internal error
            prep = prepare()
            prep.error = {"status": "infeasible", "infeasible_reason": "a record could not be read (%s: %s): a field the engine needs is missing or has the wrong type" % (type(e).__name__, str(e)[:120]),
                          "intake_errors": ["unreadable record: %s: %s" % (type(e).__name__, str(e)[:160])]}
            return prep, False
        _CACHE[key] = prep
        while len(_CACHE) > _CACHE_MAX:
            _CACHE.popitem(last=False)
        return prep, False


def _rules():
    from .intake import _load
    return _load()["rules"]


def clear_cache():
    with _LOCK:
        _CACHE.clear()


def _classify_prep_error(prep):
    e = prep.error
    reason = e.get("infeasible_reason", "")
    if e.get("intake_errors") is not None:
        errs = [str(x) for x in e["intake_errors"]]
        legacy = sum(1 for x in errs if "'plan_fee' is a required property" in x or "'qof' is a required property" in x)
        if legacy and legacy >= max(1, len(errs) // 2):
            return _err("ci_legacy_schema", CODES["ci_legacy_schema"], errs[:40], n_problems=len(errs))
        return _err("ci_invalid", CODES["ci_invalid"] + ": " + reason[:200], errs[:60], n_problems=len(errs))
    if e.get("move_errors") is not None:
        return _err("move_refused", reason, [str(x) for x in e["move_errors"]][:20])
    return _err("infeasible", reason)


# ------------------------------------------------------------------------------------------ reading proposals
def _normalise_weights(w, known, case_fold):
    """-> (weights or None, notes, warnings, error). `w` maps ticker -> number."""
    notes, warns = [], []
    out = {}
    folded = {k.upper(): k for k in known} if case_fold else {}
    for k, v in w.items():
        if not isinstance(k, str) or not k.strip():
            return None, notes, warns, _err("pi_invalid", "a weight has an empty or non-text product key: %r" % (k,))
        key = k.strip()
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            return None, notes, warns, _err("pi_invalid", "weight of %s is %r: it must be a number" % (key, v))
        if not math.isfinite(v):
            return None, notes, warns, _err("pi_invalid", "weight of %s is not finite" % key)
        if v < 0:
            return None, notes, warns, _err("pi_invalid", "weight of %s is negative (%g): a short position cannot be proposed" % (key, v))
        if key not in known and key != CASH:
            hit = folded.get(key.upper())
            if hit and hit != key:
                warns.append({"code": "ticker_case_folded", "message": "%r matched %r ignoring case" % (key, hit)})
                key = hit
        out[key] = out.get(key, 0.0) + float(v)
    unknown = sorted(k for k in out if k != CASH and k not in known)
    if unknown:
        return None, notes, warns, _err("pi_unknown_product", "not in the cost table (closed universe): %s" % ", ".join(unknown[:12]), unknown, unknown_products=unknown)
    dropped = sorted(k for k, v in out.items() if v <= 0)
    out = {k: v for k, v in out.items() if v > 0}
    if dropped:
        notes.append("zero weights ignored: %s" % ", ".join(dropped[:10]))
    tot = sum(out.values())
    if tot <= 0:
        return None, notes, warns, _err("pi_invalid", "the weights are all zero or the proposal is empty")
    return out, notes, warns, None


def _sum_warning(total):
    """say what the engine did when the weights do not add to 1: it always rescales, so the caller must hear about it"""
    if abs(total - 1.0) <= 1e-6:
        return None
    if abs(total - 100.0) <= 0.5:
        msg = "the weights add to %.4f: read as PERCENT and scaled to 1" % total
    elif 0.5 <= total < 0.98:
        msg = "the weights add to %.4f, not 1: scaled up to 1. If the missing %.1f%% is cash, send it as `cash_weight`" % (total, 100 * (1 - total))
    elif 1.02 < total <= 1.5:
        msg = "the weights add to %.4f, more than 1: scaled down to 1" % total
    else:
        msg = "the weights add to %.6g: scaled to 1 (the engine uses the PROPORTIONS only; dollars or percent are fine, a wrong sum is flagged)" % total
    return {"code": "weights_rescaled", "message": msg, "received_sum": total}


def _read_pi(pi, prep, case_fold):
    """one proposal -> {weights, warnings, notes, fidelity} or {error}"""
    known = prep.cost.prod
    if not isinstance(pi, dict):
        return {"error": _err("pi_invalid", "a proposal must be a JSON object ({\"weights\": {...}} or a CI-schema portfolio record), got %s" % type(pi).__name__)}
    warns, notes, fidelity = [], [], None
    account_dollars = None
    if "weights" in pi:
        w = pi["weights"]
        if not isinstance(w, dict):
            return {"error": _err("pi_invalid", "`weights` must be an object {ticker: number}, got %s" % type(w).__name__)}
        raw = dict(w)
        cw = pi.get("cash_weight")
        if cw is not None:
            if isinstance(cw, bool) or not isinstance(cw, (int, float)) or not math.isfinite(cw) or cw < 0:
                return {"error": _err("pi_invalid", "`cash_weight` must be a finite number >= 0, got %r" % (cw,))}
            raw[CASH] = raw.get(CASH, 0.0) + float(cw)
        extra = sorted(set(pi) - {"weights", "cash_weight", "annuity", "moves", "label", "pi_id", "plan_weights"})
        if extra:
            warns.append({"code": "pi_keys_ignored", "message": "unknown keys in the proposal were ignored: %s" % extra})
    elif "accounts" in pi:
        try:
            wr, info = weights_from_record(prep, prep.ci, pi)
        except (KeyError, TypeError, ValueError) as e:
            return {"error": _err("pi_invalid", "the portfolio record could not be read (%s: %s): it must follow the CI schema" % (type(e).__name__, e))}
        if wr is None:
            return {"error": _err("pi_invalid", "the portfolio record holds nothing the engine can trade (annuities, employer plans not rolled over and held-away accounts are outside the weight base)")}
        raw = dict(wr["weights"])
        wr_accounts = info["account_weights"]
        mr = getattr(prep, "moves_result", None)
        rmds = [m for m in (getattr(mr, "applied", None) or []) if m.get("type") == "rmd"]
        if rmds and getattr(prep.cfg, "placement", "household") == "follow_record":                        #  (D174): the record does not show the withdrawal the engine makes
            wr_accounts, placed = place_required_withdrawals(wr_accounts, rmds, {a.aid for a in prep.state.accounts})
            if placed:
                account_dollars = wr_accounts
                raw = {}
                for d in wr_accounts.values():
                    for k_, v_ in d.items():
                        raw[k_] = raw.get(k_, 0.0) + v_
                warns.append({"code": "pi_rmd_cash_placed", "message": "required withdrawal(s) the proposal does not show: %s. With follow_record the same dollars were moved inside the proposal's figures, and the cash is to be invested in the mix named. This is an assumption (D174), not the proposal's own choice, and it was not chosen for tax" % "; ".join(
                    "$%s from %s, cash in %s, invested in the proposed mix of %s" % (format(m["amount_usd"], ",.2f"), m["from"], m["to"], m["mix_of"]) for m in placed), "placed": placed})
        fidelity = {k: info[k] for k in ("priced_faithfully", "base_value_ratio", "ci_base_value", "pi_base_value", "pi_annuity_value", "pi_unidentified_value", "ci_out_of_base", "pi_new_accounts") if k in info}
        notes.append("a portfolio RECORD was read as proportions of the products held in the accounts the engine may trade (placement is chosen by the engine)")
        if info.get("pi_annuity_value"):
            warns.append({"code": "pi_annuities_not_weights", "message": "the record holds $%.2f in annuities: annuities are moves (exchange / purchase) and kept contracts stay outside the weight base, so they are not in the weights" % info["pi_annuity_value"]})
        if not info.get("priced_faithfully"):
            warns.append({"code": "pi_not_faithful", "message": "the record's base value is %.1f%% of the client's (ratio %s): money crosses the engine's base (cash deployed from a bank account, a new account...): the answer prices the WEIGHTS over the base only" % (100 * info["base_value_ratio"], info["base_value_ratio"])})
    elif "plan_weights" in pi:                                                   # D134: only the employer plans change: the weight base keeps what it holds
        raw = {}
        for l in prep.state.lots:
            raw[l.sym] = raw.get(l.sym, 0.0) + l.v
        tot0 = sum(v for v in raw.values() if v > 0) or 1.0
        raw = {k: v / tot0 for k, v in raw.items() if v > 0}
        notes.append("no `weights`: the accounts of the weight base keep what they hold (their current proportions); only the plans in `plan_weights` are rebalanced")
    else:
        return {"error": _err("pi_invalid", "a proposal needs `weights` (an object {ticker: number}), `accounts` (a CI-schema portfolio record) or `plan_weights` ({plan account id: {ticker: number}})")}
    w, n2, w2, err = _normalise_weights(raw, known, case_fold)
    if err:
        return {"error": err, "warnings": warns + w2}
    total = sum(w.values())
    sw = _sum_warning(total) if fidelity is None else None                    #: a RECORD's weights are its dollars by construction: no "weights add to..." warning
    if sw:
        w2.append(sw)
    out_weights = {"weights": w}
    if fidelity is not None and getattr(prep.cfg, "placement", "household") == "follow_record":          #: only for a portfolio RECORD; a weight vector names no accounts
        per_account = {}
        for aid, d in wr_accounts.items():
            got, _n, _w, err = _normalise_weights(d, known, case_fold) if d else ({}, None, None, None)
            if err:
                return {"error": err, "warnings": warns + w2}
            per_account[aid] = got
        out_weights["account_weights"] = per_account
        notes = [x.replace("(placement is chosen by the engine)", "(placement=follow_record: each account's own mix is followed)") for x in notes]
    return {"weights": out_weights, "warnings": warns + w2, "notes": notes + n2, "fidelity": fidelity, "received_sum": total, "account_dollars": account_dollars}


# ------------------------------------------------------------------------------------------ summaries
def _summary(r, prep, weights):
    s = {"status": r["status"]}
    if r["status"] not in ("ok", "check_failed"):
        return s
    lots = {l.lid: l.sym for l in prep.state.lots}
    by_prod, tax, cats = {}, 0.0, {}
    for x in list(r["ledger"]) + list((r.get("moves") or {}).get("ledger", [])):
        c = x["category"]
        if c == "flag":
            continue
        cats[c] = cats.get(c, 0.0) + x["amount_usd"]                      # the moves' lines too: the categories add up to the grand total
        if c.startswith("tax_"):
            tax += x["amount_usd"]
            continue
        scope = x.get("scope") or ""
        tail = scope.split("/", 1)[-1]
        sym = lots.get(tail) or lots.get(scope) or (tail if tail in prep.cost.prod or tail == CASH else None)
        key = sym or "(account or contract level)"
        by_prod[key] = by_prod.get(key, 0.0) + x["amount_usd"]
    base_value = r.get("weights_base_value") or (sum(l.v for l in prep.state.lots) - prep.state.outflow_total)          # the engine's own figure: on a surrender branch the contract's proceeds are in the base
    sells = sum((r["plan"].get("sells") or {}).values())
    buys = sum(v for v in (r["plan"].get("buys") or {}).values() if v > 0)
    s.update({"grand_total_cost": r["grand_total_cost"], "weights_cost": r["total_one_off_cost"], "moves_cost": r["moves_cost"], "grand_cost_fraction_of_base": (r["grand_total_cost"] / base_value) if base_value > 0 else None, "weights_cost_fraction_of_base": r["cost_pct_of_base"], "base_value": round(base_value, 2),
              "net_value_after_costs": r["net_value_after_costs"], "kept_annuity_value": r["kept_annuity_value"], "value_incl_kept_annuities": r["value_incl_kept_annuities"], "tax_total": round(tax, 2),
              "cost_by_category": {k: round(v, 2) for k, v in sorted(cats.items()) if abs(v) > 0.005}, "non_tax_cost_by_product": {k: round(v, 2) for k, v in sorted(by_prod.items(), key=lambda kv: -abs(kv[1])) if abs(v) > 0.005},
              "sold_total": round(sells, 2), "bought_total": round(buys, 2), "dollars_by_product": {k: round(v, 2) for k, v in r["dollars_by_product"].items() if v > 0.005}, "n_flags": len(r.get("flags") or []), "time_limited": any("time limit/budget" in f for f in (r.get("flags") or [])),
              "annuity_branch": r.get("annuity_branch"), "irmaa_info": r.get("irmaa_info"), "value_given_up": r.get("value_given_up") or [], "interim_range": r.get("interim_range") or []})
    if "band_grand_range" in r:
        s["band"] = {"min": r["band_grand_range"].get("min"), "max": r["band_grand_range"].get("max"), "plan_flips_across_band": r.get("plan_flips_across_band")}
    return s


def _verification(prep, weights, r, annuity):
    try:
        from .verify import verify
        v = verify(prep, weights, r, annuity=annuity)
        return {"ok": bool(v["ok"]), "n_ok": v["n_ok"], "n_total": v["n_total"], "failed": [c["id"] + ": " + c["title"] for c in v["checks"] if not c["ok"]][:10], "failed_rows": [{"id": c["id"], "rows": [r for r in (c.get("rows") or []) if not r.get("ok", True)][:6]} for c in v["checks"] if not c["ok"]][:4], "seconds": v["seconds"],
                "what": "a second, independent implementation re-derives surrender, fees, tax, cash identity and wealth from the raw data and the plan (`verify.py`, decision D123)"}
    except Exception as e:                                                       # a verifier crash is reported, never hidden and never fatal
        return {"ok": False, "error": "%s: %s" % (type(e).__name__, str(e)[:160])}


# ------------------------------------------------------------------------------------------ follow-through (, D174)
def _completion_check(res, pi, ci, ci_after, post_positions, inp, options):
    """options.min_completion: a portfolio record whose asked change the plan makes only in part is NOT trusted. The check adds no trade and changes no cost."""
    minimum = options.get("min_completion")
    if minimum is None or res.get("status") != "ok" or not (isinstance(pi, dict) and "accounts" in pi):
        return
    try:
        done = completion(ci, ci_after, pi, post_positions, inp, float(minimum))
    except Exception as e:                                                       # what cannot be measured is not trusted blind
        done = {"share": None, "minimum": float(minimum), "met": False, "error": "%s: %s" % (type(e).__name__, str(e)[:160])}
    res["pi_completion"] = done
    if res.get("summary") is not None:
        res["summary"]["completion_share"] = done.get("share")
    if not done["met"]:
        res["trusted"] = False
        what = "the check could not be made (%s)" % done["error"] if done.get("error") else "the plan makes %.1f%% of the change the proposal asks for ($%s of $%s); the minimum is %.0f%%. Largest not made: %s" % (
            100 * done["share"], format(done["made_usd"], ",.2f"), format(done["asked_usd"], ",.2f"), 100 * done["minimum"],
            "; ".join("%s %s asked %s, made %s" % (x["where"], x["product"], format(x["asked_usd"], "+,.0f"), format(x["made_usd"], "+,.0f")) for x in done["largest_not_made"][:3]))
        res["warnings"].append({"code": "pi_partly_carried_out", "message": "%s. The cost shown is the cost of the partial plan, not of this proposal" % what, "completion_share": done.get("share")})


# ------------------------------------------------------------------------------------------ in-plan rebalance (D134)
def _empty_base(prep):
    """the client was read and its moves applied, but nothing is in the weight base (all the money is in employer plans kept, annuities, held-away accounts)"""
    return bool(prep.error) and prep.error.get("infeasible_reason") == "nothing movable in the CI" and prep.moves_result is not None


def _plan_targets(pi, ci_after, base_ids, prep, case_fold):
    """-> ({plan account id: {ticker: weight}}, error). From `plan_weights`, or from a PI record whose employer plans (outside the base) hold different funds."""
    if not isinstance(pi, dict):
        return {}, None
    if "plan_weights" in pi:
        pw = pi["plan_weights"]
        if not isinstance(pw, dict) or not pw:
            return None, _err("pi_invalid", "`plan_weights` must be a non-empty object {plan account id: {ticker: number}}")
        folded = {k.upper(): k for k in prep.cost.prod} if case_fold else {}
        plans = {a["account_id"]: a for a in ci_after["accounts"]}
        out = {}
        for aid, w in pw.items():
            if not isinstance(w, dict) or not w:
                return None, _err("pi_invalid", "plan_weights[%r] must be a non-empty object {ticker: number}" % (aid,))
            if aid in base_ids:
                return None, _err("pi_invalid", "account %s is in the weight base (rolled over, or not an employer plan): its money follows `weights`, not `plan_weights`" % aid)
            held = held_by_ticker(plans[aid]) if aid in plans else {}
            ww = {}
            for k, v in w.items():
                if not isinstance(k, str) or not k.strip():
                    return None, _err("pi_invalid", "plan_weights[%r] has an empty product key" % (aid,))
                if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0:
                    return None, _err("pi_invalid", "plan_weights[%r][%r] is %r: it must be a finite number >= 0" % (aid, k, v))
                key = k.strip()
                if key not in prep.cost.prod and key != CASH and key not in held:
                    key = folded.get(key.upper(), key)
                ww[key] = ww.get(key, 0.0) + float(v)
            out[aid] = ww
        return out, None
    if "accounts" in pi:
        try:
            return targets_from_record(ci_after, pi, base_ids), None
        except (KeyError, TypeError, ValueError, AttributeError) as e:
            return None, _err("pi_invalid", "the portfolio record's employer plans could not be read (%s: %s)" % (type(e).__name__, e))
    return {}, None


def _merge_in_plan(res, r, inp, prep):
    """add the in-plan cost to the answer: the grand total, the categories and the values include it; `in_plan` shows every trade; the post-transition record holds the swapped plans"""
    if r is not None:
        r["in_plan"] = inp
        r["ledger"] = list(r.get("ledger") or []) + inp["ledger"]
        r["flags"] = list(r.get("flags") or []) + inp["flags"]
        if isinstance(r.get("post_transition_record"), dict):
            apply_to_record(r["post_transition_record"], inp, prep.cost, _val_date(prep))
    s = res.get("summary")
    if s and "grand_total_cost" in s:
        c = inp["cost"]
        s["weights_and_moves_cost"] = s["grand_total_cost"]
        s["in_plan_cost"] = c
        s["grand_total_cost"] = round(s["grand_total_cost"] + c, 2)
        for k in ("net_value_after_costs", "value_incl_kept_annuities"):
            if s.get(k) is not None:
                s[k] = round(s[k] - c, 2)
        cats = s.get("cost_by_category") or {}
        for x in inp["ledger"]:
            cats[x["category"]] = round(cats.get(x["category"], 0.0) + x["amount_usd"], 2)
        s["cost_by_category"] = cats
        s["in_plan"] = [{k: a[k] for k in ("account_id", "value_before", "value_after", "cost", "sold_total", "bought_total", "holdings_after")} for a in inp["accounts"]]
        if s.get("base_value"):
            s["grand_cost_fraction_of_base"] = s["grand_total_cost"] / s["base_value"]
        if s.get("band") and inp.get("band"):
            s["band"] = dict(s["band"], min=(s["band"].get("min") or 0.0) + inp["band"]["favours"], max=(s["band"].get("max") or 0.0) + inp["band"]["against"])
        s["n_flags"] = s.get("n_flags", 0) + len(inp["flags"])
    ok = all(all(v.values()) for v in (inp.get("checks") or {}).values())
    if not ok:
        res["trusted"] = False
        res["warnings"].append({"code": "verification_failed", "message": "the in-plan rebalance does not conserve the plan's money: do not use this number"})
    menu = {x["account_id"]: sorted(k for k in x["holdings_after"] if k != CASH and k not in x["holdings_before"]) for x in inp["accounts"] if not x["unchanged"]}
    menu = {k: v for k, v in menu.items() if v}
    if menu:                                                                   #  (issue 4): a fund the plan does not hold today may not be on its menu (menus are not in the data, M36): unverified, not blocked
        res["plan_menu_unverified"] = menu
        res["warnings"].append({"code": "plan_menu_unverified", "message": "the proposal buys funds that the plan does not hold today: %s. The plan's fund menu is not in the data (M36), so it is assumed they are available; confirm with the plan before relying on this proposal" % "; ".join("%s: %s" % (k, ", ".join(v)) for k, v in sorted(menu.items())), "plan_menu_unverified": menu})
    by_client = sorted(a["account_id"] for a in inp["accounts"] if not a["unchanged"] and a.get("executed_by") == "client")
    if by_client:                                                              #: a held-away plan changed by the proposal: priced, but the CLIENT places the trades
        res["held_away_plans_client_executes"] = by_client
        res["warnings"].append({"code": "held_away_plan_client_executes", "message": "employer plan(s) %s are held away (the firm does not hold them): the proposal's fund swaps inside them were priced in-plan as trades the CLIENT makes at the plan (option held_away_plans='refuse' refuses them instead)" % by_client,
                                "accounts": by_client})
    res["warnings"].append({"code": "in_plan_priced", "message": "funds swapped INSIDE employer plan(s) %s were priced in-plan: untaxed, exit charges + half-spread + a per-trade charge proxy; the plan's fund menu is assumed to hold every product bought (not in the data)" % [a["account_id"] for a in inp["accounts"] if not a["unchanged"]]})


def _val_date(prep):
    ci = prep.moves_result.ci_after if prep.moves_result is not None else prep.ci
    return ci["valuation_date"]


def _plan_only(res, inp, prep, options):
    """a client with nothing in the weight base: the answer is the in-plan rebalance (plus any move's cost)"""
    mr = prep.moves_result
    moves_cost = float(mr.nontax_cost + mr.tax["total"]) if mr is not None else 0.0
    plan_value = sum(a["value_before"] for a in inp["accounts"])
    r = {"status": "ok", "grand_total_cost": round(moves_cost, 2), "total_one_off_cost": 0.0, "moves_cost": round(moves_cost, 2), "ledger": [], "flags": list(getattr(mr, "flags", []) or []),
         "plan": {"sells": {}, "buys": {}}, "note": "nothing is in the weight base: the plan(s) are rebalanced inside themselves; no other account trades"}
    res["status"] = "ok"
    res["summary"] = {"status": "ok", "grand_total_cost": round(moves_cost, 2), "weights_cost": 0.0, "moves_cost": round(moves_cost, 2), "base_value": 0.0, "grand_cost_fraction_of_base": None,
                      "weights_cost_fraction_of_base": None, "net_value_after_costs": None, "kept_annuity_value": None, "value_incl_kept_annuities": None, "tax_total": round(float(mr.tax["total"]) if mr is not None else 0.0, 2),
                      "cost_by_category": {}, "non_tax_cost_by_product": {}, "sold_total": 0.0, "bought_total": 0.0, "dollars_by_product": {}, "n_flags": len(r["flags"]), "time_limited": False, "annuity_branch": None}
    res["verification"] = {"ok": True, "what": "in-plan only: the plan's money is conserved (sold - bought = cost) and no tax arises; the weights-stage verifier has nothing to check"}
    res["trusted"] = True
    _merge_in_plan(res, r, inp, prep)
    if options.get("record"):                                                  # the record of a client with nothing in the weight base: the CI (after its moves) with the plans swapped (after the merge: written once)
        ci_after = mr.ci_after if mr is not None else prep.ci
        r["post_transition_record"] = apply_to_record(copy.deepcopy(ci_after), inp, prep.cost, _val_date(prep), fresh=True)
    res["summary"]["in_plan_value"] = round(plan_value, 2)
    res["summary"]["grand_cost_fraction_of_plans"] = (res["summary"]["grand_total_cost"] / plan_value) if plan_value > 0 else None
    res["result"] = None if options.get("detail") == "summary" else r
    return res


# ------------------------------------------------------------------------------------------ describe
def describe(request):
    """what the engine will trade for this client, and what it will not. Cheap (one prepare, cached)."""
    t0 = time.time()
    rid = request.get("request_id") if isinstance(request, dict) else None
    try:
        if not isinstance(request, dict):
            return _fail(None, "bad_request", "the request must be a JSON object")
        warnings = []
        ci, err = _resolve_ci(request, warnings)
        if err:
            return _fail(rid, err["code"], err["message"], warnings=warnings, t0=t0)
        persona, err, src = _resolve_persona(request, ci, warnings)
        if err:
            return _fail(rid, err["code"], err["message"], warnings=warnings, t0=t0)
        _warn_rmd_persona_age(persona, warnings)
        cfg, mode, err = _config(request.get("options") or {}, warnings)
        if err:
            return _fail(rid, err["code"], err["message"], warnings=warnings, t0=t0)
        moves, err = _check_moves(request.get("moves"))
        if err:
            return _fail(rid, err["code"], err["message"], warnings=warnings, t0=t0)
        prep, _ = _prepared(ci, persona, moves, cfg, mode)
        if prep.error and not _empty_base(prep):
            e = _classify_prep_error(prep)
            return _fail(rid, e["code"], e["message"], e.get("details"), warnings, t0)
        st = prep.state
        if st is None:
            warnings.append({"code": "empty_weight_base", "message": "nothing is in the weight base: `weights` cannot be priced for this client; employer plans can be rebalanced inside themselves with `plan_weights`, or moved with a rollover"})
        accounts = [{"account_id": a.aid, "type": a.typ, "tax_bucket": a.bucket, "value": round(sum(l.v for l in st.lots if l.acct == i), 2)} for i, a in enumerate(st.accounts)] if st is not None else []
        base_ids = {a.aid for a in st.accounts} if st is not None else set()
        out_of_base = [{"account_id": a["account_id"], "type": a["account_type"], "value": a.get("value"), "reason": _why_out(a)} for a in prep.moves_result.ci_after["accounts"] if a["account_id"] not in base_ids]
        ci_after = prep.moves_result.ci_after
        plans = [{"account_id": a["account_id"], "type": a["account_type"], "value": a.get("value"), "holdings": {k: round(v, 2) for k, v in held_by_ticker(a).items()}}
                 for a in ci_after["accounts"] if a["account_type"] in PLAN_TYPES and a["account_id"] not in base_ids and a.get("scope") == "in_scope"]
        return {"api_version": API_VERSION, "request_id": rid, "status": "ok", "error": None, "warnings": warnings, "versions": _versions(), "results": [],
                "client": _client(ci, persona, src),
                "weight_base": {"explanation": "weights apply to the money in these accounts only; the engine decides which account holds what", "value": round(sum(l.v for l in st.lots) - st.outflow_total, 2) if st is not None else 0.0, "accounts": accounts},
                "in_plan_accounts": {"explanation": "employer plans kept by the client: send `plan_weights` {account id: {ticker: weight}} to swap funds inside them (untaxed, priced in-plan, D134)", "accounts": plans},
                "out_of_base": out_of_base, "out_of_base_items": [dict(x) for x in st.out_of_base] if st is not None else [],
                "tradable_tickers": sorted(k for k in prep.cost.prod if prep.cost.tradable_in_sam(k)) + [CASH], "not_tradable_tickers": sorted(k for k in prep.cost.prod if not prep.cost.tradable_in_sam(k)), "surrenderable_annuities": surrenderable_annuities(prep), "blocked_annuities": blocked_annuities(prep),
                "move_candidates": _move_candidates(ci_after, base_ids), "intake_notes": list(prep.intake_notes)[:40], "seconds": round(time.time() - t0, 3)}
    except Exception as e:
        return _internal(rid, e, t0)


def _why_out(a):
    if a["account_type"] in PLAN_TYPES:
        return "employer plan: outside the weight base; swap funds inside it with `plan_weights` (in-plan, untaxed) or move it with a rollover"
    if a["account_type"] in ("annuity_qualified", "annuity_nonqualified"):
        return "annuity contract: a move (exchange / purchase) or a branch (surrender), not a weight"
    if a.get("scope") != "in_scope":
        return "out of scope (%s)" % a.get("scope")
    if a.get("custodian_other_firm"):
        return "held at another firm"
    return "not transferable or not tradable by the engine"


def _move_candidates(ci, base_ids):
    """accounts a move could name (the engine still refuses an illegal one with a reason)"""
    c = {"rollover": [], "roth_conversion": [], "annuity_exchange": [], "annuity_purchase_from": [], "cash_transfer_from": [], "cash_transfer_to": []}
    for a in ci["accounts"]:
        t = a["account_type"]
        if t in PLAN_TYPES:
            c["rollover"].append(a["account_id"])
        if t in ("traditional_ira", "rollover_ira", "sep_ira", "simple_ira"):
            c["roth_conversion"].append(a["account_id"])
        if t == "bank_deposit":
            c["cash_transfer_from"].append(a["account_id"])
        if t == "taxable_brokerage":
            c["cash_transfer_to"].append(a["account_id"])
            c["annuity_purchase_from"].append(a["account_id"])
        for h in a["holdings"]:
            if h["product_type"] in ANNUITY_TYPES:
                c["annuity_exchange"].append(h["holding_id"])
    return c


def _client(ci, persona, src):
    h = persona.get("household") or {}
    return {"ci_id": ci.get("ci_id"), "persona_id": persona.get("persona_id"), "persona_source": src, "valuation_date": ci.get("valuation_date"), "tax_year": ci.get("tax_year"), "total_value": ci.get("total_value"),
            "state": h.get("state"), "filing_status": h.get("filing_status"), "n_accounts": len(ci.get("accounts") or [])}


def _internal(rid, e, t0):
    tb = traceback.extract_tb(e.__traceback__)
    where = "%s:%s" % (os.path.basename(tb[-1].filename), tb[-1].lineno) if tb else "?"
    return _fail(rid, "internal_error", "%s: %s" % (type(e).__name__, str(e)[:240]), None, None, t0, where=where, trace_id=_digest(str(e), where))


# ------------------------------------------------------------------------------------------ price
def price(request):
    """price one or many proposals for one client. Never raises. See the module docstring and docs/15_OPTIMISER_HANDOVER.md."""
    t0 = time.time()
    rid = request.get("request_id") if isinstance(request, dict) else None
    try:
        return _price(request, t0, rid)
    except Exception as e:                                                        # the optimiser's loop must never see a traceback
        return _internal(rid, e, t0)


def _price(req, t0, rid):
    if not isinstance(req, dict):
        return _fail(None, "bad_request", "the request must be a JSON object, got %s" % type(req).__name__, t0=t0)
    warnings = []
    extra = sorted(set(req) - REQUEST_KEYS)
    if extra:
        warnings.append({"code": "request_keys_ignored", "message": "unknown top-level keys were ignored: %s" % extra})
    if req.get("api_version") not in (None, API_VERSION, "1"):
        return _fail(rid, "bad_request", "this engine speaks api_version %s, the request says %r" % (API_VERSION, req.get("api_version")), warnings=warnings, t0=t0)
    options = req.get("options") or {}
    if not isinstance(options, dict):
        return _fail(rid, "bad_request", "`options` must be an object", warnings=warnings, t0=t0)
    unknown_opts = sorted(set(options) - set(OPTION_KEYS))
    if unknown_opts:
        return _fail(rid, "bad_request", "unknown options %s; allowed: %s" % (unknown_opts, sorted(OPTION_KEYS)), warnings=warnings, t0=t0)
    for k in ("bands", "record", "verify", "upgrade_legacy_ci", "case_fold", "placement_check"):
        if k in options and not isinstance(options[k], bool):
            return _fail(rid, "bad_request", "options.%s must be true or false" % k, warnings=warnings, t0=t0)
    mc = options.get("min_completion")
    if mc is not None and (isinstance(mc, bool) or not isinstance(mc, (int, float)) or not math.isfinite(mc) or not 0 < mc <= 1):
        return _fail(rid, "bad_request", "options.min_completion must be a number above 0 and at most 1", warnings=warnings, t0=t0)
    if options.get("held_away_plans", "client_executes") not in ("client_executes", "refuse"):
        return _fail(rid, "bad_request", "options.held_away_plans must be client_executes or refuse", warnings=warnings, t0=t0)
    if options.get("detail", "full") not in ("full", "summary"):
        return _fail(rid, "bad_request", "options.detail must be full or summary", warnings=warnings, t0=t0)
    ms = options.get("max_seconds")
    if ms is not None and (isinstance(ms, bool) or not isinstance(ms, (int, float)) or not math.isfinite(ms) or ms <= 0):
        return _fail(rid, "bad_request", "options.max_seconds must be a positive number", warnings=warnings, t0=t0)

    ci, err = _resolve_ci(req, warnings)
    if err:
        return _fail(rid, err["code"], err["message"], warnings=warnings, t0=t0)
    persona, err, src = _resolve_persona(req, ci, warnings)
    if err:
        return _fail(rid, err["code"], err["message"], err.get("details"), warnings, t0)
    _warn_rmd_persona_age(persona, warnings)
    cfg, mode, err = _config(options, warnings)
    if err:
        return _fail(rid, err["code"], err["message"], warnings=warnings, t0=t0)
    moves, err = _check_moves(req.get("moves"))
    if err:
        return _fail(rid, err["code"], err["message"], warnings=warnings, t0=t0)

    if "pis" in req and "pi" in req:
        return _fail(rid, "bad_request", "send `pi` (one proposal) or `pis` (a list), not both", warnings=warnings, t0=t0)
    if "pis" in req:
        pis = req["pis"]
        if not isinstance(pis, list) or not pis:
            return _fail(rid, "pi_invalid", "`pis` must be a non-empty list of proposals", warnings=warnings, t0=t0)
        if len(pis) > 500:
            return _fail(rid, "bad_request", "at most 500 proposals per request (got %d)" % len(pis), warnings=warnings, t0=t0)
    elif "pi" in req:
        pis = [req["pi"]]
    else:
        return _fail(rid, "pi_missing", CODES["pi_missing"], warnings=warnings, t0=t0)

    case_fold = options.get("case_fold", True)
    with _LOCK:
        prep, cached = _prepared(ci, persona, moves, cfg, mode)
        if prep.error and not _empty_base(prep):                                  # an empty weight base is priced per proposal: it may still rebalance inside a plan (D134)
            e = _classify_prep_error(prep)
            return _fail(rid, e["code"], e["message"], e.get("details"), warnings, t0, **{k: v for k, v in e.items() if k not in ("code", "message", "details")})
        if getattr(prep, "cross_warnings", None):
            warnings.append({"code": "ci_persona_inconsistent", "message": "the CI and the household do not agree on: %s. Priced anyway: the tax uses the household sent, the trades use the CI" % "; ".join(prep.cross_warnings[:6])})
        results = []
        for i, pi in enumerate(pis):
            results.append(_price_one(i, pi, prep, cfg, mode, req, options, moves, ci, persona, case_fold, t0))
    n_ok = sum(1 for r in results if r["status"] == "ok")
    status = "ok" if n_ok == len(results) else ("partial" if n_ok else "error")
    counter = [0]
    out = {"api_version": API_VERSION, "request_id": rid, "status": status, "error": None, "client": _client(ci, persona, src), "n_proposals": len(results), "n_priced": n_ok,
           "prepared_from_cache": cached, "results": results, "warnings": warnings, "versions": _versions(), "seconds": round(time.time() - t0, 3)}
    if status == "error":
        codes = [(r.get("error") or {}).get("code") for r in results]
        out["error"] = _err(codes[0] if len(set(codes)) == 1 and codes[0] else "pi_invalid", "no proposal could be priced: see results[].error" if len(results) > 1 else (results[0].get("error") or {}).get("message", "the proposal could not be priced"))
    out = _clean(out, counter)
    if counter[0]:
        out["warnings"].append({"code": "non_finite_values_nulled", "message": "%d value(s) in the output were not finite or not plain JSON and were set to null / text" % counter[0]})
    return out


def _price_one(i, pi, prep, cfg, mode, req, options, moves, ci, persona, case_fold, t0):
    res = {"index": i, "label": (pi.get("label") or pi.get("pi_id")) if isinstance(pi, dict) else None, "status": "refused", "error": None, "warnings": [], "summary": None, "verification": None, "trusted": False, "result": None}
    if options.get("max_seconds") and time.time() - t0 > options["max_seconds"]:
        res.update(status="skipped", error=_err("deadline", CODES["deadline"]))
        return res
    own_moves = None
    if isinstance(pi, dict) and pi.get("moves") is not None:
        own_moves, err = _check_moves(pi["moves"])
        if err:
            res["error"] = err
            return res
        try:
            prep, _ = _prepared(ci, persona, own_moves, cfg, mode)
        except Exception as e:
            res.update(status="error", error=_err("internal_error", "%s: %s" % (type(e).__name__, str(e)[:200])))
            return res
        if prep.error and not _empty_base(prep):
            res["error"] = _classify_prep_error(prep)
            res["status"] = "infeasible" if res["error"]["code"] in ("infeasible", "move_refused") else "refused"
            return res
        res["warnings"].append({"code": "own_moves", "message": "this proposal carries its own moves %s: priced against that moved client" % [m.get("type") for m in own_moves]})
    ci_after = prep.moves_result.ci_after if prep.moves_result is not None else prep.ci
    base_ids = {a.aid for a in prep.state.accounts} if prep.state is not None else set()
    targets, terr = _plan_targets(pi, ci_after, base_ids, prep, case_fold)
    if terr:
        res["error"] = terr
        return res
    inp = None
    if targets:
        try:
            inp = price_plans(ci_after, targets, prep.cost, cfg.scenario, ci_after["valuation_date"], options.get("held_away_plans", "client_executes"))
        except InPlanError as e:
            res["error"] = _err(e.code, str(e), e.reasons, **({"unknown_products": e.products} if e.products else {}))
            res["status"] = "infeasible" if e.code == "infeasible" else "refused"
            return res
        if options.get("bands"):
            inp["band"] = {s: price_plans(ci_after, targets, prep.cost, s, ci_after["valuation_date"], options.get("held_away_plans", "client_executes"))["cost"] for s in ("favours", "base", "against")}
    if prep.state is None:                                                     # nothing in the weight base (all the money is in employer plans / annuities kept)
        if not inp:
            res["status"] = "infeasible"
            res["error"] = _err("infeasible", "nothing movable in the CI: every account is outside the weight base (employer plans kept, annuities, held-away...). To swap funds inside an employer plan send "
                                "`plan_weights` {plan account id: {ticker: weight}} or a PI record that changes the plan's holdings; to move a plan send a `rollover` move")
            return res
        out = _plan_only(res, inp, prep, options)
        _completion_check(out, pi, ci, ci_after, {}, inp, options)
        return out
    rd = _read_pi(pi, prep, case_fold)
    res["warnings"] += rd.get("warnings", [])
    if "error" in rd:
        res["error"] = rd["error"]
        res["status"] = "refused"
        return res
    weights = rd["weights"]
    annuity = (pi.get("annuity") if isinstance(pi, dict) and pi.get("annuity") is not None else req.get("annuity"))
    if annuity is not None and not (isinstance(annuity, (str, list, dict))):
        res["error"] = _err("bad_request", "`annuity` must be 'keep', 'surrender_all', a list of holding ids or {holding_id: bool}")
        return res
    if isinstance(annuity, str) and annuity not in ("keep", "surrender_all"):
        res["error"] = _err("bad_request", "`annuity` as text must be 'keep' or 'surrender_all', got %r" % annuity)
        return res
    kw = {"bands": bool(options.get("bands")), "record": bool(options.get("record")), "annuity": annuity}
    try:
        r = cost(prep, weights, **kw)                                           # max_accuracy mode is already in `cfg` (the deep layers)
    except Exception as e:
        tb = traceback.extract_tb(e.__traceback__)
        res.update(status="error", error=_err("internal_error", "%s: %s" % (type(e).__name__, str(e)[:240]), where="%s:%s" % (os.path.basename(tb[-1].filename), tb[-1].lineno) if tb else None))
        return res
    st = r["status"]
    res["status"] = st
    res["input_weights"] = {k: round(v / sum(weights["weights"].values()), 8) for k, v in weights["weights"].items()}
    if rd.get("received_sum") is not None:
        res["received_weight_sum"] = rd["received_sum"]
    if rd.get("fidelity"):
        res["pi_record_fidelity"] = rd["fidelity"]
    if st in ("infeasible", "solver_timeout"):
        code = "solver_timeout" if st == "solver_timeout" else ("move_refused" if "move refused" in str(r.get("infeasible_reason")) else "infeasible")
        res["error"] = _err(code, r.get("infeasible_reason", ""), None, flags=(r.get("flags") or [])[:20])
        return res
    res["summary"] = _summary(r, prep, weights)
    if st == "check_failed":
        res["error"] = _err("check_failed", CODES["check_failed"], [k for k, v in (r.get("checks") or {}).items() if v is False])
    ver = _verification(prep, weights, r, annuity) if (options.get("verify", True) and st == "ok") else None
    res["verification"] = ver
    res["trusted"] = bool(st == "ok" and (ver is None or ver["ok"]))
    if st == "ok" and isinstance(pi, dict) and "accounts" in pi and rd.get("fidelity") is not None and options.get("placement_check", True):
        try:
            pg = placement_gap(prep, pi, r.get("post_positions"), r.get("weights_base_value"), rd.get("account_dollars"))
        except (KeyError, TypeError, ValueError) as e:                           # a record that was read for its weights but cannot be compared is not trusted blind
            pg = {"placement_gap_usd": None, "placement_gap_by_account": {}, "placement_reproduced": False, "placement_error": "%s: %s" % (type(e).__name__, str(e)[:120])}
        res["pi_record_fidelity"].update(pg)
        res["summary"]["placement_gap_usd"] = pg["placement_gap_usd"]
        if not pg["placement_reproduced"]:
            res["pi_record_fidelity"]["priced_faithfully"] = False
            res["trusted"] = False
            res["warnings"].append({"code": "pi_placement_differs", "message": "the price is for the cheapest route to the record's HOUSEHOLD mix, not for the record's own placement: $%s would still have to change hands between products inside the accounts (%s). "
                                    "The cost is understated whenever the record's placement is worth something (a taxable gain, a spread, a ticket); do not use this number as the cost of this record" % (format(pg["placement_gap_usd"], ",.2f") if pg["placement_gap_usd"] is not None else "?", ", ".join("%s $%s" % (k_, format(v_, ",.0f")) for k_, v_ in sorted(pg["placement_gap_by_account"].items(), key=lambda kv: -kv[1])[:4]) or pg.get("placement_error", "no detail")),
                                    "placement_gap_usd": pg["placement_gap_usd"]})
    if inp:
        _merge_in_plan(res, r, inp, prep)
    elif any(a["account_type"] in PLAN_TYPES and a["account_id"] not in base_ids for a in ci_after["accounts"]):
        res["warnings"].append({"code": "plans_kept_unchanged", "message": "employer plan(s) %s are kept as they are (no `plan_weights`, no rollover): their funds are not traded and cost nothing here"
                                % sorted(a["account_id"] for a in ci_after["accounts"] if a["account_type"] in PLAN_TYPES and a["account_id"] not in base_ids)})
    _completion_check(res, pi, ci, ci_after, r.get("post_positions"), inp, options)
    if ver is not None and not ver["ok"]:
        res["warnings"].append({"code": "verification_failed", "message": "the independent verification disagrees with the engine on: %s: do not use this number" % (ver.get("failed") or ver.get("error"))})
    res["result"] = None if options.get("detail") == "summary" else r
    return res

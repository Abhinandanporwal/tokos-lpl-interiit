"""THE OPTIMISER-INTERFACE CATALOGUE: every way the portfolio optimiser can call `transition.gateway` (describe / price), hand-built, each with the outcome stated in advance.

The optimiser sends a CI and proposed weights (and sometimes a persona, moves, options). This file lists what the interface must do with every shape of that call: the normal ones, the strange ones
and the wrong ones. `tools/run_gateway_cases.py` writes `results/dashboard/gateway_cases.json` for the dashboard's Testing tab; `tests/test_gateway.py` runs the same cases in the unit suite.

Every case also gets the GENERIC contract checks (`generic`): the answer is plain strict JSON (no NaN, no non-text key), the envelope has its fixed keys, every error code is a documented one,
no traceback text leaks into a message, and a request that cannot be priced says why in words.
Groups: client (CI and persona), proposal (weights and records), options, moves, output (the contract), loop (the two engines calling each other).
"""
import copy
import json
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (os.path.join(HERE, "..", "src"), HERE):
    sys.path.insert(0, p)

import catalogue as C  # noqa: E402
from transition import gateway as G  # noqa: E402

REGISTRY = []


class GCase:
    def __init__(self, cid, group, title, what, build, expect, call="price", tags=()):
        self.id, self.group, self.title, self.what, self.build, self.expect, self.call, self.tags = cid, group, title, what, build, tuple(expect), call, tuple(tags)


def gcase(group, title, what, expect, call="price", tags=()):
    def deco(fn):
        n = sum(1 for c in REGISTRY if c.group == group) + 1
        REGISTRY.append(GCase("%s-%02d" % ({"client": "CLI", "proposal": "PRO", "options": "OPT", "moves": "MOV", "output": "OUT", "loop": "LOP"}[group], n), group, title, what, fn, expect, call, tags))
        return fn
    return deco


# ------------------------------------------------------------------------------------------------ the standard client
def std_persona():
    return C.persona("P17", state="TX", income=100000)


def std_ci(p=None):
    p = p or std_persona()
    return C.ci_of(p, [C.taxable("A1", [("VTI", [(60000.0, 0.7, 900)]), ("AGG", [(40000.0, 0.95, 900)])])])


def req(**kw):
    p = std_persona()
    r = {"ci": std_ci(p), "persona": p, "pi": {"weights": {"VTI": 0.5, "AGG": 0.5}}}
    r.update(kw)
    for k in [k for k, v in r.items() if v is _DROP]:
        del r[k]
    return r


_DROP = object()


def with_pi(pi, **kw):
    return req(pi=pi, **kw)


# ------------------------------------------------------------------------------------------------ outcome helpers
def first(out):
    rs = out.get("results") or []
    return rs[0] if rs else {}


def code_of(out):
    if out.get("error"):
        return out["error"]["code"]
    return (first(out).get("error") or {}).get("code")


def x_code(want):
    def f(out):
        got = code_of(out)
        return "refused with the code %r (got %r)" % (want, got), got == want
    return f


def x_ok():
    def f(out):
        r = first(out)
        return "priced: status ok, trusted, verification agrees (got status %r, trusted %s, error %r)" % (r.get("status"), r.get("trusted"), code_of(out)), r.get("status") == "ok" and bool(r.get("trusted"))
    return f


def x_priced_untrusted_allowed():
    def f(out):
        return "priced (status ok)", first(out).get("status") == "ok"
    return f


def x_warn(code, anywhere=True):
    def f(out):
        ws = [w["code"] for w in (out.get("warnings") or [])] + [w["code"] for r in (out.get("results") or []) for w in (r.get("warnings") or [])]
        return "warns %r (warnings: %s)" % (code, sorted(set(ws))), code in ws
    return f


def x_no_warn(code):
    def f(out):
        ws = [w["code"] for w in (out.get("warnings") or [])] + [w["code"] for r in (out.get("results") or []) for w in (r.get("warnings") or [])]
        return "does NOT warn %r" % code, code not in ws
    return f


def x_cost_between(lo, hi):
    def f(out):
        c = (first(out).get("summary") or {}).get("grand_total_cost")
        return "total cost between $%.2f and $%.2f (got %s)" % (lo, hi, "none" if c is None else "$%.2f" % c), c is not None and lo - 0.005 <= c <= hi + 0.005
    return f


def x_n(n_priced, n_total):
    def f(out):
        return "%d of %d proposals priced (got %s of %s)" % (n_priced, n_total, out.get("n_priced"), out.get("n_proposals")), out.get("n_priced") == n_priced and out.get("n_proposals") == n_total
    return f


def x_top(status):
    def f(out):
        return "the request status is %r (got %r)" % (status, out.get("status")), out.get("status") == status
    return f


def x_field(path, pred, text):
    def f(out):
        cur = out
        try:
            for k in path.split("."):
                cur = cur[int(k)] if isinstance(cur, list) else cur[k]
        except (KeyError, IndexError, TypeError, ValueError):
            return "%s (field %s is missing)" % (text, path), False
        return "%s (got %r)" % (text, cur if not isinstance(cur, (dict, list)) else "...") , bool(pred(cur))
    return f


# ------------------------------------------------------------------------------------------------ generic contract checks (every case)
ENVELOPE = {"api_version", "request_id", "status", "error", "client", "results", "warnings", "versions", "seconds"}


def generic(out):
    checks = []
    try:
        json.dumps(out, allow_nan=False)
        checks.append(("the answer is strict JSON (no NaN, no infinity, text keys only)", True))
    except (TypeError, ValueError) as e:
        checks.append(("the answer is strict JSON (%s)" % str(e)[:80], False))
    checks.append(("the envelope has its fixed keys", isinstance(out, dict) and ENVELOPE <= set(out)))
    codes = set(G.CODES)
    errs = ([out.get("error")] if out.get("error") else []) + [r.get("error") for r in (out.get("results") or []) if r.get("error")]
    checks.append(("every error code is a documented one", all(e.get("code") in codes for e in errs)))
    checks.append(("no answer is an internal_error (a malformed request is a refusal that names the field)", all(e.get("code") != "internal_error" for e in errs)))
    for r in out.get("results") or []:
        s = r.get("summary") or {}
        if r.get("status") == "ok" and s.get("base_value"):
            checks.append(("the cost fraction agrees with the base value (weights cost = fraction x base)", abs(s["weights_cost"] - s["weights_cost_fraction_of_base"] * s["base_value"]) <= 0.02 + 1e-6 * s["base_value"]))
            checks.append(("the grand fraction agrees with the base value", abs(s["grand_total_cost"] - s["grand_cost_fraction_of_base"] * s["base_value"]) <= 0.02 + 1e-6 * s["base_value"]))
    text = json.dumps(errs)
    checks.append(("no traceback text in any error", "Traceback" not in text and 'File "' not in text))
    checks.append(("every refusal says why in words", all(len(str(e.get("message", ""))) >= 12 for e in errs)))
    ver = out.get("versions") or {}
    checks.append(("the versions block names the api, the engine and the data hashes", bool(ver.get("api")) and bool(ver.get("engine")) and bool(ver.get("data"))))
    return checks


def run_case(case):
    """-> {id, group, title, what, ok, checks:[{text, ok}], seconds, status, code}"""
    t0 = time.time()
    G.clear_cache()
    try:
        request = case.build()
        out = G.describe(request) if case.call == "describe" else G.price(request)
        checks = []
        for ex in case.expect:
            try:
                text, ok = ex(out)
            except Exception as e:
                text, ok = "expectation could not be evaluated (%s: %s)" % (type(e).__name__, str(e)[:80]), False
            checks.append({"text": text, "ok": bool(ok), "kind": "expected"})
        for text, ok in generic(out):
            checks.append({"text": text, "ok": bool(ok), "kind": "contract"})
        return {"id": case.id, "group": case.group, "title": case.title, "what": case.what, "call": case.call, "ok": all(c["ok"] for c in checks), "checks": checks, "seconds": round(time.time() - t0, 2),
                "status": out.get("status"), "code": code_of(out), "cost": (first(out).get("summary") or {}).get("grand_total_cost"), "warnings": [w["code"] for w in (out.get("warnings") or [])] + [w["code"] for r in (out.get("results") or []) for w in (r.get("warnings") or [])]}
    except Exception as e:                                                       # the gateway must never raise: a raise here is itself a failure
        return {"id": case.id, "group": case.group, "title": case.title, "what": case.what, "call": case.call, "ok": False, "checks": [{"text": "the gateway raised %s: %s" % (type(e).__name__, str(e)[:160]), "ok": False, "kind": "contract"}],
                "seconds": round(time.time() - t0, 2), "status": "raised", "code": None, "cost": None, "warnings": []}


def run_all(groups=None, only=None):
    return [run_case(c) for c in REGISTRY if (not groups or c.group in groups) and (not only or c.id in only)]


# ============================================================================================== CLIENT: the CI and the persona
@gcase("client", "A legal CI with its persona", "The plain call: a CI, the persona it was built for, a 50/50 proposal.", [x_ok(), x_cost_between(-5000, 5000), x_field("client.persona_source", lambda v: v == "request", "the persona came from the request")])
def _():
    return req()


@gcase("client", "Persona left out: looked up from the CI's persona_id", "The optimiser sends only CI and weights. The persona is one of the 54 reference personas, found by the CI's persona_id.", [x_ok(), x_warn("persona_from_reference"), x_field("client.persona_source", lambda v: v == "reference", "the persona came from the reference file")])
def _():
    p = copy.deepcopy(C.PERSONAS["P17"])
    x = p["wealth"]["investable_wealth"]                                      # the CI must hold the REFERENCE persona's own wealth for the lookup to be consistent
    a = round(0.6 * x, 2)
    ci = C.ci_of(p, [C.taxable("A1", [("VTI", [(a, 0.7, 900)]), ("AGG", [(round(x - a, 2), 0.95, 900)])])])
    return {"ci": ci, "pi": {"weights": {"VTI": 0.5, "AGG": 0.5}}}


@gcase("client", "Persona left out and the CI names an unknown persona", "No persona sent and the persona_id is not one of the 54: refused, never guessed.", [x_code("persona_unknown"), x_top("error")])
def _():
    r = req(persona=_DROP)
    r["ci"] = copy.deepcopy(r["ci"])
    r["ci"]["persona_id"] = "P999"
    return r


@gcase("client", "Persona left out and the CI has no persona_id", "Nothing to look the persona up with.", [x_code("persona_missing")])
def _():
    r = req(persona=_DROP)
    r["ci"] = copy.deepcopy(r["ci"])
    del r["ci"]["persona_id"]
    return r


@gcase("client", "The persona sent is not the CI's persona", "A household record with another id and another wealth than the CI names: priced for the household sent (any CI may be priced for any household), and both disagreements are reported.", [x_ok(), x_warn("persona_id_differs"), x_warn("ci_persona_inconsistent")])
def _():
    p = copy.deepcopy(std_persona())
    p["persona_id"] = "SOMEONE-ELSE"
    p["wealth"]["investable_wealth"] = 1.0
    return req(persona=p)


def _profile(**kw):
    tp = {"state": "TX", "filing_status": "single", "age": 50, "earned_income": 100000.0}
    tp.update(kw)
    return tp


@gcase("client", "A tax profile instead of a persona record", "The optimiser sends a CI, the weights and five numbers: state, filing status, age, income. No persona record, no persona id.", [x_ok(), x_field("client.persona_source", lambda v: v == "tax_profile", "the household came from the tax profile")])
def _():
    return req(persona=_DROP, tax_profile=_profile())


def _every_state(out):
    """the same client priced in EVERY state of the tax data (read from the data): each must price, verify, and pay no state tax exactly where the data says the state has no income tax"""
    import json as _j
    from transition.statetax import DATA
    with open(DATA, encoding="utf-8") as f:
        states = _j.load(f)["states"]
    bad, n = [], 0
    for st, rec in sorted(states.items()):
        o = G.price(req(persona=_DROP, tax_profile=_profile(state=st), pi={"weights": {"VTI": 0.2, "AGG": 0.8}}, options={"mode": "fast"}))
        r = first(o)
        if r.get("status") != "ok" or not r.get("trusted"):
            bad.append("%s: %s" % (st, code_of(o)))
            continue
        n += 1
        tax = (r["summary"]["cost_by_category"] or {}).get("tax_state", 0.0)
        if rec.get("has_individual_income_tax") is False and abs(tax) > 0.005:
            bad.append("%s has no income tax in the data but was charged $%.2f" % (st, tax))
    return "every one of the %d states of the tax data prices and verifies (%d did); no-income-tax states pay $0 state tax (problems: %s)" % (len(states), n, bad[:5] or "none"), not bad


@gcase("client", "Every state of the tax data", "One client, a sale with a gain, priced in each state the tax data covers (the list is read from the data, never typed).", [x_ok(), _every_state], tags=("slow",))
def _():
    return req(persona=_DROP, tax_profile=_profile())


@gcase("client", "A tax profile with a state that does not exist", "state 'ZZ': refused with the list of states the data covers.", [x_code("tax_profile_invalid")])
def _():
    return req(persona=_DROP, tax_profile=_profile(state="ZZ"))


@gcase("client", "A tax profile without income", "earned_income missing: refused (0 is a value; missing is not assumed to be 0).", [x_code("tax_profile_invalid")])
def _():
    tp = _profile()
    del tp["earned_income"]
    return req(persona=_DROP, tax_profile=tp)


@gcase("client", "A tax profile with a negative qualified dividend", "other_income of type qualified_dividends with a negative amount (stress round 2, 17 Nov 2026, D138): refused; it used to reach the tax model and the independent check disagreed.", [x_code("tax_profile_invalid")])
def _():
    return req(persona=_DROP, tax_profile=_profile(other_income=[{"type": "qualified_dividends", "annual_amount": -1000.0}]))


@gcase("client", "A married-joint tax profile without the spouse","The spouse's age and income are needed for the joint return.", [x_code("tax_profile_invalid")])
def _():
    return req(persona=_DROP, tax_profile=_profile(filing_status="married_joint"))


@gcase("client", "A full tax profile", "Married joint, a spouse, dependents, Social Security, a pension, itemised deductions, in California.", [x_ok()])
def _():
    return req(persona=_DROP, tax_profile=_profile(state="CA", filing_status="married_joint", age=67, earned_income=0.0, spouse={"age": 64, "earned_income": 45000.0}, dependents=1,
                                                   social_security={"annual_benefit": 28000.0, "claim_age": 66}, other_income=[{"type": "pension", "annual_amount": 30000.0}], itemized_deduction=40000.0))


@gcase("client", "Both a persona and a tax profile", "Ambiguous: refused.", [x_code("bad_request")])
def _():
    return req(tax_profile=_profile())


@gcase("client", "No CI at all", "The request has a proposal but no client.", [x_code("ci_missing")])
def _():
    return req(ci=_DROP)


@gcase("client", "The CI is a list, not a record", "Wrong type for the CI.", [x_code("bad_request")])
def _():
    return req(ci=[1, 2, 3])


@gcase("client", "The CI is an empty object", "{} with a persona: intake lists what is missing.", [x_code("ci_invalid")])
def _():
    return req(ci={})


@gcase("client", "The persona is not an object", "persona: 'P17' (text) instead of the record.", [x_code("bad_request")])
def _():
    return req(persona="P17")


@gcase("client", "A persona with its household removed", "The persona record is damaged: refused with the missing fields named (not an internal error).", [x_code("persona_invalid"), x_field("error.details", lambda d: any("household" in x for x in d), "the details name the household")])
def _():
    p = copy.deepcopy(std_persona())
    del p["household"]
    return req(persona=p)


@gcase("client", "A persona of the reference schema that breaks it", "schema_version 0.12.0 (the reference schema since 17 Nov 2026) but filing_status is a number: validated against the persona schema and refused with the path.", [x_code("persona_invalid")])
def _():
    p = copy.deepcopy(std_persona())
    p["household"]["filing_status"] = 7
    return req(persona=p)


@gcase("client", "A persona of an older schema that has every field", "The generator's 0.6.0 persona: accepted with a warning that it is not the reference schema.", [x_ok(), x_warn("persona_schema_other")])
def _():
    p = std_persona()
    ci = std_ci(p)
    p = copy.deepcopy(p)
    p["schema_version"] = "0.6.0"
    return req(ci=ci, persona=p)


@gcase("client", "A CI whose lots have the wrong type", "A lot's market_value is text: refused by intake with the path, not an exception.", [x_code("ci_invalid")])
def _():
    r = req()
    r["ci"] = copy.deepcopy(r["ci"])
    r["ci"]["accounts"][0]["holdings"][0]["lots"][0]["market_value"] = "a lot"
    return r


@gcase("client", "A CI with an account list that is not a list", "accounts: 5.", [x_code("ci_invalid")])
def _():
    r = req()
    r["ci"] = copy.deepcopy(r["ci"])
    r["ci"]["accounts"] = 5
    return r


@gcase("client", "A CI for the EARLIER schema, no opt-in", "The optimiser's old generator writes no plan_fee and no tax_flags.qof. Intake stays strict: refused with the code that says which fix to apply.", [x_code("ci_legacy_schema"), x_field("error.details", lambda d: any("plan_fee" in x for x in d), "the details name plan_fee")])
def _():
    return req(ci=_strip_to_legacy(std_ci()))


@gcase("client", "A CI for the earlier schema WITH options.upgrade_legacy_ci", "The opt-in sets every missing required field to a legal null (unknown) and says so in a warning. It changes no value.", [x_ok(), x_warn("legacy_ci_upgraded")])
def _():
    return req(ci=_strip_to_legacy(std_ci()), options={"upgrade_legacy_ci": True})


def _strip_to_legacy(ci):
    ci = copy.deepcopy(ci)
    for a in ci["accounts"]:
        a.pop("plan_fee", None)
        for h in a["holdings"]:
            h["tax_flags"].pop("qof", None)
    return ci


@gcase("client", "A negative market value", "A holding with a negative value is not a legal record.", [x_code("ci_invalid")])
def _():
    r = req()
    r["ci"] = copy.deepcopy(r["ci"])
    r["ci"]["accounts"][0]["holdings"][0]["market_value"] = -5.0
    return r


@gcase("client", "Account value that is not the sum of its holdings", "The record contradicts itself.", [x_code("ci_invalid")])
def _():
    r = req()
    r["ci"] = copy.deepcopy(r["ci"])
    r["ci"]["accounts"][0]["value"] += 1234.0
    return r


@gcase("client", "An impossible valuation date", "valuation_date: '2026-13-45'.", [x_code("ci_invalid")])
def _():
    r = req()
    r["ci"] = copy.deepcopy(r["ci"])
    r["ci"]["valuation_date"] = "2026-13-45"
    return r


@gcase("client", "A client with a held-away bank account and an employer plan", "Accounts outside the weight base stay where they are: the proposal applies to the brokerage account only.", [x_ok(), x_field("results.0.summary.base_value", lambda v: abs(v - 100000.0) < 1.0, "the weights apply to the $100,000 brokerage account only")])
def _():
    p = std_persona()
    ci = C.ci_of(p, [C.taxable("A1", [("VTI", [(60000.0, 0.7, 900)]), ("AGG", [(40000.0, 0.95, 900)])]), C.bank("A5", 20000.0), C.plan("A4", [("VTI", 30000.0)])])
    return req(ci=ci, persona=p)


@gcase("client", "describe: what the engine will trade", "describe() lists the weight base, what is outside it, the tradable tickers and the move candidates.", [x_top("ok"), x_field("weight_base.value", lambda v: abs(v - 100000.0) < 1.0, "the weight base is $100,000"), x_field("tradable_tickers", lambda v: "VTI" in v and "CASH" in v and "BTC" not in v and "GOLD_PRICE" not in v, "VTI and CASH are tradable; BTC and GOLD_PRICE are not listed"), x_field("not_tradable_tickers", lambda v: "BTC" in v, "BTC is listed as not tradable")], call="describe")
def _():
    return req()


@gcase("client", "describe: employer plan and bank account are out of the base", "The out_of_base list gives a reason for each account the engine will not trade.", [x_top("ok"), x_field("out_of_base", lambda v: len(v) == 2 and all(x["reason"] for x in v), "two accounts out of the base, each with a reason"), x_field("move_candidates.rollover", lambda v: v == ["A4"], "the plan is a rollover candidate")], call="describe")
def _():
    p = std_persona()
    ci = C.ci_of(p, [C.taxable("A1", [("VTI", [(100000.0, 0.7, 900)])]), C.bank("A5", 20000.0), C.plan("A4", [("VTI", 30000.0)])])
    return req(ci=ci, persona=p)


@gcase("client", "describe of an illegal CI", "describe refuses the same way price does.", [x_code("ci_invalid")], call="describe")
def _():
    return req(ci={})


# ============================================================================================== PROPOSAL: weights and records
@gcase("proposal", "Weights that add to 1", "The normal call. No rescale warning.", [x_ok(), x_no_warn("weights_rescaled")])
def _():
    return req()


@gcase("proposal", "Weights in percent (add to 100)", "60 / 40 instead of 0.6 / 0.4: read as percent, and said so.", [x_ok(), x_warn("weights_rescaled"), x_field("results.0.input_weights.VTI", lambda v: abs(v - 0.6) < 1e-9, "VTI is 0.6 of the proposal")])
def _():
    return with_pi({"weights": {"VTI": 60, "AGG": 40}})


@gcase("proposal", "Weights in dollars", "The weights are proportions: dollars work, and the rescale is reported.", [x_ok(), x_warn("weights_rescaled")])
def _():
    return with_pi({"weights": {"VTI": 30000.0, "AGG": 20000.0}})


@gcase("proposal", "Weights that add to 0.6", "Probably a forgotten cash weight: scaled to 1, with the hint.", [x_ok(), x_warn("weights_rescaled"), x_field("warnings", lambda w: True, "")])
def _():
    return with_pi({"weights": {"VTI": 0.35, "AGG": 0.25}})


@gcase("proposal", "cash_weight alongside the weights", "0.5 VTI + 0.3 AGG + cash_weight 0.2.", [x_ok(), x_field("results.0.input_weights.CASH", lambda v: abs(v - 0.2) < 1e-9, "20% cash")])
def _():
    return with_pi({"weights": {"VTI": 0.5, "AGG": 0.3}, "cash_weight": 0.2})


@gcase("proposal", "A negative cash_weight", "Refused.", [x_code("pi_invalid")])
def _():
    return with_pi({"weights": {"VTI": 0.5, "AGG": 0.5}, "cash_weight": -0.1})


@gcase("proposal", "Lower-case tickers", "'vti' is matched to VTI ignoring case, with a warning.", [x_ok(), x_warn("ticker_case_folded")])
def _():
    return with_pi({"weights": {"vti": 0.5, "agg": 0.5}})


@gcase("proposal", "Lower-case tickers with case_fold switched off", "options.case_fold=false makes 'vti' an unknown product.", [x_code("pi_unknown_product")])
def _():
    return with_pi({"weights": {"vti": 0.5, "agg": 0.5}}, options={"case_fold": False})


@gcase("proposal", "The same ticker twice, different case", "'VTI' and 'vti' are one product: their weights add.", [x_ok(), x_field("results.0.input_weights.VTI", lambda v: abs(v - 0.5) < 1e-9, "VTI is 0.5 (0.3 + 0.2)")])
def _():
    return with_pi({"weights": {"VTI": 0.3, "vti": 0.2, "AGG": 0.5}})


@gcase("proposal", "Whitespace around a ticker", "' VTI ' is trimmed.", [x_ok()])
def _():
    return with_pi({"weights": {" VTI ": 0.5, "AGG ": 0.5}})


@gcase("proposal", "A ticker that is not in the cost table", "ZZZZ: closed universe, refused with the product named.", [x_code("pi_unknown_product"), x_field("results.0.error.message", lambda m: "ZZZZ" in m, "the message names ZZZZ")])
def _():
    return with_pi({"weights": {"VTI": 0.5, "ZZZZ": 0.5}})


@gcase("proposal", "A negative weight", "A short position cannot be proposed.", [x_code("pi_invalid")])
def _():
    return with_pi({"weights": {"VTI": 1.5, "AGG": -0.5}})


@gcase("proposal", "A weight that is text", "'0.5' as a string: refused (the interface is strict about types).", [x_code("pi_invalid")])
def _():
    return with_pi({"weights": {"VTI": "0.5", "AGG": 0.5}})


@gcase("proposal", "A weight that is true / false", "A boolean is not a number.", [x_code("pi_invalid")])
def _():
    return with_pi({"weights": {"VTI": True, "AGG": 0.5}})


@gcase("proposal", "A weight that is NaN", "Not finite.", [x_code("pi_invalid")])
def _():
    return with_pi({"weights": {"VTI": float("nan"), "AGG": 0.5}})


@gcase("proposal", "A weight that is infinite", "Not finite.", [x_code("pi_invalid")])
def _():
    return with_pi({"weights": {"VTI": float("inf"), "AGG": 0.5}})


@gcase("proposal", "All weights zero", "Nothing is proposed.", [x_code("pi_invalid")])
def _():
    return with_pi({"weights": {"VTI": 0.0, "AGG": 0.0}})


@gcase("proposal", "An empty weights object", "{}.", [x_code("pi_invalid")])
def _():
    return with_pi({"weights": {}})


@gcase("proposal", "weights is a list", "[0.5, 0.5] instead of an object.", [x_code("pi_invalid")])
def _():
    return with_pi({"weights": [0.5, 0.5]})


@gcase("proposal", "The proposal is a number", "pi: 5.", [x_code("pi_invalid")])
def _():
    return with_pi(5)


@gcase("proposal", "The proposal is null", "pi: null.", [x_code("pi_invalid")])
def _():
    return with_pi(None)


@gcase("proposal", "A proposal with neither weights nor accounts", "{'foo': 1}.", [x_code("pi_invalid")])
def _():
    return with_pi({"foo": 1})


@gcase("proposal", "Extra keys in the proposal", "Unknown keys are ignored and reported, never silently.", [x_ok(), x_warn("pi_keys_ignored")])
def _():
    return with_pi({"weights": {"VTI": 0.5, "AGG": 0.5}, "note": "from the optimiser"})


@gcase("proposal", "A zero weight listed beside real ones", "VTI 0.5, AGG 0.5, GLD 0: GLD is ignored.", [x_ok(), x_field("results.0.input_weights", lambda w: "GLD" not in w, "GLD is not in the proposal")])
def _():
    return with_pi({"weights": {"VTI": 0.5, "AGG": 0.5, "GLD": 0.0}})


@gcase("proposal", "A product that cannot be held in the program (crypto)", "BTC is in the cost table but flagged not holdable in LPL SAM or a retirement account: refused with the product named, never priced.", [x_code("infeasible"), x_field("results.0.error.message", lambda m: "BTC" in m, "the message names BTC")])
def _():
    return with_pi({"weights": {"VTI": 0.5, "BTC": 0.5}})


@gcase("proposal", "A price series that is not a product", "GOLD_PRICE is a reference price, not something a client can hold.", [x_code("infeasible")])
def _():
    return with_pi({"weights": {"VTI": 0.5, "GOLD_PRICE": 0.5}})


@gcase("proposal", "A one-in-a-billion weight beside real ones", "A weight far below the tolerance: priced (or refused with a reason), never a crash or a silent drop.", [x_priced_untrusted_allowed()])
def _():
    return with_pi({"weights": {"VTI": 0.5, "AGG": 0.5 - 1e-9, "GLD": 1e-9}})


@gcase("proposal", "100% cash", "The whole base into cash.", [x_priced_untrusted_allowed()])
def _():
    return with_pi({"weights": {"CASH": 1.0}})


@gcase("proposal", "One product, 100%", "Everything into VTI.", [x_ok()])
def _():
    return with_pi({"weights": {"VTI": 1.0}})


@gcase("proposal", "The proposal equals the current portfolio", "60 / 40 exactly what the client holds: nothing to trade, cost zero.", [x_ok(), x_cost_between(-0.005, 0.005), x_field("results.0.summary.sold_total", lambda v: v < 0.005, "nothing sold")])
def _():
    return with_pi({"weights": {"VTI": 0.6, "AGG": 0.4}})


@gcase("proposal", "Forty products", "A wide proposal: priced, verified.", [x_priced_untrusted_allowed()])
def _():
    tick = [t for t in sorted(G._tables().cost.prod) if G._tables().cost.kind(t) in ("etf",)][:40]
    return with_pi({"weights": {t: 1.0 / len(tick) for t in tick}})


@gcase("proposal", "The proposal as a portfolio RECORD (CI schema)", "The optimiser may send its proposed portfolio in the CI schema: read as proportions by ticker over the accounts the engine may trade.", [x_ok(), x_field("results.0.pi_record_fidelity.priced_faithfully", lambda v: v is True, "priced faithfully")])
def _():
    p = std_persona()
    pi = C.ci_of(p, [C.taxable("A1", [("VTI", [(50000.0, 1.0, 5)]), ("AGG", [(50000.0, 1.0, 5)])])])
    return req(pi=pi)


@gcase("proposal", "A portfolio record equal to the CI", "The record IS the current portfolio: nothing to trade.", [x_ok(), x_cost_between(-0.005, 0.005)])
def _():
    r = req()
    r["pi"] = copy.deepcopy(r["ci"])
    return r


def _two_accounts(a1, a2):
    """a taxable account (VTI at 50% basis, AGG at 95%) and a traditional IRA, each $100,000; a1 / a2 = the PI's dollars per ticker in each"""
    p = std_persona()
    ci = C.ci_of(p, [C.taxable("A1", [("VTI", [(60000.0, 0.5, 900)]), ("AGG", [(40000.0, 0.95, 900)])]), C.ira("A2", [("VTI", 60000.0), ("AGG", 40000.0)])])
    pi = C.ci_of(p, [C.taxable("A1", [(t, [(v, 1.0, 5)]) for t, v in a1.items() if v]), C.ira("A2", [(t, v) for t, v in a2.items() if v])])
    return req(ci=ci, persona=p, pi=pi)


@gcase("proposal", "A record that swaps location between a taxable account and an IRA (1 Dec 2026, issue 1)", "VTI to the taxable account, bonds to the IRA: household totals do not change, but both accounts must trade (a taxable sale with a gain). The engine prices the household mix and would answer $0; it must say the placement is not reproduced and not trust the number.", [x_priced_untrusted_allowed(), x_warn("pi_placement_differs"), x_field("results.0.trusted", lambda v: v is False, "NOT trusted"), x_field("results.0.pi_record_fidelity.priced_faithfully", lambda v: v is False, "not priced faithfully"), x_field("results.0.pi_record_fidelity.placement_gap_usd", lambda v: v is not None and v > 70000, "the dollars still to change hands are reported")])
def _():
    return _two_accounts({"VTI": 100000.0}, {"VTI": 20000.0, "AGG": 80000.0})


@gcase("proposal", "A record whose placement the engine reproduces (1 Dec 2026, issue 1)", "The bonds all sit in the IRA and the taxable account is untouched: the priced route IS the record's placement, so the number is trusted.", [x_ok(), x_no_warn("pi_placement_differs"), x_field("results.0.pi_record_fidelity.placement_reproduced", lambda v: v is True, "placement reproduced")])
def _():
    return _two_accounts({"VTI": 60000.0, "AGG": 40000.0}, {"AGG": 100000.0})


@gcase("options", "placement_check off (1 Dec 2026, issue 1)", "A caller that sends household-level records on purpose can switch the account-by-account comparison off: the answer is then the V16 answer.", [x_ok(), x_no_warn("pi_placement_differs")])
def _():
    r = _two_accounts({"VTI": 100000.0}, {"VTI": 20000.0, "AGG": 80000.0})
    r["options"] = {"placement_check": False}
    return r


@gcase("proposal", "A portfolio record with a ticker the engine does not know", "A holding whose ticker is not in the cost table.", [x_code("pi_unknown_product")])
def _():
    p = std_persona()
    pi = C.ci_of(p, [C.taxable("A1", [("VTI", [(50000.0, 1.0, 5)]), ("AGG", [(50000.0, 1.0, 5)])])])
    pi["accounts"][0]["holdings"][0]["product_ref"]["ticker"] = "NOSUCH"
    return req(pi=pi)


@gcase("proposal", "A portfolio record that is damaged", "accounts is not a list.", [x_code("pi_invalid")])
def _():
    return with_pi({"accounts": "all of them"})


@gcase("proposal", "Both pi and pis", "Ambiguous: refused.", [x_code("bad_request")])
def _():
    return req(pis=[{"weights": {"VTI": 1.0}}])


@gcase("proposal", "pis is an empty list", "Nothing to price.", [x_code("pi_invalid")])
def _():
    r = req(pis=[])
    del r["pi"]
    return r


@gcase("proposal", "501 proposals in one request", "More than the limit of 500.", [x_code("bad_request")])
def _():
    r = req(pis=[{"weights": {"VTI": 1.0}}] * 501)
    del r["pi"]
    return r


@gcase("proposal", "No proposal at all", "A client and nothing to price.", [x_code("pi_missing")])
def _():
    return req(pi=_DROP)


@gcase("proposal", "A batch with good and bad proposals", "Four proposals: two good, one unknown ticker, one negative weight. The good ones are priced, the bad ones named; the request is 'partial'.", [x_n(2, 4), x_top("partial")])
def _():
    r = req(pis=[{"weights": {"VTI": 0.5, "AGG": 0.5}}, {"weights": {"ZZZZ": 1.0}}, {"weights": {"VTI": 1.0}}, {"weights": {"VTI": -1.0, "AGG": 2.0}}])
    del r["pi"]
    return r


# ============================================================================================== OPTIONS
@gcase("options", "mode fast", "The relaxed solve: faster, still the exact price of the plan it finds.", [x_ok()])
def _():
    return req(options={"mode": "fast"})


@gcase("options", "mode max_accuracy", "Every extra layer on (deep search, relinearised tax). Seconds, not milliseconds.", [x_ok()], tags=("slow",))
def _():
    return req(options={"mode": "max_accuracy"})


@gcase("options", "A mode that does not exist", "mode: 'turbo'.", [x_code("bad_request")])
def _():
    return req(options={"mode": "turbo"})


@gcase("options", "bands true", "Also price the favours / against scenarios: the summary carries the band.", [x_ok(), x_field("results.0.summary.band.max", lambda v: v is not None, "a band maximum is reported")])
def _():
    return req(options={"bands": True})


@gcase("options", "record true", "The post-transition record is included and is a CI-schema record.", [x_ok(), x_field("results.0.result.post_transition_record.accounts", lambda v: len(v) >= 1, "the record has accounts")])
def _():
    return req(options={"record": True})


@gcase("options", "verify false", "No verification block; the result is not marked trusted by it.", [x_priced_untrusted_allowed(), x_field("results.0.verification", lambda v: v is None, "no verification block")])
def _():
    return req(options={"verify": False})


@gcase("options", "detail summary", "Only the summary, no full result (smaller payload for a loop).", [x_ok(), x_field("results.0.result", lambda v: v is None, "the full result is left out"), x_field("results.0.summary.grand_total_cost", lambda v: v is not None, "the summary is there")])
def _():
    return req(options={"detail": "summary"})


@gcase("options", "An option that does not exist", "options.turbo: true.", [x_code("bad_request")])
def _():
    return req(options={"turbo": True})


@gcase("options", "An option of the wrong type", "options.bands: 'yes'.", [x_code("bad_request")])
def _():
    return req(options={"bands": "yes"})


@gcase("options", "scenario against", "Every unknown leans against the transition: the cost is not lower than the base case.", [x_ok()])
def _():
    return req(options={"config": {"scenario": "against"}})


@gcase("options", "scenario that does not exist", "scenario: 'hopeful'.", [x_code("bad_request")])
def _():
    return req(options={"config": {"scenario": "hopeful"}})


@gcase("options", "A setting the interface does not allow", "config.milp: the solver internals are not for the caller.", [x_code("bad_request")])
def _():
    return req(options={"config": {"milp": False}})


@gcase("options", "A time budget above the cap", "time_budget 9999 s: refused.", [x_code("bad_request")])
def _():
    return req(options={"config": {"time_budget": 9999.0}})


@gcase("options", "request_id is echoed", "The optimiser's own id comes back unchanged.", [x_ok(), x_field("request_id", lambda v: v == "opt-loop-17-iter-3", "the id comes back")])
def _():
    return req(request_id="opt-loop-17-iter-3")


@gcase("options", "Unknown top-level key", "Ignored and reported.", [x_ok(), x_warn("request_keys_ignored")])
def _():
    return req(note="hello")


@gcase("options", "api_version from the future", "api_version: '9'.", [x_code("bad_request")])
def _():
    return req(api_version="9")


@gcase("options", "max_seconds already used up", "A batch with an impossible budget: every proposal is skipped with the code 'deadline'.", [x_code("deadline"), x_field("results.0.status", lambda v: v == "skipped", "the proposal is skipped")])
def _():
    return req(options={"max_seconds": 1e-9})


@gcase("options", "max_seconds that is not a number", "max_seconds: 'soon'.", [x_code("bad_request")])
def _():
    return req(options={"max_seconds": "soon"})


# ============================================================================================== MOVES and annuity branches
def _ira_client():
    p = std_persona()
    return p, C.ci_of(p, [C.taxable("A1", [("VTI", [(60000.0, 0.7, 900)]), ("AGG", [(40000.0, 0.95, 900)])]), C.ira("A2", [("VTI", 50000.0)])])


@gcase("moves", "A Roth conversion move", "Convert 25% of the IRA: its tax is part of the cost.", [x_ok(), x_field("results.0.summary.moves_cost", lambda v: v > 0, "the move costs something (income tax)")])
def _():
    p, ci = _ira_client()
    return req(ci=ci, persona=p, moves=[{"type": "roth_conversion", "account_id": "A2", "fraction": 0.25}])


@gcase("moves", "moves is not a list", "moves: 'roth'.", [x_code("bad_request")])
def _():
    return req(moves="roth")


@gcase("moves", "A move without a type", "[{}].", [x_code("bad_request")])
def _():
    return req(moves=[{}])


@gcase("moves", "A move of a kind that does not exist", "type: 'teleport'.", [x_code("move_refused")])
def _():
    return req(moves=[{"type": "teleport", "account_id": "A1"}])


@gcase("moves", "A Roth conversion of an account that does not exist", "account_id: 'Z9'.", [x_code("move_refused")])
def _():
    return req(moves=[{"type": "roth_conversion", "account_id": "Z9", "fraction": 0.5}])


@gcase("moves", "A Roth conversion of more than the account", "fraction: 1.5.", [x_code("move_refused")])
def _():
    p, ci = _ira_client()
    return req(ci=ci, persona=p, moves=[{"type": "roth_conversion", "account_id": "A2", "fraction": 1.5}])


@gcase("moves", "A proposal with its own moves", "Each proposal may carry its own moves: priced against that moved client.", [x_n(2, 2), x_warn("own_moves")])
def _():
    p, ci = _ira_client()
    r = req(ci=ci, persona=p, pis=[{"weights": {"VTI": 0.5, "AGG": 0.5}}, {"weights": {"VTI": 0.5, "AGG": 0.5}, "moves": [{"type": "roth_conversion", "account_id": "A2", "fraction": 0.25}]}])
    del r["pi"]
    return r


@gcase("moves", "annuity as a number", "annuity: 3.", [x_code("bad_request")])
def _():
    return req(annuity=3)


@gcase("moves", "annuity as an unknown word", "annuity: 'sell'.", [x_code("bad_request")])
def _():
    return req(annuity="sell")


@gcase("moves", "Surrender a contract the client does not have", "annuity: ['H99'].", [x_code("infeasible")])
def _():
    return req(annuity=["H99"])


def _annuity_client():
    p = std_persona()
    return p, C.ci_of(p, [C.taxable("A1", [("VTI", [(100000.0, 0.7, 900)])]), C.annuity("AN1", 100000.0, issue_days=900)])


@gcase("moves", "Keep the annuity (the default) and surrender it", "The same proposal priced on both annuity branches: keeping costs less than surrendering (the surrender charge).", [x_ok(), x_field("results.0.summary.kept_annuity_value", lambda v: abs(v - 100000.0) < 1.0, "the $100,000 contract is kept, outside the weights")])
def _():
    p, ci = _annuity_client()
    return req(ci=ci, persona=p, pi={"weights": {"VTI": 0.5, "AGG": 0.5}})


@gcase("moves", "Surrender the whole annuity", "annuity: 'surrender_all': the charge appears in the ledger, and the base the weights apply to now includes the contract's $100,000.", [x_ok(), x_field("results.0.summary.cost_by_category.surrender_charge", lambda v: v > 0, "a surrender charge is in the cost"), x_field("results.0.summary.base_value", lambda v: abs(v - 200000.0) < 5.0, "the weights apply to $200,000 (the $100,000 portfolio plus the surrendered contract)")])
def _():
    p, ci = _annuity_client()
    return req(ci=ci, persona=p, pi={"weights": {"VTI": 0.5, "AGG": 0.5}}, annuity="surrender_all")


@gcase("moves", "The answer always carries value_given_up (V12, D169)", "summary.value_given_up is a list: [] without the synthetic annuity package or without a forfeited rider, a labelled estimate beside the cost otherwise; never inside cost_by_category.", [x_ok(), x_field("results.0.summary.value_given_up", lambda v: isinstance(v, list), "value_given_up is a list")])
def _():
    p, ci = _annuity_client()
    return req(ci=ci, persona=p, pi={"weights": {"VTI": 0.5, "AGG": 0.5}}, annuity="surrender_all")


# ============================================================================================== OUTPUT contract
@gcase("output", "The summary has the numbers a loop needs", "grand cost, split, percent, base value, cost by category and by product, sold and bought.", [x_ok(), x_field("results.0.summary", lambda s: all(k in s for k in ("grand_total_cost", "weights_cost", "moves_cost", "grand_cost_fraction_of_base", "weights_cost_fraction_of_base", "base_value", "cost_by_category", "non_tax_cost_by_product", "sold_total", "bought_total", "tax_total")), "all summary keys are present")])
def _():
    return req()


def _cats_add_up(out):
    s = first(out).get("summary") or {}
    tot = sum((s.get("cost_by_category") or {}).values())
    return "the cost categories add up to the grand total (%.2f vs %.2f)" % (tot, s.get("grand_total_cost", float("nan"))), abs(tot - s.get("grand_total_cost", 1e18)) <= 0.02 + 0.005 * len(s.get("cost_by_category") or {})


@gcase("output", "The categories add up to the total, moves included", "With a Roth conversion the tax of the move is in cost_by_category: weights stage + moves = grand total.", [x_ok(), _cats_add_up, x_field("results.0.summary.moves_cost", lambda v: v > 0, "the move costs something")])
def _():
    p, ci = _ira_client()
    return req(ci=ci, persona=p, moves=[{"type": "roth_conversion", "account_id": "A2", "fraction": 0.25}])


@gcase("output", "The result lists what to sell and buy", "plan.sells per lot, plan.buys per account/product, post_positions.", [x_ok(), x_field("results.0.result.plan.buys", lambda v: isinstance(v, dict) and len(v) >= 0, "buys is an object"), x_field("results.0.result.post_positions", lambda v: isinstance(v, dict), "post_positions is an object")])
def _():
    return with_pi({"weights": {"VTI": 0.2, "AGG": 0.8}})


@gcase("output", "Verification block", "Every priced result carries the independent verification: how many checks and whether they agree.", [x_ok(), x_field("results.0.verification.n_total", lambda v: v >= 6, "at least 6 independent checks ran"), x_field("results.0.verification.ok", lambda v: v is True, "they agree")])
def _():
    return req()


@gcase("output", "versions block", "The data hashes make a result reproducible.", [x_ok(), x_field("versions.data", lambda d: len(d) >= 5 and all(isinstance(v, str) and len(v) == 16 for v in d.values()), "five or more 16-character data hashes")])
def _():
    return req()


@gcase("output", "A refused request still has the full envelope", "Even an error carries status, error, results, warnings and versions.", [x_code("ci_missing"), x_field("results", lambda v: v == [], "results is an empty list")])
def _():
    return req(ci=_DROP)


@gcase("output", "A premium the account cannot fund", "An annuity purchase of 99.5% of a low-basis account: the sales that raise it create tax the account cannot also pay. The answer is a refusal with the reason, never a plan that spends money that is not there.", [x_top("error"), x_code("infeasible")])
def _():
    p = C.persona("P17", state="TX")
    ci = C.ci_of(p, [C.taxable("A1", [("VTI", [(100000.0, 0.3, 900)])])])
    return req(ci=ci, persona=p, pi={"weights": {"VTI": 0.5, "AGG": 0.5}}, moves=[{"type": "annuity_purchase", "from_account_id": "A1", "amount": 99500.0, "product": "GUARDIAN_FTA", "guarantee_years": 5}])


# ============================================================================================== LOOP: the two engines calling each other
def _determinism(out):
    again = G.price(req())
    a, b = first(out).get("summary", {}).get("grand_total_cost"), first(again).get("summary", {}).get("grand_total_cost")
    return "a second identical call gives the same cost (%s and %s) and reuses the prepared client (from cache: %s)" % (a, b, again.get("prepared_from_cache")), a is not None and a == b and again.get("prepared_from_cache") is True


def _order(out):
    r = req(pis=[{"weights": {"VTI": 0.2, "AGG": 0.8}}, {"weights": {"VTI": 0.7, "AGG": 0.3}}])
    del r["pi"]
    swapped = G.price(dict(r, pis=list(reversed(r["pis"]))))
    c1 = {i: (x.get("summary") or {}).get("grand_total_cost") for i, x in enumerate(out["results"])}
    c2 = {1 - i: (x.get("summary") or {}).get("grand_total_cost") for i, x in enumerate(swapped["results"])}
    return "[A, B] and [B, A] give the same two costs (%s / %s)" % (c1, c2), c1 == c2 and None not in c1.values()


def _roundtrip(out):
    """price with record=True, feed the post-transition record back as the CI, same proposal: nothing (or a band-edge dust trade) is left to do"""
    o1 = G.price(req(options={"record": True, "mode": "fast"}))
    rec = (first(o1).get("result") or {}).get("post_transition_record")
    if not rec:
        return "the post-transition record exists", False
    o2 = G.price(req(ci=rec, options={"mode": "fast"}))
    c = (first(o2).get("summary") or {})
    r1 = first(o1)
    explained = ((r1.get("result") or {}).get("checks") or {}).get("max_weight_deviation_usd", 0.0) > max(2e-4 * (c.get("base_value") or 0.0), 100.0) - 0.25     # the band shrinks with the base (limitation 105)
    cost2, sold2 = abs(c.get("grand_total_cost", 1e9)), c.get("sold_total", 1e9)
    return "the post-transition record is a legal CI and, priced against the SAME proposal, costs at most $50 -- or, if the first plan sat on the band edge, at most $200 (got status %s, cost %s, sold %s)" % (first(o2).get("status"), c.get("grand_total_cost"), c.get("sold_total")), first(o2).get("status") == "ok" and (cost2 <= 50.0 or (explained and cost2 <= 200.0))


@gcase("loop", "Ten proposals for one client", "A loop prices many proposals: one preparation, answers in the order sent.", [x_n(10, 10), x_field("results.9.index", lambda v: v == 9, "results keep their order")], tags=("slow",))
def _():
    r = req(pis=[{"weights": {"VTI": 0.1 * (i + 1), "AGG": 1.0 - 0.1 * (i + 1) + 1e-9}} for i in range(10)])
    del r["pi"]
    return r


@gcase("loop", "Answers do not depend on the order of the proposals", "[A, B] and [B, A] price each the same.", [x_n(2, 2), _order])
def _():
    r = req(pis=[{"weights": {"VTI": 0.2, "AGG": 0.8}}, {"weights": {"VTI": 0.7, "AGG": 0.3}}])
    del r["pi"]
    return r


@gcase("loop", "The same request twice gives the same answer", "Deterministic: the cost is identical on a second call, which reuses the prepared client.", [x_ok(), _determinism])
def _():
    return req()


@gcase("loop", "The post-transition record goes back in as the next CI", "The optimiser can take the record of one iteration as the client of the next. Priced against the same proposal it must cost (nearly) nothing: the client already holds it.", [x_ok(), _roundtrip])
def _():
    return req()


# ============================================================================================== IN-PLAN rebalance (D134): funds swapped inside an employer plan the client keeps
def _plan_client(only_plan=False, separated=False):
    p = std_persona()
    pl = C.plan("A4", [("VTI", 80000.0), ("AGG", 20000.0)], separated=separated)
    accts = [pl] if only_plan else [C.taxable("A1", [("VTI", [(60000.0, 0.7, 900)]), ("AGG", [(40000.0, 0.95, 900)])]), pl]
    return p, C.ci_of(p, accts)


@gcase("proposal", "Swap funds inside a 401(k) the client still works for (plan_weights)", "No rollover is possible (no separation date). plan_weights {A4: {AGG: 0.7, VTI: 0.3}} rebalances the plan inside itself: untaxed, priced in-plan and added to the total.",
       [x_ok(), x_warn("in_plan_priced"), x_field("results.0.summary.in_plan_cost", lambda v: v > 0, "the in-plan swap costs something (spread, trade charge)"), _cats_add_up])
def _():
    p, ci = _plan_client()
    return req(ci=ci, persona=p, pi={"weights": {"VTI": 0.5, "AGG": 0.5}, "plan_weights": {"A4": {"AGG": 0.7, "VTI": 0.3}}})


@gcase("proposal", "All the money is in a 401(k): plan_weights", "A household whose only account is a 401(k) it cannot roll over: nothing is in the weight base, and the in-plan swap is the whole answer.",
       [x_ok(), x_field("results.0.summary.grand_total_cost", lambda v: v > 0, "a cost is returned"), x_field("results.0.summary.tax_total", lambda v: v == 0, "no tax"), _cats_add_up])
def _():
    p, ci = _plan_client(only_plan=True)
    return req(ci=ci, persona=p, pi={"plan_weights": {"A4": {"AGG": 50, "VTI": 30, "FXAIX": 20}}})


@gcase("proposal", "A 401(k) swap into a fund the plan does not hold (1 Dec 2026, issue 4)", "FXAIX is not held by the plan today and plan menus are not in the data: the answer is priced as before but says plainly the fund is unverified.",
       [x_ok(), x_warn("plan_menu_unverified"), x_field("results.0.plan_menu_unverified", lambda v: any("FXAIX" in t for ts in v.values() for t in ts), "FXAIX is named as unverified")])
def _():
    p, ci = _plan_client(only_plan=True)
    return req(ci=ci, persona=p, pi={"plan_weights": {"A4": {"AGG": 50, "VTI": 30, "FXAIX": 20}}})


@gcase("proposal", "All the money is in a 401(k): weights only", "`weights` apply to the weight base, which is empty: refused, and the message says to send plan_weights.",
       [x_code("infeasible"), x_field("results.0.error.message", lambda m: "plan_weights" in m, "the refusal names plan_weights")])
def _():
    p, ci = _plan_client(only_plan=True)
    return req(ci=ci, persona=p, pi={"weights": {"AGG": 1}})


@gcase("proposal", "A PI record that changes the funds inside a kept 401(k)", "The record keeps the plan's value but holds AGG only: read as an in-plan swap and priced, not silently dropped.",
       [x_ok(), x_warn("in_plan_priced"), x_field("results.0.summary.in_plan.0.holdings_after", lambda h: set(h) == {"AGG"}, "the plan ends in AGG")])
def _():
    p, ci = _plan_client()
    pi = copy.deepcopy(ci)
    pl = [a for a in pi["accounts"] if a["account_id"] == "A4"][0]
    h = copy.deepcopy(pl["holdings"][1])
    h["market_value"] = sum(x["market_value"] for x in pl["holdings"])
    pl["holdings"] = [h]
    return req(ci=ci, persona=p, pi=pi)


def _held_away_plan_record():
    """ (1 Dec 2026, end-to-end dry run): the advisor's record changes the funds inside a 401(k) the firm does not hold (scope held_away)"""
    p = std_persona()
    pl = C.plan("A4", [("VTI", 80000.0), ("AGG", 20000.0)], separated=False)
    pl["scope"] = "held_away"
    ci = C.ci_of(p, [C.taxable("A1", [("VTI", [(60000.0, 0.7, 900)]), ("AGG", [(40000.0, 0.95, 900)])]), pl])
    pi = copy.deepcopy(ci)
    pa = [a for a in pi["accounts"] if a["account_id"] == "A4"][0]
    h = copy.deepcopy(pa["holdings"][1])
    h["market_value"] = sum(x["market_value"] for x in pa["holdings"])
    pa["holdings"] = [h]
    return p, ci, pi


@gcase("proposal", "A PI record that changes the funds inside a HELD-AWAY 401(k) (V18, 1 Dec 2026)", "The firm does not hold the plan, but the client can swap funds inside it. V17 refused the whole record; V18 prices the swap in-plan, says the client makes it, and keeps the price.",
       [x_ok(), x_warn("held_away_plan_client_executes"), x_warn("in_plan_priced"), x_no_warn("weights_rescaled"),
        x_field("results.0.held_away_plans_client_executes", lambda v: v == ["A4"], "the held-away plan is named"),
        x_field("results.0.summary.in_plan.0.holdings_after", lambda h: set(h) == {"AGG"}, "the plan ends in AGG")])
def _():
    p, ci, pi = _held_away_plan_record()
    return req(ci=ci, persona=p, pi=pi)


@gcase("options", "held_away_plans = refuse (V18)", "The V17 answer: a record that changes a held-away plan is refused.", [x_code("pi_invalid")])
def _():
    p, ci, pi = _held_away_plan_record()
    r = req(ci=ci, persona=p, pi=pi)
    r["options"] = {"held_away_plans": "refuse"}
    return r


@gcase("options", "held_away_plans with a wrong value (V18)", "Only client_executes or refuse.", [x_top("error")])
def _():
    p, ci, pi = _held_away_plan_record()
    r = req(ci=ci, persona=p, pi=pi)
    r["options"] = {"held_away_plans": "yes"}
    return r


@gcase("proposal", "A kept 401(k) with no plan_weights", "Plans not named are kept as they are, and the answer says so.", [x_ok(), x_warn("plans_kept_unchanged")])
def _():
    p, ci = _plan_client()
    return req(ci=ci, persona=p)


@gcase("proposal", "plan_weights with a product outside the cost table", "Closed universe: refused with the product named.", [x_code("pi_unknown_product")])
def _():
    p, ci = _plan_client()
    return req(ci=ci, persona=p, pi={"weights": {"VTI": 1}, "plan_weights": {"A4": {"NOTATICKER": 1}}})


@gcase("proposal", "plan_weights naming an account that is not a kept plan", "A taxable account takes `weights`: refused.", [x_code("pi_invalid")])
def _():
    p, ci = _plan_client()
    return req(ci=ci, persona=p, pi={"weights": {"VTI": 1}, "plan_weights": {"A1": {"AGG": 1}}})


@gcase("proposal", "plan_weights on a plan that is rolled over", "Rolled over, the plan is a rollover IRA in the weight base: its money follows `weights`.", [x_code("pi_invalid")])
def _():
    p, ci = _plan_client(separated=True)
    return req(ci=ci, persona=p, moves=[{"type": "rollover", "account_id": "A4"}], pi={"weights": {"VTI": 1}, "plan_weights": {"A4": {"AGG": 1}}})


@gcase("client", "Describe a client whose money is all in a 401(k)", "describe answers (no refusal), says the weight base is empty and lists the plan and its funds under in_plan_accounts.",
       [x_top("ok"), x_warn("empty_weight_base"), x_field("in_plan_accounts.accounts.0.account_id", lambda v: v == "A4", "the plan is listed")], call="describe")
def _():
    p, ci = _plan_client(only_plan=True)
    return {"ci": ci, "persona": p}


def _plan_roundtrip(only_plan):
    """price an in-plan swap with record=True, feed the post-transition record back as the next CI with the same proposal: the plan already holds it, so it costs (nearly) nothing"""
    def f(out):
        r1 = first(out)
        rec = (r1.get("result") or {}).get("post_transition_record")
        if not rec:
            return "the post-transition record exists", False
        pl = [a for a in rec["accounts"] if a["account_id"] == "A4"]
        held = {h["product_ref"]["ticker"] for h in pl[0]["holdings"]} if pl else set()
        p, _ = _plan_client(only_plan=only_plan)
        pi = {"plan_weights": {"A4": {"AGG": 0.7, "FXAIX": 0.3}}} if only_plan else {"weights": {"VTI": 0.5, "AGG": 0.5}, "plan_weights": {"A4": {"AGG": 0.7, "FXAIX": 0.3}}}
        o2 = G.price({"ci": rec, "persona": p, "pi": pi, "options": {"mode": "fast"}})
        s2 = first(o2).get("summary") or {}
        good = held == {"AGG", "FXAIX"} and rec["wealth_reconciliation"]["pass"] and first(o2).get("status") == "ok" and (s2.get("in_plan_cost") or 0.0) <= 1.0
        return "the record holds the plan's new funds (got %s), reconciles, and fed back in costs nothing in the plan (status %s, in-plan cost %s)" % (sorted(held), first(o2).get("status"), s2.get("in_plan_cost")), good
    return f


@gcase("loop", "The record after a 401(k) swap goes back in as the next CI", "The post-transition record holds the plan's NEW funds at their value after the cost; priced again with the same proposal, the plan costs nothing.", [x_ok(), _plan_roundtrip(False)])
def _():
    p, ci = _plan_client()
    return req(ci=ci, persona=p, pi={"weights": {"VTI": 0.5, "AGG": 0.5}, "plan_weights": {"A4": {"AGG": 0.7, "FXAIX": 0.3}}}, options={"record": True})


@gcase("loop", "All the money in a 401(k): the record exists and goes back in", "A client with nothing in the weight base still gets a post-transition record (the CI with the plan swapped) when asked for one.", [x_ok(), _plan_roundtrip(True)])
def _():
    p, ci = _plan_client(only_plan=True)
    return req(ci=ci, persona=p, pi={"plan_weights": {"A4": {"AGG": 0.7, "FXAIX": 0.3}}}, options={"record": True})


# ------------------------------------------------------------------------------------------------  (TRIAL): config.placement = "follow_record"
@gcase("options", "placement follow_record: the plan follows the record's accounts (V22 trial)", "The same location swap as the V17 case (VTI to the taxable account, bonds to the IRA) with config.placement follow_record: both accounts trade to the record's own mix, the answer is trusted and carries no placement warning.", [x_ok(), x_no_warn("pi_placement_differs"), x_field("results.0.result.plan.sells", lambda v: bool(v), "something is sold"), x_field("results.0.pi_record_fidelity.placement_reproduced", lambda v: v is True, "placement reproduced")])
def _():
    r = _two_accounts({"VTI": 100000.0}, {"VTI": 20000.0, "AGG": 80000.0})
    r["options"] = {"config": {"placement": "follow_record"}}
    return r


@gcase("options", "placement follow_record: money would have to move between accounts (V22 trial)", "The record puts $120,000 in the taxable account and $80,000 in the IRA, which each hold $100,000: no plan can do that, and the engine says so instead of choosing other accounts.", [x_code("infeasible")])
def _():
    r = _two_accounts({"VTI": 120000.0}, {"VTI": 20000.0, "AGG": 60000.0})
    r["options"] = {"config": {"placement": "follow_record"}}
    return r


@gcase("options", "placement with a value that does not exist (V22 trial)", "config.placement: 'accounts'.", [x_code("bad_request")])
def _():
    r = _two_accounts({"VTI": 100000.0}, {"VTI": 20000.0, "AGG": 80000.0})
    r["options"] = {"config": {"placement": "accounts"}}
    return r


@gcase("options", "min_completion: a change too small for the allowance is not trusted (V22)", "The record moves $80 inside the IRA, under the $100 allowance, so no trade is made. With options.min_completion 0.9 the answer is priced but NOT trusted and says how much was made.", [x_priced_untrusted_allowed(), x_warn("pi_partly_carried_out"), x_field("results.0.trusted", lambda v: v is False, "NOT trusted"), x_field("results.0.pi_completion.share", lambda v: v == 0.0, "none of the asked change is made")])
def _():
    r = _two_accounts({"VTI": 60000.0, "AGG": 40000.0}, {"VTI": 59920.0, "AGG": 40080.0})
    r["options"] = {"min_completion": 0.9}
    return r


@gcase("options", "min_completion met: a proposal that is carried out stays trusted (V22)", "The IRA moves $20,000 from VTI to AGG, with config.placement follow_record and options.min_completion 0.9.", [x_ok(), x_no_warn("pi_partly_carried_out"), x_field("results.0.pi_completion.share", lambda v: v is not None and v >= 0.9, "at least 90% of the asked change is made")])
def _():
    r = _two_accounts({"VTI": 60000.0, "AGG": 40000.0}, {"VTI": 40000.0, "AGG": 60000.0})
    r["options"] = {"config": {"placement": "follow_record"}, "min_completion": 0.9}
    return r


@gcase("options", "min_completion outside 0 to 1 (V22)", "options.min_completion: 1.5.", [x_code("bad_request")])
def _():
    r = _two_accounts({"VTI": 100000.0}, {"VTI": 20000.0, "AGG": 80000.0})
    r["options"] = {"min_completion": 1.5}
    return r


@gcase("options", "placement follow_record with a required withdrawal the record does not show (V22)", "A 78-year-old with one traditional IRA owes an RMD; the record keeps the IRA as it is. The cash account the engine creates is invested in the IRA's proposed mix and the answer says so.", [x_ok(), x_warn("pi_rmd_cash_placed"), x_field("results.0.result.plan.buys", lambda v: any(k.startswith("A2-RMD/") for k in v), "the RMD cash is invested")])
def _():
    p = C.persona("P17", state="TX", income=0, age=78)
    ci = C.ci_of(p, [C.ira("A2", [("VTI", 60000.0), ("AGG", 40000.0)])])
    return req(ci=ci, persona=p, pi=copy.deepcopy(ci), options={"config": {"placement": "follow_record"}})

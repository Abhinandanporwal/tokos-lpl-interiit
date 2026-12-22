""" (2 Dec 2026): SELECTIVE DISPLAY of assumptions and limitations in the single client file ("option A" of the lead, decided 2 Dec 2026).

A client file shows only the assumptions and limitations that apply to THIS client: to its persona, its current portfolio (CI) and each candidate proposal (PI). The complete register stays in
`assumptions_register.json` (the client file carries its version and sha256).

Three kinds of content, in this order:
 1. GENERAL: engine-wide assumptions that shape every client's numbers (market model, tax-law year, withdrawal rule, decision rule...). Listed by id in GENERAL_IDS, shown once.
 2. CONDITIONAL: a register row is shown only when its condition is true for the client (ROW_RULES: id -> features; a list means ANY, a tuple means ALL). The row says why (`applies_to`: client / current
    portfolio / the proposals). A conditional row without a rule is NOT shown and is only counted (`not_shown_rows`) and listed by id for audit.
 3. THE STATE: only the client's own state, from `state_profiles.json` (copied from the tax engine's data files).
Limitations (the discrepancy list) follow the same idea: DISC_RULES tags each open item with a feature; text-only items are never shown to a client.

Missing a relevant assumption is worse than showing an extra one: when the holdings of a source are not available (no CI / PI document given), every feature that needs holdings counts as TRUE for that source
and the reason says so. Nothing here changes a number.
"""
from __future__ import annotations

import re

FEATURE_HELP = {
    "always": "applies to every client",
    "state_taxed": "the client's state has an individual income tax",
    "own_base_state": "the state builds its own tax base (AL, AR, MA, MS, NJ, PA): the engine approximates it from federal AGI",
    "state_tax_refused": "the engine could not compute the state tax for some year of this client",
    "has_annuity": "an annuity is held (current portfolio) or proposed",
    "has_gold": "a gold / commodity fund is held or proposed",
    "has_crypto": "a crypto holding is held or proposed",
    "has_single_stock": "individual stocks are held or proposed",
    "has_munis": "a municipal fund is held or proposed",
    "has_taxable_in_scope": "a taxable account the firm would manage",
    "has_taxable_funds": "funds or stocks in a taxable account",
    "has_tax_deferred": "a tax-deferred account (required withdrawals, taxed withdrawals)",
    "has_held_away_plan": "an employer plan the firm does not hold",
    "has_excluded_wealth": "wealth outside the portfolio is counted (whole-life value, trusts, ...)",
    "has_social_security": "the client has guaranteed income at the start of withdrawals (Social Security or a pension)",
    "has_optimiser_pi": "an optimiser proposal was compared",
    "advisor_candidate": "an illustrative advisor proposal was compared",
    "income_floor_candidate": "an income-floor proposal was compared",
    "untrusted_candidate": "a proposal could not be priced as sent (not trusted)",
    "loss_limit_derived": "the client gave no loss tolerance: the limit was derived from the current portfolio",
    "current_breaks_loss_limit": "the current portfolio is over the client's loss limit",
    "short_history": "a short common history window limited the back-test",
    "verdict_keep": "the delivered decision is keep",
    "inflation_path_a": "the projection ran with the fixed-rate Path A inflation (inflation_case path_a)",
    "end_age_fixed_100": "the projection end age was fixed at 100 instead of auto",
}

GENERAL_IDS = {
    # data and model
    "DAT-ci-001", "DAT-ci-008", "DAT-ci-011", "DAT-asset-001", "DAT-asset-003", "DAT-asset-004", "DAT-costs-001", "DAT-costs-004", "DAT-taxdata-001",
    "DAT-longevity-P6-002", "ENG-tax-001", "ENG-comparison-P4-003",
    # projection
    "ENG-retirement-001", "ENG-retirement-008", "ENG-retirement-016", "ENG-retirement-018", "ENG-retirement-059", "ENG-retirement-087", "ENG-retirement-093", "ENG-retirement-P2-018",
    "ENG-retirement-P4-001", "ENG-retirement-P6-001",
    # back-test
    "ENG-backtest-001", "ENG-backtest-002", "ENG-backtest-011", "ENG-backtest-014", "ENG-backtest-P6-001",
    # decision rule
    "ENG-comparison-001", "ENG-comparison-004", "ENG-comparison-005", "ENG-comparison-008", "ENG-comparison-P4-001", "ENG-pipeline-012", "ENG-pipeline_loop-P4-001",
    # transition
    "ENG-transition-001", "ENG-transition-002", "ENG-transition-005", "ENG-transition-008",
    # the 2 Dec night versions: the fee is charged in every projection, the inflation case the delivered projection runs with
    "ENG-retirement-V27-003", "ENG-comparison-V33-004",
}

STATE = ["state_taxed"]
ROW_RULES = {
    # the 2 Dec night versions
    "ENG-retirement-V27-001": ["has_tax_deferred"], "ENG-retirement-V27-002": ["has_gold"], "ENG-retirement-V27-004": STATE, "ENG-comparison-V33-001": ["untrusted_candidate"], "ENG-comparison-V33-002": ["loss_limit_derived"],
    # the inflation and the end age are told from what the delivered run echoed (projection_settings.inflation_case, horizon): the register rows about the OTHER case are shown only if that case was used
    "ENG-retirement-050": ["inflation_path_a"], "DAT-inflation-001": ["inflation_path_a"], "ENG-retirement-028": ["end_age_fixed_100"],
    # annuities
    **{i: ["has_annuity"] for i in ("ENG-optimiser-001", "ENG-retirement-094", "ENG-retirement-118", "ENG-retirement-119", "ENG-transition-017", "ENG-transition-019", "ENG-transition-040", "ENG-transition-068",
                                     "DAT-asset-020", "ENG-retirement-P4-007", "ENG-transition-P4-003", "DAT-annuity-P6-001", "DAT-annuity-P6-002")},
    **{i: ["income_floor_candidate"] for i in ("ENG-comparison-P6-008", "ENG-comparison-P6-009")},
    # state
    **{i: STATE for i in ("ENG-tax-016", "ENG-tax-017", "ENG-tax-029", "ENG-retirement-033", "ENG-retirement-045", "ENG-retirement-073", "ENG-transition-073", "ENG-transition-082", "ENG-optimiser-104",
                          "DAT-taxdata-006", "DAT-taxdata-009", "ENG-tax-P2-040", "ENG-tax-P2-045")},
    # required withdrawals and taxed withdrawals
    **{i: ["has_tax_deferred"] for i in ("ENG-retirement-011", "ENG-tax-P2-001", "ENG-tax-P2-002", "ENG-backtest-007", "ENG-backtest-008", "ENG-backtest-P2-032", "ENG-comparison-P2-002", "DAT-ci-004")},
    "ENG-optimiser-072": [("has_optimiser_pi", "has_tax_deferred")], "ENG-optimiser-P2-059": [("has_optimiser_pi", "has_tax_deferred")],
    # wealth outside the portfolio, guaranteed income
    "ENG-retirement-012": ["has_excluded_wealth"], "DAT-ci-013": ["has_excluded_wealth"],
    **{i: ["has_social_security"] for i in ("DAT-ci-006", "ENG-tax-P2-023", "ENG-transition-044")},
    # holdings with their own rules
    "ENG-retirement-P4-004": ["has_crypto"], "ENG-retirement-P3-005": ["has_crypto"], "ENG-optimiser-P4-001": ["has_crypto", "has_gold"], "DAT-asset-002": ["has_crypto", "short_history"],
    "ENG-retirement-P2-036": ["has_single_stock"],
    "ENG-tax-P2-005": ["has_taxable_funds"], "DAT-asset-015": ["has_taxable_funds"], "DAT-asset-016": ["has_taxable_funds"], "ENG-tax-P2-008": ["has_munis"],
    "ENG-transition-P4-002": ["has_held_away_plan"], "ENG-transition-012": ["has_taxable_in_scope"], "ENG-tax-002": ["has_taxable_in_scope"],
    # the loss limit and the decision
    "ENG-comparison-P4-002": ["current_breaks_loss_limit"], "ENG-comparison-P4-006": ["advisor_candidate"], "ENG-optimiser-P6-008": ["short_history"],
    "ENG-optimiser-P2-023": ["has_optimiser_pi"], "ENG-optimiser-042": ["has_optimiser_pi"], "ENG-optimiser-037": ["has_optimiser_pi"], "ENG-optimiser-038": ["has_optimiser_pi"], "ENG-optimiser-086": ["has_optimiser_pi"],
}
# how the optimiser proposals were built: shown when an optimiser proposal was compared
OPTIMISER_BUILD_IDS = ("ENG-optimiser-025", "ENG-optimiser-026", "ENG-optimiser-030", "ENG-optimiser-045", "ENG-optimiser-051", "ENG-optimiser-055", "ENG-optimiser-066", "ENG-pipeline-001",
                       "ENG-optimiser-P5-001")
for _i in OPTIMISER_BUILD_IDS:
    ROW_RULES.setdefault(_i, ["has_optimiser_pi"])

DISC_RULES = {
    "D-A1": ["always"], "D-D.1": ["always"], "D-E1": ["always"], "D-E8": ["always"], "D-E11": ["always"], "D-D.2": ["always"], "X-01": ["always"], "N-C1": ["always"], "N-ZW5": ["verdict_keep"],
    "D-B1": ["has_annuity"], "D-D.4": ["has_annuity"],
    "D-B2": ["has_optimiser_pi"], "D-D.5": ["has_optimiser_pi"], "D-D.6": ["has_optimiser_pi"], "D-E9": ["has_optimiser_pi"], "N-ZW4": ["has_optimiser_pi"], "N-O2": ["has_optimiser_pi"],
    "N-ZW3": [("has_optimiser_pi", "has_social_security")],
    "D-B3": ["has_tax_deferred"], "D-E2": ["has_tax_deferred"], "D-E4": ["has_tax_deferred"], "X-03": ["has_tax_deferred"], "N-RF3": ["has_tax_deferred"], "N-RF5": ["has_tax_deferred"],
    "D-E3": ["has_single_stock"], "D-E6": ["advisor_candidate"],
    "D-E13.1": ["state_taxed"], "D-E13.2": ["state_taxed"], "N-RF2": ["state_taxed"], "N-ZA1": ["own_base_state"],
    "D-E13.3": ["has_taxable_funds"], "D-E13.4": ["has_munis"], "X-02": ["has_gold", "has_crypto"], "N-RF1": [("has_gold", "has_taxable_in_scope")], "N-RF4": ["has_taxable_in_scope"],
    "N-ZW1": ["untrusted_candidate"], "N-ZW2": ["loss_limit_derived"],
}
# Verified HIGH rows that are deliberately NOT shown to a client (engine internals, superseded text, operations of the one-command scripts). A new verified HIGH row must be put in GENERAL_IDS,
# ROW_RULES or here: test_relevance fails otherwise, so that no row vanishes without somebody deciding it.
HIDDEN_IDS = {
    "ENG-pipeline_loop-V18-002",
    "DAT-asset-022",
    "DAT-ci-002",
    "DAT-costs-002",
    "DAT-costs-006",
    "DAT-inflation-005",
    "DAT-longevity-P6-001",
    "DAT-taxdata-002",
    "ENG-backtest-005",
    "ENG-backtest-016",
    "ENG-backtest-018",
    "ENG-backtest-020",
    "ENG-backtest-024",
    "ENG-backtest-P6-002",
    "ENG-comparison-002",
    "ENG-comparison-003",
    "ENG-comparison-012",
    "ENG-comparison-015",
    "ENG-comparison-016",
    "ENG-comparison-P2-005",
    "ENG-comparison-P4-004",
    "ENG-comparison-P6-001",
    "ENG-comparison-P6-002",
    "ENG-comparison-P6-003",
    "ENG-comparison-P6-004",
    "ENG-optimiser-018",
    "ENG-optimiser-036",
    "ENG-optimiser-078",
    "ENG-optimiser-088",
    "ENG-optimiser-P2-009",
    "ENG-optimiser-P2-020",
    "ENG-optimiser-P2-022",
    "ENG-optimiser-P2-093",
    "ENG-optimiser-P2-100",
    "ENG-optimiser-P2-102",
    "ENG-pipeline-007",
    "ENG-pipeline-013",
    "ENG-pipeline-018",
    "ENG-pipeline-019",
    "ENG-pipeline-023",
    "ENG-pipeline_loop-P2-001",
    "ENG-pipeline_loop-P6-001",
    "ENG-pipeline_loop-P6-002",
    "ENG-pipeline_loop-P6-003",
    "ENG-pipeline_loop-P6-004",
    "ENG-pipeline_loop-P6-005",
    "ENG-retirement-002",
    "ENG-retirement-003",
    "ENG-retirement-005",
    "ENG-retirement-009",
    "ENG-retirement-022",
    "ENG-retirement-024",
    "ENG-retirement-030",
    "ENG-retirement-046",
    "ENG-retirement-051",
    "ENG-retirement-053",
    "ENG-retirement-066",
    "ENG-retirement-067",
    "ENG-retirement-075",
    "ENG-retirement-078",
    "ENG-retirement-079",
    "ENG-retirement-081",
    "ENG-retirement-083",
    "ENG-retirement-084",
    "ENG-retirement-113",
    "ENG-retirement-114",
    "ENG-retirement-122",
    "ENG-retirement-128",
    "ENG-retirement-P3-001",
    "ENG-retirement-P3-002",
    "ENG-retirement-P3-003",
    "ENG-retirement-P3-006",
    "ENG-retirement-P4-005",
    "ENG-retirement-P4-009",
    "ENG-retirement-P6-002",
    "ENG-tax-022",
    "ENG-tax-P6-002",
    "ENG-tax-P6-005",
    "ENG-transition-004",
    "ENG-transition-024",
    "ENG-transition-033",
    "ENG-transition-034",
    "ENG-transition-039",
    "ENG-transition-064",
    "ENG-transition-066",
    "ENG-transition-P6-001",
    "ENG-transition-P6-004",
}

TEXT_ONLY_PREFIXES = ("OPEN_TEXT", "FIXED_TEXT", "REPORT_TO_OWNER", "SOURCE_NOTE", "CROSS_REFERENCE", "OUTDATED_NOTE")
OPEN_PREFIXES = ("STILL_OPEN", "OPEN", "CHANGED", "CANNOT_CHECK", "REPORT", "DECLARED")
ANNUITY_TOKENS = ("annuity",)
FILING_TOKENS = {"married_joint": ("joint", "mfj"), "single": ("single",), "head_of_household": ("hoh", "head of household"), "married_separate": ("mfs", "separate"),
                 "qualifying_surviving_spouse": ("qss", "surviving")}
ALL_FILING_WORDS = ("joint", "mfj", "single", "hoh", "mfs", "qss", "head of household", "separate", "surviving")
_FEATS_NEEDING_HOLDINGS = ("has_annuity", "has_gold", "has_crypto", "has_single_stock", "has_munis", "has_taxable_in_scope", "has_taxable_funds", "has_tax_deferred", "has_held_away_plan")


def holdings_features(record: dict | None) -> dict | None:
    """features of a CI-schema record (a current portfolio or a proposal); None when no record is given"""
    if not isinstance(record, dict):
        return None
    F = {k: False for k in _FEATS_NEEDING_HOLDINGS}
    for a in record.get("accounts") or []:
        bucket, scope, atype = a.get("tax_bucket"), a.get("scope"), str(a.get("account_type") or "")
        if bucket == "tax_deferred":
            F["has_tax_deferred"] = True
        if scope == "held_away" and atype.startswith(("plan_", "plan")):
            F["has_held_away_plan"] = True
        if "annuity" in atype:
            F["has_annuity"] = True
        for h in a.get("holdings") or []:
            pt, ec, name = str(h.get("product_type") or ""), str(h.get("exposure_class") or ""), str(h.get("holding_name") or "").lower()
            if "annuity" in pt or ec == "annuity":
                F["has_annuity"] = True
            if ec == "gold_and_commodities":
                F["has_gold"] = True
            if "crypto" in ec or "crypto" in pt:
                F["has_crypto"] = True
            if pt == "stock":
                F["has_single_stock"] = True
            if "muni" in name or "municipal" in name:
                F["has_munis"] = True
            if bucket == "taxable" and scope == "in_scope":
                F["has_taxable_in_scope"] = True
                if pt in ("etf", "mutual_fund", "stock"):
                    F["has_taxable_funds"] = True
    return F


def _txt(x) -> str:
    return " ".join(str(v) for v in x) if isinstance(x, (list, tuple)) else str(x or "")


def build_features(docs: dict, ci: dict | None = None, pis: dict | None = None, profiles: dict | None = None, verdict: str | None = None) -> dict:
    """feature -> {"sources": [..], "reasons": [..]}; only features that are TRUE for at least one source are present.
    docs: the comparison documents (arm -> document); verdict: the delivered verdict (switch / keep); ci: the client's current portfolio record; pis: candidate label -> CI-schema record of the proposal."""
    present = [d for d in docs.values() if d]
    first = present[0] if present else {}
    client = first.get("client") or {}
    cands = first.get("candidates") or []
    F: dict = {}

    def add(name, source, reason):
        e = F.setdefault(name, {"sources": [], "reasons": []})
        if source not in e["sources"]:
            e["sources"].append(source)
        if reason not in e["reasons"]:
            e["reasons"].append(reason)

    add("always", "client", FEATURE_HELP["always"])
    ps = first.get("projection_settings") or {}
    if ps.get("inflation_case") == "path_a":
        add("inflation_path_a", "client", "projection_settings.inflation_case = path_a")
    if (first.get("horizon") or {}).get("label") is None and ps.get("last_age") == 100:
        add("end_age_fixed_100", "client", "projection end age 100 without the longevity horizon")
    if verdict == "keep":
        add("verdict_keep", "client", "the delivered decision is keep")
    state = client.get("state")
    prof = ((profiles or {}).get("states") or {}).get(state) if state else None
    if prof is None or prof.get("has_individual_income_tax") is not False:
        add("state_taxed", "client", "state %s has an individual income tax" % state if prof else "state profile not available: counted as taxed")
    if prof and prof.get("starting_point") == "own_tax_base":
        add("own_base_state", "client", "%s builds its own tax base" % state)
    for d in present:
        for c in d.get("candidates") or []:
            rt = c.get("rt") or {}
            if rt.get("state_tax_complete") is False:
                add("state_tax_refused", c.get("label") or "client", "the state tax was not computed for %s years" % (rt.get("state_tax_missing_years") or "some"))
    if client.get("guaranteed_income_at_start") and client["guaranteed_income_at_start"] > 0:
        add("has_social_security", "client", "guaranteed income at the start of withdrawals %.0f a year" % client["guaranteed_income_at_start"])
    if client.get("loss_limit_source") == "derived_from_current_portfolio":
        add("loss_limit_derived", "client", "no loss tolerance given: derived from the current portfolio")
    wr = (ci or {}).get("wealth_reconciliation") or {}
    if ci is None:
        add("has_excluded_wealth", "client", "current portfolio record not available: counted as present")
    elif (wr.get("excluded_value") or 0) > 0:
        add("has_excluded_wealth", "client", "excluded value %.0f" % wr["excluded_value"])
    # holdings of the current portfolio and of each proposal
    cur = holdings_features(ci)
    for name in _FEATS_NEEDING_HOLDINGS:
        if cur is None:
            add(name, "current portfolio", "current portfolio record not available: counted as present")
        elif cur[name]:
            add(name, "current portfolio", "the current portfolio holds it")
    for c in cands:
        lab, kind = c.get("label"), c.get("kind")
        if kind == "current":
            continue
        if kind == "optimiser" and str(lab).startswith("Income floor"):
            add("income_floor_candidate", lab, "income-floor proposal")
            add("has_annuity", lab, "the income floor is an annuity")
            continue
        if kind == "optimiser":
            add("has_optimiser_pi", lab, "optimiser proposal")
        model = kind == "advisor" and bool(c.get("model_rule"))                  # the illustrative stand-in (it holds core funds only); an advisor's own record is read like any other proposal
        if model:
            add("advisor_candidate", lab, "illustrative advisor proposal")
        pf = holdings_features((pis or {}).get(lab))
        for name in _FEATS_NEEDING_HOLDINGS:
            if model:
                continue                                                         # the illustrative advisor model holds core funds only
            if pf is None:
                add(name, lab, "proposal record not available: counted as present")
            elif pf[name]:
                add(name, lab, "the proposal holds it")
        if c.get("status") not in (None, "ok") or c.get("trusted") is False:
            add("untrusted_candidate", lab, "status %s" % c.get("status"))
        text = _txt(c.get("notes")) + " " + _txt((c.get("bt") or {}).get("flags")) + " " + _txt((c.get("rt") or {}).get("flags"))
        if re.search(r"short(er)? (common )?(window|history)|too few months|fewer than \d+ (common )?months", text, flags=re.I):
            add("short_history", lab, "a short common history limited the back-test")
        if c.get("gate") and (c["gate"].get("G1_loss_tolerance") or {}).get("pass") is False and kind == "current":
            add("current_breaks_loss_limit", "current portfolio", "gate G1 fails for the current portfolio")
    for c in cands:
        if c.get("kind") == "current" and (c.get("gate") or {}).get("G1_loss_tolerance", {}).get("pass") is False:
            add("current_breaks_loss_limit", "current portfolio", "the current portfolio is over the client's loss limit")
    return F


def _holds(F, req) -> list | None:
    """sources for which the requirement is met (None if not): a string = that feature; a tuple = ALL features (the sources of the first one that also hold the others)"""
    if isinstance(req, tuple):
        sets = [set((F.get(r) or {}).get("sources") or []) for r in req]
        if all(sets):
            common = set.intersection(*sets) or set(sets[0])
            return sorted(common)
        return None
    s = (F.get(req) or {}).get("sources")
    return list(s) if s else None


def _row(r: dict) -> dict:
    return {"id": r.get("id"), "component": r.get("component"), "topic": r.get("topic"), "assumption": r.get("assumption_plain_english"), "value_or_rule": r.get("value_or_rule"),
            "impact": r.get("impact"), "status": r.get("status"), "verdict_v2": r.get("verdict_v2"), "verify_method": r.get("verify_method"), "internal_reference": r.get("where")}


def _verified_high(r: dict) -> bool:
    return r.get("impact") == "HIGH" and r.get("verdict_v2") in ("STILL_TRUE", "CHANGED", "NEW") and r.get("verify_method") not in ("cannot_check", "none", None)


def select_rows(reg: dict, F: dict, aspect) -> dict:
    general, conditional, hidden = [], [], []
    for r in reg.get("rows", []):
        if not _verified_high(r):
            continue
        rid = r.get("id")
        if rid in GENERAL_IDS:
            e = _row(r)
            e["aspect"] = aspect(r.get("component", ""))
            general.append(e)
            continue
        reqs = ROW_RULES.get(rid)
        if not reqs:
            hidden.append(rid)
            continue
        applies, because = [], []
        for req in reqs:
            s = _holds(F, req)
            if s:
                applies += [x for x in s if x not in applies]
                names = req if isinstance(req, tuple) else (req,)
                because += [n for n in names if n not in because]
        if applies:
            e = _row(r)
            e["aspect"] = aspect(r.get("component", ""))
            e["applies_to"] = applies
            e["because"] = [{"feature": b, "meaning": FEATURE_HELP.get(b), "reasons": (F.get(b) or {}).get("reasons")} for b in because]
            conditional.append(e)
        else:
            hidden.append(rid)
    return {"general": general, "conditional": conditional, "not_shown_row_ids": hidden}


def select_limitations(reg: dict, F: dict) -> dict:
    shown, hidden_text, hidden_other = [], 0, []
    for d in reg.get("discrepancies", []):
        st, item = str(d.get("status", "")), d.get("item")
        if not st.startswith(OPEN_PREFIXES):
            continue                                                             # fixed or closed items are not limitations
        if st.startswith(TEXT_ONLY_PREFIXES):
            hidden_text += 1
            continue
        reqs = DISC_RULES.get(item)
        applies = []
        for req in reqs or []:
            s = _holds(F, req)
            if s:
                applies += [x for x in s if x not in applies]
        if applies:
            shown.append({"item": item, "area": d.get("area"), "status": st, "what_now": d.get("what_now"), "effect_if_open": d.get("effect_if_open"), "handling": d.get("handling"), "applies_to": applies})
        else:
            hidden_other.append(item)
    return {"shown": shown, "not_shown_text_only": hidden_text, "not_shown_not_applicable": hidden_other}


def state_block(profiles: dict | None, state: str | None, filing_status: str | None, structured_state_tax: dict | None) -> dict:
    """only the client's own state"""
    rec = ((profiles or {}).get("states") or {}).get(state) if state else None
    if not rec:
        return {"state": state, "available": False, "note": "no state profile for this state: see the engine's state-tax output"}
    mine = FILING_TOKENS.get(str(filing_status), ())
    keep = []
    for u in rec.get("unverified") or []:
        low = u.lower()
        words = [w for w in ALL_FILING_WORDS if w in low]
        if not words or any(w in mine for w in words) or any(t in low for t in mine):
            keep.append(u)
    out = {"state": state, "available": True, "law_year": (profiles or {}).get("law_year"), "has_individual_income_tax": rec.get("has_individual_income_tax"), "structure": rec.get("structure"),
           "starting_point": rec.get("starting_point"), "own_tax_base_approximated": rec.get("starting_point") == "own_tax_base", "evidence_status": rec.get("evidence_status"),
           "local_income_tax_applies": rec.get("local_income_tax_applies"), "unverified_for_this_filing_status": keep, "unverified_total": len(rec.get("unverified") or []),
           "retirement_income_rule": rec.get("retirement_income_rule"), "senior_rule": rec.get("senior_rule"), "social_security_rule": rec.get("social_security_rule"),
           "engine_result": structured_state_tax}
    if rec.get("has_individual_income_tax") is False:
        out["note"] = "the state has no individual income tax: nothing is assumed beyond that"
    return out

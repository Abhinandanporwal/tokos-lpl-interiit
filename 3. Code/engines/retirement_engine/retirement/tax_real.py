"""Adapter to the REAL tax engine in tax_engine/ (branch tax-engine-v3, commit 04d3fa5: the v2 engine plus a policy cache and lookup index; RE-157). TEMPORARY in one respect: the persona is
read at persona 0.12.0 (, 30 Nov 2026: the tax engine  reads 0.12.0 natively, so the temporary 0.9.0 converter of RE-86 is retired; persona_converter.py is kept only for older callers).

How the tax engine is used each projected year (2026 law every year, RE-1):
  1. its own bridge reads the converted persona and derives the deduction facts (aged and blind amounts, senior deduction);
  2. its annual federal return is computed from the year's income facts, which the retirement engine created itself
     (regular tax, taxable Social Security, gains and loss carryovers, net investment income tax, the early-withdrawal taxes);
  3. its state pipeline computes the residence-state income tax from that federal result and the persona's state.  (RE-159): where the project's data says the state exempts Social Security, the
     federally taxed part of it (the figure the federal return holds) is first handed to the state calculator as the state's `subtractions`; setting `state_social_security: "off"` gives 's behaviour.

Things this adapter states to the tax engine on the retirement engine's authority (RE-87): the year's records are complete;
no wash sale happened; no credits and no other taxes apply; the standard deduction is used; pre-tax plan contributions are
left out of wages rather than entered as adjustments. A tax the engine cannot compute is never read as zero: a federal
refusal stops the run, a state refusal leaves the state tax empty with the reason."""
import contextlib
import dataclasses
import pathlib
import sys
import time
import decimal
from decimal import Decimal

from . import persona_converter

ROOT = pathlib.Path(__file__).resolve().parent.parent
FILING = {"single": "single", "married_joint": "mfj", "married_separate": "mfs", "head_of_household": "hoh", "qualifying_surviving_spouse": "qss"}
SRC = "retirement-engine"

# RE-154 (the user, 19 Nov: the thresholds that the law indexes are inflation-adjusted).  The engine works in 2026 dollars, so a threshold that is INDEXED by law stays constant in these dollars,
# and a threshold that statute leaves FIXED in nominal dollars must SHRINK in them: real amount = 2026 amount / price level.  The fixed (not indexed) federal amounts read by this adapter's tax calls, each
# named "not indexed" in our own tax data (topics LAW-02, FED-04, FED-11) or fixed by statute text: Social Security base and adjusted base amounts (IRC 86(c)), the net investment income tax threshold (IRC 1411),
# the capital-loss deduction limit (IRC 1211(b)) and the additional Medicare tax threshold (IRC 3101(b)(2)).  Everything else (brackets, standard deduction, senior deduction, capital-gain breakpoints,...) is indexed.
# State amounts are NOT split (limitation: the state pipeline keeps real-constant amounts; 78 state rows say "not indexed" in the data).
_CTX = decimal.Context(prec=60, rounding=decimal.ROUND_HALF_UP)       # a plain context: the tax engine runs under one that traps Inexact, and price-level divisions are not exact


def _real_dollars(value, level):
    """a statute-fixed amount in 2026 dollars: value / price level, rounded to the cent (an unrounded quotient made the tax engine stop with decimal.Inexact in far-future years)"""
    return _CTX.quantize(_CTX.divide(value, level), Decimal("0.01"))


# MEASURE VERSION: one tax engine, one set of price-level rule tables and one Social Security rule cache PER PROCESS, shared by every RealTax.
# The comparison harness calls project once per (candidate, 4-path chunk), and each call built a new engine (decoding the rule table) and rebuilt every
# yearly rule table. Nothing shared here depends on the persona, the facts or the settings (the engine reads data files only; the tables are keyed by price
# level), and a process runs one tax call at a time, so the _at_level swap of the engine's policy is not re-entered. The per-run state (result cache, notes,
# counters) stays per RealTax, so a run's flags and latency are those of the run alone.
import os as _os
from . import fast_federal
USE_FAST = _os.environ.get("TAX10X_FAST", "1") != "0"          # tax_engine_10x: 0 = the reference engine only (to compare the two in the same code)
_SHARED = {"engine": None, "scaled": {}, "ss": {}}


NOT_INDEXED_FEDERAL = frozenset({"ss_base_amount", "ss_adjusted_base_amount", "niit_threshold", "capital_loss_limit", "additional_medicare_threshold"})


def _m(x):
    return "%.2f" % x


class RealTax:
    def __init__(self, persona, settings):
        engine_dir = str(ROOT / "tax_engine")
        if engine_dir not in sys.path:
            sys.path.insert(0, engine_dir)
        from annual_tax import persona_ci_bridge, state_pipeline          # the tax engine's own modules
        from annual_tax.engine import AnnualTaxEngine
        self._bridge, self._state = persona_ci_bridge, state_pipeline
        if _SHARED["engine"] is None:
            _SHARED["engine"] = AnnualTaxEngine()
        self.engine = _SHARED["engine"]
        self.policy_id = self.engine.policy.selected_federal_bundle.identity
        from annual_tax import persona_facts                                 #: the tax engine  reads persona 0.12.0 natively (CURRENT_PERSONA_VERSION);
        self.persona, _notes = persona_facts.upgrade_persona(persona)        # the 0.9.0 down-conversion (RE-86) is no longer needed: same taxes, checked on the test cases
        filing = self.persona["household"]["filing_status"]
        if filing not in FILING:
            raise ValueError("filing status %r is not supported by the tax adapter" % filing)
        self.filing = FILING[filing]
        self.cache, self.calls, self.hits, self.seconds, self.slowest = {}, 0, 0, 0.0, 0.0
        self.notes = set()
        self.by_law = settings.get("tax_thresholds") == "indexed_by_law"
        self.state_ss = settings.get("state_social_security", "subtract")             # RE-159
        self.age_split = settings.get("state_age65_split", "on")                      # RE-160
        if self.age_split not in ("on", "off"):
            raise ValueError("settings.state_age65_split must be 'on' or 'off', not %r" % (self.age_split,))
        if self.state_ss not in ("subtract", "off"):
            raise ValueError("settings.state_social_security must be 'subtract' or 'off', not %r" % (self.state_ss,))
        self.rx = settings.get("state_retirement_exclusion", "on")                    #  (21 Nov 2026)
        self.own_base = settings.get("state_own_base_approximation", "on")             #  (21 Nov 2026)
        self.pp_statement = settings.get("state_public_pension_without_social_security", "off")      #  (M-069): the client states that a government pension is based on service that earned no Social Security credit (Vermont, Minnesota)
        if self.pp_statement not in ("on", "off"):
            raise ValueError("settings.state_public_pension_without_social_security must be on or off, not %r" % (self.pp_statement,))
        for name, val in (("state_retirement_exclusion", self.rx), ("state_own_base_approximation", self.own_base)):
            if val not in ("on", "off"):
                raise ValueError("settings.%s must be on or off, not %r" % (name, val))
        self._ss_cache = _SHARED["ss"]
        self._scaled_cache = _SHARED["scaled"]
        self.scaled_levels = set()
        self._ded_cache = {}

    def _scaled(self, level):
        """(bundle, rows, identity) with the fixed-by-statute federal amounts divided by the price level; cached per level"""
        key = round(level, 6)
        if key not in self._scaled_cache:
            from annual_tax.policy_catalog import PolicyBundle
            pol = self.engine.policy
            bundle = pol.selected_federal_bundle
            d = Decimal(str(key))
            facts = tuple(dataclasses.replace(x, value=_real_dollars(x.value, d)) if (x.parameter in NOT_INDEXED_FEDERAL and x.unit == "usd" and x.jurisdiction == "FED") else x for x in bundle.facts)
            new = PolicyBundle(bundle.bundle_id, bundle.law_year, facts)
            base = pol.rows
            swap = {}
            for r in base:
                if r.get("param") in NOT_INDEXED_FEDERAL and r.get("unit_std") == "usd" and r.get("value_std"):
                    swap[id(r)] = dict(r, value_std=str(_real_dollars(Decimal(r["value_std"]), d)))
            rows = [swap.get(id(r), r) for r in base]                    # a shallow list for the code that scans policy.rows directly
            self._scaled_cache[key] = (new, rows, new.identity, swap, base)
        self.scaled_levels.add(key)
        return self._scaled_cache[key]

    @contextlib.contextmanager
    def _at_level(self, level):
        if not self.by_law or abs(level - 1.0) < 1e-9:
            yield self.policy_id
            return
        new, rows, ident, swap, base = self._scaled(level)
        pol = self.engine.policy
        old_b, old_r = pol.selected_federal_bundle, pol.rows
        pol.selected_federal_bundle, pol.rows = new, rows
        pol._swap, pol._swap_base = swap, base                          # Policy.find: index on the base rows, hand out the scaled copies
        try:
            yield ident
        finally:
            pol.selected_federal_bundle, pol.rows = old_b, old_r
            pol._swap = None

    def __call__(self, f):
        key = (f["year"], tuple(sorted((k, round(v, 2)) for k, v in f.items() if isinstance(v, float))),
               tuple((e["kind"], e["birth_date"], round(e["amount"], 2)) for e in f["early_events"]),
               tuple(sorted((k, o, round(v, 2)) for k, d in (f.get("retirement_streams") or {}).items() for o, v in d.items())),
               tuple(sorted((k, round(v, 2)) for k, v in (f.get("ss_people") or {}).items())), bool(f.get("pension_without_ss")))      # M-071: both change the state tax
        if key in self.cache:
            self.hits += 1
        else:
            t0 = time.perf_counter()
            self.cache[key] = self._compute(f)
            dt = time.perf_counter() - t0
            self.seconds += dt
            self.slowest = max(self.slowest, dt)
        return self.cache[key]

    def _age_blind_split(self, n_ab):
        """(age65_count, blind_count) of the return (RE-160).  The tax engine's bridge counts every person aged 65 or more and every blind person (one who is both counts twice) in `eligible_age_blind_count`;
        the state calculator's senior rules (AZ KY MT NM OH SC WV) are used only when it is told the split.  (None, None) = no age or blindness claim, or the setting is off ( behaviour)."""
        if self.age_split != "on" or not n_ab:
            return None, None
        hh = self.persona["household"]
        people = [hh["primary"]] + ([hh["spouse"]] if self.filing == "mfj" and isinstance(hh.get("spouse"), dict) else [])
        blind = sum(1 for p in people if p.get("is_blind") is True)
        if blind > n_ab:
            return None, None
        return n_ab - blind, blind

    def _filer_ages(self, year):
        """every filer's age at the end of the year (the year minus the birth year): the primary and, on a joint return, the spouse (RE-161)"""
        hh = self.persona["household"]
        people = [hh["primary"]] + ([hh["spouse"]] if self.filing == "mfj" and isinstance(hh.get("spouse"), dict) else [])
        return [int(year) - int(str(p["date_of_birth"])[:4]) for p in people]

    def _filer_ss(self, f):
        """each filer's Social Security of the year, in the order of _filer_ages (the primary and, on a joint return, the spouse): Rhode Island uses the real shares (M-071); None when the projection did not keep them"""
        ss = f.get("ss_people")
        if not ss:
            return None
        hh = self.persona["household"]
        who = ["primary"] + (["spouse"] if self.filing == "mfj" and isinstance(hh.get("spouse"), dict) else [])
        return [Decimal(str(round(ss.get(w, 0.0), 2))) for w in who]

    def _ss_treatment(self, state):
        """the state's Social Security rule (state_social_security.treatment), looked up once per state"""
        if state not in self._ss_cache:
            from . import state_social_security
            rule = self.engine.state_rules().rules.get(state)
            self._ss_cache[state] = state_social_security.treatment(state, getattr(rule, "provisions", ()) if rule is not None else ())
        return self._ss_cache[state]

    def _ss_notes(self, state, info, outcome):
        applied = outcome == "subtracted"
        if info["action"] == "subtract" and applied:
            self.notes.add("state tax of %s: the federally taxed Social Security was subtracted because the state exempts it (source: %s); the state's other additions and subtractions "
                           "(for example pension and retirement-income exclusions: applied as far as the retirement rules model them, see the V8 note) are not all applied (RE-159)" % (state, info["source"]))
        elif info["action"] == "not_in_data":
            self.notes.add("state tax of %s includes the federally taxed Social Security: the state's Social Security rule is not in our tax data or in the tax engine's record, so nothing was subtracted "
                           "and the state tax may be too high (RE-159)" % state)
        elif info["action"] == "conflict":
            self.notes.add("state tax of %s includes the federally taxed Social Security: our data and the tax engine's record disagree (%s), so nothing was subtracted (RE-159)" % (state, info["source"]))
        elif applied:
            self.notes.add("state tax of %s: the federally taxed Social Security was subtracted because the state's rule applies (%s; source: %s); the state's other additions and subtractions "
                           "(for example pension and retirement-income exclusions: applied as far as the retirement rules model them, see the V8 note) are not all applied (RE-161)" % (state, info["action"], info["source"]))
        elif outcome == "taxed_as_federal":
            self.notes.add("state tax of %s includes the federally taxed Social Security because the state taxes it as the federal return does (source: %s) (RE-161)" % (state, info["source"]))
        elif outcome == "agi_above_limit":
            self.notes.add("state tax of %s includes the federally taxed Social Security: federal AGI is above the limit under which the state exempts Social Security, so nothing was subtracted (RE-161)" % state)
        elif outcome in ("age_condition_not_met", "age_unknown"):
            self.notes.add("state tax of %s includes the federally taxed Social Security: the state's full Social Security subtraction needs every filer to be at or above its age and the state's other rules for younger filers are not modelled, "
                           "so nothing was subtracted and the state tax may be too high (RE-161)" % state)
        elif outcome == "limit_missing":
            self.notes.add("state tax of %s includes the federally taxed Social Security: the state's limit is missing from our tax data, so nothing was subtracted (RE-161)" % state)
        elif outcome == "partial":
            self.notes.add("state tax of %s: part of the federally taxed Social Security was subtracted by the state's worksheet (%s; source: %s) (V8)" % (state, info["action"], info["source"]))
        elif outcome == "worksheet_inputs_missing":
            self.notes.add("state tax of %s includes the federally taxed Social Security: the state's worksheet needs figures the federal result did not hold, so nothing was subtracted (V8)" % state)
        elif outcome == "credit_in_state_calculator":
            self.notes.add("state tax of %s: Social Security is not subtracted; the state gives a credit instead (Social Security benefits credit or retirement credit, tax year 2025 rules), applied by the tax engine's state calculator (V10)" % state)
        elif outcome == "conditional_not_modelled":
            self.notes.add("state tax of %s includes the federally taxed Social Security: the state's rule depends on a phase-out or a worksheet that the engine does not model, so nothing was subtracted and the state tax may be too high (RE-161)" % state)

    def latency(self):
        """Time spent inside the tax engine during this run (federal and state together)."""
        return {"calls": self.calls, "repeat_requests_answered_from_memory": self.hits, "total_seconds": round(self.seconds, 3),
                "average_ms": round(1000 * self.seconds / self.calls, 2) if self.calls else None, "slowest_ms": round(1000 * self.slowest, 2)}

    def _compute(self, f):
        with self._at_level(float(f.get("price_level", 1.0))) as policy_id:
            return self._compute_at(f, policy_id)

    def _deduction(self, year):
        """the standing-deduction facts of a year: they depend on the persona, the filing status and the year only (cached per RealTax)"""
        d = self._ded_cache.get(year)
        if d is None:
            d = self._ded_cache[year] = self._bridge.derive_standing_deductions(
                self.persona, self.filing, year, {"method": "basic_standard", "eligible": True, "itemized_amount": None, "source_id": SRC}, [])
        return d

    def _mfs_lived_with_spouse(self):
        """Married filing separately: did the spouses live together at any time in the year? The persona holds the answer (household.mfs_facts.lived_apart_all_year);
        the tax engine's own persona bridge reads it the same way. None for every other filing status, and when the persona does not say."""
        if self.filing != "mfs":
            return None
        mfs = (self.persona.get("household") or {}).get("mfs_facts")
        if isinstance(mfs, dict) and mfs.get("lived_apart_all_year") is not None:
            return not bool(mfs["lived_apart_all_year"])
        return None

    def _federal_reference(self, f, policy_id, year, deduction):
        """the reference engine's federal answer (facts record built exactly as before); used for every call the fast path does not cover"""
        scope = "projection-%d" % year
        noncapital = (f["wages"] - f["pre_tax_contributions"] + f["interest"] + f["ordinary_dividends"] + f["qualified_dividends"]
                      + f["other_income_taxable"] + f["tax_deferred_withdrawals_taxable"] + f["roth_withdrawals_taxable"]
                      + f["annuity_income_taxable"] + f["excluded_wealth_withdrawals"])
        income = {"noncapital_income": _m(noncapital), "adjustments": "0", "qualified_dividends": _m(f["qualified_dividends"]),
                  "scope_supported": True, "source_id": SRC}
        if f["social_security"] > 0:
            income["social_security"] = {"benefits_received": _m(f["social_security"]), "tax_exempt_interest": _m(f["tax_exempt_interest"]),
                                         "mfs_lived_with_spouse": self._mfs_lived_with_spouse(), "adjustments_all_deductible_in_worksheet": True, "source_id": SRC}
        events = []
        for name, character, amount in (("short", "short_term", f["short_term_gain"]), ("long", "long_term", f["long_term_gain"] + f["capital_gain_distributions"]), ("collectible", "long_term", f.get("collectibles_gain", 0.0))):
            if abs(amount) >= 0.005:
                events.append({"event_id": "%s-%d" % (name, year), "scope_id": scope, "owner_id": "household", "account_id": "portfolio",
                               "date": "%d-07-01" % year, "character": character, "adjusted_gain": _m(amount), "source_id": SRC, **({"collectible": True} if name == "collectible" else {})})
        facts = {
            "schema_version": "annual_federal_facts", "event_year": year, "selected_policy_id": policy_id, "return_scope_id": scope,
            "filing_status": self.filing,
            "coverage": {"start_date": "%d-01-01" % year, "end_date": "%d-12-31" % year, "owners": ["household"], "accounts": ["portfolio"],
                         "income_sources": ["all"], "complete": True, "source_id": SRC},
            "wash_status": {"final": True, "pending": False, "coverage_start": "%d-12-01" % (year - 1), "coverage_end": "%d-01-31" % (year + 1), "source_id": SRC},
            "capital_events": events,
            "prior_carryovers": {"short": _m(f["carry_short_loss"]), "long": _m(f["carry_long_loss"]), "source_id": SRC},
            "income": income, "deduction": deduction,
            "tax_computation": {"rate_schedule_applicable": True, "worksheet_applicable": True, "source_id": SRC},
            "niit": {"applicability": "computed", "magi": None, "investment_income": _m(f["interest"] + f["ordinary_dividends"]), "source_id": SRC},
            "credits": {"nonrefundable_eligible": "0", "source_id": SRC},
            "other_taxes": {"pre_credit": "0", "post_credit_excluding_niit": "0", "complete": True, "source_id": SRC},
        }
        if f.get("self_employment_profit", 0.0) >= 400.0:                # the 400 minimum is a caller fact, absent from the tax tables
            facts["self_employment"] = {
                "schema_version": "self_employment_tax_facts_v1", "tax_year": int(self.engine.policy.target_year), "taxpayer_id": "primary",
                "businesses": [{"business_id": "business-1", "net_profit_or_loss": _m(f["self_employment_profit"]), "profit_is_net_of_expenses": True,
                                "subject_to_se_tax": True, "is_farm": False, "source_id": SRC}],
                "social_security_wages_already_taxed": "0", "net_earnings_meet_filing_threshold": True, "church_employee_income": "0",
                "optional_method_elected": "none", "exempt_from_se_tax": False}
        early = [e for e in f["early_events"] if e["amount"] >= 0.005]
        if early:
            facts["early_distributions"] = {"schema_version": "early_distribution_facts_v1", "tax_year": year, "return_scope_id": scope, "distributions": [
                {"event_id": "early-%d-%d" % (year, i), "kind": e["kind"], "additional_tax_base": _m(e["amount"]), "birth_date": e["birth_date"],
                 "distribution_date": "%d-01-01" % year, "exception_applies": False} for i, e in enumerate(early)]}
        try:
            res = self.engine.calculate_annual_return_v1(facts)
        except Exception as exc:                                   # the tax engine raises on input it will not accept
            raise ValueError("the tax engine refused the facts of %d: %s" % (year, str(exc)[:200]))
        return res

    def _compute_at(self, f, policy_id):
        self.calls += 1
        year = f["year"]
        deduction = self._deduction(year)
        res = fast_federal.direct(self, f, policy_id, deduction) if USE_FAST else None      # tax_engine_10x: exact fast path; None = not covered
        if res is None:
            res = self._federal_reference(f, policy_id, year, deduction)
        if res.get("total_tax") is None:
            raise ValueError("the tax engine could not compute the federal tax of %d: %s" % (year, "; ".join(str(i) for i in res.get("issues", []))[:300]))
        inner = res["federal_return"]
        calc = inner["calculation"]
        total_federal = float(res["total_tax"])
        comp = (res.get("components") or {}).get("early_distribution_additional_tax") or {}
        early_tax = float(comp["total_additional_tax"]) if comp.get("total_additional_tax") is not None else 0.0
        se_comp = (res.get("components") or {}).get("self_employment_tax") or {}
        se_tax = float(se_comp["self_employment_tax"]) if se_comp.get("self_employment_tax") is not None else 0.0
        details = deduction.get("standard_details") or {}
        n_ab = int(details.get("eligible_age_blind_count") or 0)
        group = self._state.state_group_from_persona(self.persona, n_ab, *self._age_blind_split(n_ab))             # RE-160: the split lets the state's senior rule apply
        attested, ss_info, ss_sub, ss_outcome = None, None, 0.0, None
        if self.state_ss == "subtract" and f["social_security"] > 0:                    # RE-159: the part of Social Security the federal return taxed is not taxed by an exempting state
            ss_info = self._ss_treatment(group.get("state"))
            ss = inner.get("social_security")
            if not isinstance(ss, dict) or ss.get("taxable_benefits") is None:         # never a silent skip: that would make  equal  without a word
                raise ValueError("the tax engine's federal result of %d holds no taxable Social Security figure although benefits were entered: the state subtraction cannot be computed" % year)
            taxable_ss = Decimal(str(ss["taxable_benefits"]))
            from . import state_social_security                                         # RE-161: the rule may need the federal AGI and the filers' ages
            amount, ss_outcome = state_social_security.decide(ss_info, self.filing, taxable_ss, Decimal(str(calc["adjusted_gross_income"])), self._filer_ages(year),
                                                              Decimal(str(round(float(f.get("price_level", 1.0)), 6))) if self.by_law else Decimal(1),
                                                              benefits=None if ss.get("benefits_received") is None else Decimal(str(ss["benefits_received"])),
                                                              provisional=None if ss.get("provisional_income") is None else Decimal(str(ss["provisional_income"])),
                                                              first_base=None if ss.get("base_amount") is None else Decimal(str(ss["base_amount"])), benefits_by_person=self._filer_ss(f))
            if amount > 0:
                attested = {"subtractions": str(amount)}
                ss_sub = float(amount)
        se_inc = float(f.get("state_exempt_income") or 0.0)                              # M-071: interest the client says the state exempts (US obligations) is subtracted from the state base
        if se_inc > 0.005:
            attested = dict(attested or {})
            attested["subtractions"] = str(Decimal(attested.get("subtractions", "0")) + Decimal(str(round(se_inc, 2))))
            self.notes.add("state tax of %s: %.2f of interest that the state exempts (US obligations: the statement of the client, or the US-obligation share of the income of a fund from the tax document of its sponsor) was subtracted from the state base (M-071, M-072)" % (group.get("state"), se_inc))
        #: the typed retirement income and the filers' ages go to the state calculator, which excludes what the state's rule excludes (annual_tax/state_tax/retirement_exclusion.py) and
        # passes the amount on as retirement_deduction_claimed; the own-tax-base states are approximated by the federal AGI when the setting says so
        add_inc = float(f.get("state_added_income") or 0.0)                              # M-072 (D171): the interest of municipal bonds of other states, taxed by the state (the split by state published by the sponsors of the funds)
        if add_inc > 0.005:
            attested = dict(attested or {})
            attested["additions"] = str(Decimal(attested.get("additions", "0")) + Decimal(str(round(add_inc, 2))))
            self.notes.add("state tax of %s: %.2f of tax-exempt interest of bonds of other states was added to the state base (M-072)" % (group.get("state"), add_inc))
        streams = f.get("retirement_streams") or {}
        if self.rx == "on" and streams:
            typed = {k: {o: str(round(v, 2)) for o, v in d.items() if v > 0} for k, d in streams.items() if any(v > 0 for v in d.values())}
            if typed:
                attested = dict(attested or {})
                attested["retirement_streams"] = typed
                attested["people_ages"] = self._filer_ages(year)
                attested["ss_gross"] = str(round(f["social_security"], 2))
                attested["ss_subtracted"] = str(ss_sub)
                if self.pp_statement == "on":                                            # M-072: the whole return; a flagged pension carries its own statement in its stream key
                    attested["statements"] = ["service_without_social_security"]
                if self.by_law:
                    attested["limit_divisor"] = str(round(float(f.get("price_level", 1.0)), 6))
        if group.get("state") == "UT":                                                  #  (M-069): the Utah credits need the taxable Social Security, the tax year and the ages (retirement credit: born 1952 or before)
            attested = dict(attested or {})
            attested["tax_year"] = year
            attested["tax_exempt_interest"] = str(round(f["tax_exempt_interest"], 2))            # M-071: the Utah credit phase-outs add the federal tax-exempt interest
            attested["people_ages"] = self._filer_ages(year)
            ss_ut = inner.get("social_security")
            if f["social_security"] > 0 and isinstance(ss_ut, dict) and ss_ut.get("taxable_benefits") is not None:
                attested["ss_taxable"] = str(ss_ut["taxable_benefits"])
        se_ded = res.get("self_employment_deduction")                                    #  (M-070): Alabama does not allow the deduction for half the self-employment tax: the pipeline adds it back
        if group.get("state") == "AL" and se_ded not in (None, "0", 0):
            attested = dict(attested or {})
            attested["se_deduction"] = str(se_ded)
        if self.own_base == "on" and group.get("state") in ("AL", "AR", "MA", "MS", "NJ", "PA"):
            attested = dict(attested or {})
            attested["own_base_approximation"] = True
        state = self._state.calculate_state(self.engine, group, self.filing, inner, attested, light=USE_FAST)
        rx_detail = state.get("retirement_exclusion")
        if rx_detail is not None:
            self.notes.add("state tax of %s: the state's retirement-income exclusion was applied (%s; status %s%s) (V8)" % (state.get("state"), rx_detail["amount"], rx_detail["status"], ("; not modelled: " + rx_detail["not_modelled"]) if rx_detail.get("not_modelled") else ""))
        if state.get("own_base_approximation"):
            self.notes.add("state tax of %s: the state builds its income on its own form lines; the federal AGI was used as the start (an approximation, V8): %s" % (state.get("state"), state.get("own_base_known_differences", "")[:300]))
        state_tax = float(state["income_tax"]) if state.get("income_tax") is not None else None
        if state_tax is None:
            self.notes.add("state tax of %s is not computed: the tax engine answered %s (%s)"
                           % (state.get("state"), state.get("status"), ", ".join(state.get("issues", []))[:160]))
        else:
            if state.get("before_state_adjustments"):
                self.notes.add("state tax of %s is before the state's own additions and subtractions (for example its treatment of retirement income or Social Security): %s"
                               % (state.get("state"), ", ".join(state.get("provisions_needing_caller_facts", []))[:200] or "none listed"))
            if state.get("assumed_base_rule_elements"):
                self.notes.add("state tax of %s rests on assumed base-rule cells: %s" % (state.get("state"), ", ".join(state["assumed_base_rule_elements"])))
        if ss_info is not None:
            self._ss_notes(group.get("state"), ss_info, ss_outcome)
        carry = (inner.get("capital") or {}).get("carryovers") or {}
        return {
            "federal_income_tax": total_federal - early_tax - se_tax, "additional_tax_early_withdrawal": early_tax, "self_employment_tax": se_tax, "state_tax": state_tax,
            "total": total_federal + (state_tax or 0.0),
            "carry_short_loss": float(carry.get("short_term") or 0.0), "carry_long_loss": float(carry.get("long_term") or 0.0),
            "detail": {"adjusted_gross_income": float(calc["adjusted_gross_income"]), "deduction": float(calc["deduction"]) + float(calc.get("senior_deduction") or 0.0),
                       "taxable_income": float(calc["taxable_income"]), "net_investment_income_tax": float(calc.get("niit") or 0.0),
                       "state_status": state.get("status"), "federal_status": res.get("status"),
                       "state_social_security": {"mode": self.state_ss, "action": None if ss_info is None else ss_info["action"], "subtracted": ss_sub},
                       "state_social_security_outcome": ss_outcome,
                       "state_retirement_exclusion": None if rx_detail is None else rx_detail["amount"], "state_own_base_approximation": bool(state.get("own_base_approximation"))},
            "tax_part": "real tax engine (branch tax-engine-v3, persona converted to 0.9.0)",
            "not_covered": ["local tax", "state additions and subtractions other than Social Security" if self.state_ss == "subtract" else "state additions and subtractions", "credits", "itemized deductions", "alternative minimum tax", "Medicare premium surcharges", "additional Medicare tax"],
        }

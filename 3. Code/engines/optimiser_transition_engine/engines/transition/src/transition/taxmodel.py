"""One-off transition tax, computed INSIDE the transition engine (decision D05: the tax engine takes holdings and returns annual tax only).

Method (D32): MARGINAL. transition_tax = T(baseline + events) - T(baseline) for tax year 2026, federal + state. Never an average rate.
Parameters come ONLY from reference/tax_params_2026.csv (frozen from TAX_DATA_STANDARD by freeze_tax_params.py).

COLLECTIBLES (D155, 18 Nov 2026): a long-term gain on a collectible is taxed at the ordinary rate, never above 28% (26 USC 1(h)(1)(A)-(F)). `Events.coll` is the collectible part of `lt` (a subset, signed); the cap comes
from reference/tax_params_2026_collectibles.csv (our final data, FED-03). With coll = 0 every figure is bit-identical to before.

SIMPLIFICATIONS (all listed in docs/04_LIMITATIONS.md): state taxable income is taken equal to federal taxable income and capital gains are taxed as
ordinary income by the state; no state deductions/exemptions/credits; no local tax; no AMT; no IRMAA/ACA cliffs (flagged, not priced); Social Security
taxability uses the standard provisional-income formula; the persona's unknown income amounts are flagged, not guessed.
"""
import csv
import datetime as dt

from . import localtax, statetax
import os
from dataclasses import dataclass, field

PARAMS = os.path.join(os.path.dirname(__file__), "..", "..", "reference", "tax_params_2026.csv")
FS_MAP = {"single": "single", "married_joint": "mfj", "married_separate": "mfs", "head_of_household": "hoh", "qualifying_surviving_spouse": "qss"}
NII_TYPES = {"interest", "ordinary_dividends", "qualified_dividends", "rental", "royalties"}
ORD_TYPES = {"pension", "annuity", "rental", "business", "part_time", "interest", "ordinary_dividends", "royalties", "alimony", "unemployment", "trust_distribution", "other"}
SPONSOR_KIND = {"federal": "government_pension", "state_local_government": "government_pension", "military": "military_pension"}


def _stream_kind(s):
    """D161: the kind of retirement income a persona `other_income` stream is, for the state's exclusion (None = not a retirement stream; a railroad pension has its own state rules: not modelled)"""
    if s.get("type") == "annuity":
        return None                                      # not told apart from a commercial annuity (taxed by IL, MS, PA): not typed, nothing is excluded
    if s.get("type") == "pension":
        return None if s.get("sponsor_type") == "railroad" else SPONSOR_KIND.get(s.get("sponsor_type"), "private_pension")
    return None


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


class TaxParams:
    def __init__(self, path=PARAMS):
        self.rows = list(csv.DictReader(open(path, encoding="utf-8")))
        extra = os.path.join(os.path.dirname(path), "tax_params_2026_mfs_lived_apart.csv")           # D146: the married-separate-lived-apart Social Security base amounts (a separate file: tax_params_2026.csv keeps its checksum)
        if os.path.exists(extra):
            self.rows += list(csv.DictReader(open(extra, encoding="utf-8")))
        extra2 = os.path.join(os.path.dirname(path), "tax_params_2026_collectibles.csv")         # D155: the 28% cap on the long-term gain tax on collectibles (a separate file, same pattern: tax_params_2026.csv keeps its checksum)
        if os.path.exists(extra2):
            with open(extra2, encoding="utf-8") as f2:
                self.rows += list(csv.DictReader(f2))
        extra3 = os.path.join(os.path.dirname(path), "tax_params_2026_deferral_limits.csv")          # L-015 (18 Nov): the employee elective-deferral limits, so a worker's pay can be read net of the pre-tax deferral
        if os.path.exists(extra3):
            with open(extra3, encoding="utf-8") as f3:
                self.rows += list(csv.DictReader(f3))
        extra4 = os.path.join(os.path.dirname(path), "tax_params_2026_selfemp.csv")          # D-034 (19 Nov): self-employment tax and the 20% qualified business income deduction, copied from the final data rows
        if os.path.exists(extra4):
            with open(extra4, encoding="utf-8") as f4:
                self.rows += list(csv.DictReader(f4))
        extra5 = os.path.join(os.path.dirname(path), "tax_params_2026_senior.csv")          # D169 (23 Nov 2026, M-072): the enhanced deduction for seniors, copied from the final data rows
        if os.path.exists(extra5):
            with open(extra5, encoding="utf-8") as f5:
                self.rows += list(csv.DictReader(f5))
        self.fed_br, self.std, self.ltcg, self.niit_thr, self.const = {}, {}, {}, {}, {}
        self.ss = {}
        self.state_br, self.state_kind = {}, {}
        for r in self.rows:
            k = r["kind"]
            if k == "fed_bracket":
                self.fed_br.setdefault(r["filing_status"], []).append((int(r["idx"]), _f(r["lower"]), _f(r["upper"]), _f(r["rate"])))
            elif k == "fed_std_ded":
                self.std[r["filing_status"]] = _f(r["value"])
            elif k == "fed_ltcg":
                self.ltcg[r["filing_status"]] = (_f(r["lower"]), _f(r["upper"]))
            elif k == "fed_ss":
                self.ss[r["filing_status"]] = (_f(r["lower"]), _f(r["upper"]), _f(r["value"]))
            elif k == "fed_niit":
                self.niit_thr[r["filing_status"]] = _f(r["value"])
            elif k == "fed_const":
                self.const[(r["param"], r["filing_status"])] = _f(r["value"])
            elif k == "state_bracket":
                self.state_br.setdefault((r["jurisdiction"], r["filing_status"]), []).append((int(r["idx"]), _f(r["lower"]), _f(r["upper"]), _f(r["rate"])))
            elif k in ("state_none", "state_missing", "state_flat"):
                self.state_kind[r["jurisdiction"]] = (k, _f(r["rate"]))
        for v in self.fed_br.values():
            v.sort()
        for v in self.state_br.values():
            v.sort()
        self.team_state = True                         # D116: False = the old state model (tests compare the two)
        self.niit_rate = self.const[("niit_rate", "all")]
        self.early_rate = self.const[("early_distribution_additional_tax", "all")]
        self.rate_lo, self.rate_mid, self.rate_hi = (self.const[("ltcg_rate_low", "all")], self.const[("ltcg_rate_mid", "all")], self.const[("ltcg_rate_high", "all")])
        c = self.const
        self.se_ok = all(c.get((k, "all")) is not None for k in ("se_oasdi_rate", "se_medicare_rate", "se_net_earnings_factor", "se_tax_deduction_share", "se_wage_base_oasdi"))     # False when the file is missing: no SE tax (the old behaviour, flagged)
        self.qbi_ok = all(c.get((k, "all")) is not None for k in ("qbi_deduction_rate_business_component", "qbi_deduction_rate_taxable_income_cap", "qbi_threshold_amount"))
        self.qbi_thr = {fs: (c.get(("qbi_threshold_amount", fs)) if c.get(("qbi_threshold_amount", fs)) is not None else c.get(("qbi_threshold_amount", "all"))) for fs in ("single", "mfj", "mfs", "hoh", "qss")}
        self.addl_ok = c.get(("additional_medicare_rate", "all")) is not None and all(c.get(("additional_medicare_threshold", f)) is not None for f in ("single", "mfj", "mfs", "hoh", "qss"))
        self.sep_ok = c.get(("annual_additions_limit_415c", "all")) is not None
        self.senior_ok = all(c.get((k, "all")) is not None for k in ("senior_deduction", "senior_deduction_phaseout_rate")) and all(c.get(("senior_phaseout_threshold", f)) is not None for f in ("single", "mfj", "hoh"))      # False when the file is missing: no senior deduction (the M-071 behaviour)
        self.passive_ok = all(c.get((k, "all")) is not None for k in ("passive_allowance_max", "passive_phaseout_start", "passive_phaseout_end"))
        self.ebl_ok = all(c.get(("excess_business_loss_threshold", f)) is not None for f in ("single", "mfj", "mfs", "hoh", "qss"))
        self.coll_rate = self.const.get(("collectibles_max_rate", "all"))        # None when the file is missing: a collectible gain then cannot be priced and `tax` refuses (never silently taxed as a plain gain)

    @staticmethod
    def _prog(brs, ti):
        t = 0.0
        for idx, lo, up, rate in brs:
            if idx >= 100:  # surtax rows: additive marginal rate above `lo`
                t += rate * max(0.0, min(ti, up if up is not None else ti) - lo)
            else:
                top = ti if up is None else min(ti, up)
                if top > lo:
                    t += rate * (top - lo)
        return t

    def fed_ordinary(self, ti, fs):
        return self._prog(self.fed_br[fs], ti)

    def fed_pref(self, ord_ti, pref_ti, fs):
        c0, c15 = self.ltcg[fs]
        s, e = ord_ti, ord_ti + pref_ti
        a0 = max(0.0, min(e, c0) - s)
        a15 = max(0.0, min(e, c15) - max(s, c0))
        a20 = max(0.0, e - max(s, c15))
        return self.rate_lo * a0 + self.rate_mid * a15 + self.rate_hi * a20

    def fed_with_collectibles(self, ti, adj_gain, coll, fs):
        """26 USC 1(h)(1)(A)-(F) with a 28%-rate (collectibles) gain and no unrecaptured section 1250 gain. Same structure as the annual tax engine's `capital_gain_tax_with_collectibles`.
        ti = taxable income; adj_gain = qualified dividends + the 0/15/20 long-term gain (net capital gain WITHOUT the 28% gain); coll = the 28% rate gain (already inside ti).
        (A) regular rates on max(ti - net capital gain, min(Y, ti - adj_gain)), Y = the top of the last ordinary band below 25%;  (B)-(D) 0 / 15 / 20% on the adjusted net gain, the 15% limit measured
        WITHOUT the 28% gain;  (F) 28% on what is left of ti. Returns (tax at regular rates, tax on the gains). The caller applies 'never more than the regular tax on all of ti'."""
        if self.coll_rate is None:
            raise ValueError("collectibles_max_rate is missing: reference/tax_params_2026_collectibles.csv not found")
        c0, c15 = self.ltcg[fs]
        ancg = min(ti, adj_gain)
        coll = min(coll, ti - ancg)
        below25 = 0.0
        for idx, lo, up, rate in self.fed_br[fs]:
            if idx < 100 and rate < 0.25:
                below25 = ti if up is None else up
        a_base = max(ti - (ancg + coll), min(below25, ti - ancg))
        fed_o = self._prog(self.fed_br[fs], a_base)
        zero = min(ancg, max(0.0, c0 - (ti - ancg)))
        fifteen = min(ancg - zero, max(0.0, c15 - (a_base + zero)))
        twenty = ancg - zero - fifteen
        capped = ti - a_base - ancg
        return fed_o, self.rate_lo * zero + self.rate_mid * fifteen + self.rate_hi * twenty + self.coll_rate * capped

    def state_tax(self, ti, state, fs):
        """returns (tax, flag|None)"""
        key = (state, fs)
        flag = None
        if key not in self.state_br:
            alt = {"mfs": "single", "hoh": "single", "qss": "mfj"}.get(fs, "single")
            if (state, alt) in self.state_br:
                key, flag = (state, alt), "state_schedule_fallback_filing_status:%s->%s" % (fs, alt)
        if key in self.state_br:
            return self._prog(self.state_br[key], ti), flag
        k = self.state_kind.get(state)
        if k is None:
            return 0.0, "state_tax_unavailable:%s" % state
        if k[0] == "state_none":
            return 0.0, ("state_special_investor_tax_not_modelled:%s" % state) if state in ("WA", "NH") else None
        if k[0] == "state_flat":
            return k[1] * ti, None
        return 0.0, "state_tax_unavailable:%s" % state


@dataclass
class Baseline:
    fs: str
    state: str
    age: float
    ordinary: float = 0.0       # ordinary income before the deduction (wages, pension, interest...), EXCLUDING Social Security
    pref: float = 0.0           # qualified dividends + long-term gains already in the baseline
    nii: float = 0.0            # baseline net investment income (for NIIT)
    deduction: float = 0.0
    ss: float = 0.0             # annual Social Security benefits received; the TAXABLE part is recomputed inside tax because events raise provisional income
    flags: list = field(default_factory=list)
    dependents: int = 0         # for the state exemptions (D116)
    n65: int = 0                # people aged 65 or over on the return (state age allowance)
    n_blind: int = 0            # blind people on the return (the states whose rule takes blindness: AZ, NM; D158)
    locality: object = None         # D150: the client's own locality (persona household.local_jurisdiction or tax_profile.locality); None = not given: no local tax, flagged where one exists
    se_tax: float = 0.0             # D-034: self-employment tax of the household for the year (a constant of the baseline: a sale does not change it; it is in `total` and cancels in `marginal`)
    addl_medicare: float = 0.0      # D-035: Additional Medicare Tax (0.9% of wages + SE earnings over the threshold); a constant of the baseline (a sale does not change it), in `total`, cancels in `marginal`
    p_inc: float = 0.0              # D-035: passive income (rental / business) that is pooled with passive losses (the pool is used only when there is a passive loss or a suspended one)
    p_loss_active: float = 0.0      # passive rental loss of an actively participating owner (positive number): the special allowance applies to it
    p_loss_other: float = 0.0       # other passive losses (positive): deductible only against passive income
    p_susp: float = 0.0             # losses suspended in earlier years (positive): deductible only against passive income
    qbi: float = 0.0                # D-034: qualified business income (net profit less half the SE tax) of the people whose `qbi_eligible` is True
    mfs_lived_apart: bool = False   # D146: married filing separately AND the client says the spouses lived apart ALL YEAR: Social Security base amounts 25,000 / 34,000 instead of 0 / 0. Default (not stated): lived together
    ages: tuple = ()                # D161: the filers' ages (primary first), for the state's age conditions
    ret_streams: dict = field(default_factory=dict)      # D161: the taxable retirement income of the persona's other_income by kind and owner (the events' income is not in it)
    ss_people: tuple = ()           # D166 (M-071): each filer's Social Security of the year, in the order of `ages` (Rhode Island attributes the benefits to the person at full retirement age by the real amounts)
    tax_exempt: float = 0.0         # D169 (M-072): the persona's federal tax-exempt interest (provisional income of the Social Security formula; the Utah credit phase-outs)
    state_exempt: float = 0.0       # D167 (M-071): interest or ordinary dividends the client says the state exempts (US obligations): subtracted from the state base
    statements: tuple = ()          # D166 (M-071): the client's statements the state rules need, e.g. 'service_without_social_security' (a government pension that earned no Social Security credit: Vermont, Minnesota)


@dataclass
class Events:
    st: float = 0.0             # net short-term gain (loss < 0) realised by the transition
    lt: float = 0.0             # net long-term gain (loss < 0)
    ordinary: float = 0.0       # other ordinary income created (annuity gain, distributions, conversions)
    nii_extra: float = 0.0      # part of `ordinary` that is net investment income (e.g. non-qualified annuity gain)
    early_dist: float = 0.0     # amount subject to the 10% additional tax
    coll: float = 0.0           # D155: the part of `lt` that is a gain on a COLLECTIBLE (signed; a SUBSET of lt, so lt already contains it). 0 = none: nothing below changes
    ret_kinds: dict = field(default_factory=dict)       # D166 (M-071): the part of `ordinary` that is retirement income of a kind a state exclusion knows, {kind: amount | {owner: amount}} (`ira`, `roth_conversion`); a bare amount has no known owner; a SUBSET of ordinary
    rmd_taxable: dict = field(default_factory=dict)     # D166 (M-071): the taxable RMD of the year by owner {primary | spouse: amount}, set by the moves; build_state types it


def ss_taxable(tp, fs, benefits, other_income, lived_apart=False):
    """taxable part of Social Security: provisional income = other income + half the benefits (26 USC 86; base amounts from the frozen file). `lived_apart`: a married-separate filer who lived apart from
    the spouse all year uses the single-filer style base amounts (D146); stated by the client, never assumed"""
    if benefits <= 0:
        return 0.0
    base, adj, cap = tp.ss["mfs_apart" if (fs == "mfs" and lived_apart and "mfs_apart" in tp.ss) else fs]
    prov = other_income + 0.5 * benefits
    if prov <= base:
        return 0.0
    if prov <= adj:
        return min(0.5 * (prov - base), 0.5 * benefits)
    return min(cap * benefits, cap * (prov - adj) + min(0.5 * benefits, 0.5 * (adj - base)))


def tax(tp: TaxParams, b: Baseline, ev: Events):
    """total tax in the year with the events included. returns dict of components"""
    st, lt = ev.st, ev.lt
    # netting of capital gains and losses
    if st >= 0 and lt >= 0:
        st_e, lt_e, loss = st, lt, 0.0
    elif st < 0 <= lt:
        lt_e = lt + st
        st_e, loss = 0.0, 0.0
        if lt_e < 0:
            loss, lt_e = lt_e, 0.0
    elif st >= 0 > lt:
        st_e = st + lt
        lt_e, loss = 0.0, 0.0
        if st_e < 0:
            loss, st_e = st_e, 0.0
    else:
        st_e = lt_e = 0.0
        loss = st + lt
    limit = tp.const.get(("capital_loss_ordinary_offset_limit", b.fs), 3000.0)
    loss_ded = min(-loss, limit) if loss < 0 else 0.0
    carry = (-loss - loss_ded) if loss < 0 else 0.0
    ord_g = b.ordinary + ev.ordinary + st_e - loss_ded
    pref = b.pref + lt_e
    passive_carry, nii_p = 0.0, 0.0
    if b.p_loss_active + b.p_loss_other + b.p_susp > 0 and tp.passive_ok:        # D-035: the passive-activity pool (26 USC 469): losses offset passive income first (the other losses, then the suspended ones, then the active-participation ones);
        PG = b.p_inc                                                             # what is left of an ACTIVE-participation loss may use the special allowance (25,000, reduced by 50% of income over 100,000, nothing at 150,000; the married-separate figures
        u_o = min(PG, b.p_loss_other)                                            # if the spouses lived apart all year, nothing if they lived together)
        rem = PG - u_o
        u_s = min(rem, b.p_susp)
        rem -= u_s
        u_a = min(rem, b.p_loss_active)
        rem -= u_a
        ra = b.p_loss_active - u_a
        allow = 0.0
        if ra > 0 and not (b.fs == "mfs" and not b.mfs_lived_apart):
            k = "mfs" if b.fs == "mfs" else "all"
            amax, p0, p1 = tp.const.get(("passive_allowance_max", k), tp.const[("passive_allowance_max", "all")]), tp.const.get(("passive_phaseout_start", k), tp.const[("passive_phaseout_start", "all")]), tp.const.get(("passive_phaseout_end", k), tp.const[("passive_phaseout_end", "all")])
            magi = ord_g + pref                                                  # income without the passive items and without Social Security
            allow = min(ra, max(0.0, amax - (amax / (p1 - p0)) * max(0.0, magi - p0)))
        pe = rem - allow
        ord_g += pe
        nii_p = max(0.0, pe)
        passive_carry = (b.p_loss_other - u_o) + (b.p_susp - u_s) + (ra - allow)
    coll28 = 0.0                                          # D155: the "28% rate gain" of the Schedule D worksheet: the net collectibles gain, less a net short-term loss, never below 0 and never more than the net long-term gain
    if ev.coll:
        coll28 = max(0.0, min(ev.coll - max(0.0, -st), lt_e))
    ssx = ss_taxable(tp, b.fs, b.ss, ord_g + pref + b.tax_exempt, b.mfs_lived_apart)       # recomputed with the events: a gain can make more benefits taxable
    prov_other = ord_g + pref + b.tax_exempt              # D161 (+ D169: the tax-exempt interest is part of the provisional income): the provisional income without the benefits (the Connecticut and Minnesota worksheets use it)
    ord_g += ssx
    agi = ord_g + pref
    senior_ded = 0.0                                     # D169 (M-072): the enhanced deduction for seniors, per person aged 65 or over (see the note of the file)
    if tp.senior_ok and b.n65 > 0 and b.fs != "mfs":
        _k = "mfj" if b.fs == "mfj" else ("hoh" if b.fs == "hoh" else "single")
        senior_ded = max(0.0, tp.const[("senior_deduction", "all")] - tp.const[("senior_deduction_phaseout_rate", "all")] * max(0.0, agi - tp.const[("senior_phaseout_threshold", _k)])) * min(b.n65, 2 if b.fs == "mfj" else 1)
    ti = max(0.0, agi - b.deduction - senior_ded)
    # D159 (21 Nov 2026): the state's OWN rule for the federally taxed Social Security (the tax engine's compiled file), no longer 'exempt in every state'; each filer aged 65 or more is counted from n65 (the baseline holds the count, not the ages)
    ss_sub, ss_out = statetax.ss_subtraction(b.state, b.fs, ssx, agi, 2 if b.fs == "mfj" else 1, b.n65, benefits=b.ss, provisional=prov_other + 0.5 * b.ss, benefits_by_person=(list(b.ss_people) if b.ss_people else None),
                                                    first_base=tp.ss["mfs_apart" if (b.fs == "mfs" and b.mfs_lived_apart and "mfs_apart" in tp.ss) else b.fs][0], ages=b.ages) if ssx > 0 else (0.0, "no_social_security")
    # D161: the state's exclusion of pension and retirement income (the persona's own streams); subtracted with the Social Security from the state base
    rx_out = None
    streams = b.ret_streams
    if getattr(ev, "ret_kinds", None):                                  # D166 (M-071): the typed income of the events of this call
        from .retirement_exclusion import add_kinds as _add_kinds
        streams = _add_kinds(b.ret_streams, ev.ret_kinds)
    if streams:
        from . import retirement_exclusion as _rx
        rx_out = _rx.retirement_exclusion(b.state, b.fs, list(b.ages), streams, agi, ss_gross=b.ss, ss_subtracted=ss_sub, statements=b.statements)
    rx_amt = rx_out["amount"] if rx_out else 0.0
    qbi_ded, qbi_flag = 0.0, None
    if b.qbi > 0 and tp.qbi_ok:                          # D-034: 20% of the qualified business income, never more than 20% of taxable income less net capital gain (26 USC 199A(a)), only below the threshold (above it the W-2 wage / property limits and the
        thr = tp.qbi_thr[b.fs]                            # specified-service rules apply: the persona does not hold them, so no deduction is taken, which overstates the tax)
        if ti <= thr:
            qbi_ded = min(tp.const[("qbi_deduction_rate_business_component", "all")] * b.qbi, tp.const[("qbi_deduction_rate_taxable_income_cap", "all")] * max(0.0, ti - min(pref, ti)))
            ti -= qbi_ded
        else:
            qbi_flag = "qbi_deduction_not_computed_above_the_threshold:needs W-2 wages and property of the business (not in the persona); omitted, which overstates the tax"
    pref_ti = min(pref, ti)
    ord_ti = ti - pref_ti
    if coll28 > 0.0:
        fed_o, fed_p = tp.fed_with_collectibles(ti, max(0.0, pref - coll28), coll28, b.fs)
    else:
        fed_o = tp.fed_ordinary(ord_ti, b.fs)
        fed_p = tp.fed_pref(ord_ti, pref_ti, b.fs)
    fed_all = tp.fed_ordinary(ti, b.fs)                  # 26 USC 1(h) / the Qualified Dividends and Capital Gain Tax Worksheet: the tax is the SMALLER of the worksheet tax and the regular tax on ALL taxable income
    if fed_o + fed_p > fed_all:                          # (matters in a thin band where 15% on a preferential amount exceeds the ordinary rate just above the 0% limit; found by the differential check
        fed_p = max(0.0, fed_all - fed_o)                #  against the team's tax engine, tools/audit_federal_vs_tax_engine.py: up to a few tens of dollars)
    nii = max(0.0, b.nii + nii_p + st_e + lt_e + ev.nii_extra)
    thr = tp.niit_thr[b.fs]
    niit = tp.niit_rate * max(0.0, min(nii, agi - thr))
    # most states exempt Social Security (the tax data has ST-06 records for only 11 states: CA, IL, NY exempt or subtracted); assumed exempt everywhere and FLAGGED
    sflag = qbi_flag
    stt = None
    if tp.team_state:                                                         # D116: the team's state parameters (own deduction, exemptions, schedule); state AGI = federal AGI less Social Security (assumed exempt)
        stt, fl = statetax.rules().tax(b.state, b.fs, max(0.0, agi - ss_sub - rx_amt - b.state_exempt), b.dependents, b.n65, fed_ti=max(0.0, ti - ss_sub - rx_amt - b.state_exempt), n_blind=getattr(b, "n_blind", 0), retirement_claimed=rx_amt,
                                       special_ctx={"fed_tax": fed_o + fed_p + niit, "federal_deduction": b.deduction, "federal_agi": agi, "ss_taxable": ssx, "ages": list(b.ages), "tax_exempt_interest": b.tax_exempt, "senior_deduction": senior_ded,
                                                    "military": sum(((b.ret_streams or {}).get("military_pension") or {}).values()), "tax_year": 2026,
                                                    "n_blind": getattr(b, "n_blind", 0), "se_deduction": (tp.const[("se_tax_deduction_share", "all")] * b.se_tax) if getattr(tp, "se_ok", False) else 0.0})        # D164: Alabama (federal tax = regular tax + NIIT, no credits) and Utah (credits)      # D135: CO, IA, ND, SC start from federal taxable income
        sflag = "; ".join(x for x in (sflag, "; ".join(fl) if fl else None) if x) or None
        if stt is None:                                                       # a state the data cannot support: the OLD model (federal taxable income at the state schedule), flagged, never zero
            stt, f_old = tp.state_tax(max(0.0, ti - ss_sub - rx_amt - b.state_exempt), b.state, b.fs)
            sflag = "; ".join(x for x in (sflag, f_old) if x) or None
    else:
        stt, sflag = tp.state_tax(max(0.0, ti - ss_sub - rx_amt - b.state_exempt), b.state, b.fs)
    if rx_out is not None and rx_out["assumptions"]:
        rxf = "state_retirement_exclusion:%s %s" % (b.state, ", ".join(sorted(set(rx_out["assumptions"]))) + ("; not modelled: " + rx_out["not_modelled"] if rx_out["not_modelled"] else ""))
        sflag = rxf if not sflag else sflag + "; " + rxf
    f2 = statetax.ss_flag(b.state, ss_out)
    if f2:
        sflag = f2 if not sflag else sflag + "; " + f2
    lb = statetax.rules().last_base if (tp.team_state and stt is not None) else None
    loc, lfl = localtax.rules().tax(b.locality, b.state, b.fs, lb if lb is not None else max(0.0, ti - ss_sub - rx_amt), stt)      # D150: the client's own locality, only where its tax applies to this income
    if lfl:
        sflag = "; ".join(lfl) if not sflag else sflag + "; " + "; ".join(lfl)
    pen = tp.early_rate * ev.early_dist
    return {"state_ss": {"outcome": ss_out, "subtracted": ss_sub}, "state_retirement": {"excluded": rx_amt, "status": None if rx_out is None else rx_out["status"]}, "ss_taxable": ssx, "agi": agi, "senior_deduction": senior_ded, "fed_ordinary": fed_o, "fed_preferential": fed_p, "niit": niit, "state": stt, "local": loc, "early_penalty": pen,
            "total": fed_o + fed_p + niit + stt + loc + pen + b.se_tax + b.addl_medicare, "se_tax": b.se_tax, "addl_medicare": b.addl_medicare, "passive_loss_carryover": passive_carry, "qbi_deduction": qbi_ded, "capital_loss_carryover": carry, "flag": sflag, "collectibles_28pct_gain": coll28}


def marginal(tp, b, ev):
    """transition tax = tax(with events) - tax(baseline); components are differences too"""
    t1, t0 = tax(tp, b, ev), tax(tp, b, Events())
    out = {k: t1[k] - t0[k] for k in ("fed_ordinary", "fed_preferential", "niit", "state", "local", "early_penalty", "total")}
    out["capital_loss_carryover"] = t1["capital_loss_carryover"]
    out["flag"] = t1["flag"]
    return out


def marginal_rates(tp, b, st, lt, ordinary=0.0, nii_extra=0.0, h=1000.0):
    """local marginal tax per $ of short-term and long-term gain at the point (st, lt) (central difference on the exact function)"""
    def tot(s, l):
        return tax(tp, b, Events(st=s, lt=l, ordinary=ordinary, nii_extra=nii_extra))["total"]
    rs = (tot(st + h, lt) - tot(st - h, lt)) / (2 * h)
    rl = (tot(st, lt + h) - tot(st, lt - h)) / (2 * h)
    return max(rs, 0.0), max(rl, 0.0)


def marginal_rates4(tp, b, st, lt, ordinary=0.0, nii_extra=0.0, early=0.0, coll=0.0, h=1000.0, typed_ira=None):
    """D155: local marginal tax per $ of (short-term gain, NON-collectible long-term gain, ordinary income, COLLECTIBLE long-term gain). `lt` is the TOTAL long-term gain and `coll` its collectible part.
    The three old rates are central differences on the exact function with the collectible part held fixed. The collectible rate moves lt and coll together: a forward difference when coll is
    within one step of zero (the first dollars sit in the 28% regime; a central difference would straddle the kink at zero), a central difference otherwise."""
    def tot(s, l, o, c):
        kw = {"ret_kinds": {"ira": max(0.0, typed_ira + (o - ordinary))}} if typed_ira is not None else {}                 # D170 (M-072): the distribution is typed `ira` income, whatever the step
        return tax(tp, b, Events(st=s, lt=l, ordinary=o, nii_extra=nii_extra, early_dist=early, coll=c, **kw))["total"]
    rs = (tot(st + h, lt, ordinary, coll) - tot(st - h, lt, ordinary, coll)) / (2 * h)
    rl = (tot(st, lt + h, ordinary, coll) - tot(st, lt - h, ordinary, coll)) / (2 * h)
    ro = (tot(st, lt, ordinary + h, coll) - tot(st, lt, ordinary - h, coll)) / (2 * h)
    if coll <= h:
        rc = (tot(st, lt + h, ordinary, coll + h) - tot(st, lt, ordinary, coll)) / h
    else:
        rc = (tot(st, lt + h, ordinary, coll + h) - tot(st, lt - h, ordinary, coll - h)) / (2 * h)
    return max(rs, 0.0), max(rl, 0.0), max(ro, 0.0), max(rc, 0.0)


def marginal_rates3(tp, b, st, lt, ordinary=0.0, nii_extra=0.0, early=0.0, h=1000.0, typed_ira=None):
    """local marginal tax per $ of short-term gain, long-term gain and ORDINARY income (a pre-tax distribution) at the point (central differences on the exact function)"""
    def tot(s, l, o):
        kw = {"ret_kinds": {"ira": max(0.0, typed_ira + (o - ordinary))}} if typed_ira is not None else {}                 # D170 (M-072)
        return tax(tp, b, Events(st=s, lt=l, ordinary=o, nii_extra=nii_extra, early_dist=early, **kw))["total"]
    rs = (tot(st + h, lt, ordinary) - tot(st - h, lt, ordinary)) / (2 * h)
    rl = (tot(st, lt + h, ordinary) - tot(st, lt - h, ordinary)) / (2 * h)
    ro = (tot(st, lt, ordinary + h) - tot(st, lt, ordinary - h)) / (2 * h)
    return max(rs, 0.0), max(rl, 0.0), max(ro, 0.0)


# ------------------------------------------------------------------------------------------------ baseline from a persona record
def _age(dob, on):
    d, o = dt.date.fromisoformat(dob), dt.date.fromisoformat(on)
    return (o - d).days / 365.25


def _taxed_wage(tp, person, who, unknown, flags):
    """The wage that is taxed. L-015 (18 Nov 2026): the persona's `annual_gross` is pay BEFORE the employee's pre-tax 401(k) / 403(b) / 457(b) / SIMPLE deferral (the annual tax engine reads it the same way: its modelled persona reading),
    so the taxed wage is the gross less the deferral. Not applied (the gross is used as it is) for a self-employed person, an unknown amount, a deferral above the statutory limit or above the pay: the flags say which."""
    ei = person.get("earned_income") or {}
    gross = ei.get("annual_gross") or 0.0
    c = person.get("contributions") or {}
    d401, dsim = c.get("traditional_401k") or 0.0, c.get("simple_ira") or 0.0
    if gross <= 0 or (d401 <= 0 and dsim <= 0):
        return gross
    if ei.get("self_employed"):
        flags.append("assumed:%s is self-employed: annual_gross used as it is (a SEP or solo 401(k) is a business deduction against a profit the persona does not hold)" % who)
        return gross
    if any(("/household/%s/%s" % (who, k)) in unknown for k in ("earned_income/annual_gross", "contributions/traditional_401k", "contributions/simple_ira")):
        return gross
    lim401, limsim = tp.const.get(("elective_deferral_limit_401k_403b_457b_tsp", "all")), tp.const.get(("simple_401k_elective_deferral_limit", "all"))
    if lim401 is None or limsim is None or d401 > lim401 or dsim > limsim or d401 + dsim > gross:
        flags.append("assumed:%s pre-tax deferral above its statutory limit or above the pay: annual_gross used as it is" % who)
        return gross
    flags.append("modelled:annual_gross_is_before_pre_tax_deferrals:%s taxed wage = %.2f - %.2f (the same reading as the annual tax engine; L-015)" % (who, gross, d401 + dsim))
    return gross - d401 - dsim


def baseline_from_persona(tp, persona, override=None):
    hh = persona["household"]
    fs = FS_MAP[hh["filing_status"]]
    val = persona["valuation_date"]
    prim, sp = hh["primary"], hh.get("spouse")
    sp_mfs = None
    if fs == "mfs" and sp:                                             # D-033 (19 Nov 2026): married filing separately = THIS return only, the optimiser's reading (owner-approved 16 Nov): the primary's wages, age, Social Security and deferrals
        sp_mfs, sp = sp, None
    people = [p for p in (prim, sp) if p]
    age = _age(prim["date_of_birth"], val)
    flags = []
    if sp_mfs is not None:
        flags.append("mfs_own_return_only:the spouse's wages, age, Social Security and own income streams are not on this return; joint-owned streams are taxed in full (no split rule in the data)")
    unknown = set(persona.get("unknown_fields", []))
    ordinary = pref = nii = 0.0
    se_tax = qbi = 0.0
    med_wages = med_se = 0.0
    se_net_total = 0.0                                                 # D-035: the net result of the person's own businesses (loss < 0): the excess business loss limit looks at it
    for who, p in (("primary", prim), ("spouse", sp)):
        if p:
            ei = p.get("earned_income") or {}
            net, gross = ei.get("annual_net_profit"), ei.get("annual_gross") or 0.0
            prof = net if (ei.get("self_employed") and net is not None) else gross
            if ei.get("self_employed") and prof != 0 and tp.se_ok:                      # D-034: the self-employed: profit (stated, else the gross as an UPPER BOUND), SE tax, half of it deducted, QBI deduction when eligible
                c = tp.const
                sef = c[("se_net_earnings_factor", "all")] * max(prof, 0.0)           # D-035: a loss owes no SE tax
                setax = c[("se_oasdi_rate", "all")] * min(sef, c[("se_wage_base_oasdi", "all")]) + c[("se_medicare_rate", "all")] * sef
                half = c[("se_tax_deduction_share", "all")] * setax
                se_tax += setax
                med_se += sef
                sep = 0.0
                contrib = (p.get("contributions") or {}).get("sep_or_solo_401k") or 0.0
                if contrib > 0 and prof > 0 and tp.sep_ok:                              # D-035: the SEP / solo 401(k) contribution is deducted from the profit, up to the annual additions limit and the profit left after half the SE tax
                    sep = min(contrib, c[("annual_additions_limit_415c", "all")], max(0.0, prof - half))
                    flags.append("modelled:%s SEP / solo 401(k) deduction %.2f (stated %.2f; capped by the annual additions limit and the profit; the percentage-of-earnings limit is not in our data: not checked)" % (who, sep, contrib))
                prem = ei.get("se_health_insurance_premiums") or 0.0
                hdd = min(prem, max(0.0, prof - half - sep)) if prof > 0 else 0.0           # D-035: self-employed health insurance, up to the profit that is left
                if hdd > 0:
                    flags.append("modelled:%s self-employed health insurance deduction %.2f" % (who, hdd))
                inc = prof - half - sep - hdd
                ordinary += inc
                se_net_total += inc
                flags.append(("stated:%s net profit %.2f stated by the client (annual_net_profit)" % (who, prof)) if net is not None else
                             ("upper_bound:%s is self-employed and gave no net profit: the profit is taken as the gross %.2f (overstates the tax)" % (who, prof)))
                flags.append("modelled:%s self-employment tax %.2f (92.35%% of the profit, 12.4%% up to the wage base and 2.9%%), half of it deducted" % (who, setax))
                if prof < 0:
                    flags.append("modelled:%s business loss %.2f offsets other income (excess business loss limit applied below; the unused part is not carried forward here)" % (who, prof))
                if p.get("qbi_eligible") is True:
                    qbi += max(0.0, inc)
                else:
                    flags.append("assumed:%s qbi_eligible is %s: no qualified business income deduction taken (leans against the client)" % (who, p.get("qbi_eligible")))
            else:
                if net is not None and not ei.get("self_employed"):
                    flags.append("ignored:%s annual_net_profit is stated but the person is not self-employed" % who)
                ordinary += _taxed_wage(tp, p, who, unknown, flags)
                med_wages += gross if not ei.get("self_employed") else 0.0
    # other income streams (amount 0 listed as unknown is FLAGGED, not trusted)
    suspended = float((persona.get("tax_inputs") or {}).get("suspended_passive_losses") or 0.0)
    items = []
    for i, s in enumerate(persona["retirement"].get("other_income") or []):
        amt = s.get("annual_amount") or 0.0
        if s.get("type") in ("rental", "business", "royalties"):                    # D-034: the client's own NET (taxable) amount when stated; D-035: it may be a loss
            nets = s.get("net_annual_amount")
            if nets is not None:
                amt = nets
                flags.append("stated:other_income[%d] %s taxable amount %.2f stated by the client (net_annual_amount)" % (i, s.get("type"), nets))
            elif amt:
                flags.append("assumed_net:other_income[%d] %s annual_amount %.2f taken as the taxable (net) income: the client did not state the net" % (i, s.get("type"), amt))
        if ("/retirement/other_income/%d/annual_amount" % i) in unknown:
            flags.append("range:other_income[%d] %s amount unknown (counted as 0)" % (i, s.get("type")))
        if sp_mfs is not None and s.get("owner") == "spouse":
            continue                                                   # the spouse's own stream is on the spouse's return
        owner = prim if s.get("owner", "primary") != "spouse" or not sp else sp
        own_age = _age(owner["date_of_birth"], val)
        if own_age < (s.get("start_age") or 0) - 1e-9 or amt == 0:
            continue
        items.append((i, s, amt, owner))
    # D-035: which streams are passive.  A rental is passive unless its owner is a real estate professional who also materially participates; a business stream is passive unless the owner materially participates.
    def _nonpassive(s, owner):
        if s.get("material_participation") is not True:
            return False
        if s.get("type") == "business":
            return True
        owners = [q for q in (prim, sp) if q] if s.get("owner") == "joint" else [owner]
        return any(q.get("real_estate_professional") is True for q in owners)
    pool_on = suspended > 0 or any(a < 0 and s.get("type") in ("rental", "business") and not _nonpassive(s, ow) for _, s, a, ow in items)
    p_inc = p_la = p_lo = 0.0
    ret_streams = {}
    statements_given = set()
    state_exempt_total = 0.0
    for i, s, amt, owner in items:
        t = s.get("type")
        if t == "qualified_dividends":
            pref += amt
            nii += amt
        elif t in ("rental", "business") and not _nonpassive(s, owner) and pool_on:
            if amt > 0:
                p_inc += amt
            elif t == "rental" and s.get("active_participation") is True:
                p_la += -amt
            else:
                p_lo += -amt
                if amt < 0 and t == "rental" and s.get("active_participation") is None:
                    flags.append("assumed:other_income[%d] rental loss: active participation not stated, so no special allowance (leans against the client)" % i)
            if amt < 0 and (s.get("personal_use_days") or 0) > 0:
                flags.append("not_checked:other_income[%d] rental loss with personal-use days: the vacation-home limit (26 USC 280A) is not in our data and is not applied (the loss may be overstated)" % i)
        elif t in ORD_TYPES:
            ordinary += amt
            kind = _stream_kind(s)
            if t in ("interest", "ordinary_dividends") and amt > 0 and s.get("state_exempt") is True:
                state_exempt_total += amt                                              # D167 (M-071)
            if kind == "government_pension" and amt > 0 and s.get("covered_by_social_security") is False:
                kind = "government_pension:service_without_social_security"               # D168 (M-072, persona 0.14.0): the statement belongs to THIS stream, not to the whole household
            if kind is not None and amt > 0:
                who = "spouse" if (s.get("owner") == "spouse" and sp) else ("household" if s.get("owner") == "joint" else "primary")
                ret_streams.setdefault(kind, {})[who] = ret_streams.get(kind, {}).get(who, 0.0) + amt
            if t in NII_TYPES and amt > 0:
                nii += amt
            if amt < 0 and t in ("rental", "business"):
                se_net_total += amt                                    # a non-passive loss is a business loss for the excess business loss limit
    if suspended > 0:
        flags.append("modelled:suspended passive losses %.2f can offset passive income only" % suspended)
    if pool_on:
        flags.append("modelled:passive-activity pool: income %.2f, losses %.2f (active participation %.2f), suspended %.2f" % (p_inc, p_lo + p_la, p_la, suspended))
    # D-035: excess business loss: business losses above the threshold are not deductible this year (the unused part becomes a net operating loss, not carried forward here)
    if se_net_total < 0 and tp.ebl_ok:
        lim = tp.const[("excess_business_loss_threshold", fs)]
        if -se_net_total > lim:
            ordinary += -se_net_total - lim
            flags.append("modelled:excess business loss %.2f above the %.0f threshold is added back (not deductible this year)" % (-se_net_total - lim, lim))
    # D-035: Additional Medicare Tax on wages and SE earnings over the threshold of the filing status
    addl = 0.0
    if tp.addl_ok and (med_wages + med_se) > 0:
        addl = tp.const[("additional_medicare_rate", "all")] * max(0.0, med_wages + med_se - tp.const[("additional_medicare_threshold", fs)])
        if addl > 0:
            flags.append("modelled:Additional Medicare Tax %.2f (0.9%% of wages and SE earnings %.2f over the threshold)" % (addl, med_wages + med_se))
    # Social Security: the benefit is carried in the baseline; its taxable part is computed inside tax (it depends on the events)
    ss_total = 0.0
    ss_by_person = []
    for p in people:
        ss = p.get("social_security") or {}
        ben = ss.get("annual_benefit_at_claim_age") or 0.0
        got = ben if (ben and _age(p["date_of_birth"], val) >= (ss.get("claim_age") or 99)) else 0.0
        ss_by_person.append(float(got))
        ss_total += got
    if ss_total:
        flags.append("approx:social_security_taxable_part_by_provisional_income_formula (recomputed with the events)")
    lived_apart = False
    if fs == "mfs":                                                    # D146: the client's own statement wins; not stated -> the spouses lived together (base amounts 0), and a flag says so when it matters
        mf = hh.get("mfs_facts")
        given = isinstance(mf, dict) and isinstance(mf.get("lived_apart_all_year"), bool)
        lived_apart = bool(mf["lived_apart_all_year"]) if given else False
        if ss_total:
            flags.append("mfs_lived_apart_all_year:stated by the client: Social Security base amounts 25,000 / 34,000" if lived_apart else
                         ("mfs_lived_with_spouse:stated by the client: Social Security base amounts 0 / 0" if given else
                          "assumed:mfs_lived_with_spouse (the client did not say whether the spouses lived apart all year; Social Security base amounts 0 / 0, which taxes more of the benefit)"))
    for who, p in (("primary", prim), ("spouse", sp)):
        if p and ("/household/%s/social_security/annual_benefit_at_claim_age" % who) in unknown and (p.get("social_security") or {}).get("annual_benefit_at_claim_age"):
            flags.append("range:%s Social Security benefit is listed as unknown in the persona (a combined Social Security + pension figure, or 0 for a retiree under 62); used as given" % who)
    # deduction
    std = tp.std[fs]
    n65 = sum(1 for p in people if _age(p["date_of_birth"], val) >= 65)
    key = "additional_standard_deduction_married_filing_jointly" if fs in ("mfj", "mfs") else "additional_standard_deduction_single"
    add = tp.const[(key, "mfj" if fs in ("mfj", "mfs") else "single")] * n65
    ded = std + add
    ti = persona.get("tax_inputs") or {}
    if ti.get("deduction_method") == "itemized":
        amt = ti.get("itemized_amount")
        if amt is not None:
            ded = max(ded, amt)
        else:
            flags.append("range:itemized deduction amount unknown (standard used)")
    flags.append("baseline_excludes_portfolio_withdrawals_and_pretax_income_of_the_retirement_plan")
    n_blind = sum(1 for p in people if p.get("is_blind") is True)
    b = Baseline(fs=fs, state=hh["state"], age=age, ordinary=ordinary, pref=pref, nii=nii, deduction=ded, ss=ss_total, flags=flags, dependents=len(hh.get("dependents") or []), n65=n65, n_blind=n_blind, mfs_lived_apart=lived_apart, locality=hh.get("local_jurisdiction"), se_tax=se_tax, qbi=qbi, addl_medicare=addl, p_inc=p_inc, p_loss_active=p_la, p_loss_other=p_lo, p_susp=suspended if pool_on else 0.0)
    b.ages = tuple(_age(p["date_of_birth"], val) for p in people)
    b.ret_streams = ret_streams
    b.ss_people = tuple(ss_by_person)
    b.statements = tuple(sorted(statements_given))
    b.state_exempt = state_exempt_total
    b.tax_exempt = float(ti.get("tax_exempt_interest") or 0.0)                 # D169 (M-072): the persona's federal tax-exempt interest
    if override:
        for k, v in override.items():
            setattr(b, k, v)
        b.flags.append("baseline_overridden:" + ",".join(sorted(override)))
    return b

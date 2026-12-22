"""LOCAL INCOME TAX of the client's own locality (D150, 17 Nov 2026; the user: 'optional locality input'). Data: reference/local_tax_2026.csv (tools/freeze_local_tax.py, from LOC-01 of our final package).

The locality is OPTIONAL: persona `household.local_jurisdiction` or `tax_profile.locality`. Without it nothing is charged and a flag says so for the states where a local tax on this kind of income exists.
It is charged only where the local tax applies to the income a transition creates (gains, conversions, distributions):
  charged    Indiana counties (the county tax is on the Indiana tax base), New York City residents (New York taxable income), Yonkers residents (a surcharge on the New York State tax),
             Maryland counties whose rate the package states as one flat rate (Calvert, Cecil, Dorchester, St. Mary's; Anne Arundel is progressive and not in the data)
  not charged, flagged   a locality whose tax is on earned income only (Ohio, Pennsylvania, Kentucky and similar municipal and wage taxes): it does not touch a gain or a conversion
  not modelled, flagged  a locality that taxes investment income but has no rule here (Michigan cities, Oregon's Multnomah, Iowa school districts, Ohio school districts)
DOUBLE COUNTING: this is a TRANSITION-YEAR tax and belongs to the transition engine like the federal and state lines (rule D75 / DOUBLE_COUNT_RULES.md): the annual tax engine must not add a local
tax on the same income for the transition year; it owns the later years."""
import csv
import os
import re

PATH = os.path.join(os.path.dirname(__file__), "..", "..", "reference", "local_tax_2026.csv")
CHARGED_STATES = {"IN", "MD", "NY"}                       # states where this module charges a local tax (when the locality is known)
EARNED_ONLY_STATES = {"OH", "PA", "KY", "DE", "MO", "AL", "CO"}
INVESTMENT_NOT_MODELLED_STATES = {"MI", "OR", "IA"}
ALIASES = {"NYC": "NEWYORKCITY", "NEWYORK": "NEWYORKCITY", "NEWYORKCITY": "NEWYORKCITY"}


def _norm(s):
    s = re.sub(r"[^A-Za-z0-9]", "", str(s)).upper()
    for w in ("COUNTY", "CITYOF"):
        s = s.replace(w, "")
    return ALIASES.get(s, s)


class LocalRules:
    def __init__(self, path=PATH):
        self.flat, self.nyc, self.surcharge, self.ids = {}, {}, {}, set()
        with open(path, encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                loc, kind = r["locality"], r["kind"]
                self.ids.add(loc)
                if kind == "county_flat":
                    self.flat[loc] = float(r["rate"])
                elif kind == "surcharge":
                    self.surcharge[loc] = float(r["rate"])
                elif kind == "nyc":
                    self.nyc.setdefault(r["filing_status"], []).append((float(r["lower"]), float(r["upper"]) if r["upper"] else None, float(r["rate"]) if r["rate"] else None, float(r["base_tax"] or 0.0)))
        for v in self.nyc.values():
            v.sort(key=lambda x: x[0])
        self.by_norm = {}
        for i in self.ids:
            st, _, name = i.partition(":")
            self.by_norm[(st, _norm(name))] = i

    def resolve(self, text, household_state):
        """-> (id in the data | None, state of the locality | None). Accepts an id of the data ('IN:Adams') or the persona style ('US-IN-ADAMS', 'US-NY-NYC')."""
        if not text or not isinstance(text, str):
            return None, None
        t = text.strip()
        m = re.fullmatch(r"US-([A-Za-z]{2})-(.+)", t)
        if m:
            st, name = m.group(1).upper(), m.group(2)
        elif ":" in t:
            st, name = t.split(":", 1)[0].upper(), t.split(":", 1)[1]
        else:
            st, name = (household_state or "").upper(), t
        return self.by_norm.get((st, _norm(name))), st

    def _nyc_tax(self, fs, base):
        pieces = self.nyc.get(fs)
        if not pieces or len(pieces) < 3:
            return None, ["local_tax_not_charged:NY:New York City (no schedule for filing status %s in the data)" % fs]
        (lo1, up1, r1, _), (lo2, up2, _, base2), (lo3, _, r3, base3) = pieces[0], pieces[1], pieces[2]
        if base <= up1:
            return r1 * max(0.0, base), []
        if base >= lo3:
            return base3 + r3 * (base - lo3), []
        tax = base2 + (base3 - base2) * (base - lo2) / (lo3 - lo2)
        return tax, ["approx:New York City tax between $%.0f and $%.0f is interpolated (our data lacks the middle bracket's rate); the error is a few dollars" % (lo2, lo3)]

    def tax(self, locality, state, fs, base, state_tax):
        """-> (amount, [flags]). `base` = the state's tax base (the one the state schedule is applied to); `state_tax` = the state tax (for the Yonkers surcharge)"""
        loc_id, loc_state = self.resolve(locality, state)
        if not locality:
            if state in CHARGED_STATES:
                return 0.0, ["local_income_tax_not_charged:%s (the client gave no locality; %s have a local income tax on this kind of income)" % (state, {"IN": "Indiana counties", "MD": "Maryland counties", "NY": "New York City and Yonkers"}[state])]
            return 0.0, []
        if loc_state and state and loc_state != state.upper():
            return 0.0, ["local_tax_not_charged:%s (the locality is in %s, the household's state is %s)" % (locality, loc_state, state)]
        if loc_id is None:
            st = loc_state or state
            if st in EARNED_ONLY_STATES:
                return 0.0, ["local_tax_not_charged:%s (a local tax on earned income only: it does not touch the gains, conversions or distributions of a transition)" % locality]
            if st in INVESTMENT_NOT_MODELLED_STATES:
                return 0.0, ["local_tax_not_modelled:%s (this locality taxes investment income; the engine has no rule for it)" % locality]
            if st in CHARGED_STATES:
                return 0.0, ["local_tax_not_in_the_data:%s (no rate for this locality in our final tax package; nothing charged)" % locality]
            return 0.0, ["locality_not_recognised:%s (nothing charged)" % locality]
        if loc_id in self.flat:
            return self.flat[loc_id] * max(0.0, base), []
        if loc_id == "NY:New York City":
            t, fl = self._nyc_tax(fs, base)
            return (t or 0.0), fl
        if loc_id in self.surcharge:
            return self.surcharge[loc_id] * max(0.0, state_tax or 0.0), []
        return 0.0, ["local_tax_not_modelled:%s" % loc_id]


_R = {}


def rules():
    if "r" not in _R:
        _R["r"] = LocalRules()
    return _R["r"]

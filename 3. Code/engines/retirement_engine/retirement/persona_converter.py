"""RETIRED in  (30 Nov 2026: the tax engine  reads persona 0.12.0 natively; nothing in the engine calls this any more). TEMPORARY converter: persona schema 0.12.0 -> 0.9.0, and the matching label on a portfolio record.

Why it exists: the tax engine in tax_engine/ (first branch tax_person2, since RE-157 branch tax-engine-v3) was written for persona 0.9.0 and the earlier copy refused 0.12.0 records; this file is kept unchanged.
The user decided on 16 Nov 2026 to convert for now and to remove this file once the tax engine reads 0.12.0 (RE-86).

What changed between the two versions (checked field by field on the 54 records, 15 Nov 2026) is only that four
fields were REMOVED. Going back to 0.9.0 therefore means putting them back:

  retirement.horizon_age                  required number in 0.9.0 -> filled with the run's last_age setting
  household.<person>.life_expectancy_age  -> null (unknown), listed in unknown_fields
  derived.funded_ratio, derived.funded_label -> null (they were never filled)

No tax calculation of the engine reads any of the four (its own notes say the newer persona fields are "read by no
calculation yet"), so the filled values do not change a tax figure. The original record is never modified."""
import copy

FROM, TO = "0.12.0", "0.9.0"


def persona_to_0_9(persona, last_age):
    if persona.get("schema_version") == TO:
        return copy.deepcopy(persona)
    if persona.get("schema_version") != FROM:
        raise ValueError("persona converter handles %s only, got %r" % (FROM, persona.get("schema_version")))
    p = copy.deepcopy(persona)
    p["schema_version"] = TO
    p["retirement"]["horizon_age"] = float(last_age)
    unknown = list(p.get("unknown_fields") or [])
    for who in ("primary", "spouse"):
        person = p["household"].get(who)
        if isinstance(person, dict):
            person["life_expectancy_age"] = None
            unknown.append("/household/%s/life_expectancy_age" % who)
    p["derived"]["funded_ratio"] = None
    p["derived"]["funded_label"] = None
    p["unknown_fields"] = sorted(set(unknown))
    return p


def portfolio_for_0_9(portfolio):
    """A portfolio record names the persona version it was built for; nothing else differs."""
    c = copy.deepcopy(portfolio)
    c["persona_schema_version"] = TO
    return c

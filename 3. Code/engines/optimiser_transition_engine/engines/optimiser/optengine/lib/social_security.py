"""Small, shared Social Security claim-age helpers for the optimiser strategies."""


def income(hh, primary_age, spouse_age_gap=None):
    total = 0.0
    primary_claim = hh.get("ss_claim_age_primary")
    if primary_claim is not None and primary_age >= float(primary_claim):
        total += float(hh.get("ss_primary") or 0)
    spouse_claim = hh.get("ss_claim_age_spouse")
    if spouse_age_gap is not None and spouse_claim is not None and primary_age - spouse_age_gap >= float(spouse_claim):
        total += float(hh.get("ss_spouse") or 0)
    return total


def missing_claim_age_note(hh):
    missing = [who for who, benefit, claim in (("primary", hh.get("ss_primary"), hh.get("ss_claim_age_primary")),
                                                ("spouse", hh.get("ss_spouse"), hh.get("ss_claim_age_spouse")))
               if benefit and claim is None]
    return "Social Security excluded because claim age is missing for " + " and ".join(missing) if missing else None

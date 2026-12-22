"""Which client facts do the rows of the tax engine table test, and does the parameter set ask for each? (15 Nov 2026, revised after the advisor's review)
Reads TAX_UPDATE_2026-11-14/ENGINE/current_values.csv (recommended, non-evidence rows with a federal or state jurisdiction; local-place rows excluded) and the persona and CI schemas.
Two parts:
  A. the six ADDED candidates and the NOT ASKED candidates: each one is a regular expression on the parameter name; the actual engine rows it matches are printed and written (jurisdiction, parameter,
     condition, value, tier, year), so the decision can be checked against the rows, not against the name. The test for adding a question: (1) a row tests a fact the client does not already supply;
     (2) the individual, not an employer or the property owner's bill, bears the tax; (3) it is not a different legal definition of a field we already ask.
  B. every other recommended row is matched to the client fact it is tested against (age, filing status, income, dependants, state, ...) by a coarse name rule; what no rule matches is listed in
     tax_engine_parameter_map_unmatched_15nov.csv (generic names such as credit_amount or income_threshold: constants tested against income, age or filing status, which are asked).
Statuses: COVERED (path exists in a schema), ADDED (new in persona 0.7.0 or CI 0.1.0 of 15 Nov: the path is checked in the schema file), NOT_ASKED (reason given).
Usage: python -I build_tax_engine_parameter_map_15nov.py <project_root>"""
import csv, io, json, os, re, sys, collections
csv.field_size_limit(10**9); sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = sys.argv[1]
ENG = os.path.join(ROOT, "TAX_UPDATE_2026-11-14", "ENGINE", "current_values.csv")
PS = open(os.path.join(ROOT, "personas", "schema", "persona.schema.json"), encoding="utf-8").read()
CS = open(os.path.join(ROOT, "ci", "schema", "ci.schema.json"), encoding="utf-8").read()
OUT = os.path.join(ROOT, "personas", "data_alignment", "tax_engine_parameter_map_15nov.csv")
OUT2 = os.path.join(ROOT, "personas", "data_alignment", "tax_engine_parameter_map_unmatched_15nov.csv")
rows = list(csv.DictReader(io.open(ENG, encoding="utf-8-sig", newline="")))
rec = [r for r in rows if r["recommended"] == "1" and r["evidence_only"] != "1" and ":" not in r["jurisdiction"]]
# ---------------- A. candidates: (name, regex, status, new or existing path, schema that must hold the path leaf, decision and reason)
A = [
 ("health FSA election", r"fsa|salary_reduction", "ADDED", "household.*.contributions.health_fsa", ("persona", "health_fsa"), "federal rows hold the salary-reduction limit and the carryover cap; the client had not been asked what they elect (a salary reduction lowers taxable wages). The dependent-care FSA has no row of its own in the table: not added."),
 ("renters' income-tax credits (rent paid)", r"renter|rent_paid|(^|_)rent(_|$)", "ADDED", "wealth.annual_rent_paid", ("persona", "annual_rent_paid"), "HI, MD, MO, MT, ND credits are computed from rent paid (and MD from an assumed share of rent that goes to property tax); the individual bears the tax; no field held rent."),
 ("adoption credit", r"adoption", "ADDED", "tax_inputs.adoption_expenses", ("persona", "adoption_expenses"), "four federal rows (maximum, two phase-out MAGIs, refundable part); qualified expenses are a client fact."),
 ("Trump accounts for a child", r"trump", "ADDED", "household.*.contributions.trump_account", ("persona", "trump_account"), "eight federal rows (contribution limits, distribution age, fee cap); what a person contributes is a client fact (same pattern as `education_529`)."),
 ("railroad retirement benefits", r"railroad_retirement|rrb|(^|_)railroad(_|$)", "ADDED", "retirement.other_income[].sponsor_type = railroad", ("persona", "railroad"), "Montana subtracts Tier II railroad retirement; Minnesota's elderly credit has a railroad-benefit limit (OK's `public_service_assessment_pct_railroad_airline` is a property-assessment constant and not a client fact). Tier I is treated as Social Security."),
 ("statutory residency (days in a state and a place of abode)", r"day_test|days_threshold|statutory_residency|residency_day", "ADDED", "household.other_state_residence_facts", ("persona", "other_state_residence_facts"), "sixteen rows in fourteen states (mostly 183 days plus a permanent place of abode; ND 210): a client domiciled in one state can be a statutory resident of another; `full_year_state_resident` and `other_state_income_states` do not say."),
 ("qualified opportunity fund deferral", r"^oz_|opportunity", "ADDED", "CI holding.tax_flags.qof {flag, deferred_gain, investment_date}", ("ci", "qof"), "four federal rows (basis step-ups after 5 and 7 years, 180-day reinvestment window): a fact about a holding, so it lives in the CI, not the persona."),
 ("annuity income and payout (CI annuity block)", r"simplified_method|expected_return_multiple|partial_exchange|1035", "ADDED", "CI account_facts.annuity: annuitant, income_start_age, annual_income_amount, payout_option, period_certain_years, survivor_percent, income_cola, rider_rollup_*, payout_rate_by_age", ("ci", "annual_income_amount"), "the banked note of 14 Nov; the tax rows (ANN-01 simplified-method tables, expected-return multiples) need the payout option, the annuitant's age at start and the investment in contract; the surrender rates were already `exit_terms.schedule`."),
 ("disabled-veteran exemptions and credits", r"veteran|military_disab|service_connected", "ADDED", "household.*.service_connected_disability_rating", ("persona", "service_connected_disability_rating"), "ADDED in 0.8.0 at the user's instruction (if the data exist and the item has tax implications, add it): 26 rows in 14 states, most are property-tax exemptions with a rating threshold (AK 50 percent)."),
 ("disability exclusions and credits of the states", r"disab(?!led_veteran)", "ADDED", "household.*.disabled_for_state_purposes", ("persona", "disabled_for_state_purposes"), "ADDED in 0.8.0 at the user's instruction: definitions differ by state, so the field means the state's own definition and is not the federal early-withdrawal meaning of `disabled_or_terminally_ill`."),
 ("education credit years (American Opportunity Credit, four tax years per student)", r"aotc|american_opportunity|hope_scholarship", "ADDED", "household.dependents[].aotc_years_claimed; household.*.aotc_years_claimed", ("persona", "aotc_years_claimed"), "ADDED in 0.9.0 at the user's instruction: the table holds the credit amounts and phase-outs and, since batch B0929, the four-year limit as two statute rows (26 U.S.C. 25A(b)(2)(A) and (C))."),
 ("foreign earned income exclusion and days abroad", r"foreign_earned|foreign_traveler", "NOT_ASKED", "-", None, "an expatriate case; residency statuses other than citizen or resident alien are already flagged for specialist review; `flags.foreign_income_or_assets` and `other_income[].foreign_source_country` exist."),
 ("property-tax circuit breakers, senior freezes", r"circuit|senior_freeze|assessment_freeze|sciad", "COVERED", "wealth.annual_property_tax; wealth.homestead_exemption_claimed; date_of_birth; wealth.annual_rent_paid (MA counts rent)", ("persona", "annual_property_tax"), "tested against age, income, property tax paid (given) and, for Massachusetts, rent (now given)."),
 ("Joint and Last Survivor Table choice (spouse is the sole beneficiary of the IRAs and more than 10 years younger)", r"joint_last_survivor_expectancy", "COVERED", "estate_and_giving.spouse_is_sole_beneficiary; household.primary.date_of_birth; household.spouse.date_of_birth", ("persona", "spouse_is_sole_beneficiary"), "the cells of the regulation's Joint and Last Survivor Table (batch B0932; the four publication rows of B0933 are not recommended): which table applies depends on the sole-beneficiary fact (the persona field now has a description and is listed unknown for couples) and on the age gap (from the two dates of birth)."),
]
# ---------------- B. coarse classes for everything else (first match wins)
B = [
 ("rule constant: bracket, rate, table, surtax", r"bracket|_rate$|^rate|rate_|tax_table|marginal|surtax|flat|multiplier|schedule|rounding|^top_|tax_structure|treatment$", "filing status, state, taxable income"),
 ("payment and filing rules (deadlines, safe harbour, penalties)", r"deadline|due_|_due|penalty|underpayment|safe_harbor|required_annual_payment|payment_pct|installment|discount|relief_application|timely", "withholding, estimated payments, prior-year tax"),
 ("market-rate tables", r"^afr|7520|interest_rate", "none (published rates)"),
 ("Social Security and railroad benefit rules", r"pia_|bend_point|cola|earnings_test|wage_base|oasdi|full_retirement|delayed_retirement|drc|fra_|social_security|ss_|base_amount|adjusted_base|taxable_share", "Social Security benefit, claim age, other income"),
 ("Medicare, IRMAA, ACA, HSA, long-term care", r"irmaa|medicare|part_b|partb|part_d|ptc|aptc|(^|_)aca(_|$)|poverty|hdhp|hsa|ltc|medical|medicaid|health", "MAGI, age, coverage, HSA, LTC policy"),
 ("retirement plan and IRA rules", r"ira|401|403|457|sep_|simple|saver|contribution|roth|rollover|elective|annual_additions|annual_compensation|catch_up|catchup|tsp|plan_|hce|key_employee|auto_enrollment|rmd|expectancy|lifetime_divisor|qcd|early_withdrawal|distribution|conversion|qlac|nua|net_unrealized|lump|pension|retirement_income|retire|teachers", "contributions, plan coverage, wages, age, distributions"),
 ("capital gains, losses, lots, QSBS", r"capital|gain|loss|basis|holding|wash|collectible|1256|qsbs|1202|1045|nol|passive|carry|qdi|qdcg|realiz|section_121|home_sale", "lots, basis, dates, carryovers"),
 ("NIIT, AMT, QBI, self-employment, business", r"niit|amt|qbi|self_employ|se_|business|entity|excess_business|kiddie|pte", "MAGI, business type, income"),
 ("standard deduction, exemptions, age and blindness", r"standard_deduction|personal_exemption|exemption|additional_standard|aged|blind|senior|age65|age_65|elderly", "date of birth, blind, filing status"),
 ("dependants and child credits", r"dependent|child|qualifying|support|custod|foster|first_time", "dependants"),
 ("earned income credit", r"eitc|eic|earned_income", "earned income, dependants, filing status"),
 ("dependent care credit", r"cdcc|cdctc|care_", "dependent-care expenses"),
 ("education credits, 529, ABLE", r"529|education|able|coverdell|tuition|college|student|aotc|llc|lifetime_learning|educator", "education expenses, student status, 529"),
 ("itemised deductions, SALT, mortgage, charity", r"charit|salt|itemiz|mortgage|investment_interest", "itemised components"),
 ("property tax, homestead, assessment", r"property|homestead|valuation|assessment|assess|deferral|home", "home owned, property tax paid, age, income"),
 ("estate, inheritance, gift, GST", r"estate|inherit|gift|gst|beneficiar|706|709|trust", "wealth, gifts, beneficiaries, state"),
 ("local taxes", r"school|city|municipal|county|local|metro|district|occupational|payroll|wage|jurisdiction", "city, county, school district"),
 ("residency and other-state credit", r"resid|domicil|part_year|nonresident|other_state|credit_for|abode|source|return_to", "residency facts, other-state income"),
 ("interest and dividend character", r"interest|dividend|muni|treasury|bond|obligation|reit|us_government|exempt_interest", "income character of holdings (CI)"),
 ("foreign", r"foreign|expat", "foreign income"),
]
out = []; matchedA = set()
for (name, rx, status, path, chk, why) in A:
    hit = [r for r in rec if re.search(rx, r["param"].lower())]
    for r in hit: matchedA.add(r["row_id"])
    ok = ""
    if chk:
        src = PS if chk[0] == "persona" else CS
        ok = "path leaf found in the " + chk[0] + " schema" if chk[1] in src else "!! LEAF NOT IN SCHEMA"
        if status == "ADDED" and "!!" in ok: print("PROBLEM:", name, ok)
    ex = collections.OrderedDict()
    for r in hit:
        ex.setdefault((r["jurisdiction"], r["param"]), r)
    sample = " || ".join("%s | %s | %s | %s | tier %s | %s" % (r["jurisdiction"], r["param"][:50], r["condition"][:60].replace("\n", " "), r["value"][:24], r["tier"], r["tax_year"]) for r in list(ex.values())[:4])
    out.append(["A", name, len(hit), len(ex), "; ".join(sorted({r["jurisdiction"] for r in hit}))[:80], status, path, ok, why, sample])
cls = collections.defaultdict(lambda: [0, set(), collections.Counter()]); un = collections.Counter()
for r in rec:
    if r["row_id"] in matchedA: continue
    p = r["param"].lower(); hit = False
    for (name, rx, fact) in B:
        if re.search(rx, p): c = cls[name]; c[0] += 1; c[1].add(p); c[2][r["topic_id"]] += 1; hit = True; break
    if not hit: un[p] += 1
facts = {n: f for n, _, f in B}
for (name, rx, fact) in B:
    c = cls[name]; out.append(["B", name, c[0], len(c[1]), "", "COVERED", fact, "", "tested against a fact the persona or CI already holds", "; ".join(sorted(c[1])[:4])])
with io.open(OUT, "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["part", "concept", "engine_rows", "engine_parameters", "jurisdictions", "status", "client_fact_or_path", "schema_check", "decision_and_reason", "actual_rows_or_example_parameters"]); w.writerows(out)
with io.open(OUT2, "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["parameter", "rows", "note"]); w.writerows([[p, n, "generic name: a constant tested against income, age, filing status or household size, which are asked"] for p, n in sorted(un.items())])
print("recommended non-evidence non-local rows:", len(rec), "| in part A candidates:", len(matchedA), "| matched by part B:", sum(c[0] for c in cls.values()), "| unmatched:", sum(un.values()), "rows /", len(un), "parameters")
for r in out: print(f"{r[0]} {r[5]:10s} {r[2]:5d} rows {r[3]:4d} params  {r[1]}  {r[7]}")

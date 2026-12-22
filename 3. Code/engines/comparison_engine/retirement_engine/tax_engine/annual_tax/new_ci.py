"""Fresh intake implementation for the supplied nested CI schema 0.1.0.

No supplied validator/generator is imported or executed, and no legacy-shaped
portfolio is synthesized. The source schema and its companion prose are read
as contracts only. All relationships below trace to CI_SCHEMA.md section 5.
"""
from __future__ import annotations

import math
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from .core import Component, D, Issue, ZERO
from .inputs import PERSONA_SOURCE, PARAMETERS_SOURCE, _field_states, _schema_issues, age_on, decimal, load_contract, lookup, pointer, walk

NEW_CI_SOURCE = 'CI_PI/ci/schema/ci.schema.json'
NEW_CI_GUIDE = 'CI_PI/ci/schema/CI_SCHEMA.md'

TAXABLE = frozenset(['taxable_brokerage', 'bank_deposit', 'utma_ugma', 'equity_compensation'])
RETIREMENT = frozenset(['traditional_ira', 'rollover_ira', 'sep_ira', 'simple_ira', 'plan_401k_traditional', 'plan_403b', 'plan_457b_governmental', 'plan_457b_nongovernmental'])
TRADITIONAL_IRAS = frozenset(['traditional_ira', 'rollover_ira', 'sep_ira', 'simple_ira'])
ROTH = frozenset(['roth_ira', 'plan_401k_roth'])
RESTRICTED = frozenset(['education_529', 'able', 'utma_ugma', 'inherited_ira', 'inherited_roth_ira', 'equity_compensation'])
ANNUITIES = frozenset(['annuity_qualified', 'annuity_nonqualified'])
FACT_BLOCK = {**{k: 'retirement' for k in RETIREMENT}, **{k: 'roth' for k in ROTH}, **{k: 'annuity' for k in ANNUITIES}, 'bank_deposit': 'bank', 'hsa': 'hsa', 'education_529': 'education_or_custodial', 'able': 'education_or_custodial', 'utma_ugma': 'education_or_custodial', 'inherited_ira': 'inherited_ira', 'inherited_roth_ira': 'inherited_ira', 'equity_compensation': 'equity_compensation'}
BUCKET = {**{k: 'taxable' for k in TAXABLE}, **{k: 'tax_deferred' for k in RETIREMENT}, **{k: 'tax_free' for k in ROTH}, 'annuity_qualified': 'tax_deferred', 'annuity_nonqualified': 'after_tax_deferred_growth', 'inherited_ira': 'tax_deferred', 'inherited_roth_ira': 'tax_free', 'hsa': 'tax_free', 'education_529': 'tax_free', 'able': 'tax_free'}
INCOME_SHARES = ('ordinary_interest', 'ordinary_dividend', 'qualified_dividend', 'tax_exempt_interest', 'treasury_interest', 'reit_dividend', 'capital_gain_distribution', 'return_of_capital')


def is_new_ci(portfolio: Any) -> bool:
    """Recognize declared/nested intent, including malformed versions, explicitly."""
    return isinstance(portfolio, dict) and any(k in portfolio for k in ['schema_version', 'accounts', 'ci_id'])


def load_new_contract(source_root: Path) -> dict[str, Any]:
    schema = load_contract(source_root, NEW_CI_SOURCE)
    # The supplied guide says these two copies must agree. Never choose silently.
    documented = load_contract(source_root, NEW_CI_GUIDE)
    if schema != documented:
        raise ValueError('Supplied nested CI JSON schema and CI_SCHEMA.md disagree.')
    return schema


def _unknown_issues(record: dict[str, Any], prefix: str, source: str) -> list[Issue]:
    issues: list[Issue] = []
    for path in record.get('unknown_fields', []):
        exists, value = lookup(record, path)
        if not exists:
            issues.append(Issue('cross_field_invalid', prefix + '/unknown_fields', 'Unknown-field pointer must resolve canonically to an existing input field.', source=source))
            continue
        issues.append(Issue('unknown_input', prefix + path, 'The supplied unknown_fields marker overrides any stored default. This dependency is unavailable.', source=source))
        if isinstance(value, (dict, list)):
            issues.append(Issue('cross_field_invalid', prefix + path, 'Unknown container pointer is ambiguous; list the existing individual leaf dependencies. Descendants are not accepted as known.', source=source))
        elif value is not None and value not in [0, False, '']:
            flagged = any(entry['field'] == path and 'default' in entry['note'].lower() for entry in record['provenance'])
            if not flagged:
                issues.append(Issue('cross_field_invalid', prefix + path, 'A non-null unknown value must be a documented flagged default in its existing provenance entry.', source=source))
    for index, entry in enumerate(record.get('provenance', [])):
        if not lookup(record, entry['field'])[0]:
            issues.append(Issue('cross_field_invalid', prefix + '/provenance/' + str(index) + '/field', 'Provenance pointer must resolve canonically to an existing input field.', source=source))
    return issues


def _persona_checks(persona: dict[str, Any], issues: list[Issue]) -> tuple[dict[str, int], dict[str, Any]]:
    """Same Persona contract arithmetic, directly on the unchanged supplied fields."""
    unknown = set(persona['unknown_fields'])
    ages: dict[str, int] = {}
    h, r, wealth = persona['household'], persona['retirement'], persona['wealth']
    valuation = persona['valuation_date']

    def invalid(path: str, message: str) -> None:
        issues.append(Issue('cross_field_invalid', '/persona' + path, message, source=PERSONA_SOURCE))

    for owner in ['primary', 'spouse']:
        person = h[owner]
        if person is None:
            continue
        base = '/household/' + owner
        if base + '/date_of_birth' in unknown or '/valuation_date' in unknown:
            issues.append(Issue('unknown_structural_dependency', '/persona' + base + '/date_of_birth', 'Unknown birth/valuation date cannot establish an age.', source=PERSONA_SOURCE))
            continue
        age = age_on(person['date_of_birth'], valuation)
        ages[owner] = age
        if not 18 <= age <= 120:
            invalid(base + '/date_of_birth', 'Age must meet supplied limits 18-120 on the valuation date.')
        # Persona 0.12.0 (17 Nov 2026 update): `life_expectancy_age` was removed from the schema on 15 Nov 2026 because
        # a client cannot know it; the check that it exceeds the current age went with it.
        if person['separation_from_service_age'] is not None and base + '/separation_from_service_age' not in unknown and person['separation_from_service_age'] > age:
            invalid(base + '/separation_from_service_age', 'Separation age cannot exceed current age.')
        invest = person['new_investment_from_income']
        if invest['basis'] == 'percent_of_earned_income' and invest['amount'] is not None and base + '/new_investment_from_income/amount' not in unknown and invest['amount'] > 1:
            invalid(base + '/new_investment_from_income/amount', 'A fraction of earned income must be at most 1.')
        if person['employment_status'] == 'retired' or person['retirement_age'] <= age:
            fields = [('earned_income/annual_gross', person['earned_income']['annual_gross']), ('new_investment_from_income/amount', invest['amount'])]
            fields.extend(('contributions/' + key, value) for key, value in person['contributions'].items())
            for field, value in fields:
                if base + '/' + field not in unknown and value is not None and value != 0:
                    invalid(base + '/' + field, 'Retired persona convention requires zero annual earned income, savings and contributions.')
        for field, value in person['plan_features'].items():
            path = base + '/plan_features/' + field
            if not person['covered_by_workplace_plan'] and value is not False:
                invalid(path, 'Plan features must be false without workplace coverage.')
            elif person['covered_by_workplace_plan'] and value is None and path not in unknown:
                invalid(path, 'An applicable unknown plan feature must appear in unknown_fields.')
        if person['contributions']['after_tax_401k'] > 0 and person['plan_features']['allows_after_tax_contributions'] is not True:
            invalid(base + '/contributions/after_tax_401k', 'Positive after-tax contributions require plan permission.')
    age = ages.get('primary')
    if age is not None:
        # Persona 0.12.0: `retirement.horizon_age` (plan-until age) was removed on 15 Nov 2026 at the user's instruction
        # (a client cannot know it), so there is no plan-until bound; checkpoints are bounded by the schema's age limit.
        if '/retirement/withdrawal_start_age' not in unknown and '/household/primary/retirement_age' not in unknown and r['withdrawal_start_age'] < h['primary']['retirement_age']:
            invalid('/retirement/withdrawal_start_age', 'Withdrawal start age must be at or after retirement age.')
        for index, checkpoint in enumerate(r['checkpoint_ages']):
            if not age <= checkpoint <= 120:
                invalid('/retirement/checkpoint_ages/' + str(index), 'Checkpoint lies outside current age through the schema maximum age 120.')
    if h['spouse_death_year'] is not None and h['spouse_death_year'] > date.fromisoformat(valuation).year:
        invalid('/household/spouse_death_year', 'Spouse death year cannot follow valuation year.')
    for index, dep in enumerate(h['dependents']):
        if dep['supported_until_age'] is not None and dep['supported_until_age'] < dep['age']:
            invalid('/household/dependents/' + str(index) + '/supported_until_age', 'Support end age cannot precede dependent age.')
    for index, item in enumerate(r['other_income']):
        path = '/retirement/other_income/' + str(index)
        if item['owner'] == 'spouse' and h['spouse'] is None:
            invalid(path + '/owner', 'Spouse-owned income requires a spouse record.')
        if item['end_age'] is not None and item['end_age'] < item['start_age']:
            invalid(path + '/end_age', 'Income end age cannot precede start age.')
    if not wealth['plans_to_sell_home']:
        for field in ['home_purchase_date', 'home_cost_basis', 'home_exclusion_last_used']:
            if wealth[field] is not None:
                invalid('/wealth/' + field, 'Home-sale facts must be null unless planning a home sale.')
        if wealth['home_main_home_periods']:
            invalid('/wealth/home_main_home_periods', 'Home-use periods must be empty unless planning a home sale.')
    for index, interval in enumerate(wealth['home_main_home_periods']):
        if interval['to'] is not None and interval['from'] > interval['to']:
            invalid('/wealth/home_main_home_periods/' + str(index), 'Home-use interval cannot end before it starts.')
    provenance = {entry['field'] for entry in persona['provenance']}
    # `/risk/tolerance` was the 0.5.0 field; schema 0.6.0 replaced it with
    # `/risk/change_vs_current` (a direction against the current portfolio
    # rather than a five-level label). Requiring the retired path would report
    # missing provenance on every record that correctly supplies the new one.
    for path in ['/retirement/income_need/annual_amount', '/retirement/withdrawal_rate', '/household/filing_status', '/household/state', '/retirement/other_income', '/risk/change_vs_current', '/liquidity/needs']:
        if not any(path == entry or path.startswith(entry + '/') for entry in provenance if entry):
            issues.append(Issue('missing_provenance', '/persona' + path, 'Persona section 4 requires provenance for this item.', source=PERSONA_SOURCE))
    if persona['liquidity']['needs'] and persona['origin'] != 'stress':
        issues.append(Issue('undefined_liquid_assets_base', '/persona/liquidity/needs', 'CI now has sellability and lock-up facts but the supplied material does not define the Persona liquid-assets comparison or access/valuation timing. No liquidity pool was invented.', 'unsupported', NEW_CI_GUIDE))
    sources = {item['source_state'] for item in r['other_income'] if item['source_state'] is not None}
    jurisdictions = {'federal': 'FED', 'residence_state': h['state'], 'full_year_resident': h['full_year_state_resident'], 'income_source_states': sorted(sources | set(h['other_state_income_states'])), 'local_jurisdiction': h['local_jurisdiction'], 'school_district': h['school_district'], 'work_localities': {owner: h[owner]['work_locality'] for owner in ['primary', 'spouse'] if h[owner] is not None}}
    return ages, jurisdictions


def validate_new(persona: dict[str, Any], portfolio: dict[str, Any], policy: Any) -> Component:
    root = Path(policy.root).parent
    schema = load_new_contract(root)
    ps = load_contract(root, PERSONA_SOURCE)
    issues: list[Issue] = []
    values: dict[str, Any] = {'structural_valid': False, 'ages': {}, 'jurisdictions': {}, 'field_states': {}, 'contract_source': NEW_CI_SOURCE, 'input_path': 'persona_income_and_ci_0_1_0_snapshot'}
    for label, record, source in [('persona', persona, PERSONA_SOURCE), ('portfolio', portfolio, NEW_CI_SOURCE)]:
        for path, value in walk(record):
            if isinstance(value, Decimal) and not value.is_finite() or isinstance(value, float) and not math.isfinite(value):
                issues.append(Issue('schema_invalid', '/' + label + path, 'Numeric inputs must be finite.', source=source))
    if issues:
        return Component('needs_input', values, issues)
    issues.extend(_schema_issues(persona, ps, '/persona', PERSONA_SOURCE))
    issues.extend(_schema_issues(portfolio, schema, '/portfolio', NEW_CI_SOURCE))
    if issues:
        return Component('needs_input', values, issues)
    issues.extend(_unknown_issues(persona, '/persona', PERSONA_SOURCE))
    issues.extend(_unknown_issues(portfolio, '/portfolio', NEW_CI_SOURCE))
    pu, cu = set(persona['unknown_fields']), set(portfolio['unknown_fields'])
    states = _field_states(persona)
    for path, value in walk(portfolio):
        if path in cu:
            states['/portfolio' + path] = 'unknown'
        elif value == 'not_applicable':
            states['/portfolio' + path] = 'not_applicable'
        elif value is None:
            states['/portfolio' + path] = 'intentionally_unset' if path.startswith('/derived/') else 'null_conditional_or_unknown'
        elif value == []:
            states['/portfolio' + path] = 'empty'
    values['field_states'] = states
    if any(i.code == 'cross_field_invalid' for i in issues):
        return Component('needs_input', values, issues)
    values['ages'], values['jurisdictions'] = _persona_checks(persona, issues)

    def invalid(path: str, message: str) -> None:
        issues.append(Issue('cross_field_invalid', '/portfolio' + path, message, source=NEW_CI_GUIDE))

    def known(path: str) -> bool:
        return path not in cu

    def require_structure(path: str) -> None:
        if not known(path):
            issues.append(Issue('unknown_structural_dependency', '/portfolio' + path, 'Unknown structural value prevents reconciliation or account/holding/lot relationship validation.', source=NEW_CI_GUIDE))

    # Required identity/unit facts cannot be taken from an unknown default.
    for path in ['/ci_id', '/persona_id', '/persona_schema_version', '/valuation_date', '/tax_year', '/dollar_basis', '/total_value', '/wealth_reconciliation/persona_investable_wealth', '/wealth_reconciliation/excluded_value', '/wealth_reconciliation/difference', '/wealth_reconciliation/tolerance', '/wealth_reconciliation/pass']:
        require_structure(path)
    for path in ['/persona_id', '/schema_version', '/valuation_date', '/tax_year', '/wealth/investable_wealth', '/household', '/household/primary', '/household/spouse', '/household/filing_status', '/household/state']:
        if path in pu:
            issues.append(Issue('unknown_structural_dependency', '/persona' + path, 'Unknown Persona identity/wealth/filing/residency dependency cannot establish portfolio relationships.', source=PERSONA_SOURCE))
    for field, pfield in [('persona_id', 'persona_id'), ('persona_schema_version', 'schema_version'), ('valuation_date', 'valuation_date'), ('tax_year', 'tax_year')]:
        if known('/' + field) and '/' + pfield not in pu and portfolio[field] != persona[pfield]:
            invalid('/' + field, 'CI identity, version, annual year and valuation date must agree with the supplied Persona.')
    if known('/dollar_basis') and portfolio['dollar_basis'] != '2026_usd':
        issues.append(Issue('unsupported_dollar_basis', '/portfolio/dollar_basis', 'The supplied Persona/CI documents establish 2026 USD; no conversion rule for this dollar basis is supplied.', 'unsupported', NEW_CI_GUIDE))
    valuation = portfolio['valuation_date']
    reconciliation = portfolio['wealth_reconciliation']
    if all(known('/wealth_reconciliation/' + key) for key in reconciliation) and known('/total_value'):
        difference = decimal(portfolio['total_value']) + decimal(reconciliation['excluded_value']) - decimal(reconciliation['persona_investable_wealth'])
        if decimal(reconciliation['difference']) != difference:
            invalid('/wealth_reconciliation/difference', 'Difference must equal total_value plus excluded_value minus quoted Persona wealth.')
        expected_pass = abs(difference) <= decimal(reconciliation['tolerance'])
        if reconciliation['pass'] != expected_pass:
            invalid('/wealth_reconciliation/pass', 'Reported reconciliation pass must match the supplied tolerance calculation.')
        if not expected_pass:
            invalid('/wealth_reconciliation', 'Wealth reconciliation difference exceeds its supplied tolerance.')
        if '/wealth/investable_wealth' not in pu and decimal(reconciliation['persona_investable_wealth']) != decimal(persona['wealth']['investable_wealth']):
            invalid('/wealth_reconciliation/persona_investable_wealth', 'Quoted Persona wealth must equal the actual linked Persona wealth.')
        if decimal(reconciliation['excluded_value']) > ZERO:
            issues.append(Issue('excluded_wealth_tax_gap', '/portfolio/wealth_reconciliation/excluded_value', 'Excluded wealth has no asset/component breakdown or tax-income reconciliation in this schema. CI_SCHEMA.md section 9 identifies this gap; annual tax completeness cannot follow from arithmetic wealth matching.', 'unsupported', NEW_CI_GUIDE))
    accounts = portfolio['accounts']
    ids = [account['account_id'] for account in accounts]
    holding_ids: set[str] = set()
    lot_ids: set[str] = set()
    if len(ids) != len(set(ids)):
        invalid('/accounts', 'Account IDs must be unique within this CI.')
    if sum((decimal(account['value']) for account in accounts), ZERO) != decimal(portfolio['total_value']):
        invalid('/total_value', 'All account values, including held-away and restricted scopes, must sum exactly to total_value.')
    for scope, total in portfolio['value_by_scope'].items():
        require_structure('/value_by_scope/' + scope)
        actual = sum((decimal(account['value']) for account in accounts if account['scope'] == scope), ZERO)
        if known('/value_by_scope/' + scope) and decimal(total) != actual:
            invalid('/value_by_scope/' + scope, 'Scope total must equal the sum of account values in that scope.')
    for ai, account in enumerate(accounts):
        ap = '/accounts/' + str(ai)
        atype = account['account_type']
        for field in ['account_id', 'account_type', 'tax_bucket', 'owner', 'registration', 'scope', 'value']:
            require_structure(ap + '/' + field)
        if account['tax_bucket'] != BUCKET[atype]:
            invalid(ap + '/tax_bucket', 'Tax bucket does not match the account-type table in supplied CI section 3.1.')
        if account['scope'] == 'restricted' and atype not in RESTRICTED:
            invalid(ap + '/scope', 'Restricted scope is reserved for the account types listed in supplied CI section 5.')
        if persona['household']['spouse'] is None and account['owner'] in ['spouse', 'joint']:
            invalid(ap + '/owner', 'Spouse/joint owner requires a spouse in the linked Persona.')
        # owner/registration are distinct supplied fields: trust stays trust.
        expected = FACT_BLOCK.get(atype)
        for block, fact in account['account_facts'].items():
            if block == expected and fact is None:
                invalid(ap + '/account_facts/' + block, 'Account type requires its named fact block.')
            elif block != expected and fact is not None:
                invalid(ap + '/account_facts/' + block, 'A fact block must be null outside the account types that require it.')
            elif fact is None:
                if ap + '/account_facts/' + block in cu:
                    invalid(ap + '/account_facts/' + block, 'A conditionally inapplicable fact block cannot simultaneously be marked unknown.')
                else:
                    states['/portfolio' + ap + '/account_facts/' + block] = 'not_applicable'
        if account['advisory_fee']['paid_from_account_id'] is not None and account['advisory_fee']['paid_from_account_id'] not in ids:
            invalid(ap + '/advisory_fee/paid_from_account_id', 'Fee-payment account ID must exist in the CI.')
        if atype in ANNUITIES:
            annuity = account['account_facts']['annuity']
            if annuity['qualified'] != (atype == 'annuity_qualified'):
                invalid(ap + '/account_facts/annuity/qualified', 'Annuity qualification must match its account type.')
            if annuity['issue_date'] is not None and annuity['issue_date'] > valuation:
                invalid(ap + '/account_facts/annuity/issue_date', 'An existing annuity issue date cannot follow valuation date.')
            if annuity['income_start_date'] is not None and annuity['issue_date'] is not None and annuity['income_start_date'] < annuity['issue_date']:
                invalid(ap + '/account_facts/annuity/income_start_date', 'Annuity income cannot start before contract issue.')
        if atype in ROTH:
            roth = account['account_facts']['roth']
            reported = roth['distributions_this_year']
            if reported['amount'] is not None and reported['taxable_part'] is not None and decimal(reported['taxable_part']) > decimal(reported['amount']):
                invalid(ap + '/account_facts/roth/distributions_this_year/taxable_part', 'Reported taxable part cannot exceed its reported distribution amount.')
        if sum((decimal(holding['market_value']) for holding in account['holdings']), ZERO) != decimal(account['value']):
            invalid(ap + '/value', 'Holding market values must sum exactly to the containing account value.')
        for hi, holding in enumerate(account['holdings']):
            hp = ap + '/holdings/' + str(hi)
            for field in ['holding_id', 'product_type', 'market_value']:
                require_structure(hp + '/' + field)
            if holding['holding_id'] in holding_ids:
                invalid(hp + '/holding_id', 'Holding IDs must be unique throughout this CI, across accounts.')
            holding_ids.add(holding['holding_id'])
            if holding['product_type'] in ['fixed_annuity', 'variable_annuity', 'income_annuity'] and atype not in ANNUITIES:
                invalid(hp + '/product_type', 'Annuity products must be held in an annuity account.')
            performance = holding['performance_source']
            if performance['kind'] == 'price_series' and not performance['series_ref']:
                invalid(hp + '/performance_source/series_ref', 'price_series requires a series reference.')
            if performance['kind'] == 'labelled_proxy' and (not performance['proxy_label'] or not performance['proxy_reason']):
                invalid(hp + '/performance_source', 'A labelled proxy requires both a label and an explanation.')
            if performance['kind'] == 'deposit_rate':
                ref = performance['series_ref']
                if not ref or 'national rate' not in ref.lower() or 'rate cap' in ref.lower():
                    invalid(hp + '/performance_source/series_ref', 'Deposit-rate performance must identify an FDIC National Rate series, not a Rate Cap.')
            income = holding['income']
            shares = [decimal(income[key]) for key in INCOME_SHARES if income[key] is not None and known(hp + '/income/' + key)]
            if sum(shares, ZERO) > D('1'):
                invalid(hp + '/income', 'Known income-character shares cannot sum above 1; trailing_yield is not a character share.')
            exit_terms = holding['exit_terms']
            if exit_terms['anchor_date'] is not None and exit_terms['anchor_date'] > valuation:
                invalid(hp + '/exit_terms/anchor_date', 'An existing exit schedule cannot be anchored after valuation date.')
            if exit_terms['anchor_date'] is not None and exit_terms['end_date'] is not None and exit_terms['end_date'] < exit_terms['anchor_date']:
                invalid(hp + '/exit_terms/end_date', 'Exit schedule cannot end before its anchor.')
            years = [entry['from_year'] for entry in exit_terms['schedule']]
            if any(left >= right for left, right in zip(years, years[1:])):
                invalid(hp + '/exit_terms/schedule', 'Schedule from_year values must be strictly increasing.')
            lots = holding['lots']
            if sum((decimal(lot['market_value']) for lot in lots), ZERO) != decimal(holding['market_value']):
                invalid(hp + '/market_value', 'Lot market values must sum exactly to the containing holding market value.')
            if atype not in TAXABLE and len(lots) != 1:
                invalid(hp + '/lots', 'Non-taxable accounts must carry exactly one not-applicable-basis lot per holding.')
            if holding['units'] is not None and known(hp + '/units') and all(lot['units'] is not None and known(hp + '/lots/' + str(li) + '/units') for li, lot in enumerate(lots)):
                if sum((decimal(lot['units']) for lot in lots), ZERO) != decimal(holding['units']):
                    invalid(hp + '/units', 'Known lot quantities must sum to the holding quantity; no units were imputed.')
            for li, lot in enumerate(lots):
                lp = hp + '/lots/' + str(li)
                for field in ['lot_id', 'market_value', 'basis_status']:
                    require_structure(lp + '/' + field)
                if lot['lot_id'] in lot_ids:
                    invalid(lp + '/lot_id', 'Lot IDs must be unique throughout this CI, across holdings and accounts.')
                lot_ids.add(lot['lot_id'])
                if lot['acquisition_date'] is not None and known(lp + '/acquisition_date') and lot['acquisition_date'] > valuation:
                    invalid(lp + '/acquisition_date', 'An existing lot cannot be acquired after valuation date.')
                if atype in TAXABLE:
                    if lot['basis_status'] not in ['known', 'unknown']:
                        invalid(lp + '/basis_status', 'Taxable-account lots require known or unknown basis status.')
                    if lot['basis_status'] == 'known' and (lot['basis_total'] is None or not known(lp + '/basis_total')):
                        invalid(lp + '/basis_total', 'Known basis status requires an available number not marked unknown.')
                    if lot['basis_status'] == 'unknown':
                        if lot['basis_total'] is not None:
                            invalid(lp + '/basis_total', 'Unknown basis status requires null basis; no default basis is allowed here.')
                        if lp + '/basis_total' not in cu:
                            issues.append(Issue('missing_unknown_marker', '/portfolio' + lp + '/basis_total', 'Unknown taxable basis must be listed in CI unknown_fields.', source=NEW_CI_GUIDE))
                        states['/portfolio' + lp + '/basis_total'] = 'unknown'
                    if lot['acquisition_date'] is None and lp + '/acquisition_date' not in cu:
                        issues.append(Issue('missing_unknown_marker', '/portfolio' + lp + '/acquisition_date', 'Missing taxable acquisition date must be listed in CI unknown_fields; holding period is unavailable.', source=NEW_CI_GUIDE))
                elif lot['basis_status'] != 'not_applicable' or lot['basis_total'] is not None:
                    invalid(lp + '/basis_status', 'Outside taxable accounts lot basis must be not_applicable and basis_total null; account-level basis is separate.')
                else:
                    if lp + '/basis_total' in cu:
                        invalid(lp + '/basis_total', 'Not-applicable lot basis cannot simultaneously be marked unknown; actual account-level basis is a separate field.')
                    else:
                        states['/portfolio' + lp + '/basis_total'] = 'not_applicable'
    if date.fromisoformat(valuation).year != portfolio['tax_year']:
        issues.append(Issue('annual_fact_year_ambiguous', '/portfolio/tax_year', 'CI valuation year differs from tax_year. Fields called distributions_this_year or taken_this_year and current annual income cannot be assigned to a different annual period from these contracts alone.', 'unsupported', NEW_CI_GUIDE))
    # Computed per-owner aggregate is a prior-year balance, never the current
    # year-end denominator for an IRA pro-rata calculation.
    for owner, aggregate in portfolio['aggregates']['prior_year_end_traditional_balance'].items():
        path = '/aggregates/prior_year_end_traditional_balance/' + owner
        represented = [(ai, account) for ai, account in enumerate(accounts) if account['account_type'] in TRADITIONAL_IRAS and account['owner'] == owner]
        balances = [account['account_facts']['retirement']['prior_year_end_balance'] for _, account in represented]
        all_known = all(balance is not None and '/accounts/' + str(ai) + '/account_facts/retirement/prior_year_end_balance' not in cu for (ai, _), balance in zip(represented, balances))
        if represented and aggregate is None:
            issues.append(Issue('missing_ira_aggregate', '/portfolio' + path, 'Aggregate is not populated for represented owner IRA accounts; no balance was imputed.', source=NEW_CI_GUIDE))
        elif aggregate is not None and known(path) and all_known and decimal(aggregate) != sum((decimal(balance) for balance in balances), ZERO):
            invalid(path, 'Computed prior-year aggregate must equal the represented traditional/rollover/SEP/SIMPLE IRA balances for this owner, across all scopes.')
        elif not represented and aggregate is None and path not in cu:
            states['/portfolio' + path] = 'not_applicable'
    values['structural_valid'] = not any(i.code in ['schema_invalid', 'cross_field_invalid', 'unknown_structural_dependency', 'unsupported_dollar_basis'] for i in issues)
    values['units'] = {'money': 'USD, supplied 2026_usd dollar basis', 'rates_and_shares': 'decimal fractions', 'quantity': 'holding/lot units as supplied', 'dates': 'ISO YYYY-MM-DD'}
    values['contract_version'] = '0.1.0'
    values['wealth_reconciliation'] = {'verified': values['structural_valid'], 'excluded_assets_modelled': False}
    trace = [{'stage': 'validation', 'sources': [PERSONA_SOURCE, PARAMETERS_SOURCE, NEW_CI_SOURCE, NEW_CI_GUIDE], 'note': 'Validated original nested record directly; IDs, wrappers, owners, scopes and unknowns retained. No trades, income, legacy fields or basis were fabricated.', 'persona_provenance': persona['provenance'], 'portfolio_provenance': portfolio['provenance']}]
    status = 'needs_input' if any(i.status == 'needs_input' for i in issues) else 'unsupported' if any(i.status == 'unsupported' for i in issues) else 'provisional' if any(i.status == 'provisional' for i in issues) else 'complete'
    return Component(status, values, issues, trace)

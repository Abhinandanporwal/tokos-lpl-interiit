"""CI 0.1.0 account/holding/lot facts and explicitly reported annual events.

Snapshot embedded gains never become sales. This module creates no external
transaction grammar and does not run supplied archived implementations.
"""
from __future__ import annotations
from datetime import date
from decimal import Decimal
from typing import Any
from .core import Component, Context, D, ZERO, Issue

CI_SOURCE = 'CI_PI/ci/schema/ci.schema.json'
CAP_RULES = ('L-B0025-V00011', 'L-B0025-V00013', 'L-B0025-V00024')
SPECIAL_BASIS = ('L-B0026-V00041', 'L-B0026-V00042', 'L-B0026-V00014',
                 'L-B0025-V00020', 'L-B0025-V00022')

def field_state(record: dict[str, Any], path: str, value: Any, *, not_applicable: bool=False) -> str:
    """Preserve explicit unknown ancestors as well as unknown leaf values."""
    unknown = record.get('unknown_fields', [])
    if any(path == p or path.startswith(p+'/') for p in unknown):
        return 'unknown'
    if not_applicable:
        return 'not_applicable'
    return 'unknown' if value is None else 'known'

def provenance_at(portfolio: dict[str, Any], path: str) -> list[dict[str, Any]]:
    return [p.copy() for p in portfolio.get('provenance', [])
            if p['field'] == path or path.startswith(p['field']+'/') or p['field'].startswith(path+'/')]

def holding_period(acquired: date, as_of: date) -> str:
    """Calendar-year test: more than one year, never a fixed 365-day shortcut.

    CAP rules L-B0025-V00011/V00013/V00024. This is a snapshot term as of
    valuation, not a determination that a disposal occurred on that date.
    """
    if as_of < acquired:
        raise ValueError('Acquisition cannot be after valuation')
    anniversary_passed = ((as_of.year > acquired.year+1) or
        (as_of.year == acquired.year+1 and (as_of.month,as_of.day) > (acquired.month,acquired.day)))
    return 'long_term' if anniversary_passed else 'short_term'

def _references(ctx: Context, ids: tuple[str, ...]) -> list[dict[str, Any]]:
    return [ctx.policy.reference(row) for fid in ids for row in ctx.policy.find(fact_id=fid)]

def _carryovers(ctx: Context) -> tuple[dict[str, Any], dict[str, Any]]:
    values, states = {}, {}
    for key in ('capital_loss_carryover_short_term','capital_loss_carryover_long_term',
                'suspended_passive_losses','nol_carryover','charitable_carryover'):
        path = '/tax_inputs/'+key
        raw = ctx.persona.get('tax_inputs', {}).get(key)
        state = field_state(ctx.persona,path,raw)
        values[key] = D(str(raw)) if state == 'known' else None
        states[key] = {'input_path':'/persona'+path,'state':state}
    return values,states

def determine(ctx: Context) -> Component:
    out = Component('unsupported', {'input_path':'ci_0_1_0_accounts_snapshot_and_reported_annual_facts',
        'taxable_events':None, 'reported_taxable_events':[], 'unresolved_reported_distributions':[], 'realized_short_term_gain':None,
        'realized_long_term_gain':None, 'snapshot_accounts':[], 'snapshot_holdings':[],
        'embedded_gain_short_term':None, 'embedded_gain_long_term':None,
        'embedded_gain_unclassified':None, 'carryovers_generated':None,
        'supported_event_path':'explicit_roth_distribution_taxable_part_only'})
    if not ctx.validation.values.get('structural_valid',False):
        out.status = 'needs_input'
        out.issues.append(Issue('invalid_event_dependencies','/portfolio',
            'Correct CI/persona validation errors before normalizing accounts and annual facts.',source=CI_SOURCE))
        return out
    portfolio = ctx.portfolio
    as_of = date.fromisoformat(portfolio['valuation_date'])
    timing_known = portfolio['tax_year'] == as_of.year
    if not timing_known:
        out.issues.append(Issue('annual_counter_timing_ambiguous','/portfolio/tax_year',
            'CI tax_year differs from valuation calendar year. Account fields named this_year cannot be assigned to the requested annual ledger without a supplied timing convention. No current-year amounts are substituted.'))
    known_st,known_lt,known_unclassified = ZERO,ZERO,ZERO
    missing_embedded = False
    missing_term = False
    term_rules=[row for fid in CAP_RULES for row in ctx.policy.find(fact_id=fid)]
    term_fallback=[row for row in term_rules if row['tax_year'].isdigit() and int(row['tax_year'])<2026]
    out.assumptions.extend({'code':'fixed_2026_snapshot_earlier_holding_rule','fact_id':row['fact_id'],
        'source_year':row['tax_year'],'policy_target_year':2026,
        'message':'Latest supplied earlier holding-period rule retained. Affected snapshot term classifications are provisional.'}
        for row in term_fallback)
    for ai,account in enumerate(portfolio['accounts']):
        ap = f'/accounts/{ai}'
        owner = account['owner']
        facts = account['account_facts']
        normalized = {'account_id':account['account_id'],'owner':owner,
            'account_type':account['account_type'],'tax_bucket':account['tax_bucket'],
            'scope':account['scope'],'value':D(str(account['value'])),
            'registration':account['registration'],'input_path':'/portfolio'+ap,
            'account_facts':facts,'provenance':provenance_at(portfolio,ap)}
        out.values['snapshot_accounts'].append(normalized)
        for hi,holding in enumerate(account['holdings']):
            hp = ap+f'/holdings/{hi}'
            hnorm = {'account_id':account['account_id'],'owner':owner,
                'holding_id':holding['holding_id'],'account_type':account['account_type'],
                'tax_bucket':account['tax_bucket'],'product_type':holding['product_type'],
                'market_value':D(str(holding['market_value'])),'tax_flags':holding['tax_flags'],
                'income_character_shares':holding['income'],'lots':[],
                'input_path':'/portfolio'+hp,'provenance':provenance_at(portfolio,hp)}
            for li,lot in enumerate(holding['lots']):
                lp=hp+f'/lots/{li}'
                taxable=account['tax_bucket']=='taxable'
                bstate=field_state(portfolio,lp+'/basis_total',lot['basis_total'],
                    not_applicable=lot['basis_status']=='not_applicable')
                if lot['basis_status']=='unknown':
                    bstate='unknown'
                basis=D(str(lot['basis_total'])) if bstate=='known' else None
                dstate=field_state(portfolio,lp+'/acquisition_date',lot['acquisition_date'])
                vstate=field_state(portfolio,lp+'/market_value',lot['market_value'])
                how_state=field_state(portfolio,lp+'/how_acquired',lot['how_acquired'])
                term=None
                embedded=None
                if taxable and basis is not None and vstate=='known':
                    embedded=D(str(lot['market_value']))-basis
                    if dstate=='known' and how_state=='known' and lot['how_acquired'] in ('purchase','reinvested_dividends'):
                        if all(ctx.policy.find(fact_id=fid) for fid in CAP_RULES):
                            term=holding_period(date.fromisoformat(lot['acquisition_date']),as_of)
                    if lot['how_acquired']=='gift':
                        out.issues.append(Issue('gift_dual_basis_and_tacking_unresolved','/portfolio'+lp,
                            'Donor basis and gift-date value are represented, but donor holding-period start and gift-tax basis adjustments are not. Preserve reported basis; do not infer one gain/loss basis or a tacked holding period.',
                            'unsupported','TAX_DATA_STANDARD L-B0026-V00041/V00042; L-B0025-V00020'))
                    elif lot['how_acquired']=='inheritance':
                        out.issues.append(Issue('inherited_basis_election_unresolved','/portfolio'+lp,
                            'Date-of-death value is represented, but whether section 1014 basis/elections apply is not explicit. Preserve reported basis; long-term inherited-property rule is conditional on section 1014.',
                            'unsupported','TAX_DATA_STANDARD L-B0026-V00014; L-B0025-V00022'))
                    if term=='short_term': known_st+=embedded
                    elif term=='long_term': known_lt+=embedded
                    else:
                        known_unclassified+=embedded
                        missing_term=True
                elif taxable:
                    missing_embedded=True
                    out.issues.append(Issue('lot_basis_or_value_unknown','/portfolio'+lp,
                        'Taxable lot basis or value is unknown. No basis, value or embedded gain is imputed.',source=CI_SOURCE))
                if taxable and dstate=='unknown':
                    missing_term=True
                    out.issues.append(Issue('lot_acquisition_unknown','/portfolio'+lp+'/acquisition_date',
                        'Lot acquisition date is unknown; snapshot holding period is unavailable.',source=CI_SOURCE))
                hnorm['lots'].append({**lot,'account_id':account['account_id'],'owner':owner,
                    'holding_id':holding['holding_id'],'basis_state':bstate,'acquisition_state':dstate,'value_state':vstate,
                    'basis_total':basis,'snapshot_value_minus_reported_basis':embedded,
                    'snapshot_holding_period':term,
                    'snapshot_holding_period_status':('provisional' if term_fallback else 'complete') if term else 'unsupported' if taxable else 'not_applicable',
                    'input_path':'/portfolio'+lp,
                    'provenance':provenance_at(portfolio,lp)})
            out.values['snapshot_holdings'].append(hnorm)
        retirement=facts['retirement']
        if retirement is not None:
            rp=ap+'/account_facts/retirement'
            normalized['retirement_annual_fact_states']={key:field_state(portfolio,rp+'/'+key,retirement[key])
                for key in ('after_tax_basis','prior_year_end_balance','distributions_taken_this_year','rmd_taken_this_year')}
            amount=retirement['distributions_taken_this_year']
            state=field_state(portfolio,rp+'/distributions_taken_this_year',amount)
            if state!='known' or D(str(amount))>0:
                out.values['unresolved_reported_distributions'].append({
                    'account_id':account['account_id'],'owner':owner,
                    'event_type':'retirement_distribution_aggregate',
                    'gross_amount':D(str(amount)) if state=='known' else None,
                    'amount':None,'input_path':'/portfolio'+rp+'/distributions_taken_this_year',
                    'source':CI_SOURCE,'provenance':provenance_at(portfolio,rp)})
                out.issues.append(Issue('retirement_taxable_character_unresolved','/portfolio'+rp+'/distributions_taken_this_year',
                    'Gross annual distributions, account basis and prior balance now exist. Current-year-end IRA aggregate balance, rollover/transfer/QCD classification and event dates are absent; do not derive taxable distributions or pro-rata/conversion income.',
                    'unsupported',CI_SOURCE))
            rmd_state=field_state(portfolio,rp+'/rmd_taken_this_year',retirement['rmd_taken_this_year'])
            normalized['rmd_reference']={'required_amount':None,
                'taken_reported':D(str(retirement['rmd_taken_this_year'])) if rmd_state=='known' else None,
                'taken_state':rmd_state,
                'note':'Taken amount is not a newly generated distribution. RMD formula/table eligibility and beneficiary facts are not established; prior balance is not the current year-end pro-rata denominator.'}
        roth=facts['roth']
        if roth is not None:
            rp=ap+'/account_facts/roth/distributions_this_year'
            distribution=roth['distributions_this_year']
            gross_state=field_state(portfolio,rp+'/amount',distribution['amount'])
            taxable_state=field_state(portfolio,rp+'/taxable_part',distribution['taxable_part'])
            amount=D(str(distribution['taxable_part'])) if taxable_state=='known' and timing_known else None
            gross=D(str(distribution['amount'])) if gross_state=='known' and timing_known else None
            if gross is None:
                amount=None
                out.issues.append(Issue('roth_gross_distribution_unknown','/portfolio'+rp+'/amount',
                    'Reported gross amount is unknown or timing is unresolved. Taxable-part bounds cannot be validated, so event inclusion is withheld.'))
            if owner not in ('primary','spouse'):
                amount=None
                out.issues.append(Issue('roth_return_owner_unresolved','/portfolio'+ap+'/owner',
                    'Joint/trust registration does not identify the person whose retirement distribution belongs on the return. Account ownership is preserved; no person allocation is invented.'))
            if amount is not None and gross is not None and amount>gross:
                amount=None
                out.issues.append(Issue('roth_taxable_exceeds_gross','/portfolio'+rp+'/taxable_part',
                    'Reported taxable_part cannot exceed the reported gross distribution amount.'))
            if amount is None:
                out.issues.append(Issue('roth_taxable_part_unknown','/portfolio'+rp+'/taxable_part',
                    'Supply the existing Roth taxable_part field or resolve annual timing. Do not infer taxability from first contribution year or conversion history alone.'))
            event={'event_id':account['account_id']+':roth_distribution:'+str(portfolio['tax_year']),
                'account_id':account['account_id'],'owner':owner,'character':'ordinary',
                'event_type':'caller_reported_roth_distribution','amount':amount,'gross_amount':gross,
                'jurisdiction':ctx.persona.get('household',{}).get('state'),
                'input_path':'/portfolio'+rp+'/taxable_part','source':CI_SOURCE,
                'provenance':provenance_at(portfolio,rp),
                'taxability_path':'caller_supplied_taxable_part_not_recomputed',
                'additional_tax':None,'distribution_ordering_verified':False}
            out.values['reported_taxable_events'].append(event)
            if amount is not None and amount>0:
                out.issues.append(Issue('roth_additional_tax_unresolved','/portfolio'+rp,
                    'Reported taxable amount is retained once; contribution-basis ordering, conversion taxable/nontaxable breakdowns, distribution dates and applicable additional-tax exceptions are absent.',
                    'unsupported',CI_SOURCE))
        if facts['annuity'] is not None:
            out.issues.append(Issue('annuity_event_amount_missing','/portfolio'+ap+'/account_facts/annuity',
                'Contract owner, investment-in-contract, issue/start dates and expected return now exist, but actual annual payout/withdrawal/exchange amount and event type/date do not. No contract value or payout-rate multiplication becomes taxable income.',
                'unsupported',CI_SOURCE))
        if facts['hsa'] is not None:
            hsa_path=ap+'/account_facts/hsa/distributions_this_year/other'
            hsa_other=facts['hsa']['distributions_this_year']['other']
            hsa_state=field_state(portfolio,hsa_path,hsa_other)
            if hsa_state!='known' or D(str(hsa_other))>0:
                out.values['unresolved_reported_distributions'].append({
                    'account_id':account['account_id'],'owner':owner,
                    'event_type':'hsa_nonmedical_distribution',
                    'gross_amount':D(str(hsa_other)) if hsa_state=='known' else None,
                    'amount':None,'input_path':'/portfolio'+hsa_path,
                    'source':CI_SOURCE,'provenance':provenance_at(portfolio,hsa_path)})
            out.issues.append(Issue('hsa_distribution_scope_unresolved','/portfolio'+ap+'/account_facts/hsa',
                'Qualified-medical and other HSA distribution amounts are preserved as account facts. Their gross-income inclusion, beneficiary ownership and additional-tax exceptions are not implemented in this event path.',
                'unsupported',CI_SOURCE))
    out.values['embedded_gain_known_partial']={'short_term':known_st,'long_term':known_lt,'unclassified':known_unclassified}
    if not missing_embedded and not missing_term:
        out.values['embedded_gain_short_term']=known_st
        out.values['embedded_gain_long_term']=known_lt
        out.values['embedded_gain_unclassified']=known_unclassified
    out.values['embedded_gain_status']='needs_input' if missing_embedded else 'unsupported' if missing_term else 'provisional' if term_fallback else 'complete'
    out.values['carryovers_supplied'],out.values['carryover_input_states']=_carryovers(ctx)
    aggregate=portfolio['aggregates']['prior_year_end_traditional_balance']
    out.values['prior_year_end_traditional_balance_reported']={}
    out.values['prior_year_end_traditional_balance_states']={}
    for owner,raw in aggregate.items():
        state=field_state(portfolio,'/aggregates/prior_year_end_traditional_balance/'+owner,raw)
        out.values['prior_year_end_traditional_balance_reported'][owner]=D(str(raw)) if state=='known' else None
        out.values['prior_year_end_traditional_balance_states'][owner]=state
    out.issues.extend([
        Issue('sale_transaction_contract_missing','/portfolio/accounts',
            'Account IDs, owners, holding IDs, lot IDs, units and acquisition/basis facts are represented. Executable sale quantities/proceeds/trade dates and lot-selection instructions are absent; no sale or realized capital gain is inferred.',
            'unsupported',CI_SOURCE),
        Issue('wash_sale_event_window_missing','/portfolio/accounts',
            'purchased_within_30_days is only a holding flag. It does not provide dated replacement purchases/sales, quantities, substantially-identical links or future-window events; wash-sale adjustments remain unresolved.',
            'unsupported',CI_SOURCE),
        Issue('annual_income_payments_missing','/portfolio/accounts',
            'Holding income fields are character shares and trailing yield, not annual paid amounts. No distribution income or return-of-capital basis reduction is inferred from current value or yield.',
            'unsupported',CI_SOURCE)])
    out.trace=[{'stage':'account_events','source':CI_SOURCE,
        'note':'Normalized account-owner-holding-lot relationships; snapshot gains excluded from annual income. Explicit Roth taxable_part is a caller-reported event path, not derived ordering.'}]+_references(ctx,CAP_RULES+SPECIAL_BASIS)
    for entry in portfolio.get('provenance',[]):
        if entry['source_type'] in ('synthetic','team_assumption','public_proxy'):
            out.assumptions.append({'code':'supplied_ci_provenance','field':entry['field'],
                'source_type':entry['source_type'],'confidence':entry['confidence'],
                'note':'Caller-supplied provenance retained; engine did not impute.'})
    return out

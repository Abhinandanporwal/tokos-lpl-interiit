"""Dated portfolio cost scenarios using supplied 2026 cost and asset data.

No supplied dataset code is imported. Money is unrounded Decimal. Statements
about executed actions, return conventions and contracts belong to the caller.
"""
from __future__ import annotations

from datetime import date
from decimal import Context, Decimal, DecimalException, Inexact, InvalidOperation, localcontext

from .cost_catalog import CostDataError
from .new_ci import RETIREMENT as TRADITIONAL_ACCOUNTS, ROTH as ROTH_ACCOUNTS

ZERO = Decimal(0)
CASES = ('favours', 'base', 'against')
FUNDS = ('etf', 'mutual_fund', 'money_market_fund')
RETIREMENT = TRADITIONAL_ACCOUNTS | ROTH_ACCOUNTS | {'inherited_ira', 'inherited_roth_ira'}


def number(value, name, *, signed=False, fraction=False):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, Decimal, str)):
        raise ValueError(name + ' must be exact money/fraction or null')
    try:
        amount = Decimal(value)
    except (InvalidOperation, ValueError) as exc:
        raise ValueError('Invalid decimal: ' + name) from exc
    if not amount.is_finite() or not signed and amount < 0 or fraction and amount > 1:
        raise ValueError('Invalid amount: ' + name)
    return amount


def record(value, required, optional=()):
    if not isinstance(value, dict) or not set(required) <= set(value) or set(value) - set(required) - set(optional):
        raise ValueError('Unexpected or missing cost-facts fields')
    return value


def flag(value):
    if value is not None and type(value) is not bool:
        raise ValueError('Cost flags must be booleans or null')
    return value


def text(value):
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError('Cost identity/source must be a nonempty unpadded string')
    return value


def identities(portfolio):
    accounts = {a['account_id']: a for a in portfolio['accounts']}
    holdings = {(a['account_id'], h['holding_id']): h for a in portfolio['accounts'] for h in a['holdings']}
    return accounts, holdings


def product_id(holding):
    ref = holding['product_ref']
    ids = {v for v in (ref['catalog_id'], ref['ticker']) if v is not None}
    if len(ids) > 1:
        raise CostDataError('Conflicting product identifiers; explicit mapping required')
    return next(iter(ids), None)


def snapshot_costs(portfolio, catalog):
    """Parameter availability and indicative advisory cost, not executed fees."""
    unknown = set(portfolio.get('unknown_fields', []))
    rows, advisory = [], ZERO
    gaps = []
    for ai, account in enumerate(portfolio['accounts']):
        ap = f'/accounts/{ai}'
        rate = account['advisory_fee']['rate']
        if rate is None or ap + '/advisory_fee/rate' in unknown or ap + '/value' in unknown:
            gaps.append({'account_id': account['account_id'], 'code': 'advisory_snapshot_unknown'})
            advisory = None
        elif advisory is not None:
            advisory += Decimal(str(account['value'])) * Decimal(str(rate))
        for holding in account['holdings']:
            row = {'account_id': account['account_id'], 'holding_id': holding['holding_id'],
                   'product_id': None, 'cost_parameters': None, 'asset_metadata': None}
            try:
                pid = product_id(holding)
                row['product_id'] = pid
                row['candidate_annuity_product_terms'] = [dict(t) for t in catalog.annuity_terms if t['product_id'] == pid]
                if pid is None:
                    raise CostDataError('No exact product identifier')
                row['cost_parameters'] = dict(catalog.product(pid))
                row['asset_metadata'] = dict(catalog.assets[pid])
                row['fund_metadata'] = catalog.fund_metadata(pid)
            except CostDataError as exc:
                row['availability'] = str(exc)
                gaps.append({'holding_id': holding['holding_id'], 'code': 'product_cost_mapping_unavailable'})
            rows.append(row)
    return {'status': 'needs_input', 'mode': 'snapshot_only', 'holdings': rows,
            'indicative_existing_advisory_annualized': advisory, 'issues': gaps,
            'cost_scenarios': None, 'data_snapshot': catalog.snapshot(),
            'note': 'No trades or closures inferred. Supply portfolio_cost_facts_v1 for dated costs; annualized snapshot values are not actual paid fees.'}


class Scenario:
    def __init__(self, portfolio, facts, catalog, case):
        self.portfolio, self.facts, self.catalog, self.case = portfolio, facts, catalog, case
        self.accounts, self.holdings = identities(portfolio)
        self.unknown = set(portfolio.get('unknown_fields', []))
        self.lines, self.issues, self.trade_results = [], [], []
        self.seen = set()
        self.recurring_accounts = set()
        self.active_account = None

    def issue(self, code, identity, *, missing=True):
        self.issues.append({'code': code, 'identity': identity, 'missing_input': missing})

    def row(self, row, fields, optional=()):
        record(row, fields, optional)
        key = text(row['id'])
        if key in self.seen:
            raise ValueError('Duplicate cost event id')
        self.seen.add(key)
        text(row['source_id'])
        if row['account_id'] not in self.accounts:
            raise ValueError('Cost event refers to an unknown account')
        self.active_account = row['account_id']
        return self.accounts[row['account_id']]

    def input_value(self, account_id, suffix, value):
        index = next(i for i, a in enumerate(self.portfolio['accounts']) if a['account_id'] == account_id)
        return None if f'/accounts/{index}/' + suffix in self.unknown else value

    def dated(self, value):
        day = date.fromisoformat(value)
        if day.isoformat() != value or day.year != self.facts['event_year']:
            raise ValueError('Cost event date must be canonical and match event_year')
        return day

    def add(self, identity, kind, amount, basis='', *, included=False, timing='one_off', side=None):
        self.lines.append({'id': identity, 'kind': kind, 'amount': amount,
                           'account_id': self.active_account,
                           'incremental_charge': ZERO if included else amount,
                           'already_reflected': included, 'timing': timing, 'side': side,
                           'basis': basis, 'evidence': self.catalog.reference(basis)})
        if amount is None:
            self.issue(kind + '_unknown', identity)

    def trade(self, row):
        account = self.row(row, ('id', 'date', 'account_id', 'holding_id', 'product_id', 'side',
                                 'notional', 'route', 'quote_basis', 'commission_included', 'erisa',
                                 'load_class', 'source_id'),
                           ('commission_override', 'front_load_fraction', 'redemption_fraction',
                            'capital_event_id', 'tax_cost_convention', 'tax_eligible', 'asset_class'))
        self.dated(row['date'])
        if row['side'] not in ('buy', 'sell') or row['route'] not in ('sam', 'sam_transfer', 'mwp', 'brokerage', 'crypto', 'plan'):
            raise ValueError('Unsupported trade side or route')
        if row['route'] == 'sam_transfer' and row['side'] != 'sell':
            raise ValueError('SAM transfer route applies to current sales only')
        if row['quote_basis'] not in ('midpoint', 'execution', 'unknown'):
            raise ValueError('Unknown quote convention')
        amount = number(row['notional'], 'notional')
        if amount is None or amount <= 0:
            raise ValueError('Trade notional must be positive')
        included = flag(row['commission_included'])
        erisa, load = flag(row['erisa']), flag(row['load_class'])
        if included is None:
            self.issue('commission_inclusion_unknown', row['id'])
        pid = text(row['product_id'])
        if pid not in self.catalog.products and row.get('asset_class'):
            product = self.catalog.class_product(pid, row['asset_class'])
            self.issue('caller_classified_asset_outside_price_catalogue', row['id'], missing=False)
        else:
            product = self.catalog.product(pid)
        kind = product['instrument_kind']
        if row['route'] in ('sam', 'sam_transfer', 'mwp') and product['can_be_held_in_lpl_sam'] != 'yes':
            raise ValueError('Product cannot be held in the selected program')
        if row['route'] == 'crypto' and kind != 'crypto_spot':
            raise ValueError('Crypto route requires spot crypto')
        if row['side'] == 'sell':
            holding = self.holdings.get((row['account_id'], row['holding_id']))
            if holding is None:
                raise ValueError('Sale holding is not in its account')
            allowed = {'stock': {'us_stock', 'reit_stock'}, 'etf': {'etf'},
                       'mutual_fund': {'mutual_fund'}, 'money_market_fund': {'money_market_fund'},
                       'crypto_spot': {'crypto_spot'}, 'individual_treasury': {'individual_bond'}}
            if kind not in allowed.get(holding['product_type'], set()):
                raise ValueError('Cost product class conflicts with the sale holding type')
            pid = product_id(holding)
            if pid is not None and pid != row['product_id']:
                raise ValueError('Sale product conflicts with portfolio identity')
        commission, basis = None, ''
        override = number(row.get('commission_override'), 'commission_override')
        route = row['route']
        if override is not None:
            commission, basis = override, 'client actual fee override: ' + row['source_id']
        elif route == 'crypto':
            if kind != 'crypto_spot':
                raise ValueError('Crypto route requires spot crypto')
            commission = amount * self.catalog.number(product[f'exchange_fee_percent_per_leg_{self.case}']) / 100
            basis = 'X06 Binance venue PROXY; O079 / O091'
        elif route == 'mwp':
            if product['can_be_held_in_lpl_sam'] != 'yes':
                raise ValueError('Unsupported MWP product')
            commission, basis = self.catalog.rule('T06', self.case), 'T06 wrap sensitivity only'
        elif route == 'plan':
            if kind not in ('mutual_fund', 'money_market_fund') or row['side'] != 'sell':
                self.issue('plan_fee_requires_client_disclosure', row['id'])
            else:
                commission, basis = ZERO, 'X03 plan NAV redemption assumption; client override takes precedence'
        elif route == 'brokerage' or route == 'sam_transfer' and self.case == 'against' and row['side'] == 'sell':
            if row['side'] == 'sell' and (kind in ('us_stock', 'reit_stock', 'etf') or route == 'sam_transfer'):
                rule = 'X02' if route == 'sam_transfer' else 'X01'
                if self.case == 'against':
                    rate = self.catalog.rule(rule, 'against') / 100
                    floor = Decimal(self.catalog.parameters['brokerage_commission_minimum'])
                    cap = Decimal(self.catalog.parameters['brokerage_commission_principal_cap'])
                    commission = min(max(amount * rate, floor), amount * cap)
                else:
                    commission = self.catalog.rule('X01', self.case)
                    cap = Decimal(self.catalog.parameters['brokerage_commission_principal_cap'])
                    commission = min(commission, amount * cap)
                basis = rule + ' LPL proxy / assumption; O014 / O015'
            elif row['side'] == 'sell' and kind in ('mutual_fund', 'money_market_fund') and load is not None:
                rule = 'X04' if load else 'X03'
                commission, basis = self.catalog.rule(rule, self.case), rule + ' LPL proxy'
            else:
                self.issue('brokerage_fee_requires_client_terms', row['id'])
        else:
            if product['can_be_held_in_lpl_sam'] != 'yes':
                raise ValueError('Product cannot be traded in SAM')
            commission = self.catalog.number(product[f'sam_trade_charge_usd_{self.case}'])
            basis = product['sam_trade_charge_rule'] + ' ' + product['sam_trade_charge_basis']
            if kind == 'etf' and commission == 0:
                if erisa is None:
                    commission = None
                    self.issue('zero_ticket_requires_non_erisa', row['id'])
                elif erisa:
                    commission = self.catalog.rule('T03', self.case)
                    basis += ' ERISA exclusion: O008'
        self.add(row['id'], 'commission', commission, basis, included=included is True, side=row['side'])
        spread = self.catalog.number(product[f'spread_full_percent_{self.case}'])
        spread_status = product['spread_status']
        spread_amount = amount * spread / 200 if spread is not None else ZERO
        if spread is None and spread_status != 'not_applicable':
            self.issue('unsourced_spread_not_charged', row['id'], missing=False)
        if 'ASSUMPTION' in spread_status or 'user_decision' in spread_status:
            self.issue('spread_assumption', row['id'], missing=False)
        if row['quote_basis'] == 'unknown':
            spread_amount = None
        self.add(row['id'], 'half_spread', spread_amount,
                 product['spread_rule'] + ' ' + product['spread_basis'],
                 included=row['quote_basis'] == 'execution', side=row['side'])
        load_fee = ZERO
        key = 'front_load_fraction' if row['side'] == 'buy' else 'redemption_fraction'
        if key in row:
            rate = number(row[key], key, fraction=True)
            load_fee = None if rate is None else amount * rate
        elif row['side'] == 'buy':
            rate = self.catalog.number(product['front_load_reported_fraction'])
            if rate is not None:
                load_fee = amount * rate
            elif product['on_proposed_list'] == 'yes':
                load_fee = amount * self.catalog.rule('F02', self.case) / 100
            elif kind in FUNDS:
                load_fee = None
        else:
            rate = self.catalog.number(product['redemption_fee_reported_fraction'])
            if rate is not None:
                # Applicability (e.g. holding window) must be established, not inferred.
                load_fee = None
            if load is True:
                self.issue('unsourced_cdsc_not_charged', row['id'], missing=False)
            elif load is None and kind in FUNDS:
                self.issue('load_class_unknown', row['id'])
        self.add(row['id'], 'load_or_redemption', load_fee, 'F02 / F03; client terms when supplied', side=row['side'])
        if row.get('tax_cost_convention') not in (None, 'before_fees', 'already_net', 'not_taxable', 'unknown'):
            raise ValueError('Invalid tax cost convention')
        flag(row.get('tax_eligible'))
        self.trade_results.append({'id': row['id'], 'date': row['date'], 'side': row['side'],
                                   'account_id': row['account_id'], 'owner': account['owner'],
                                   'notional': amount,
                                   'capital_event_id': row.get('capital_event_id'),
                                   'tax_cost_convention': row.get('tax_cost_convention', 'unknown'),
                                   'tax_eligible': row.get('tax_eligible'), 'quote_basis': row['quote_basis'],
                                   'eligible_fee_amount': commission + load_fee if commission is not None and load_fee is not None else None})

    def recurring(self, row):
        account = self.row(row, ('id', 'account_id', 'side', 'program', 'average_value', 'year_fraction',
                                 'conventions', 'source_id', 'fee_assessment_value'),
                           ('advisory_fraction', 'account_fee', 'annuity_fraction', 'fund_exposures'))
        if row['side'] not in ('current', 'proposed') or row['program'] not in ('sam', 'mwp', 'lpl_brokerage', 'outside', 'plan'):
            raise ValueError('Unsupported recurring-cost side/program')
        identity = (row['account_id'], row['side'])
        if identity in self.recurring_accounts:
            raise ValueError('Use one annual recurring-cost exposure per account and side')
        self.recurring_accounts.add(identity)
        conventions = record(row['conventions'], ('advisory', 'account', 'annuity'))
        if any(v not in ('gross', 'net', 'unknown') for v in conventions.values()):
            raise ValueError('Recurring convention must be gross, net or unknown')
        value = number(row['average_value'], 'average_value')
        fee_value = number(row['fee_assessment_value'], 'fee_assessment_value')
        years = number(row['year_fraction'], 'year_fraction', fraction=True)
        if value is None or years is None or fee_value is None:
            raise ValueError('Recurring exposure and year fraction are required')
        side, program = row['side'], row['program']
        if program == 'sam' and side == 'proposed' and fee_value < self.catalog.rule('I02'):
            self.issue('below_general_sam_program_minimum', row['id'], missing=False)
        if 'advisory_fraction' in row:
            rate = number(row['advisory_fraction'], 'advisory_fraction', fraction=True)
            basis = 'client advisory agreement: ' + row['source_id']
        elif side == 'current':
            rate = self.input_value(row['account_id'], 'advisory_fee/rate', account['advisory_fee']['rate'])
            rate = None if rate is None else Decimal(str(rate))
            basis = 'C07 client current advisory fee'
        elif program in ('sam', 'mwp'):
            rule = 'A01' if program == 'sam' else 'A02'
            # Combined scenarios hold the advisory band at its own base.
            rate, basis = self.catalog.rule(rule, self.facts.get('advisory_case', 'base')) / 100, rule + ' own fee assumption'
        else:
            rate, basis = None, 'client agreement required'
        fees = None if rate is None else value * rate
        if program == 'mwp' and fees is not None:
            fees += value * self.catalog.rule('A03', self.case) / 100
            basis += '; A03 manager fee assumption'
        self.recurring_line(row, 'advisory', fees, basis, years)
        if 'account_fee' in row:
            annual = number(row['account_fee'], 'account_fee')
            basis = 'client annual account fee: ' + row['source_id']
        elif program == 'sam':
            annual, basis = ZERO, 'C01 / C02'
            if account['account_type'] in RETIREMENT:
                annual += self.catalog.rule('C01', self.case)
            threshold = Decimal(self.catalog.parameters['sam_small_account_threshold'])
            alt = Decimal(self.catalog.parameters['sam_small_account_alternative_threshold'])
            if fee_value < threshold:
                annual += self.catalog.rule('C02', 'base' if self.case == 'against' and fee_value >= alt else self.case)
        elif program == 'mwp':
            annual, basis = ZERO, 'C01 maintenance excluded in MWP / O064'
        elif program == 'lpl_brokerage':
            annual, basis = self.catalog.rule('C06', self.case), 'C06 / O073'
        else:
            annual, basis = None, 'outside/plan fee requires client disclosure'
        self.recurring_line(row, 'account', annual, basis, years)
        annuity = account['account_facts']['annuity']
        if annuity is not None:
            if 'annuity_fraction' in row:
                rate = number(row['annuity_fraction'], 'annuity_fraction', fraction=True)
            else:
                charges = [self.input_value(row['account_id'], 'account_facts/annuity/annual_charges/' + k, v)
                           for k, v in annuity['annual_charges'].items()]
                rate = None if any(v is None for v in charges) else sum((Decimal(str(v)) for v in charges), ZERO)
            self.recurring_line(row, 'annuity', None if rate is None else value * rate, 'C08 client contract; I03 gross-series guard', years)
        for exposure in row.get('fund_exposures', []):
            record(exposure, ('product_id', 'average_value', 'return_basis'))
            product = self.catalog.product(exposure['product_id'])
            exposure_value = number(exposure['average_value'], 'fund exposure')
            if exposure_value is None:
                raise ValueError('Fund exposure is required')
            convention = exposure['return_basis']
            if convention not in ('own_history', 'net_proxy', 'gross_proxy'):
                raise ValueError('Invalid fund return convention')
            fraction, description = fund_ratio(self.catalog, product)
            amount = None if fraction is None else exposure_value * fraction * years
            if convention != 'gross_proxy':
                amount = ZERO
            self.add(row['id'], 'fund_expense', amount, 'F01 / I03 ' + description,
                     timing='recurring', side=side)

    def recurring_line(self, row, kind, annual, basis, years):
        convention = row['conventions'][kind]
        if convention == 'net':
            amount, included = ZERO, True
        elif convention == 'unknown':
            amount, included = None, False
        else:
            amount, included = (None if annual is None else annual * years), False
        self.add(row['id'], kind, amount, basis, included=included, timing='recurring', side=row['side'])

    def account_event(self, row, account_actions):
        account = self.row(row, ('id', 'date', 'account_id', 'kind', 'source_id'), ('fee_override',))
        self.dated(row['date'])
        kind = row['kind']
        if kind not in ('close', 'transfer_full', 'roth_conversion'):
            raise ValueError('Unknown account cost event')
        if kind == 'roth_conversion' and account['account_type'] not in RETIREMENT:
            raise ValueError('Conversion fee requires a retirement account')
        if kind in ('close', 'transfer_full'):
            if row['account_id'] in account_actions:
                raise ValueError('Closure/full transfer must not be charged twice')
            account_actions.add(row['account_id'])
        rule = 'C05' if kind == 'roth_conversion' else 'C03' if account['account_type'] in RETIREMENT else 'C04'
        amount = number(row.get('fee_override'), 'account event fee')
        basis = 'client actual charge'
        if amount is None:
            if kind == 'close' and account['account_type'] not in RETIREMENT:
                basis = 'Nonretirement closure without transfer requires client fee terms'
            else:
                amount, basis = self.catalog.rule(rule, self.case), rule + ' LPL schedule; proxy for outside custodian'
        self.add(row['id'], kind, amount, basis)

    def exit_event(self, row):
        self.row(row, ('id', 'date', 'account_id', 'holding_id', 'amount', 'charge_base',
                       'free_remaining', 'market_value_adjustment', 'source_id', 'action'),
                      ('end_date_is_first_free_day',))
        if row['action'] not in ('sale', 'withdrawal'):
            raise ValueError('Exit action must be sale or withdrawal')
        first_free_day = flag(row.get('end_date_is_first_free_day'))
        day = self.dated(row['date'])
        holding = self.holdings.get((row['account_id'], row['holding_id']))
        if holding is None:
            raise ValueError('Unknown exit holding')
        amount, base, free = [number(row[k], k) for k in ('amount', 'charge_base', 'free_remaining')]
        mva = number(row['market_value_adjustment'], 'market_value_adjustment', signed=True)
        if any(x is None for x in (amount, base, free)) or base > amount:
            raise ValueError('Explicit exit amount, charge base and remaining free allowance required')
        terms = holding['exit_terms']
        account_index = next(i for i,a in enumerate(self.portfolio['accounts']) if a['account_id'] == row['account_id'])
        holding_index = self.portfolio['accounts'][account_index]['holdings'].index(holding)
        prefix = f'/accounts/{account_index}/holdings/{holding_index}/exit_terms'
        if any(p == prefix or p.startswith(prefix + '/') for p in self.unknown):
            self.add(row['id'], 'contract_exit', None, 'X05 unknown client contract')
            return
        rate = None
        if terms['kind'] == 'none':
            rate = ZERO
        elif terms['applies_to'] not in (row['action'], 'both', None):
            rate = ZERO
        elif terms['applies_to'] is not None and terms['anchor_date'] and terms['schedule']:
            anchor = date.fromisoformat(terms['anchor_date'])
            if day < anchor:
                raise ValueError('Exit precedes contract anchor')
            year = day.year - anchor.year - ((day.month, day.day) < (anchor.month, anchor.day)) + 1
            schedule = terms['schedule']
            if len({r['from_year'] for r in schedule}) != len(schedule):
                raise ValueError('Duplicate contract schedule year')
            matches = [r for r in schedule if r['from_year'] <= year]
            end = date.fromisoformat(terms['end_date']) if terms['end_date'] else None
            if end is not None and (day > end or day == end and first_free_day is True):
                rate = ZERO
            elif end == day and first_free_day is None:
                self.issue('contract_end_date_inclusivity_unknown', row['id'])
            elif matches:
                rate = Decimal(str(max(matches, key=lambda r:r['from_year'])['rate']))
        charge = None if rate is None else max(ZERO, base - free) * rate
        self.add(row['id'], 'contract_exit', charge, 'X05 explicit client contract schedule')
        if terms['market_value_adjustment'] is False:
            if mva not in (None, ZERO):
                raise ValueError('MVA conflicts with contract')
            mva = ZERO
        elif terms['market_value_adjustment'] is None:
            mva = None
        self.add(row['id'], 'market_value_adjustment', mva, 'client signed MVA; positive is a cost, negative a credit')
        self.issue('guarantee_forfeiture_and_distribution_tax_not_established', row['id'], missing=False)

    def run(self):
        with localcontext(Context(prec=40)) as arithmetic:
            arithmetic.traps[Inexact] = True
            for row in self.facts['trades']:
                self.trade(row)
            for row in self.facts['recurring']:
                self.recurring(row)
            actions = set()
            for row in self.facts['account_events']:
                self.account_event(row, actions)
            for row in self.facts['exit_events']:
                self.exit_event(row)
            missing = any(r['incremental_charge'] is None for r in self.lines)
            incomplete = self.facts['complete'] is not True or any(i['missing_input'] for i in self.issues)
            total = sum((r['incremental_charge'] for r in self.lines if r['incremental_charge'] is not None), ZERO)
            current = [r for r in self.lines if r['timing'] == 'recurring' and r['side'] == 'current']
            proposed = [r for r in self.lines if r['timing'] == 'recurring' and r['side'] == 'proposed']
            one_off = [r for r in self.lines if r['timing'] == 'one_off']
            def subtotal(rows):
                if incomplete or any(r['incremental_charge'] is None for r in rows):
                    return None
                return sum((r['incremental_charge'] for r in rows), ZERO)
            stay, new, transition = subtotal(current), subtotal(proposed), subtotal(one_off)
            switch = None if new is None or transition is None else new + transition
            difference = None if stay is None or switch is None else switch - stay
            mixed = bool(current and proposed)
        return {'status': 'needs_input' if missing or incomplete else 'provisional',
                'known_modeled_cost': total, 'modeled_cost_total': None if missing or incomplete or mixed else total,
                'cost_by_alternative': {'stay_recurring': stay, 'switch_one_off': transition,
                                        'switch_recurring': new, 'switch_total': switch},
                'incremental_switch_cost': difference,
                'lines': self.lines, 'issues': self.issues, 'trades': self.trade_results,
                'note': ('Modeled scope only; staying and switching are alternatives. The combined modeled_cost_total is null when both recurring alternatives are supplied; use cost_by_alternative. '
                         'known_modeled_cost is a line-item subtotal, not an all-in comparison cost. Unsourced excluded charges are flagged, not proven zero. No automatic tax deduction.')}


def fund_ratio(catalog, product):
    metadata = catalog.fund_metadata(product['product_id'])
    if metadata:
        for key in ('expense_ratio_net', 'expense_ratio_gross'):
            if key == 'expense_ratio_net' and metadata['fee_waiver_end_date'] and date.fromisoformat(metadata['fee_waiver_end_date']) < catalog.data_date:
                continue
            rate = catalog.number(metadata[key])
            if rate is not None:
                return rate, key + '; effective ' + metadata['effective_date'] + '; ' + metadata['source']
    status = product['expense_ratio_status']
    if status.startswith('HAVE'):
        percent = catalog.number(product['expense_ratio_percent_INFO_ONLY_do_not_charge'])
        if percent is not None:
            return percent / 100, status
    if status == 'not applicable':
        return ZERO, status
    return None, 'Full expense ratio unavailable; ' + status


def calculate_costs(portfolio, facts, catalog):
    record(facts, ('schema_version', 'event_year', 'complete', 'trades', 'recurring', 'account_events', 'exit_events'),
           ('advisory_case', 'tax_reconciliation', 'benefit_before_costs', 'break_even_inputs'))
    if facts['schema_version'] != 'portfolio_cost_facts_v1':
        raise ValueError('Unsupported cost facts version')
    if type(facts['event_year']) is not int or not 1 <= facts['event_year'] <= 9999:
        raise ValueError('Invalid cost event year')
    flag(facts['complete'])
    if facts.get('advisory_case', 'base') not in CASES:
        raise ValueError('Invalid advisory fee band')
    for key in ('trades', 'recurring', 'account_events', 'exit_events'):
        if not isinstance(facts[key], list):
            raise ValueError('Cost event groups must be lists')
    try:
        cases = {case: Scenario(portfolio, facts, catalog, case).run() for case in CASES}
    except DecimalException as exc:
        raise ValueError('Cost amounts exceed exact supported Decimal arithmetic') from exc
    result = {'schema_version': 'portfolio_cost_result_v1', 'law_year': 2026,
            'event_year': facts['event_year'], 'data_snapshot': catalog.snapshot(),
            'cases': cases,
            'scope': 'Current 2026 cost release used for all event years; cases are bounds, not probabilities.',
            'omitted_costs': ['market impact', 'unsourced bond/crypto spread', 'unreported CDSC',
                              'unknown plan/outside custodian charges', 'regulatory levies',
                              'forfeited guarantees', 'unreported contract charges']}
    result['net_benefit_by_case'] = None
    result['verdict_changes_across_cost_cases'] = None
    result['break_even'] = None
    if 'benefit_before_costs' in facts:
        benefit = number(facts['benefit_before_costs'], 'benefit_before_costs', signed=True)
        if benefit is not None:
            try:
                with localcontext(Context(prec=40)) as arithmetic:
                    arithmetic.traps[Inexact] = True
                    values = {case: None if rows['incremental_switch_cost'] is None else benefit - rows['incremental_switch_cost']
                              for case, rows in cases.items()}
            except DecimalException as exc:
                raise ValueError('Benefit exceeds exact supported Decimal arithmetic') from exc
            result['net_benefit_by_case'] = values
            if all(v is not None for v in values.values()):
                result['verdict_changes_across_cost_cases'] = len({(v > 0) - (v < 0) for v in values.values()}) > 1
    if 'break_even_inputs' in facts:
        inputs = record(facts['break_even_inputs'], ('annual_advantage_before_new_advisory',
                                                     'annual_advisory_billing_value',
                                                     'advantage_before_commission', 'commission_trade_value'))
        vals = {k: number(v, k, signed='advantage' in k) for k,v in inputs.items()}
        with localcontext(Context(prec=40)):
            result['break_even'] = {
                'advisory_fraction': (None if vals['annual_advantage_before_new_advisory'] is None
                                      or not vals['annual_advisory_billing_value'] else
                                      vals['annual_advantage_before_new_advisory'] / vals['annual_advisory_billing_value']),
                'commission_fraction': (None if vals['advantage_before_commission'] is None
                                         or not vals['commission_trade_value'] else
                                         vals['advantage_before_commission'] / vals['commission_trade_value']),
                'scope': 'Caller supplies advantages after all other costs and taxes; this does not derive performance or a recommendation.'}
    return result

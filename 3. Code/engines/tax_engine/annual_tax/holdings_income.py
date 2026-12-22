"""Dividends, interest and capital-gain distributions from the HOLDINGS of taxable accounts (added 18 Nov 2026, D-026; extended 19 Nov 2026, D-031).

A persona holds income streams of its own; the CI holds the portfolio. The income the portfolio throws off in the tax year was in neither. This module derives it from our asset data, ONLY when the caller states it in the
attestation `holdings_income`, and discloses every assumption.

SOURCES (our final asset data, ASSET_DATA_V2): `other_tables/fund_tax_character/fund_payment_character.csv` for funds (per payment: amount per share, ordinary / long-term-gain / return-of-capital shares, qualified amount);
`01_Equities_and_indices/distributions.csv` for single stocks (amount per share; the character is "not assessed" in the data); `*/prices.csv` for the price on the valuation date. Nothing is taken from the CI's own
`income` block (assumption T3-8).

METHOD, per holding of a taxable account (owner primary, spouse or joint, as the return's owners allow):
  units       the CI's units (holding or lots); when the CI gives none: market value / the closing price on the valuation date (the last price on or before it)         [D-031: fills the units]
  per-share payments of the LATEST COMPLETE CALENDAR YEAR before the tax year x units
    funds     ordinary income = sum(total x ordinary share) (qualified dividends inside it); qualified = sum(qualified per share); capital-gain distribution = sum(total x long-term share); return of capital: not income
    stocks    ordinary income = sum(total per share); ASSUMED qualified dividends (a REIT stock: none qualified); flagged "character not assessed"                         [D-031]
    tax-exempt funds (an explicit short list: MUB, the iShares national municipal bond ETF; a classification, not a data row): the ordinary part is EXEMPT interest, reported apart and NOT in income [D-031]
The statement the caller makes: source = 'latest_complete_year_payments_x_units'; tax_exempt_interest_not_separated = true (a municipal fund NOT on the short list is taxed here, which overstates the tax);
income_is_not_in_the_persona_streams = true; source_id.
NOT done (disclosed): the actual payments of the tax year (last year's are the proxy), reinvestment effects on basis, foreign tax credit, state exemption of Treasury interest, dividends in tax-deferred accounts, dividends of a stock with no payments in the data.
"""
from __future__ import annotations

import csv
from decimal import Decimal
from pathlib import Path
from typing import Any

D = Decimal
ZERO = D(0)
ROOT = Path(__file__).resolve().parents[1]
ASSET = ROOT.parent.parent / 'data' / 'unzipped' / 'ASSET_DATA_FINAL' / 'ASSET_DATA_V2'
PAYMENTS = ASSET / 'other_tables' / 'fund_tax_character' / 'fund_payment_character.csv'
STOCK_DISTRIBUTIONS = ASSET / '01_Equities_and_indices' / 'distributions.csv'
REQUIRED = ('source', 'tax_exempt_interest_not_separated', 'income_is_not_in_the_persona_streams', 'source_id')
TAX_EXEMPT = {'MUB': 'iShares National Muni Bond ETF: exempt-interest dividends (federal). A classification (a team assumption), not a data row'}
_CACHE: dict[str, Any] = {}


def _per_product() -> dict[str, list[dict[str, Any]]]:
    if 'rows' not in _CACHE:
        rows: dict[str, list[dict[str, Any]]] = {}
        if PAYMENTS.exists():
            with open(PAYMENTS, encoding='utf-8', newline='') as handle:
                for r in csv.DictReader(handle):
                    if not r['total_per_share_in_our_table'] or not r['ex_date']:
                        continue
                    rows.setdefault(r['product_id'].upper(), []).append(r)
        _CACHE['rows'] = rows
    return _CACHE['rows']


def _stock_payments() -> dict[str, list[dict[str, str]]]:
    if 'stocks' not in _CACHE:
        rows: dict[str, list[dict[str, str]]] = {}
        if STOCK_DISTRIBUTIONS.exists():
            with open(STOCK_DISTRIBUTIONS, encoding='utf-8', newline='') as handle:
                for r in csv.DictReader(handle):
                    if r.get('total_per_share') and r.get('ex_date'):
                        rows.setdefault(r['product_id'].upper(), []).append(r)
        _CACHE['stocks'] = rows
    return _CACHE['stocks']


def _prices(tickers: set[str]) -> dict[str, list[tuple[str, Decimal]]]:
    """{ticker: [(date, close)] ascending} for the tickers asked, scanned once from every domain's prices.csv and cached."""
    have = _CACHE.setdefault('prices', {})
    need = {t for t in tickers if t not in have}
    if need:
        found: dict[str, dict[str, Decimal]] = {t: {} for t in need}
        for path in sorted(ASSET.glob('*/prices.csv')):
            with open(path, encoding='utf-8', newline='') as handle:
                for r in csv.DictReader(handle):
                    t = r['product_id'].upper()
                    if t in found and r.get('close'):
                        try:
                            found[t][r['date']] = D(r['close'])
                        except Exception:
                            pass
        for t in need:
            have[t] = sorted(found[t].items())
    return {t: have.get(t, []) for t in tickers}


def stated_in_full(stated: Any) -> bool:
    return (isinstance(stated, dict) and all(k in stated for k in REQUIRED) and stated['source'] == 'latest_complete_year_payments_x_units'
            and stated['tax_exempt_interest_not_separated'] is True and stated['income_is_not_in_the_persona_streams'] is True
            and isinstance(stated['source_id'], str) and bool(stated['source_id'].strip()))


def _issue(code: str, message: str) -> dict[str, Any]:
    return {'code': code, 'message': message, 'blocking': False, 'path': '/portfolio/accounts'}


def _ci_units(holding: dict[str, Any]) -> Decimal | None:
    if holding.get('units') is not None:
        return D(str(holding['units']))
    lots = [lot.get('units') for lot in holding.get('lots') or []]
    if lots and all(u is not None for u in lots):
        return sum((D(str(u)) for u in lots), ZERO)
    return None


def _value(holding: dict[str, Any]) -> Decimal | None:
    if holding.get('market_value') is not None:
        return D(str(holding['market_value']))
    lots = [lot.get('market_value') for lot in holding.get('lots') or []]
    return sum((D(str(v)) for v in lots), ZERO) if lots and all(v is not None for v in lots) else None


def _frac(value: str) -> Decimal:
    return D(value) if value not in ('', None) else ZERO


def compute(portfolio: dict[str, Any], stated: Any, year: int | None, return_owners: tuple[str, ...] = ('primary', 'spouse'), as_of: str | None = None) -> dict[str, Any]:
    """-> {'ordinary', 'qualified', 'capital_gain_distributions', 'return_of_capital', 'tax_exempt_interest', 'investment_income', 'ledger', 'left_out', 'issues', 'assumptions', 'used'};
    all zero unless the statement is complete. `as_of` (the valuation date, ISO) lets a holding without units get units = value / price."""
    out: dict[str, Any] = {'ordinary': ZERO, 'qualified': ZERO, 'capital_gain_distributions': ZERO, 'return_of_capital': ZERO, 'tax_exempt_interest': ZERO, 'investment_income': ZERO,
                           'ledger': [], 'left_out': [], 'issues': [], 'assumptions': [], 'used': False}
    if not stated_in_full(stated):
        if stated is not None:
            out['issues'].append(_issue('holdings_income_statement_incomplete', 'the attestation holdings_income must state: ' + ', '.join(REQUIRED) + '; nothing was derived'))
        return out
    if type(year) is not int:
        return out
    funds = _per_product()
    if not funds:
        out['issues'].append(_issue('payment_character_table_not_found', 'the asset data table fund_payment_character.csv was not found: holdings income was not derived'))
        return out
    stocks = _stock_payments()
    todo = []
    for account in portfolio.get('accounts', []):
        if account.get('tax_bucket') != 'taxable' or account.get('owner') not in ('primary', 'spouse', 'joint'):
            continue
        owner = account.get('owner')
        if owner == 'joint':
            if 'spouse' not in return_owners:
                out['left_out'].append({'account_id': account['account_id'], 'holding_id': None, 'ticker': None, 'why': 'a joint account on a return that is not a joint return: the share of this filer is not known'})
                continue
        elif owner not in return_owners:
            continue
        for holding in account.get('holdings', []):
            ticker = str((holding.get('product_ref') or {}).get('ticker') or '').upper()
            if ticker and holding.get('product_type') not in ('bank_deposit', 'cd'):
                todo.append((account, holding, ticker))
    need_price = {t for _, h, t in todo if _ci_units(h) is None and as_of}
    prices = _prices(need_price) if need_price else {}
    for account, holding, ticker in todo:
        is_fund = ticker in funds
        rows = funds.get(ticker) or stocks.get(ticker)
        base = {'account_id': account['account_id'], 'holding_id': holding['holding_id'], 'ticker': ticker}
        if not rows:
            out['left_out'].append(dict(base, why='no payment row for the product in the data'))
            continue
        date_key = 'ex_date'
        years = sorted({int(r[date_key][:4]) for r in rows if int(r[date_key][:4]) < year})
        if not years:
            out['left_out'].append(dict(base, why='no payment before the tax year'))
            continue
        use_year = years[-1]
        units, units_source = _ci_units(holding), 'ci'
        if units is None:
            value, series = _value(holding), prices.get(ticker) or []
            price = next((p for d, p in reversed(series) if as_of and d <= as_of), None)
            if value is None or price is None or price <= 0:
                out['left_out'].append(dict(base, why='the CI gives no units and no price on or before the valuation date was found'))
                continue
            units, units_source = value / price, 'value_over_price'
        pay = [r for r in rows if int(r[date_key][:4]) == use_year]
        if is_fund:
            tot = lambda r: D(r['total_per_share_in_our_table'])
            ordinary = sum((tot(r) * _frac(r['ordinary_fraction']) for r in pay), ZERO)
            gains = sum((tot(r) * _frac(r['long_term_gain_fraction']) for r in pay), ZERO)
            roc = sum((tot(r) * _frac(r['return_of_capital_fraction']) for r in pay), ZERO)
            qualified = min(sum((_frac(r['qualified_per_share']) for r in pay), ZERO), ordinary)
            total = sum((tot(r) for r in pay), ZERO)
            character = 'fund_table'
        else:
            total = sum((D(r['total_per_share']) for r in pay), ZERO)
            ordinary, gains, roc = total, ZERO, ZERO
            qualified = ZERO if holding.get('product_type') == 'reit_stock' else total
            character = 'stock_dividend_character_not_assessed'
        exempt = ZERO
        if ticker in TAX_EXEMPT:
            exempt, ordinary, qualified = ordinary, ZERO, ZERO
        line = dict(base, units=str(units), units_source=units_source, payment_year_used=use_year, payments=len(pay), per_share_total=str(total), ordinary_income=str(units * ordinary),
                    qualified_dividends=str(units * qualified), capital_gain_distribution=str(units * gains), return_of_capital_not_income=str(units * roc), tax_exempt_interest=str(units * exempt), source=character)
        out['ledger'].append(line)
        out['ordinary'] += units * ordinary
        out['qualified'] += units * qualified
        out['capital_gain_distributions'] += units * gains
        out['return_of_capital'] += units * roc
        out['tax_exempt_interest'] += units * exempt
    out['investment_income'] = out['ordinary'] + out['capital_gain_distributions']
    out['used'] = bool(out['ledger'])
    if out['left_out']:
        out['issues'].append(_issue('holdings_income_left_out_for_some_holdings', '%d holding(s) have no derived income (no payment row, no units and no price): the result UNDERSTATES their dividends and interest' % len(out['left_out'])))
    if out['used']:
        out['assumptions'] = [
            {'code': 'holdings_income_uses_last_complete_year_payments', 'message': 'The tax year\'s payments are not known on the valuation date: the per-share payments of the latest complete calendar year before it, times the units, are the estimate.'},
            {'code': 'holdings_tax_exempt_interest_only_for_the_listed_funds', 'message': 'Only the funds on the short list (%s) have their interest treated as exempt; any other municipal fund is taxed here, which overstates the tax.' % ', '.join(sorted(TAX_EXEMPT))},
            {'code': 'holdings_capital_gain_distributions_in_the_preferential_bucket', 'message': 'Long-term capital-gain distributions are placed with the qualified dividends (the same 0/15/20% stack) and in net investment income.'}]
        if any(x['source'] == 'stock_dividend_character_not_assessed' for x in out['ledger']):
            out['assumptions'].append({'code': 'stock_dividends_assumed_qualified', 'message': 'The data does not assess the character of a single stock\'s dividends: they are treated as qualified (a REIT stock: ordinary), which may be too favourable.'})
        if any(x['units_source'] == 'value_over_price' for x in out['ledger']):
            out['assumptions'].append({'code': 'units_are_value_over_price', 'message': 'Where the CI gives no units, units = market value / the closing price on or before the valuation date (asset data prices.csv).'})
    return out

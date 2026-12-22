"""Snapshot-only expense-ratio diagnostics for the current CI contract.

Fund expense ratios describe annual fund operating expenses relative to
average net assets. A single valuation is not an annual average, and prices or
returns may already reflect expenses. This module never adjusts tax or returns.
"""
from decimal import Decimal


def snapshot_expense_ratios(portfolio):
    """Calculate indicative annualized costs from validated snapshot holdings."""
    unknown = set(portfolio.get('unknown_fields', []))
    rows = []
    total_value = Decimal(0)
    known_cost = Decimal(0)
    incomplete = False
    used_gross = False
    for ai, account in enumerate(portfolio['accounts']):
        for hi, holding in enumerate(account['holdings']):
            path = f'/accounts/{ai}/holdings/{hi}'
            value_path = path + '/market_value'
            value = None if value_path in unknown else Decimal(str(holding['market_value']))
            costs = holding['costs']
            net_path = path + '/costs/expense_ratio_net'
            gross_path = path + '/costs/expense_ratio_gross'
            net = None if net_path in unknown else costs['expense_ratio_net']
            gross = None if gross_path in unknown else costs['expense_ratio_gross']
            ratio_name = 'net' if net is not None else 'gross' if gross is not None else None
            ratio = Decimal(str(net if net is not None else gross)) if ratio_name else None
            if value is None:
                incomplete = True
                annualized = None
            else:
                total_value += value
                if value == 0:
                    annualized = Decimal(0)
                elif ratio is None:
                    annualized = None
                    incomplete = True
                else:
                    annualized = value * ratio
                    known_cost += annualized
                    used_gross |= ratio_name == 'gross'
            rows.append({'account_id': account['account_id'], 'holding_id': holding['holding_id'],
                         'input_path': '/portfolio' + path, 'market_value': value,
                         'expense_ratio': ratio, 'ratio_kind': ratio_name,
                         'expense_source': costs['expense_source'],
                         'indicative_annualized_expense': annualized})
    annualized = None if incomplete else known_cost
    blended = annualized / total_value if annualized is not None and total_value > 0 else None
    return {'status': 'needs_input' if incomplete else 'provisional',
            'valuation_date': portfolio['valuation_date'], 'holdings': rows,
            'covered_scope': 'all accounts in the supplied snapshot',
            'known_annualized_expense': known_cost,
            'indicative_annualized_expense': annualized,
            'blended_expense_ratio': blended,
            'gross_ratio_used': used_gross,
            'note': ('Illustrative annualized amount at snapshot values, not actual annual fees; '
                     'net ratio is preferred and gross is used only when net is unavailable. '
                     'No separate 12b-1 fee is added. No tax or investment return adjustment is made.')}

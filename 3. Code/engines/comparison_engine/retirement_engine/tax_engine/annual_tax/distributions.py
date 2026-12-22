"""Cash/reinvested distributions to characterized income and a reinvestment lot (Person 1, Delivery B).

Separates three things that must never be mixed: the income character and amount (what Person 2
may tax), the cash flow, and the basis movement (a reinvestment creates a lot whose basis is the
amount reinvested; the income is counted once, at the distribution).

Taxable accounts only. Return of capital is written off (ASSUMPTIONS T1-6) and refused. Characters
are taken as reported on the event; the qualified-dividend holding test is not recomputed (S21).
A capital gain distribution is treated as long-term (supplied rule L-B0443-V00012 / L-B0027-V00004).
"""
from __future__ import annotations
from datetime import date
from decimal import Decimal
from typing import Any
from .lot_ledger import LedgerError, ZERO, parse_date, to_decimal

INCOME_CHARACTERS = ('ordinary_interest', 'ordinary_dividend', 'qualified_dividend', 'reit_dividend',
                     'treasury_interest', 'capital_gain_distribution')
SEPARATE_FACT_CHARACTERS = ('tax_exempt_interest',)   # characterized only; inclusion is Person 2's decision
REFUSED_CHARACTERS = {'return_of_capital': 'return of capital is not modelled (ASSUMPTIONS T1-6)'}
REINVEST_KEYS = {'lot_id', 'units', 'amount'}
CAP_GAIN_DIVIDEND_RULES = ('L-B0443-V00012', 'L-B0027-V00004')


def parse_distribution(ev: dict[str, Any], where: str) -> dict[str, Any]:
    if ev.get('tax_bucket') != 'taxable':
        raise LedgerError('distribution_outside_taxable_account',
            f"{where}: tax_bucket {ev.get('tax_bucket')!r}; only taxable-account distributions are handled (retirement accounts are Delivery C)",
            'unsupported', f'{where}/tax_bucket')
    comps = ev.get('components')
    if not isinstance(comps, list) or not comps:
        raise LedgerError('missing_field', f'{where}: components (character and amount) are required', path=f'{where}/components')
    parsed = []
    for i, c in enumerate(comps):
        if not isinstance(c, dict) or set(c) != {'character', 'amount'}:
            raise LedgerError('invalid_event', f'{where}/components/{i} needs exactly character and amount', path=f'{where}/components/{i}')
        ch = c['character']
        if ch in REFUSED_CHARACTERS:
            raise LedgerError('character_not_modelled', f'{where}: {ch}: {REFUSED_CHARACTERS[ch]}', 'unsupported', f'{where}/components/{i}')
        if ch not in INCOME_CHARACTERS + SEPARATE_FACT_CHARACTERS:
            raise LedgerError('unknown_character', f'{where}: unknown income character {ch!r}', 'unsupported', f'{where}/components/{i}')
        amt = to_decimal(c['amount'], f'{where}/components/{i}/amount')
        if amt <= 0:
            raise LedgerError('invalid_amount', f'{where}: component amounts must be positive', path=f'{where}/components/{i}/amount')
        parsed.append((ch, amt))
    gross = sum((a for _, a in parsed), ZERO)
    reinv = None
    raw = ev.get('reinvestment')
    if raw is not None:
        if not isinstance(raw, dict) or set(raw) != REINVEST_KEYS:
            raise LedgerError('invalid_event', f'{where}/reinvestment needs exactly lot_id, units, amount', path=f'{where}/reinvestment')
        if not isinstance(raw['lot_id'], str) or not raw['lot_id']:
            raise LedgerError('missing_field', f'{where}/reinvestment/lot_id is required', path=f'{where}/reinvestment/lot_id')
        units = to_decimal(raw['units'], f'{where}/reinvestment/units')
        amount = to_decimal(raw['amount'], f'{where}/reinvestment/amount')
        if units <= 0 or amount <= 0:
            raise LedgerError('invalid_quantity', f'{where}: reinvested units and amount must be positive', path=f'{where}/reinvestment')
        if amount > gross:
            raise LedgerError('reinvestment_exceeds_distribution', f'{where}: reinvested amount exceeds the distribution', path=f'{where}/reinvestment/amount')
        reinv = {'lot_id': raw['lot_id'], 'units': units, 'amount': amount}
    return {'components': parsed, 'gross': gross, 'reinvestment': reinv}


def post_distribution(p: dict[str, Any], event_id: str, owner_id: str, account_id: str, asset_id: str,
                      effective: date, rule_provider: Any = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Return (characterized income records, one cash-flow record)."""
    income = []
    for ch, amt in p['components']:
        is_income = ch in INCOME_CHARACTERS
        term, term_status = None, 'not_applicable'
        if ch == 'capital_gain_distribution':
            have = rule_provider is not None and all(rule_provider.find(fact_id=f) for f in CAP_GAIN_DIVIDEND_RULES)
            term, term_status = ('long_term', 'complete') if have else (None, 'unsupported')
        income.append({'event_id': event_id, 'owner_id': owner_id, 'account_id': account_id, 'asset_id': asset_id,
                       'period': effective.year, 'effective_date': effective, 'character': ch, 'amount': amt, 'term': term, 'term_status': term_status,
                       'income_inclusion_amount': amt if is_income else None,
                       'inclusion_status': 'established_from_supplied_character' if is_income else 'separate_fact_not_income_here',
                       'provenance': [event_id]})
    reinvested = p['reinvestment']['amount'] if p['reinvestment'] else ZERO
    cash = {'event_id': event_id, 'owner_id': owner_id, 'account_id': account_id, 'asset_id': asset_id,
            'effective_date': effective, 'gross_amount': p['gross'], 'cash_amount': p['gross'] - reinvested,
            'reinvested_amount': reinvested, 'basis_effect': reinvested,
            'note': 'income is included once, at the distribution; reinvestment only creates a lot with basis = amount reinvested'}
    return income, cash

# ---- Person 2 helper API (merged unchanged from branch tax_person2; used by its tests) ----
from decimal import Context, ROUND_HALF_EVEN, localcontext

REPORTED_CHARACTERS = frozenset({
    'ordinary_interest', 'ordinary_dividend', 'qualified_dividend',
    'capital_gain_distribution', 'tax_exempt_interest',
})


def _amount(value: Decimal | int, name: str) -> Decimal:
    """Reject unknowns, floats, bools, negative and nonfinite monetary inputs."""
    if type(value) is int:
        value = Decimal(value)
    elif not isinstance(value, Decimal):
        raise ValueError(f'{name} must be a nonnegative finite Decimal or integer')
    if not value.is_finite() or value < 0:
        raise ValueError(f'{name} must be a nonnegative finite Decimal or integer')
    return value


def return_of_capital(basis: Decimal | int, amount: Decimal | int) -> dict[str, Decimal]:
    """Allocate an eligible nondividend distribution to basis and excess gain.

    Caller supplies the distribution allocated to this stock lot and already
    adjusted basis. Return a new result without mutating portfolio state. No
    tax-return or cents rounding is applied; arithmetic uses fixed precision 40.
    The integrator must establish holding period for any resulting gain.
    """
    basis = _amount(basis, 'basis')
    amount = _amount(amount, 'amount')
    # A fresh Context also isolates traps, exponent bounds and flags from callers.
    with localcontext(Context(prec=40, rounding=ROUND_HALF_EVEN)):
        reduction = min(basis, amount)
        return {
            'basis_before': basis,
            'basis_after': basis - reduction,
            'basis_reduction': reduction,
            'capital_gain': amount - reduction,
        }


def reported_income(amount: Decimal | int, character: str) -> dict[str, object]:
    """Retain explicitly supplied amount/character; never certify eligibility.

    For example, qualified_dividend requires independent qualification facts;
    tax_exempt_interest is a reported character, not universal state exemption.
    This helper neither duplicates the payment nor creates reinvestment lots.
    """
    amount = _amount(amount, 'amount')
    if not isinstance(character, str) or character not in REPORTED_CHARACTERS:
        raise ValueError('unsupported reported income character')
    return {'amount': amount, 'character': character,
            'verification': 'caller_reported_not_independently_verified'}

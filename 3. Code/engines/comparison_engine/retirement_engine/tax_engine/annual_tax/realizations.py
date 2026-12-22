"""Realization stage for the sole supported supplied CI 0.1.0 contract."""
from __future__ import annotations
from .core import Component, Context, Issue
from .account_events import CI_SOURCE, determine as determine_accounts


def determine(ctx: Context) -> Component:
    """Dispatch current validated account facts; never adapt legacy flat inputs."""
    if (not isinstance(ctx.portfolio, dict)
            or ctx.portfolio.get('schema_version') not in ('0.1.0', '0.1.1', '0.1.2')
            or not isinstance(ctx.portfolio.get('accounts'), list)):
        return Component('needs_input', {
            'input_path': 'invalid_ci_contract', 'taxable_events': None,
            'reported_taxable_events': [], 'unresolved_reported_distributions': [],
            'realized_short_term_gain': None, 'realized_long_term_gain': None,
            'snapshot_accounts': [], 'snapshot_holdings': [],
        }, [Issue('unsupported_ci_contract', '/portfolio',
            'Supply the current account/holding/lot CI 0.1.0 contract. Legacy flat holdings are not accepted or converted.',
            source=CI_SOURCE)])
    return determine_accounts(ctx)

"""Scoped state tax calculations over established state-specific facts.

`rules` holds the sourced per-jurisdiction 2026 parameter dataset, `resident`
applies it to caller-established components for a full-year resident, and
`illinois` remains the original bounded Illinois-only contract.
"""
from .rules import (FILING_STATUSES, StateRule, StateRuleError, StateRuleSet,
                    load_state_rules)
from .resident import calculate_state_resident, calculate_state_resident_v1

__all__ = ['FILING_STATUSES', 'StateRule', 'StateRuleError', 'StateRuleSet',
           'load_state_rules', 'calculate_state_resident', 'calculate_state_resident_v1']

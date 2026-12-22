"""Current Persona/CI intake and shared exact-contract helpers, without imputation."""
from __future__ import annotations

import json
import re
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, Iterator

from jsonschema import Draft202012Validator, FormatChecker

from .core import Component, D, Issue

PERSONA_SOURCE = 'Persona/PERSONA_SCHEMA.md'
CI_SOURCE = 'CI_PI/ci/schema/ci.schema.json'
PARAMETERS_SOURCE = 'Persona/PARAMETERS.md'


def load_contract(source_root: Path, relative: str) -> dict[str, Any]:
    """Read exactly the requested JSON or fenced-Markdown schema; no substitution."""
    path = source_root / relative
    text = path.read_text(encoding='utf-8-sig')
    if path.suffix.lower() == '.json':
        schema = json.loads(text, parse_float=D)
    else:
        blocks = re.findall(r'```json\s*(.*?)```', text, re.S)
        if len(blocks) != 1:
            raise ValueError(f'Expected one supplied JSON schema in {relative}')
        schema = json.loads(blocks[0], parse_float=D)
    Draft202012Validator.check_schema(schema)
    return schema


def pointer(path: Any) -> str:
    return '/' + '/'.join(str(p).replace('~', '~0').replace('/', '~1') for p in path)


def lookup(record: Any, path: str) -> tuple[bool, Any]:
    if path == '':
        return True, record
    if not path.startswith('/'):
        return False, None
    value = record
    try:
        for token in path[1:].split('/'):
            if re.search(r'~(?![01])', token):
                return False, None
            key = token.replace('~1', '/').replace('~0', '~')
            if isinstance(value, list):
                if not re.fullmatch(r'0|[1-9][0-9]*', key):
                    return False, None
                value = value[int(key)]
            else:
                value = value[key]
        return True, value
    except (KeyError, IndexError, TypeError, ValueError):
        return False, None


def walk(record: Any, path: str = '') -> Iterator[tuple[str, Any]]:
    yield path, record
    if isinstance(record, dict):
        for key, value in record.items():
            yield from walk(value, path + pointer([key]))
    elif isinstance(record, list):
        for index, value in enumerate(record):
            yield from walk(value, path + '/' + str(index))


def decimal(value: Any) -> Decimal:
    return value if isinstance(value, Decimal) else D(str(value))


def age_on(birth: str, valuation: str) -> int:
    born, on = date.fromisoformat(birth), date.fromisoformat(valuation)
    return on.year - born.year - ((on.month, on.day) < (born.month, born.day))


def _schema_issues(record: Any, schema: dict[str, Any], prefix: str, source: str) -> list[Issue]:
    # Never place jsonschema's value-containing message in the result/log.
    result = []
    for error in sorted(Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(record), key=lambda e: str(list(e.absolute_path))):
        path = prefix + pointer(error.absolute_path).rstrip('/')
        message = f'Value fails supplied schema constraint {error.validator}.'
        if error.validator == 'required' and isinstance(error.instance, dict):
            missing = [key for key in error.validator_value if key not in error.instance]
            # Report precise missing fields once per required node, deduplicate below.
            for key in missing:
                result.append(Issue('schema_invalid', path + pointer([key]), 'Required supplied-schema field is absent.', source=source))
        else:
            result.append(Issue('schema_invalid', path, message, source=source))
    unique = {(i.code, i.path, i.message): i for i in result}
    return list(unique.values())


def _field_states(persona: dict[str, Any]) -> dict[str, str]:
    """States only: do not emit personal input values or invent nullable defaults."""
    unknown = persona.get('unknown_fields', [])
    unknown = unknown if isinstance(unknown, list) else []
    states = {}
    for path, value in walk(persona):
        if path in unknown:
            states[path] = 'unknown'
        elif value == 'not_applicable':
            states[path] = 'not_applicable'
        elif value is None:
            states[path] = 'null_conditional_or_unknown'
        elif value == []:
            states[path] = 'intentionally_unset' if path == '/retirement/checkpoint_ages' else 'empty'
    # Explicit null meanings established by the schema/questions.
    household = persona.get('household', {})
    if isinstance(household, dict):
        for key in ['spouse', 'mfs_facts']:
            path = '/household/' + key
            if household.get(key) is None and path not in unknown:
                status = household.get('filing_status')
                if (key == 'spouse' and status not in ['married_joint', 'married_separate']) or (key == 'mfs_facts' and status != 'married_separate'):
                    states[path] = 'not_applicable'
        if household.get('retirement_state') is None and '/household/retirement_state' not in unknown:
            states['/household/retirement_state'] = 'same_as_current_state'
    for path in ['/profile/client_inflation_rate', '/liquidity/max_lockup_years']:
        exists, value = lookup(persona, path)
        if exists and value is None and path not in unknown:
            states[path] = 'intentionally_unset'
    return states


def validate(persona: dict[str, Any], portfolio: dict[str, Any], policy: Any) -> Component:
    """Validate only the current supplied nested CI contract; no legacy route."""
    from .new_ci import validate_new
    return validate_new(persona, portfolio, policy)

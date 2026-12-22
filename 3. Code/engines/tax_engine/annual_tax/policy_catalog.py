"""Policy selection primitives used by the bounded annual engine.

Records and applicability are caller-supplied. An evidence label is metadata,
not a determination that a rule is verified or legally applicable.
"""
from dataclasses import dataclass, field, replace
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path
from types import MappingProxyType


class PolicyLookupError(ValueError):
    """A required fact is missing or has multiple applicable records."""


def _year(value):
    return type(value) is int and 1 <= value <= 9999


def _text(value):
    return isinstance(value, str) and bool(value.strip())


@dataclass(frozen=True)
class PolicyFact:
    parameter: str
    jurisdiction: str
    filing_status: str
    unit: str
    value: Decimal
    source_year: int
    effective_from: int
    effective_through: int
    authority: str
    evidence_status: str

    def __post_init__(self):
        if not all(_text(x) for x in (self.parameter, self.jurisdiction, self.filing_status,
                                      self.unit, self.authority, self.evidence_status)):
            raise ValueError('fact dimensions and evidence metadata must be nonempty strings')
        if not isinstance(self.value, Decimal) or not self.value.is_finite():
            raise ValueError('fact value must be a finite Decimal')
        if not all(_year(x) for x in (self.source_year, self.effective_from, self.effective_through)):
            raise ValueError('fact years must be calendar years')
        if self.effective_from > self.effective_through:
            raise ValueError('fact applicability interval is reversed')


@dataclass(frozen=True)
class PolicyBundle:
    bundle_id: str
    law_year: int
    facts: tuple[PolicyFact, ...]
    identity: str = field(init=False)

    def __post_init__(self):
        if not _text(self.bundle_id) or not _year(self.law_year):
            raise ValueError('bundle id and law year are required')
        facts = tuple(self.facts)
        if any(not isinstance(fact, PolicyFact) for fact in facts):
            raise ValueError('bundle facts must be PolicyFact instances')
        object.__setattr__(self, 'facts', facts)
        index = {}
        for fact in facts:
            if fact.effective_from <= self.law_year <= fact.effective_through:
                key = (fact.parameter, fact.jurisdiction, fact.filing_status, fact.unit)
                index.setdefault(key, []).append(fact)
        object.__setattr__(self, '_index', MappingProxyType({key: tuple(rows) for key, rows in index.items()}))
        rows = sorted((f.parameter, f.jurisdiction, f.filing_status, f.unit, str(f.value),
                       f.source_year, f.effective_from, f.effective_through, f.authority,
                       f.evidence_status) for f in facts)
        payload = json.dumps([self.bundle_id, self.law_year, rows], ensure_ascii=True,
                             separators=(',', ':')).encode('utf-8')
        object.__setattr__(self, 'identity', hashlib.sha256(payload).hexdigest())

    def __deepcopy__(self, memo):
        # Facts, identity and the private index are immutable.
        return self

    def __reduce__(self):
        # Reconstruct the derived immutable index for multiprocessing callers.
        return (type(self), (self.bundle_id, self.law_year, self.facts))

    def require(self, parameter, jurisdiction, filing_status, unit):
        """Return exactly one matching applicable fact, or raise explicitly."""
        matches = self._index.get((parameter, jurisdiction, filing_status, unit), ())
        if len(matches) != 1:
            raise PolicyLookupError(f'Expected exactly one applicable fact; found {len(matches)}')
        return matches[0]


_FALLBACK_PREFIX = 'latest_available_fallback_from_'


def fallback_facts(bundle):
    """Describe older-year values carried forward without 2026 verification."""
    result = []
    for fact in bundle.facts:
        if fact.evidence_status.startswith(_FALLBACK_PREFIX):
            prior, original = fact.evidence_status[len(_FALLBACK_PREFIX):].split(':', 1)
            result.append({'parameter': fact.parameter, 'jurisdiction': fact.jurisdiction,
                           'filing_status': fact.filing_status, 'unit': fact.unit,
                           'value': str(fact.value), 'source_year': fact.source_year,
                           'prior_law_year': int(prior), 'authority': fact.authority,
                           'prior_evidence_status': original,
                           'status': 'prior_value_not_verified_for_target_year'})
    return result


def with_latest_fallback(current, historical_bundles):
    """Carry missing keys from latest older available bundle, visibly provisional.

    Older values are assumptions, not a claim they remain law. Existing target
    facts always win; incompatible dimensions, future sources, and ambiguity
    never silently satisfy a missing fact.
    """
    current_keys = {(f.parameter, f.jurisdiction, f.filing_status, f.unit)
                    for f in current.facts if f.effective_from <= current.law_year <= f.effective_through}
    candidates = {}
    for bundle in historical_bundles:
        if bundle.law_year >= current.law_year:
            continue
        for fact in bundle.facts:
            key = (fact.parameter, fact.jurisdiction, fact.filing_status, fact.unit)
            if (key in current_keys or fact.source_year > current.law_year
                    or not fact.effective_from <= bundle.law_year <= fact.effective_through):
                continue
            candidates.setdefault(key, []).append((bundle.law_year, fact))
    additions = []
    for key, rows in sorted(candidates.items()):
        latest = max(year for year, _ in rows)
        matches = [fact for year, fact in rows if year == latest]
        if len(matches) != 1:
            raise PolicyLookupError('Ambiguous latest fallback fact: ' + str(key))
        fact = matches[0]
        additions.append(replace(fact, effective_from=current.law_year, effective_through=current.law_year,
                                 evidence_status=f'{_FALLBACK_PREFIX}{latest}:{fact.evidence_status}'))
    if not additions:
        return current
    return PolicyBundle(current.bundle_id + '+latest-prior-fallback', current.law_year,
                        current.facts + tuple(additions))


def load_policy_bundle(path):
    """Load explicitly sourced facts from a versioned, offline JSON bundle.

    Source metadata describes the review performed; it is not independently
    authenticated by this loader. Decimal values must be JSON strings.
    """
    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('duplicate JSON key: ' + key)
            result[key] = value
        return result

    data = json.loads(Path(path).read_text(encoding='utf-8'), object_pairs_hook=unique_object)
    if (not isinstance(data, dict)
            or set(data) != {'format_version', 'bundle_id', 'law_year', 'groups'}
            or type(data['format_version']) is not int or data['format_version'] != 1):
        raise ValueError('unsupported policy bundle format')
    facts = []
    for group in data['groups']:
        if set(group) != {'source_year', 'effective_from', 'effective_through', 'authority', 'evidence_status', 'facts'}:
            raise ValueError('invalid policy source group')
        for row in group['facts']:
            if not isinstance(row, list) or len(row) != 5 or not isinstance(row[4], str):
                raise ValueError('fact row requires four dimensions and a Decimal string')
            try:
                value = Decimal(row[4])
            except InvalidOperation as exc:
                raise ValueError('invalid fact value') from exc
            facts.append(PolicyFact(*row[:4], value, group['source_year'], group['effective_from'],
                                    group['effective_through'], group['authority'], group['evidence_status']))
    return PolicyBundle(data['bundle_id'], data['law_year'], facts)

"""Sourced, versioned 2026 state resident income-tax rule specifications.

A rule record states what an authority publishes for one jurisdiction and tax
year. Loading a record is not a determination that it is complete, current or
applicable to a particular taxpayer: `evidence_status` and `unverified` travel
with the data and are reported by every calculation that relies on them.

Values are Decimal strings in the source file. Nothing here reads the network,
imports an archived engine or substitutes a federal amount for a state amount.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from types import MappingProxyType
import hashlib
import json

FILING_STATUSES = ('single', 'mfj', 'mfs', 'hoh', 'qss')
STRUCTURES = ('none', 'flat', 'graduated')
# The tokens topic ST-13 of the frozen tax package uses for the figure a
# resident's state taxable income is built from. `own_tax_base` means the state
# builds income on its own form lines and takes no federal figure as its start;
# the Montana token means federal AGI reduced by the federal standard or
# itemized deduction on the state's own line. `tools/apply_base_rules.py`
# writes them; it never translates one into another.
STARTING_POINTS = ('federal_agi', 'federal_taxable_income', 'own_tax_base',
                   'federal_agi_then_federal_standard_or_itemized_deduction')
# The figure the caller supplies is federal adjusted gross income. Montana's
# token names what the state does *after* that figure -- it deducts the federal
# standard or itemized amount on its own form line -- so its starting figure is
# still federal AGI and that deduction is a real subtraction, not a repeat.
STARTING_POINTS_FROM_FEDERAL_AGI = (
    'federal_agi', 'federal_agi_then_federal_standard_or_itemized_deduction')
# The figure the caller supplies already contains the federal standard or
# itemized deduction. A state allowance that is only the federal amount under
# another name must not be subtracted from it a second time.
STARTING_POINTS_CONTAINING_THE_FEDERAL_DEDUCTION = ('federal_taxable_income',)
BASE_RULE_ELEMENTS = ('starting_point', 'additions', 'subtractions', 'other_state_credit',
                      'part_year_income_scope', 'part_year_tax_method')
# Tier 11 is the package's ASSUMED rank: the state's own document for that cell
# was not read and the method read in other states was applied instead.
ASSUMED_BASE_RULE_TIER = 11
EVIDENCE_STATUSES = ('verified_primary', 'verified_secondary', 'unverified')

DEDUCTION_MODELS = ('none', 'fixed', 'fixed_with_phaseout', 'percent_of_agi', 'sliding_scale')
EXEMPTION_MODELS = ('none', 'amount', 'credit')
PHASEOUT_TYPES = ('none', 'agi_cliff', 'linear_reduction', 'stepped_reduction')


class StateRuleError(ValueError):
    """A rule record is structurally invalid, not merely incomplete."""


def _decimal(value, label, *, nonnegative=True, allow_none=False):
    if value is None:
        if allow_none:
            return None
        raise StateRuleError(label + ' is required')
    if not isinstance(value, str) or value != value.strip() or not value:
        raise StateRuleError(label + ' must be an unpadded nonempty Decimal string')
    try:
        amount = Decimal(value)
    except InvalidOperation as exc:
        raise StateRuleError(label + ' is not a valid Decimal') from exc
    if not amount.is_finite():
        raise StateRuleError(label + ' must be finite')
    if nonnegative and amount < 0:
        raise StateRuleError(label + ' must be nonnegative')
    return amount


# No state allowance approaches this. A bound makes a transposed decimal point
# a load error rather than a silent six-figure deduction.
ALLOWANCE_CEILING = Decimal('1000000')


def _allowance(raw, label):
    amount = _decimal(raw, label, allow_none=True)
    if amount is not None and amount > ALLOWANCE_CEILING:
        raise StateRuleError(f'{label} exceeds any plausible state allowance')
    return amount


def _status_map(raw, label, *, allow_none=False):
    """Every supported filing status must be stated explicitly or not at all."""
    if raw is None:
        if allow_none:
            return None
        raise StateRuleError(label + ' is required')
    if not isinstance(raw, dict) or set(raw) != set(FILING_STATUSES):
        raise StateRuleError(label + ' must give every supported filing status exactly once')
    return MappingProxyType({status: _allowance(raw[status], f'{label}.{status}')
                             for status in FILING_STATUSES})


def _amount_by_status(raw, label, *, allow_none=True):
    """One amount for every status, or a per-status map where the law differs.

    Kansas allows $850 for single and head of household but $700 for married
    filers, so a per-person amount cannot be a single scalar for every state.
    """
    if raw is None:
        if allow_none:
            return None
        raise StateRuleError(label + ' is required')
    if isinstance(raw, dict):
        return _status_map(raw, label)
    amount = _decimal(raw, label)
    return MappingProxyType({status: amount for status in FILING_STATUSES})


@dataclass(frozen=True)
class Band:
    """One closed-open rate band on an established state taxable base."""
    lower: Decimal
    upper: Decimal | None
    rate: Decimal


def _bands(raw, label):
    if not isinstance(raw, list) or not raw:
        raise StateRuleError(label + ' must be a nonempty band list')
    bands = []
    for index, row in enumerate(raw):
        if not isinstance(row, list) or len(row) != 3:
            raise StateRuleError(f'{label}[{index}] must be [lower, upper_or_null, rate]')
        lower = _decimal(row[0], f'{label}[{index}].lower')
        upper = _decimal(row[1], f'{label}[{index}].upper', allow_none=True)
        rate = _decimal(row[2], f'{label}[{index}].rate')
        if rate >= 1:
            # A rate of 1 or more is a percentage written as a fraction, or a
            # transposed decimal point. No state taxes income at 100 percent.
            raise StateRuleError(f'{label}[{index}].rate is not below 100 percent')
        if upper is not None and upper <= lower:
            raise StateRuleError(f'{label}[{index}] upper bound does not exceed its lower bound')
        bands.append(Band(lower, upper, rate))
    if bands[0].lower != Decimal(0):
        raise StateRuleError(label + ' must begin at zero, stating any zero-rate band explicitly')
    if bands[-1].upper is not None:
        raise StateRuleError(label + ' must leave the final band open-ended')
    for left, right in zip(bands, bands[1:]):
        if left.upper != right.lower:
            raise StateRuleError(label + ' bands are not contiguous')
    return tuple(bands)


@dataclass(frozen=True)
class Phaseout:
    """A reduction of an allowance as income rises above a stated threshold."""
    type: str
    thresholds: MappingProxyType | None = None
    rate: Decimal | None = None
    step: Decimal | None = None
    step_amount: Decimal | None = None
    floor: Decimal = Decimal(0)
    basis: str = 'state_agi'

    @staticmethod
    def parse(raw, label):
        if raw is None:
            return Phaseout('none')
        if not isinstance(raw, dict) or 'type' not in raw:
            raise StateRuleError(label + ' must be an object with a type')
        kind = raw['type']
        if kind not in PHASEOUT_TYPES:
            raise StateRuleError(label + ' has an unsupported phase-out type: ' + str(kind))
        allowed = {'type', 'thresholds', 'rate', 'step', 'step_amount', 'floor', 'basis', 'note'}
        if not set(raw) <= allowed:
            raise StateRuleError(label + ' has unsupported phase-out fields')
        basis = raw.get('basis', 'state_agi')
        if basis not in ('state_agi', 'federal_agi'):
            raise StateRuleError(label + ' phase-out basis must be state_agi or federal_agi')
        return Phaseout(kind, _status_map(raw.get('thresholds'), label + '.thresholds', allow_none=True),
                        _decimal(raw.get('rate'), label + '.rate', allow_none=True),
                        _decimal(raw.get('step'), label + '.step', allow_none=True),
                        _decimal(raw.get('step_amount'), label + '.step_amount', allow_none=True),
                        _decimal(raw.get('floor'), label + '.floor', allow_none=True) or Decimal(0),
                        basis)


@dataclass(frozen=True)
class Deduction:
    model: str
    amounts: MappingProxyType | None = None
    additional_age65_or_blind: Decimal | None = None
    phaseout: Phaseout = field(default_factory=lambda: Phaseout('none'))
    rate: Decimal | None = None
    minimum: MappingProxyType | None = None
    maximum: MappingProxyType | None = None
    itemized_allowed: bool = True
    # True where the amounts recorded here are the federal deduction under a
    # state name and the jurisdiction's starting figure already contains it
    # (Colorado, North Dakota and Iowa). Subtracting them again deducts the
    # same allowance twice. Set by `tools/apply_base_rules.py` from the frozen
    # package's own `document_grade`, never by hand.
    already_included_in_starting_point: bool = False
    note: str = ''
    # Where the addition per age or blindness box differs by filing status (Missouri and
    # Nebraska publish different steps for single, joint and head of household), the scalar
    # above cannot hold it. A status mapped to null states no addition for that status: a
    # caller who claims one is refused, never given a neighbouring status's figure. A record
    # states the scalar or this map, never both.
    age65_or_blind_by_status: MappingProxyType | None = None

    @property
    def grants_age65_or_blind(self) -> bool:
        return self.additional_age65_or_blind is not None or self.age65_or_blind_by_status is not None

    @staticmethod
    def parse(raw, label):
        if raw is None:
            raise StateRuleError(label + ' is required; state "model": "none" when there is no deduction')
        if not isinstance(raw, dict) or raw.get('model') not in DEDUCTION_MODELS:
            raise StateRuleError(label + ' needs a supported model: ' + ', '.join(DEDUCTION_MODELS))
        model = raw['model']
        allowed = {'model', 'amounts', 'additional_age65_or_blind', 'phaseout', 'rate',
                   'minimum', 'maximum', 'itemized_allowed',
                   'already_included_in_starting_point', 'note', 'age65_or_blind_by_status'}
        if not set(raw) <= allowed:
            raise StateRuleError(label + ' has unsupported fields')
        amounts = _status_map(raw.get('amounts'), label + '.amounts',
                              allow_none=model in ('none', 'percent_of_agi'))
        if model in ('fixed', 'fixed_with_phaseout', 'sliding_scale') and amounts is None:
            raise StateRuleError(label + ' requires amounts for model ' + model)
        rate = _decimal(raw.get('rate'), label + '.rate', allow_none=True)
        if model in ('percent_of_agi', 'sliding_scale') and rate is None:
            raise StateRuleError(label + ' requires a rate for model ' + model)
        itemized = raw.get('itemized_allowed', True)
        if type(itemized) is not bool:
            raise StateRuleError(label + '.itemized_allowed must be a boolean')
        included = raw.get('already_included_in_starting_point', False)
        if type(included) is not bool:
            raise StateRuleError(label + '.already_included_in_starting_point must be a boolean')
        if included and model == 'none':
            raise StateRuleError(label + ' records no deduction but claims one is already inside '
                                         'the starting point')
        scalar = _decimal(raw.get('additional_age65_or_blind'),
                          label + '.additional_age65_or_blind', allow_none=True)
        by_status = _status_map(raw.get('age65_or_blind_by_status'),
                                label + '.age65_or_blind_by_status', allow_none=True)
        if scalar is not None and by_status is not None:
            raise StateRuleError(label + ' states the age or blindness addition both as one amount '
                                         'and by filing status; state one')
        return Deduction(model, amounts, scalar,
                         Phaseout.parse(raw.get('phaseout'), label + '.phaseout'), rate,
                         _status_map(raw.get('minimum'), label + '.minimum', allow_none=True),
                         _status_map(raw.get('maximum'), label + '.maximum', allow_none=True),
                         itemized, included, raw.get('note', ''), by_status)


@dataclass(frozen=True)
class Exemptions:
    """Personal, dependent and age/blindness allowances for one jurisdiction.

    `per_return` records whose convention the `personal` amounts follow. States
    overwhelmingly publish the basic allowance as a single figure per filing
    status, already covering both spouses on a joint return; multiplying such a
    figure by a claimed count would double it. Where a state genuinely grants a
    per-person amount, set `per_return` false and the count applies.
    """
    model: str
    personal: MappingProxyType | None = None
    per_return: bool = True
    dependent: Decimal | None = None
    # A state may grant its personal allowance as an amount and still give a
    # per-dependent *credit* against tax. Maine does: $5,300 exemption and a
    # $305 credit. One field cannot hold both, so the credit has its own.
    dependent_credit: Decimal | None = None
    age65_or_blind: MappingProxyType | None = None
    phaseout: Phaseout = field(default_factory=lambda: Phaseout('none'))
    note: str = ''

    @staticmethod
    def parse(raw, label):
        if raw is None:
            raise StateRuleError(label + ' is required; state "model": "none" when there is no exemption')
        if not isinstance(raw, dict) or raw.get('model') not in EXEMPTION_MODELS:
            raise StateRuleError(label + ' needs a supported model: ' + ', '.join(EXEMPTION_MODELS))
        if not set(raw) <= {'model', 'personal', 'per_return', 'dependent',
                            'dependent_credit', 'age65_or_blind', 'phaseout', 'note'}:
            raise StateRuleError(label + ' has unsupported fields')
        model = raw['model']
        personal = _status_map(raw.get('personal'), label + '.personal', allow_none=True)
        dependent = _decimal(raw.get('dependent'), label + '.dependent', allow_none=True)
        # Georgia and New York grant a dependent exemption and no personal one.
        # A record may therefore state the dependent side alone, but a model
        # that grants neither must say `none` rather than look like an oversight.
        if model != 'none' and personal is None and dependent is None:
            raise StateRuleError(label + ' states model ' + model +
                                 ' but neither a personal nor a dependent amount')
        per_return = raw.get('per_return', True)
        if type(per_return) is not bool:
            raise StateRuleError(label + '.per_return must be a boolean')
        dependent_credit = _decimal(raw.get('dependent_credit'), label + '.dependent_credit',
                                    allow_none=True)
        if dependent_credit is not None and model == 'credit':
            raise StateRuleError(label + ' already grants its allowance as a credit; state the '
                                         'per-dependent credit under dependent instead')
        return Exemptions(model, personal, per_return, dependent, dependent_credit,
                          _amount_by_status(raw.get('age65_or_blind'), label + '.age65_or_blind'),
                          Phaseout.parse(raw.get('phaseout'), label + '.phaseout'), raw.get('note', ''))


@dataclass(frozen=True)
class BaseRuleCell:
    """One ST-13 element: the token the engine reads, and how well it is sourced."""
    element: str
    token: str
    tier: int
    basis: str
    audited_cell_status: str
    note: str
    documents: tuple[str, ...]

    @property
    def assumed(self) -> bool:
        return self.tier >= ASSUMED_BASE_RULE_TIER


@dataclass(frozen=True)
class BaseRule:
    """How a resident's state taxable income is built, per topic ST-13.

    The frozen package states this per jurisdiction. The elements are tokens and
    labels, not formulas: `additions` and `subtractions` name a list that lives
    in the package's evidence rows and is not machine-readable, so a token is a
    statement about what the caller must supply, never a computed amount.
    """
    topic: str
    source_package: str
    source_file: str
    tax_year: int | None
    elements: MappingProxyType

    def cell(self, element: str) -> BaseRuleCell | None:
        return self.elements.get(element)

    @property
    def starting_point_token(self) -> str | None:
        cell = self.elements.get('starting_point')
        return cell.token if cell else None

    @property
    def assumed_elements(self) -> tuple[str, ...]:
        return tuple(sorted(name for name, cell in self.elements.items() if cell.assumed))


def _base_rule(code, raw, label):
    if raw is None:
        raise StateRuleError(label + ' is required; every jurisdiction has a topic ST-13 record')
    if not isinstance(raw, dict) or set(raw) != {'topic', 'source_package', 'source_file',
                                                 'tax_year', 'has_assumed_elements', 'elements'}:
        raise StateRuleError(label + ' has unsupported or missing fields')
    year = raw['tax_year']
    if year is not None and (type(year) is not int or year > 2026):
        raise StateRuleError(label + '.tax_year must be a year no later than 2026, or null')
    elements = raw['elements']
    if not isinstance(elements, dict) or not elements or not set(elements) <= set(BASE_RULE_ELEMENTS):
        raise StateRuleError(label + '.elements must name only known ST-13 elements')
    if 'starting_point' not in elements:
        raise StateRuleError(label + ' must state a starting point; absence is not a finding')
    parsed = {}
    for name, cell in elements.items():
        where = f'{label}.elements.{name}'
        if not isinstance(cell, dict) or set(cell) != {'token', 'tier', 'basis',
                                                       'audited_cell_status', 'note', 'documents'}:
            raise StateRuleError(where + ' has unsupported or missing fields')
        if not isinstance(cell['token'], str) or not cell['token'].strip():
            raise StateRuleError(where + '.token must be a nonempty string')
        if type(cell['tier']) is not int or cell['tier'] < 1:
            raise StateRuleError(where + '.tier must be a positive integer')
        documents = cell['documents']
        if not isinstance(documents, list) or any(not isinstance(d, str) or not d for d in documents):
            raise StateRuleError(where + '.documents must be a list of source addresses')
        parsed[name] = BaseRuleCell(name, cell['token'], cell['tier'], cell['basis'],
                                    cell['audited_cell_status'], cell['note'], tuple(documents))
    # The flag is written by the build tool; a stale one would understate the
    # shortfall, so it is checked rather than trusted.
    assumed = any(c.assumed for c in parsed.values())
    if raw['has_assumed_elements'] is not assumed:
        raise StateRuleError(label + '.has_assumed_elements disagrees with the element tiers')
    return BaseRule(raw['topic'], raw['source_package'], raw['source_file'], year,
                    MappingProxyType(parsed))


@dataclass(frozen=True)
class StateRule:
    """One jurisdiction's published resident income-tax parameters for a tax year."""
    state: str
    tax_year: int
    has_individual_income_tax: bool
    structure: str
    starting_point: str | None
    brackets: MappingProxyType
    deduction: Deduction | None
    exemptions: Exemptions | None
    federal_income_tax_deduction: MappingProxyType | None
    provisions: tuple[dict, ...]
    authorities: tuple[str, ...]
    evidence_status: str
    unverified: tuple[str, ...]
    local_income_tax: MappingProxyType
    notes: str
    base_rule: BaseRule

    @property
    def has_local_income_tax(self) -> bool:
        return bool(self.local_income_tax['applies'])

    @property
    def taxes_income(self) -> bool:
        return self.has_individual_income_tax

    @property
    def starting_point_contains_the_federal_deduction(self) -> bool:
        return self.starting_point in STARTING_POINTS_CONTAINING_THE_FEDERAL_DEDUCTION

    @property
    def starting_income_is_federal_agi(self) -> bool:
        return self.starting_point in STARTING_POINTS_FROM_FEDERAL_AGI

    def bands(self, filing_status: str) -> tuple[Band, ...] | None:
        return self.brackets.get(filing_status)


def _provisions(raw, label):
    if raw is None:
        return ()
    if not isinstance(raw, list):
        raise StateRuleError(label + ' must be a list')
    out = []
    for index, item in enumerate(raw):
        if not isinstance(item, dict) or not isinstance(item.get('code'), str) or not item['code'].strip():
            raise StateRuleError(f'{label}[{index}] requires a nonempty code')
        if not isinstance(item.get('description', ''), str):
            raise StateRuleError(f'{label}[{index}].description must be text')
        out.append({'code': item['code'], 'description': item.get('description', ''),
                    'authority': item.get('authority', ''),
                    'represented_in_calculation': bool(item.get('represented_in_calculation', False))})
    return tuple(out)


def _local_tax(raw, label):
    """Whether localities tax income here, stated rather than read out of prose.

    A sentence saying no city imposes an income tax and a sentence saying every
    county does are both prose; only an explicit boolean can be relied on to
    decide whether a result must disclose an uncalculated local liability.
    """
    if not isinstance(raw, dict) or set(raw) != {'applies', 'description'}:
        raise StateRuleError(label + ' must state {"applies": bool, "description": text}')
    if type(raw['applies']) is not bool or not isinstance(raw['description'], str):
        raise StateRuleError(label + '.applies must be a boolean and .description text')
    return MappingProxyType(dict(raw))


def _parse_state(code, raw, law_year):
    if not isinstance(raw, dict):
        raise StateRuleError(code + ' rule must be an object')
    if raw.get('state') != code:
        raise StateRuleError(code + ' rule has a mismatched state code')
    if raw.get('tax_year') != law_year:
        raise StateRuleError(code + ' rule does not state the dataset tax year')
    taxes = raw.get('has_individual_income_tax')
    if type(taxes) is not bool:
        raise StateRuleError(code + '.has_individual_income_tax must be a boolean')
    structure = raw.get('structure')
    if structure not in STRUCTURES:
        raise StateRuleError(code + '.structure must be one of ' + ', '.join(STRUCTURES))
    if taxes == (structure == 'none'):
        raise StateRuleError(code + ' structure and has_individual_income_tax disagree')
    evidence = raw.get('evidence_status')
    if evidence not in EVIDENCE_STATUSES:
        raise StateRuleError(code + '.evidence_status must be one of ' + ', '.join(EVIDENCE_STATUSES))
    authorities = raw.get('authorities') or ()
    if (not isinstance(authorities, list) or not authorities
            or any(not isinstance(a, str) or not a.strip() for a in authorities)):
        raise StateRuleError(code + '.authorities must list at least one nonempty citation')
    unverified = raw.get('unverified') or []
    if not isinstance(unverified, list) or any(not isinstance(u, str) for u in unverified):
        raise StateRuleError(code + '.unverified must be a list of strings')
    starting_point = raw.get('starting_point')
    brackets, deduction, exemptions, fed_deduction = {}, None, None, None
    if taxes:
        if starting_point not in STARTING_POINTS:
            raise StateRuleError(code + '.starting_point must be one of ' + ', '.join(STARTING_POINTS))
        raw_brackets = raw.get('brackets')
        if not isinstance(raw_brackets, dict) or set(raw_brackets) != set(FILING_STATUSES):
            raise StateRuleError(code + '.brackets must give every supported filing status exactly once')
        for status in FILING_STATUSES:
            if raw_brackets[status] is not None:
                brackets[status] = _bands(raw_brackets[status], f'{code}.brackets.{status}')
        # A flat state may still exempt a first band: one positive rate plus an
        # explicit zero-rate band is still a flat tax (Idaho, Mississippi, Ohio).
        if structure == 'flat' and any(len({b.rate for b in v if b.rate != 0}) > 1
                                       for v in brackets.values()):
            raise StateRuleError(code + ' is declared flat but has more than one positive rate')
        deduction = Deduction.parse(raw.get('standard_deduction'), code + '.standard_deduction')
        exemptions = Exemptions.parse(raw.get('exemptions'), code + '.exemptions')
        # An age or blindness allowance belongs to exactly one side. Recorded on
        # both, it is granted twice; recorded on a deduction the state does not
        # grant, it is silently dropped. Make the record say which side it is.
        if deduction.grants_age65_or_blind:
            if deduction.model == 'none':
                raise StateRuleError(code + ' grants no standard deduction but states an age or '
                                            'blindness addition to it; record it under exemptions')
            if exemptions.age65_or_blind is not None:
                raise StateRuleError(code + ' states an age or blindness allowance as both a '
                                            'standard deduction addition and an exemption')
        fed_raw = raw.get('federal_income_tax_deduction')
        if fed_raw is None:
            raise StateRuleError(code + ' must state whether a federal income tax deduction is '
                                        'allowed; absence is not a finding that none is')
        if type(fed_raw.get('allowed')) is not bool:
            raise StateRuleError(code + '.federal_income_tax_deduction.allowed must be a boolean')
        fed_deduction = MappingProxyType({
            'allowed': fed_raw['allowed'],
            'caps': _status_map(fed_raw.get('caps'), code + '.federal_income_tax_deduction.caps', allow_none=True),
            'note': fed_raw.get('note', '')})
    elif starting_point is not None:
        raise StateRuleError(code + ' has no income tax but states a starting point')
    base_rule = _base_rule(code, raw.get('base_rule'), code + '.base_rule')
    if taxes and base_rule.starting_point_token != starting_point:
        raise StateRuleError(code + ' states a starting point its ST-13 base rule does not: '
                             + str(starting_point) + ' against ' + str(base_rule.starting_point_token))
    if deduction is not None and deduction.already_included_in_starting_point and not (
            starting_point in STARTING_POINTS_CONTAINING_THE_FEDERAL_DEDUCTION):
        raise StateRuleError(code + ' claims its deduction is already inside a starting point that '
                                    'does not contain one: ' + str(starting_point))
    return StateRule(code, law_year, taxes, structure, starting_point,
                     MappingProxyType(brackets), deduction, exemptions, fed_deduction,
                     _provisions(raw.get('provisions'), code + '.provisions'),
                     tuple(authorities), evidence, tuple(unverified),
                     _local_tax(raw.get('local_income_tax'), code + '.local_income_tax'),
                     raw.get('notes', ''), base_rule)


@dataclass(frozen=True)
class StateRuleSet:
    dataset_id: str
    law_year: int
    rules: MappingProxyType
    identity: str

    def require(self, state: str) -> StateRule:
        """Return the rule for a jurisdiction, or raise rather than assume no tax."""
        if state not in self.rules:
            raise StateRuleError('No sourced rule record for jurisdiction ' + str(state))
        return self.rules[state]

    @property
    def jurisdictions(self) -> tuple[str, ...]:
        return tuple(sorted(self.rules))


DATA_FILE = Path(__file__).resolve().parent / 'data' / 'state_income_tax_2026.json'
_CACHE: dict[tuple[str, int], StateRuleSet] = {}


def load_state_rules(path=DATA_FILE, *, law_year: int = 2026) -> StateRuleSet:
    """Load and strictly validate the offline sourced state rule dataset."""
    path = Path(path)
    # Key on the file's identity *and* its current state: a rebuilt dataset in
    # the same process must not be served from a stale parse.
    stat = path.stat()
    key = (str(path), law_year, stat.st_mtime_ns, stat.st_size)
    if key in _CACHE:
        return _CACHE[key]

    def unique_object(pairs):
        result = {}
        for name, value in pairs:
            if name in result:
                raise StateRuleError('duplicate JSON key: ' + name)
            result[name] = value
        return result

    payload = path.read_bytes()
    data = json.loads(payload.decode('utf-8'), object_pairs_hook=unique_object)
    if (not isinstance(data, dict) or set(data) != {'format_version', 'dataset_id', 'law_year', 'states'}
            or data['format_version'] != 1 or type(data['law_year']) is not int):
        raise StateRuleError('unsupported state rule dataset format')
    if data['law_year'] != law_year:
        raise StateRuleError('state rule dataset law year does not match the requested year')
    if not isinstance(data['states'], dict) or not data['states']:
        raise StateRuleError('state rule dataset has no jurisdictions')
    rules = {code: _parse_state(code, raw, law_year) for code, raw in data['states'].items()}
    ruleset = StateRuleSet(data['dataset_id'], law_year, MappingProxyType(rules),
                           hashlib.sha256(payload).hexdigest())
    _CACHE[key] = ruleset
    return ruleset

"""Orchestrates one scenario; never compares investments or recommends a strategy."""
from __future__ import annotations
from decimal import Context as DecimalContext, DecimalException, localcontext
from pathlib import Path
from typing import Any
import hashlib
from .core import Component, Context, Issue, serialize
from .policy import Policy
from .policy_catalog import load_policy_bundle, with_latest_fallback, fallback_facts

def source_root() -> Path:
    """The current project is the only source root; never search an old checkout."""
    root = Path(__file__).resolve().parent.parent
    required = ('CI_PI/ci/schema/ci.schema.json', 'CI_PI/ci/schema/CI_SCHEMA.md',
                'Persona/PERSONA_SCHEMA.md', 'TAX_DATA_STANDARD/00_TAX_DATA_GUIDE.md')
    missing = [path for path in required if not (root/path).is_file()]
    if missing:
        raise FileNotFoundError('Current source bundle is incomplete: '+', '.join(missing))
    return root

def _exact_or_refuse(call):
    """Run a calculation in a 40-digit context with the Inexact trap armed: every amount is exact or refused.

    Added 17 Nov 2026 from the stress loop. Before, a value too wide to be exact was rounded silently in parts of the federal
    arithmetic (the default context keeps 28 digits) or leaked a bare decimal.Inexact. Now it is a ValueError.
    """
    from decimal import Context, DecimalException, Inexact, localcontext
    try:
        with localcontext(Context(prec=40)) as arithmetic:
            arithmetic.traps[Inexact] = True
            return call()
    except DecimalException as exc:
        raise ValueError('supplied amounts exceed the exact arithmetic this calculation supports; no rounded result is produced') from exc


class AnnualTaxEngine:
    def __init__(self, *, law_year: int = 2026, fast_path: bool | None = None, policy_cache: bool | None = None) -> None:
        if type(law_year) is not int or law_year != 2026:
            raise ValueError('only 2026 tax law is supported; event year may be historical')
        import os
        if fast_path or (fast_path is None and os.environ.get('ANNUAL_TAX_FAST') == '1'):
            from . import fast_path as _fast_path          # optional, off by default: memoises persona/CI-only work (see annual_tax/fast_path.py)
            _fast_path.enable()
        root = source_root()
        bundle_path = root / 'docs' / 'team2' / f'federal_{law_year}_p2_06.json'
        if not bundle_path.is_file():
            raise ValueError('law_year does not identify an available sourced policy bundle')
        self.policy = Policy(root/'TAX_DATA_STANDARD', cache=policy_cache)      # v3: policy_cache None = on (env ANNUAL_TAX_POLICY_CACHE=0 switches it off), False = the v2 constructor, True = on
        self.policy.target_year = law_year
        current_bundle = load_policy_bundle(bundle_path)
        prior_path = root / 'docs' / 'team2' / 'federal_2025_p2_06.json'
        prior = [load_policy_bundle(prior_path)] if prior_path.is_file() else []
        self.policy.selected_federal_bundle = with_latest_fallback(current_bundle, prior)
        self._fallback_bundle_file_hash = (hashlib.sha256(prior_path.read_bytes()).hexdigest()
                                           if fallback_facts(self.policy.selected_federal_bundle) else None)
        self._federal_bundle_file_hash = hashlib.sha256(bundle_path.read_bytes()).hexdigest()
        if self.policy.selected_federal_bundle.law_year != self.policy.target_year:
            raise ValueError('Selected federal bundle does not match the policy target year')

    def _require_2026(self) -> None:
        if self.policy.target_year != 2026 or self.policy.selected_federal_bundle.law_year != 2026:
            raise ValueError('only 2026 law is supported')

    def _cost_data(self):
        from .cost_catalog import CostCatalog
        if not hasattr(self, '_selected_cost_catalog'):
            self._selected_cost_catalog = CostCatalog(source_root())
        return self._selected_cost_catalog

    def calculate_portfolio_scenario_v1(self, persona, portfolio, annual_facts, cost_facts, *, cost_case='base'):
        """Pair cost scenarios with annual federal facts, reconciling eligible fees once."""
        from copy import deepcopy
        from .portfolio_costs import number, record, flag
        self._require_2026()
        if cost_case not in ('favours', 'base', 'against'):
            raise ValueError('Invalid cost case')
        try:
            self._cost_data()
        except (FileNotFoundError, NotADirectoryError) as exc:
            raise FileNotFoundError('Cost scenarios need ASSET_DATA_V2 inside the project directory: ' + str(exc)) from exc
        initial_federal = self.calculate_annual_federal_v1(annual_facts)
        snapshot = self.calculate(persona, portfolio, cost_facts=cost_facts)
        if snapshot['portfolio_costs'] is None:
            raise ValueError('Scenario requires structurally valid Persona and CI')
        if cost_facts['event_year'] != annual_facts['event_year']:
            raise ValueError('Cost and tax event years must agree')
        if annual_facts['return_scope_id'] != persona['persona_id']:
            raise ValueError('Cost and tax return scopes must agree')
        costs = snapshot['portfolio_costs']['cases'][cost_case]
        adjusted = deepcopy(annual_facts)
        events = {e['event_id']: e for e in adjusted['capital_events'] or []}
        if len(events) != len(adjusted['capital_events'] or []):
            raise ValueError('Duplicate annual capital event ID')
        links, changes = set(), []
        for trade in costs['trades']:
            event_id = trade['capital_event_id']
            account = next(a for a in portfolio['accounts'] if a['account_id'] == trade['account_id'])
            if event_id is None:
                if trade['side'] == 'sell' and account['tax_bucket'] == 'taxable':
                    raise ValueError('Every taxable sale in the combined scenario requires a capital event link')
                continue
            if event_id in links or event_id not in events or trade['side'] != 'sell':
                raise ValueError('Tax linkage requires a unique existing sale event')
            links.add(event_id)
            event = events[event_id]
            if (event['account_id'] != trade['account_id'] or event['owner_id'] != trade['owner']
                    or event['date'] != trade['date'] or account['tax_bucket'] != 'taxable'
                    or trade['owner'] not in ('primary', 'spouse')):
                raise ValueError('Cost sale and taxable event identities or dates disagree')
            convention = trade['tax_cost_convention']
            if convention == 'already_net':
                continue
            if (convention != 'before_fees' or trade['tax_eligible'] is not True
                    or trade['quote_basis'] != 'execution' or trade['eligible_fee_amount'] is None
                    or event['character'] not in ('short_term', 'long_term')):
                raise ValueError('Eligible fees, execution-price convention and gain convention must be established')
            reconciliation = record(cost_facts.get('tax_reconciliation'),
                                    ('wash_after_costs', 'niit_bases_after_costs'))
            if any(flag(v) is not True for v in reconciliation.values()):
                raise ValueError('Wash-sale adjustments and NIIT bases must reflect fees first')
            original = number(event['adjusted_gain'], 'adjusted_gain', signed=True)
            fee = number(trade['eligible_fee_amount'], 'eligible_fee_amount')
            if fee > number(trade['notional'], 'notional'):
                raise ValueError('Eligible fees exceed proceeds in the supported sale scope')
            if original is None:
                raise ValueError('Gain before eligible fees must be established')
            try:
                with localcontext(DecimalContext(prec=40)) as arithmetic:
                    from decimal import Inexact
                    arithmetic.traps[Inexact] = True
                    event['adjusted_gain'] = original - fee
            except DecimalException as exc:
                raise ValueError('Fee-adjusted gain exceeds exact supported arithmetic') from exc
            changes.append({'event_id': event_id, 'gain_before': str(original),
                            'eligible_fee': str(fee), 'gain_after': str(event['adjusted_gain']),
                            'original_source_id': event['source_id'], 'cost_event_id': trade['id'],
                            'authority': 'IRS Publication 550, amount realized; https://www.irs.gov/publications/p550'})
            event['source_id'] = 'computed_cost_adjustment:' + trade['id'] + ':' + cost_case + ':' + str(event['source_id'])
        federal = self.calculate_annual_federal_v1(adjusted) if changes else initial_federal
        return {'schema_version': 'portfolio_scenario_result_v1', 'law_year': 2026,
                'event_year': cost_facts['event_year'], 'cost_case': cost_case,
                'portfolio': snapshot, 'annual_federal': federal, 'fee_adjustments': changes,
                'complete_cost_and_tax_total': None,
                'scope': 'Costs and provisional annual federal diagnostics; full state/local and other tax coverage remains required.'}

    def calculate_annual_federal_v1(self, annual_facts: dict[str, Any]) -> dict[str, Any]:
        """Return a bounded provisional federal diagnostic from annual facts v1."""
        self._require_2026()
        from .annual_federal_v1 import calculate_annual_federal_v1
        return serialize(_exact_or_refuse(lambda: calculate_annual_federal_v1(annual_facts, self.policy)))

    def run_context_v1(self, event_year: int, **options: Any) -> dict[str, Any]:
        """Full TEAM-V1 run context for this engine (policy identity and law year filled in). See docs/team3/CONTRACTS.md."""
        from .event_adapter import context_for_engine
        return context_for_engine(self, event_year, **options)

    def calculate_events_annual_federal_v1(self, opening_state: dict[str, Any], events: list[dict[str, Any]],
                                           run_context: dict[str, Any], household: dict[str, Any]) -> dict[str, Any]:
        """Run explicit events through the lot ledger and the annual federal calculator. See docs/team3/ADAPTER.md."""
        self._require_2026()
        from .event_adapter import run_annual_federal
        return serialize(_exact_or_refuse(lambda: run_annual_federal(opening_state, events, run_context, household, self)))

    def calculate_persona_ci_annual_federal_v1(self, persona: dict[str, Any], portfolio: dict[str, Any], events: list[dict[str, Any]],
                                               run_context: dict[str, Any], attestations: dict[str, Any] | None) -> dict[str, Any]:
        """Persona + CI snapshot + explicit events + caller attestations to a bounded annual federal diagnostic.
        See docs/team3/PERSONA_CI_BRIDGE.md. The snapshot supplies lots; events supply all investment income."""
        self._require_2026()
        from .persona_ci_bridge import run_persona_ci
        return serialize(_exact_or_refuse(lambda: run_persona_ci(persona, portfolio, events, run_context, attestations, self)))

    def calculate_illinois_resident_v1(self, facts: dict[str, Any]) -> dict[str, Any]:
        """Return a scoped Illinois resident diagnostic from established facts."""
        self._require_2026()
        from .state_tax.illinois import calculate_illinois_resident_v1
        return serialize(calculate_illinois_resident_v1(facts, self.policy.selected_federal_bundle))

    def state_rules(self):
        """The sourced 2026 state resident rule dataset backing the state calculator."""
        if not hasattr(self, '_selected_state_rules'):
            from .state_tax.rules import load_state_rules
            self._selected_state_rules = load_state_rules(law_year=self.policy.target_year)
        return self._selected_state_rules

    def calculate_state_resident_v1(self, facts: dict[str, Any]) -> dict[str, Any]:
        """Return a scoped full-year state resident diagnostic from established facts.

        Covers every state and the District of Columbia. The result is a
        residence-state individual income tax only: it excludes part-year and
        nonresident allocation, credits for taxes paid to other states and all
        local income taxes, each of which is reported rather than assumed zero.
        """
        self._require_2026()
        from .state_tax.resident import calculate_state_resident_v1
        return serialize(calculate_state_resident_v1(facts, self.state_rules()))

    def calculate_state_resident_raw_v1(self, facts: dict[str, Any]) -> dict[str, Any]:
        """tax_engine_10x: the same calculation as calculate_state_resident_v1 but the result is NOT converted to strings (Decimal amounts stay Decimal).
        Used only by the adapter's fast path, which reads status, issues and the tax amount; the public method above is unchanged."""
        self._require_2026()
        from .state_tax.resident import calculate_state_resident_v1
        return calculate_state_resident_v1(facts, self.state_rules())


    def state_coverage_v1(self) -> dict[str, Any]:
        """Report, per jurisdiction, what the sourced state dataset establishes."""
        self._require_2026()
        rules = self.state_rules()
        return serialize({'schema_version': 'state_coverage_v1', 'law_year': rules.law_year,
                          'dataset_id': rules.dataset_id, 'ruleset_id': rules.identity,
                          'jurisdictions': {code: {
                              'has_individual_income_tax': rule.has_individual_income_tax,
                              'structure': rule.structure, 'starting_point': rule.starting_point,
                              'base_rule': {
                                  'topic': rule.base_rule.topic,
                                  'source': rule.base_rule.source_package,
                                  'tax_year': rule.base_rule.tax_year,
                                  'assumed_elements': list(rule.base_rule.assumed_elements),
                                  'tokens': {name: cell.token for name, cell
                                             in sorted(rule.base_rule.elements.items())},
                                  'tiers': {name: cell.tier for name, cell
                                            in sorted(rule.base_rule.elements.items())}},
                              'filing_statuses_with_schedule': sorted(rule.brackets),
                              'standard_deduction_model': rule.deduction.model if rule.deduction else None,
                              'standard_deduction_already_in_starting_point':
                                  rule.deduction.already_included_in_starting_point
                                  if rule.deduction else None,
                              'exemption_model': rule.exemptions.model if rule.exemptions else None,
                              'evidence_status': rule.evidence_status,
                              'unverified_parameters': list(rule.unverified),
                              'local_income_tax': dict(rule.local_income_tax),
                              'provisions_requiring_caller_facts': [p['code'] for p in rule.provisions
                                                                    if not p['represented_in_calculation']],
                              'authorities': list(rule.authorities)}
                              for code, rule in sorted(rules.rules.items())}})

    def calculate_annual_return_v1(self, facts: dict[str, Any]) -> dict[str, Any]:
        """Assemble a complete annual federal return from established facts.

        Takes an `annual_federal_facts` record plus up to four optional
        component records -- `self_employment`, `alternative_minimum_tax`,
        `early_distributions`, `sepp_recapture` -- computes each, and places it
        on the correct side of the nonrefundable credits. The alternative
        minimum tax is Schedule 2 Part I and is reduced by credits; the others
        are Part II and are not. One half of the self-employment tax reduces
        adjusted gross income before any of it. See docs/ANNUAL_RETURN.md.
        """
        self._require_2026()
        from .annual_return import calculate_annual_return_v1
        return serialize(calculate_annual_return_v1(facts, self))

    def calculate_self_employment_tax_v1(self, facts: dict[str, Any]) -> dict[str, Any]:
        """Return the self-employment tax and its deductible half together.

        Schedule SE Part I from caller-established net profit. The 2026 rates,
        the net earnings factor and the wage base are all in the supplied
        tables; the filing threshold, the church employee rules and the
        optional methods are not, and are refused rather than assumed.
        Reporting the tax without its deduction overstates the return, so both
        travel in one result. See docs/SELF_EMPLOYMENT.md.
        """
        self._require_2026()
        from .federal_taxes.self_employment import self_employment_tax_v1
        return serialize(self_employment_tax_v1(facts, self.policy))

    def calculate_alternative_minimum_tax_v1(self, facts: dict[str, Any]) -> dict[str, Any]:
        """Return the alternative minimum tax from an established AMTI.

        The 2026 exemption, phase-out threshold and 50% phase-out rate are in the
        supplied tables and reproduce the published complete-phase-out amounts
        exactly. AMTI is not: the tables carry almost no Form 6251 Part I
        adjustment, so the caller supplies AMTI and attests it is complete.
        See docs/AMT.md.
        """
        self._require_2026()
        from .federal_taxes.amt import alternative_minimum_tax_v1
        return serialize(alternative_minimum_tax_v1(facts, self.policy))

    def calculate_early_distribution_additional_tax_v1(self, facts: dict[str, Any]) -> dict[str, Any]:
        """Return the additional tax on early distributions from established bases.

        Consumes the `additional_tax_base` figures the ledger already produces.
        The caller supplies the age fact and, where the taxpayer is under 59 1/2,
        whether a statutory exception applies: the supplied tables state the rate
        and the age test but do not enumerate the other exceptions, so the engine
        cannot determine one. A non-qualified annuity is refused, because
        26 U.S.C. 72(q) is not in the supplied data. See docs/EARLY_DISTRIBUTION.md.
        """
        self._require_2026()
        from .federal_taxes.early_distribution import early_distribution_additional_tax_v1
        return serialize(early_distribution_additional_tax_v1(facts, self.policy))

    def calculate_sepp_recapture_tax_v1(self, facts: dict[str, Any]) -> dict[str, Any]:
        """Return the 26 U.S.C. 72(t)(4) recapture on a modified SEPP series.

        The supplied tables state that modification other than by death or
        disability before the date limitation triggers the recapture
        (`L-B0032-V00020`), and that a one-time switch to the RMD method does
        not (`L-B0032-V00019`). They do not state the length of the period --
        the five-year leg is a declared assumption, overridable by the caller --
        and they do not compute the interest the statute also imposes, so the
        result reports the tax and the interest separately and leaves the
        interest and the combined total null. See docs/SEPP_RECAPTURE.md.
        """
        self._require_2026()
        from .federal_taxes.sepp_recapture import sepp_recapture_tax_v1
        return serialize(sepp_recapture_tax_v1(facts, self.policy))

    def calculate_standard_deduction_v1(self, facts: dict[str, Any]) -> dict[str, Any]:
        """Return a scoped standard-deduction diagnostic from established facts."""
        self._require_2026()
        from .deductions import standard_deduction_v1
        return serialize(standard_deduction_v1(facts, self.policy.selected_federal_bundle))

    def calculate(self, persona: dict[str, Any], portfolio: dict[str, Any],
                  scenario_id: str | None = None, *, cost_facts: dict[str, Any] | None = None) -> dict[str, Any]:
        self._require_2026()
        from . import inputs, realizations, federal, jurisdictions, health, capital_tax, federal_return, fund_expenses
        # Isolate arithmetic from caller Decimal precision/rounding context.
        with localcontext() as arithmetic:
            arithmetic.prec = 40
            ctx = Context(persona, portfolio, self.policy)
            ctx.validation = inputs.validate(persona, portfolio, self.policy)
            if ctx.validation.values.get('structural_valid', False):
                ctx.realizations = realizations.determine(ctx)
                ctx.income = federal.assemble_income(ctx)
                fed = federal.calculate(ctx)
                if portfolio.get('schema_version') in ('0.1.0', '0.1.1', '0.1.2'):
                    bounded = federal_return.calculate_federal_bounded(
                        policy=self.policy,
                        filing_status=federal.FILING.get(persona.get('household', {}).get('filing_status')),
                        adjusted_gross_income=ctx.income.values.get('agi'), preferential_income=None,
                        income_complete=None, income_scope_supported=None,
                        deduction_method=None, deduction_eligible=None, itemized_deduction=None,
                        rate_schedule_applicable=None, niit_applicability='unknown',
                        niit_magi=None, net_investment_income=None, pre_credit_other_tax=None,
                        allowed_nonrefundable_credits=None, post_credit_other_tax=None,
                        components_complete=None)
                    fed.trace.append({'operation': 'bounded_federal_return',
                                      'status': bounded['status'], 'issues': bounded['issues'],
                                      'law_year': bounded['law_year'], 'policy_id': bounded['policy_id'],
                                      'note': 'Snapshot inputs do not establish the annual return facts and applicability required for this calculation.'})
                event_year = portfolio.get('tax_year')
                scope_id = persona.get('persona_id')
                if (type(event_year) is int and 1 <= event_year <= 9999
                        and isinstance(scope_id, str) and scope_id.strip()):
                    supplied = ctx.realizations.values.get('carryovers_supplied') or {}
                    capital = capital_tax.calculate_capital_year(
                        events=None, event_year=event_year, return_scope_id=scope_id,
                        prior_short_loss=supplied.get('capital_loss_carryover_short_term'),
                        prior_long_loss=supplied.get('capital_loss_carryover_long_term'),
                        taxable_income=None,
                        filing_status=federal.FILING.get(persona.get('household', {}).get('filing_status')),
                        policy=self.policy.selected_federal_bundle,
                        coverage_complete=None, wash_adjustments_final=None,
                        pending_wash_sales=None, worksheet_applicability_confirmed=None)
                    ctx.realizations.values['carryovers_generated'] = capital['carryovers']
                    ctx.realizations.trace.append({
                        'operation': 'annual_capital_netting', 'status': capital['status'],
                        'issues': capital['issues'], 'event_year': capital['event_year'],
                        'law_year': capital['law_year'], 'policy_id': capital['policy_id'],
                        'note': 'Current snapshot contract does not establish annual events, wash adjustments, worksheet applicability or signed taxable income.'})
                state = jurisdictions.calculate_state(ctx)
                local = jurisdictions.calculate_local(ctx)
                medical = health.calculate(ctx)
            else:
                issue = Issue('validation_dependency', '/',
                              'Resolve schema and cross-field validation errors before annual calculations.')
                ctx.realizations = Component('needs_input', {'taxable_events': None}, [issue])
                ctx.income = Component('needs_input', {'gross_income': None, 'agi': None}, [issue])
                fed = Component('needs_input', {'federal_total': None}, [issue])
                state = Component('needs_input', {'annual_income_tax': None}, [issue])
                local = Component('needs_input', {'annual_income_tax': None}, [issue])
                medical = Component('needs_input', {'annual_health_total': None}, [issue])
            components = {'validation': ctx.validation, 'realizations': ctx.realizations,
                          'income': ctx.income, 'federal': fed, 'state': state,
                          'local': local, 'health': medical}
            issues = [item for c in components.values() for item in c.issues]
            assumptions = [item for c in components.values() for item in c.assumptions]
            statuses = {c.status for c in components.values()} | {i.status for i in issues}
            finality = ('needs_input' if 'needs_input' in statuses else
                        'unsupported' if 'unsupported' in statuses else
                        'provisional' if 'provisional' in statuses else 'complete')
            # Components deliberately retain their own amounts. Do not sum a partial liability.
            amounts = [fed.values.get('federal_total'), state.values.get('annual_income_tax'),
                       local.values.get('annual_income_tax')]
            aggregate = (sum(amounts) if all(x is not None for x in amounts)
                         and all(c.status in ('complete','provisional') for c in (fed,state,local))
                         and not any(i.status in ('needs_input','unsupported')
                                     for c in (fed,state,local) for i in c.issues) else None)
            snapshot = self.policy.snapshot()
            snapshot['policy_fallback_facts'] = fallback_facts(self.policy.selected_federal_bundle)
            if snapshot['policy_fallback_facts'] and finality == 'complete':
                finality = 'provisional'
            if self._fallback_bundle_file_hash is not None:
                snapshot['files_sha256']['docs/team2/federal_2025_p2_06.json'] = self._fallback_bundle_file_hash
            bundle_hash = self._federal_bundle_file_hash
            snapshot['files_sha256']['docs/team2/federal_2026_p2_06.json'] = bundle_hash
            identity = self.policy.selected_federal_bundle.identity
            snapshot['snapshot_id'] = str(snapshot['target_year']) + '-' + hashlib.sha256(
                (snapshot['snapshot_id'] + ':' + identity + ':' + bundle_hash).encode('ascii')).hexdigest()
            snapshot['selection_convention'] += ' Covered federal facts use the selected sourced bundle; remaining rules use the supplied tables.'
            selected_contract = ctx.validation.values.get('contract_source') or inputs.CI_SOURCE
            snapshot['input_contracts_sha256'] = {
                relative: hashlib.sha256((source_root()/relative).read_bytes()).hexdigest()
                for relative in ('Persona/PERSONA_SCHEMA.md', selected_contract)}
            snapshot['selected_ci_contract']=selected_contract
            companion_sources=['Persona/PARAMETERS.md']
            if selected_contract=='CI_PI/ci/schema/ci.schema.json':
                companion_sources.append('CI_PI/ci/schema/CI_SCHEMA.md')
            for relative in companion_sources:
                snapshot['input_contracts_sha256'][relative]=hashlib.sha256((source_root()/relative).read_bytes()).hexdigest()
            # Metadata safety after validation; these do not become substitute inputs.
            persona_meta = persona if isinstance(persona, dict) else {}
            portfolio_meta = portfolio if isinstance(portfolio, dict) else {}
            expense_diagnostic = (fund_expenses.snapshot_expense_ratios(portfolio)
                                  if ctx.validation.values.get('structural_valid', False)
                                  and isinstance(portfolio, dict)
                                  and portfolio.get('schema_version') in ('0.1.0', '0.1.1', '0.1.2') else None)
            costs = None
            cost_data_error = None
            if expense_diagnostic is not None:
                from .portfolio_costs import snapshot_costs, calculate_costs
                try:
                    catalog = self._cost_data()
                except (FileNotFoundError, NotADirectoryError) as exc:
                    # The cost data is a separate, git-ignored download. Its absence must not take down the tax result.
                    catalog = None
                    cost_data_error = str(exc)
                if catalog is not None:
                    costs = (snapshot_costs(portfolio, catalog) if cost_facts is None
                             else calculate_costs(portfolio, cost_facts, catalog))
            result = {
                'engine_version': '0.3.0',
                'scenario_id': scenario_id or portfolio_meta.get('ci_id') or persona_meta.get('persona_id'),
                'scenario_tax_year': persona_meta.get('tax_year'),
                'policy_snapshot': snapshot,
                'finality_status': finality,
                'components': components,
                'annual_income_tax_total': aggregate,
                'carryovers': {
                    'supplied': ctx.realizations.values.get('carryovers_supplied'),
                    'input_states': ctx.realizations.values.get('carryover_input_states'),
                    'generated': ctx.realizations.values.get('carryovers_generated'),
                },
                'health_amounts': medical.values,
                'expense_ratio_diagnostic': expense_diagnostic,
                'portfolio_costs': costs,
                'health_included_in_income_tax_total': False,
                'effective_rate': None,
                'effective_rate_definition': 'Complete annual income tax total / annual gross taxable income before adjustments; unavailable when either dependency is unresolved or denominator is zero.',
                'marginal_rate_definition': 'Any component diagnostic rate describes only its stated income character and fixed other inputs; it is not an all-in annual marginal rate.',
                'assumptions': assumptions + ([{'code': 'cost_data_unavailable',
                                                'message': 'ASSET_DATA_V2 could not be read, so no cost scenario was calculated; tax components are unaffected: ' + cost_data_error}]
                                              if cost_data_error else []),
                'cost_data_available': cost_data_error is None,
                'missing_inputs': [i for i in issues if i.status == 'needs_input'],
                'unsupported_rules': [i for i in issues if i.status == 'unsupported'],
                'trace': [{'stage': stage, **entry} for stage,c in components.items() for entry in c.trace],
                'deferred_integrations': {
                    'status': 'deferred',
                    'documentation': 'docs/DEFERRED_INTEGRATIONS.md',
                    'modules': ['unmodeled_or_unestablished_costs','fund_expense_history_and_performance',
                                'unreported_contract_charges','forfeited_annuity_guarantees',
                                'estate_gift_inheritance_transfers'],
                    'deduction_or_basis_effect_assumed': False,
                },
            }
            gross = ctx.income.values.get('gross_income')
            if aggregate is not None and gross is not None and gross > 0:
                result['effective_rate'] = aggregate/gross
            return serialize(result)

def calculate(persona: dict[str, Any], portfolio: dict[str, Any],
              scenario_id: str | None = None, *, cost_facts: dict[str, Any] | None = None) -> dict[str, Any]:
    """Pass Persona 0.12.0 and current supplied nested CI 0.1.0 separately."""
    return AnnualTaxEngine().calculate(persona, portfolio, scenario_id, cost_facts=cost_facts)

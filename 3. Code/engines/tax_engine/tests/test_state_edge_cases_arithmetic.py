"""Arithmetic and boundary edge-case tests for the 2026 state resident engine.

Every expectation here is either derived from the shipped dataset's own bands
and allowances (so the test cannot drift from the sourced parameters) or hand
computed in a comment showing the arithmetic (so the derivation cannot quietly
mirror a mistake in the engine).

Two conventions are relied on throughout:

* The graduated tax on a base B is the *closed form*
  ``sum over fully crossed bands of (upper - lower) * rate`` plus
  ``(B - lower_of_containing_band) * rate_of_containing_band``.
  `_closed_form_tax` below computes it that way - by accumulating completed
  bands and stopping at the containing band - rather than by the engine's
  "clip every band to B" loop, so the two computations are independent.

* Income is not the taxable base. A state's standard deduction, its federal
  income tax deduction and any exemption *amount* sit between them, so a band
  edge expressed in taxable-income terms corresponds to an income of
  ``edge + offset`` where ``offset = state_agi - taxable_income``.
  `_offset` measures that offset from the engine itself at a high income, and
  `_income_for_taxable` checks the resulting call really lands on the edge.

The sweeps pin ``federal_agi`` to a constant where income is varied. Illinois
withdraws its exemption on a *federal* AGI cliff, so holding federal AGI fixed
is what makes the allowance - and therefore the offset - independent of the
income being swept. The cliff itself is tested separately and deliberately.
"""
import unittest
from dataclasses import replace
from decimal import Decimal, Inexact, localcontext
from types import MappingProxyType

from annual_tax.state_tax.resident import calculate_state_resident, senior_rules
from annual_tax.state_tax.rules import FILING_STATUSES, load_state_rules

D = Decimal
ZERO = D(0)
CENT = D('0.01')

RULES = load_state_rules()

# Jurisdictions the dataset records as imposing no broad-based income tax.
NO_TAX = tuple(code for code in RULES.jurisdictions if not RULES.require(code).taxes_income)
TAXING = tuple(code for code in RULES.jurisdictions if RULES.require(code).taxes_income)

_DEFAULTS = {
    'additions': ZERO, 'subtractions': ZERO,
    'deduction_method': 'standard', 'itemized_deduction': ZERO,
    'personal_exemptions': 1, 'dependent_exemptions': 0, 'age65_or_blind_count': 0,
    'federal_income_tax_paid': ZERO, 'allowed_nonrefundable_credits': ZERO,
    'full_year_resident': True, 'eligibility_established': True,
    'adjustments_complete': True, 'credits_complete': True,
}


def run(state, filing_status='single', income=ZERO, **overrides):
    """Call the engine with established facts; `federal_agi` tracks income unless given."""
    kwargs = dict(_DEFAULTS)
    kwargs['federal_agi'] = overrides.pop('federal_agi', income)
    kwargs.update(overrides)
    return calculate_state_resident(state=state, filing_status=filing_status,
                                    starting_income=income, ruleset=RULES, **kwargs)


def _closed_form_tax(bands, base):
    """Closed-form graduated tax: completed bands, then the containing band.

    Deliberately not the engine's formulation (which clips every band to the
    base); this one stops at the band that contains the base.
    """
    assert base >= 0
    completed = ZERO
    for band in bands:
        if band.upper is None or base <= band.upper:
            return completed + (base - band.lower) * band.rate
        completed += (band.upper - band.lower) * band.rate
    raise AssertionError('band list did not end open-ended')


#: Taxing jurisdictions whose records carry no usable standard deduction at
#: all. The standard election refuses for them rather than taxing the whole
#: base as though the state granted nothing, so they are absent from `MAIN`
#: below for `single` and `mfj` alike. Vermont left this list on 15 Nov 2026
#: when `tools/reconcile_current_values.py` filled its five amounts from the
#: frozen package's official 2025 rows; Michigan's and Utah's rows are still
#: unusable as a general allowance -- Michigan publishes only the Tier 2 and
#: Tier 3 deductions a filer qualifies for by birth year, and Utah's figure is
#: the federal amount as an input to its taxpayer-credit worksheet, not a
#: deduction from income.
NO_2026_STANDARD_DEDUCTION = ('MI', 'UT')


def ruleset_without_dependent_amounts(code):
    """The loaded dataset with one record's dependent amount and credit removed.

    Lets the engine's refusal path for an unsourced dependent amount be
    exercised even though no shipped record is now missing one, without
    weakening the assertion that none is missing.
    """
    rule = RULES.require(code)
    stripped = replace(rule, exemptions=replace(rule.exemptions, dependent=None,
                                                dependent_credit=None))
    return replace(RULES, rules=MappingProxyType({**RULES.rules, code: stripped}))


# --- which (state, filing status) pairs the dataset actually supports -------
# A pair is supported when the engine returns a computed amount rather than
# refusing for a missing schedule, deduction or exemption parameter.
PROBE_INCOME = D('5000000')
SUPPORTED = []
UNSUPPORTED = []
for _code in RULES.jurisdictions:
    for _status in FILING_STATUSES:
        _probe = run(_code, _status, PROBE_INCOME, federal_agi=ZERO)
        (UNSUPPORTED if _probe['status'] == 'unsupported' else SUPPORTED).append((_code, _status))
SUPPORTED = tuple(p for p in SUPPORTED if p[0] in TAXING)
UNSUPPORTED = tuple(UNSUPPORTED)
MAIN = tuple(p for p in SUPPORTED if p[1] in ('single', 'mfj'))


def _offset(state, filing_status, **overrides):
    """income - taxable_income at a high income: deduction + exemption amount."""
    result = run(state, filing_status, PROBE_INCOME, federal_agi=ZERO, **overrides)
    assert result['taxable_income'] is not None, (state, filing_status)
    return result['state_agi'] - result['taxable_income']


OFFSETS = {pair: _offset(*pair) for pair in SUPPORTED}


def _income_for_taxable(pair, taxable):
    return taxable + OFFSETS[pair]


class ClosedFormHelperTest(unittest.TestCase):
    """The independent expectation helper must itself be right."""

    def test_closed_form_matches_a_hand_worked_schedule(self):
        # CA single taxable 69,100:
        #   11,456 * 0.01            =   114.56
        #   (27,157-11,456) * 0.02   =   314.02
        #   (42,861-27,157) * 0.04   =   628.16
        #   (59,498-42,861) * 0.06   =   998.22
        #   (69,100-59,498) * 0.08   =   768.16
        #                             = 2,823.12
        bands = RULES.require('CA').bands('single')
        self.assertEqual(_closed_form_tax(bands, D('69100')), D('2823.12'))

    def test_closed_form_is_zero_at_zero_for_every_schedule(self):
        for state, status in MAIN:
            with self.subTest(state=state, status=status):
                self.assertEqual(_closed_form_tax(RULES.require(state).bands(status), ZERO), ZERO)


class HandComputedVectorsTest(unittest.TestCase):
    """Vectors whose expected amount was worked out by hand, arithmetic shown."""

    def _check(self, state, status, income, taxable, tax, **overrides):
        result = run(state, status, D(income), **overrides)
        self.assertEqual(result['status'], 'provisional')
        self.assertEqual(result['taxable_income'], D(taxable))
        self.assertEqual(result['income_tax_before_credits'], D(tax))

    def test_vector_ca_single_75000(self):
        # CA single. Standard deduction 5,900; CA grants no exemption amount.
        # taxable = 75,000 - 5,900 = 69,100.
        # 114.56 + 314.02 + 628.16 + 998.22 + (69,100-59,498)*0.08=768.16 = 2,823.12
        self._check('CA', 'single', '75000', '69100', '2823.12')

    def test_vector_ca_mfj_200000(self):
        # CA mfj. Standard deduction 11,800 -> taxable 188,200.
        #   22,912*0.01                  =   229.12
        #   (54,314-22,912)*0.02         =   628.04
        #   (85,722-54,314)*0.04         = 1,256.32
        #   (118,996-85,722)*0.06        = 1,996.44
        #   (150,394-118,996)*0.08       = 2,511.84
        #   (188,200-150,394)*0.093      = 3,515.958
        #                                = 10,137.718
        self._check('CA', 'mfj', '200000', '188200', '10137.718')

    def test_vector_pa_one_cent(self):
        # PA: flat 0.0307, no standard deduction, no exemption.
        # 0.01 * 0.0307 = 0.000307 - an unrounded sub-cent amount, by design.
        self._check('PA', 'single', '0.01', '0.01', '0.000307', personal_exemptions=0)

    def test_vector_oh_zero_band_top_and_one_cent_over(self):
        # OH single: no standard deduction, personal exemption 2,400.
        # First band is 0 to 26,050 at rate 0 (stated explicitly).
        # Income 28,450 -> taxable 26,050 -> tax 0.
        # Income 28,450.01 -> taxable 26,050.01 -> 0.01 * 0.0275 = 0.000275.
        self._check('OH', 'single', '28450', '26050', '0')
        self._check('OH', 'single', '28450.01', '26050.01', '0.000275')

    def test_vector_ms_zero_band_edge(self):
        # MS single: standard deduction 2,300 + exemption 6,000 = offset 8,300.
        # Zero band runs to 10,000, so income 18,300 -> taxable 10,000 -> 0.
        # One cent more: 0.01 * 0.04 = 0.0004.
        self._check('MS', 'single', '18300', '10000', '0')
        self._check('MS', 'single', '18300.01', '10000.01', '0.0004')

    def test_vector_id_zero_band_edge(self):
        # ID single: standard deduction 16,100, no exemption amount.
        # Zero band to 4,811 -> income 20,911 -> taxable 4,811 -> 0.
        # One cent more: 0.01 * 0.053 = 0.00053.
        self._check('ID', 'single', '20911', '4811', '0')
        self._check('ID', 'single', '20911.01', '4811.01', '0.00053')

    def test_vector_ks_internal_edge(self):
        # KS single: deduction 3,605 + exemption 9,160 = offset 12,765.
        # Edge at taxable 23,000 -> income 35,765; 23,000 * 0.052 = 1,196.00.
        # One cent more is taxed at the next rate only: +0.01*0.0558 = 0.000558.
        self._check('KS', 'single', '35765', '23000', '1196.00')
        self._check('KS', 'single', '35765.01', '23000.01', '1196.000558')

    def test_vector_nj_internal_edge(self):
        # NJ single: no standard deduction, exemption 1,000 -> offset 1,000.
        # taxable 75,000:
        #   20,000*0.014            =   280.00
        #   (35,000-20,000)*0.0175  =   262.50
        #   (40,000-35,000)*0.035   =   175.00
        #   (75,000-40,000)*0.0553  = 1,935.50
        #                           = 2,653.00
        # One cent more: + 0.01*0.0637 = 0.000637.
        self._check('NJ', 'single', '76000', '75000', '2653.00')
        self._check('NJ', 'single', '76000.01', '75000.01', '2653.000637')

    def test_vector_ma_millionaire_surtax_edge(self):
        # Recomputed from the shipped record rather than carried forward:
        # MA states no standard deduction and a 4,400 single personal
        # exemption, so offset = 0 + 4,400 = 4,400, and the single schedule
        # breaks at taxable 1,107,750 (0.05 below, 0.09 above).
        #   income  = 1,107,750 + 4,400 = 1,112,150
        #   tax     = 1,107,750 * 0.05  =    55,387.50
        #   one cent more: + 0.01 * 0.09 = 0.0009 -> 55,387.5009
        rule = RULES.require('MA')
        self.assertEqual(rule.deduction.model, 'none')
        self.assertEqual(rule.exemptions.personal['single'], D('4400'))
        bands = rule.bands('single')
        self.assertEqual([(b.lower, b.upper, b.rate) for b in bands],
                         [(ZERO, D('1107750'), D('0.05')),
                          (D('1107750'), None, D('0.09'))])
        self._check('MA', 'single', '1112150', '1107750', '55387.50')
        self._check('MA', 'single', '1112150.01', '1107750.01', '55387.5009')

    def test_vector_nd_zero_band_is_large(self):
        # ND single. North Dakota starts from federal taxable income, which
        # already contains the federal deduction, and the 16,100 recorded
        # against the state is that same federal figure (topic ST-13), so it is
        # not subtracted again: the starting figure is the base.
        # Zero band runs to 49,575 (the official 2026 figure, TAX_DATA_FINAL tier 1; the dataset held
        # the 2025 figure 48,475 until 17 Nov 2026) -> 0. One cent more: 0.01*0.0195.
        rule = RULES.require('ND')
        self.assertEqual(rule.starting_point, 'federal_taxable_income')
        self.assertTrue(rule.deduction.already_included_in_starting_point)
        self._check('ND', 'single', '49575', '49575', '0')
        self._check('ND', 'single', '49575.01', '49575.01', '0.000195')

    def test_vector_il_flat_with_exemption(self):
        # IL: flat 0.0495, no standard deduction, exemption 2,925.
        # Income 250,000 (at, not over, the cliff) -> taxable 247,075.
        # 247,075 * 0.0495 = 12,230.2125.
        self._check('IL', 'single', '250000', '247075', '12230.2125')

    def test_vector_ca_open_ended_top_band_at_one_trillion(self):
        # CA single, income 1E+12 -> taxable 999,999,994,100.
        # Completed bands through 768,213:
        #   114.56 + 314.02 + 628.16 + 998.22 + 1,255.92
        #   + 308,912*0.093 = 28,728.816
        #   + 76,818*0.103  =  7,912.254
        #   + 307,286*0.113 = 34,723.318   -> 74,675.268
        # Top band: (999,999,994,100 - 768,213) * 0.123
        #         = 999,999,225,887 * 0.123 = 122,999,904,784.101
        # Total = 122,999,904,784.101 + 74,675.268 = 122,999,979,459.369
        self._check('CA', 'single', '1E+12', '999999994100', '122999979459.369')


class BracketEdgeTest(unittest.TestCase):
    """Every internal band edge of every taxing state, single and mfj."""

    def test_tax_at_each_internal_edge_equals_the_closed_form(self):
        for pair in MAIN:
            state, status = pair
            bands = RULES.require(state).bands(status)
            for band in bands[:-1]:
                edge = band.upper
                income = _income_for_taxable(pair, edge)
                with self.subTest(state=state, status=status, edge=str(edge)):
                    result = run(state, status, income, federal_agi=ZERO)
                    self.assertEqual(result['taxable_income'], edge)
                    self.assertEqual(result['income_tax_before_credits'],
                                     _closed_form_tax(bands, edge))

    def test_one_cent_past_an_edge_is_taxed_at_exactly_the_next_rate(self):
        # The marginal rate immediately above an edge is the next band's rate,
        # so the whole-return difference for one more cent is 0.01 * next rate.
        for pair in MAIN:
            state, status = pair
            bands = RULES.require(state).bands(status)
            for band, following in zip(bands, bands[1:]):
                edge = band.upper
                income = _income_for_taxable(pair, edge)
                with self.subTest(state=state, status=status, edge=str(edge)):
                    at = run(state, status, income, federal_agi=ZERO)
                    over = run(state, status, income + CENT, federal_agi=ZERO)
                    self.assertEqual(over['taxable_income'] - at['taxable_income'], CENT)
                    self.assertEqual(
                        over['income_tax_before_credits'] - at['income_tax_before_credits'],
                        CENT * following.rate)

    def test_one_cent_below_an_edge_is_taxed_at_the_band_below(self):
        for pair in MAIN:
            state, status = pair
            bands = RULES.require(state).bands(status)
            for band in bands[:-1]:
                edge = band.upper
                income = _income_for_taxable(pair, edge)
                if income - CENT < 0:
                    continue
                with self.subTest(state=state, status=status, edge=str(edge)):
                    at = run(state, status, income, federal_agi=ZERO)
                    under = run(state, status, income - CENT, federal_agi=ZERO)
                    self.assertEqual(
                        at['income_tax_before_credits'] - under['income_tax_before_credits'],
                        CENT * band.rate)

    def test_every_lower_bound_equals_the_previous_upper_bound(self):
        # Contiguity is what makes "one cent past the edge" a meaningful claim.
        for state, status in MAIN:
            bands = RULES.require(state).bands(status)
            with self.subTest(state=state, status=status):
                self.assertEqual(bands[0].lower, ZERO)
                self.assertIsNone(bands[-1].upper)
                for left, right in zip(bands, bands[1:]):
                    self.assertEqual(left.upper, right.lower)


class ZeroRateBandTest(unittest.TestCase):
    """States whose first band is an explicit 0% band."""

    def _zero_band_pairs(self):
        for pair in MAIN:
            bands = RULES.require(pair[0]).bands(pair[1])
            if bands[0].rate == 0 and bands[0].upper is not None:
                yield pair, bands

    def test_dataset_states_a_zero_first_band_for_the_expected_states(self):
        # Documents which jurisdictions rely on an explicit zero-rate band.
        states = sorted({pair[0] for pair, _ in self._zero_band_pairs()})
        self.assertEqual(states, ['DE', 'ID', 'MO', 'MS', 'ND', 'OH', 'OK'])

    def test_income_at_the_top_of_a_zero_band_pays_nothing(self):
        for pair, bands in self._zero_band_pairs():
            top = bands[0].upper
            with self.subTest(state=pair[0], status=pair[1], top=str(top)):
                result = run(pair[0], pair[1], _income_for_taxable(pair, top), federal_agi=ZERO)
                self.assertEqual(result['taxable_income'], top)
                self.assertEqual(result['income_tax_before_credits'], ZERO)

    def test_one_cent_above_a_zero_band_pays_exactly_one_cent_times_the_next_rate(self):
        for pair, bands in self._zero_band_pairs():
            top = bands[0].upper
            with self.subTest(state=pair[0], status=pair[1], top=str(top)):
                result = run(pair[0], pair[1], _income_for_taxable(pair, top) + CENT,
                             federal_agi=ZERO)
                self.assertEqual(result['income_tax_before_credits'], CENT * bands[1].rate)

    def test_all_income_inside_a_zero_band_pays_nothing(self):
        for pair, bands in self._zero_band_pairs():
            top = bands[0].upper
            for fraction in ('0', '1', '0.01'):
                taxable = min(top, D(fraction))
                with self.subTest(state=pair[0], status=pair[1], taxable=str(taxable)):
                    result = run(pair[0], pair[1], _income_for_taxable(pair, taxable),
                                 federal_agi=ZERO)
                    self.assertEqual(result['income_tax_before_credits'], ZERO)


class OpenEndedTopBandTest(unittest.TestCase):
    """A very large income must stay finite and exactly equal the closed form."""

    def test_one_trillion_of_income_is_exact_for_every_supported_pair(self):
        income = D('1E+12')
        for pair in MAIN:
            state, status = pair
            bands = RULES.require(state).bands(status)
            with self.subTest(state=state, status=status):
                result = run(state, status, income, federal_agi=ZERO)
                taxable = result['taxable_income']
                self.assertEqual(taxable, income - OFFSETS[pair])
                tax = result['income_tax_before_credits']
                self.assertTrue(tax.is_finite())
                self.assertEqual(tax, _closed_form_tax(bands, taxable))
                # Above the last edge the marginal rate is the top rate.
                more = run(state, status, income + CENT, federal_agi=ZERO)
                self.assertEqual(more['income_tax_before_credits'] - tax, CENT * bands[-1].rate)

    def test_very_large_income_is_still_exact_at_1e24(self):
        income = D('1E+24')
        for state, status in MAIN:
            bands = RULES.require(state).bands(status)
            with self.subTest(state=state, status=status):
                result = run(state, status, income, federal_agi=ZERO)
                self.assertEqual(result['income_tax_before_credits'],
                                 _closed_form_tax(bands, result['taxable_income']))


class ExactnessTest(unittest.TestCase):
    """The engine arms the Inexact trap; nothing it returns may be rounded."""

    AWKWARD = ('0', '0.01', '0.05', '75000.005', '99999999.99', '123456.789',
               '1234567.891011', '0.009999', '8675309.1234567')

    def test_awkward_decimal_incomes_compute_exactly(self):
        for state, status in MAIN:
            bands = RULES.require(state).bands(status)
            for raw in self.AWKWARD:
                with self.subTest(state=state, status=status, income=raw):
                    result = run(state, status, D(raw), federal_agi=ZERO)
                    self.assertEqual(result['status'], 'provisional')
                    self.assertEqual(result['income_tax_before_credits'],
                                     _closed_form_tax(bands, result['taxable_income']))

    def test_a_result_recomputed_under_the_default_context_is_unchanged(self):
        # If any intermediate had been rounded to the engine's 40 digits the
        # exact rational recomputation below would differ.
        with localcontext() as ctx:
            ctx.prec = 200
            for state, status in MAIN:
                bands = RULES.require(state).bands(status)
                with self.subTest(state=state, status=status):
                    result = run(state, status, D('75000.005'), federal_agi=ZERO)
                    self.assertEqual(result['income_tax_before_credits'],
                                     _closed_form_tax(bands, result['taxable_income']))

    def test_fractional_cents_survive_additions_and_subtractions(self):
        # 10,000.004 + 0.003 - 0.001 = 10,000.006 exactly, no rounding.
        result = run('PA', 'single', D('10000.004'), additions=D('0.003'),
                     subtractions=D('0.001'), personal_exemptions=0)
        self.assertEqual(result['state_agi'], D('10000.006'))
        # 10,000.006 * 0.0307 = 307.0001842
        self.assertEqual(result['income_tax_before_credits'], D('307.0001842'))

    def test_engine_refuses_rather_than_rounds_beyond_its_forty_digit_context(self):
        # The deliberate ceiling: the Inexact trap is armed under a 40-digit
        # context, so an income needing more significant digits than that is
        # refused rather than silently returned as a rounded amount. The refusal
        # surfaces as this module's own ValueError, not as a bare decimal
        # exception leaking out of the public API.
        huge = D('9' * 38 + '.99')
        with self.assertRaises(ValueError) as caught:
            run('CA', 'single', huge, federal_agi=ZERO)
        self.assertIn('exact arithmetic', str(caught.exception))
        self.assertNotIsInstance(caught.exception, ArithmeticError)


class MonotonicityAndContinuityTest(unittest.TestCase):
    """Tax must be non-decreasing in income and Lipschitz in the top rate."""

    def _samples(self, pair):
        bands = RULES.require(pair[0]).bands(pair[1])
        offset = OFFSETS[pair]
        points = {ZERO, CENT, D('1'), offset, offset + CENT, D('1E+9')}
        for band in bands:
            for boundary in (band.lower, band.upper):
                if boundary is None:
                    continue
                for delta in (D('-1'), -CENT, ZERO, CENT, D('1')):
                    points.add(boundary + offset + delta)
        return sorted(p for p in points if p >= 0)

    def test_tax_is_non_decreasing_in_income(self):
        for pair in MAIN:
            points = self._samples(pair)
            previous = None
            for income in points:
                result = run(pair[0], pair[1], income, federal_agi=ZERO)
                tax = result['income_tax_before_credits']
                if previous is not None:
                    with self.subTest(state=pair[0], status=pair[1], income=str(income)):
                        self.assertGreaterEqual(tax, previous)
                previous = tax

    def test_tax_never_jumps_by_more_than_the_income_step_times_the_top_rate(self):
        # Continuity: no cliff in the schedule itself. One extra cent can never
        # cost more than one cent at the highest rate in the schedule.
        for pair in MAIN:
            top_rate = max(band.rate for band in RULES.require(pair[0]).bands(pair[1]))
            points = self._samples(pair)
            previous_income = previous_tax = None
            for income in points:
                tax = run(pair[0], pair[1], income,
                          federal_agi=ZERO)['income_tax_before_credits']
                if previous_tax is not None:
                    with self.subTest(state=pair[0], status=pair[1], income=str(income)):
                        self.assertLessEqual(tax - previous_tax,
                                             (income - previous_income) * top_rate)
                previous_income, previous_tax = income, tax

    def test_taxable_income_is_non_decreasing_in_income(self):
        for pair in MAIN:
            previous = None
            for income in self._samples(pair):
                taxable = run(pair[0], pair[1], income, federal_agi=ZERO)['taxable_income']
                if previous is not None:
                    with self.subTest(state=pair[0], status=pair[1], income=str(income)):
                        self.assertGreaterEqual(taxable, previous)
                previous = taxable


class FloorsTest(unittest.TestCase):
    """Nothing may go negative: base, tax, or tax after credits."""

    def test_zero_income_produces_zero_everywhere(self):
        for state, status in MAIN:
            with self.subTest(state=state, status=status):
                result = run(state, status, ZERO, federal_agi=ZERO)
                self.assertEqual(result['state_agi'], ZERO)
                self.assertEqual(result['taxable_income'], ZERO)
                self.assertEqual(result['income_tax_before_credits'], ZERO)
                self.assertEqual(result['income_tax_after_credits'], ZERO)

    def test_one_cent_of_income_is_never_negative_and_never_exceeds_a_cent(self):
        for state, status in MAIN:
            with self.subTest(state=state, status=status):
                result = run(state, status, CENT, federal_agi=ZERO)
                self.assertGreaterEqual(result['income_tax_before_credits'], ZERO)
                self.assertLessEqual(result['income_tax_before_credits'], CENT)

    def test_subtractions_exceeding_income_floor_state_agi_at_zero(self):
        # max(0, 100 + 0 - 500) = 0, not -400.
        for state, status in MAIN:
            with self.subTest(state=state, status=status):
                result = run(state, status, D('100'), subtractions=D('500'), federal_agi=ZERO)
                self.assertEqual(result['state_agi'], ZERO)
                self.assertEqual(result['taxable_income'], ZERO)
                self.assertEqual(result['income_tax_after_credits'], ZERO)

    def test_itemized_deduction_exceeding_income_floors_the_base_at_zero(self):
        for state, status in MAIN:
            if not RULES.require(state).deduction.itemized_allowed:
                continue
            with self.subTest(state=state, status=status):
                result = run(state, status, D('1000'), deduction_method='itemized',
                             itemized_deduction=D('999999'), federal_agi=ZERO)
                self.assertEqual(result['taxable_income'], ZERO)
                self.assertEqual(result['income_tax_before_credits'], ZERO)

    def test_standard_deduction_exceeding_income_floors_the_base_at_zero(self):
        for state, status in MAIN:
            offset = OFFSETS[(state, status)]
            if offset <= 0:
                continue
            with self.subTest(state=state, status=status):
                result = run(state, status, offset - CENT, federal_agi=ZERO)
                self.assertEqual(result['taxable_income'], ZERO)
                self.assertEqual(result['income_tax_before_credits'], ZERO)
                # And exactly at the offset the base is exactly zero too.
                self.assertEqual(run(state, status, offset,
                                     federal_agi=ZERO)['taxable_income'], ZERO)

    def test_exemption_alone_exceeding_income_floors_the_base_at_zero(self):
        # CT grants a 15,000 single exemption and no standard deduction, so the
        # exemption alone must be able to drive the base to zero.
        result = run('CT', 'single', D('1000'), federal_agi=ZERO)
        self.assertEqual(result['deduction_allowed'], ZERO)
        self.assertEqual(result['exemption_allowance'], D('15000'))
        self.assertEqual(result['taxable_income'], ZERO)
        self.assertEqual(result['income_tax_after_credits'], ZERO)


class CreditsTest(unittest.TestCase):
    """Nonrefundable means nonrefundable: the floor is zero, never a refund."""

    def test_credit_equal_to_the_tax_gives_exactly_zero(self):
        for state, status in MAIN:
            before = run(state, status, D('120000'), federal_agi=ZERO)
            credits = before['income_tax_before_credits'] - before['exemption_credits']
            if credits <= 0:
                continue
            with self.subTest(state=state, status=status):
                result = run(state, status, D('120000'), federal_agi=ZERO,
                             allowed_nonrefundable_credits=credits)
                self.assertEqual(result['income_tax_after_credits'], ZERO)

    def test_credit_larger_than_the_tax_floors_at_zero_and_never_refunds(self):
        for state, status in MAIN:
            with self.subTest(state=state, status=status):
                result = run(state, status, D('120000'), federal_agi=ZERO,
                             allowed_nonrefundable_credits=D('1E+9'))
                self.assertEqual(result['income_tax_after_credits'], ZERO)
                self.assertGreaterEqual(result['income_tax_after_credits'], ZERO)

    def test_after_credits_identity_holds_across_the_dataset(self):
        # after = max(0, before - exemption credits - allowed credits)
        for state, status in MAIN:
            with self.subTest(state=state, status=status):
                result = run(state, status, D('60000'), federal_agi=ZERO,
                             allowed_nonrefundable_credits=D('250'))
                expected = max(ZERO, result['income_tax_before_credits']
                               - result['exemption_credits'] - D('250'))
                self.assertEqual(result['income_tax_after_credits'], expected)

    def test_credit_model_states_report_a_credit_not_an_allowance(self):
        # AR, AZ, CA, DE, IA, NE and OR express the exemption as a credit, so
        # it must not shrink the taxable base; it reduces the tax instead.
        # Arizona and California grant a dependent credit and no personal one,
        # so claiming the personal exemption there is worth exactly zero - the
        # credit is still a credit, it is simply nil.
        credit_states = sorted(code for code in TAXING
                               if RULES.require(code).exemptions.model == 'credit')
        self.assertEqual(credit_states, ['AR', 'AZ', 'CA', 'DE', 'IA', 'NE', 'OR'])
        without_personal = set()
        for state in credit_states:
            with self.subTest(state=state):
                exemptions = RULES.require(state).exemptions
                if exemptions.personal is None:
                    personal = ZERO
                    without_personal.add(state)
                else:
                    personal = exemptions.personal['single']
                claimed = run(state, 'single', D('75000'), federal_agi=ZERO)
                none = run(state, 'single', D('75000'), federal_agi=ZERO, personal_exemptions=0)
                self.assertEqual(claimed['exemption_allowance'], ZERO)
                self.assertEqual(claimed['exemption_credits'], personal)
                self.assertEqual(claimed['taxable_income'], none['taxable_income'])
                self.assertEqual(none['income_tax_after_credits']
                                 - claimed['income_tax_after_credits'], personal)
                # A credit never touches the base, whatever its size.
                self.assertEqual(claimed['taxable_income'],
                                 claimed['state_agi'] - claimed['deduction_allowed'])
        self.assertEqual(sorted(without_personal), ['AZ', 'CA'])

    def test_arkansas_credit_vector(self):
        # AR single: standard deduction 2,470 -> taxable 72,530; exemption is a
        # 29 credit, so tax after credits = tax before - 29 exactly.
        result = run('AR', 'single', D('75000'), federal_agi=ZERO)
        self.assertEqual(result['taxable_income'], D('72530'))
        self.assertEqual(result['exemption_credits'], D('29'))
        self.assertEqual(result['income_tax_after_credits'],
                         result['income_tax_before_credits'] - D('29'))

    def test_a_credit_cannot_make_a_zero_tax_negative(self):
        result = run('CA', 'single', ZERO, federal_agi=ZERO,
                     allowed_nonrefundable_credits=D('5000'))
        self.assertEqual(result['income_tax_after_credits'], ZERO)


class PhaseoutTest(unittest.TestCase):
    """Illinois is the dataset's only phase-out, and it is a federal-AGI cliff."""

    def test_illinois_is_the_only_jurisdiction_with_a_phaseout(self):
        with_phaseout = sorted(
            code for code in TAXING
            if RULES.require(code).exemptions.phaseout.type != 'none'
            or RULES.require(code).deduction.phaseout.type != 'none')
        self.assertEqual(with_phaseout, ['IL'])
        phaseout = RULES.require('IL').exemptions.phaseout
        self.assertEqual(phaseout.type, 'agi_cliff')
        self.assertEqual(phaseout.basis, 'federal_agi')
        self.assertEqual(phaseout.floor, ZERO)

    def test_cliff_one_cent_below_at_and_one_cent_above(self):
        # 35 ILCS 5/204(g): the allowance survives *at* the limit and dies
        # entirely one cent above it. Single 250,000; mfj 500,000.
        for status, threshold, personal in (('single', D('250000'), D('2925')),
                                            ('mfj', D('500000'), D('5850'))):
            with self.subTest(status=status):
                below = run('IL', status, D('10000'), federal_agi=threshold - CENT)
                at = run('IL', status, D('10000'), federal_agi=threshold)
                above = run('IL', status, D('10000'), federal_agi=threshold + CENT)
                self.assertEqual(below['exemption_allowance'], personal)
                self.assertEqual(at['exemption_allowance'], personal)
                self.assertEqual(above['exemption_allowance'], ZERO)

    def test_cliff_keys_off_federal_agi_not_state_agi(self):
        # Move the two bases independently: only federal AGI may trip the cliff.
        high_state = run('IL', 'single', D('1000000'), federal_agi=D('100000'))
        high_federal = run('IL', 'single', D('100000'), federal_agi=D('1000000'))
        self.assertEqual(high_state['exemption_allowance'], D('2925'))
        self.assertEqual(high_federal['exemption_allowance'], ZERO)
        # The state base is untouched by the cliff; only the allowance moves.
        self.assertEqual(high_federal['state_agi'], D('100000'))
        self.assertEqual(high_federal['taxable_income'], D('100000'))

    def test_cliff_kills_dependent_and_age_allowances_too(self):
        # IL-1040 line 10 is entered as zero in full: basic + dependents + age.
        # Below: 2,925 + 2*2,925 + 1*1,000 = 9,775.
        below = run('IL', 'single', D('10000'), federal_agi=D('250000'),
                    dependent_exemptions=2, age65_or_blind_count=1)
        above = run('IL', 'single', D('10000'), federal_agi=D('250000.01'),
                    dependent_exemptions=2, age65_or_blind_count=1)
        self.assertEqual(below['exemption_allowance'], D('9775'))
        self.assertEqual(above['exemption_allowance'], ZERO)

    def test_cliff_costs_exactly_the_allowance_times_the_flat_rate(self):
        # The discontinuity is real and intended: crossing it costs
        # 2,925 * 0.0495 = 144.7875 of tax on top of the cent of income.
        at = run('IL', 'single', D('250000'))
        over = run('IL', 'single', D('250000.01'))
        self.assertEqual(at['income_tax_before_credits'], D('12230.2125'))
        self.assertEqual(over['income_tax_before_credits'], D('12375.000495'))
        self.assertEqual(over['income_tax_before_credits'] - at['income_tax_before_credits'],
                         D('2925') * D('0.0495') + CENT * D('0.0495'))


class AdditionsAndSubtractionsTest(unittest.TestCase):
    """Base adjustments move the base one for one, in the stated direction."""

    def test_add_then_subtract_the_same_amount_returns_the_original_tax(self):
        for state, status in MAIN:
            with self.subTest(state=state, status=status):
                plain = run(state, status, D('80000'), federal_agi=ZERO)
                both = run(state, status, D('80000'), federal_agi=ZERO,
                           additions=D('12345.67'), subtractions=D('12345.67'))
                self.assertEqual(both['state_agi'], plain['state_agi'])
                self.assertEqual(both['income_tax_after_credits'],
                                 plain['income_tax_after_credits'])

    def test_a_subtraction_never_increases_tax(self):
        for state, status in MAIN:
            with self.subTest(state=state, status=status):
                plain = run(state, status, D('80000'), federal_agi=ZERO)
                reduced = run(state, status, D('80000'), federal_agi=ZERO,
                              subtractions=D('9000'))
                self.assertLessEqual(reduced['income_tax_after_credits'],
                                     plain['income_tax_after_credits'])
                self.assertEqual(reduced['state_agi'], D('71000'))

    def test_an_addition_never_decreases_tax(self):
        for state, status in MAIN:
            with self.subTest(state=state, status=status):
                plain = run(state, status, D('80000'), federal_agi=ZERO)
                raised = run(state, status, D('80000'), federal_agi=ZERO, additions=D('9000'))
                self.assertGreaterEqual(raised['income_tax_after_credits'],
                                        plain['income_tax_after_credits'])
                self.assertEqual(raised['state_agi'], D('89000'))

    def test_an_addition_is_identical_to_the_same_extra_starting_income(self):
        for state, status in MAIN:
            with self.subTest(state=state, status=status):
                via_addition = run(state, status, D('80000'), federal_agi=ZERO,
                                   additions=D('5000.55'))
                via_income = run(state, status, D('85000.55'), federal_agi=ZERO)
                self.assertEqual(via_addition['income_tax_before_credits'],
                                 via_income['income_tax_before_credits'])


class FederalIncomeTaxDeductionTest(unittest.TestCase):
    """No jurisdiction in this dataset allows the federal income tax deduction."""

    def test_no_state_record_allows_a_federal_income_tax_deduction(self):
        # Louisiana's record carries the repeal note (Act 395 of 2021); every
        # other record states the deduction as not allowed or not established.
        # There is therefore no cap boundary in this dataset to exercise.
        allowed = sorted(code for code in TAXING
                         if RULES.require(code).federal_income_tax_deduction['allowed'])
        self.assertEqual(allowed, [])

    def test_federal_tax_paid_is_ignored_and_the_assumption_is_disclosed(self):
        for state, status in MAIN:
            with self.subTest(state=state, status=status):
                without = run(state, status, D('90000'), federal_agi=ZERO)
                with_paid = run(state, status, D('90000'), federal_agi=ZERO,
                                federal_income_tax_paid=D('17500.49'))
                self.assertEqual(with_paid['federal_income_tax_deduction_taken'], ZERO)
                self.assertEqual(with_paid['taxable_income'], without['taxable_income'])
                self.assertIn('federal_income_tax_not_deductible',
                              [a['code'] for a in with_paid['assumptions']])

    def test_zero_federal_tax_paid_raises_no_assumption(self):
        result = run('CA', 'single', D('90000'), federal_agi=ZERO,
                     federal_income_tax_paid=ZERO)
        self.assertNotIn('federal_income_tax_not_deductible',
                         [a['code'] for a in result['assumptions']])


class DeductionMethodTest(unittest.TestCase):
    """Itemized, standard and none are three different elections."""

    def test_itemized_uses_the_supplied_amount_exactly(self):
        for state, status in MAIN:
            if not RULES.require(state).deduction.itemized_allowed:
                continue
            with self.subTest(state=state, status=status):
                result = run(state, status, D('90000'), federal_agi=ZERO,
                             deduction_method='itemized', itemized_deduction=D('23456.78'))
                self.assertEqual(result['deduction_allowed'], D('23456.78'))

    def test_states_refusing_itemized_say_so_and_return_no_amount(self):
        refusing = sorted(code for code in TAXING
                          if not RULES.require(code).deduction.itemized_allowed)
        self.assertEqual(refusing, ['IL', 'IN', 'MA'])
        for state in refusing:
            with self.subTest(state=state):
                result = run(state, 'single', D('90000'), federal_agi=ZERO,
                             deduction_method='itemized', itemized_deduction=D('20000'))
                self.assertEqual(result['status'], 'unsupported')
                self.assertIn('itemized_deductions_not_allowed_by_jurisdiction', result['issues'])
                self.assertIsNone(result['taxable_income'])
                self.assertIsNone(result['income_tax_after_credits'])

    def test_method_none_allows_no_deduction_at_all(self):
        for state, status in MAIN:
            with self.subTest(state=state, status=status):
                result = run(state, status, D('90000'), federal_agi=ZERO,
                             deduction_method='none')
                self.assertEqual(result['deduction_allowed'], ZERO)

    def test_itemized_zero_equals_method_none(self):
        for state, status in MAIN:
            if not RULES.require(state).deduction.itemized_allowed:
                continue
            with self.subTest(state=state, status=status):
                itemized = run(state, status, D('90000'), federal_agi=ZERO,
                               deduction_method='itemized', itemized_deduction=ZERO)
                nothing = run(state, status, D('90000'), federal_agi=ZERO,
                              deduction_method='none')
                self.assertEqual(itemized['income_tax_before_credits'],
                                 nothing['income_tax_before_credits'])

    def test_itemizing_can_rescue_a_status_whose_standard_amount_is_missing(self):
        # Michigan publishes an mfs rate schedule in this dataset (flat 4.25%) but no general mfs
        # standard deduction (its figures depend on birth year), so the standard election is refused
        # while an itemized one - where the caller supplies the amount - computes.
        # (California was the example until 17 Nov 2026, when its 2025 mfs standard deduction
        # of 5,706 was loaded from TAX_DATA_FINAL.)
        # The test's default claims one personal exemption, and Michigan's mfs exemption (5,800, tax
        # year 2025) was loaded from TAX_DATA_FINAL on 17 Nov 2026:
        # taxable = 75,000 - 5,900 - 5,800 = 63,300; tax = 63,300 * 0.0425 = 2,690.25.
        refused = run('MI', 'mfs', D('75000'), federal_agi=ZERO)
        self.assertEqual(refused['status'], 'unsupported')
        self.assertIn('standard_deduction_amount_unavailable', refused['issues'])
        itemized = run('MI', 'mfs', D('75000'), federal_agi=ZERO,
                       deduction_method='itemized', itemized_deduction=D('5900'))
        self.assertEqual(itemized['status'], 'provisional')
        self.assertEqual(itemized['taxable_income'], D('63300'))
        self.assertEqual(itemized['income_tax_before_credits'], D('2690.25'))


class ExemptionCountTest(unittest.TestCase):
    """Counts scale linearly where the parameter exists, and are refused where not."""

    def test_personal_exemptions_are_per_return_everywhere_in_this_dataset(self):
        # No jurisdiction record sets per_return false, so a count above one is
        # always a double claim and is always rejected.
        per_person = sorted(code for code in TAXING
                            if RULES.require(code).exemptions.model != 'none'
                            and not RULES.require(code).exemptions.per_return)
        self.assertEqual(per_person, [])

    def test_claiming_two_personal_exemptions_raises_for_exemption_states(self):
        for state, status in MAIN:
            if RULES.require(state).exemptions.model == 'none':
                continue
            with self.subTest(state=state, status=status):
                with self.assertRaises(ValueError):
                    run(state, status, D('75000'), federal_agi=ZERO, personal_exemptions=2)

    def test_claiming_one_or_zero_personal_exemptions_differs_by_exactly_the_amount(self):
        # Georgia, Minnesota, New Mexico, New York and South Carolina grant a
        # dependent exemption and no personal one. Claiming the personal
        # exemption there is worth exactly nothing - which is not a gap, so
        # nothing is named and nothing is refused.
        without_personal = set()
        for state, status in MAIN:
            exemptions = RULES.require(state).exemptions
            if exemptions.model != 'amount':
                continue
            with self.subTest(state=state, status=status):
                claimed = run(state, status, D('75000'), federal_agi=ZERO)
                unclaimed = run(state, status, D('75000'), federal_agi=ZERO,
                                personal_exemptions=0)
                difference = (claimed['exemption_allowance']
                              - unclaimed['exemption_allowance'])
                if exemptions.personal is None:
                    self.assertEqual(claimed['status'], 'provisional')
                    self.assertEqual(difference, ZERO)
                    self.assertNotIn('personal_exemption_amount_unavailable',
                                     claimed['issues'])
                    self.assertNotIn('exemptions_claimed_but_jurisdiction_has_none',
                                     claimed['issues'])
                    without_personal.add(state)
                    continue
                self.assertEqual(difference, exemptions.personal[status])
        # Vermont joined this list on 15 Nov 2026: filling its standard
        # deduction from the frozen package put it into MAIN, and it grants a
        # dependent exemption with no personal one.
        self.assertEqual(sorted(without_personal), ['GA', 'MN', 'NM', 'NY', 'SC', 'VT'])

    def test_the_per_return_guard_does_not_fire_for_states_with_no_exemption(self):
        # Colorado grants no exemption of any kind, so no count can be a double
        # claim and the guard must stay out of the way; the claim is reported
        # as a gap. (California is no longer the example: its dependent
        # exemption is a credit, so it is an exemption state and the guard does
        # fire there - see the test above this one.)
        state = next(code for code in sorted(TAXING)
                     if RULES.require(code).exemptions.model == 'none')
        self.assertEqual(state, 'CO')
        result = run(state, 'single', D('75000'), federal_agi=ZERO, personal_exemptions=2)
        self.assertEqual(result['status'], 'provisional')
        self.assertEqual(result['exemption_allowance'], ZERO)
        self.assertIn('exemptions_claimed_but_jurisdiction_has_none', result['issues'])

    def test_dependent_exemptions_scale_linearly_where_the_amount_exists(self):
        # A dependent allowance reduces the base; a dependent *credit* reduces
        # the tax. Maine grants its personal exemption as an amount and still
        # credits 305 per dependent, so the two sides are counted separately.
        scaled = set()
        for state, status in MAIN:
            exemptions = RULES.require(state).exemptions
            if exemptions.model == 'none':
                continue
            if exemptions.dependent is None and exemptions.dependent_credit is None:
                continue
            amount = exemptions.dependent or ZERO
            credit = exemptions.dependent_credit or ZERO
            with self.subTest(state=state, status=status):
                base = run(state, status, D('150000'), federal_agi=ZERO)
                for count in (1, 2, 7):
                    many = run(state, status, D('150000'), federal_agi=ZERO,
                               dependent_exemptions=count)
                    if exemptions.model == 'credit':
                        # The whole allowance is a credit; a separate per-dependent
                        # credit on top of it is forbidden by the loader.
                        self.assertIsNone(exemptions.dependent_credit)
                        self.assertEqual(many['exemption_allowance'], ZERO)
                        self.assertEqual(many['exemption_credits'] - base['exemption_credits'],
                                         amount * count)
                    else:
                        self.assertEqual(many['exemption_allowance'] - base['exemption_allowance'],
                                         amount * count)
                        self.assertEqual(many['exemption_credits'] - base['exemption_credits'],
                                         credit * count)
                scaled.add(state)
        self.assertIn('ME', scaled, 'the dependent-credit case was not exercised')

    def test_a_missing_dependent_amount_is_refused_not_guessed(self):
        # No 2026 record states an exemption with neither a dependent amount
        # nor a dependent credit; Maine, which used to appear to have neither,
        # states a 5,300 personal exemption and a separate 305 per-dependent
        # credit. The absence is asserted outright rather than assumed, and the
        # refusal itself is exercised against that record with both removed.
        silent = sorted(code for code in TAXING
                        if RULES.require(code).exemptions.model != 'none'
                        and RULES.require(code).exemptions.dependent is None
                        and RULES.require(code).exemptions.dependent_credit is None)
        self.assertEqual(silent, [])
        maine = RULES.require('ME').exemptions
        self.assertEqual(maine.personal['single'], D('5300'))
        self.assertIsNone(maine.dependent)
        self.assertEqual(maine.dependent_credit, D('305'))

        stripped = ruleset_without_dependent_amounts('ME')
        kwargs = dict(_DEFAULTS)
        kwargs.update(federal_agi=ZERO, dependent_exemptions=1)
        result = calculate_state_resident(state='ME', filing_status='single',
                                          starting_income=D('75000'), ruleset=stripped,
                                          **kwargs)
        self.assertEqual(result['status'], 'unsupported')
        self.assertIn('dependent_exemption_amount_unavailable', result['issues'])
        self.assertIsNone(result['taxable_income'])
        self.assertIsNone(result['income_tax_after_credits'])
        # With the amount present the same claim computes, so the refusal is
        # about the missing parameter and nothing else.
        allowed = run('ME', 'single', D('75000'), federal_agi=ZERO, dependent_exemptions=1)
        self.assertEqual(allowed['status'], 'provisional')
        self.assertEqual(allowed['exemption_credits'], D('305'))

    def test_dependents_claimed_against_a_state_with_no_exemption_are_flagged(self):
        # Colorado grants no exemption of any kind. California is no longer the
        # example: it credits 491 per dependent.
        state = next(code for code in sorted(TAXING)
                     if RULES.require(code).exemptions.model == 'none')
        self.assertEqual(state, 'CO')
        result = run(state, 'single', D('75000'), federal_agi=ZERO, dependent_exemptions=3)
        self.assertEqual(result['exemption_allowance'], ZERO)
        self.assertEqual(result['exemption_credits'], ZERO)
        self.assertIn('exemptions_claimed_but_jurisdiction_has_none', result['issues'])

    def test_age65_or_blind_scales_linearly_where_a_parameter_exists(self):
        # IL, IN and KS are the only records with an age/blindness exemption.
        # KS differs by status (850 single/hoh, 700 married), which is why the
        # amount is a per-status map rather than a scalar.
        for state in ('IL', 'IN', 'KS'):
            extra = RULES.require(state).exemptions.age65_or_blind['single']
            deduction_extra = RULES.require(state).deduction.additional_age65_or_blind or ZERO
            if RULES.require(state).deduction.model == 'none':
                deduction_extra = ZERO  # see test_age65_gap_when_no_standard_deduction_exists
            base = run(state, 'single', D('150000'), federal_agi=ZERO)
            for count in (1, 2, 5):
                with self.subTest(state=state, count=count):
                    aged = run(state, 'single', D('150000'), federal_agi=ZERO,
                               age65_or_blind_count=count)
                    self.assertEqual(aged['exemption_allowance'] - base['exemption_allowance'],
                                     extra * count)
                    self.assertEqual(aged['deduction_allowed'] - base['deduction_allowed'],
                                     deduction_extra * count)
                    self.assertEqual(base['taxable_income'] - aged['taxable_income'],
                                     (extra + deduction_extra) * count)

    def test_age65_or_blind_is_a_named_gap_where_no_parameter_exists(self):
        """A claimed age-65 or blindness count is applied or refused, never dropped.

        A record places the allowance on exactly one side, or on neither. Where
        it grants one - Illinois and Indiana 1,000, Kansas 850 single and head
        of household and 700 married, all on the exemption side - the base
        falls by that amount times the count and no age issue is raised at all.
        Where neither side grants one the claim cannot be represented, so the
        engine refuses: `unsupported`, every amount `None`, and the gap named
        once. Returning a number with the gap merely listed would hand back an
        amount knowably too high by the allowance it could not apply.
        """
        granting, refusing, inside, banded = set(), set(), set(), set()
        for state, status in MAIN:
            rule = RULES.require(state)
            # The engine decides on the record, not on the status: an allowance
            # recorded for other statuses only is a different, lesser gap.
            by_status = rule.deduction.age65_or_blind_by_status
            granted_anywhere = (rule.exemptions.age65_or_blind is not None
                                or rule.deduction.additional_age65_or_blind is not None
                                or by_status is not None)
            with self.subTest(state=state, status=status):
                base = run(state, status, D('150000'), federal_agi=ZERO)
                aged = run(state, status, D('150000'), federal_agi=ZERO, age65_or_blind_count=2)
                if (by_status is not None and by_status.get(status) is None
                        and rule.exemptions.age65_or_blind is None):
                    # Per-status additions (Missouri, Nebraska): a status whose addition is not
                    # published is refused by name, never given a neighbouring status's figure.
                    self.assertEqual(aged['status'], 'unsupported')
                    self.assertIn('age65_or_blind_allowance_unavailable_for_filing_status', aged['issues'])
                    self.assertIsNone(aged['taxable_income'])
                    refusing.add(state)
                    continue
                if state in senior_rules() and not senior_rules()[state]['needs_split']:
                    # 18 Nov 2026 (state_senior_rules_2026, tests/test_senior_state_rules.py): New Mexico's income-banded deduction works from the combined count
                    self.assertEqual(aged['status'], 'provisional')
                    banded.add(state)
                    continue
                if (not granted_anywhere and rule.deduction.already_included_in_starting_point
                        and rule.starting_point_contains_the_federal_deduction):
                    # 18 Nov 2026 (CHANGES_age65): Colorado, Iowa and North Dakota start from federal taxable income,
                    # which already holds the federal additional standard deduction for age or blindness: nothing is added,
                    # nothing is refused, and the assumption is disclosed.
                    self.assertEqual(aged['status'], 'provisional')
                    self.assertEqual(aged['taxable_income'], base['taxable_income'])
                    self.assertIn('age65_or_blind_allowance_inside_the_starting_point',
                                  [a['code'] for a in aged['assumptions']])
                    inside.add(state)
                    continue
                if not granted_anywhere:
                    self.assertEqual(aged['status'], 'unsupported')
                    self.assertIn('age65_or_blind_allowance_unavailable', aged['issues'])
                    for key in ('exemption_allowance', 'taxable_income',
                                'income_tax_before_credits', 'income_tax_after_credits'):
                        self.assertIsNone(aged[key], key + ' survived a refusal')
                    refusing.add(state)
                    continue
                for_status = (rule.exemptions.age65_or_blind.get(status)
                              if rule.exemptions.age65_or_blind is not None else None)
                allowance = ((for_status or ZERO)
                             + (rule.deduction.additional_age65_or_blind or ZERO)
                             + ((by_status.get(status) or ZERO) if by_status is not None else ZERO))
                if rule.exemptions.model == 'credit' and for_status is not None:
                    # California (18 Nov 2026): the age/blindness figure is a CREDIT against the tax, so the base does not move
                    self.assertEqual(aged['taxable_income'], base['taxable_income'])
                    self.assertEqual(aged['exemption_credits'] - base['exemption_credits'], for_status * 2)
                else:
                    self.assertEqual(base['taxable_income'] - aged['taxable_income'],
                                     allowance * 2)
                if rule.exemptions.age65_or_blind is not None and for_status is None:
                    self.assertIn('age65_or_blind_allowance_unavailable_for_filing_status',
                                  aged['issues'])
                else:
                    self.assertFalse([i for i in aged['issues'] if 'age65' in i],
                                     aged['issues'])
                granting.add(state)
        # Nine joined on 17 Nov 2026, from TAX_DATA_FINAL (tools/apply_final_state_data.py; each with its
        # tax year in the result): DC, DE, ID, MO, MS, OK, OR, VA, VT, WI. Nebraska and Minnesota publish
        # no figure for single and joint (Minnesota only for head of household) and are refused by name.
        # 18 Nov 2026 (CHANGES_age65): CA (credit), MD, ME, MN and NJ (1,000, 2025, tier 3; the calculator is called here directly, the pipeline still refuses NJ's own tax base) joined; CO, IA and ND are not refused any more because the
        # federal deduction with its aged/blind addition is inside their starting point (the `inside` set).
        # 18 Nov 2026 (second change, tests/test_stale_year_allowances.py): GA (tax year 2023) and NE (tax year 2018) joined: the latest figure is applied whatever its year, and the year is flagged in the result.
        self.assertEqual(sorted(granting), ['CA', 'DC', 'DE', 'GA', 'ID', 'IL', 'IN', 'KS', 'MD', 'ME', 'MN', 'MO', 'MS',
                                            'NE', 'NJ', 'OK', 'OR', 'VA', 'VT', 'WI'])
        self.assertEqual(sorted(inside), ['CO', 'IA', 'ND'])
        # Every other taxing state with a single/mfj amount refuses the claim.
        self.assertEqual(sorted(banded), ['AL', 'CT', 'LA', 'NC', 'NM', 'NY', 'PA', 'RI'])      # 21 Nov 2026: CT NC NY, and (M-068) PA AL LA RI, have a senior rule that works from the combined count (none_by_law)
        self.assertEqual(sorted(refusing),
                         sorted(set(state for state, _ in MAIN) - granting - inside - banded))
        self.assertEqual(len(refusing), len(TAXING) - len(granting) - len(inside) - len(banded)
                         - len(NO_2026_STANDARD_DEDUCTION))

    def test_age65_claim_is_refused_where_neither_side_grants_one(self):
        # Massachusetts grants $700 for age 65 and $2,200 for blindness. The two
        # differ and a record carries one age-or-blindness figure, so neither is
        # applied and the claim is refused by name rather than dropped. MA states
        # no standard deduction, so the loader also forbids an age addition to it.
        # The refusal is total: no amount at all, rather than a number that is
        # knowably too high by the allowance the record could not represent.
        rule = RULES.require('MA')
        self.assertEqual(rule.deduction.model, 'none')
        self.assertIsNone(rule.deduction.additional_age65_or_blind)
        self.assertIsNone(rule.exemptions.age65_or_blind)
        base = run('MA', 'single', D('150000'), federal_agi=ZERO)
        self.assertEqual(base['status'], 'provisional')
        aged = run('MA', 'single', D('150000'), federal_agi=ZERO, age65_or_blind_count=1)
        self.assertEqual(aged['status'], 'unsupported')
        self.assertIn('age65_or_blind_allowance_unavailable', aged['issues'])
        # Named exactly once, from the one side that decides it.
        self.assertEqual([i for i in aged['issues'] if 'age65' in i],
                         ['age65_or_blind_allowance_unavailable'])
        # A refusal clears every amount, including ones computed before the
        # gap was reached: a half-built figure invites being read as an answer.
        for key in ('state_agi', 'deduction_allowed', 'exemption_allowance',
                    'exemption_credits', 'federal_income_tax_deduction_taken',
                    'taxable_income', 'income_tax_before_credits', 'income_tax_after_credits'):
            self.assertIsNone(aged[key], key + ' survived a refusal')
        # The amounts are not lost: they are recorded as a caller-established provision.
        self.assertTrue(any(p['code'] == 'age_and_blindness_exemptions'
                            for p in aged['caller_established_provisions']))

    def test_kansas_age_amount_is_counted_once_not_on_both_sides(self):
        # K.S.A. 79-32,119(b) allows $850 per qualifying person for a single
        # filer. It is an exemption, so it is recorded on the exemption side
        # only; the loader forbids the same allowance appearing on both sides,
        # which previously removed 1,700 from the base for one claim.
        rule = RULES.require('KS')
        self.assertIsNone(rule.deduction.additional_age65_or_blind)
        self.assertEqual(rule.exemptions.age65_or_blind['single'], D('850'))
        base = run('KS', 'single', D('150000'), federal_agi=ZERO)
        aged = run('KS', 'single', D('150000'), federal_agi=ZERO, age65_or_blind_count=1)
        self.assertEqual(base['taxable_income'] - aged['taxable_income'], D('850'))
        self.assertFalse([i for i in aged['issues'] if 'age65' in i])
        # Married filers get 700 rather than 850 under the same subsection.
        joint_base = run('KS', 'mfj', D('150000'), federal_agi=ZERO)
        joint_aged = run('KS', 'mfj', D('150000'), federal_agi=ZERO, age65_or_blind_count=2)
        self.assertEqual(joint_base['taxable_income'] - joint_aged['taxable_income'], D('1400'))


class FilingStatusRefusalTest(unittest.TestCase):
    """Incomplete status coverage must refuse, never improvise an amount."""

    def test_unsupported_pairs_return_none_amounts_and_a_named_gap(self):
        self.assertTrue(UNSUPPORTED)
        for state, status in UNSUPPORTED:
            with self.subTest(state=state, status=status):
                result = run(state, status, D('75000'), federal_agi=ZERO)
                self.assertEqual(result['status'], 'unsupported')
                self.assertIsNone(result['taxable_income'])
                self.assertIsNone(result['income_tax_before_credits'])
                self.assertIsNone(result['income_tax_after_credits'])
                self.assertTrue([i for i in result['issues'] if i.endswith('_unavailable')
                                 or '_unavailable_' in i], result['issues'])

    def test_single_and_mfj_are_refused_only_where_no_2026_deduction_is_sourced(self):
        # A single and a joint rate schedule are stated for every taxing
        # jurisdiction, so neither status is ever refused for want of rates.
        # Michigan, Utah and Vermont still refuse: their records carry a
        # standard deduction for another year and none for 2026, and taxing
        # the whole base as though the state granted none would overstate the
        # tax by the size of the deduction.
        main_refusals = sorted({state for state, status in UNSUPPORTED
                                if status in ('single', 'mfj')})
        self.assertEqual(main_refusals, list(NO_2026_STANDARD_DEDUCTION))
        for state in main_refusals:
            self.assertIsNotNone(RULES.require(state).bands('single'))
            self.assertIsNotNone(RULES.require(state).bands('mfj'))
            for status in ('single', 'mfj'):
                with self.subTest(state=state, status=status):
                    result = run(state, status, D('75000'), federal_agi=ZERO)
                    self.assertEqual(result['status'], 'unsupported')
                    self.assertIn('standard_deduction_amount_unavailable', result['issues'])
                    self.assertNotIn('rate_schedule_unavailable_for_filing_status',
                                     result['issues'])
                    self.assertIsNone(result['income_tax_after_credits'])
        self.assertEqual(sorted({status for _, status in UNSUPPORTED}),
                         ['hoh', 'mfj', 'mfs', 'qss', 'single'])
        self.assertEqual(len(MAIN), 2 * (len(TAXING) - len(main_refusals)))

    def test_most_taxing_states_refuse_at_least_one_of_mfs_hoh_qss(self):
        refusing = {state for state, status in UNSUPPORTED
                    if status in ('mfs', 'hoh', 'qss')}
        # 25 of 42 on 17 Nov 2026 after TAX_DATA_FINAL's non-joint schedules and allowances were loaded
        # (it was 30 or more before). The claim guarded is still "more than half".
        self.assertGreaterEqual(len(refusing), 22)

    def test_a_refusal_is_not_a_zero(self):
        # The distinction that matters: an unsupported status must not look
        # like a taxpayer who simply owes nothing.
        # Idaho head of household: TAX_DATA_FINAL holds only a 2024 schedule whose top rate (5.695%)
        # is not Idaho's 2026 rate (5.3%), so the loader rejected it and the status is still refused.
        result = run('ID', 'hoh', D('75000'), federal_agi=ZERO)
        self.assertEqual(result['status'], 'unsupported')
        self.assertNotEqual(result['income_tax_after_credits'], ZERO)
        self.assertIsNone(result['income_tax_after_credits'])


class NoIncomeTaxJurisdictionTest(unittest.TestCase):
    """The nine no-income-tax jurisdictions return a zero, not a refusal."""

    def test_the_dataset_records_exactly_nine_no_tax_jurisdictions(self):
        self.assertEqual(sorted(NO_TAX),
                         ['AK', 'FL', 'NH', 'NV', 'SD', 'TN', 'TX', 'WA', 'WY'])

    def test_every_no_tax_jurisdiction_returns_zero_for_every_status(self):
        for state in NO_TAX:
            for status in FILING_STATUSES:
                with self.subTest(state=state, status=status):
                    result = run(state, status, D('1E+9'))
                    self.assertEqual(result['taxable_income'], ZERO)
                    self.assertEqual(result['income_tax_before_credits'], ZERO)
                    self.assertEqual(result['income_tax_after_credits'], ZERO)
                    # No base is computed, because none is defined.
                    self.assertIsNone(result['state_agi'])

    def test_the_status_of_a_no_tax_finding_tracks_its_evidence(self):
        # DOCUMENTS OBSERVED BEHAVIOUR: only the primary-sourced findings are
        # 'complete'; the six resting on a secondary source are 'provisional'
        # and carry the secondary_source_only assumption.
        complete = sorted(s for s in NO_TAX if run(s, 'single', ZERO)['status'] == 'complete')
        self.assertEqual(complete, ['AK', 'SD', 'WA'])
        for state in NO_TAX:
            with self.subTest(state=state):
                result = run(state, 'single', ZERO)
                self.assertIn(result['status'], ('complete', 'provisional'))
                if result['status'] == 'provisional':
                    self.assertIn('secondary_source_only',
                                  [a['code'] for a in result['assumptions']])


class ResultShapeTest(unittest.TestCase):
    """Invariants every computed result must satisfy."""

    def test_amounts_are_decimals_and_non_negative(self):
        for state, status in MAIN:
            with self.subTest(state=state, status=status):
                result = run(state, status, D('123456.78'), federal_agi=ZERO)
                for key in ('state_agi', 'deduction_allowed', 'exemption_allowance',
                            'exemption_credits', 'taxable_income',
                            'income_tax_before_credits', 'income_tax_after_credits',
                            'federal_income_tax_deduction_taken'):
                    self.assertIsInstance(result[key], Decimal)
                    self.assertGreaterEqual(result[key], ZERO)
                    self.assertTrue(result[key].is_finite())

    def test_taxable_income_equals_the_stated_order_of_operations(self):
        # agi - federal deduction - deduction - exemption amount, floored at 0.
        for state, status in MAIN:
            with self.subTest(state=state, status=status):
                result = run(state, status, D('123456.78'), federal_agi=ZERO)
                self.assertEqual(result['taxable_income'],
                                 max(ZERO, result['state_agi']
                                     - result['federal_income_tax_deduction_taken']
                                     - result['deduction_allowed']
                                     - result['exemption_allowance']))

    def test_an_exemption_is_either_an_allowance_or_a_credit_never_both(self):
        """One exemption is relieved once: against the base or against the tax.

        A `credit` record puts the whole allowance against the tax and leaves
        the base alone, so one allowance can never show up in both fields. A
        *separate* per-dependent credit is a different relief and may sit
        alongside an exemption amount - Maine grants a 5,300 personal exemption
        and credits 305 per dependant - so the exclusion is asserted per source
        of relief rather than over the pair of fields.
        """
        for state, status in MAIN:
            with self.subTest(state=state, status=status):
                result = run(state, status, D('123456.78'), federal_agi=ZERO)
                self.assertTrue(result['exemption_allowance'] == ZERO
                                or result['exemption_credits'] == ZERO)
                exemptions = RULES.require(state).exemptions
                if exemptions.model == 'credit':
                    self.assertEqual(result['exemption_allowance'], ZERO)
                    self.assertIsNone(exemptions.dependent_credit,
                                      'a credit record may not also state a dependent credit')
        # Maine is the live case of both fields being positive at once, and the
        # two reliefs are distinct: 5,300 off the base, 305 off the tax.
        maine = run('ME', 'single', D('123456.78'), federal_agi=ZERO, dependent_exemptions=1)
        self.assertEqual(maine['exemption_allowance'], D('5300'))
        self.assertEqual(maine['exemption_credits'], D('305'))

    def test_tax_before_credits_matches_the_schedule_on_the_reported_base(self):
        for state, status in MAIN:
            bands = RULES.require(state).bands(status)
            with self.subTest(state=state, status=status):
                result = run(state, status, D('123456.78'), federal_agi=ZERO)
                self.assertEqual(result['income_tax_before_credits'],
                                 _closed_form_tax(bands, result['taxable_income']))


if __name__ == '__main__':
    unittest.main()

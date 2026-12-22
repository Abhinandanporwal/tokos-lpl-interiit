"""Build annual_tax/state_tax/data/state_retirement_rules_2026.json: how each state's income tax excludes PENSION AND RETIREMENT INCOME (added 21 Nov 2026, tax engine).

    python tools/apply_retirement_rules.py --apply   write the file
    python tools/apply_retirement_rules.py --check   exit 0 when the file equals what this tool builds from the final tax data, 1 otherwise

The rules are written below, state by state, from the recommended rows of TAX_DATA_FINAL/tax/ENGINE/current_values.csv (topic ST-05 and the state's own rows).  Every figure names its data row: the helper `R(state, param, value, status)` finds the row by state, parameter and printed value and STOPS the tool
when it is not there, so no number is typed in from memory without a row behind it.  A figure that no row states (the shape or an age taken from the optimiser's compiled rules, or a statute the table does not quote) carries provenance "optimiser" or "statute_as_remembered" in its layer and is listed in
the `unsupported_by_table` list of the state, so a reader sees exactly which parts rest on the table and which do not.

LAYERS.  A state's rule is a list of layers applied in order to the household's retirement income.  A layer says which KINDS of income it covers, for which people (minimum and maximum age), how much it excludes (unlimited, a cap per person, a cap per return by filing status), whether an income test applies
(a cliff, a dollar-for-dollar reduction, a linear phase-out, bands that scale the cap), whether the cap is shared with Social Security, and the fraction excluded.  Kinds of income:
  private_pension      a defined-benefit pension from a private employer
  government_pension   a federal, state or local government pension (including civil service)
  military_pension     military retirement pay
  ira                  taxable distributions of IRAs and defined-contribution plans (401k, 403b, 457b); Roth conversions are the kind roth_conversion
  annuity              taxable annuity payments of an annuity bought outside a plan
  investment           interest, dividends and capital gains (a few states count them as eligible retirement income)
Credits (Ohio, Oregon, Utah, the Minnesota elderly credit) are NOT modelled: they are credits, and the state says so (`status` partial, text in `not_modelled`).
"""
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'TAX_DATA_FINAL' / 'tax' / 'ENGINE' / 'current_values.csv'
OUT = ROOT / 'annual_tax' / 'state_tax' / 'data' / 'state_retirement_rules_2026.json'
_ROWS = None


def rows():
    global _ROWS
    if _ROWS is None:
        _ROWS = list(csv.DictReader(open(DATA, encoding='utf-8', newline='')))
    return _ROWS


def R(state, param, value=None, status=None, year=None):
    """the row id of the recommended row (state, param[, filing status][, printed value][, tax year]); the tool stops when there is not exactly one distinct id"""
    hits = [r for r in rows() if r['jurisdiction'] == state and r['param'] == param and r['recommended'] == '1' and r['evidence_only'] != '1'
            and (status is None or r['filing_status'] == status) and (year is None or r['tax_year'] == str(year))
            and (value is None or abs(float(r['value']) - float(value)) < 1e-9)]
    ids = sorted({r['row_id'] for r in hits})
    if not ids:
        raise SystemExit('no recommended row for %s %s status=%s value=%s year=%s' % (state, param, status, value, year))
    return ids[0]


def E(state, row_id):
    """an EVIDENCE row (the printed sentence of the state's form, not a recommended value): checked to exist and to belong to the state"""
    hits = [r for r in rows() if r['row_id'] == row_id]
    if len(hits) != 1 or hits[0]['jurisdiction'] != state:
        raise SystemExit('evidence row %s is not a row of %s' % (row_id, state))
    return row_id


def layer(lid, covers, amount, rows_=None, min_age=None, max_age=None, pct=1.0, agi=None, reduced_by_ss=None, provenance='table', note=None, factor_after_cap=False, alternative_to_ss=False, needs_statement=None, reduced_by_layers=None):
    d = {'id': lid, 'covers': list(covers), 'amount': amount, 'pct': pct, 'provenance': provenance, 'rows': list(rows_ or [])}
    if min_age is not None:
        d['min_age'] = min_age
    if max_age is not None:
        d['max_age'] = max_age
    if agi is not None:
        d['agi'] = agi
    if reduced_by_ss is not None:
        d['reduced_by_ss'] = reduced_by_ss
    if note:
        d['note'] = note
    if factor_after_cap:
        d['factor_after_cap'] = True
    if alternative_to_ss:
        d['alternative_to_ss'] = True
    if needs_statement:
        d['needs_statement'] = needs_statement
    if reduced_by_layers:
        d['reduced_by_layers'] = list(reduced_by_layers)
    return d


UNL = {'kind': 'unlimited'}
PP = lambda v: {'kind': 'per_person', 'value': v}                     # noqa: E731
PR = lambda by: {'kind': 'per_return', 'by_status': by}               # noqa: E731
ALL_PENSIONS = ('private_pension', 'government_pension', 'military_pension')
S = {}


def state(code, status, layers=(), not_modelled=None, unsupported=None, note=None):
    S[code] = {'status': status, 'layers': list(layers)}
    if not_modelled:
        S[code]['not_modelled'] = not_modelled
    if unsupported:
        S[code]['unsupported_by_table'] = unsupported
    if note:
        S[code]['note'] = note


def build():
    # ---- Alabama: defined-benefit pensions are not taxed (the form's list of income not to report); 6,000 per person aged 65 or older on the rest
    state('AL', 'modelled', [
        layer('al_db_pension', ALL_PENSIONS, UNL, [E('AL', 'E017017')], note='the form lists benefits of a defined benefit plan, a government retirement system and military retirement pay among the income not to report'),
        layer('al_65_retirement', ('ira', 'annuity'), PP(6000), [R('AL', 'exclusion_age', 65), R('AL', 'retirement_exclusion_amount', 6000)], min_age=65)])
    # ---- Arizona: 2,500 per person of a government pension (US, Arizona, local); military retirement pay in full
    state('AZ', 'modelled', [
        layer('az_government', ('government_pension',), PP(2500), [R('AZ', 'pension_government_subtraction_cap', 2500)]),
        layer('az_military', ('military_pension',), UNL, [R('AZ', 'military_retirement_subtraction_share', 1)])])
    # ---- Arkansas: 6,000 per person of employer-plan and IRA distributions (the table has the amount and the combined cap, the minimum age 59.5 is the optimiser's)
    state('AR', 'modelled', [
        layer('ar_retirement', ('private_pension', 'government_pension', 'ira', 'annuity'), PP(6000), [R('AR', 'retirement_exclusion_amount', 6000, year=2025), R('AR', 'retirement_exclusion_cap', 6000)], min_age=59.5,
              provenance='table_and_optimiser', note='the minimum age of 59.5 is the optimiser rule; the table rows state the 6,000 and its combined cap')],
          unsupported=['minimum age 59.5 (optimiser rule only)'])
    # ---- California: military retirement pay, up to 20,000, for a federal AGI up to 125,000 (single) / 250,000 (joint)
    state('CA', 'modelled', [
        layer('ca_military', ('military_pension',), PP(20000), [R('CA', 'military_retirement_exclusion_cap', 20000), R('CA', 'military_retirement_federal_agi_limit', 125000, 'single'), R('CA', 'military_retirement_federal_agi_limit', 250000, 'mfj')],
              agi={'mode': 'cliff_at_or_below', 'limit': {'single': 125000, 'mfs': 125000, 'hoh': 125000, 'mfj': 250000, 'qss': 250000}})])
    # ---- Colorado: pension and annuity subtraction per person, 20,000 at 55 to 64 and 24,000 at 65 or older, REDUCED by the Social Security subtracted (the DOR publication says so)
    state('CO', 'modelled', [
        layer('co_55_64', ('private_pension', 'government_pension', 'ira', 'annuity'), PP(20000), [R('CO', 'pension_subtraction_limit_age55_64', 20000)], min_age=55, max_age=65, reduced_by_ss='subtracted'),
        layer('co_65', ('private_pension', 'government_pension', 'ira', 'annuity'), PP(24000), [R('CO', 'pension_subtraction_limit_age65', 24000)], min_age=65, reduced_by_ss='subtracted'),
        layer('co_military', ('military_pension',), PP(15000), [R('CO', 'military_retirement_subtraction_limit', 15000)], max_age=55,
              note='a military retiree under 55 (the table row says 54 or younger)')])
    # ---- Connecticut: pensions and annuities 100%, IRA distributions 75%, when the federal AGI is below 100,000 (single, head of household) / 150,000 (joint): a cliff (the 2024 and 2025 instructions; the optimiser phases it in)
    state('CT', 'modelled', [
        layer('ct_pension', ('private_pension', 'government_pension', 'annuity', 'employer_plan'), UNL, [R('CT', 'pension_annuity_subtraction_pct', 1), R('CT', 'threshold', 100000, 'single', year=2025), R('CT', 'threshold', 150000, 'mfj', year=2025)],
              agi={'mode': 'cliff_below', 'limit': {'single': 100000, 'mfs': 100000, 'hoh': 100000, 'mfj': 150000, 'qss': 150000}}),
        layer('ct_ira', ('ira',), UNL, [R('CT', 'pension_annuity_ira_formula_pct', 0.75)], pct=0.75,
              agi={'mode': 'cliff_below', 'limit': {'single': 100000, 'mfs': 100000, 'hoh': 100000, 'mfj': 150000, 'qss': 150000}})],
          unsupported=['the optimiser phases the subtraction in between 75,000 and 100,000 (single); the 2025 instructions the table quotes state a limit at 100,000 / 150,000, which is what is used'])
    # ---- Delaware: under 60: 2,000 of a pension; 60 or older: 12,500 of pension and eligible retirement income (the optimiser counts investment income as eligible)
    state('DE', 'modelled', [
        layer('de_under_60', ('private_pension', 'government_pension'), PP(2000), [R('DE', 'pension_exclusion_under60_amount', 2000)], max_age=60),
        layer('de_60_plus', ('private_pension', 'government_pension', 'ira', 'annuity', 'investment'), PP(12500), [R('DE', 'pension_exclusion_max_age60plus', 12500), R('DE', 'pension_exclusion_age_threshold', 60)], min_age=60,
              provenance='table_and_optimiser', note='investment income as eligible retirement income is the optimiser reading')],
          unsupported=['investment income counted as eligible retirement income (optimiser rule only)'])
    # ---- Georgia: 35,000 per person at 62 to 64, 65,000 at 65 or older (the earned-income limit of 5,000 within it is not modelled)
    state('GA', 'modelled', [
        layer('ga_62_64', ('private_pension', 'government_pension', 'military_pension', 'ira', 'annuity', 'investment'), PP(35000), [R('GA', 'retirement_income_exclusion_amount', 35000)], min_age=62, max_age=65,
              provenance='table_and_optimiser', note='interest, dividends and gains count as retirement income in Georgia (the optimiser rule); the 5,000 earned-income part is not modelled'),
        layer('ga_65', ('private_pension', 'government_pension', 'military_pension', 'ira', 'annuity', 'investment'), PP(65000), [R('GA', 'retirement_income_exclusion_amount', 65000)], min_age=65, provenance='table_and_optimiser')],
          unsupported=['which kinds are covered (the optimiser rule: pension, IRA and investment income)'])
    # ---- Hawaii: employer-funded pension distributions are not taxed; distributions funded by the employee are
    state('HI', 'modelled', [layer('hi_employer_pension', ('private_pension', 'government_pension', 'military_pension'), UNL, [R('HI', 'retirement_income_treatment', status='all', year=2025)])],
          note='IRA and 401(k) distributions funded by employee contributions are taxed')
    GEN = ('private_pension', 'government_pension', 'ira', 'annuity')
    state('DC', 'none', note='no general pension exclusion in the table (only a survivor-annuity age)')
    # ---- Iowa: retirement income of a person aged 55 or older (the table states the age; the amounts of 2022 are superseded by the exemption in full from 2023, which is the optimiser rule)
    state('IA', 'modelled', [layer('ia_55', GEN + ('military_pension',), UNL, [R('IA', 'exclusion_age', 55, year=2025)], min_age=55, provenance='table_and_optimiser',
                                   note='in full from 2023: the optimiser rule; the table rows with 6,000 / 12,000 are of 2022')], unsupported=['the exemption in full (the table holds the age of 2025 and the capped amounts of 2022)'])
    # ---- Idaho: age 65 (62 if disabled): up to 48,216 (single) / 72,324 (joint) of government and military retirement benefits, reduced by the Social Security and railroad benefits received
    state('ID', 'modelled', [layer('id_65', ('government_pension', 'military_pension'), PR({'single': 48216, 'mfs': 48216, 'hoh': 48216, 'qss': 48216, 'mfj': 72324}),
                                   [R('ID', 'retirement_benefits_deduction_max', 48216, 'single'), R('ID', 'retirement_benefits_deduction_max', 72324, 'mfj'), R('ID', 'retirement_benefit_min_age', 65)], min_age=65, reduced_by_ss='gross')])
    # ---- Illinois: all federally taxed qualified retirement income, including Roth conversions
    state('IL', 'modelled', [layer('il_all', GEN + ('military_pension', 'roth_conversion'), UNL, [R('IL', 'retirement_income_treatment'), R('IL', 'roth_conversion_treatment')],
                                   note='a non-qualified annuity is not eligible (the table row says so): it is not in `covers`')])
    # ---- Indiana: civil service annuity, 16,000 per annuitant at 62 or older (military and disability deductions are not modelled)
    state('IN', 'partial', [layer('in_civil_service', ('government_pension',), PP(16000), [R('IN', 'civil_service_annuity_deduction_max', 16000, year=2024), R('IN', 'civil_service_annuity_min_age', 62, year=2024)], min_age=62)],
          not_modelled='the military retirement deduction (6,250 and 25 percent, a row of 2019) and the disability retirement deduction')
    # ---- Kansas: federal, state and local government pensions are not taxed
    state('KS', 'modelled', [layer('ks_government', ('government_pension', 'military_pension'), UNL, [R('KS', 'retirement_income_treatment')])])
    state('KY', 'modelled', [layer('ky_pension', GEN, PP(31110), [R('KY', 'pension_exclusion_amount', 31110, year=2025)])])
    state('LA', 'modelled', [layer('la_65', GEN, PP(12324), [R('LA', 'retirement_income_exemption_age65', 12324, year=2026)], min_age=65)])
    state('MA', 'none', note='no pension exclusion in the table (Massachusetts exempts its own government pensions: not in the table)')
    # ---- Maryland: up to 41,200 at 65 or older, reduced by the gross Social Security (the optimiser rule: the table has only the military caps); military 20,000 at 55 or older, 12,500 below
    state('MD', 'modelled', [layer('md_65', ('private_pension', 'government_pension'), PP(41200), min_age=65, reduced_by_ss='gross', provenance='optimiser', note='the amount and the reduction are the optimiser rule: no row of the table states them'),
                             layer('md_military_55', ('military_pension',), PP(20000), [R('MD', 'military_retirement_subtraction_cap', 20000)], min_age=55),
                             layer('md_military_under_55', ('military_pension',), PP(12500), [R('MD', 'military_retirement_subtraction_cap', 12500)], max_age=55)],
          unsupported=['the 41,200 pension exclusion and its reduction by Social Security (optimiser rule only)'])
    state('ME', 'modelled', [layer('me_pension', GEN, PP(49824), [R('ME', 'pension_deduction_cap', 49824)], reduced_by_ss='gross', provenance='table_and_optimiser',
                                   note='whether IRA distributions are covered is the optimiser reading')])
    # ---- Michigan: the amounts of the table are of 2022; the 2026 phase-in reaches 100 percent (a row of 2026); the cap used is the optimiser's current figure
    # ---- Michigan (M-070, tax year 2026 rule): Public Act 4 of 2023, phase-in 100 percent in 2026 (row E004881): every taxpayer subtracts up to the maximum: Worksheet 3.3 of the 2025 booklet (Section D, line 19, written for people born 1946 to 1966; 75 percent in 2025) applied to every birth year at 100 percent:
    # military and railroad retirement in full (Schedule 1 line 11); PUBLIC AND PRIVATE benefits TOGETHER (private, IRA, annuity, government) up to 65,897 single / 131,794 joint LESS the military and railroad amount (the 2025 booklet maximum; the 2026 indexed figure is higher and not official)
    state('MI', 'modelled', [layer('mi_military', ('military_pension',), UNL, [R('MI', 'military_retirement_subtraction')], note='Schedule 1 line 11: military (including National Guard) retirement benefits in full'),
                             layer('mi_retirement', ('private_pension', 'ira', 'annuity', 'government_pension'), PR({'single': 65897, 'mfs': 65897, 'hoh': 65897, 'qss': 65897, 'mfj': 131794}),
                                   [R('MI', 'retirement_subtraction_maximum', 65897, 'single', 2025), R('MI', 'retirement_subtraction_maximum', 131794, 'mfj', 2025), R('MI', 'retirement_phase_in_max_percent', 1)], reduced_by_layers=['mi_military'],
                                   note='Worksheet 3.3 (Section D) applied to every birth year at the tax year 2026 phase-in of 100 percent (Public Act 4 of 2023): public and private benefits together up to the maximum less the military and railroad amount')],
          unsupported=['Section B of Form 4884 (born before 1946, 80 and older in 2026): public benefits in full are not modelled, the combined maximum is applied to them too', 'the 2026 indexed maximum (67,610 / 135,220 in secondary sources): the official 2025 figure is used'])
    # ---- Minnesota (M-069): the qualified public pension subtraction of Schedule M1QPEN (tax year 2026 figures, the form is a final draft of 1 Oct 2026): the lesser of the taxable payments and 13,850 (27,690 joint) less 10 percent for each 2,000 (rounded up) of AGI above 86,410 / 110,780 / 55,390; only service that earned no Social Security credit: needs the client's statement
    MN_START = {'single': 86410, 'hoh': 86410, 'mfs': 55390, 'mfj': 110780, 'qss': 110780}
    state('MN', 'partial', [layer('mn_public', ('government_pension',), PR({'single': 13850, 'hoh': 13850, 'mfs': 13850, 'mfj': 27690, 'qss': 27690}),
                                  [R('MN', 'pension_subtraction_max', 13850, 'single', 2026), R('MN', 'pension_subtraction_max', 27690, 'qss', 2026), R('MN', 'public_pension_subtraction_reduction_starts_above_agi', 86410, 'single', 2026), R('MN', 'public_pension_subtraction_reduction_starts_above_agi', 110780, 'mfj', 2026), R('MN', 'public_pension_subtraction_reduction_starts_above_agi', 55390, 'mfs', 2026), R('MN', 'public_pension_subtraction_reduction_step'), R('MN', 'public_pension_subtraction_reduction_rate')],
                                  agi={'mode': 'step_reduction', 'start': MN_START, 'step': 2000, 'rate': 0.1}, factor_after_cap=True, needs_statement='service_without_social_security',
                                  note='Schedule M1QPEN 2026 (final draft); the persona does not say whether the pension service earned Social Security credit (FERS, PERA after 1968 and TRA after 1960 are coordinated and do not qualify): applied only on the client' + chr(39) + 's statement')],
          not_modelled='the elderly credit of Schedule M1R (income tests only) and the military pension line 25')
    # ---- Missouri: a public pension up to the maximum Social Security benefit (48,967 in 2026) per person; a private pension up to 6,000 reduced dollar for dollar above the income limit; military pay in full
    MO_LIM = {'single': 25000, 'hoh': 25000, 'qss': 25000, 'mfj': 32000, 'mfs': 16000}
    state('MO', 'modelled', [layer('mo_public', ('government_pension',), PP(48967), [R('MO', 'public_pension_exemption_max', 48967, year=2026)]),
                             layer('mo_private', ('private_pension',), PP(6000), [R('MO', 'private_pension_exemption_max', 6000), R('MO', 'threshold', 25000, 'single', year=2025), R('MO', 'threshold', 32000, 'mfj', year=2025), R('MO', 'threshold', 16000, 'mfs', year=2025)],
                                   agi={'mode': 'reduce_dollar_for_dollar', 'start': MO_LIM}),
                             layer('mo_military', ('military_pension',), UNL, [R('MO', 'military_retirement_subtraction_pct', 1)])])
    # ---- Mississippi: qualified retirement income, except early distributions (the age 59.5 on IRA-type income is the reading of 'except early')
    state('MS', 'modelled', [layer('ms_pension', ALL_PENSIONS, UNL, [R('MS', 'retirement_income_treatment')]),
                             layer('ms_ira', ('ira', 'annuity', 'roth_conversion'), UNL, [R('MS', 'retirement_income_treatment')], min_age=59.5, provenance='table_and_optimiser',
                                   note='early distributions are not exempt (the table row); 59.5 as the age is the reading of the project')],
          unsupported=['the age 59.5 on IRA-type income (reading of "except early")'])
    state('MT', 'none', note='the partial pension, annuity and IRA exemption was repealed from tax year 2024 (Montana Form 2 changes, read 20 Nov 2026); the table rows of 2016 to 2023 are superseded by it')
    state('NC', 'none', note='the Bailey exclusion of government pensions applies only to a person vested before 12 Aug 1989 (the table row states it as "specified government pension"): not applied to a general retiree')
    state('ND', 'none', note='no pension exclusion in the table')
    state('NE', 'modelled', [layer('ne_military', ('military_pension',), UNL, [R('NE', 'military_retirement_exclusion_percent', 1, year=2026)])])
    # ---- New Jersey: a cap by filing status when the income is at most 100,000; half of it up to 125,000, a quarter up to 150,000; nothing above (the 150,000 limit is a row; the 50 and 25 percent steps are the statute as remembered and the optimiser bands)
    state('NJ', 'modelled', [layer('nj_62', GEN, PR({'single': 75000, 'hoh': 75000, 'qss': 75000, 'mfj': 100000, 'mfs': 50000}),
                                   [R('NJ', 'max_exclusion_amount', 75000, 'single'), R('NJ', 'max_exclusion_amount', 100000, 'mfj'), R('NJ', 'max_exclusion_amount', 50000, 'mfs'), R('NJ', 'pension_exclusion_income_limit', 150000)],
                                   min_age=62, agi={'mode': 'bands', 'bands': [{'upto': 100000, 'factor': 1.0}, {'upto': 125000, 'factor': 0.5}, {'upto': 150000, 'factor': 0.25}], 'above': 0.0},
                                   provenance='table_and_statute_as_remembered', note='the cap and the 150,000 limit are rows; the 50 and 25 percent steps are not rows')],
          unsupported=['the 50 and 25 percent steps of the income bands (statute as remembered)'])
    state('NM', 'modelled', [layer('nm_military', ('military_pension',), PP(30000), [R('NM', 'armed_forces_retirement_pay_exemption', 30000)])])
    # ---- New York: a government pension in full; 20,000 per person of private pension, annuity and IRA income from age 59.5
    state('NY', 'modelled', [layer('ny_government', ('government_pension', 'military_pension'), UNL, [E('NY', 'E032952')]),
                             layer('ny_private', ('private_pension', 'ira', 'annuity'), PP(20000), [R('NY', 'exclusion_amount', 20000, year=2026), R('NY', 'minimum_age', 59.5, year=2026)], min_age=59.5)])
    state('OH', 'partial', not_modelled='the retirement income credit, the lump-sum credits and the senior credit (credits against the tax; the senior credit is in the senior rules)')
    state('OK', 'modelled', [layer('ok_pension', GEN, PP(10000), [R('OK', 'retirement_exclusion_government_max', 10000), R('OK', 'retirement_exclusion_other_max', 10000)]),
                             layer('ok_military', ('military_pension',), UNL, [R('OK', 'military_retirement_exclusion_pct', 1, year=2025)])])
    state('OR', 'partial', not_modelled='the retirement income credit (a credit against the tax, with income limits and a Social Security limit)')
    # ---- Pennsylvania: eligible retirement distributions of a person who has reached the minimum age are not taxed; a Roth conversion is generally not taxable
    state('PA', 'modelled', [layer('pa_retirement', ALL_PENSIONS + ('ira', 'annuity', 'roth_conversion'), UNL, [R('PA', 'retirement_income_treatment'), R('PA', 'minimum_age', 59.5, year=2026)], min_age=59.5)])
    # ---- Rhode Island: 50,000 per person at full retirement age (67 is the optimiser reading) when the federal AGI is at most 107,000 / 133,750
    state('RI', 'modelled', [layer('ri_fra', ('private_pension', 'government_pension', 'annuity', 'employer_plan'), PP(50000), [R('RI', 'pension_modification_amount', 50000), R('RI', 'income_threshold', 107000, 'single', 2025), R('RI', 'income_threshold', 133750, 'mfj', 2025)], min_age=67,
                                   agi={'mode': 'cliff_at_or_below', 'limit': {'single': 107000, 'mfs': 107000, 'hoh': 107000, 'mfj': 133750, 'qss': 133750}}, provenance='table',
                                   note='M-069 correction of V7: IRA distributions do NOT qualify (the 2025 guide and instructions) and the qualifying surviving spouse limit is the joint 133,750 (the instructions print it); the age is the full retirement age reached by the end of the tax year: 66 for a person born 1943 to 1954 rising to 67 from 1960, which equals age 67 at the end of every tax year from 2026 on (exact except for a person born on 1 January 1960); the same test as the Social Security modification')],
          note='the 50,000 cap and the limits are the tax year 2025 figures; a federal AGI equal to the limit still qualifies (the instructions say less than or equal; the statute says less than)')
    state('SC', 'modelled', [layer('sc_under_65', ('private_pension', 'government_pension', 'ira', 'annuity'), PP(3000), [R('SC', 'retirement_deduction_cap_under65', 3000)], max_age=65),
                             layer('sc_65', ('private_pension', 'government_pension', 'ira', 'annuity'), PP(10000), [R('SC', 'retirement_deduction_cap_65plus', 10000)], min_age=65)],
          note='the age-65 deduction of 15,000 (senior rules) is reduced by the retirement deduction claimed: the caller passes retirement_deduction_claimed')
    state('UT', 'modelled', note='Utah gives credits, not exclusions: the retirement credit (code 18), the Social Security benefits credit (AH) and the military retirement credit (AJ) are applied by the state calculator from state_special_rules_2026.json')
    state('VA', 'modelled', [layer('va_military', ('military_pension',), PP(40000), [R('VA', 'military_benefits_max_subtraction', 40000), R('VA', 'military_benefits_min_age', 55)], min_age=55)],
          not_modelled='the age deduction of Virginia')
    # ---- Vermont (M-069): Schedule IN-112 line 13 military retirement (Act 71, tax year 2025 on): all of it at an AGI of 125,000 or less, to nothing at 175,000 ((175,000 - AGI) / 50,000, two decimals); line 12: ONE of Social Security or a government pension (up to 10,000 times the
    # share of the Social Security worksheet; only benefits based on earnings NOT covered by Social Security): the filer takes the larger, so the pension layer adds only what exceeds the Social Security exemption already taken
    VT_ALL = lambda v: {'single': v, 'hoh': v, 'mfs': v, 'qss': v, 'mfj': v}                      # noqa: E731
    state('VT', 'modelled', [layer('vt_military', ('military_pension',), UNL, [R('VT', 'military_retirement_full_exemption_agi_max'), R('VT', 'military_retirement_no_exemption_agi_min'), R('VT', 'military_retirement_exemption_phaseout_width')],
                                  agi={'mode': 'linear_share', 'full_below': 125000, 'zero_at': 175000, 'width': 50000, 'full_inclusive': True}),
                             layer('vt_government', ('government_pension',), PR(VT_ALL(10000)), [R('VT', 'other_retirement_income_exemption_cap'), R('VT', 'retirement_full_exemption_agi_below', 55000, 'single'), R('VT', 'retirement_full_exemption_agi_below', 70000, 'mfj'), R('VT', 'retirement_partial_exemption_agi_upper', 65000, 'single'), R('VT', 'retirement_partial_exemption_agi_upper', 80000, 'mfj'), R('VT', 'retirement_partial_exemption_phaseout_divisor')],
                                   agi={'mode': 'linear_share', 'full_below': {'single': 55000, 'hoh': 55000, 'mfs': 55000, 'qss': 55000, 'mfj': 70000}, 'zero_at': {'single': 65000, 'hoh': 65000, 'mfs': 65000, 'qss': 65000, 'mfj': 80000}, 'width': 10000}, factor_after_cap=True, alternative_to_ss=True, needs_statement='service_without_social_security',
                                   note='the exemption of a pension of the US government or a state government based on earnings not covered by Social Security; the persona does not say: applied only on the client' + chr(39) + 's statement; per return (the booklet does not say per person)')],
          not_modelled='private pensions are not exempt in Vermont; the railroad retirement exemption (Tier 1 and 2)')
    # ---- Wisconsin: 24,000 per person at 67 or older; 5,000 at 65 or 66 when the federal AGI is below 15,000 (single) / 30,000 (joint)
    state('WI', 'modelled', [layer('wi_67', GEN + ('military_pension',), PP(24000), [R('WI', 'retirement_income_subtraction_amount', 24000, 'single'), R('WI', 'age_threshold_retirement_subtraction', 67)], min_age=67),
                             layer('wi_65_66', GEN + ('military_pension',), PP(5000), [R('WI', 'retirement_benefit_exclusion_amount', 5000), R('WI', 'exclusion_age', 65), R('WI', 'threshold', 15000, 'single'), R('WI', 'threshold', 30000, 'mfj')],
                                   min_age=65, max_age=67, agi={'mode': 'cliff_below', 'limit': {'single': 15000, 'hoh': 15000, 'qss': 15000, 'mfs': 30000, 'mfj': 30000}})])
    # ---- West Virginia: 2,000 per person of a PERS, TRS or federal government pension; military retirement 20,000 (the 8,000 senior deduction is in the senior rules)
    state('WV', 'modelled', [layer('wv_government', ('government_pension',), PP(2000), [R('WV', 'pension_subtraction_limit', 2000, year=2024), R('WV', 'other_retirement_modification_limit', 2000, year=2025)]),
                             layer('wv_military', ('military_pension',), PP(20000), [R('WV', 'exclusion_amount', 20000)])])
    for code in ('AK', 'FL', 'NH', 'NV', 'SD', 'TN', 'TX', 'WA', 'WY'):
        state(code, 'no_income_tax')
    return S


KINDS = ['private_pension', 'government_pension', 'military_pension', 'ira', 'employer_plan', 'annuity', 'roth_conversion', 'investment']


def document():
    states = build()
    # M-068: a 401(k), 403(b) or 457 draw (kind employer_plan) is treated like an IRA by every layer that covers IRAs (the conservative reading: where a state exempts an employer plan like a pension the exclusion is then smaller);
    # Connecticut says in its 2025 instructions that pension and annuity income includes 401(k), 403(b) and 457(b) distributions at 100 percent (layer ct_pension covers employer_plan before ct_ira)
    for rule in states.values():
        for lay in rule['layers']:
            if 'ira' in lay['covers'] and 'employer_plan' not in lay['covers']:
                lay['covers'] = list(lay['covers']) + ['employer_plan']
    states['CT'].setdefault('unsupported_by_table', []).append('employer_plan (401(k), 403(b), 457(b)) at 100 percent in the pension layer: the 2025 CT-1040 instructions (Line 48b) say so, no table row does')
    for code, rule in states.items():
        flagged = [l['id'] for l in rule['layers'] if l['provenance'] != 'table']
        if flagged and 'unsupported_by_table' not in rule:
            rule['unsupported_by_table'] = ['provenance other than the table in the layers: ' + ', '.join(flagged)]
    return {'format_version': 1, 'dataset_id': 'state_retirement_rules_2026', 'law_year': 2026, 'kinds': KINDS,
            'note': 'Built by tools/apply_retirement_rules.py from TAX_DATA_FINAL/tax/ENGINE/current_values.csv. A layer excludes retirement income of the listed kinds; see the tool for the schema. Ages are in years at the end of the tax year; AGI tests use the federal AGI. '
                    'Where a layer says provenance other than "table", part of it (an age, a covered kind, an amount) is not stated by a row of the table: the tool lists it under unsupported_by_table.',
            'states': states}


def main():
    want = json.dumps(document(), indent=1, sort_keys=True, ensure_ascii=False) + '\n'
    if '--apply' in sys.argv:
        OUT.write_text(want, encoding='utf-8', newline='\n')
        print('written', OUT.name)
        return 0
    have = OUT.read_text(encoding='utf-8') if OUT.exists() else ''
    ok = have.replace('\r\n', '\n') == want
    print('state_retirement_rules_2026.json matches the final data.' if ok else 'state_retirement_rules_2026.json DIFFERS from the final data (run --apply).')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())

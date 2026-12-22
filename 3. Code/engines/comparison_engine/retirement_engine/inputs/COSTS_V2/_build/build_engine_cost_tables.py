"""Build the two engine-facing cost tables from the verified observations (13 Nov 2026).

  python -I build_engine_cost_tables.py <COSTS_V2 folder> <ASSET_DATA_V2 folder>

Writes  COST_TIERS_RULES.csv        one row per cost rule: favours / base / against the transition, with the basis of every cell
        COST_TABLE_BY_PRODUCT.csv   one row per product of the asset data with its resolved trade charge and spread

Rules of this script
- A number comes ONLY from cost_observations.csv (by observation id) or is labelled ASSUMPTION / USER DECISION with a date.
- The script stops if an observation id is missing or an observation no longer holds the value used here.
- A blank value cell is allowed only with a status that says why (see BLANK_OK). Zero is never used to mean "unknown".
- Units are PERCENT (0.11 = 0.11%) and US dollars. A spread is a FULL spread: the engine charges HALF of it on each leg.
"""
import csv, os, re, sys

COSTS, ASSET = sys.argv[1], sys.argv[2]
UD = "USER DECISION 13 Nov 2026"
ASM = "ASSUMPTION (labelled, 13 Nov 2026)"

# ---------------------------------------------------------------- observations
OBS = {r["obs_id"]: r for r in csv.DictReader(open(os.path.join(COSTS, "cost_observations.csv"), encoding="utf-8"))}
for r in OBS.values():
    if r["quote_verified_in_saved_file"] != "yes":
        raise SystemExit("observation without a verified quote: " + r["obs_id"])
USED = set()

def num(oid):
    """numeric value of an observation (stops if it is not a plain number)"""
    if oid not in OBS: raise SystemExit("MISSING OBSERVATION " + oid)
    USED.add(oid)
    try: return float(OBS[oid]["value"])
    except ValueError: raise SystemExit("observation %s is not a plain number: %r" % (oid, OBS[oid]["value"]))

def has(oid, text):
    """the observation's value text contains this figure (for observations that print several figures)"""
    if oid not in OBS: raise SystemExit("MISSING OBSERVATION " + oid)
    USED.add(oid)
    if text not in OBS[oid]["value"]: raise SystemExit("observation %s no longer contains %r: %r" % (oid, text, OBS[oid]["value"]))
    return True

def cite(*oids):
    for o in oids:
        if o not in OBS: raise SystemExit("MISSING OBSERVATION " + o)
        USED.add(o)
    return "+".join(oids)

# figures used more than once
ADV_MAX_SAM = num("O001"); ADV_MAX_MWP = num("O011")
EQ = num("O068"); ETF9 = num("O008"); ETF0 = num("O103"); FI = num("O070")
has("O104", "26.50"); has("O104", "4.50"); has("O071", "26.50"); has("O069", "9")
COMM_MAX = num("O014"); COMM_MIN = num("O015"); OUT_ONLINE = num("O096")
NOLOAD = num("O077"); LOADRED = num("O076")
has("O079", "0.100 maker / 0.100 taker"); has("O079", "0.075"); has("O091", "Card 2%")
IVV_SPREAD = num("O046"); RWR_SPREAD = num("O094"); DERA_EFF = num("O047"); DERA_QUO = num("O048")
SMALL_Q = num("O005"); SMALL_SCHED = num("O062"); IRA_MAINT = num("O063"); IRA_TERM = num("O065")
has("O064", "not charged"); OUT_TRANSFER = num("O078"); ROTH = num("O066"); BROK_MAINT = num("O073")
has("O055", "0.60"); MIN_SAM = num("O059")
if num("O074") != IRA_TERM: raise SystemExit("advisory and brokerage IRA termination fees differ")
has("O049", "T+1")

BLANK_OK = {"no_source_not_charged", "not_applicable", "from_client_record", "from_product_table", "do_not_charge", "informational", "excluded_program"}
RULES = []

def R(rid, item, applies_to, side, timing, unit, per, effect, fav, base, agn, fav_b, base_b, agn_b, status, engine_rule, notes="", agn_unit=""):
    RULES.append(dict(rule_id=rid, cost_item=item, applies_to=applies_to, side=side, timing=timing, unit=unit, charged_per=per,
                      effect_on_verdict_when_higher=effect, favours_transition_value=fav, base_value=base, against_transition_value=agn,
                      against_unit_if_different=agn_unit, favours_basis=fav_b, base_basis=base_b, against_basis=agn_b,
                      status=status, engine_rule=engine_rule, notes=notes))

AG, FOR = "against_transition", "for_transition"
# ---- advisory fee
R("A01", "advisory fee", "LPL SAM (base program)", "proposed", "recurring", "percent_of_assets_moved_per_year", "year (billed quarterly in advance, " + cite("O004") + ")", AG,
  0.50, 1.00, ADV_MAX_SAM, ASM + ": lower end of our own band (ideas.md 1c)", UD + ": 1.00% flat is OUR assumption, fixed before any verdict; no LPL document states a charged rate", "O001 disclosed maximum",
  "user_decision", "Charge on the value of the assets moved. NOT part of the combined scenarios (they hold it at base): run it as its own band and report the break-even fee.",
  "the fee is negotiable (" + cite("O002") + "); only maximums are published")
R("A02", "advisory fee", "LPL MWP (sensitivity program only)", "proposed", "recurring", "percent_of_assets_moved_per_year", "year", AG,
  0.50, 1.00, ADV_MAX_MWP, ASM + ": same band as A01", UD + ": same 1.00% as A01", "O011 disclosed maximum", "user_decision",
  "Use only in the MWP sensitivity run; add A03.", "MWP Account Fee = Advisory Fee + Manager Fee")
R("A03", "manager fee", "LPL MWP (sensitivity program only)", "proposed", "recurring", "percent_of_assets_moved_per_year", "year", AG,
  0.00, 0.60, 0.60, "O055 lower end of the printed range", ASM + ": upper end of the printed range 0%-0.60% (O055), by the rule 'base = the figure that needs no unproven discount'; the model is not chosen, so the rate is not known; CONFIRMED by the user on 13 Nov 2026 as a labelled assumption (it is still not a rate stated by LPL)", "O055 upper end",
  "assumption", "Add to A02 in the MWP sensitivity run.")
R("A04", "program excluded", "LPL OMP", "proposed", "", "", "", "", "", "", "", "", "", "", "excluded_program",
  "Do not use: OMP holds only Optimum Funds (" + cite("O058") + ") and cannot hold the proposed investments.")
# ---- trade charges inside the program
R("T01", "transaction charge", "stocks, REIT stocks, closed-end funds traded in LPL SAM", "both (every sell and every buy inside SAM)", "one_off", "usd", "trade", AG,
  EQ, EQ, EQ, "O068", "O068 (" + cite("O006") + ")", "O068", "sourced", "Charge once per trade (per holding sold, per holding bought).")
R("T02", "transaction charge", "ETF whose sponsor is on LPL's ETF No Transaction Fee Network list, traded in LPL SAM", "both", "one_off", "usd", "trade", AG,
  ETF0, ETF0, ETF9, "O103 (FS06 footnote 9)", UD + ": $0, from O103 (charge is $0 when the sponsor participates) and the sponsor list " + cite("O100", "O101", "O102", "O110", "O111", "O112", "O113"), "O008 ($9, the typical ETF charge): the brochure says 'certain ETFs', the list is 'constantly changing'",
  "user_decision", "Use the per-product column sam_trade_charge_* of COST_TABLE_BY_PRODUCT.csv (it applies this rule by sponsor).",
  "which ETF belongs to which sponsor is OUR mapping by brand name; this base leans FOR the transition")
R("T03", "transaction charge", "ETF whose sponsor is not verified on that list, traded in LPL SAM", "both", "one_off", "usd", "trade", AG,
  ETF9, ETF9, ETF9, "O008", "O008 (" + cite("O069") + ")", "O008", "sourced", "As T02: use the per-product column.",
  "an ETF matched to a listed sponsor only through the title of a filing gets favours $0, base $9 (see the product table)")
R("T04", "transaction charge", "mutual fund (incl. money-market fund) traded in LPL SAM", "both", "one_off", "usd", "trade", AG,
  0.00, 26.50, 26.50, "O104 ($0 for a Full Participating / NTF-network fund); Fidelity is listed as a family (" + cite("O105") + ") but no single fund is proven", UD + ": $26.50 (O104, Non-Participating Fund) unless a document shows the fund itself participates", "O104",
  "user_decision", "Charge once per purchase and once per redemption.", "the middle figure $4.50 (Participating Fund) is not used: no per-fund list exists")
R("T05", "transaction charge", "individual bond / fixed income traded in LPL SAM", "both", "one_off", "usd", "trade", AG,
  FI, FI, FI, "O070", "O070 (" + cite("O007") + ")", "O070", "sourced", "Charge once per trade. The dealer mark-up is P05.")
R("T06", "transaction charge", "any security in LPL MWP (sensitivity program only)", "both", "one_off", "usd", "trade", AG,
  0.00, 0.00, 0.00, cite("O012"), "O012: no transaction charge in the wrap program", "O012", "sourced", "Use only in the MWP sensitivity run.")
# ---- how the current holdings are sold
R("X01", "sale cost of a stock or ETF that CANNOT move in kind", "holding in an account with transferable_in_kind = false (e.g. employer plan)", "current (sell leg)", "one_off", "usd", "trade", AG,
  OUT_ONLINE, COMM_MIN, COMM_MAX, "O096 (an outside custodian's online commission, PROXY; LPL may also discount to $0)", UD + ": $30 per trade = LPL's minimum commission O015, a PROXY (LPL's size schedule is unpublished, " + cite("O107") + "; an outside plan or custodian charges its own)", "O014 disclosed maximum 1.5% of the amount, never below O015 ($30)",
  "user_decision", "Base and favours are dollars per trade; AGAINST is a percentage of the amount sold with a $30 floor. Also report the break-even commission rate.",
  "this base leans FOR the transition; " + cite("O097", "O106") + " are reference rows (other custodians: $32.95 and $25 by phone)", agn_unit="percent_of_amount_sold_minimum_30_usd")
R("X02", "sale route of every other holding (stress case)", "holding with transferable_in_kind = true", "current (sell leg)", "one_off", "percent_of_amount_sold", "trade", AG,
  0.00, 0.00, COMM_MAX, ASM + ": moved in kind into SAM and sold there, so only T01-T05 apply", ASM + ": same route as favours. No document states how holdings are sold; this is the cheapest route, tested by the against case", "O014 + O015: sold first in an LPL brokerage account at the disclosed maximum 1.5%, minimum $30 per trade",
  "assumption", "Favours and base: add nothing (the T rows already charge the sale inside SAM). Against: REPLACE the T-row charge of the sell leg by 1.5% of the amount, minimum $30.", agn_unit="percent_of_amount_sold_minimum_30_usd")
R("X03", "sale cost of a no-load mutual fund that cannot move in kind", "fund sold in a brokerage account before the transfer", "current (sell leg)", "one_off", "usd", "trade", AG,
  NOLOAD, NOLOAD, NOLOAD, "O077", "O077 (LPL brokerage schedule; a PROXY when the plan or custodian is not LPL)", "O077", "sourced", "Charge once per fund sold. Funds inside an employer plan redeem at net asset value: charge 0 there unless the client's plan disclosure says otherwise.")
R("X04", "sale cost of a load mutual fund that cannot move in kind", "load fund redeemed in a brokerage account before the transfer", "current (sell leg)", "one_off", "usd", "trade", AG,
  LOADRED, LOADRED, LOADRED, "O076", "O076 (PROXY as X03)", "O076", "sourced", "Charge once per fund sold; a back-end load is F03.")
R("X05", "surrender charge of an annuity", "current annuity that is surrendered", "current (sell leg)", "one_off", "percent_of_amount_surrendered", "contract", AG,
  "", "", "", "", "", "", "from_product_table",
  "Use the contract's own schedule and the contract year from the client record. Product schedules: ASSET_DATA 10_Annuities/facts.csv (fields surrender_charges, surrender_charge_schedule) and other_tables/10_Annuities/annuity_terms/fidelity_deferred_fixed_rates_by_state/compare_long.csv (section 'Surrender charges by year'). If the client's contract is none of these products, use a LABELLED assumption and say so. A market value adjustment may add or subtract. No LPL commission applies.",
  "LPL: annuity commission typically up to 7% (" + cite("O018") + ") is paid by the insurer on a purchase, not a surrender cost")
R("X06", "exchange fee on crypto", "BTC, ETH, USDT held on an exchange (cannot move in kind; cannot be held in SAM)", "current (sell leg)", "one_off", "percent_of_trade_value", "leg", AG,
  0.075, 0.100, 2.00, "O079 (with the exchange-token discount)", "O079 (regular user, spot)", "O091 (sell by card / wallet)", "sourced",
  "Charge on the amount sold. This is the exchange FEE, not the market spread (P06).", "Binance is a PROXY venue (the venue of our price data, not a venue shown to be the client's)")
# ---- spreads (FULL spread; half per leg)
R("P01", "bid-ask spread", "ETF with its own published 30-day median spread", "both", "one_off", "percent_of_price_full_spread", "half on each leg", AG,
  "", "", "", "", "", "", "from_product_table",
  "Use spread_full_percent_* of COST_TABLE_BY_PRODUCT.csv: base = the displayed figure; favours / against = the ends of its rounding interval (0.01 means 0.005 to 0.015). Displayed 0.00 means below 0.005: base 0.0025 (midpoint, an assumption), against 0.005; favours is set equal to base because zero is never used as a spread.",
  "rule " + cite("O045") + ": every ETF must publish this figure")
R("P02", "bid-ask spread", "ETF without a collected figure (164 funds)", "both", "one_off", "percent_of_price_full_spread", "half on each leg", AG,
  IVV_SPREAD, RWR_SPREAD, DERA_EFF, ASM + ": the most common figure among the ETF spreads we hold (O046)", ASM + ": the HIGHEST of the ETF spreads we hold (O094); not this ETF's own figure; collectable from the issuer's page", ASM + ": the small-cap stock figure O047 as an upper anchor",
  "assumption", "Use until the ETF's own figure is collected; flag the client output when such an ETF is traded.", "NEW assumption made while building this table; one row to change")
R("P03", "bid-ask spread", "US stocks and REIT stocks", "both", "one_off", "percent_of_price_full_spread", "half on each leg", AG,
  IVV_SPREAD, DERA_EFF, DERA_QUO, "O046 (the figure of a very liquid ETF, used as a floor)", UD + ": 0.11% for ALL stocks = O047, SEC DERA median effective spread of stocks of $3bn or less (2016 data). No current large-cap figure exists in the documents searched; it overstates large caps, so it leans AGAINST the transition", "O048 (median quoted spread of the same study)",
  "user_decision", "Same value for every stock: per-liquidity-tier values would have to be invented.", cite("O052") + " defines the measure as a full spread")
R("P04", "bid-ask spread", "mutual funds and money-market funds", "both", "", "", "", "", "", "", "", "", "", "", "not_applicable", "None: they trade at net asset value.")
R("P05", "dealer mark-up / spread", "individual bonds", "both", "one_off", "", "", AG, "", "", "", "", "", "", "no_source_not_charged",
  "No source: charge only T05 and flag the client output. Stated limitation.", "bond FUNDS are ETFs or mutual funds (P01, P02, P04)")
R("P06", "market spread", "crypto spot", "both", "one_off", "", "", AG, "", "", "", "", "", "", "no_source_not_charged",
  "No source: charge only X06 and flag the client output. Stated limitation.")
# ---- fund-level costs
R("F01", "fund expense ratio (incl. 12b-1 fees)", "every fund, both sides", "both", "recurring", "percent_per_year", "", "", "", "", "", "", "", "", "do_not_charge",
  "NEVER deduct: it is already inside the fund's own price and distribution history (NOTE_expense_ratio_do_not_double_count.md). The column expense_ratio_percent_INFO_ONLY of the product table is for display.")
R("F02", "front-end sales load", "purchase of a proposed fund", "proposed", "one_off", "percent_of_amount", "purchase", AG,
  0.00, 0.00, 0.00, "as base", ASM + ": 0. No fund in our SEC fee file reports a front load (25 report 0.0000, the others report nothing). The proposed list is ETFs and two index funds", "as base",
  "assumption", "Charge nothing. LPL's brokerage figures (typical maximum 5.75% " + cite("O017") + ", maximum 8.5% " + cite("O016") + ") apply to load share classes in a brokerage account and are NOT used.")
R("F03", "back-end load (CDSC) on a current fund that is sold", "current mutual fund", "current (sell leg)", "one_off", "", "", AG, "", "", "", "", "", "", "no_source_not_charged",
  "No fund in our SEC fee file reports a CDSC. Charge nothing and flag when a current fund is a load share class (client record). Stated limitation.", "the SAM brochure says a CDSC is paid when a transferred fund is sold")
# ---- account fees
R("C01", "IRA annual maintenance fee", "retirement account in LPL SAM (not charged in MWP: " + cite("O064") + ")", "proposed", "recurring", "usd", "account per year", AG,
  0.00, IRA_MAINT, IRA_MAINT, "the schedule says LPL may waive it (footnote 4, see the note of O063)", "O063", "O063", "sourced", "Charge each year while the account is a SAM retirement account. Stacks with C02 (" + UD + ": both apply; the documents are silent).")
R("C02", "small-account fee", "LPL SAM account below $100,000", "proposed", "recurring", "usd", "account per year", AG,
  0.00, 4 * SMALL_Q, SMALL_SCHED, "may be waived (note of O062)", UD + ": the NEWER document governs: brochure O005, $10 per quarter = $40 a year, below $100,000", "ALTERNATIVE document: fee schedule O062, $60 a year, but only below $50,000 (between $50,000 and $100,000 the against value is the base $40)",
  "user_decision", "Test the account value each year. Stacks with C01.", "the two documents disagree; a decision, not a reconciliation")
R("C03", "retirement account termination fee", "current retirement account that is closed or fully transferred out", "current", "one_off", "usd", "account", AG,
  IRA_TERM, IRA_TERM, IRA_TERM, "O065", "O065 / " + cite("O074") + " (LPL; a PROXY for an outside custodian)", "O065", "sourced", "Charge only if the transition closes the account (client record / engine event).")
R("C04", "outgoing account transfer fee", "current non-retirement account that is fully transferred out", "current", "one_off", "usd", "account", AG,
  OUT_TRANSFER, OUT_TRANSFER, OUT_TRANSFER, "O078", "O078 / " + cite("O067") + " (LPL; a PROXY for an outside custodian)", "O078", "sourced", "Charge only if the transition moves the whole account away from its firm.")
R("C05", "Roth conversion fee", "a Roth conversion carried out as part of the plan", "proposed", "one_off", "usd", "conversion", AG,
  ROTH, ROTH, ROTH, "O066", "O066 / " + cite("O075"), "O066", "sourced", "Charge only if a conversion is executed.")
R("C06", "brokerage account maintenance fee (a cost of STAYING)", "current LPL brokerage account", "current", "recurring", "usd", "account per year", FOR,
  BROK_MAINT, BROK_MAINT, 0.00, "O073", "O073", "may be waived for clients with a minimum aggregate balance (note of O073)", "sourced",
  "A cost of staying: it stops when the client moves. Charge on the stay side only where the current account is an LPL brokerage account; for an outside custodian the fee is not known: charge 0 and flag.")
R("C07", "advisory fee the client already pays (a cost of STAYING)", "current account with advisory_fee.rate in the client record", "current", "recurring", "percent_of_account_per_year", "year", FOR,
  "", "", "", "", "", "", "from_client_record", "Take the rate from the client record (CI schema accounts[].advisory_fee). It is not inside any price series, so it is counted.")
R("C08", "annuity mortality-and-expense and rider charges (a cost of STAYING)", "current annuity", "current", "recurring", "percent_of_contract_value_per_year", "year", FOR,
  "", "", "", "", "", "", "from_product_table", "Product figures: ASSET_DATA 10_Annuities/facts.csv. GUARD: count them only if the annuity's value path used by the engine is GROSS of them; decide per series and write the answer next to the series.")
# ---- information rows
R("I01", "settlement", "exchange-traded securities", "both", "", "", "", "", "", "", "", "", "", "", "informational", "Standard settlement is T+1 (O049): sale proceeds are available the next business day. No cost.")
R("I02", "program minimum", "LPL SAM", "proposed", "", "usd", "", "", "", MIN_SAM, "", "", "O059 (generally)", "", "informational", "Eligibility check only: flag a client whose moved assets are below the minimum.")
R("I03", "GUARD for every recurring cost on either side", "all recurring rows", "both", "", "", "", "", "", "", "", "", "", "", "informational",
  "Count a recurring cost only if the return series used for that holding is GROSS of it (" + UD + "). Combined scenarios are BOUNDS, not likelihoods; fix every band before any verdict is seen.")

NUM = ("favours_transition_value", "base_value", "against_transition_value")
for r in RULES:
    blanks = [k for k in NUM if r[k] == ""]
    if blanks and r["status"] not in BLANK_OK:
        raise SystemExit("rule %s has a blank value without a status that explains it" % r["rule_id"])
    for k, b in zip(NUM, ("favours_basis", "base_basis", "against_basis")):
        if r[k] != "" and not r[b]:
            raise SystemExit("rule %s: value without a basis (%s)" % (r["rule_id"], k))
    for o in re.findall(r"\bO\d{3}\b", " ".join(str(v) for v in r.values())):
        if o not in OBS: raise SystemExit("rule %s cites a missing observation %s" % (r["rule_id"], o))
        USED.add(o)
    for k in NUM:
        if isinstance(r[k], float): r[k] = ("%.4f" % r[k]).rstrip("0").rstrip(".") if r[k] != int(r[k]) else "%d" % r[k]

with open(os.path.join(COSTS, "COST_TIERS_RULES.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=list(RULES[0].keys())); w.writeheader(); w.writerows(RULES)

# ---------------------------------------------------------------- per-product table
inv = list(csv.DictReader(open(os.path.join(ASSET, "DATA_INVENTORY_PRODUCTS.csv"), encoding="utf-8-sig")))
cov = {r["product_id"]: r for r in csv.DictReader(open(os.path.join(COSTS, "COVERAGE_BY_PRODUCT.csv"), encoding="utf-8-sig"))}
fm_path = os.path.join(ASSET, "other_tables", "02_ETFs_and_mutual_funds", "facts_and_metadata", "fund_metadata_SEC_all_funds__includes_fee_columns", "fund_metadata.csv")
fm = {r["ticker"]: r for r in csv.DictReader(open(fm_path, encoding="utf-8-sig"))}
reg = {r["source_id"]: r for r in csv.DictReader(open(os.path.join(COSTS, "source_register.csv"), encoding="utf-8"))}
title_of = {}   # product -> title of the filing its fee observation came from
spread_obs = {}
for o in OBS.values():
    if o["applies_to_kind"] == "product":
        if o["cost_type"].startswith("fund_"):
            s = reg.get(o["source_id"], {}); title_of.setdefault(o["applies_to"], (s.get("organisation", "") + " " + s.get("title", ""), o["obs_id"]))
        if o["cost_type"] == "etf_median_bid_ask_spread_30day":
            spread_obs[o["applies_to"]] = o
PROPOSED = ["IVV", "AOR", "AOK", "AOM", "IJH", "ITOT", "EFA", "IWM", "IYR", "QQQ", "QQQM", "SPY", "RWR", "XLRE", "FXAIX", "FNCMX"]
BRANDS = [(r"iShares|BlackRock", "BlackRock", "O100"), (r"Invesco", "Invesco", "O101"), (r"SPDR|State Street|Select Sector", "State Street Global Advisors", "O102"),
          (r"Fidelity", "Fidelity Investments", "O110"), (r"VanEck|Van Eck", "Van Eck", "O111"), (r"BNY Mellon", "BNY Mellon", "O112"), (r"abrdn|Aberdeen", "Aberdeen", "O113")]

def fmt(x):
    if x == "": return ""
    return ("%.4f" % x).rstrip("0").rstrip(".") if x != int(x) else "%d" % x

def spread_cells(pid):
    o = spread_obs[pid]; USED.add(o["obs_id"]); v = o["value"]
    if v.startswith("0.00"):
        return 0.0025, 0.0025, 0.005, "own_published_figure_displayed_0.00", "%s: displayed 0.00 = below 0.005; base 0.0025 is the MIDPOINT (assumption); favours = base (zero is never used); against 0.005" % o["obs_id"]
    b = float(v)
    return round(b - 0.005, 4), b, round(b + 0.005, 4), "own_published_figure", "%s: base = displayed figure; favours / against = ends of its rounding interval" % o["obs_id"]

rows = []; odd = []
for p in inv:
    pid, dom = p["product_id"], p["domain"]
    c = cov.get(pid)
    row = dict(product_id=pid, domain=dom, instrument_kind="", on_proposed_list="yes" if pid in PROPOSED else "no", can_be_held_in_lpl_sam="yes",
               sponsor_on_lpl_etf_list="", sponsor_mapping_basis="",
               sam_trade_charge_usd_favours="", sam_trade_charge_usd_base="", sam_trade_charge_usd_against="", sam_trade_charge_rule="", sam_trade_charge_basis="",
               spread_full_percent_favours="", spread_full_percent_base="", spread_full_percent_against="", spread_status="", spread_rule="", spread_basis="",
               exchange_fee_percent_per_leg_favours="", exchange_fee_percent_per_leg_base="", exchange_fee_percent_per_leg_against="",
               expense_ratio_percent_INFO_ONLY_do_not_charge="", expense_ratio_status="", front_load_reported_fraction="", redemption_fee_reported_fraction="", notes="")
    if not re.match(r"^[A-Z0-9_.\-]+$", pid): odd.append(pid)
    def stock(kind):
        row.update(instrument_kind=kind, sam_trade_charge_usd_favours=fmt(EQ), sam_trade_charge_usd_base=fmt(EQ), sam_trade_charge_usd_against=fmt(EQ), sam_trade_charge_rule="T01", sam_trade_charge_basis="O068",
                   spread_full_percent_favours=fmt(IVV_SPREAD), spread_full_percent_base=fmt(DERA_EFF), spread_full_percent_against=fmt(DERA_QUO), spread_status="user_decision_same_for_all_stocks", spread_rule="P03", spread_basis="O046 / O047 / O048",
                   expense_ratio_status="not applicable")
    if dom.startswith("01"):
        stock("us_stock")
    elif c is None:
        raise SystemExit("product without a coverage row: " + pid)
    elif c["kind"] != "fund":
        note = c["note"]
        if "REIT stock" in note:
            stock("reit_stock")
        elif dom.startswith("07"):
            row.update(instrument_kind="crypto_spot", can_be_held_in_lpl_sam="no", sam_trade_charge_rule="none (not held in SAM)", spread_status="no_source_not_charged", spread_rule="P06",
                       exchange_fee_percent_per_leg_favours="0.075", exchange_fee_percent_per_leg_base="0.1", exchange_fee_percent_per_leg_against="2", expense_ratio_status="not applicable",
                       notes="exchange fee rule X06 (O079, O091), Binance as PROXY venue; " + note + ("; USDT is flagged excluded_product in the asset data" if pid == "USDT" else ""))
        elif pid == "IVV_2":
            row.update(instrument_kind="duplicate_listing_of_IVV", notes="filled from IVV below")
        else:
            row.update(instrument_kind="price_series_not_tradable", can_be_held_in_lpl_sam="not applicable", sam_trade_charge_rule="none", spread_status="not_applicable", spread_rule="none", expense_ratio_status="not applicable", notes=note)
    else:
        row["expense_ratio_percent_INFO_ONLY_do_not_charge"] = c["expense_ratio_percent"]; row["expense_ratio_status"] = c["expense_ratio_status"]
        m = fm.get(pid, {})
        row["front_load_reported_fraction"] = m.get("front_load", ""); row["redemption_fee_reported_fraction"] = m.get("redemption_fee_pct", "")
        traded = c["adv_status"] == "ok"
        if not traded:
            kind = "money_market_fund" if dom.startswith("05") else "mutual_fund"
            row.update(instrument_kind=kind, sam_trade_charge_usd_favours="0", sam_trade_charge_usd_base="26.5", sam_trade_charge_usd_against="26.5", sam_trade_charge_rule="T04", sam_trade_charge_basis="O104 (user decision: $26.50 unless the fund itself is shown to participate)",
                       spread_status="not_applicable", spread_rule="P04", notes="priced at net asset value: no spread")
        else:
            row["instrument_kind"] = "etf"
            name_sec = (m.get("fund_name", "") + " " + m.get("registrant_name", "")).strip()
            name_title, title_obs = title_of.get(pid, ("", ""))
            brand = None; basis = ""
            for rx, label, oid in BRANDS:
                if name_sec and re.search(rx, name_sec, re.I): brand = (label, oid); basis = "brand in the fund / registrant name of the SEC fund file: " + name_sec; break
            if brand is None:
                for rx, label, oid in BRANDS:
                    if name_title and re.search(rx, name_title, re.I): brand = (label, oid); basis = "brand in the TITLE of the filing behind %s only: %s" % (title_obs, name_title.strip()[:90]); break
            if brand is None:
                row.update(sponsor_on_lpl_etf_list="no verified match", sponsor_mapping_basis=(name_sec or name_title.strip() or "no name held")[:110],
                           sam_trade_charge_usd_favours=fmt(ETF9), sam_trade_charge_usd_base=fmt(ETF9), sam_trade_charge_usd_against=fmt(ETF9), sam_trade_charge_rule="T03", sam_trade_charge_basis="O008")
            else:
                USED.add(brand[1])
                strong = basis.startswith("brand in the fund") or pid in PROPOSED
                row.update(sponsor_on_lpl_etf_list=brand[0] + " (" + brand[1] + ")", sponsor_mapping_basis="OUR mapping: " + basis + ("; on the proposed list (user decision 13 Nov: $0)" if pid in PROPOSED else ""),
                           sam_trade_charge_usd_favours=fmt(ETF0), sam_trade_charge_usd_base=fmt(ETF0 if strong else ETF9), sam_trade_charge_usd_against=fmt(ETF9),
                           sam_trade_charge_rule="T02" if strong else "T03 (title-only match: favours $0, base $9)", sam_trade_charge_basis="O103 + %s / O008" % brand[1])
            if pid in spread_obs:
                f, b, a, st, bs = spread_cells(pid)
                row.update(spread_full_percent_favours=fmt(f), spread_full_percent_base=fmt(b), spread_full_percent_against=fmt(a), spread_status=st, spread_rule="P01", spread_basis=bs)
            else:
                row.update(spread_full_percent_favours=fmt(IVV_SPREAD), spread_full_percent_base=fmt(RWR_SPREAD), spread_full_percent_against=fmt(DERA_EFF), spread_status="ASSUMPTION_no_own_figure", spread_rule="P02", spread_basis="O046 / O094 / O047 (bracket of held figures, not this ETF's own)")
    rows.append(row)

byid = {r["product_id"]: r for r in rows}
if "IVV_2" in byid:
    keep = {k: byid["IVV_2"][k] for k in ("product_id", "instrument_kind", "on_proposed_list")}
    byid["IVV_2"].update(byid["IVV"]); byid["IVV_2"].update(keep); byid["IVV_2"]["notes"] = "duplicate listing of IVV: every cost cell copied from IVV"

# checks: no silent blank
for r in rows:
    k = r["instrument_kind"]
    if not k: raise SystemExit("no kind: " + r["product_id"])
    if k in ("us_stock", "reit_stock", "etf", "duplicate_listing_of_IVV"):
        for col in ("sam_trade_charge_usd_base", "spread_full_percent_base", "spread_full_percent_favours", "spread_full_percent_against"):
            if r[col] == "": raise SystemExit("blank %s for %s" % (col, r["product_id"]))
        if float(r["spread_full_percent_base"]) <= 0 or float(r["spread_full_percent_favours"]) <= 0: raise SystemExit("zero spread for " + r["product_id"])
        if not (float(r["spread_full_percent_favours"]) <= float(r["spread_full_percent_base"]) <= float(r["spread_full_percent_against"])): raise SystemExit("spread order " + r["product_id"])
    if k in ("mutual_fund", "money_market_fund") and (r["sam_trade_charge_usd_base"] == "" or r["spread_status"] != "not_applicable"): raise SystemExit("fund row " + r["product_id"])
    if r["spread_full_percent_base"] == "" and r["spread_status"] not in ("not_applicable", "no_source_not_charged"): raise SystemExit("blank spread without status " + r["product_id"])
for pid in PROPOSED:
    if pid not in byid: raise SystemExit("proposed product missing from the asset data: " + pid)

with open(os.path.join(COSTS, "COST_TABLE_BY_PRODUCT.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)

from collections import Counter
print("rules written:", len(RULES), "| by status:", dict(Counter(r["status"] for r in RULES)))
print("products written:", len(rows), "| by kind:", dict(Counter(r["instrument_kind"] for r in rows)))
print("ETF trade charge base:", dict(Counter(r["sam_trade_charge_usd_base"] + " (" + r["sam_trade_charge_rule"][:3] + ")" for r in rows if r["instrument_kind"] == "etf")))
print("ETF spread status:", dict(Counter(r["spread_status"] for r in rows if r["instrument_kind"] == "etf")))
print("observations used:", len(USED), "of", len(OBS), "| not used (reference only):", " ".join(sorted(set(OBS) - USED)))
print("product ids with unusual characters:", odd)

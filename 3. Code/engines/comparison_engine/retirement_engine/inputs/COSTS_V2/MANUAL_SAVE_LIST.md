# Manual part: status after the second round of saves (13 Nov 2026; files in `COSTS_V2\sources\manual\`, logged in `sources\MANUAL_LOG.csv` with SHA-256)

How to save (unchanged): open the page, wait for the numbers, Print -> Save as PDF with **Headers and footers ON**.

## DONE (read, quotes verified, in `cost_observations.csv`: 95 observations, 48 sources)
| What | Result |
|---|---|
| LPL fee schedules (advisory FS06 Rev 0726, brokerage FS07 Rev 0126) | O062-O078 |
| Binance spot fee table + Buy/Sell fee table (logged out) | O079, O090, O091 (proxy venue) |
| iShares 30-day median spread, as of 2026-11-11: AOK 0.02, AOM 0.02, AOR 0.01, IJH 0.01, ITOT 0.01, EFA 0.01, IYR 0.01, IWM 0.00 (displayed) | O080, O082-O088 |
| SPDR SPY 30-day median spread: 0.00 (displayed; date taken from the section header) | O089 |
| MWP minimum account | O081 ($10,000 lowest minimum per Portfolio) |
| Kept for reference only | fs14-ria, outside-investment-accounts, Retirement Account Disclosures, ishares-product-list (2 identical copies), AOM fact sheet, bccd (same file as before) |

A displayed "0.00%" is a two-decimal rounding, not a zero cost.

## ETF SPREADS: ALL 14 PROPOSED-LIST ETFs DONE (13 Nov, second batch merged)
QQQ 0.00 (displayed), QQQM 0.01, RWR 0.03, XLRE 0.02, as of 2026-11-11 (O092-O095). Invesco's pages label the figure 'Median bid/ask spread' without '30-day' (label inference, noted on the rows). Nothing left to save for the proposed list.

## STILL OPEN (not downloads)
- **LPL commission size schedule**: not found; recorded as "not published in the documents we have". The 1.5% maximum / $30 minimum stays as the high case; the discount down to $0 is noted.
- **Small-account fee: DECIDED by the user 13 Nov 2026 (final; first said "use the schedule", then "take the newer brochure")**: use the newer brochure (`O005`: $10 per quarter below $100,000, 7 Oct 2026); the fee schedule figure (`O062`: $60 per year below $50,000, revision 0726) stays as a labelled alternative. The two documents still disagree; this is a decision, not a reconciliation.
- OPTIONAL: Manager Select / Guided Wealth / Access brochures (only if one becomes the base program); a source for large-cap stock and bond spreads (SEC / FINRA / Rule 605 report; otherwise labelled assumptions).
- **USDN**: decided 13 Nov: removed from ASSET_DATA_V2 (see `../ASSET_DATA_V2/README_V2.md` 1h).

Annuity surrender schedules and contract charges: NOT "left by design" as an earlier version said. The user collected product terms by hand on 11 Nov (`../ASSET_DATA_V2/10_Annuities/facts.csv`, nine current Fidelity-listed products, correction 13 Nov). Missing: NYL Clear Income schedule and any client's own contract. Not asked for: UUP/UDN/DBC/PSLV total expenses.

## ADDED 13 Nov (sale cost of holdings that cannot move in kind)
Found and merged by script: Fidelity Brokerage Commission and Fee Schedule (O096-O098: stocks / ETFs online $0.00, representative-assisted $32.95 per trade, sell-order assessment $0.01-$0.03 per $1,000) = ONE custodian, a PROXY; Department of Labor booklet "A Look at 401(k) Plan Fees" (O099: fee types only, no rate).
Refused, NOT worked around (403): LPL relationship summary `https://www.lpl.com/content/dam/edam/format/disclosure/relationship-summary/ap-lpl.pdf` -> OPTIONAL manual save (it is expected to describe, not to give a commission rate).
OPTIONAL manual saves to widen the custodian panel (so the proxy is a documented range, not one firm): Charles Schwab pricing page (refused scripts earlier, 403) and Vanguard brokerage commission and fee schedule.
Kept for reference only, NOT used: Fidelity BrokerageLink commission schedule in `sources/raw/` (2016 edition, online $5.95: too old for the today's-costs rule).
Persona check (13 Nov): 0 of 54 persona records have `employer_stock: true`; no CI holdings exist yet (generator not built), so the size of this group is not known.

## UPDATE 13 Nov (late)
Downloaded by script and merged (O100-O107): LPL Third Party Compensation disclosure (sponsor lists of the ETF and mutual fund No Transaction Fee Networks), Vanguard commission schedule (effective July 10, 2026), LPL Form CRS (effective March 31, 2026, from the SEC adviser-information site: describes the commission, gives no rate). The earlier 403 on lpl.com's own copy of the Form CRS no longer matters.
Still optional, by hand only: Charles Schwab pricing page (refused scripts). Not attempted again.
SEC Rule 605 adopting release (34-99679) saved in `sources/raw/` for reference: searched, no large-cap spread table found; not registered as a source.

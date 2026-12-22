# Eleven-scenario verification

Passed 11 of 11 scenarios; failed 0.

PASS means the supported arithmetic matched its independent expectation, or the engine correctly refused an unsupported/missing calculation. It does not mean a complete annual return.

| Case | Scenario | Check | Regular tax diagnostic | Finality |
|---|---|---|---|---|
| 01 | Single wages and unrealized ETF appreciation | PASS | 20654.00 | unsupported |
| 02 | Married joint: two wages, interest and qualified dividends | PASS | 37180.00 | unsupported |
| 03 | Head of household: low income and dependent | PASS | 85.00 | unsupported |
| 04 | Married separate: spouse itemizes | PASS | Unavailable | unsupported |
| 05 | Qualifying surviving spouse: dependent and wages | PASS | 21940.00 | unsupported |
| 06 | Unknown income stored as zero must remain unknown | PASS | Unavailable | needs_input |
| 07 | Capital loss carryovers and unrealized loss holding | PASS | Unavailable | unsupported |
| 08 | Self-employed gross income is not taxable net profit | PASS | Unavailable | unsupported |
| 09 | Part-year New York resident with New Jersey source income | PASS | 20654.00 | unsupported |
| 10 | ACA marketplace and itemized expenses | PASS | 17372.00 | unsupported |
| 11 | Medicare prior MAGI with IRA, Roth and annuity holdings | PASS | Unavailable | unsupported |

Each examples/scenario_matrix/NN folder contains persona.json, ci.json, expected.json, result.json and verification.json. Case 01 also contains negative-contract/duplicate-income probes. Expectations use raw supplied CSV records, not the engine bracket/stacking functions. Internal loss-helper expectations are separately labelled.

Remaining unimplemented annual coverage:
- actual tax-lot sales and holding periods
- wash-sale basis and replacement allocations
- IRA pro-rata and taxable retirement events
- Roth ordering and conversions
- annuity surrender/exchange taxation
- full AMT, NIIT, QBI, payroll and credits
- positive-tax state/local returns
- ACA reconciliation and annual Medicare premiums

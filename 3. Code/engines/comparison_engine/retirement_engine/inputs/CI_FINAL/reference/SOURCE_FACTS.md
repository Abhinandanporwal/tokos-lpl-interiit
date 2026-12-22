# Source facts the CI work relies on (checked 2026-11-12)

Only facts read from a file or page we hold. Anything inferred is marked **inference**.

## 1. Roth vs traditional IRA assets (primary source, fetched 2026-11-12)

Source: Investment Company Institute, *2026 Investment Company Fact Book*, Figure 8.11 (printed page 102, PDF page 112), https://www.ici.org/system/files/2026-04/2026-factbook.pdf. Cites ICI "The US Retirement Market".

Printed text (verbatim):
- "$19.2 trillion in assets at year-end 2025" (all IRAs)
- "Traditional IRA-owning households: $15.9 trillion in assets in traditional IRAs"
- "Roth IRA-owning households: $2.4 trillion in assets in Roth IRAs"
- Footnote (p. 86 table): "IRAs include traditional IRAs, Roth IRAs, and employer-sponsored IRAs (SEP IRAs, SAR-SEP IRAs, and SIMPLE IRAs)."

Derived from those figures (rounded to 0.1 trillion in the source, so each share is +/- about 0.3 points):
- Roth share of all IRA assets = 2.4 / 19.2 = 12.5%
- Roth share of traditional + Roth = 2.4 / 18.3 = 13.1%
- **Inference:** the remaining 0.9 trillion (19.2 - 15.9 - 2.4) is employer-sponsored IRAs (SEP, SAR-SEP, SIMPLE), because the footnote lists only those three types. The Fact Book does not print this number.

Not found in the Fact Book or its Quick Facts Guide: any Roth share of 401(k) or other DC plan assets (text search for "designated Roth", "Roth 401" and "Roth option" returned nothing). The ICI quarterly data file (ret_26_q2_data.xls) may hold more; it was not opened. The earlier Vanguard figure (18% of participants contribute to Roth) counts people, not dollars, and is not a balance share.

Also at year-end 2025 (same Fact Book): DC plans $14.2 trillion, IRAs $19.2 trillion.

Status: facts recorded only. No Roth split has been put into any CI or persona record. How to use it is part of the parked missing-data discussion.

## 2. FDIC national deposit rates (series in 05_Cash_and_T-bills/series.csv)

Checked against the FDIC page saved in the Laptop 2 loop folder (national-rates-and-rate-caps-june-2026) and the extraction script `workers/B0077/scratch/build_fdic.py`.

Confirmed:
- "National Rate" is the average rate paid by all insured depository institutions and credit unions for which the FDIC has data, weighted by each institution's share of domestic deposits. It is a market-wide average of rates paid, not the best rate on offer and not the rate a given bank pays.
- "National Rate Cap" is a regulatory ceiling (the higher of national rate + 75 bp, or 120% of the same-maturity Treasury yield + 75 bp; for non-maturity deposits, the higher of national rate + 75 bp or fed funds + 75 bp). **It is not a rate anyone is paid. Do not use the Cap series as a deposit return.**
- Series break: the FDIC says data to 2021-03-31 uses the old calculation (weighted by branch, no credit unions) and data after that uses the current one. Our series spans the break (values change from 2 decimals to unrounded around 2021-04).
- The row labels "<100M" and ">=100M" come from the source workbook; its section headings are "Non-Jumbo Deposits" and "Jumbo Deposits", so "<100M" = non-jumbo and ">=100M" = jumbo.
- Dates: weekly (7-day steps) up to about 2021, then roughly monthly; 296 observations per series over 2016-11-14 to 2026-10-19, not 521. The ">=100M" series stop at 2026-08-19.
- The FDIC page states it began posting these on 2009-05-18; nothing earlier exists.

Not confirmed: the dollar size of the jumbo threshold. It is not printed in any file we hold (the label "100M" suggests $100,000, but that is a guess).

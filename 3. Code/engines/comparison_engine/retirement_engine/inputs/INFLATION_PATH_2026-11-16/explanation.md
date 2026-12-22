# The inflation path: what it is, how it was made, and the maths

Written 16 Nov 2026. This folder holds one deterministic inflation path (Path A). This file explains it in plain words, with the arithmetic.

| File | What it is |
|---|---|
| `inflation_path_A_2027_2100.csv` | The path itself: 74 rows, one per projection year |
| `explanation.md` | This file |
| `build_inflation_path.py` | The script that makes the CSV and re-checks every input. Run `python -I build_inflation_path.py "<project folder>"` |

Nothing here is a forecast that someone can prove. It is a **written-down assumption**: one central line for inflation that the projection engine uses in every simulated future.

---

## 1. What an "inflation path" is, in one picture

Think of a ladder. Today you stand on the bottom rung and one dollar buys one "basket" of goods. Every year prices rise a bit, so each year you climb one rung, and the dollars needed to buy the same basket go up.

- The **inflation rate** for a year is how much that year's rung is higher than the last.
- The **price level** (the "ladder") is all the rates multiplied together. It is the conversion rate between today's dollars and future dollars.

Example with a plain 2% each year (illustration only):

| After | Price level | Meaning |
|---|---|---|
| 1 year | 1.02 | what costs $100 today costs $102 |
| 2 years | 1.02 × 1.02 = 1.0404 | $104.04 |
| 10 years | 1.02¹⁰ ≈ 1.219 | $121.90 |

The CSV is exactly this ladder, with a different rate for each year instead of a flat 2%.

---

## 2. The method in one sentence

> Start from the inflation that has actually been measured over the last twelve months, and let it settle, year by year, toward a long-run level published by the Social Security Trustees.

The formula for the rate in projection year *n* (n = 1 for the first year after today):

```
rate(n) = LONG_RUN + (START − LONG_RUN) × PERSISTENCE ^ n
```

with three numbers:

| Number | Value | Where it comes from |
|---|---|---|
| START | **3.93 %** | Measured: the CPI-W rose 3.93 % over the 12 months to September 2026 |
| LONG_RUN | **2.40 %** | Published: the Trustees' assumed ultimate yearly rise in the CPI-W |
| PERSISTENCE | **0.65** | Fitted from history: how much of a year's "extra" inflation carries into the next year |

In words: the gap between today's rate and the long-run level (3.93 − 2.40 = **1.53 points**) is cut to 65 % of itself each year. After a few years it is nearly gone and the path is flat at 2.40 %.

### Worked example

| Year n | Gap left (1.53 × 0.65ⁿ) | Rate = 2.40 + gap |
|---|---|---|
| 1 | 1.53 × 0.65 = 0.9945 | **3.3945 %** |
| 2 | 1.53 × 0.65² = 0.6464 | **3.0464 %** |
| 3 | 1.53 × 0.65³ = 0.4202 | **2.8202 %** |
| 4 | 0.2731 | **2.6731 %** |
| 5 | 0.1775 | **2.5775 %** |
| 10 | 0.0207 | **2.4205 %** |
| 20 and later | below 0.0004 | **2.4000 %** (flat to 2100) |

The price level is then built year by year: price level at the end of a year = price level at the start × (1 + that year's rate).

```
year 1:  1.0000  × 1.033945 = 1.033945
year 2:  1.033945 × 1.030464 = 1.065443
year 3:  1.065443 × 1.028202 = 1.095491
... (the CSV has all 74 rows)
```

---

## 3. Where each of the three numbers comes from

### 3.1 START = 3.93 % (measured)

The US Bureau of Labor Statistics publishes the **CPI-W** index every month (more on the index in section 7). Our files hold the monthly series back to 1913. The two readings that matter:

- September 2025: **318.139**
- September 2026: **330.654**

Change = 330.654 ÷ 318.139 − 1 = **0.03934 = 3.93 %** over those twelve months.

Why September and not October? The October 2025 reading is blank in our files, so October 2026 has nothing to be compared with. September is the latest month with a clean twelve-month comparison.

Why start from a measured number at all? Because next year's inflation is usually much more like this year's than like a long-run average. Starting at the long-run level would pretend the last year didn't happen.

### 3.2 LONG_RUN = 2.40 % (published by the Social Security Trustees)

Document: *The Long-Range Economic Assumptions for the 2026 Trustees Report*, Social Security Administration, Office of the Chief Actuary, dated **9 June 2026**.

- Link: https://www.ssa.gov/oact/tr/2026/2026_Long-Range_Economic_Assumptions.pdf
- Fetched with the project's downloader on 16 Nov 2026; SHA-256 of the file `d9e5d05f016784b6e318d9632666663ace435d1d44f484858aae3c678e35161d`.
- What it says (verbatim): *"…the ultimate average annual percentage change in the CPI-W is assumed to be 2.4 percent, which is unchanged from the 2025 report."* The table shows 3.00, **2.40** and 1.80 for the three alternatives; 2.40 is the middle one ("alternative II"), the one we use.

Important detail: the Trustees' "low-cost" and "high-cost" labels describe the **trust fund's** health, not low and high inflation. We use only the middle assumption. We use no second inflation path.

The same document explains why it picks 2.40: the CPI-W averaged 2.20 % a year from 1990 to 2019, 2.96 % from 1979 to 2019 and 3.62 % from 1969 to 2019. It judges the long periods too high (they contain years of very high inflation), and 1990 to 2019 a little low (it contains an unusual calm), so it chooses a value between.

### 3.3 PERSISTENCE = 0.65 (fitted from history)

Idea: look at every year since 1915. When inflation was a bit above its normal level one year, how much of that extra showed up the next year?

- Take the CPI-W change from each December to the next December, 1914 to 2025 (111 pairs of consecutive years).
- Fit the straight line: this year's rate = a + ρ × last year's rate (called a first-order autoregression, or AR(1)).
- Result: **ρ = 0.6505**, which we round to **0.65**. The script re-checks that the fit still rounds to 0.65.

In plain words: about two thirds of any inflation surprise lingers into the next year, and the rest disappears. The "half-life" (time for a surprise to halve) is ln(0.5) ÷ ln(0.65) ≈ **1.6 years**.

Caution: this number depends on the history window. From 1960 the fit gives about 0.70; from 1985 about 0.24, because inflation was held low and steady in those decades. We tested this: the choice between 0.65 and 0.24 changes the price level after 40 years by about 2 % (×2.65 against ×2.59). The long-run level matters far more than the speed.

---

## 4. The result

| After (years) | Approx. calendar year | Rate that year | Price level at end | Meaning |
|---|---|---|---|---|
| 1 | 2027 | 3.39 % | 1.034 | $100 of goods today costs $103.39 |
| 5 | 2031 | 2.58 % | 1.154 | |
| 10 | 2036 | 2.42 % | 1.303 | $100 → $130 |
| 20 | 2046 | 2.40 % | 1.652 | |
| 30 | 2056 | 2.40 % | 2.094 | $100 → $209 |
| 40 | 2066 | 2.40 % | 2.655 | |
| 60 | 2086 | 2.40 % | 4.266 | |
| 74 | 2100 | 2.40 % | 5.946 | $100 → $595 |

Averages along the path (geometric): next 5 years 2.90 %, next 10 years 2.68 %, next 30 years 2.49 %, all 74 years 2.44 %.

**Year labels are approximate.** Projection year 1 means "the first twelve months after the valuation date (7 Nov 2026)", which is mostly 2027. The ladder starts at 1.00 on the valuation date.

**Why 74 years?** It stops at 2100, the end of the Trustees' own projection window. That covers a person aged 26 today living to 100.

---

## 5. How the projection engine should use it

All of these use the single path and nothing else:

1. **Spending (the income need).** The persona states it in today's dollars. In year *n*, spending in future dollars = today's need × `price_level_start_of_year`.
2. **Social Security.** Its yearly raise (COLA) follows the same CPI-W path.
3. **Returns.** Take each historical return, remove the inflation of its own period (this gives a *real* return), draw many futures from those real returns, then add this path back: nominal return = (1 + real return) × (1 + path rate) − 1. Every simulated future then keeps the market's real risk and uses the same inflation line, so nothing is mismatched.
4. **Tax thresholds are not raised by the path.** They stay at today's amounts, as the organisers said (project decision, 16 Nov 2026). This costs some accuracy in later years, because incomes in future dollars drift into higher brackets. That effect is larger than the choice of inflation path and belongs in the stated limitations.
5. **Money fixed in dollars** (a pension or annuity with no raise) is not escalated, so it loses buying power at the rate of this path.
6. The answer to quote is: **"the probability that the money lasts, if inflation follows this base path."**

---

## 6. Checks and what they say

**Against the market.** The bond market's expected inflation (breakevens from Treasury inflation-protected bonds, 6 Nov 2026): 5-year **2.29 %**, 10-year **2.23 %**. Our path averages 2.90 % over five years and 2.68 % over ten. So our path is about 0.6 points above the market over five years and 0.45 over ten. That is information, not an error: our start is a measured, recent, higher number, and breakevens also contain a risk premium that we cannot separate. By about year 20 the path is flat at 2.40 %, close to the market's 10-year figure.

**Against the Trustees' own near-term path.** A teammate's file (not verified against the report) lists the Trustees' near-term rates as 2.62 % for 2026, 2.46 % for 2027 and 2.40 % afterwards. We did not use those: our start is the latest measured rate, which has run higher. We tested how much the choice matters: with $100,000 kept just to match prices, the two paths end about 2.75 % apart in nominal dollars; and in a real-returns simulation (60/40 portfolio, frozen tax thresholds) the probability that money lasts differed by at most 0.3 percentage points at ages 70 to 100.

**Reproducibility.** `build_inflation_path.py` recomputes the 3.93 % and the 0.65 from the data and stops with an error if they change. Inputs and their SHA-256:

| Input | Where | SHA-256 |
|---|---|---|
| Monthly BLS CPI-W series (`CWUR0000SA0`) | `ASSET_DATA_COMPILED/12_Cross_cutting_inflation_and_reference/index_series/cpi_inflation__loop_verified_laptop2/B0104__V-CPI-R1__cpi_fred_series.csv` | `b2b596e3abff5badf6b30052f81cf480f3281cc117b5ddab2468d262e19b7f12` |
| SSA long-range economic assumptions (PDF) | `TAX_UPDATE_2026-11-14/tax/workers/B0934/raw/ssa.gov/` | `d9e5d05f016784b6e318d9632666663ace435d1d44f484858aae3c678e35161d` |
| Breakevens (latest observation) | `ASSET_DATA_FINAL.zip`, `04_TIPS/series.csv` | zip: `2c4e37a1501a2328bbdefb082e24d9ae0cd1b8a1e9d5dc2393d48ba5b0a1fa16` |
| **The CSV itself** | this folder | `1181a959054aff143cd4b98087e75bf27e0b1d599a989c6aab41a597c4911eb3` |

---

## 7. The three price indexes, in plain words

| Index | Who it covers | Where it is used |
|---|---|---|
| **CPI-U** | all urban households (the headline number) | Treasury inflation-protected bonds; the general cost of living |
| **CPI-W** | urban wage earners and clerical workers, a narrower group | Social Security's yearly raise; the Trustees' projection |
| **Chained CPI** | adjusts for people switching to cheaper goods | an alternative measure; which index a given law uses has to be checked in that law |

This path is in **CPI-W**, because that is the index the Trustees project to 2100. In our own data from 1990 to 2025, CPI-U averaged 2.67 % a year and CPI-W 2.64 %: a difference of 0.03 points. Chained CPI ran about 0.28 points below CPI-U (2000 to 2024). So using CPI-W as the one path for everything costs very little.

---

## 8. Limits and honest caveats

- **It is an assumption, not a prediction.** "Most likely" cannot be proven. It is the central line, written down as the organisers require.
- **The long-run 2.40 % rests on the Trustees' judgement.** Our own history gives different averages depending on the window: about 2.7 % (since 1985), 3.3 % (since 1915), 3.7 % (since 1960). The market's 10-year expectation is 2.23 %. Everything after the first few years is the Trustees' number.
- **The path has no shocks.** Real inflation jumps around. The single line cannot show an inflation spike. The answers therefore describe the world where inflation follows this line.
- **The start rate is one reading.** It could be a few tenths different if taken over another window (the six-month annualised rate to October 2026 is 3.1 % on the seasonally adjusted CPI-U). The October 2025 observation is blank in our files, which is why September is used.
- **The persistence is window-dependent** (0.65 over 1915 to 2025; 0.24 from 1985). Its effect over decades is small, as shown above.
- **SSA uses an "adjusted" CPI-W** for history (corrected for past changes in how BLS measures prices). Our measured start uses the published series, as we hold it.
- **Tax thresholds are frozen** by decision, so the path does not raise them (section 5, item 4).

---

## 9. If something changes

- **A new Trustees Report** (they come out yearly): re-fetch the assumptions document, update LONG_RUN, and rerun the script.
- **New CPI data:** update START to the latest twelve-month change, refit PERSISTENCE, rerun. The script stops if the rounded values no longer match the numbers it was told to expect, so you will notice.
- **A client's own view:** the persona field `profile.client_inflation_rate` lets a client override the default.

---

## 10. The maths, collected in one place

```
Inputs        START = 3.93 (%),  LONG_RUN = 2.40 (%),  ρ = 0.65

Rate          r(n) = LONG_RUN + (START − LONG_RUN) · ρ^n          n = 1 … 74
Price level   P(0) = 1,   P(n) = P(n−1) · (1 + r(n)/100)
Spending      S_nominal(n) = S_today · P(n−1)                      (start of year n)
Return        (1 + R_nominal) = (1 + R_real) · (1 + r(n)/100)
Half-life     ln(0.5) / ln(ρ) ≈ 1.6 years
START         = CPI-W(Sep 2026) / CPI-W(Sep 2025) − 1 = 330.654 / 318.139 − 1 = 3.93 %
ρ             = slope of the line "rate this year" on "rate last year", December-to-December CPI-W, 1915-2025 (n = 111) = 0.6505
```

# Methods and papers by asset class: research, feasibility and plan (18 Nov 2026)

**Scope you set:** every market class of `PRICE_MODEL_SPEC.md`; data from `ASSET_DATA_V2` only, daily wherever it exists; no package installs (numpy and scipy). Web search was approved for every class in standard mode (about 20 searches, 18 Nov); nothing was opened in full.

**Provenance tags.** `[W]` found by web search on 18 Nov (search-result snippets only; verify before citing). `[ctx]` named in `PRICE_MODEL_FULL_CONTEXT_2026-11-17.md`. `[repo]` one of the three repo papers. `[lab]` already built and tested in this lab (`RESULTS_DAILY_*.md`). **Data feasibility:** `Y` runs on our daily data now; `Y-weak` runs but the data cannot test it well; `N` needs data we do not hold (listed in section 15; not implemented).
**Test column:** `done` tested in the earlier daily run; `new` to be implemented and compared in stage 3 (this turn); `skip` not feasible or not worth building (reason given).

---

## 1. Shares: `us_large_cap`, `us_growth_nasdaq`, `us_total_mid_small` (and the same toolbox for `international_equity` and `real_estate_listed` return series)

| # | Method | What it adds | Sources | Feasible | Test |
|---|---|---|---|---|---|
| 1.1 | Independent normal / Student-t returns | baseline; fat tails | `[repo]` Cooley et al. 2003; `[ctx]` Cont stylised facts | Y | done |
| 1.2 | GARCH(1,1) with Student-t shocks | volatility clustering | `[ctx]` general GARCH literature; `[lab]` | Y | done (best in 10 of 11 classes) |
| 1.3 | **GJR-GARCH-t** (leverage: bad days raise next-day swing more) | asymmetry | `[W]` comparisons of EGARCH, GJR and GARCH on indices find asymmetric models often win but the winner varies by market and period: [Tel Aviv indices](https://tzin.bgu.ac.il/~shalit/Publications/Garch_ApplFinEcon2.pdf), [EUR thesis](https://thesis.eur.nl/pub/59759/Thesis-Misha-Dol-final-version.pdf), [EUR EI2010-57](https://repub.eur.nl/pub/20940/EI2010-57.pdf) | Y | new |
| 1.4 | **EGARCH-t** (log variance, leverage, no sign limits) | asymmetry, positive-variance guarantee | `[W]` same papers; EGARCH with Student-t reported as the most suitable specification in a 2025 emerging-market study | Y | new |
| 1.5 | **GARCH with Hansen skewed-t shocks** | skewness of daily returns | `[W]` [Hansen (1994) skewed t and variants](https://centaur.reading.ac.uk/20558/1/20558.pdf), [Zhu-Galbraith asymmetric t](https://depot.erudit.org/dspace/bitstream/003074dd/1/2009s-24.pdf) | Y | new |
| 1.6 | **Filtered historical simulation (FHS)**: GARCH volatility times resampled standardised residuals | realistic tails without a formula; keeps real shock shape | `[W]` [Barone-Adesi, Giannopoulos, Vosper (1999)](https://ideas.repec.org/a/wly/jfutmk/v19y1999i5p583-602.html), [overview](https://filteredhistoricalsimulation.com/) | Y | new |
| 1.7 | **HAR-type variance** (next-day variance from daily, weekly and monthly averages of past squared returns) | long memory of volatility, with three parameters, by OLS | `[W]` [Corsi (2009)](https://statmath.wu.ac.at/~hauser/LVs/FinEtricsQF/References/Corsi2009JFinEtrics_LMmodelRealizedVola.pdf), [Corsi-Audrino-Renò handbook chapter](https://openaccess.city.ac.uk/id/eprint/4438/5/CorsiAudrinoReno_Handbook_sub2011.pdf). The paper uses intraday realised variance; we have only daily returns, so squared daily returns stand in (noisier) | Y-weak | new |
| 1.8 | **EWMA variance (RiskMetrics) with Student-t shocks** | zero-fit-parameter benchmark | `[ctx]` Engle; standard practice | Y | new |
| 1.9 | Two-state Markov-switching volatility | calm and crisis states | `[ctx]` Hamilton 1989 (not downloaded), Ang-Bekaert; `[lab]` | Y | done (second best on equity funds) |
| 1.10 | Stationary bootstrap / kernel density of past days | real tails and clustering by construction | `[ctx]` Politis-Romano 1994; `[repo]` Cogneau-Zakamulin 2012 | Y | done |
| 1.11 | Long-run mean and premium: borrowed averages, shrunk for survivorship | the level, not the risk | `[ctx]` Dimson-Marsh-Staunton Yearbook, Jordà et al. 2019, Jorion-Goetzmann 1999; `[repo]` Goyal-Welch 2008; `[W]` [UBS Yearbook 2025 summary: 5.2% real for world equities over 125 years](https://www.wealthbriefing.com/html/article.php/equities-have-beaten-bonds-since-1900--ubs-yearbook-) | N for levels (no long daily history; Shiller monthly covers US shares only) | skip: stays RE-36 |
| 1.12 | Stochastic volatility, jump-diffusion, realised-range volatility from high and low prices | extra realism | `[W]` HAR review notes leverage and jump extensions; ETF files hold open, high, low only for some products | Y-weak | skip: needs intraday or complete OHLC; not uniformly in our data |

## 2. `international_equity`
Same toolbox as section 1 (the representative fund is VXUS, a US-listed fund, so it trades on US hours). Extra ideas: crisis state with higher correlation to US shares `[W]` [Ang-Bekaert regime evidence, NBER](https://www.nber.org/papers/w10080.pdf) and [regime switching, asymmetric correlation and international portfolio choice](https://inderscience.com/filter.php?aid=39328): correlation rises in bear states for developed markets, more weakly for emerging markets; currency risk `[ctx]` Meese-Rogoff, Campbell et al. 2010 (we hold UUP and UDN; skip). Long-run mean: `[W]` Dimson et al. 2006 and the UBS yearbook summary: developed markets 8.5% against emerging 6.9% nominal since 1900 (secondary summary). **Test:** done for return shape; correlation regimes via section 12.

## 3. `individual_stock` (494 stocks)
| # | Method | Sources | Feasible | Test |
|---|---|---|---|---|
| 3.1 | Market model plus company shock (Method B): per-stock beta and shock size | `[ctx]` Campbell-Lettau-Malkiel-Xu 2001, Fama-French 2004, Bessembinder 2018; `[lab]` | Y | done (Student-t shock best) |
| 3.2 | **Time-varying company shock size** (EWMA or GARCH on residuals) | `[W]` idiosyncratic volatility is highly time-varying and HAR, EGARCH and ARFIMA forecasts have been compared, no consensus model: [RQFA 2024](https://link.springer.com/content/pdf/10.1007/s11156-024-01279-z.pdf) (HAR best there), [JFQA 2025](https://jfqa.org/wp-content/uploads/2025/01/25046_Idiosyncratic-Volatility.pdf), [MDPI Risks 2018](https://www.mdpi.com/2227-9091/6/4/124) | Y | new |
| 3.3 | **Market part with its own GARCH variance** (beta squared times conditional market variance plus shock) | `[W]` JFQA 2025 pairs market-model residual volatility with DCC for time-varying stock-market covariance | Y | new |
| 3.4 | Shock shape: Student-t with 4, 5, 6 or 8 degrees of freedom | `[lab]` | Y | new |
| 3.5 | Time-varying beta | `[W]` [NBER w22016](https://www.nber.org/system/files/working_papers/w22016/revisions/w22016.rev1.pdf) | Y-weak (beta moves, half-to-half correlation 0.41 in monthly work) | skip: needs rolling-window beta; low gain in earlier monthly shrinkage test |
| 3.6 | Sector effects, failure and delisting risk, alpha | context file section 9 | N (no sector table in the data; no failure data) | skip |

## 4. `real_estate_listed`
Return-shape toolbox of section 1 (done; GARCH-t best). Real-estate specific: regime switching in REIT returns and volatility `[W]` [Chen and Shen (2012), unobserved-component Markov switching](https://ideas.repec.org/a/eee/ecmode/v29y2012i2p291-298.html); [Akimov and Stevenson (2013)](https://cumincades.scix.net/pdfs/eres2013_346.content.pdf) two regimes (high return and low volatility against low return and high volatility); [Cotter and Stevenson, multivariate daily REIT volatility](https://arxiv.org/pdf/1103.5660). `[ctx]` Case-Guidolin-Yildirim 2013, Wilson et al. 2004. Feasible `Y` (regime 1.9). Long-run average: `[W]` Nareit nominal 9.09% for 1972 to 2024 in one fact sheet; no real figure found; `N`.

## 5. `bonds_nominal` (28 bond funds, Treasury par yield curve)
| # | Method | Sources | Feasible | Test |
|---|---|---|---|---|
| 5.1 | Return-shape toolbox (GARCH-t etc.) | `[lab]` | Y | done; GJR, EGARCH, skew-t, FHS, HAR new |
| 5.2 | **Return = carry − duration × yield change**, with yield change from a rate model | `[W]` [duration approximation and convexity](https://fidelity.com/learning-center/investment-products/fixed-income-bonds/duration), [Johansson (MPRA)](https://mpra.ub.uni-muenchen.de/92607/1/MPRA_paper_92607.pdf) adds passage of time; parallel-shift caveat [Morningstar](https://morningstar.co.uk/uk/news/107613/bond-fund-duration-an-art-not-a-science.aspx) | Y (fund duration estimated by regression on 10-year yield changes) | new (as part of the rate comparison) |
| 5.3 | **Dynamic Nelson-Siegel (Diebold-Li) factors** (level, slope, curvature) used to predict yield changes | `[W]` [Diebold and Li (2006), NBER w10048](https://nber.org/papers/w10048); arbitrage-free extension [Christensen-Diebold-Rudebusch](https://www.frbsf.org/wp-content/uploads/wp08-07bk.pdf) | Y (12 daily par yields) | new (direct regression of future yield change on current factors) |
| 5.4 | Rate models: random walk, Vasicek, CIR, level-scaled swing | `[ctx]` Chan et al. 1992; `[lab]` | Y | done |
| 5.5 | GARCH on yield changes | standard | Y | new |
| 5.6 | Stock-bond correlation that switches with inflation or stress | `[W]` [Capital Group note](https://www.capitalgroup.com/institutional/insights/articles/inflation-asset-allocation.html): correlation turns positive when trend inflation is high (about 4%); [Wharton pension chapter](https://pensionresearchcouncil.wharton.upenn.edu/wp-content/uploads/2016/09/Chapter-3.pdf) tests several stock-bond correlation processes; `[ctx]` Campbell-Sunderam-Viceira | Y-weak (one decade; inflation path is the team's fixed Path A, not data) | new in section 12 as a stress-switch covariance |
| 5.7 | Credit spread and default clusters (corporate, high yield), municipal tax-exempt yields | `[ctx]` Giesecke et al. 2011, Ang-Bhansali-Xing 2010 | Y-weak (2 to 4 products per sub-type, no spread series) | skip |

## 6. `tips`
Return-shape toolbox (done). Rate side: real yield random walk (done), liquidity premium and breakeven decomposition `[W]` [D'Amico-Kim-Wei (2010)](https://www.federalreserve.gov/pubs/feds/2010/201019/201019abs.html): the liquidity premium explains over 40% of breakeven variation; [Christensen and co-authors, NBER w16892](https://www.nber.org/system/files/working_papers/w16892/revisions/w16892.rev2.pdf): about 40 to 70 basis points in normal times, larger in 2008 and the early years; [NY Fed SR570](https://www.newyorkfed.org/research/staff_reports/sr570.pdf): breakeven decomposition. Feasible `Y-weak` (we hold real yields and breakevens daily but not a liquidity series or survey data); `N` for the affine liquidity model. Tested: DNS factors on the real curve (5.3 applied to the 5 to 30 year real yields) as a new item.

## 7. `cash_and_t_bills`
| # | Method | Sources | Feasible | Test |
|---|---|---|---|---|
| 7.1 | Bootstrap, GARCH, AR(1) on the return | `[lab]` | Y | done (bootstrap best, none tail-calibrated) |
| 7.2 | **Return = accrual at the bill rate**, with the rate as a random walk, Vasicek or CIR | `[ctx]` Chan et al. 1992; Vasicek and CIR background `[W]` earlier gap search; the team's finding that cash returns carry over (RE-61) | Y | new (rate-driven cash return model) |
| 7.3 | Zero-lower-bound state (rate pinned near zero with an exit intensity), shadow rate, regime switching at the bound | `[W]` [Christensen, FRBSF WP 2013-34](https://www.frbsf.org/wp-content/uploads/wp2013-34.pdf), [Andreasen-Jørgensen-Meldrum](https://repec.econ.au.dk/repec/creates/rp/19/rp19_10.pdf), [BIS WP 703](https://www.bis.org/publ/work703.pdf), [NBER w25180](https://www.nber.org/papers/w25180.pdf) | Y-weak (one zero-bound episode in 2020 to 2021) | new as a two-regime swing (below and above a rate threshold) |

## 8. `bank_deposit_cd`
FDIC national rate series (savings, money market, CD terms), published at about biweekly dates. Methods `[W]`: asymmetric partial adjustment to the Treasury bill rate (rigid when rates rise, flexible when they fall) [FEDS 2000-53](https://webarchive.library.unt.edu/eot2008/20081102191218/http:/federalreserve.gov/pubs/feds/2000/200053/200053pap.pdf); asymmetric euro-area deposit pricing [ECB WP 2896](https://www.ecb.europa.eu//pub/pdf/scpwps/ecb.wp2896~92bba6983d.en.pdf); declining pass-through since the crisis [QED WP 1352](https://www.econ.queensu.ca/sites/econ.queensu.ca/files/qed_wp_1352.pdf); `[ctx]` Driscoll-Judson 2013. Feasible `Y-weak` (about 150 scored changes). Tested: random walk, Vasicek, CIR, level-scaled, symmetric partial adjustment (done); **asymmetric partial adjustment (new)**.

## 9. `balanced_target_date`
Build from components. `[W]` Sharpe's returns-based style analysis: regress a fund on index returns with non-negative weights summing to one, [overview](https://en.wikipedia.org/wiki/Returns-based_style_analysis) (36 or more monthly points suggested; we have 2,500 daily). Glide-path context from the earlier gap search (Vanguard, Waterloo, PIMCO, EBRI). Tested: fixed 60/40, direct, regression weights (done); **constrained (Sharpe) weights new**. Feasible `Y`.

## 10. `gold_and_commodities`
Return-shape toolbox (done; GARCH-t best, no strategy tail-calibrated). `[W]` Gold volatility: asymmetry, extreme events and jumps help forecasts in a GARCH-MIDAS setting [Li et al. 2021](https://ideas.repec.org:443/a/wly/jforec/v40y2021i8p1501-1523.html); GJR and EGARCH with Student-t or GED errors, with positive returns raising next-day volatility more than negative ones [Raza et al. 2025](https://www.aimspress.com/aimspress-data/qfe/2026/2/PDF/QFE-10-02-009.pdf). `[ctx]` Erb-Harvey 2013, Baur-Lucey 2010, Gorton-Rouwenhorst. So GJR-t, EGARCH-t (note: gold's leverage sign is reversed), skew-t and FHS are the new candidates. GARCH-MIDAS and jump components need macro or intraday inputs: `N`.

## 11. `crypto`
Return-shape toolbox (done). `[W]` Regime-switching and component GARCH beat plain GARCH for BTC and ETH [MS-GARCH study, MRUni Intellectual Economics](https://ojs.mruni.eu/ojs/intellectual-economics/article/view/8889); Markov-switching volatility and GARCH extensions [Emerald chapter](https://www.emerald.com/insight/content/doi/10.1108/S1569-376720190000020020); two-state MS-AR-GJR-GARCH with skewed-t reported as best by Ardia et al. (2019) per a secondary source; jumps and stochastic volatility [SV with jumps](https://arxiv.org/pdf/2512.20190); no one model fits all coins [Guelph WP 2022-02](https://www.uoguelph.ca/economics/repec/workingpapers/2022/2022-02.pdf). `[ctx]` Liu-Tsyvinski 2021, Katsiampa 2017. Candidates: GJR-t, EGARCH-t, skew-t, FHS (new); regime switching (done). The bitcoin series choice (RE-120) is still open.

## 12. Dependence between classes (a model component, not a class)
`[W]` Engle-Ledoit-Wolf (2019): DCC with nonlinear shrinkage of the correlation target [JBES](https://www.uzh.ch/cmsssl/econ/dam/jcr:28fa9939-753e-4f5c-932d-945872f30cfd/jbes_2019.pdf); factor-augmented DCC [arXiv 2303.16151](https://arxiv.org/pdf/2303.16151); shrinkage and factor models help large covariance forecasts. `[ctx]` Engle DCC, Ang-Bekaert. Candidates: EWMA at several decays (decay 0.97 won; 0.94 lost; **0.98, 0.99 new**), DCC (done, retained), **EWMA variances with a constant correlation (new)**, **principal-component factor covariance with 1 to 3 factors plus diagonal (new)**, **stress-switch covariance: calm or turbulent covariance chosen by trailing market volatility (new; the stock-bond regime idea)**. Skip: nonlinear shrinkage (no installed routine; heavy to write) and composite-likelihood DCC (needed only for large dimension; ours is 11).

## 13. Scenario-level ideas (apply after the class models)
Mean uncertainty per path (Pástor-Stambaugh, Barberis; `[ctx]`), regime-dependent inflation link `[W]` Capital Group (cash yields and inflation move with the regime), whole-system generators (Wilkie, Bégin; `[ctx]`). These need the team's long-run averages and inflation decisions (RE-36, O-16, RE-100), not our daily data; they are `N` for this comparison and listed for Package B and C.

## 14. Annuity
Not a market class. Pricing references only: Poterba-Solomon (NBER w28557) and Center for Retirement Research, from the earlier gap search. No model.

## 15. What our data cannot run (excluded)
Long daily history of any class (only Shiller monthly for US shares and bonds); intraday returns for realised-volatility models; sector and fundamentals for stocks; survey inflation forecasts, liquidity factors and macro series for TIPS, MIDAS and affine term-structure models; fund holdings for exact balanced-fund splits; failure and delisting data.

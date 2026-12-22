# Validation report

Generated 2026-11-30 by `python -m annuity_synth validate` on data root `_final_data` (curves 2016-11-10 to 2026-11-06). **88 of 88 checks pass.** Every check is a property that must hold for any input; the inputs (dates, records, clients) are the ones found in the data.

| Result | Check | Detail |
|---|---|---|
| PASS | mortality population/male reproduces its two targets | e65 18.090, e85 6.000 |
| PASS | q(x) strictly rises from 30 to 104 (population/male) |  |
| PASS | mortality population/female reproduces its two targets | e65 20.700, e85 7.050 |
| PASS | q(x) strictly rises from 30 to 104 (population/female) |  |
| PASS | mortality annuitant/male reproduces its two targets | e65 21.000, e85 7.300 |
| PASS | q(x) strictly rises from 30 to 104 (annuitant/male) |  |
| PASS | mortality annuitant/female reproduces its two targets | e65 23.200, e85 8.500 |
| PASS | q(x) strictly rises from 30 to 104 (annuitant/female) |  |
| PASS | unisex between female and male (population) |  |
| PASS | unisex between female and male (annuitant) |  |
| PASS | cohort life expectancy exceeds period (improvement), every sex at 65 |  |
| PASS | annuitant outlives population at every age 40-95 (unisex) |  |
| PASS | every persona record found gets a horizon (short <= base <= long, above its age) and checkpoints ending at the horizon | 654 records in 5 files, 0 failures |
| PASS | an impaired-health flag never lengthens the horizon (ages 50-90) |  |
| PASS | a couple's horizon is never earlier than the single primary's (ages 50-90, gaps -10..+10) |  |
| PASS | lifetime success: 1 when money never runs out, 0 when it runs out at once, monotone in between |  |
| PASS | [2016-11-10] payout rises with age, every sex |  |
| PASS | [2016-11-10] female < unisex < male at every age |  |
| PASS | [2016-11-10] low < base < high band (65 unisex) |  |
| PASS | [2016-11-10] guarantees and COLAs lower the payout (65 unisex) |  |
| PASS | [2016-11-10] joint 100% < joint 50% and joint 100% < single (65/65) |  |
| PASS | [2016-11-10] deferred payout rises with deferral; return of premium lowers it (60) |  |
| PASS | [2016-11-10] renewal rate >= guaranteed minimum; low <= base <= high |  |
| PASS | [2020-08-04] payout rises with age, every sex |  |
| PASS | [2020-08-04] female < unisex < male at every age |  |
| PASS | [2020-08-04] low < base < high band (65 unisex) |  |
| PASS | [2020-08-04] guarantees and COLAs lower the payout (65 unisex) |  |
| PASS | [2020-08-04] joint 100% < joint 50% and joint 100% < single (65/65) |  |
| PASS | [2020-08-04] deferred payout rises with deferral; return of premium lowers it (60) |  |
| PASS | [2020-08-04] FIA_CAP_1Y: terms within bounds | cap 0.02011954259868986, participation 1.0, spread None |
| PASS | [2020-08-04] FIA_PARTICIPATION_1Y: terms within bounds | cap None, participation 0.060465975787212786, spread None |
| PASS | [2020-08-04] FIA_SPREAD_1Y: terms within bounds | cap None, participation 1.0, spread 0.8300628860960294 |
| PASS | [2020-08-04] FIA_BONUS5_CAP_1Y: terms within bounds | cap 0.00749747525443743, participation 1.0, spread None |
| PASS | [2020-08-04] RILA_BUFFER10_1Y: terms within bounds | cap 0.4491409134414184, participation 1.0, spread None |
| PASS | [2020-08-04] RILA_BUFFER20_1Y: terms within bounds | cap 0.1961175631990222, participation 1.0, spread None |
| PASS | [2020-08-04] RILA_FLOOR10_1Y: terms within bounds | cap 0.1473518032159848, participation 1.0, spread None |
| PASS | [2020-08-04] RILA_BUFFER10_6Y: terms within bounds | cap None, participation 1.2144208114673256, spread None |
| PASS | [2020-08-04] RILA_BUFFER20_6Y: terms within bounds | cap None, participation 0.9903484128175744, spread None |
| PASS | [2020-08-04] deeper buffer buys a lower cap |  |
| PASS | [2020-08-04] a premium bonus costs cap |  |
| PASS | [2020-08-04] renewal rate >= guaranteed minimum; low <= base <= high |  |
| PASS | [2026-10-05] payout rises with age, every sex |  |
| PASS | [2026-10-05] female < unisex < male at every age |  |
| PASS | [2026-10-05] low < base < high band (65 unisex) |  |
| PASS | [2026-10-05] guarantees and COLAs lower the payout (65 unisex) |  |
| PASS | [2026-10-05] joint 100% < joint 50% and joint 100% < single (65/65) |  |
| PASS | [2026-10-05] deferred payout rises with deferral; return of premium lowers it (60) |  |
| PASS | [2026-10-05] FIA_CAP_1Y: terms within bounds | cap 0.09351690149772236, participation 1.0, spread None |
| PASS | [2026-10-05] FIA_PARTICIPATION_1Y: terms within bounds | cap None, participation 0.5175500215919866, spread None |
| PASS | [2026-10-05] FIA_SPREAD_1Y: terms within bounds | cap None, participation 1.0, spread 0.08523393003917616 |
| PASS | [2026-10-05] FIA_BONUS5_CAP_1Y: terms within bounds | cap 0.07838774315804324, participation 1.0, spread None |
| PASS | [2026-10-05] RILA_BUFFER10_1Y: terms within bounds | cap 0.13799052018694624, participation 1.0, spread None |
| PASS | [2026-10-05] RILA_BUFFER20_1Y: terms within bounds | cap 0.09715895543597226, participation 1.0, spread None |
| PASS | [2026-10-05] RILA_FLOOR10_1Y: terms within bounds | cap 0.14926198100429255, participation 1.0, spread None |
| PASS | [2026-10-05] RILA_BUFFER10_6Y: terms within bounds | cap 1.5082265419368048, participation 1.0, spread None |
| PASS | [2026-10-05] RILA_BUFFER20_6Y: terms within bounds | cap 1.0582909998614922, participation 1.0, spread None |
| PASS | [2026-10-05] deeper buffer buys a lower cap |  |
| PASS | [2026-10-05] a premium bonus costs cap |  |
| PASS | [2026-10-05] renewal rate >= guaranteed minimum; low <= base <= high |  |
| PASS | [2026-11-06] payout rises with age, every sex |  |
| PASS | [2026-11-06] female < unisex < male at every age |  |
| PASS | [2026-11-06] low < base < high band (65 unisex) |  |
| PASS | [2026-11-06] guarantees and COLAs lower the payout (65 unisex) |  |
| PASS | [2026-11-06] joint 100% < joint 50% and joint 100% < single (65/65) |  |
| PASS | [2026-11-06] deferred payout rises with deferral; return of premium lowers it (60) |  |
| PASS | [2026-11-06] FIA_CAP_1Y: terms within bounds | cap 0.08214103628269272, participation 1.0, spread None |
| PASS | [2026-11-06] FIA_PARTICIPATION_1Y: terms within bounds | cap None, participation 0.4569104704667351, spread None |
| PASS | [2026-11-06] FIA_SPREAD_1Y: terms within bounds | cap None, participation 1.0, spread 0.10324769426250804 |
| PASS | [2026-11-06] FIA_BONUS5_CAP_1Y: terms within bounds | cap 0.06797572170533311, participation 1.0, spread None |
| PASS | [2026-11-06] RILA_BUFFER10_1Y: terms within bounds | cap 0.13061958867920603, participation 1.0, spread None |
| PASS | [2026-11-06] RILA_BUFFER20_1Y: terms within bounds | cap 0.08809775865411931, participation 1.0, spread None |
| PASS | [2026-11-06] RILA_FLOOR10_1Y: terms within bounds | cap 0.15002448166584895, participation 1.0, spread None |
| PASS | [2026-11-06] RILA_BUFFER10_6Y: terms within bounds | cap 1.4551987727610585, participation 1.0, spread None |
| PASS | [2026-11-06] RILA_BUFFER20_6Y: terms within bounds | cap 0.9813074530969107, participation 1.0, spread None |
| PASS | [2026-11-06] deeper buffer buys a lower cap |  |
| PASS | [2026-11-06] a premium bonus costs cap |  |
| PASS | [2026-11-06] renewal rate >= guaranteed minimum; low <= base <= high |  |
| PASS | payout rate higher on the highest-rate date than on the lowest-rate date (65 unisex) | 2020-08-04 vs 2026-10-05 |
| PASS | FIA cap higher on the highest-rate date than on the lowest-rate date | 0.0201 vs 0.0935 |
| PASS | [review] life-only payout at 65 on 2026-11-06 inside the plausibility bounds | male 0.0829, female 0.0787 |
| PASS | every completed term's credit respects its floor and cap (all strategies, all months) | 744 terms, 0 violations |
| PASS | MVA is negative exactly when today's rate plus k exceeds the issue rate (random contracts) | 200 contracts |
| PASS | every VA proxy ticker has prices in the asset data | {} |
| PASS | every VA proxy ticker has an expense ratio in the cost data |  |
| PASS | GLWB variable: withdrawal rate never falls with age; joint below single |  |
| PASS | GLWB indexed: withdrawal rate never falls with age; joint below single |  |
| PASS | every test case applied to every eligible client passes the CI schema and rules | 771 pass, 0 fail, 93 not applicable (case needs a spouse); first failures: [] |
| PASS | complete_contract returns terms for every generated test contract | 113 contracts, 0 errors |

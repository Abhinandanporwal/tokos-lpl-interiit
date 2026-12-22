

## 17 Nov 2026 additions (D146, D148)
| File | What | Source rows |
|---|---|---|
| `tax_params_2026_mfs_lived_apart.csv` | Social Security base amounts 25,000 / 34,000 for a married-separate filer who lived apart all year | final tax package rows E013157 (LAW-04) and E011288 (FED-07) |
| `rmd_single_life.csv` | Single Life Table (26 CFR 1.401(a)(9)-9 Table 1), 121 ages, year 2026, tier 1 | RET-02 rows `single_life_expectancy_age_N` (row ids in the file) |
| `rmd_joint_life.csv` | Joint and Last Survivor Table (Table 3), 14,632 pairs plus 9 mirrored pairs, year 2026, tier 1 | RET-02 rows `joint_last_survivor_expectancy_ages_A_B` (row ids in the file); two pairs of the package are not exactly symmetric, see `tools/freeze_rmd_tables.py` output |

Added at the user's instruction of 17 Nov 2026 (the data files of `reference/` are otherwise closed). The files are rebuilt with `tools/freeze_rmd_tables.py`.

| `local_tax_2026.csv` | local income taxes that apply to a transition's income: 92 Indiana counties (2026, tier 1), 4 Maryland counties with a flat rate (2025, tier 3), the New York City resident schedule (2025, tier 3; the middle bracket's rate is not in the package, interpolated and flagged), the Yonkers surcharge | LOC-01 rows (row ids in the file); built by `tools/freeze_local_tax.py` |
| `irmaa_2026.csv` | Part B (full coverage) and Part D income-related monthly adjustments by MAGI band, single / joint / married-separate, 2026, tier 1 | HLT-01 rows (row ids in the file); built by `tools/freeze_irmaa.py`; used only for an INFORMATION line (D151) |

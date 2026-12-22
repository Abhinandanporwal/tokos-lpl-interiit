# STANDING RULE for every zip / public copy of this project (user, 13 Nov 2026)

**Before any zip is built or shared, run the check. If it stops, the zip is not made.**

```
python -I COSTS_V2\_build\zip_stayout_check.py --write-list         (refresh ZIP_STAY_OUT_LIST.csv from source_register.csv)
python -I COSTS_V2\_build\zip_stayout_check.py --folder <folder to be zipped>
python -I COSTS_V2\_build\zip_stayout_check.py --zip <finished.zip>     (the one that counts: it reads the zip's own listing)
```
Exit code 0 = PASS, 1 = STOP (the output names the files and the reason).

## What stays out, and why
| Stays out | Why | How the check finds it |
|---|---|---|
| Every source in `source_register.csv` whose licence column says local / do not ship / not redistributed (iShares, State Street, Invesco, Binance) | their site terms limit redistribution (`Master Data/assets/AGENTS.md`) | licence column -> saved-file name AND SHA-256 (catches renamed copies) |
| Every LPL document and everything saved by hand (`sources/manual/`) | user rule, 13 Nov: LPL files stay local too, whatever the licence column says | organisation starts with "LPL" or saved file under `manual/` |
| `COSTS_V2/sources/manual/` and `COSTS_V2/sources/raw/` as folders | conservative: raw copies of any site. The numbers and exact quotes in `cost_observations.csv` are the citation; SEC files can be re-fetched from the URLs in `source_register.csv` | path rule |
| `ASSET_DATA_V2/removed_products/` (incl. the 99 MB USDN prices backup) | removed data, not part of the product | path rule |
| Any file with `BACKUP` in its name or ending `.bak` | working backups | path rule |

**A PASS from this check does NOT clear the asset-data tables or the Fidelity annuity pages for licensing**: it only keeps out the files listed above.

Hash coverage: besides the register, the check hashes EVERY file physically in `sources/manual/` and `sources/raw/` (registered or not), so a renamed copy of a reference-only file is caught too (tested 13 Nov with fs14-ria.pdf and a raw 10-K page).

## Not covered by this check (open, ask before shipping)
- The Fidelity product pages behind `ASSET_DATA_V2/10_Annuities/` (saved by hand 11 Nov): licence terms NOT checked; the user decided on 13 Nov 2026 to skip this check (stated in the limitations files).
- Data from sources limited to `local_only` in `Master Data/assets/AGENTS.md` that sit inside ASSET_DATA tables (iShares / FRED / Nasdaq data): the licensing item in the asset-data limitations list is still open.
- 13 Nov 2026: the release builder exists: `ASSET_DATA_V2/_build_v2/build_release.py`. It copies an allowlist into a release folder, zips the asset data and the cost data separately and runs this check on each finished zip as its last step (both PASS on 13 Nov). The check also has path rules for the asset side now (`pending_fills/.../raw` and `manual`, downloaded documents inside `pending_fills`).

## Proof (13 Nov)
- COSTS_V2 folder: STOP (110 files). Clean zip of three tables: PASS. Zip with renamed copies of an LPL schedule and an LPL brochure: STOP by SHA-256 (S32, S01). ASSET_DATA_V2 folder: STOP (34 files: 17 backups, 17 files in `removed_products/`).

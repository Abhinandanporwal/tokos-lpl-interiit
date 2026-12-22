# How this folder was built and how to rebuild it

All scripts are in `_build/` (Python 3, standard library only; no installs). They read the LIVE loop folder (`Master Data/tax`) and the tax team's folder (`TAX data`) and never modify them. Paths at the top of `lib_std.py` point to this PC's project root; edit `ROOT` there if the project moves.

```
cd TAX_DATA_STANDARD\_build
python build_all.py      # tables, evidence, coverage, logs, schemas, archive copies, build_stats.json   (about half a minute)
python verify_build.py   # independent checks -> verification/VERIFICATION_REPORT.md / .json              (about a minute)
python make_guide.py     # 00_TAX_DATA_GUIDE.md, every number generated from the tables
python make_zip.py       # MANIFEST.csv (size + SHA-256) and ..\TAX_DATA_STANDARD.zip, then tests the zip
```

| script | what it does |
|---|---|
| `lib_std.py` | shared helpers: paths, column list, filing-status vocabulary, unit standardisation (rates become fractions) |
| `build_loop.py` | loop records -> facts: maps `VER` records to topics, removes excluded topics, sets 2027 federal aside, keeps the newest year per fact, flags fallbacks |
| `build_taxteam.py` | the tax team's `parameters.csv` and nine state tables -> the same columns; explodes list/dict values; drops sales/use-tax and other excluded rows (logged) |
| `build_all.py` | writes all tables, evidence, coverage, catalogues, schemas, logs and the archive copies |
| `verify_build.py` | traces samples back to source records, recounts source cells, checks units, exclusions, one year per key, no year after 2026, evidence, archive |
| `make_guide.py` | writes the guide from the built tables |
| `make_zip.py` | manifest and zip |

To refresh after the loop or the tax team's files change: run the four scripts again in that order. The tables are rebuilt from scratch each time; the guide's numbers change with them.

Earlier collection scripts (Medicare, local income tax, 529/ABLE, downloads) are in `archive/earlier_scripts/`; how they were run is in `docs/RUN_GUIDE.md`.

# How to run the scripts (Windows PowerShell; Python is already installed on this PC)

All scripts are in `TAX_DATA_COMPILED\_build\`. They use only the Python standard library.

## 1. Download the listed documents (links and proof)
```
cd "<project folder>\TAX_DATA_COMPILED\_build"
python fetch_official.py
```
Reads `..\LINKS_FOR_MISSING_DATA.csv`, saves to `..\downloads\`, writes `..\downloads\DOWNLOAD_REGISTRY.csv` (time, status, bytes, SHA-256). Sites that block scripts (Michigan 403, Indiana timeout on 11 Nov) fail here: open the link in your browser and save the file into `..\downloads\manual\`. A file saved by hand is NOT yet usable as a record (see below).

## 2. Medicare 2026 records (already run on 11 Nov 2026: 150 records verified, batch B0757)
Re-running from scratch needs the loop's own tools, from `Master Data\tax\tools`:
```
python queue_ctl.py requeue --item "RETRY@HLTH@2025-2027" --note "re-run"
python queue_ctl.py assign --batch B0758 --slot 99 --items "RETRY@HLTH@2025-2027"
python fetch.py --batch B0758 --item "RETRY@HLTH@2025-2027" --url "https://www.cms.gov/newsroom/fact-sheets/2026-medicare-parts-b-premiums-deductibles" --purpose "Medicare 2026"
python ..\..\..\TAX_DATA_COMPILED\_build\extract_medicare_2026.py     (edit BATCH and the paths at the top first)
python add_records.py --batch B0758 --draft ..\workers\B0758\scratch\draft_1.json
python verify_records.py --batch B0758
python write_result.py --batch B0758 --item "RETRY@HLTH@2025-2027" --status PARTIAL --records 150 --notes "..."
python queue_ctl.py complete --batch B0758 ; python merge_logs.py
```
Do not run it again for the same facts: the records already exist.

## 2b. Local income tax records (already run 11 Nov 2026: 907 records verified, batch B0758)
`extract_local_income_tax.py` builds drafts for Ohio (813 municipalities, table as of 3/7/2025), Indiana (92 counties, notice effective Oct 1 2026, from the Internet Archive capture because in.gov timed out from this PC) and Detroit (Form 5123 for 2026). It needs the files fetched into `Master Data\tax\workers\B0758\raw` by the loop's `fetch.py` first. Do not re-run: the records exist.

## 2c. 529 / ABLE / HSA state rules (pass 1 done 11 Nov 2026: 36 records, batch B0759)
Three steps, all in `_build\`, using the loop's own tools:
```
python find_529_able_hsa_candidates.py                       # 1. leads: sentences in the official documents the loop already downloaded -> ..\COLLECT_529_ABLE_HSA\candidates.csv
(a reviewer reads the candidates and writes approved.csv: one row = one fact; see the header of collect_529_able_hsa.py)
python collect_529_able_hsa.py fetch --batch B0760 --urls sources.csv       # 2. register / download the documents (state,url per row) in a new batch
python collect_529_able_hsa.py build --batch B0760 --approved approved.csv --dry-run    # 3. checks only (quote verbatim, value in quote, file logged)
python collect_529_able_hsa.py build --batch B0760 --approved approved.csv              #    same, then add_records + verify_records
```
Then spot-check, `write_result.py` per item, `queue_ctl.py complete --batch B0760`, `merge_logs.py` (as in the loop's runbook). `make_approved_pass1.py` shows how pass 1 turned the reviewer's choices into `approved_pass1.csv` without retyping any quote.

## 3. Compare what we have with what the taxonomy needs
`need_vs_have_with_taxteam.py` does the same comparison but counts the tax team's own 2026 data too (writes `NEED_VS_HAVE_with_taxteam_state.csv` and `..._federal.csv`).
```
python need_vs_have_with_taxteam.py
```
Loop-only version:
```
python need_vs_have.py
```
Rewrites `..\NEED_VS_HAVE_state_by_topic.csv` from `Master Data\tax\verified\`.

## Limits
- Records come only through `fetch.py` (the loop's own downloader, with browser fallback). `fetch.py` has no option to read a file you saved by hand, so a hand-saved PDF cannot become a verified record unless that option is added (a tool change that needs your approval).
- A downloaded file or a number read from a web page is not a verified record. Only `verify_records.py` makes a record.

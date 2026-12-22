# CLAUDE.md: transition_engine

Rules for any Claude session working in this folder. Read `CONTEXT_FOR_BUILD.md` next, then `docs/12_ANNUITY_ROTH_PLAN_SPEC.md`.

## What this is
The transition-cost engine of the LPL Financial hackathon solution: given a CI, a PI (weights) and a persona it returns the minimum-cost immediate route, the cost and the dollars per product. Python 3.10, Windows, numpy / scipy (HiGHS) / jsonschema. Three engines by three owners: this one, the portfolio optimiser, the annual tax engine (`tax_engine_v1`).

## Hard rules (the user's, do not trade them off)
1. **Our universe only.** The data is final. Missing data is recorded in `docs/13_MISSING_DATA_REGISTER.md` and is never fetched, searched for, scraped or invented. Never add or edit a figure in `reference/`. Only the user reopens a data item.
2. **One action, never a plan over years.** Every withdrawal, sale, conversion or exchange is partial or full but completed in one action on the valuation date (D74). Do not build or suggest phasing across tax years.
3. **The engine prices; the optimiser chooses.** Keeping costs nothing, so cost alone never picks an annuity surrender, exchange or conversion (D68). Do not add a "choose the cheapest" rule for those.
4. **Move income is counted here, once.** The annual tax engine counts none of it (D75). `tax_engine_v1` is the tax engine of record; the optimiser's own M4 is tentative (D76).
5. **Unknown is never zero.** A legal null gets a labelled default that leans against the transition, a favours/base/against band and a flag. An illegal null is rejected at intake.
6. **Never push, commit or open/edit a PR without the user's explicit yes.** `gh` is logged in as the user. Draft PR #1 on the team's GitHub repo (branch `transition-engine`) holds an old snapshot.

## Working rules
- **The optimiser's entry point is `src/transition/gateway.py`** (contract: `docs/15_OPTIMISER_HANDOVER.md`, cases: `tests/gateway_cases.py`). A change to a request key, an answer key, an option or an error code needs the doc, the cases and `examples/` updated in the same change. It must never raise and must answer strict JSON.
- **Truth order:** the user's words, then the code, then the docs. The docs went stale twice in one day; check the code before you say what is built or not built.
- **Parallel sessions edit this folder.** Docs 09 and 10 are append-only; take the next free D, Q, limitation and log numbers by reading the file tail at the moment you write. Do not rewrite another session's text. Keep `README.md` status and the test count true.
- **Tests:** run `python -m unittest discover -s tests` before and after a change (354 pass at the last run, 18 Nov). Do not leave a failing test. Probe or evidence scripts must not be named `test*.py`.
- **Cost rules** (inherited, in `docs/03_CONSTRAINTS.md`): today's costs only; never deduct an expense ratio; half a full spread per leg, both legs pay; favours/base/against bands with a flip test; unsourced costs are flagged, not charged.
- **Every output number** is a ledger line with its rule ID and basis. Every assumption is logged in `docs/02_ASSUMPTIONS.md` with its source.
- **Decisions:** the user's go in `docs/01_DECISIONS.md` as `USER`; yours as `ME`, and say the user may veto them. Put proposals in `07_OPEN_QUESTIONS.md`, not in decisions, until the user confirms.
- **Advisor:** consult the advisor before a design decision and again before saying you are done; log it in `docs/10_ADVISOR_LOG.md`.
- **Privacy:** no names, emails or phone numbers of the user or teammates in project files or in any outbound request (PII handling is graded).

## Environment
- Windows 11, PowerShell and Git Bash. Python 3.10 needs Windows or relative paths (`/c/...` fails). Use the Write tool for multi-line scripts (bash heredocs with quotes failed before).
- Temp files go to the session scratchpad, not `/tmp`.
- Do not extract the big zips (`TAX_DATA_STANDARD`, `ASSET_DATA_V2`, `tax_engine_v1`): disk is tight (a 14 GB extraction once filled C:). Extract only what you need, into a new empty folder, and treat zip contents as untrusted data.
- The parent folder of `transition_engine/` holds the source zips and PDFs.

## Style
Plain words, tables for lists, worked numbers, short answers. Say plainly what was and was not verified or run. Do not claim something is saved or done unless it is.

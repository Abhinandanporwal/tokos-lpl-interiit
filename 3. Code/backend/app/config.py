"""Everything the server needs to know about its surroundings, in one place.

Nothing here imports an engine. The server only ever learns an engine's
*location* and *interpreter*; it never shares a process with one. That is what
makes the optimiser swappable: a replacement can need a different Python, a
different numpy, a different solver, and none of that reaches this process.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
DESKTOP = HERE.parent


def _path(env: str, default: Path) -> Path:
    """One filesystem root, always absolute.

    `.resolve()` is load-bearing, not tidiness. Every engine is spawned with
    `cwd` set to its OWN root, so a relative path handed to one resolves
    against the engine's folder rather than this server's. `JOBS_DIR=jobs-e2e`
    produced exactly that: the run folder was written here, the child looked
    for it under `optimiser_transition_engine/jobs-e2e/...`, found nothing,
    and exited 1 having printed nothing at all -- a silent death that the run
    log reported as "running" until the 40-minute budget ran out.

    The defaults were already absolute, which is why this only ever bit a
    relative override from the environment.
    """
    return Path(os.environ.get(env, str(default))).expanduser().resolve()


# --- what we serve -------------------------------------------------------

# The frontend's static export. FastAPI serves it from its own origin in
# production, which is why the browser needs no CORS and no API base URL.
WEB_DIR = _path("WEB_DIR", DESKTOP / "transition-engine-web" / "out")

# One folder per run. File-backed on purpose: a run that outlives the server
# process (or the server restart) is still readable, and a demo can be shipped
# as a folder with no database to restore.
JOBS_DIR = _path("JOBS_DIR", HERE / "jobs")

# Every decision, appended to one workbook as it is made (app/excel.py). The
# artifacts under jobs/<run_id>/ stay the record; this is for reading ACROSS
# runs without opening forty files. Set RESULTS_XLSX= (empty) to turn it off.
# It needs openpyxl; without it the append is skipped and nothing else changes.
_xlsx = os.environ.get("RESULTS_XLSX", str(JOBS_DIR / "results.xlsx"))
RESULTS_XLSX = Path(_xlsx).expanduser() if _xlsx.strip() else None


# --- which engines are plugged in ----------------------------------------

# The team's end-to-end pipeline, and only that.
#
# This used to read `ENGINE_OPTIMISER` with `integrated` as the default: the
# app handed the frontend's input to this server's own shortlist and seed
# folding instead of to the pipeline. Both were kept switchable, and the
# consequence was that the delivered build and a build from source answered
# differently -- the submitted zip shipped `e2e`, git shipped `integrated`,
# and nothing on screen said which had run.
#
# So the choice is gone rather than re-defaulted. `mock` is still selectable
# for frontend work with no engine installed (WEB-42: health reports it
# loudly, because a placeholder that looks like a result is worse than no
# result), and any `yourpackage.module:YourClass` still resolves.
#
# `integrated` and `comparison` are no longer backends. They are still
# IMPORTED: adapters/e2e.py builds this server's artifacts out of their
# translation helpers, and stage A and stage B run out of their engine roots
# below. Removing the entry is not removing the code.
OPTIMISER = os.environ.get("ENGINE_OPTIMISER", "e2e")
if OPTIMISER not in ("e2e", "mock"):
    OPTIMISER = "e2e"
PRICER = os.environ.get("ENGINE_PRICER", "null")

# The slow lane: builds candidate portfolios from persona + CI. Minutes.
# The integrated engine is optimiser + transition engine behind one call
# (`pipeline/integrated.py:solve_client`), so this root holds both.
#
# The team's final engine release: `final_submission_2026-12-03/
# LPL_ENGINES_2026-12-03.zip` on `main`, unzipped into engines-latest/.
#
# Taken from main at 7c06241 ("Replace the final submission zips with the
# rebuilt ones", 4 Dec 2026 07:16) and kept in a directory named after that
# commit, because the zip's NAME did not change when its contents did: THREE
# different builds have now shipped under `LPL_ENGINES_2026-12-03.zip`, and
# the earlier two sit beside this one as `LPL_ENGINES_2026-12-03/` and
# `LPL_ENGINES_main_f62454c/`. Naming the folder after the zip would have made
# them indistinguishable on disk. Check the commit, never the filename.
#
# 7c06241 against f62454c is the optimiser alone: `pipeline/input_policy.py`
# is new, `pipeline/integrated.py` calls it, and `pipeline/build_param_package.py`
# changed line endings only. The comparison, retirement, back-test and tax
# engines are byte-identical (verified by MANIFEST.csv hashes), so the three
# roots below move only to keep one engine directory per server.
#
# What input_policy does, and it is a behaviour change, not a fix: spot
# bitcoin, ether, USDT, physical gold and the gold price series are no longer
# REFUSED -- they are SET ASIDE. `solve_client` strips them from the CI,
# drops an account that held only those, and moves the dollars out of the
# persona's investable wealth into `other_assets`, before any engine sees the
# client. ETFs on gold, silver or bitcoin (GLD, IBIT, ...) stay investable.
# The row gains `set_aside_usd` and `set_aside_items`.
#
# The consequence for THIS server is in `set_aside_pi`, which the engine
# defines but never calls: the engine conforms its own CI, and leaves the
# advisor's proposal to the caller. Our comparison stage still sends the
# UNTRIMMED CI and the advisor record as submitted, so for a client holding
# spot crypto or gold the optimiser's candidates are built on a smaller
# portfolio than the one the decision stage compares them against. No stored
# client hits this -- the only CI on disk with a spot holding is the BTC test
# run -- but a real one would, silently, where it used to be refused loudly.
#
# It is V25 plus the 3 Dec evening fixes -- advisor proposals, the
# pricing-placement and min-completion flags inside `pipeline/integrated.py`,
# the A1 empty-option-list fix -- plus the 4 Dec rebuilds, which are the ones
# this server needs:
#   - bank deposits and CDs are no longer sold and moved to the largest
#     brokerage account, which the transition engine refuses: that alone left
#     MOST proposals unpriced (measured here as 15 of 16 PIs `trusted=False`,
#     one survivor away from a run that ends with no recommendation at all)
#   - advisor records are priced to within $5 per product, so rounding dust on
#     a small account no longer marks a correct record untrusted
#   - a client holding spot bitcoin, ether, USDT or a gold price series is no
#     longer failed after minutes with only a code on screen: f62454c refused
#     it at the door, 7c06241 sets it aside and carries on. The door refusal
#     stays as a safety net for any other product the cost table cannot hold
#   - when nothing could be priced the stage lists the most common sentences,
#     which is what fills `error.reason.params.note` for the overlay
# Everything this server touches is unchanged from V15: `solve_client`
# has the same signature, and `Engine.market_data / prepare / _a1 / _build /
# validate`, `s7_output_validation.write`, `integrated._price_child` and
# `scoring.score_client` -- the eight names `run_integrated.py` wraps to report
# progress -- are all still there. V16 onwards carries the transition engine
# V13+, the new annuity targets, CI schema 0.1.1 and persona schema 0.15.0, all
# additive: a record we write today is still accepted.
SLOW_ENGINE_ROOT = _path(
    "SLOW_ENGINE_ROOT",
    DESKTOP / "engines-latest" / "LPL_ENGINES_main_7c06241" / "optimiser_transition_engine"
)
# Its own interpreter. Both engines run on the optimiser's pins (D-005):
# Python 3.13, numpy 2.3.4, scipy 1.18.1, cvxpy, highspy. The API is on 3.12
# and can never share this environment.
SLOW_ENGINE_PYTHON = os.environ.get(
    "SLOW_ENGINE_PYTHON", str(HERE / ".venv-slow" / "Scripts" / "python.exe")
)
# The runner that wraps solve_client to report stage boundaries as they happen.
SLOW_RUNNER = HERE / "engines" / "run_integrated.py"
# optengine refuses to start without its five data packages in a doubled
# layout (<root>/ASSET_DATA_FINAL/ASSET_DATA_V2/, ...).
SLOW_DATA_ROOT = _path("OPTENGINE_DATA_ROOT", DESKTOP / "optengine-data")

# A client takes 3-20 minutes (measured: median 186 s, p90 511 s, slowest
# 1,192 s). The cap is set off the optimiser's own worst case, not the median.
SLOW_MAX_SECONDS = int(os.environ.get("SLOW_MAX_SECONDS", "3600"))
SLOW_TYPICAL_SECONDS = int(os.environ.get("SLOW_TYPICAL_SECONDS", "250"))
# The exact-cost shrink round: about +400 s for a gain only where a smaller
# step is cheaper than it is worse (L-022). Off by default, as upstream.
SLOW_FEEDBACK = os.environ.get("SLOW_FEEDBACK", "0") == "1"
# 'transition' prices the switch year with the engine that will price the
# move; 'old' keeps the optimiser's own M4 (D-032).
SLOW_TAX_MODEL = os.environ.get("SLOW_TAX_MODEL", "transition")

# Overrides handed to the optimiser's own config, as a JSON object. Empty by
# default: the engine's defaults are the engine team's business.
#
# The one override we know we need is for V11, whose `history_guard` screens
# out any instrument whose price history starts after the CI's back-test
# window -- including SGOV, which the same config still names as the cash
# sweep proxy. A portfolio with pre-2020 lots therefore drops SGOV from the
# universe and then asks for it, and intake dies on KeyError: 'SGOV'.
#   SLOW_ENGINE_CONFIG='{"history_guard": {"on": false}}'
_SGOV_GUARD_FIX = {"screening": {"history_guard": {"pre_selection": False}}}

# Overrides handed to the optimiser's own config, deep-merged into its
# defaults by engines/run_integrated.py.
#
# The default turns off ONE step of V11's `history_guard`, not the guard.
#
# The guard refuses to buy an instrument whose history starts after the CI's
# back-test window. For SGOV it deliberately uses the RAW start, 2020-06,
# ignoring the engine's own BIL splice -- that is by design, the splice is
# synthetic. But the same config still names SGOV as the cash sweep proxy,
# so for any CI with pre-2020 lots the guard's `pre_selection` pass evicts
# SGOV from the universe and m2_inputs.py:327 then asks for it: KeyError,
# and no portfolio holding cash can be analysed at all.
#
# `pre_selection: False` keeps the guard filtering what may be BOUGHT and
# only skips the early universe eviction, which is the step that breaks the
# proxy lookup. The real fix belongs in the engine -- either the proxy falls
# back when evicted, or the guard spares it -- and is the optimiser team's.
#
# Set SLOW_ENGINE_CONFIG to replace this; set it to {} to disable it.
SLOW_ENGINE_CONFIG = json.loads(os.environ["SLOW_ENGINE_CONFIG"])     if os.environ.get("SLOW_ENGINE_CONFIG") else _SGOV_GUARD_FIX

# --- the synthetic annuity and longevity package --------------------------
# Optional to the engines and silent when absent, which is exactly why it has
# to be set here rather than left to whoever starts the server.
#
# From V15 the retirement engine reads annuity terms and the mortality horizon
# from this package when BOTH variables are set, and behaves like V14 when
# they are not: `last_age: "auto"` quietly gives 100 instead of the client's
# horizon, the `horizon` block has no checkpoints, and a started annuity that
# states no income amount pays nothing instead of an estimate. The optimiser
# (V12+) and the comparison stack read it too. A missing variable costs
# numbers without costing an error, so the lane would look healthy and be
# wrong.
#
# Everything it supplies is SYNTHETIC and the engines label it so on every
# flag; the client's own contract term always wins.
ANNUITY_SYNTH_PKG = _path(
    "LPL_ANNUITY_SYNTH_PKG",
    DESKTOP / "engines-latest" / "_data" / "synthetic_annuity_longevity_2026-11-30"
            / "SYNTHETIC_ANNUITY_LONGEVITY",
)
ANNUITY_SYNTH_DATA_ROOT = _path("LPL_ANNUITY_SYNTH_DATA_ROOT", DESKTOP / "optengine-data")


def as_last_age(v, fallback: int | str | None = None) -> int | str:
    """Coerce a last age WITHOUT destroying the word "auto".

    One place, because there turned out to be five: `config`, `jobs.py`, both
    engine runners, and the standalone `/v1/projections` route -- and each was
    found separately, the last one by a 500 in the user's own terminal. A rule
    that has to be remembered at every call site is a rule that will be
    forgotten at one of them.

    The two runners under `engines/` keep their own copy: they run under a
    different interpreter with `-I` and cannot import this module.
    """
    if v is None or v == "":
        v = fallback if fallback is not None else PROJECTION_LAST_AGE
    return v if v == "auto" else int(v)


def _last_age(env: str, default: str) -> int | str:
    """A number, or the word "auto".

    The team's shared horizon rule (29 Nov, `horizon_rule.py`, carried
    identically by every engine of 30 Nov): the horizon H is the age at which
    the chance that someone in the household is still alive falls to 10%;
    projections run to the later of H and 100, and the comparison decides at
    that same last age. On the 600 clients H is 93 to 105, median 102.

    So "auto" is not a convenience here, it is the rule. The two stages used
    to be pinned at 100 and 95 -- two engines answering about different lives,
    and the client report's checkpoint ages (60, 70, 80, 90, H) came back
    empty because only "auto" produces the `horizon` block that holds them.

    Without the synthetic package "auto" gives 100, which is what the
    projection was pinned to anyway, so this can never be worse.
    """
    v = os.environ.get(env, default)
    return v if v == "auto" else int(v)


def engine_env() -> dict[str, str]:
    """The variables every engine subprocess needs, in one place.

    Added to each adapter's env rather than exported once by the server, so a
    run started from a shell that never heard of the package still gets it.
    Absent folders are left out: a variable pointing nowhere makes the engine
    report a broken package instead of no package.
    """
    out: dict[str, str] = {}
    if ANNUITY_SYNTH_PKG.exists() and ANNUITY_SYNTH_DATA_ROOT.exists():
        out["LPL_ANNUITY_SYNTH_PKG"] = str(ANNUITY_SYNTH_PKG)
        out["LPL_ANNUITY_SYNTH_DATA_ROOT"] = str(ANNUITY_SYNTH_DATA_ROOT)
    return out


# --- the projection stage ------------------------------------------------
# A second engine, behind its own port: it answers "what becomes of this
# portfolio over the client's life", which the optimiser never asks.
PROJECTOR = os.environ.get("ENGINE_PROJECTOR", "retirement")
#
# V27 (1 Dec 2026), the newest on `retirement_engine_versions`. `project()` has
# the same signature and every key `run_projection.py` reads is still written:
# `summary.share_of_paths_with_any_shortfall`, `.share_of_paths_with_money_left_by_age`,
# `.depletion_age_by_path`, `.wealth_at_last_age`, `.lifetime_tax`, the per-path
# rows' `age_primary` / `wealth_end`, and `run_record.comparison_key`.
# What changed under them: the embedded tax engine is V13, rebalancing follows
# the shared rule SR-2 with its loss stop, collectibles are taxed at 28%, and an
# advisory fee is charged where an account states none -- the team measured that
# last one as the cause of the decision changes between V32 and V33.
PROJECTION_ENGINE_ROOT = _path(
    "PROJECTION_ENGINE_ROOT",
    DESKTOP / "engines-latest" / "LPL_ENGINES_main_7c06241" / "retirement_engine",
)
PROJECTION_RUNNER = HERE / "engines" / "run_projection.py"
# It imports cleanly under the optimiser's interpreter, so there is no fourth
# environment: measured on .venv-slow (3.13).
PROJECTION_PYTHON = os.environ.get("PROJECTION_PYTHON", SLOW_ENGINE_PYTHON)

# Measured on this machine, NOT derived: at 2000 paths a single portfolio took
# between 356 s and 2557 s (V13, 8 workers, 24 candidates). A whole run was
# hours, and two runs were killed part-way before one ever finished -- so the
# 2000-path setting was never actually observed to complete.
#
# 1000 halves that. The honesty cost is the rule-of-three bound when no path
# fails: 0.3% here against 0.15% at 2000 and 1.5% at 200. Still narrow enough
# to be worth stating, and a figure that arrives beats a better figure that
# does not.
# 100, by the user's decision of 30 Nov 2026, not by accident: a run is
# minutes instead of an hour and the whole pipeline can be exercised end to
# end. The cost is a standard error of 2.4 to 3.1 percentage points on
# p(success), measured on CL042 -- wide enough that candidates two points
# apart cannot be separated. That is only honest if the page SHOWS the band,
# which the "will it last" table now does. Raise this and the band narrows
# by roughly the square root of the increase.
#
# Back to 100 on 2 Dec 2026, by the user's decision, after measuring what 1000
# would cost: CL021's decision stage took 338 s at 100 paths with one seed, of
# which 251 s was the retirement engine. At 1000 paths across three seeds that
# is thirty times the work -- about two hours for one client, for the decision
# alone. 1000 was configured but never actually run; every stored run is at
# 100, 500 or 2000. Raise it per-run with the environment variable when a
# result is being prepared for submission rather than exercised.
PROJECTION_PATHS = int(os.environ.get("PROJECTION_PATHS", "100"))
PROJECTION_SEED = int(os.environ.get("PROJECTION_SEED", "1"))
PROJECTION_WORKERS = int(os.environ.get("PROJECTION_WORKERS", "8"))
PROJECTION_LAST_AGE = _last_age("PROJECTION_LAST_AGE", "auto")
# Raised with the path count, not guessed: the worst projection measured
# here was 565 s at 100 paths over 16 candidates, and the work scales with
# paths, so 1000 paths is about 94 minutes. At the old 3600 s the stage
# would have been cancelled by its own budget a few minutes before
# finishing, and reported as a failure.
PROJECTION_MAX_SECONDS = int(os.environ.get("PROJECTION_MAX_SECONDS", "9000"))
# Runs after the optimiser's artifacts are written, so the page renders at
# `complete` and the projection fills in behind it.
PROJECTION_ENABLED = os.environ.get("PROJECTION_ENABLED", "1") == "1"

# --- the back-test lane ---------------------------------------------------
# Problem statement 3.1 asks for historical back-testing in its own right,
# over configurable periods. The comparison engine runs one internally and
# our adapter keeps two of its sixty fields, so this is a separate lane --
# like the projection -- and the numbers survive.
#
# The engine ships inside the comparison engine's checkout, together with the
# price panel it needs, so the root is that checkout and not a sibling.
BACKTESTER = os.environ.get("ENGINE_BACKTESTER", "backtest")
BACKTEST_ENGINE_ROOT = _path(
    "BACKTEST_ENGINE_ROOT",
    DESKTOP / "engines-latest" / "LPL_ENGINES_main_7c06241" / "comparison_engine",
)
BACKTEST_RUNNER = HERE / "engines" / "run_backtest.py"
BACKTEST_PYTHON = os.environ.get("BACKTEST_PYTHON", SLOW_ENGINE_PYTHON)
# 1, 3, 5 and 10 years, the periods the problem statement names.
BACKTEST_YEARS = [int(x) for x in
                  os.environ.get("BACKTEST_YEARS", "1,3,5,10").split(",") if x.strip()]
BACKTEST_MAX_SECONDS = int(os.environ.get("BACKTEST_MAX_SECONDS", "900"))
BACKTEST_ENABLED = os.environ.get("BACKTEST_ENABLED", "1") == "1"


# --- the decision stage --------------------------------------------------
# The last stage: the comparison engine weighs every candidate on back-test,
# projection and Day-0 cost, and returns ONE recommendation with a confidence
# grade. It bundles its own engine copies -- V33 carries back-test V18,
# retirement V26, the transition engine V22 and tax engine V13 -- which are NOT
# the versions the projection stage above uses. They are kept apart on purpose;
# see PROJECTION_ENGINE_ROOT.
#
# V33 (2 Dec 2026) is the newest on `comparison_engine_versions`.
# `compare_client(persona, ci, proposals, settings, log=)` is unchanged, and the
# mode is still `dominance` only. The reason to move from V22 is not novelty:
# our adapter already reads `if_it_runs_out_age`, `wealth_at_last_age_after_tax`,
# `essential_spending_met` and `success_by_age`, none of which V22 writes -- the
# page was asking for fields the pinned engine could not produce. V33 writes
# them. The empty-account measures V22 had (`depletion_age_median` and friends)
# are gone, replaced by the one meaning of running out.
# The decider follows the optimiser and is not chosen separately. The
# pipeline's decider needs the pipeline's stage A -- its three arms read stage
# A's own package -- so the two were only ever valid together, and the one
# combination that was reachable and wrong (pipeline stage A, this server's
# fold on top) is now unreachable.
# `comparison` is no longer in BUILTIN_DECIDER, so this cannot be anything
# else: naming it would fail at startup rather than quietly fall back, which
# is the right way round.
DECIDER = "e2e"
COMPARISON_ENGINE_ROOT = _path(
    "COMPARISON_ENGINE_ROOT",
    DESKTOP / "engines-latest" / "LPL_ENGINES_main_7c06241" / "comparison_engine" / "comparison_engine",
)
COMPARISON_RUNNER = HERE / "engines" / "run_comparison.py"
COMPARISON_PYTHON = os.environ.get("COMPARISON_PYTHON", SLOW_ENGINE_PYTHON)

# The engine's own defaults, except the shortlist, which is ours: it costs
# about 85 s a candidate, and the optimiser offers 18-28.
COMPARISON_PATHS = int(os.environ.get("COMPARISON_PATHS", "100"))  # see PROJECTION_PATHS
COMPARISON_SEED = int(os.environ.get("COMPARISON_SEED", "20261120"))

# THREE SEEDS, and a switch only when all three agree.
#
# The decision engine answers on one set of simulated markets. On one seed a
# winner can be the seed's winner rather than the client's: in the run the
# engine team reviewed, every candidate sat at 46-48% success with a standard
# error near 5 points, and the page still said "Switch". Re-drawing the market
# and asking again is the cheapest check there is on that.
#
# The rule is the engine team's validated protocol: run the comparison on each
# seed and recommend a move ONLY if every seed picks the same winner.
# Disagreement is not averaged away -- it is reported, and the verdict falls
# back to keeping the current portfolio, because a move has to be earned and
# three answers that differ have not earned it.
#
# The cost is linear: three seeds is three comparisons. Measured here at 100
# paths a comparison was 340-390 s, of which the projection part scales with
# paths and the back-test does not.
COMPARISON_SEEDS = [int(x) for x in os.environ.get(
    "COMPARISON_SEEDS", "20261120,20261121,20261122").split(",") if x.strip()]

# ... EXCEPT when the pipeline is the decider, where it runs its own arms.
#
# The loop in jobs.py calls the decider once per seed in this list. The e2e
# decider runs ALL THREE of the pipeline's arms inside one call and folds them
# with `stable_decision`, so leaving three seeds here would start nine arms and
# fold the pipeline's verdict three times with this server's rule on top. One
# entry, and the seeds that matter are E2E_ARMS.
if DECIDER == "e2e":
    COMPARISON_SEEDS = COMPARISON_SEEDS[:1] or [20261120]
COMPARISON_LAST_AGE = _last_age("COMPARISON_LAST_AGE", "auto")  # see _last_age
# WEB-28. We were sending "persona" and so overriding the engine's own
# default. V16 ships `"mode": "dominance"` with the note "V13: dominance; the
# other three are always computed as a description", and dominance.py records
# it as a decision taken on 23 Nov -- the weighted modes "add numbers of
# different kinds with weights and scales that nobody" can defend. All four
# modes are still computed and still shown; this only chooses which one the
# verdict comes from, and it should be the engine's.
COMPARISON_MODE = os.environ.get("COMPARISON_MODE", "dominance")
# How many optimiser candidates reach the decision: the best of each family,
# because the top of the advantage ranking is often the same book repeated.
COMPARISON_SHORTLIST = int(os.environ.get("COMPARISON_SHORTLIST", "6"))
COMPARISON_MAX_SECONDS = int(os.environ.get("COMPARISON_MAX_SECONDS", "5400"))
COMPARISON_ENABLED = os.environ.get("COMPARISON_ENABLED", "1") == "1"

# The fast lane: prices one CI -> PI transition. About a second.
FAST_ENGINE_ROOT = _path("FAST_ENGINE_ROOT", DESKTOP / "transition-engine-fast")
FAST_ENGINE_PYTHON = os.environ.get("FAST_ENGINE_PYTHON", "")


# --- development -----------------------------------------------------------

# `next dev` runs on 3000 and this server on 8000, so dev is cross-origin even
# though production is not. Allowed only when explicitly switched on.
DEV_CORS = os.environ.get("DEV_CORS", "1") == "1"

# WEB-46. No login, token or key check existed anywhere in app/. Harmless on
# a laptop, not harmless on a public address with client portfolios on it.
# Unset means open, so nothing local changes; set it before deploying and
# every /v1 route requires the header.
API_KEY = os.environ.get("API_KEY", "")
# Any port on the loopback host, not a fixed list: `next dev` moves to 3001,
# 3002, ... whenever the previous port is taken, and a hardcoded 3000 then
# rejects the preflight with a 400 that looks nothing like a CORS problem.
DEV_ORIGIN_REGEX = r"^http://(localhost|127\.0\.0\.1):\d+$"

# --- the end-to-end pipeline as a second backend ---------------------------
#
# The same three ports, answered by the team's pipeline instead of by this
# server's own shortlist and seed folding. Set
#
#     ENGINE_OPTIMISER=e2e  ENGINE_DECIDER=e2e
#
# and nothing else changes: the routes, the job store, progress, cancellation,
# the artifacts and the frontend are the ones already here. That is what
# ports.py was built for, and it is cheaper and safer than a second server
# with a forked copy of jobs.py.
#
# NOTHING INSIDE THE PIPELINE IS EDITED. `e2e_select.pick` and
# `stable_decision` are imported from the vendored copy and called; the
# adapter owns only which process runs when.
PIPELINE_ROOT = _path(
    "PIPELINE_ROOT",
    DESKTOP / "engines-latest" / "LPL_PIPELINE_main_7c06241" / "end_to_end_pipeline")
PIPELINE_SCRIPTS = PIPELINE_ROOT / "pipeline"

# Our own runners for the pipeline's two heavy phases. Ours, not the
# pipeline's: they wrap it from outside, the way run_integrated.py wraps the
# optimiser.
STAGE_A_RUNNER = HERE / "engines" / "run_stage_a.py"
STAGE_B_RUNNER = HERE / "engines" / "run_stage_b.py"
STAGE_A_ROOT = _path("STAGE_A_ROOT", SLOW_ENGINE_ROOT)
STAGE_B_ROOT = _path("STAGE_B_ROOT", COMPARISON_ENGINE_ROOT)

# The K=3 menu selection, the pipeline's own rule and its own defaults.
SELECT_K = int(os.environ.get("SELECT_K", "3"))
SELECT_RULE = os.environ.get("SELECT_RULE", "menu")
SELECT_ANCHORS = int(os.environ.get("SELECT_ANCHORS", "1"))

# (arm, paths, seed). The third arm is 200 paths, as the pipeline runs it --
# NOT this server's 100/100/100. Changing it here would make the delivered
# rule something other than the one the pipeline validated.
E2E_ARMS: tuple[tuple[str, int, int | None], ...] = (
    ("v15", 100, None),
    ("v15s2", 100, 20261121),
    ("v15s3", 200, 20261122),
)
# The pipeline's own run settings. They are deliberately NOT the SLOW_* ones
# above: those belong to this server's integrated mode (feedback off, a
# history-guard override), and passing them on made the pipeline mode answer
# differently from the pipeline. Stage A there runs
# `cluster_worker.py --tax-model transition --feedback on` with the engine's
# own configuration.
#
# Lifted out of the submitted zip (LPL_APP_2026-12-04), where these existed
# and git's copy did not -- so a build from source ran the pipeline on the
# wrong settings and said nothing.
E2E_FEEDBACK = os.environ.get("E2E_FEEDBACK", "1") == "1"
E2E_TAX_MODEL = os.environ.get("E2E_TAX_MODEL", "transition")
# An escape hatch, empty by default: a JSON object laid over the optimiser's
# configuration.
E2E_ENGINE_CONFIG = json.loads(os.environ.get("E2E_ENGINE_CONFIG") or "null")
# Stage B, as the pipeline calls run_client.py.
E2E_FEE_FOR_UNSTATED = "0.01"
E2E_INTERIM_CHECK = True
# One exact pricing may not run for hours (the pipeline's jobs set the same).
E2E_CHILD_TIMEOUT = int(os.environ.get("E2E_CHILD_TIMEOUT", "900"))

E2E_LAST_AGE = os.environ.get("E2E_LAST_AGE", "auto")
E2E_WORKERS = int(os.environ.get("E2E_WORKERS", "8"))
E2E_ADVISOR_MODEL = os.environ.get("E2E_ADVISOR_MODEL", "0") == "1"
E2E_STAGE_A_MAX_SECONDS = int(os.environ.get("E2E_STAGE_A_MAX_SECONDS", "2400"))
E2E_STAGE_B_MAX_SECONDS = int(os.environ.get("E2E_STAGE_B_MAX_SECONDS", "9500"))

# --- how talkative the run log is ------------------------------------------
#
# `events.jsonl` used to get a line only when the stage NAME changed. On a
# real run that meant 30 s of silence inside `stage_a: strategy` and 57 s
# inside `stage_b:v15` -- and silence reads exactly the same whether the
# engine is working hard or has hung. So every stage also reports on a timer.
#
# The cost is bounded and small: one JSON line per interval per live stage,
# appended to a file that is already append-only. 15 s is short enough that a
# watcher never wonders whether the page is stuck and long enough that a
# twenty-minute decision adds about eighty lines, not thousands. Set it to 0
# to go back to change-only logging.
LOG_HEARTBEAT_SECONDS = int(os.environ.get("LOG_HEARTBEAT_SECONDS", "15"))

VERSION = "0.1.0"

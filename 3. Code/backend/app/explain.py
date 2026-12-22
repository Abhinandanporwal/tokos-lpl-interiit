"""One sentence for every stage name an engine reports.

WHO READS THIS

A developer or an advisor watching `events.jsonl` while a run is in flight.
It is **not** UI copy: the honesty rule that the frontend owns every sentence
a user reads still holds, and nothing here is a `Reason`. These sentences go
into the log's `note` field beside the engine's own `stage`, the same way the
error envelope carries a developer `message` beside a machine `code`.

WHY IT EXISTS

The engines' stage names are their own internal vocabulary -- `write_pis`,
`v15s2`, `market_data`. A reader watching a run sat through ninety seconds of
`stage_a: strategy` with no way to tell a slow stage from a hung one, and no
way to know that `strategy` is where almost all of the optimiser's time goes.
The names stay exactly as the engines report them, because they are what the
engines' own logs and docs use; the explanation rides alongside.

WHEN A NAME IS NOT HERE

`explain()` returns None and the log carries the bare stage name. That is the
correct outcome for an engine stage we have not seen before -- inventing a
description for it would be worse than silence.
"""

from __future__ import annotations

# The stage vocabulary of every adapter in `adapters/`, as the engines emit it.
# Keep the keys exactly as they arrive; the lookup normalises, not the table.
_PHRASES: dict[str, str] = {
    # --- stage A: the optimiser, and the transition engine pricing the move --
    "start": "the engine has started and is reading its configuration",
    "market_data": (
        "loading the market scenarios and the covariance matrix -- a fixed "
        "cost of about 15 s that does not depend on the client"),
    "intake": (
        "reading the persona and the portfolio, and validating both against "
        "the engines' schemas; a refusal here means an input is out of range, "
        "not that the optimisation failed"),
    "strategies": (
        "building candidate portfolios, one per strategy -- where most of the "
        "optimiser's time goes, and it reports nothing until it is finished"),
    "strategy": (
        "building candidate portfolios, one per strategy -- where most of the "
        "optimiser's time goes, and it reports nothing until it is finished"),
    "blend": "mixing the strongest candidates into intermediate portfolios",
    "write_pis": "writing each surviving candidate out as a proposal document",
    "validate": "checking every candidate against the client's constraints",
    "pricing": (
        "the transition engine is costing the move lot by lot: which lot is "
        "sold decides the gain, and therefore the switch cost"),
    "scoring": "ranking what survived, and choosing the lead proposal",
    "complete": "finished; the result is being written",

    # --- the retirement projection -------------------------------------
    "projecting": (
        "simulating the retirement path of each portfolio over the client's "
        "remaining years; the work is split across workers, so the count "
        "moves in waves rather than one at a time"),

    # --- the comparison / decision -------------------------------------
    "deciding": (
        "the comparison engine is testing every proposal against the current "
        "portfolio on simulated paths, with the back-test, the retirement "
        "projection and the tax engine running inside it"),

    # --- the end-to-end pipeline's own phases ---------------------------
    "stage_a": (
        "stage A: the optimiser proposes portfolios and the transition engine "
        "prices the move"),
    "select": (
        "the pipeline's K=3 menu selection: the three best by ten-year "
        "advantage plus one risk anchor, chosen by e2e_select.pick"),
    "deliver": (
        "folding the arms with stable_decision -- a switch only when every arm "
        "names the same winner"),
    "nothing_to_compare": (
        "no proposal reached the comparison, so there is nothing to decide; "
        "this is not a recommendation to keep the current portfolio"),
    "cancelled": "cancelled on request",
}

# What an arm of the pipeline is. The arm names are the pipeline's own.
_ARMS: dict[str, str] = {
    "v15": "arm 1 of 3 -- 100 paths, the engine's default seed",
    "v15s2": "arm 2 of 3 -- 100 paths, seed 20261121",
    "v15s3": "arm 3 of 3 -- 200 paths, seed 20261122; the longest of the three",
}


def explain(stage: str | None) -> str | None:
    """A sentence for `stage`, or None when we have not seen that name.

    Handles the three shapes a stage name actually arrives in:

        market_data              a bare engine stage
        stage_a: market_data     a pipeline phase with the engine's stage inside
        market_data.done         the same stage, announcing its own end
        stage_b:v15s2            one arm of the pipeline's comparison
    """
    if not stage:
        return None
    name = stage.strip()

    # "stage_a: market_data" -- the inner name is the informative half.
    if ": " in name:
        outer, inner = name.split(": ", 1)
        inner_phrase = explain(inner)
        if inner_phrase:
            return inner_phrase
        return _PHRASES.get(outer)

    # "stage_b:v15s2" -- one arm of the comparison.
    if name.startswith("stage_b:"):
        arm = name.split(":", 1)[1]
        arm_phrase = _ARMS.get(arm)
        deciding = _PHRASES["deciding"]
        return f"{deciding} ({arm_phrase})" if arm_phrase else deciding

    # "market_data.done" -- the stage that just ended. Deliberately terse: the
    # full sentence was already logged when the stage began, and repeating it
    # on every boundary makes a 44-line stage A unreadable. What a reader
    # wants here is that it ended, and the engine's own `seconds` beside it.
    if name.endswith(".done"):
        base = name[: -len(".done")]
        return f"the {base} stage finished" if base in _PHRASES else None

    return _PHRASES.get(name)

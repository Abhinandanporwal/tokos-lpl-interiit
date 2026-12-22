"""Load a finished CLIENT_PACK result into a run folder, so the frontend renders it.

    .venv-api/Scripts/python.exe tools/import_client_pack.py <pack dir> [--jobs-dir DIR]

A pack is one client's finished answer from the end-to-end pipeline:

    CP09/CP09.json              schema `lpl_client_result` -- the whole result
    CP09/CP09_persona.json      the persona record it was computed from
    CP09/CP09_ci.json           the current-investment record
    CP09/CP09_advisor_pi_N.json an advisor's proposal, when the client had any

`CP09.json` carries `seeds[].comparison`, and that is BYTE-FOR-BYTE the shape
the comparison engine writes to `result.json` here -- same sixteen keys, same
candidate keys. So this does not translate anything. It feeds the pack's own
engine output to the SAME normaliser the decision worker uses
(`adapters.comparison._to_set`), agrees the three seeds with the SAME rule
(`jobs._agree`), and writes the artifacts with the SAME writers
(`Store.write_decision`, `_name_the_recommendation`). An imported run and a
live one therefore differ in how they were computed, never in what they mean.

WHAT IS WRITTEN, AND FROM WHERE
/analysis reads seven artifacts and fetches an eighth on demand. Six of the
eight are built here:

  comparison.json   seeds[].comparison            -> _to_set -> _agree
  decision.json     decision + candidates.rows, then _name_the_recommendation
  candidates.json   candidates.rows + optimiser_stage.row.pis[]
  projection.json   seeds[].comparison.candidates[].rt
  portfolios.json   optimiser_stage.row.all_pi_docs + the client's own CI
  manifest.json     optimiser_stage.row.stages, and _assumed_fields
  persona.json      CP09_persona.json, copied
  ci.json           CP09_ci.json, copied

plan.json is NOT written, and cannot be: the pack says so itself in
`optimiser_stage.selection.has_plan`, and the file contains no trade list --
no "sell", no "buy", no "ledger", no "cost_lines" anywhere in it. The page
degrades rather than breaks, which `loadArtifacts` is built for.

WHAT IS NOT INVENTED
`net_benefit` and `delta_pts` are `Quantity(value=None)` and not zero -- the
pipeline did not compute them, and zero would be a claim. The same rule holds
for every metric a given pack happens not to carry.

THE INPUT POLICY IS DELIBERATELY NOT APPLIED
`Store.create` sets spot gold and crypto aside before a run starts. This is
not a run starting: the answer in the pack was computed from these exact
inputs, and trimming them now would leave the inputs disagreeing with the
result that is being imported beside them. The records go in as the pipeline
had them.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from dataclasses import asdict
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

from app import config, ports                                    # noqa: E402
from app.adapters.comparison import _to_set                      # noqa: E402
from app.adapters.integrated import SLEEVE_OF, SLEEVE_OF_EXPOSURE   # noqa: E402
from app.jobs import Store, _agree, _assumed_fields   # noqa: E402

CACHE_EPOCH = 1


def run_id_for(client: str) -> str:
    """Deterministic, so re-importing a pack replaces its run instead of
    littering the jobs folder with near-identical copies."""
    h = hashlib.sha256(f"client_pack:{CACHE_EPOCH}:{client}".encode()).hexdigest()
    return "r_" + h[:16]


def read_pack(d: Path) -> dict:
    """-> {client, result, persona, ci, advisor_pis}. Raises on anything missing."""
    name = d.name
    result_f = d / f"{name}.json"
    if not result_f.exists():                       # a pack named differently
        cand = [f for f in d.glob("*.json")
                if not re.search(r"_(persona|ci|advisor_pi_\d+)\.json$", f.name)]
        if len(cand) != 1:
            raise SystemExit(f"{d}: cannot tell which file is the result ({[f.name for f in cand]})")
        result_f = cand[0]
        name = result_f.stem

    def load(f: Path):
        return json.loads(f.read_text(encoding="utf-8"))

    result = load(result_f)
    schema = result.get("schema")
    if schema != "lpl_client_result":
        raise SystemExit(f"{result_f.name}: schema is {schema!r}, expected 'lpl_client_result'")

    persona_f, ci_f = d / f"{name}_persona.json", d / f"{name}_ci.json"
    for f in (persona_f, ci_f):
        if not f.exists():
            raise SystemExit(f"{d}: {f.name} is missing -- the pack is incomplete")

    pis = sorted(d.glob(f"{name}_advisor_pi_*.json"),
                 key=lambda f: int(re.search(r"(\d+)\.json$", f.name).group(1)))
    return {
        "client": str(result.get("client") or name),
        "result": result,
        "persona": load(persona_f),
        "ci": load(ci_f),
        "advisor_pis": [(f.name, load(f)) for f in pis],
    }


def quantity(v, basis="usd_nominal", tier=1, caveat=None) -> ports.Quantity:
    """A number the pack gave, or an explicit "could not be computed"."""
    if v is None:
        return ports.Quantity(value=None, tier=9, caveat=caveat or "not_in_client_pack")
    return ports.Quantity(value=f"{float(v):.2f}", basis=basis, tier=tier)


def to_sleeves(alloc: dict | None) -> dict[str, float]:
    """Exposure classes -> the five sleeves, which is what `allocation` means.

    The comparison engine states a mix in EXPOSURE CLASSES (`bank_deposit_cd`,
    `us_large_cap`, ...). `Candidate.allocation` is defined on the closed
    SLEEVES vocabulary instead (ports.py), and `Compare.tsx` reads it as
    `allocation[sleeve]` for Equity / Bonds / Cash / Annuity / Alternatives --
    so exposure keys left in place render as five empty bars rather than as an
    error. The mapping is the server's own `SLEEVE_OF_EXPOSURE`, not a second
    copy of it.

    `figures.backtest.allocation_start` in comparison.json keeps the exposure
    classes: the investor proposal's change table names them one by one, and
    collapsing them there would lose the distinction it is reporting.
    """
    out: dict[str, float] = {}
    for k, v in (alloc or {}).items():
        sleeve = SLEEVE_OF_EXPOSURE.get(k, "Alternatives")
        out[sleeve] = round(out.get(sleeve, 0.0) + float(v), 6)
    return out


def optimiser_rows(result: dict) -> dict[str, dict]:
    """{comparison label: the optimiser's own row for it}, or {} if there is none.

    The two stages name the same portfolio differently. The comparison engine
    calls them `Optimiser PI`, `Optimiser PI 2`, ...; the optimiser calls them
    what the strategy produced -- `A5 glide S25 to 40%`, `Benchmark 60/40`.
    `optimiser_stage.selection.labels` is that list IN THE SAME ORDER as
    `candidates.menu.optimiser`, which is the only bridge between them, so the
    pairing is positional and verified by length before it is trusted.
    """
    menu = ((result.get("candidates") or {}).get("menu") or {}).get("optimiser") or []
    labels = ((result.get("optimiser_stage") or {}).get("selection") or {}).get("labels") or []
    if not menu or len(labels) < len(menu):
        return {}
    by_label = {p.get("label"): p
                for p in ((result.get("optimiser_stage") or {}).get("row") or {}).get("pis") or []}
    return {m: by_label[l] for m, l in zip(menu, labels) if l in by_label}


def optimiser_metrics(pi: dict | None, row: dict, is_current: bool) -> dict:
    """The eight figures /analysis reads from `candidates[].metrics`.

    All eight are in the pack, which the first version of this tool missed:
    `advantage_5y/10y/20y`, `break_even_years`, `cvar95_loss_1y`,
    `expected_return_net_1y`, `portfolio_value` and `tax_total` come from
    `optimiser_stage.row.pis[]`, and the CURRENT portfolio's own three from
    `row.v0`, `row.cvar_ci` and `row.r_ci` -- the optimiser measures the
    client's portfolio separately from the candidates it builds.

    `break_even_years` is `inf` for a candidate that never pays back. That is
    a real answer, not a missing one, but it is not a number either, so it is
    carried as an explicit unknown with its own reason code rather than as a
    float JSON cannot represent.
    """
    adv = (pi or {}).get("advantage") or {}

    def num(v, basis="usd_nominal", tier=2):
        if v is None or (isinstance(v, float) and (v != v or v in (float("inf"), float("-inf")))):
            return None
        return quantity(v, basis=basis, tier=tier)

    out: dict[str, ports.Quantity] = {}
    if is_current:
        out["cvar95_loss_1y"] = num(row.get("cvar_ci"), basis="fraction") or \
            quantity(None, caveat="not_in_client_pack")
        out["expected_return_net_1y"] = num(row.get("r_ci"), basis="fraction") or \
            quantity(None, caveat="not_in_client_pack")
        # The client's portfolio is the baseline: it has no advantage over
        # itself and nothing to break even against.
        for k in ("advantage_5y", "advantage_10y", "advantage_20y", "break_even_years"):
            out[k] = quantity(None, caveat="baseline.not_applicable")
        out["tax_total"] = quantity(None, caveat="not_in_client_pack")
        return out

    if pi is None:
        # An advisor's proposal: the optimiser never scored it, so it has no
        # row here. `portfolio_value` is still known -- it is set in the
        # caller from the candidate's own back-test start value.
        return {k: quantity(None, caveat="not_in_client_pack") for k in (
            "advantage_5y", "advantage_10y", "advantage_20y", "break_even_years",
            "cvar95_loss_1y", "expected_return_net_1y", "tax_total")}

    for years in ("5", "10", "20"):
        out[f"advantage_{years}y"] = (num(adv.get(years))
                                      or quantity(None, caveat="not_in_client_pack"))
    be = pi.get("break_even_years")
    out["break_even_years"] = (num(be, basis="years")
                               or quantity(None, caveat=(
                                   "break_even.never" if be in (float("inf"), "Infinity")
                                   else "not_in_client_pack")))
    out["cvar95_loss_1y"] = (num(pi.get("cvar"), basis="fraction")
                             or quantity(None, caveat="not_in_client_pack"))
    out["expected_return_net_1y"] = (num(pi.get("r_net"), basis="fraction")
                                     or quantity(None, caveat="not_in_client_pack"))
    # NOT `pi["base_value"]`. That is the base the optimiser actually works
    # on -- for CP09 it is $5,736 against a $100,388 portfolio, because only
    # 5.71% of that client's money is taxable. Reading it as the portfolio
    # value understated the client's wealth by a factor of seventeen.
    out["tax_total"] = num(pi.get("tax_total")) or quantity(None, caveat="not_in_client_pack")
    return out


def candidates_from(rows: list[dict], winner_label: str | None) -> list[ports.Candidate]:
    """The pack's candidate table, in this server's candidate shape.

    `allocation` is the mix the BACK-TEST started each portfolio from, which
    is the one basis every candidate is stated on -- the same source
    `_final_portfolio` uses for the donut, so the two cannot disagree.
    """
    out: list[ports.Candidate] = []
    seen: dict[str, int] = {}
    for i, r in enumerate(rows):
        kind = r.get("kind") or ""
        if kind == "current":
            cid, family = "CI00", "retain"
        else:
            cid, family = f"D{len(out):02d}", ("proposal" if kind == "advisor" else "optimiser")
        label = str(r.get("label") or f"PI {i + 1}")
        seen[label] = seen.get(label, 0) + 1

        day0 = r.get("day0") or {}
        proj = r.get("projection") or {}
        bt = r.get("backtest") or {}
        gates = r.get("gates") or {}
        p = proj.get("success_probability")

        out.append(ports.Candidate(
            id=cid, family=family, label=label,
            feasible=r.get("status") == "ok",
            risk_rule=("pass" if gates.get("pass") else "fail") if gates else None,
            cost_to_switch=quantity(day0.get("cost_usd")),
            # The pipeline reports no net benefit for a candidate, and a zero
            # here would read as "switching gains nothing" rather than "nobody
            # worked it out".
            net_benefit=quantity(None, caveat="not_in_client_pack"),
            p_success=None if p is None else f"{float(p):.4f}",
            delta_pts=None,
            volatility=(None if bt.get("volatility") is None
                        else f"{float(bt['volatility']):.6f}"),
            is_chosen=bool(winner_label and label == winner_label),
            is_proposal=kind == "advisor",
            allocation={},                 # filled below, from the seed result
            metrics={
                "day0_moved_value": quantity(day0.get("moved_value_usd")),
                "day0_tax": quantity(day0.get("tax_usd")),
                "backtest_after_tax_cagr": quantity(
                    bt.get("after_tax_cagr"), basis="fraction", tier=2),
                "backtest_max_drawdown": quantity(
                    bt.get("max_drawdown"), basis="fraction", tier=2),
                "projection_lifetime_tax_median": quantity(
                    proj.get("lifetime_tax_and_costs_median")),
            },
            reasons=[],
        ))
    return out


# --- projection.json -------------------------------------------------------

def projection_from(seed: dict, ids: dict[str, str], client: str) -> ports.ProjectionSet:
    """The retirement lane, out of the comparison engine's own `rt` block.

    The projection stage never ran for a pack, but the comparison engine runs
    the retirement engine itself and keeps the whole result per candidate, so
    these are measured figures and not a reconstruction. They come from ONE
    seed, not the agreed three: every candidate in a seed was run through the
    same simulated markets, which is exactly the property `comparison_key`
    exists to assert, and mixing seeds would break it.

    `comparison_key` is not in the pack. It is written as a key naming the
    pack, arm and seed, which identifies the market paths just as precisely --
    two imports from different seeds get different keys, and the page's
    refusal to put them on one axis still works.

    On `money_left_by_age`: under this engine there is ONE meaning of running
    out, "the first year with unpaid spending" (it says so in its own
    `engine_version` string), so the chance the money lasts to an age and the
    chance spending is met at that age are the same curve. It is not copied
    into two fields that mean different things elsewhere -- they mean the same
    thing here.
    """
    cmp_ = seed["comparison"]
    rows: dict[str, ports.Projection] = {}
    for c in cmp_.get("candidates") or []:
        cid = ids.get(c.get("label"))
        if cid is None:
            continue
        rt = c.get("rt") or {}
        last = rt.get("wealth_at_last_age_after_tax") or {}
        runs_out = rt.get("if_it_runs_out_age") or {}
        curve = {str(k): float(v) for k, v in (rt.get("success_by_age") or {}).items()}

        def q(v, basis="usd_nominal", tier=2, caveat="not_in_client_pack"):
            return (quantity(v, basis=basis, tier=tier) if isinstance(v, (int, float))
                    else ports.Quantity.unknown(caveat))

        rows[cid] = ports.Projection(
            paths=int(rt.get("paths") or 0),
            p_success=q(rt.get("success_probability"), basis="fraction"),
            p_success_stderr=q(rt.get("success_probability_se"), basis="fraction"),
            wealth_p10=q(last.get("lowest_tenth")),
            wealth_median=q(last.get("middle")),
            wealth_p90=q(last.get("highest_tenth")),
            lifetime_tax_median=q(rt.get("lifetime_tax_median")),
            depletion_age_median=q(runs_out.get("middle"), basis="age"),
            # The three ages the problem statement names, when projected.
            money_left_by_age={a: curve[a] for a in ("70", "80", "90") if a in curve},
            money_left_curve=curve,
            status="ok" if rt.get("status") == "ok" else "failed",
        )
    return ports.ProjectionSet(
        # NOT `cmp_["client"]` -- in this engine that key is the whole client
        # summary object, not an id, and interpolating it put a 40-field dict
        # into the key that is supposed to be comparable by equality.
        comparison_key=f"client_pack:{client}:{seed.get('arm')}:seed{seed.get('seed')}",
        paths=int((cmp_.get("projection_settings") or {}).get("paths")
                  or (cmp_.get("settings") or {}).get("paths") or 0),
        engine_version=str(cmp_.get("engine_version") or "")[:120],
        by_candidate=rows,
        status="ok" if rows else "unavailable",
        reasons=[] if rows else [ports.Reason("projection.not_in_client_pack", {})],
    )


# --- portfolios.json -------------------------------------------------------

def portfolios_from(result: dict, ci: dict, ids: dict[str, str],
                    advisor_pis: list | None = None) -> dict[str, ports.Portfolio]:
    """What each candidate holds, from the optimiser's own portfolio documents.

    `optimiser_stage.row.all_pi_docs` holds a full CI-schema record per
    optimiser PI -- accounts, holdings, lots, exposure classes. Paired to the
    comparison's labels through `optimiser_stage.selection.labels`, the same
    positional bridge `optimiser_rows` uses. The CURRENT portfolio's document
    is the client's own CI.

    `trades` stays empty everywhere: the pack has no trade list at all, and an
    empty list here says "no trades recorded", which is true, where inventing
    one would not be.
    """
    docs = dict(((result.get("optimiser_stage") or {}).get("row") or {}).get("all_pi_docs") or {})
    menu = ((result.get("candidates") or {}).get("menu") or {}).get("optimiser") or []
    labels = ((result.get("optimiser_stage") or {}).get("selection") or {}).get("labels") or []
    by_cmp_label = {m: docs[l] for m, l in zip(menu, labels) if l in docs}
    if ci:
        by_cmp_label["Current (CI)"] = ci
    # The advisor's proposals are not in `all_pi_docs` -- the optimiser did not
    # build them. They ship as their own CI-shaped files in the pack, and
    # `candidates.menu.advisor` lists them in the order they were numbered.
    adv_menu = ((result.get("candidates") or {}).get("menu") or {}).get("advisor") or []
    for label, (_, rec) in zip(adv_menu, advisor_pis or []):
        by_cmp_label[label] = rec

    out: dict[str, ports.Portfolio] = {}
    for label, doc in by_cmp_label.items():
        cid = ids.get(label)
        if cid is None:
            continue
        holdings: list[ports.Holding] = []
        for acc in doc.get("accounts") or []:
            account = str(acc.get("account_id") or acc.get("account_type") or "")
            for h in acc.get("holdings") or []:
                ticker = (h.get("product_ref") or {}).get("ticker")
                sleeve = (SLEEVE_OF_EXPOSURE.get(h.get("exposure_class") or "")
                          or SLEEVE_OF.get(h.get("product_type") or ""))
                holdings.append(ports.Holding(
                    account=account,
                    label=str(ticker or h.get("holding_name") or h.get("holding_id") or ""),
                    sleeve=sleeve,
                    value=quantity(h.get("market_value")),
                ))
        if holdings:
            out[cid] = ports.Portfolio(holdings=holdings, trades=[])
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pack", type=Path, help="a client pack directory, e.g. .../CP09")
    ap.add_argument("--jobs-dir", type=Path, default=Path(config.JOBS_DIR))
    ap.add_argument("--run-id", default=None, help="override the derived run id")
    a = ap.parse_args()

    pack = read_pack(a.pack.resolve())
    result = pack["result"]
    run_id = a.run_id or run_id_for(pack["client"])
    store = Store(a.jobs_dir)
    d = store.dir(run_id)
    (d / "artifacts").mkdir(parents=True, exist_ok=True)
    (d / "input").mkdir(parents=True, exist_ok=True)

    # --- the client's own records, exactly as the pipeline had them --------
    (d / "input" / "persona.json").write_text(
        json.dumps(pack["persona"], indent=1), encoding="utf-8")
    (d / "input" / "ci.json").write_text(
        json.dumps(pack["ci"], indent=1), encoding="utf-8")
    if pack["advisor_pis"]:
        # WEB-16 shape: the label outside the record. The engine's own labels
        # are in the result, so they are reused rather than reinvented -- a
        # document that calls a proposal "Advisor PI 2" must not sit beside a
        # scorecard calling the same one "Advisor proposal".
        menu = ((result.get("candidates") or {}).get("menu") or {}).get("advisor") or []
        (d / "input" / "proposals.json").write_text(json.dumps(
            [{"label": (menu[i] if i < len(menu) else f"Advisor PI {i + 1}"),
              "kind": "advisor", "record": rec}
             for i, (_, rec) in enumerate(pack["advisor_pis"])], indent=1), encoding="utf-8")

    # --- the decision, through this server's own normaliser ----------------
    seeds = result.get("seeds") or []
    if not seeds:
        raise SystemExit(f"{pack['client']}: the pack carries no seeds to read")
    sets = [(int(s.get("seed") or i), _to_set(s["comparison"]))
            for i, s in enumerate(seeds) if s.get("comparison")]
    dset = _agree(sets)

    # The candidate menu is taken from one named seed, so the table and the
    # scorecard describe the same run of the engine.
    taken = (result.get("candidates") or {}).get("taken_from_seed")
    base = next((s for s in seeds if s.get("arm") == taken), seeds[0])
    base_cands = {c.get("label"): c for c in (base["comparison"].get("candidates") or [])}

    rows = (result.get("candidates") or {}).get("rows") or []
    winner_label = (result.get("decision") or {}).get("winner")
    cands = candidates_from(rows, winner_label)
    opt_pis = optimiser_rows(result)
    opt_row = ((result.get("optimiser_stage") or {}).get("row") or {})
    for c in cands:                       # the mix, from the seed's own result
        bt = (base_cands.get(c.label) or {}).get("bt") or {}
        object.__setattr__(c, "allocation", to_sleeves(bt.get("allocation_start")))
        # The eight figures /analysis reads. Added to, not replacing, the five
        # taken from the candidate table above.
        c.metrics.update(optimiser_metrics(opt_pis.get(c.label), opt_row,
                                           is_current=c.family == "retain"))
        # Per candidate, from its own back-test: the one source that is right
        # for an advisor's proposal, an optimiser PI and the client's own
        # portfolio alike.
        c.metrics["portfolio_value"] = quantity(bt.get("start_value"))

    # label -> candidate id, the only bridge between the three stages' id
    # spaces (see adapt.ts: "A D-id appears in no other file").
    ids = {c.label: c.id for c in cands}

    chosen = next((c for c in cands if c.is_chosen), None)
    retain = next((c for c in cands if c.family == "retain"), None)

    # `decision.json["verdict"]` is the OPTIMISER stage's verdict here, and
    # the decider's is added beside it as `recommended_verdict`. The pipeline
    # that produced this pack has one verdict, not two, so the pack's verdict
    # is written in both places -- in this server's own vocabulary, because
    # `_stages_disagree` reads the literal "retain". Leaving it unmapped made
    # every imported keep report `recommendation_differs_from_optimiser:
    # true`, which would have put a disagreement banner over a run where
    # nothing disagreed with anything.
    pack_verdict = (result.get("decision") or {}).get("verdict")
    verdict = "retain" if str(pack_verdict).lower() == "keep" else "full"

    (d / "artifacts" / "candidates.json").write_text(
        json.dumps([asdict(c) for c in cands], indent=1), encoding="utf-8")

    (d / "artifacts" / "decision.json").write_text(json.dumps({
        "run_id": run_id,
        "verdict": verdict,
        "target_label": chosen.label if chosen else None,
        "feasible": bool(chosen and chosen.feasible),
        "no_feasible_candidate": chosen is None,
        "p_success_current": retain.p_success if retain else None,
        "p_success_recommended": chosen.p_success if chosen else None,
        # The optimiser stage of the pipeline reports neither, and a figure
        # invented here would be indistinguishable from a measured one.
        "delta_pts": None,
        "standard_errors": None,
        "net_benefit": None,
        "cost_to_switch": asdict(chosen.cost_to_switch) if chosen else None,
        "reasons": [],
        # Provenance, so nobody mistakes this for a run this server made.
        "imported_from_client_pack": {
            "client": pack["client"],
            "schema": f"{result.get('schema')} {result.get('schema_version')}",
            "generated_at": result.get("generated_at"),
            "synthetic": result.get("synthetic"),
            "human_review_pending": result.get("human_review_pending"),
            "status_text": (result.get("decision") or {}).get("status_text"),
        },
    }, indent=1), encoding="utf-8")

    (d / "artifacts" / "manifest.json").write_text(json.dumps({
        "run_id": run_id,
        "mode": "full",
        "lane": "client_pack",
        "engine": (base["comparison"].get("engine_version") or ""),
        "data_version": "",
        "completed_at": time.time(),
        "candidate_count": len(cands),
        "proposal_count": sum(1 for c in cands if c.is_proposal),
        "seconds": sum(float(v) for v in
                       ((result.get("optimiser_stage") or {}).get("row") or {})
                       .get("stages", {}).values() if isinstance(v, (int, float))),
        # `assumed`, not `assumed_fields`: adapt.ts:191 and api.ts:560 read
        # that name, and the server's own writer uses it. Read from the pack's
        # records with the server's own function, so a field the PIPELINE had
        # to invent is still declared on the imported run.
        "assumed": _assumed_fields(d),
    }, indent=1), encoding="utf-8")

    # --- the retirement lane -----------------------------------------------
    pset = projection_from(base, ids, pack["client"])
    if pset.by_candidate:
        store.write_projection(run_id, pset)

    # --- what each candidate holds -----------------------------------------
    ports_ = portfolios_from(result, pack["ci"], ids, pack["advisor_pis"])
    if ports_:
        (d / "artifacts" / "portfolios.json").write_text(
            json.dumps({k: asdict(v) for k, v in ports_.items()}, indent=1), encoding="utf-8")

    # plan.json is NOT written. `selection.has_plan` is false and the pack
    # contains no trade list, so there is nothing to build a ledger from. The
    # page reports it as "this run did not produce it", which is the truth.

    # comparison.json, and the recommended_* / final_portfolio block that
    # `_name_the_recommendation` adds to decision.json. Written last: it
    # reads the decision.json above and the ci.json written earlier.
    store.write_decision(run_id, dset)

    # --- the state the pages poll ------------------------------------------
    now = time.time()
    store.write(run_id, {
        "run_id": run_id, "status": "complete", "stage": "complete",
        "done": 1, "total": 1, "progress_is_estimate": False,
        "created_at": now, "started_at": now, "finished_at": now,
        "elapsed_s": 0,
        "engine": {"name": "client_pack", "version": str(result.get("schema_version") or "")},
        "mode": "full", "proposals": len(pack["advisor_pis"]),
        "cancel_requested": False, "error": None,
        # The projection STAGE never ran -- but the comparison engine runs the
        # retirement engine itself and keeps the result, so the artifact
        # exists. "ok" would have the projection worker leave it alone either
        # way; it is set from what was actually written, not assumed.
        "projection_status": "ok" if pset.by_candidate else "unavailable",
        "projection_done": len(pset.by_candidate),
        "projection_total": len(pset.by_candidate),
        **({} if pset.by_candidate else {
            "projection_error": {"code": "not_in_client_pack",
                                 "reason": {"code": "projection.imported_run", "params": {}}}}),
        "decision_status": "ok",
        "decision_finished_at": now,
        "imported_from_client_pack": pack["client"],
    })
    store.log(run_id, "imported", client=pack["client"],
              seeds=len(sets), candidates=len(cands),
              advisor_pis=len(pack["advisor_pis"]), verdict=str(verdict))

    dec = dset.decision
    print(f"{pack['client']} -> {run_id}")
    print(f"  jobs dir        {d}")
    print(f"  seeds read      {len(sets)}  agree={dset.provenance.get('seeds_agree')}")
    print(f"  scorecard       {len(dset.scorecard)} rows "
          f"({sum(1 for s in dset.scorecard if s.kind == 'advisor')} advisor, "
          f"{sum(1 for s in dset.scorecard if s.kind == 'optimiser')} optimiser)")
    print(f"  verdict         {dec.verdict if dec else None}  winner={dec.winner_label if dec else None}")
    print(f"  projection      {len(pset.by_candidate)} candidates  key={pset.comparison_key}")
    print(f"  portfolios      {len(ports_)} documents  "
          f"({sum(len(p.holdings) for p in ports_.values())} holdings)")
    print(f"  metrics         {len(opt_pis)} of {sum(1 for c in cands if c.family != 'retain')} "
          f"candidates matched an optimiser row")
    written = sorted(f.name for f in (d / "artifacts").glob("*.json"))
    print(f"  artifacts       {', '.join(written)}")
    if "plan.json" not in written:
        print("  NOT written     plan.json -- selection.has_plan is false and the "
              "pack carries no trades")
    print(f"  client proposal /client-proposal/?run={run_id}")
    print(f"  full analysis   /analysis/?run={run_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

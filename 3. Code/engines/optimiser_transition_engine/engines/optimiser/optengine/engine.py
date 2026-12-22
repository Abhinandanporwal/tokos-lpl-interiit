"""Engine: the public entry point (spec D2).

    eng = Engine(data_root, tax=None, costs=None, config=None)
    ctx = eng.prepare(persona, ci)            # steps 1, 3, 4, 5 -> frozen Context (step 2 is cached per Engine)
    res = eng.run(ctx, "a1_cvar_options")     # StrategyResult
    run = eng.run_all(ctx, finisher="relax_round")

Build status (PROMPT section 6): phases 1-2 = skeleton and steps 1-5; phase 3 = optengine/core (solver, a1_grid, risk rule,
check_book, placement, dedupe).
phase 4 = strategies/ + finishers/ (run, run_all return candidates); phase 5 adds step 7 (PI files).
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

from . import __version__
from .config import merged
from .contracts import Context, RunManifest
from .data_bundle import DataBundle
from .output import manifest as mf
from .contracts import RunResult, StrategyResult
from .strategies import get as get_strategy
from .strategies import list_strategies, registry
from .strategies._common import Deps, short_trace

NEEDS_GRID = {"a1_cvar_options", "staged_half_split", "staged_transition", "a6_goals_dp"}


def _replace(r, **kw):
    import dataclasses
    return dataclasses.replace(r, **kw)

FINISHERS = ("relax_round", "milp", None)


class NotBuiltError(NotImplementedError):
    """A  build phase that is not finished yet (the message names the phase)."""


def load_input(x, bundle: DataBundle, what: str) -> tuple[dict, dict]:
    """A persona / CI given as a file path or a dict -> (dict, provenance with a relative name and a content hash)."""
    if isinstance(x, dict):
        b = json.dumps(x, sort_keys=True).encode()
        return x, {"what": what, "source": "dict", "sha256": hashlib.sha256(b).hexdigest()}
    p = Path(x)
    b = p.read_bytes()
    return json.loads(b.decode("utf-8")), {"what": what, "source": bundle.rel(p), "sha256": hashlib.sha256(b).hexdigest()}


class Engine:
    def __init__(self, data_root, tax=None, costs=None, config: dict | None = None, full_config: dict | None = None):
        """config: dotted overrides of DEFAULT_CONFIG; full_config: a complete config (e.g. config.from_v43(...) for a
        regression run against v4.3). Not both."""
        if config and full_config:
            raise ValueError("pass config (overrides) or full_config, not both")
        self.bundle = DataBundle(data_root)
        self.config = __import__("copy").deepcopy(full_config) if full_config else merged(config)
        self.tax_override, self.costs_override = tax, costs     # D3: the team's engines plug in here
        self._market_data = None                                 # step 2, household-independent (loaded once)
        self.timings: dict[str, float] = {}

    # ---- steps
    def market_data(self):
        """Step 2, household-independent: loaded on first use and reused for every client of this Engine."""
        if self._market_data is None:
            t0 = time.time()
            from .steps import s2_market_data   # noqa: PLC0415
            self._market_data = s2_market_data.load(self.bundle, self.config)
            self.timings["s2_market_data"] = round(time.time() - t0, 2)
        return self._market_data

    def prepare(self, persona, ci) -> Context:
        """Steps 1, 3, 4, 5 for one client (step 2 cached); persona / CI may be file paths or dicts. Returns a frozen Context."""
        from .steps import s1_client_intake, s3_tax_cost_models, s4_universe_screening, s5_market_model   # noqa: PLC0415
        import copy as _copy                                                                           # noqa: PLC0415
        md = self.market_data()
        rd = self.bundle.child()                                         # this client's reads, recorded separately
        p_doc, p_prov = load_input(persona, rd, "persona")
        c_doc, c_prov = load_input(ci, rd, "ci")
        p_doc, c_doc = _copy.deepcopy(p_doc), _copy.deepcopy(c_doc)       # never mutate the caller's dicts
        t = {}
        t0 = time.time()
        profile, book, intake = s1_client_intake.run(rd, p_doc, c_doc, md.synthetic["main"], self.config,
                                                     fdic=md.series["fdic"])
        t["s1_client_intake"] = time.time() - t0
        t0 = time.time()
        models = s3_tax_cost_models.run(rd, intake, p_doc, md.master, md.synthetic["main"], self.config,
                                        tax=self.tax_override, costs=self.costs_override)
        t["s3_tax_cost_models"] = time.time() - t0
        t0 = time.time()
        pre_blocked = ()
        if self.config.get("screening", {}).get("history_guard", {}).get("pre_selection", False) and self.config.get("screening", {}).get("history_guard", {}).get("on", True):
            # R16 (D-035): apply the CI-window rule BEFORE the within-sleeve pick, so a young fund is not picked and then removed (which emptied the gold and T-bill sleeves)
            # and the next-best long-history fund of the same sleeve is picked instead. Held funds are never removed; only the master rows of NEW buys are dropped for this call.
            import dataclasses as _dc                                                        # noqa: PLC0415
            from .history_guard import ci_window_start, first_return_months, raw_first_return_overrides   # noqa: PLC0415
            held0 = intake.lots.instrument.astype(str).unique().tolist()
            raw0 = dict(self.config.get("screening", {}).get("history_guard", {}).get("raw_start_overrides", {}))
            raw0.update(raw_first_return_overrides(getattr(md, "prices", None)))
            cut0 = ci_window_start(md.monthly, held0, raw0)
            if cut0 is not None:
                starts0 = first_return_months(md.monthly, raw0)
                cut0 = __import__("pandas").Timestamp(cut0).to_period("M").to_timestamp()
                pre_blocked = tuple(sorted(str(x) for x in md.master.instrument.astype(str)
                                           if x not in held0 and starts0.get(x) is not None and starts0[x] > cut0))
                if pre_blocked:
                    md_s4 = _dc.replace(md, master=md.master[~md.master.instrument.astype(str).isin(pre_blocked)].reset_index(drop=True))
                else:
                    md_s4 = md
            else:
                md_s4 = md
        else:
            md_s4 = md
        universe = s4_universe_screening.run(intake, md_s4, models, self.config)
        t["s4_universe_screening"] = time.time() - t0
        guard_meta = {"on": False, "cutoff_month": None, "blocked": [], "empty": False}
        if self.config.get("screening", {}).get("history_guard", {}).get("on", True):
            from .history_guard import ci_window_start, filter_buyable
            held = intake.lots.instrument.astype(str).unique().tolist()
            from .history_guard import raw_first_return_overrides
            raw_over = dict(self.config.get("screening", {}).get("history_guard", {}).get("raw_start_overrides", {}))   # fallback (SGOV); the price table below supersedes it for every product it covers
            raw_over.update(raw_first_return_overrides(getattr(md, "prices", None)))
            cutoff = ci_window_start(md.monthly, held, raw_over)
            screen = universe.screen
            result = filter_buyable(screen.instruments, md.monthly, cutoff, held, raw_over)
            screen.instruments = result.instruments
            if hasattr(screen, "universe") and "instrument" in screen.universe:
                full = screen.universe.copy(deep=True)
                blocked = set(result.blocked)
                if "buy_allowed" in full:
                    full.loc[full.instrument.astype(str).isin(blocked), "buy_allowed"] = False
                screen.universe = full
            note_rows = [{"instrument": ticker, "step": "history guard (R15)", "passed": False,
                          "detail": f"first monthly return is later than CI window {result.cutoff_month:%Y-%m}; retained only if held"}
                         for ticker in result.blocked]
            if note_rows:
                import pandas as pd
                screen.log = pd.concat([screen.log, pd.DataFrame(note_rows)], ignore_index=True)
            universe = __import__("dataclasses").replace(
                universe, shortlist=result.instruments,
                universe=getattr(screen, "universe", universe.universe),
                log=screen.log,
            )
            guard_meta = {"pre_selection_blocked": list(pre_blocked), "on": True, "cutoff_month": result.cutoff_month.strftime("%Y-%m") if result.cutoff_month is not None else None,
                          "blocked": list(result.blocked), "empty": result.eligible_count == 0,
                          "empty_classes": list(result.empty_classes)}
        t0 = time.time()
        market = s5_market_model.run(intake, md, models, universe, self.config)
        t["s5_market_model"] = time.time() - t0
        profile = s1_client_intake.profile_of(intake, p_doc)            # household after step 3's updates
        profile = type(profile)(**{**profile.__dict__, "intake": intake})
        return Context(profile=profile, book=book, data=md, models=models, universe=universe, market=market,
                       config=self.config, inputs={"persona": p_prov, "ci": c_prov, "history_guard": guard_meta},
                       timings={k: round(v, 2) for k, v in t.items()}, data_bundle=rd.digest())

    # ---- strategies (phase 4). Step 7 (check_book, risk rule, placement, PI files) is phase 5.
    def run(self, ctx: Context, name: str, finisher: str | None = "default"):
        """One strategy, alone. Plans (staged) and A6 build on the finished A1 options exactly as in run_all; an allocator
        run alone is de-duplicated against the CI only (in run_all also against the options and earlier allocators)."""
        from .core.dedupe import dedupe
        finisher = self._finisher(finisher)
        mod = get_strategy(name)
        if mod.KIND == "optimizer" and ctx.inputs.get("history_guard", {}).get("empty"):
            cutoff = ctx.inputs.get("history_guard", {}).get("cutoff_month") or "unknown"
            return StrategyResult(name, "skipped", reason=f"history guard left no buyable instruments at or before CI window {cutoff}; strategy skipped")
        g = ctx.a1_grid() if name in NEEDS_GRID else None
        core, ci_eval = (g["core"], g["ci_eval"]) if g else self._core(ctx)
        options = None
        if mod.KIND == "plan" or name == "a6_goals_dp":       # the finished A1 options, de-duplicated as run_all sees them
            a1c, a1d, _ = self._a1(ctx, core, ci_eval, finisher)
            if getattr(a1d, "error", None):               # say why there is nothing to build on, not "no A1 option"
                return StrategyResult(name, "skipped", reason="needs the A1 options, and A1 failed: " + a1d.error)
            options = dedupe(a1c, core.ci_positions(), float(core.cfg["dedupe_l1_share"]))[0]
        if name == "a1_cvar_options":
            cands, deps, t = self._a1(ctx, core, ci_eval, finisher)
            res = self._result(name, cands, deps, t)
        else:
            res = self._build(ctx, mod, Deps(core, ci_eval, finisher, options=options, others=options or []))
        if res.status == "ok" and mod.KIND not in ("plan", "goals_dp"):
            kept, notes = dedupe(list(res.candidates), core.ci_positions(), float(core.cfg["dedupe_l1_share"]))
            res = _replace(res, candidates=tuple(kept), notes=res.notes + tuple(notes),
                           status="ok" if kept else "skipped", reason=res.reason if kept else "; ".join(notes))
        return res

    def run_all(self, ctx: Context, finisher: str | None = "default"):
        """Every strategy (D7) + the CI baseline (rule 6), in v4.3's order: A1 -> the finisher -> allocators -> one
        de-duplication pass (CI, options, allocators) -> plans and A6 (never de-duplicated, v4.3)."""
        from .core.dedupe import dedupe
        finisher = self._finisher(finisher)
        reg = registry()
        results = {}
        try:
            g = ctx.a1_grid()
            core, ci_eval = g["core"], g["ci_eval"]
            grid_err = None
        except Exception as e:  # noqa: BLE001  (a failed grid costs A1 / plans / A6 only; benchmarks and allocators still run)
            grid_err = short_trace(e)
            core, ci_eval = self._core(ctx)
        if grid_err:
            results["a1_cvar_options"] = StrategyResult("a1_cvar_options", "failed", reason="A1 grid failed: " + grid_err)
        elif not self._on("a1_cvar_options"):             # the switch the config names (plans and A6 then have no options)
            results["a1_cvar_options"] = StrategyResult("a1_cvar_options", "skipped", reason="switched off in the config")
        else:
            cands, deps, t = self._a1(ctx, core, ci_eval, finisher)
            results["a1_cvar_options"] = self._result("a1_cvar_options", cands, deps, t)
        for n, mod in reg.items():
            if mod.KIND in ("benchmark", "allocator") and self._on(n):
                results[n] = self._build(ctx, mod, Deps(core, ci_eval, finisher))
        for n, mod in reg.items():                        # LOOP round 1: extra optimiser strategies (A7 risk-matched...) run after A1 on its memoised grid
            if mod.KIND == "optimizer" and n != "a1_cvar_options" and self._on(n) and not grid_err:
                if ctx.inputs.get("history_guard", {}).get("empty"):
                    cutoff = ctx.inputs.get("history_guard", {}).get("cutoff_month") or "unknown"
                    results[n] = StrategyResult(n, "skipped", reason=f"history guard left no buyable instruments at or before CI window {cutoff}; strategy skipped")
                else:
                    results[n] = self._build(ctx, mod, Deps(core, ci_eval, finisher))
        first = [c for r in results.values() for c in r.candidates]
        kept, notes = dedupe(first, core.ci_positions(), float(core.cfg["dedupe_l1_share"]))
        keep_ids = {id(c) for c in kept}
        for n, r in list(results.items()):
            mine = [c for c in r.candidates if id(c) in keep_ids]
            mine_notes = tuple(x for x in notes if any(x.startswith(c.label + " dropped") for c in r.candidates))
            if len(mine) != len(r.candidates):
                results[n] = _replace(r, candidates=tuple(mine), notes=r.notes + mine_notes,
                                      status="ok" if mine else "skipped", reason=r.reason if mine else "; ".join(mine_notes))
        options = list(results["a1_cvar_options"].candidates)
        others = [c for r in results.values() for c in r.candidates]
        for n in ("staged_half_split", "staged_transition", "a6_goals_dp"):
            if n in reg and self._on(n):
                a1r = results["a1_cvar_options"]
                if a1r.status == "failed":                # the grid is not re-solved for a strategy that needs its options
                    results[n] = StrategyResult(n, "skipped", reason="needs the A1 options, and A1 failed: " + a1r.reason)
                    continue
                results[n] = self._build(ctx, reg[n], Deps(core, ci_eval, finisher, options=options, others=list(others)))
                others += list(results[n].candidates)
        order = [n for n in reg if n in results]
        baseline = self._baseline(core, ci_eval)
        return RunResult(results=tuple(results[n] for n in order), pis=(), baseline=baseline)

    def validate(self, ctx: Context, run: RunResult) -> RunResult:
        """Step 7 on a run: check_book, risk rule, placement, PI records, round trip -> run.pis (CI baseline first)."""
        from .steps import s7_output_validation as s7
        return s7.validate(self, ctx, run)

    # ---- helpers
    def _finisher(self, finisher):
        f = self.config["finishers"]["default"] if finisher == "default" else finisher
        if f not in FINISHERS:
            raise ValueError(f"finisher must be one of {FINISHERS}")
        return f

    def _on(self, name: str) -> bool:
        return bool(self.config["strategies"].get(name, {}).get("on", True))

    @staticmethod
    def _core(ctx):
        from .core.solver import Core
        core = Core(ctx)
        ci_eval = core.evaluate("CI (retain)", core.ci_positions(), 0.0, 0.0)
        if core.intake.household.get("loss_limit_source") == "derived_from_current_portfolio":
            from .lib.loss_limit import apply_current_portfolio_cap
            apply_current_portfolio_cap(core, ci_eval)
            ci_eval = core.evaluate("CI (retain)", core.ci_positions(), 0.0, 0.0)
        return core, ci_eval

    def _a1(self, ctx, core, ci_eval, finisher):
        """A1's labelled options, finished with the run's finisher (v4.3 order: MILP finish, else relax-and-round)."""
        from .finishers import milp_finish, relax_round
        from .strategies import a1_cvar_options as a1
        from .strategies._common import candidate
        t0 = time.time()
        deps = Deps(core, ci_eval, finisher)
        if ctx.inputs.get("history_guard", {}).get("empty"):
            deps.skipped = f"history guard left no buyable instruments at or before CI window {ctx.inputs.get('history_guard', {}).get('cutoff_month') or 'unknown'}; strategy skipped"
            return [], deps, 0.0
        try:
            cands = a1.build(ctx, deps)
            ok = a1.grid_ok(ctx)
            if cands and finisher == "relax_round":
                cands, notes = relax_round.finish_options(core, ci_eval, cands, ok)
                deps.notes += notes
            elif cands and finisher == "milp":
                out = []
                for o in cands:
                    lp = next(s for s in ok if s["gamma"] == o.recipe.gamma and s["m"] == o.recipe.m)
                    sol = milp_finish.finish_sol(core, lp, o.recipe, check_ci=True, ci_positions=core.ci_positions())
                    if sol["solver_info"].get("finish", "").startswith("lp kept"):     # v4.3: the LP book stays
                        out.append(relax_round._note(o, sol["solver_info"]["finish"]))
                    else:
                        out.append(candidate(core, ci_eval, o.label, o.strategy, o.kind, sol,
                                             type(o.recipe)(**{**o.recipe.__dict__, "tau_eff_final": sol.get("tau_eff_final")})))
                cands = out
        except Exception as e:  # noqa: BLE001
            deps.error = short_trace(e)
            cands = []
        return cands, deps, time.time() - t0

    def _build(self, ctx, mod, deps):
        t0 = time.time()
        ok, why = mod.applies(ctx)
        if not ok:
            return StrategyResult(mod.NAME, "skipped", reason=why)
        try:
            cands = mod.build(ctx, deps)
        except Exception as e:  # noqa: BLE001
            deps.error = short_trace(e)
            cands = []
        return self._result(mod.NAME, cands, deps, time.time() - t0)

    @staticmethod
    def _result(name, cands, deps, seconds):
        notes = tuple(deps.notes)
        if getattr(deps, "error", None):
            return StrategyResult(name, "failed", reason=deps.error, notes=notes, seconds=round(seconds, 2))
        if cands:
            return StrategyResult(name, "ok", candidates=tuple(cands), notes=notes, seconds=round(seconds, 2))
        if deps.skipped:
            return StrategyResult(name, "skipped", reason=deps.skipped, notes=notes, seconds=round(seconds, 2))
        infeasible = deps.infeasible or any("no feasible book" in n for n in notes)
        return StrategyResult(name, "infeasible" if infeasible else "skipped", reason="; ".join(notes) or "no candidate",
                              notes=notes, seconds=round(seconds, 2))

    @staticmethod
    def _baseline(core, ci_eval):
        from .contracts import Candidate, Recipe
        ev = dict(ci_eval, break_even_years=0.0, turnover=0.0)
        return Candidate(label="CI (retain)", strategy="ci_retain", kind="retain", positions=core.ci_positions(), sells={},
                         buys={}, tax=0.0, cost=0.0, cash_for_taxes_used=0.0, metrics=ev, recipe=Recipe(mode="retain"),
                         solver={"info": {}, "tax_iterations": [], "tax_loop_converged": None, "pot_costs": None,
                                 "settlement": None, "closed_accounts": [], "tax_detail": None})

    # ---- provenance
    def manifest(self, inputs: dict, strategies: list, finisher, timings: dict | None = None,
                 reproducible: bool = False) -> RunManifest:
        return RunManifest(engine_version=__version__, inputs=inputs, data_bundle=self.bundle.digest(), config=self.config,
                           seeds={"scenarios": self.config["run"]["seed"]}, solvers=mf.solver_versions(),
                           timings={**self.timings, **(timings or {})}, strategies=strategies, finisher=finisher,
                           created=None if reproducible else mf.now_utc())


def run_strategy(name: str, persona, ci, data_root, config: dict | None = None, finisher: str | None = None):
    """One-liner: prepare a client and run one strategy (spec section 3)."""
    eng = Engine(data_root, config=config)
    return eng.run(eng.prepare(persona, ci), name, finisher=finisher)


def run_cli(persona, ci, out, data_root, strategies=None, finisher="relax_round", config=None, reproducible=False) -> Path:
    """What `python -m optengine` does: prepare, run, write the outputs. Always writes run.json, even when a step is not
    built yet or fails (the manifest then says which and why)."""
    if finisher not in FINISHERS:
        raise ValueError(f"finisher must be one of {FINISHERS}")
    t0 = time.time()
    eng = Engine(data_root, config=config)
    p_doc, p_prov = load_input(persona, eng.bundle, "persona")
    c_doc, c_prov = load_input(ci, eng.bundle, "ci")
    names = list(registry()) if strategies is None else list(strategies)
    status = []
    try:
        from .steps import s7_output_validation as s7
        ctx = eng.prepare(p_doc, c_doc)
        if strategies is None:
            run = eng.run_all(ctx, finisher=finisher)
        else:
            rs = [eng.run(ctx, n, finisher=finisher) for n in names]
            g = ctx._memo.get("a1_grid")
            core, ci_eval = (g["core"], g["ci_eval"]) if g else eng._core(ctx)
            run = RunResult(results=tuple(rs), pis=(), baseline=eng._baseline(core, ci_eval))
        t7 = time.time()
        run = eng.validate(ctx, run)
        s7.write(out, ctx, run)
        eng.timings["s7_output_validation"] = round(time.time() - t7, 2)
        rs = run.results
        done = {r.strategy for r in rs}
        n_pis = {}
        for p in run.pis:
            n_pis[p.candidate.strategy] = n_pis.get(p.candidate.strategy, 0) + (p.doc is not None)
        status = [{"name": r.strategy, "status": r.status, "reason": r.reason, "n_candidates": len(r.candidates),
                   "n_pis": n_pis.get(r.strategy, 0), "seconds": r.seconds} for r in rs]
        status += [{"name": n, "status": "skipped", "reason": "not requested", "n_candidates": 0, "n_pis": 0, "seconds": 0.0}
                   for n in registry() if n not in done]
    except NotBuiltError as e:
        built = {s["name"]: s["built"] for s in list_strategies()}
        status = [{"name": n, "status": "skipped", "reason": f"not run: {e}", "n_pis": 0, "seconds": 0.0,
                   "built": built.get(n, False)} for n in (names or [s["name"] for s in list_strategies()])]
    except Exception as e:  # noqa: BLE001  ( sweep fix X5d: any failure still leaves a run.json saying why)
        from .strategies._common import short_trace
        why = short_trace(e)
        status = [{"name": n, "status": "failed", "reason": f"run stopped before this strategy: {why}", "n_candidates": 0,
                   "n_pis": 0, "seconds": 0.0} for n in names]
        man = eng.manifest({"persona": p_prov, "ci": c_prov}, status, finisher, {"total_s": round(time.time() - t0, 3)}, reproducible)
        mf.write(out, man)
        raise
    man = eng.manifest({"persona": p_prov, "ci": c_prov}, status, finisher, {"total_s": round(time.time() - t0, 3)}, reproducible)
    return mf.write(out, man)


# the files the engine itself writes at the top of an output folder (and *.json in pis/); --overwrite removes these and nothing else
ENGINE_FILES = ("run.json", "candidates.csv", "candidates_legend.csv", "assumptions_log.json", "synthetic_used.json",
                "sources_log.csv")


def prepare_out_folder(out, overwrite: bool = False) -> None:
    """CLI rule (owner Q-O2): a non-empty output folder is refused unless `overwrite`, which removes only the engine's own files
    (ENGINE_FILES and pis/*.json); any other file stays. A folder that is missing or empty is fine."""
    d = Path(out)
    if not d.exists() or not any(d.iterdir()):
        return
    if not overwrite:
        raise FileExistsError(f"output folder {d.name!r} is not empty; use --overwrite to replace the engine's own files in it "
                              "(run.json, candidates*.csv, pis/*.json, ...; nothing else is removed)")
    for f in ENGINE_FILES:
        (d / f).unlink(missing_ok=True)
    for f in (d / "pis").glob("*.json") if (d / "pis").is_dir() else ():
        f.unlink()

"""Measures (1) whether the tax engine works on every supplied persona, and (2) how long it and the retirement engine take.
Rewrites TAX_ENGINE_CHECK.md and LATENCY.md in the project folder. Run from the project folder:

    python -B tools/measure.py

Nothing is estimated: every figure in those files is measured by this script on the day and machine named in them."""
import collections
import datetime
import json
import pathlib
import platform
import statistics
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tax_engine"))

import retirement  # noqa: E402
from retirement.tax_real import RealTax  # noqa: E402

PERSONAS = json.loads((ROOT / "inputs/PERSONAS_FINAL/records/all_personas.json").read_text(encoding="utf-8"))
TODAY = datetime.date.today().isoformat()
# Sample investment income, from the real payment data of 6 Nov 2026 (ASSET_DATA_V2): a 300,000 holding of VTI (yield 1.095%,
# 90.9% of it qualified) and a 150,000 holding of BND (yield 4.121%, all ordinary interest). One year's worth.
VTI_INCOME, BND_INCOME = 300000 * 0.01095, 150000 * 0.04121
SAMPLE = {"qualified_dividends": VTI_INCOME * 0.9092, "ordinary_dividends": VTI_INCOME * 0.0908, "interest": BND_INCOME, "long_term_gain": 6000.0}


def facts(persona, year, retired):
    h = persona["household"]
    f = {"filing_status": h["filing_status"], "state": h.get("state"), "ages": [], "year": year, "early_events": [], "wages": 0.0, "pre_tax_contributions": 0.0,
         "social_security": 0.0, "other_income_taxable": 0.0, "interest": 0.0, "ordinary_dividends": 0.0, "qualified_dividends": 0.0,
         "tax_exempt_interest": 0.0, "capital_gain_distributions": 0.0, "short_term_gain": 0.0, "long_term_gain": 0.0,
         "tax_deferred_withdrawals_taxable": 0.0, "roth_withdrawals_taxable": 0.0, "annuity_income_taxable": 0.0,
         "excluded_wealth_withdrawals": 0.0, "early_withdrawal_base": 0.0, "carry_short_loss": 0.0, "carry_long_loss": 0.0}
    for k, v in SAMPLE.items():
        f[k] = v
    for who in ("primary", "spouse"):
        p = h.get(who)
        if not p:
            continue
        if retired:
            f["social_security"] += float(p["social_security"].get("annual_benefit_at_claim_age") or 0.0)
        else:
            f["wages"] += float(p["earned_income"].get("annual_gross") or 0.0)
    if retired:
        f["tax_deferred_withdrawals_taxable"] = 40000.0
    return f


def run_tax_check():
    rows, fed_ms, state_ms, total_ms = [], [], [], []
    for persona in PERSONAS:
        dob = int(persona["household"]["primary"]["date_of_birth"][:4])
        for label, year, retired in (("working, as of the valuation date", 2027, False), ("retired, primary person aged 70", dob + 70, True)):
            rt = RealTax(persona, {"last_age": 100})
            timings = {"fed": 0.0, "state": 0.0}
            eng, pipe = rt.engine, rt._state
            of, os_ = eng.calculate_annual_return_v1, pipe.calculate_state

            def timed_fed(x, _of=of, _t=timings):
                t0 = time.perf_counter(); r = _of(x); _t["fed"] += time.perf_counter() - t0; return r

            def timed_state(*a, _os=os_, _t=timings, **k):
                t0 = time.perf_counter(); r = _os(*a, **k); _t["state"] += time.perf_counter() - t0; return r

            eng.calculate_annual_return_v1 = timed_fed
            pipe.calculate_state = timed_state
            t0 = time.perf_counter()
            outcome, state_status, reason = "ok", None, None
            try:
                out = rt(facts(persona, year, retired))
                state_status = out["detail"].get("state_status")
                if out["state_tax"] is None:
                    reason = next((n for n in rt.notes if n.startswith("state tax of")), "state tax empty")
            except Exception as exc:                           # a refusal of the whole federal return
                outcome, reason = "FEDERAL REFUSED", str(exc)[:200]
            total = time.perf_counter() - t0
            fed_ms.append(1000 * timings["fed"]); state_ms.append(1000 * timings["state"]); total_ms.append(1000 * total)
            rows.append({"persona": persona["persona_id"], "state": persona["household"].get("state"), "filing": persona["household"]["filing_status"],
                         "scenario": label, "federal": outcome, "state_result": state_status, "state_value": None if outcome != "ok" else out["state_tax"],
                         "reason": reason})
    return rows, fed_ms, state_ms, total_ms


def stats(xs):
    xs = sorted(xs)
    return {"n": len(xs), "average": statistics.mean(xs), "median": statistics.median(xs), "p95": xs[int(0.95 * (len(xs) - 1))], "slowest": xs[-1], "fastest": xs[0]}


def fmt(s):
    return "%d calls: average %.1f ms, median %.1f ms, 95th percentile %.1f ms, slowest %.1f ms, fastest %.1f ms" % (s["n"], s["average"], s["median"], s["p95"], s["slowest"], s["fastest"])


def run_cases():
    out = []
    for name in ("case_1_single_retiree", "case_2_working_couple", "case_3_early_retired_couple_with_annuity"):
        p = retirement.load_json(ROOT / "test_cases" / name / "persona.json")
        c = retirement.load_json(ROOT / "test_cases" / name / "ci.json")
        t0 = time.perf_counter()
        r = retirement.project(p, c)
        dt = time.perf_counter() - t0
        lat = r["run_record"]["tax_engine_latency"]
        out.append((name, len(r["path"]), dt, lat))
    return out


def main():
    rows, fed, state, total = run_tax_check()
    n = len(rows)
    ok = [r for r in rows if r["federal"] == "ok"]
    with_state = [r for r in ok if r["state_value"] is not None]
    by_reason = collections.Counter()
    by_state = collections.defaultdict(collections.Counter)
    for r in ok:
        if r["state_value"] is None:
            code = (r["reason"] or "").split("(")[-1].rstrip(")") if r["reason"] else "?"
            code = code.split(",")[0].strip()
            by_reason[code] += 1
            by_state[r["state"]][r["scenario"][:7]] += 1
    refused = [r for r in rows if r["federal"] != "ok"]
    lines = ["# Does the tax engine work on all the supplied personas?", "",
             "Measured %s by `tools/measure.py` on the 54 persona records in `inputs/PERSONAS_FINAL` (schema 0.12.0, converted to 0.9.0 for the engine), "
             "each in two situations (%d runs). Tax engine: branch tax_person2, commit b897b4f. Sample investment income in every run, from the real payment data: "
             "a 300,000 holding of VTI and a 150,000 holding of BND for a year, plus a 6,000 long-term gain. The retired situation adds Social Security from the "
             "persona and a 40,000 taxable IRA withdrawal at the age of 70. **This checks that the engine accepts the data and what it refuses; it does not check that the figures are right.**" % (TODAY, n), "",
             "## Result", "",
             "| | Runs | Share |", "|---|---|---|",
             "| Federal tax computed | %d of %d | %.0f%% |" % (len(ok), n, 100 * len(ok) / n),
             "| Federal tax refused | %d | %.0f%% |" % (len(refused), 100 * len(refused) / n),
             "| State tax computed (of the runs with federal tax) | %d of %d | %.0f%% |" % (len(with_state), len(ok), 100 * len(with_state) / max(len(ok), 1)),
             "| State tax left empty | %d | %.0f%% |" % (len(ok) - len(with_state), 100 * (len(ok) - len(with_state)) / max(len(ok), 1)), ""]
    for sc in sorted({r["scenario"] for r in ok}):
        sub = [r for r in ok if r["scenario"] == sc]
        lines.append("- %s: state tax computed in %d of %d runs." % (sc, sum(1 for r in sub if r["state_value"] is not None), len(sub)))
    lines += ["", "## Why state tax was left empty", "", "| Reason given by the tax engine | Runs |", "|---|---|"]
    lines += ["| %s | %d |" % (k, v) for k, v in by_reason.most_common()]
    lines += ["", "## States affected (runs with an empty state tax)", "", "| State | Working | Retired at 70 |", "|---|---|---|"]
    for st in sorted(by_state, key=lambda s: str(s)):
        lines.append("| %s | %d | %d |" % (st, by_state[st].get("working", 0), by_state[st].get("retired", 0)))
    if refused:
        lines += ["", "## Federal refusals", ""] + ["- %s (%s): %s" % (r["persona"], r["scenario"], r["reason"]) for r in refused[:20]]
    lines += ["", "The state figure, where computed, is before the state's own additions and subtractions (retirement income, Social Security), "
              "which the tax engine says it cannot derive. See `ASSUMPTIONS.md` RE-88."]
    (ROOT / "TAX_ENGINE_CHECK.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    cases = run_cases()
    construct = []
    for _ in range(3):
        t0 = time.perf_counter(); RealTax(PERSONAS[0], {"last_age": 100}); construct.append(time.perf_counter() - t0)
    lat = ["# Latency", "", "Measured %s by `tools/measure.py`. Machine: %s, Python %s. Rerun the script to refresh this file; it measures, it never estimates. Worst cases (many events, many records, every state): `LATENCY_STRESS.md`, from `tools/stress_latency.py`." % (TODAY, platform.platform(), platform.python_version()), "",
           "## The tax engine, one yearly call (milliseconds)", "",
           "Over the 108 runs of `TAX_ENGINE_CHECK.md` (54 personas, two situations; each call is a different household).", "",
           "| Part | " + " | ".join(["average", "median", "95th percentile", "slowest", "fastest"]) + " |", "|---|---|---|---|---|---|"]
    for label, xs in (("Federal return", fed), ("State tax (asked on every call)", state), ("Both, including the adapter", total)):
        s = stats(xs)
        lat.append("| %s (%d calls) | %.1f | %.1f | %.1f | %.1f | %.1f |" % (label, s["n"], s["average"], s["median"], s["p95"], s["slowest"], s["fastest"]))
    lat += ["", "Starting the tax engine once (loading its rules): %s seconds." % ", ".join("%.2f" % x for x in construct), "",
            "## The retirement engine, one full run to age 100 on the fixed-rate path (seconds)", "",
            "| Test case | Years projected | Whole run | Tax engine calls | Time inside the tax engine | Average per call (ms) | Slowest call (ms) | Repeat requests answered from memory |", "|---|---|---|---|---|---|---|---|"]
    for name, yrs, dt, l in cases:
        lat.append("| %s | %d | %.1f | %d | %.1f | %s | %s | %d |" % (name, yrs, dt, l["calls"], l["total_seconds"], l["average_ms"], l["slowest_ms"], l["repeat_requests_answered_from_memory"]))
    worst_calls = max(l["calls"] / yrs for _, yrs, _, l in cases)
    avg_ms = statistics.mean(total)
    lat += ["", "## What this means for many simulated paths", "",
            "The tax engine answers about %.0f calls a second on this machine (average call %.0f ms). The most calls per projected year in the runs above is %.1f. "
            "A projection of 40 years therefore needs about %.0f tax calls per path, or about %.1f seconds of tax time per path. "
            "At 1,000 paths that is about %.0f minutes if nothing is shared between paths (repeat requests are answered from memory only inside one run)."
            % (1000 / avg_ms, avg_ms, worst_calls, 40 * worst_calls, 40 * worst_calls * avg_ms / 1000, 1000 * 40 * worst_calls * avg_ms / 1000 / 60),
            "This is arithmetic on the measurements above, not a measurement of a 1,000-path run."]
    (ROOT / "LATENCY.md").write_text("\n".join(lat) + "\n", encoding="utf-8")
    print("\n".join(lines[:22])); print(); print("\n".join(lat[:24]))


if __name__ == "__main__":
    main()

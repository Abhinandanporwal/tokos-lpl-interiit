"use client";

import { useState } from "react";
import {
  startBacktest, pollBacktest, getBacktest,
  type Backtest, type BacktestMetrics,
} from "@/lib/api";
import { type Draft, draftForEngine } from "@/lib/store";
import { Rule } from "./Editorial";

/* ---------------------------------------------------------------------------
   Historical back-testing, three portfolios on one set of months.

   What the client holds, what the advisor proposed, and what the engine
   recommends -- tested over the same window so the differences are the
   portfolios and not the calendar. Problem statement 3.1 asks for exactly
   this, over 1, 3, 5 and 10-year periods.

   Charting choices, deliberately:
   - Grouped bars from a common zero, not lines. The question is "which of
     these three, over that period", which is a comparison of magnitudes at
     a few discrete points -- bars answer it; a line implies a path through
     the periods that does not exist.
   - One axis. Return and drawdown are different quantities on different
     scales, so they get two charts rather than two y-axes on one.
   - Colour follows the portfolio, never its rank, so a portfolio keeps its
     colour when the order changes.
   - A legend always, and the value written on each bar: nobody should have
     to measure a bar against an axis to read a return.
--------------------------------------------------------------------------- */

/** Fixed, by entity. Current is the incumbent blue the rest of the app uses
 *  for it; the recommendation is the orange it uses elsewhere. */
const COLOUR = ["var(--c1)", "var(--c2)", "var(--c3)"];

const pc = (v: number | null | undefined, dp = 1) =>
  v === null || v === undefined ? null : `${(v * 100).toFixed(dp)}%`;

export function BacktestPanel({
  runId, persona,
}: { runId: string; persona: Draft | null }) {
  const [state, setState] = useState<"idle" | "running" | "done" | "failed">("idle");
  const [data, setData] = useState<Backtest | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  const run = async () => {
    if (!persona) return;
    setState("running"); setProblem(null);
    try {
      // `run_id` means the server takes the persona from that run, so this
      // one is a fallback -- but it still reaches the same `build_persona`,
      // and a rate-mode draft without the need is refused there.
      const { backtest_id } = await startBacktest({
        persona: draftForEngine(persona), run_id: runId,
      });
      pollBacktest(backtest_id, async (ok, err) => {
        if (!ok) { setState("failed"); setProblem(err ?? null); return; }
        try {
          setData(await getBacktest(backtest_id));
          setState("done");
        } catch (e) {
          setState("failed");
          setProblem(e instanceof Error ? e.message : "could not read the result");
        }
      });
    } catch (e) {
      setState("failed");
      setProblem(e instanceof Error ? e.message : "the back-test did not start");
    }
  };

  if (state === "idle") {
    return (
      <>
        <Rule label="back-tested on real history" n="1, 3, 5 and 10 years" />
        <div className="flex items-baseline gap-6">
          <button className="btn px-6 py-[11px] text-[13.5px]" onClick={run} disabled={!persona}>
            Back-test these portfolios
          </button>
          <span className="max-w-[56ch] text-[12.5px] leading-[1.6] text-[var(--muted)]">
            The current portfolio, the advisor&rsquo;s proposal and the recommended one,
            over the same months, net of fees, trading costs and tax. Takes about
            half a minute.
          </span>
        </div>
      </>
    );
  }

  if (state === "running") {
    return (
      <>
        <Rule label="back-tested on real history" n="running" />
        <p className="m-0 text-[13px] text-[var(--muted)]">
          Replaying each portfolio month by month through the price history…
        </p>
      </>
    );
  }

  if (state === "failed" || !data) {
    return (
      <>
        <Rule label="back-tested on real history" n="unavailable" />
        <p className="m-0 max-w-[80ch] text-[13px] leading-[1.6] text-[var(--ink-2)]">
          The back-test did not run{problem ? `: ${problem}` : "."} No historical
          figures are shown rather than figures from a run that did not finish.
        </p>
      </>
    );
  }

  const periods = Object.keys(data.by_period);
  const names = Array.from(
    new Set(periods.flatMap((p) => Object.keys(data.by_period[p].by_portfolio))),
  );
  const colourOf = (n: string) => COLOUR[names.indexOf(n) % COLOUR.length];
  const at = (period: string, name: string): BacktestMetrics | null =>
    data.by_period[period]?.by_portfolio?.[name] ?? null;

  return (
    <>
      <Rule label="back-tested on real history"
            n={data.window ? `${data.window[0]} → ${data.window[1]}` : "no common window"} />

      <p className="m-0 mb-5 max-w-[88ch] text-[13px] leading-[1.6] text-[var(--muted)]">
        Each portfolio replayed through the <b>same</b> months, net of fees, trading
        costs and tax, so the differences are the portfolios and not the calendar.
        {data.flags.length > 0 && (
          <> <b className="text-[var(--warn)]">{data.flags[0]}</b></>
        )}
      </p>

      <Legend names={names} colourOf={colourOf} />

      <Grouped title="Return a year, net of everything"
               note="after fees, trading costs and tax. The gross figure is in the table below."
               periods={periods} names={names} colourOf={colourOf}
               value={(p, n) => at(p, n)?.cagr_net_tax ?? null} />

      <Grouped title="Worst fall from a peak"
               note="the deepest drop before recovering, over the same period. Shown apart from return because they are different quantities, one chart, one scale."
               periods={periods} names={names} colourOf={colourOf}
               value={(p, n) => at(p, n)?.max_drawdown ?? null} invert />

      <h3 className="mt-9 mb-2 text-[11px] font-semibold uppercase tracking-[0.16em] text-[var(--muted)]">
        Gross against net, and what sits between them
      </h3>
      <table className="w-full text-[12.5px]">
        <thead>
          <tr className="border-b border-[var(--ink)] text-left text-[10px] uppercase tracking-[0.1em] text-[var(--muted)]">
            <th className="pb-2 pr-3">Portfolio</th>
            <th className="pb-2 pr-3">Period</th>
            <th className="pb-2 pr-3 text-right">Gross</th>
            <th className="pb-2 pr-3 text-right">After fees</th>
            <th className="pb-2 pr-3 text-right">After tax</th>
            <th className="pb-2 pr-3 text-right">Volatility</th>
            <th className="pb-2 pr-3 text-right">Worst 12m</th>
            <th className="pb-2 text-right">Sharpe</th>
          </tr>
        </thead>
        <tbody>
          {names.flatMap((n) =>
            periods.map((p) => {
              const r = at(p, n);
              if (!r || r.status !== "ok") return null;
              return (
                <tr key={`${n}-${p}`} className="border-b border-[var(--rule)]">
                  <td className="py-[6px] pr-3">
                    <i className="mr-2 inline-block h-[8px] w-[8px]"
                       style={{ background: colourOf(n) }} />
                    {n}
                  </td>
                  <td className="num py-[6px] pr-3">{p}</td>
                  <td className="num py-[6px] pr-3 text-right">{pc(r.cagr_gross, 2) ?? "—"}</td>
                  <td className="num py-[6px] pr-3 text-right">{pc(r.cagr_net_fees, 2) ?? "—"}</td>
                  <td className="num py-[6px] pr-3 text-right font-semibold">
                    {pc(r.cagr_net_tax, 2) ?? "—"}
                  </td>
                  <td className="num py-[6px] pr-3 text-right">{pc(r.volatility, 1) ?? "—"}</td>
                  <td className="num py-[6px] pr-3 text-right">{pc(r.worst_12m, 1) ?? "—"}</td>
                  <td className="num py-[6px] text-right">
                    {r.sharpe === null || r.sharpe === undefined ? "—" : r.sharpe.toFixed(2)}
                  </td>
                </tr>
              );
            }),
          )}
        </tbody>
      </table>

      <p className="mt-4 max-w-[88ch] text-[11.5px] leading-[1.6] text-[var(--muted)]">
        <b className="text-[var(--ink-2)]">Past results are evidence about how these
        portfolios behave, not a guarantee of what they will return.</b> Tested over{" "}
        {data.window ? `${data.window[0]} to ${data.window[1]}` : "each portfolio's own months"}{" "}
        using published total-return series, or a labelled proxy where a holding has none.
        Back-test engine {data.engine_version} &middot; {data.seconds}s.
      </p>
    </>
  );
}

function Legend({ names, colourOf }: { names: string[]; colourOf: (n: string) => string }) {
  return (
    <div className="mb-5 flex flex-wrap gap-x-7 gap-y-2 text-[12px]">
      {names.map((n) => (
        <span key={n} className="flex items-center gap-2">
          <i className="inline-block h-[9px] w-[9px]" style={{ background: colourOf(n) }} />
          {n}
        </span>
      ))}
    </div>
  );
}

/** Grouped bars from a common zero: one group per period, one bar per portfolio. */
function Grouped({
  title, note, periods, names, colourOf, value, invert,
}: {
  title: string;
  note: string;
  periods: string[];
  names: string[];
  colourOf: (n: string) => string;
  value: (period: string, name: string) => number | null;
  /** Drawdowns are negative; draw their magnitude and keep the sign in the label. */
  invert?: boolean;
}) {
  const all = periods.flatMap((p) => names.map((n) => value(p, n)))
    .filter((v): v is number => v !== null);
  if (!all.length) return null;
  const max = Math.max(...all.map(Math.abs), 0.0001);

  const ROW = 22, GAP = 10, PAD = 118, W = 640;
  const groupH = names.length * ROW + GAP;
  const H = periods.length * groupH + 6;

  return (
    <div className="mb-8">
      <h3 className="mb-1 text-[11px] font-semibold uppercase tracking-[0.16em] text-[var(--muted)]">
        {title}
      </h3>
      <p className="m-0 mb-3 max-w-[80ch] text-[11.5px] leading-[1.5] text-[var(--muted)]">{note}</p>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label={title}>
        <line x1={PAD} y1={0} x2={PAD} y2={H - 4} stroke="var(--axis)" strokeWidth={1} />
        {periods.map((p, gi) =>
          names.map((n, ni) => {
            const v = value(p, n);
            const y = gi * groupH + ni * ROW + 3;
            if (v === null) {
              return (
                <text key={`${p}-${n}`} x={PAD + 6} y={y + 12}
                      className="fill-[var(--faint)] text-[10px]">not computed</text>
              );
            }
            const w = (Math.abs(v) / max) * (W - PAD - 70);
            return (
              <g key={`${p}-${n}`}>
                <rect x={PAD} y={y} width={w} height={ROW - 7} fill={colourOf(n)} />
                <text x={PAD + w + 7} y={y + 12}
                      className="num fill-[var(--ink-2)] text-[10.5px] font-semibold">
                  {`${invert && v < 0 ? "−" : v < 0 ? "−" : ""}${(Math.abs(v) * 100).toFixed(1)}%`}
                </text>
              </g>
            );
          }),
        )}
        {periods.map((p, gi) => (
          <text key={p} x={PAD - 10} y={gi * groupH + (names.length * ROW) / 2 + 4}
                textAnchor="end" className="num fill-[var(--ink-2)] text-[11px] font-semibold">
            {p}
          </text>
        ))}
      </svg>
    </div>
  );
}

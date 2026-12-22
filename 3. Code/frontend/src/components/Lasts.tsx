"use client";

import { useRef, useState } from "react";
import {
  startProjection, pollProjection, getProjectionResult,
  type Projection, type Quantity,
} from "@/lib/api";
import { excludedValue, loadCiRecord, type CiAccount } from "@/lib/ci-store";
import { type Draft, draftForEngine } from "@/lib/store";

/* ---------------------------------------------------------------------------
   "Will this last?" -- the retirement engine on the current portfolio alone,
   before anyone has proposed an alternative.

   Asked on a button rather than on every edit: it simulates the client's whole
   remaining life through a full tax return each year, which is tens of
   seconds, and this is a page people are still typing into. Repeat asks are
   free -- the id is a hash of the inputs, so an unchanged portfolio is served
   from disk.
--------------------------------------------------------------------------- */

const num = (q: Quantity | null | undefined) =>
  q && q.value !== null && q.value !== undefined ? Number(q.value) : null;

const usd = (v: number | null) =>
  v === null ? "—" : `$${Math.round(v).toLocaleString("en-US")}`;

/** Money, compactly, for an axis that has to fit $0 and $68M side by side. */
const usdAxis = (v: number) => {
  const a = Math.abs(v);
  if (a >= 1e9) return `$${(v / 1e9).toFixed(a >= 1e10 ? 0 : 1)}B`;
  if (a >= 1e6) return `$${(v / 1e6).toFixed(a >= 1e7 ? 0 : 1)}M`;
  if (a >= 1e3) return `$${Math.round(v / 1e3)}K`;
  return `$${Math.round(v)}`;
};

/* ---------------------------------------------------------------------------
   Money by age.

   The curve below this one answers "is there any money left" -- a probability.
   This answers "how much", which is a different question and the one an
   advisor reads first: whether the portfolio drains steadily, holds flat, or
   grows a long tail.

   A band and a line, not four lines. The three series are percentiles of the
   SAME quantity, so they are one reading, and colour would imply three
   entities. The band is the tenth to the ninetieth at each age; the line is
   the middle.

   What the band is NOT: three lives. The p10 curve is "the tenth-worst
   outcome at each age" -- no single simulated life follows it. That is said
   under the chart rather than left for a reader to assume.
--------------------------------------------------------------------------- */
function WealthFan({
  fan, paths,
}: {
  fan: { ages: number[]; p10: number[]; p50: number[]; p90: number[]; n: number[] };
  paths: number;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const { ages } = fan;
  if (ages.length < 2) return null;

  const W = 620, H = 150, PAD = 4;
  const a0 = ages[0], a1 = ages[ages.length - 1];

  // The band is the worst tenth to the MIDDLE, not to the best tenth, and
  // that is a decision about the question rather than about the drawing.
  //
  // On a real client the top decile ran to $68.8M while the median never left
  // $1–5M. Drawing both on one linear axis squashed the median into the
  // bottom quarter of the frame; cutting the frame to keep the median legible
  // clipped the upper edge at 47 of 66 ages, which is a flat lid that says
  // nothing. Either way the chart stopped answering the question it is for:
  // does the money hold, and how bad does it get.
  //
  // So the upside stays -- as a figure, in the caption and on hover, where a
  // number belongs -- and the shape shows the part a reader can act on. The
  // axis then fits the data with nothing clipped and nothing rescaled.
  const peak = Math.max(...fan.p90, 1);
  const top = Math.max(...fan.p50, ...fan.p10, 1) * 1.1;
  const peakAge = ages[fan.p90.indexOf(peak)];
  const x = (age: number) => ((age - a0) / Math.max(1, a1 - a0)) * W;
  const y = (v: number) =>
    PAD + (1 - Math.min(v, top) / top) * (H - PAD);

  const path = (vals: number[]) =>
    ages.map((a, i) => `${x(a).toFixed(1)},${y(vals[i]).toFixed(1)}`).join(" ");
  // The band drawn as one closed shape: p90 out, p10 back.
  const band = `${path(fan.p50)} ${ages
    .map((a, i) => `${x(a).toFixed(1)},${y(fan.p10[i]).toFixed(1)}`)
    .reverse()
    .join(" ")}`;

  // Four gridlines, on round money, never more. The axis is evidence, not
  // decoration, and a line every $250K on a $9M chart is noise.
  const step = Math.pow(10, Math.floor(Math.log10(top))) / 2;
  const lines: number[] = [];
  for (let v = 0; v <= top; v += step) lines.push(v);
  while (lines.length > 5) {
    for (let i = lines.length - 2; i > 0; i -= 2) lines.splice(i, 1);
  }

  const i = hover === null ? null : ages.indexOf(hover);
  // Where the worst tenth hits zero: the first age at which a tenth of the
  // simulated lives have nothing left. Worth a mark; it is the headline the
  // band is otherwise only implying.
  const p10Zero = ages.find((_, k) => fan.p10[k] <= 0) ?? null;

  return (
    <div>
      <svg viewBox={`-44 0 ${W + 60} ${H + 20}`} className="w-full" role="img"
           aria-label="portfolio value by age: the worst tenth to the middle of every simulated path"
           onMouseLeave={() => setHover(null)}>
        {lines.map((v) => (
          <g key={v}>
            <line x1={0} x2={W} y1={y(v)} y2={y(v)} stroke="var(--rule-2)" strokeWidth={1} />
            <text x={-8} y={y(v) + 3.5} fontSize={10} textAnchor="end" fill="var(--muted)">
              {usdAxis(v)}
            </text>
          </g>
        ))}

        <polygon points={band} fill="var(--c1)" opacity={0.16} />
        {p10Zero !== null && (
          <line x1={x(p10Zero)} x2={x(p10Zero)} y1={0} y2={H}
                stroke="var(--warn)" strokeWidth={1} strokeDasharray="3 3" />
        )}
        <polyline points={path(fan.p50)} fill="none" stroke="var(--c1)"
                  strokeWidth={2} strokeLinejoin="round" />

        {/* The middle line's last value, written where it ends. Nobody should
            measure a line against an axis to read the headline. */}
        <text x={W + 5} y={y(fan.p50[fan.p50.length - 1]) + 3.5} fontSize={10.5}
              fill="var(--ink-2)" className="num">
          {usdAxis(fan.p50[fan.p50.length - 1])}
        </text>

        {i !== null && i >= 0 && (
          <g>
            <line x1={x(ages[i])} x2={x(ages[i])} y1={0} y2={H}
                  stroke="var(--ink-2)" strokeWidth={1} opacity={0.45} />
            {([fan.p90[i], fan.p50[i], fan.p10[i]] as number[]).map((v, k) => (
              <circle key={k} cx={x(ages[i])} cy={y(v)} r={k === 1 ? 4 : 3}
                      fill="var(--c1)" stroke="var(--surface)" strokeWidth={2} />
            ))}
          </g>
        )}

        {/* One transparent band per age: the hit target is the column, not the
            2px line, so hovering does not demand precision. */}
        {ages.map((a, k) => (
          <rect key={a} x={x(a) - W / (ages.length - 1) / 2} y={0}
                width={W / (ages.length - 1)} height={H} fill="transparent"
                onMouseEnter={() => setHover(a)} />
        ))}

        {[a0, Math.round((a0 + a1) / 2), a1].map((age) => (
          <text key={age} x={x(age)} y={H + 15} fontSize={10}
                textAnchor={age === a0 ? "start" : age === a1 ? "end" : "middle"}
                fill="var(--muted)">age {age}</text>
        ))}
      </svg>

      <div className="mt-[2px] min-h-[16px] text-[11px] text-[var(--muted)]">
        {i !== null && i >= 0 ? (
          <span className="num text-[var(--ink-2)]">
            age {ages[i]}, middle {usd(fan.p50[i])} · worst tenth {usd(fan.p10[i])} ·
            best tenth {usd(fan.p90[i])}
            {fan.n?.[i] !== undefined && fan.n[i] < paths ? ` · ${fan.n[i]} of ${paths} paths reach this age` : ""}
          </span>
        ) : (
          <>
            {p10Zero !== null
              ? `the band touches zero at age ${p10Zero}: from there, at least a tenth of the simulated lives have nothing left`
              : "the worst tenth never reaches zero, in this simulation the money outlasts the client on every path shown"}
            {" · "}
            the best tenth reaches <b className="text-[var(--ink-2)]">{usdAxis(peak)}</b> by
            age {peakAge}, far above this frame, hover for it at any age
          </>
        )}
      </div>
    </div>
  );
}

/** The shape of lasting: share of simulated lives still holding money, by age. */
function SurvivalCurve({ curve }: { curve: Record<string, number> }) {
  const ages = Object.keys(curve).map(Number).sort((a, b) => a - b);
  if (ages.length < 2) return null;
  const a0 = ages[0];
  const a1 = ages[ages.length - 1];
  const W = 620;
  const H = 130;
  // A 2px stroke centred on y=0 loses half its width to the viewBox edge, and
  // the best possible answer -- never runs short -- is exactly that line. Pad
  // the top so the good case is the one you can actually see.
  const PAD = 3;
  const x = (age: number) => ((age - a0) / Math.max(1, a1 - a0)) * W;
  const y = (share: number) => PAD + (1 - share) * (H - PAD);

  const pts = ages.map((age) => `${x(age).toFixed(1)},${y(curve[String(age)]).toFixed(1)}`);
  // Filled, not just stroked. A portfolio that never runs short is a flat line
  // along the top, which against a gridline reads as an empty chart -- the
  // area makes "funded the whole way" something you can see.
  const area = `0,${H} ${pts.join(" ")} ${W},${H}`;
  const firstFall = ages.find((age) => curve[String(age)] < 0.999) ?? null;

  return (
    <div>
      {/* The percentages live inside the SVG, on the axis they measure. As HTML
          beside it they tracked the box height -- which includes the age strip
          -- so "0%" sat a row below the zero line it named. In here they are
          placed by the same y() as the data. */}
      <svg viewBox={`-36 0 ${W + 36} ${H + 20}`} className="w-full" role="img"
           aria-label="share of simulated lives still holding money, by age">
        {([[0, "0%"], [0.5, "50%"], [1, "100%"]] as [number, string][]).map(([g, t]) => (
          <g key={t}>
            <line x1={0} x2={W} y1={y(g)} y2={y(g)}
                  stroke="var(--rule-2)" strokeWidth={1} />
            <text x={-8} y={y(g) + 3.5} fontSize={10} textAnchor="end"
                  fill="var(--muted)">{t}</text>
          </g>
        ))}
        <polygon points={area} fill="var(--c1)" opacity={0.14} />
        {firstFall !== null && (
          <line x1={x(firstFall)} x2={x(firstFall)} y1={0} y2={H}
                stroke="var(--warn)" strokeWidth={1} strokeDasharray="3 3" />
        )}
        <polyline points={pts.join(" ")} fill="none"
                  stroke="var(--c1)" strokeWidth={2} strokeLinejoin="round" />
        {[a0, Math.round((a0 + a1) / 2), a1].map((age) => (
          <text key={age} x={x(age)} y={H + 15} fontSize={10}
                textAnchor={age === a0 ? "start" : age === a1 ? "end" : "middle"}
                fill="var(--muted)">age {age}</text>
        ))}
      </svg>
      <div className="mt-[2px] text-[11px] text-[var(--muted)]">
        {firstFall === null
          ? "the line never falls \u2014 in every simulated life the money outlasts the client"
          : `the line first falls at age ${firstFall}: that is where the earliest life runs short`}
      </div>
    </div>
  );
}

export function Lasts({
  persona,
  personaRecord,
  accounts,
  disabled,
  note,
}: {
  persona: Draft;
  /** The uploaded persona record, when there is one. Sent in preference to
   *  the flat draft: a draft makes the server build a persona and stamp it
   *  with TODAY, while the CI record keeps its own valuation date, and the
   *  engine refuses the pair -- "tax_year or valuation_date differ from the
   *  persona". Nothing about the client changed; the clock did. */
  personaRecord?: Record<string, unknown> | null;
  accounts: CiAccount[];
  /** The portfolio is not yet in a state worth projecting. */
  disabled?: boolean;
  note?: string;
}) {
  const [state, setState] = useState<"idle" | "running" | "done" | "failed">("idle");
  const [elapsed, setElapsed] = useState(0);
  const [result, setResult] = useState<Projection | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const stop = useRef<null | (() => void)>(null);

  const run = async () => {
    setState("running");
    setProblem(null);
    setElapsed(0);
    const t0 = Date.now();
    const tick = setInterval(() => setElapsed(Math.round((Date.now() - t0) / 1000)), 1000);
    try {
      const started = await startProjection({
        // Same rule as the run: the projection route normalises through the
        // same `build_persona`, so a rate-mode draft must carry the need.
        persona: personaRecord ?? draftForEngine(persona),
        accounts,
        // Send the uploaded record whole when there is one: rebuilding it
        // from `accounts` lost the excluded value, and then every holding's
        // price_series.series_ref, and the engine refused the portfolio both
        // times. The excluded value still goes along for the hand-entered
        // case, where there is no record to send.
        ci: loadCiRecord() ?? undefined,
        excluded_value: excludedValue(),
      });
      stop.current = pollProjection(
        started.projection_id,
        () => {},
        async (s) => {
          clearInterval(tick);
          // Read the artifact even when the set says "unavailable": a refusal
          // IS the answer, and the useful part of it is per-candidate. Going
          // on the status alone prints the word "unavailable" when the engine
          // has written a sentence naming the field to go and fill in.
          let set = null;
          try {
            set = await getProjectionResult(started.projection_id);
          } catch {
            /* no artifact at all: fall through to the status below */
          }
          const one = set ? Object.values(set.by_candidate)[0] ?? null : null;
          if (!one) {
            setState("failed");
            setProblem(s.error?.reason?.code ?? s.status);
            return;
          }
          if (one.status !== "ok") {
            setState("failed");
            // The engine's own words: "this annuity has no crediting rate, so
            // its growth cannot be computed" tells an advisor what to go and
            // ask. Anything we substituted would tell them less.
            setProblem(String(one?.reason?.params?.text ?? one?.reason?.code
                              ?? "the engine could not project this portfolio"));
            return;
          }
          setResult(one);
          setState("done");
        },
      );
    } catch (e) {
      clearInterval(tick);
      setState("failed");
      setProblem(e instanceof Error ? e.message : "could not reach the projection engine");
    }
  };

  const p = result ? num(result.p_success) : null;
  const oneSided = (result?.p_success_stderr.caveat ?? "").startsWith("bound");
  const bound = result ? num(result.p_success_stderr) : null;
  const depletion = result ? num(result.depletion_age_median) : null;
  // The projection ends at an age; a wealth figure without it is meaningless,
  // and sixty years of compounding makes a plausible number look absurd.
  const lastAge = result
    ? Math.max(...Object.keys(result.money_left_curve).map(Number).filter(Number.isFinite))
    : null;

  return (
    <>
      {/* This block lives on /proposals, which is drawn in the Tokos intake
          language. The editorial `Rule` and the square `.btn` it used to open
          with were the old identity and came out as a serif headline in the
          middle of a rounded white panel. The projection itself is unchanged. */}
      <div className="mt-[22px] mb-3 flex items-baseline gap-3">
        <span className="text-[9.5px] font-semibold uppercase tracking-[0.14em] text-[var(--wp-muted)]">
          Will it last
        </span>
        <span className="h-px flex-1 bg-[var(--wp-line)]" />
        {result && (
          <span className="text-[10px] text-[var(--wp-muted)]">
            {result.paths} simulated lives
          </span>
        )}
      </div>

      {state === "idle" && (
        <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
          <button onClick={run} disabled={disabled} className="wp-pill wp-pill-sm">
            Project this portfolio
          </button>
          <span className="max-w-[52ch] text-[12px] leading-[1.6] text-[var(--wp-muted)]">
            {note ??
              "Simulates this portfolio through the client's remaining life, market paths, withdrawals and a full tax return each year. Takes under a minute."}
          </span>
        </div>
      )}

      {state === "running" && (
        <div className="text-[12.5px] text-[var(--wp-muted)]">
          <span className="num">{elapsed}s</span>, simulating the client&rsquo;s remaining
          life, a tax return a year on every path.
        </div>
      )}

      {state === "failed" && (
        <div className="rounded-[20px] bg-[var(--wp-bad-bg)] px-[18px] py-[14px] text-[var(--wp-bad)]">
          <div className="text-[12.5px] font-bold">The projection did not run</div>
          <p className="m-0 mt-[6px] max-w-[62ch] text-[11.5px] leading-[1.5] opacity-[0.92]">
            {problem}
          </p>
          <button onClick={run} className="mt-3 text-[11.5px] font-bold underline underline-offset-2">
            try again
          </button>
        </div>
      )}

      {state === "done" && result && (
        <>
          <div className="grid grid-cols-3 gap-10">
            <div>
              <div className="num text-[30px] font-bold leading-none tracking-[-0.03em]">
                {depletion === null ? "Never" : `Age ${Math.round(depletion)}`}
              </div>
              <div className="mt-[9px] text-[11.5px] leading-[1.4] text-[var(--muted)]">
                {depletion === null
                  ? "no simulated life ran out of money"
                  : "the money runs out, in the middle case"}
              </div>
            </div>
            <div>
              <div className="num text-[30px] font-bold leading-none tracking-[-0.03em]">
                {p === null ? "—" : `${(p * 100).toFixed(1)}%`}
              </div>
              <div className="mt-[9px] text-[11.5px] leading-[1.4] text-[var(--muted)]">
                of lives meet the spending need
                {bound !== null && (
                  <>
                    {" "}· {oneSided ? "at most" : "±"} {(bound * 100).toFixed(1)} pts
                  </>
                )}
              </div>
            </div>
            <div>
              <div className="num text-[30px] font-bold leading-none tracking-[-0.03em]">
                {usd(num(result.wealth_median))}
              </div>
              <div className="mt-[9px] text-[11.5px] leading-[1.4] text-[var(--muted)]">
                left at age {lastAge ?? 100} in 2026 dollars, middle case ·{" "}
                {usd(num(result.wealth_p10))} to {usd(num(result.wealth_p90))}
              </div>
            </div>
          </div>

          {/* Two charts, not one with two axes. "How much money" and "what
              share of lives still have any" are different quantities on
              different scales; sharing an axis would be the dual-axis
              mistake, and nothing is gained by it. Money goes first: it is
              the question an advisor asks before the probability. */}
          {result.wealth_by_age?.ages?.length ? (
            <div className="mt-9 max-w-[660px]">
              <div className="mb-2 text-[11px] font-semibold uppercase tracking-[0.14em] text-[var(--muted)]">
                what the portfolio is worth, by age
              </div>
              <WealthFan fan={result.wealth_by_age} paths={result.paths} />
              <p className="m-0 mt-2 max-w-[66ch] text-[11.5px] leading-[1.55] text-[var(--muted)]">
                The line is the middle outcome at each age; the shaded band runs
                from the worst tenth up to it. The best tenth is far above the
                frame and is given as a figure instead, a tail fifty times the
                middle has no shape worth drawing next to it.{" "}
                <b>The band is not a life</b>, its lower edge is the tenth-worst
                result <i>at that age</i>, and no single simulated path follows
                it from end to end.
              </p>
            </div>
          ) : null}

          <div className="mt-9 max-w-[660px]">
            <div className="mb-2 text-[11px] font-semibold uppercase tracking-[0.14em] text-[var(--muted)]">
              share of lives with money left, by age
            </div>
            <SurvivalCurve curve={result.money_left_curve} />
          </div>

          <p className="m-0 mt-7 max-w-[66ch] text-[12px] leading-[1.6] text-[var(--muted)]">
            The current portfolio only, nothing has been proposed yet. These are
            simulated outcomes, not a forecast: {result.paths} market paths, each with
            its own tax return every year.
            {oneSided && p === 1 && (
              <> No path ran short, which is not the same as none ever could, with{" "}
                {result.paths} paths the failure rate could still be as high as{" "}
                {((bound ?? 0) * 100).toFixed(1)}%.</>
            )}
          </p>
        </>
      )}
    </>
  );
}

"use client";

import { SLEEVES, type Sleeve } from "@/lib/sleeves";

/* ---------------------------------------------------------------------------
   Three portfolios on one axis.

   Grouped bars, not pies: the question is "how much of each sleeve, and how
   does that differ between the three", which is a magnitude comparison. Pies
   would make the reader compare angles across three separate circles.

   The palette is the project's validated categorical set (c1/c2/c3). It was
   checked with the colour-vision validator at this exact combination --
   worst adjacent pair deltaE 9.2 deutan, 27.6 normal -- and the aqua sits
   below 3:1 contrast on this surface, so every series is also directly
   labelled and repeated in the table below. Identity never rests on colour.
--------------------------------------------------------------------------- */

export type Series = {
  key: string;
  label: string;
  colour: string;
  allocation: Record<string, number>;
  total: number | null;
};

const pctLabel = (v: number) => `${(v * 100).toFixed(0)}%`;

export function AllocationCompare({ series }: { series: Series[] }) {
  const rowH = 30;
  const gap = 2; // the surface gap between adjacent bars
  const barH = (rowH - gap * (series.length - 1)) / series.length;
  const labelW = 104;
  const valueW = 56;
  const width = 760;
  const plot = width - labelW - valueW;

  // One shared scale across every sleeve and series, so bar lengths are
  // comparable everywhere on the chart.
  const max = Math.max(
    0.1,
    ...series.flatMap((s) => SLEEVES.map((k) => s.allocation[k] ?? 0)),
  );

  return (
    <div>
      {/* legend: always present for >= 2 series */}
      <div className="mb-5 flex flex-wrap items-center gap-6">
        {series.map((s) => (
          <span key={s.key} className="flex items-center gap-2 text-[12.5px]">
            <span
              aria-hidden
              className="inline-block h-[10px] w-[10px] rounded-[2px]"
              style={{ background: s.colour }}
            />
            <span className="text-[var(--ink)]">{s.label}</span>
          </span>
        ))}
      </div>

      <svg
        width="100%"
        viewBox={`0 0 ${width} ${SLEEVES.length * (rowH + 16)}`}
        role="img"
        aria-label="Share of each portfolio by sleeve"
      >
        {SLEEVES.map((sleeve: Sleeve, row) => {
          const y0 = row * (rowH + 16);
          return (
            <g key={sleeve}>
              <text
                x={labelW - 12}
                y={y0 + rowH / 2 + 4}
                textAnchor="end"
                className="fill-[var(--ink)]"
                style={{ fontSize: 12.5 }}
              >
                {sleeve}
              </text>
              {series.map((s, i) => {
                const v = s.allocation[sleeve] ?? 0;
                const w = (v / max) * plot;
                const y = y0 + i * (barH + gap);
                return (
                  <g key={s.key}>
                    {/* 4px rounded data end, anchored to the baseline */}
                    <rect
                      x={labelW}
                      y={y}
                      width={Math.max(v > 0 ? 2 : 0, w)}
                      height={barH}
                      rx={w > 8 ? 4 : 1}
                      fill={s.colour}
                    />
                    {v > 0 && (
                      <text
                        x={labelW + Math.max(2, w) + 8}
                        y={y + barH / 2 + 3.5}
                        className="fill-[var(--ink-2)]"
                        style={{ fontSize: 10.5, fontFamily: "var(--mono, monospace)" }}
                      >
                        {pctLabel(v)}
                      </text>
                    )}
                  </g>
                );
              })}
              <line
                x1={labelW}
                x2={width - valueW}
                y1={y0 + rowH + 8}
                y2={y0 + rowH + 8}
                stroke="var(--rule)"
              />
            </g>
          );
        })}
      </svg>
    </div>
  );
}

/** The same three portfolios as numbers, so nothing depends on reading a bar. */
export function AllocationTable({ series }: { series: Series[] }) {
  return (
    <table className="mt-8 w-full border-collapse text-[13px]">
      <thead>
        <tr className="border-b border-[var(--ink)] text-left">
          <th className="pb-2 font-semibold">Sleeve</th>
          {series.map((s) => (
            <th key={s.key} className="pb-2 text-right font-semibold">
              <span className="flex items-center justify-end gap-2">
                <span
                  aria-hidden
                  className="inline-block h-[8px] w-[8px] rounded-[2px]"
                  style={{ background: s.colour }}
                />
                {s.label}
              </span>
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {SLEEVES.map((sleeve) => (
          <tr key={sleeve} className="border-b border-[var(--rule-2)]">
            <td className="py-[7px]">{sleeve}</td>
            {series.map((s) => {
              const v = s.allocation[sleeve];
              return (
                <td key={s.key} className="num py-[7px] text-right">
                  {v === undefined ? (
                    <span className="text-[var(--muted)]">—</span>
                  ) : (
                    pctLabel(v)
                  )}
                </td>
              );
            })}
          </tr>
        ))}
        <tr>
          <td className="py-[9px] font-semibold">Value</td>
          {series.map((s) => (
            <td key={s.key} className="num py-[9px] text-right font-semibold">
              {s.total === null ? (
                <span className="text-[var(--muted)]">—</span>
              ) : (
                `$${Math.round(s.total).toLocaleString("en-US")}`
              )}
            </td>
          ))}
        </tr>
      </tbody>
    </table>
  );
}

/**
 * A single measure across the three portfolios. One axis, bars from a common
 * zero -- never two scales on one chart.
 */
export function MeasureBars({
  title,
  note,
  series,
  values,
  format,
  lowerIsBetter,
}: {
  title: string;
  note?: string;
  series: Series[];
  values: (number | null)[];
  format: (v: number) => string;
  lowerIsBetter?: boolean;
}) {
  const present = values.filter((v): v is number => v !== null && Number.isFinite(v));
  const best = present.length
    ? lowerIsBetter
      ? Math.min(...present)
      : Math.max(...present)
    : null;

  /* A diverging axis whenever anything is negative.
     Bars used to be drawn as |v| from the left edge, which made a $107k LOSS
     a longer bar than an $82k gain -- the worst option looked like the best.
     Zero now has a position on the axis and losses extend to its left. */
  const lo = Math.min(0, ...present);
  const hi = Math.max(0, ...present);
  const span = Math.max(1e-9, hi - lo);
  const zeroPct = (-lo / span) * 100;
  const diverging = lo < 0;

  return (
    <div>
      <div className="text-[13px] font-semibold tracking-[-0.01em]">{title}</div>
      {note && <div className="mt-1 text-[11.5px] leading-[1.5] text-[var(--muted)]">{note}</div>}
      <div className="mt-4 space-y-[10px]">
        {series.map((s, i) => {
          const v = values[i];
          return (
            <div key={s.key} className="flex items-center gap-3">
              <span className="w-[96px] shrink-0 text-[11.5px] text-[var(--ink-2)]">{s.label}</span>
              <span className="relative h-[12px] flex-1 bg-[rgba(11,11,11,0.04)]">
                {diverging && (
                  // The zero line, so a reader can see which side of nothing
                  // a bar is on without reading the number.
                  <span
                    className="absolute top-[-2px] h-[16px] w-px bg-[var(--rule-2)]"
                    style={{ left: `${zeroPct}%` }}
                  />
                )}
                {v !== null && Number.isFinite(v) && (
                  <span
                    className="absolute top-0 h-full"
                    style={{
                      left: `${v >= 0 ? zeroPct : zeroPct - (Math.abs(v) / span) * 100}%`,
                      width: `${Math.max(1.5, (Math.abs(v) / span) * 100)}%`,
                      background: s.colour,
                      // Only the data end is rounded; the end at zero stays
                      // square so the baseline reads as a baseline.
                      borderRadius: v >= 0 ? "0 3px 3px 0" : "3px 0 0 3px",
                    }}
                  />
                )}
              </span>
              <span className="num w-[86px] shrink-0 text-right text-[12px]">
                {v === null ? <span className="text-[var(--muted)]">—</span> : format(v)}
                {v !== null && v === best && (
                  <span className="ml-2 text-[10px] font-bold text-[var(--ok)]">best</span>
                )}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}

/* ---------------------------------------------------------------------------
   The scorecard: every shortlisted portfolio on one axis, with the line the
   decision was actually made at.

   Bare numbers hide what matters here. 69.98 against 69.46 reads as a tie in
   text and as a tie on a bar -- which is the truth, and is exactly why the
   hurdle exists. The line makes "close" visible instead of asserted.
--------------------------------------------------------------------------- */
export function ScoreBars({
  rows,
  line,
  lineLabel,
}: {
  rows: { label: string; score: number | null; eligible: boolean; winner: boolean;
          note?: string | null }[];
  /** Where a proposal has to reach to be recommended: the incumbent's score
   *  plus the hurdle. Omitted when nothing is being compared against. */
  line?: number | null;
  lineLabel?: string;
}) {
  const present = rows.map((r) => r.score).filter((v): v is number => v !== null);
  if (!present.length) return null;
  // Scores sit in a narrow band near the top, so a zero-based axis would
  // squash every difference into nothing. The axis starts below the lowest
  // score and says so, because a truncated axis that stays silent misleads.
  const lo = Math.max(0, Math.floor(Math.min(...present, line ?? Infinity) - 5));
  const hi = Math.ceil(Math.max(...present, line ?? -Infinity) + 2);
  const span = Math.max(1e-9, hi - lo);
  const at = (v: number) => ((v - lo) / span) * 100;

  return (
    <div>
      <div className="mb-3 flex items-baseline gap-4 text-[11px] text-[var(--muted)]">
        <span className="num">{lo}</span>
        <span className="h-px flex-1 bg-[var(--rule-2)]" />
        <span className="num">{hi} points</span>
      </div>
      <div className="space-y-[9px]">
        {rows.map((r) => (
          <div key={r.label} className="flex items-center gap-3">
            <span className="w-[150px] shrink-0 truncate text-[12.5px]"
                  title={r.label}>
              {r.winner && (
                <span className="num mr-[6px] text-[10px] font-bold text-[var(--ok)]">★</span>
              )}
              {r.label}
            </span>
            <span className="relative h-[14px] flex-1 bg-[rgba(11,11,11,0.04)]">
              {line !== null && line !== undefined && (
                <span className="absolute top-[-3px] h-[20px] w-px bg-[var(--ink)]"
                      style={{ left: `${at(line)}%` }} />
              )}
              {r.score !== null && (
                <span
                  className="absolute left-0 top-0 h-full"
                  style={{
                    width: `${Math.max(1.5, at(r.score))}%`,
                    background: r.winner ? "var(--ok)" : r.eligible ? "var(--c1)" : "var(--faint)",
                    borderRadius: "0 3px 3px 0",
                  }}
                />
              )}
            </span>
            <span className="num w-[58px] shrink-0 text-right text-[12.5px]">
              {r.score === null ? "—" : r.score.toFixed(2)}
            </span>
            <span className="w-[108px] shrink-0 text-[11px] text-[var(--muted)]">
              {r.note ?? (r.eligible ? "" : "not eligible")}
            </span>
          </div>
        ))}
      </div>
      {line !== null && line !== undefined && (
        <div className="mt-3 text-[11px] text-[var(--muted)]">
          The vertical line is {lineLabel ?? "the decision line"} ({line.toFixed(2)}).
          A proposal has to clear it to be recommended.
        </div>
      )}
    </div>
  );
}

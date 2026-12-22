"use client";

/* ---------------------------------------------------------------------------
   One line chart, used by every panel on the analysis dashboard.

   It draws from plain arrays, so the caller never has to think in pixels:
   an x array, and a series per portfolio with an optional lo/hi band. End
   labels are nudged apart so two lines finishing close together stay legible,
   which is the whole reason this is one component and not three.
--------------------------------------------------------------------------- */

import { Fragment, useState } from "react";

/** The portfolios being compared, plus `bench` for the engine's reference
 *  series. A benchmark is not an option the client can pick, so it gets its
 *  own slot and is drawn thin and dashed rather than competing for attention.
 *
 *  `pro2` / `pro3` are the second and third ADVISOR proposals. Every proposal
 *  entered is drawn, so a run with three of them needs three distinguishable
 *  lines; the hues live in dashboard.css and were validated as a categorical
 *  set rather than picked. Past the third, callers fall back to `pro`. */
export type Slot = "cur" | "pro" | "pro2" | "pro3" | "rec" | "bench";

export type Series = {
  c: Slot;
  /** Draw as a dashed reference line rather than a solid portfolio line. */
  dash?: boolean;
  /** What to call this line in the hover tooltip. Without it the line still
   *  draws; it just has no row in the box. */
  n?: string;
  y: (number | null)[];
  lo?: (number | null)[] | null;
  hi?: (number | null)[] | null;
  bandOp?: number;
  endLabel?: boolean;
};

export type Tick = { x: number; t: string | number; b?: boolean };
export type Mark = { x: number; y: number; c: Slot; t: string };

export function Chart({
  x,
  series,
  fmt,
  ticks = [],
  marks = [],
  pin,
  cps,
  onPick,
  tipX,
  zero,
  ymin,
  ymax,
  w = 760,
  h = 300,
  right = 80,
  label,
}: {
  x: number[];
  series: Series[];
  fmt: (v: number) => string;
  ticks?: Tick[];
  marks?: Mark[];
  pin?: number | null;
  /** Every checkpoint, drawn as a faint dashed rule. `pin` is the chosen one
   *  and stays solid, so the reader can see both the options and the choice. */
  cps?: number[];
  /** Click anywhere on the plot to choose the nearest x. Given one, the plot
   *  takes a pointer cursor; without it the chart is read-only. */
  onPick?: (xv: number) => void;
  /** How to head the tooltip -- "Age 72", a date, a year. */
  tipX?: (v: number) => string;
  zero?: boolean;
  ymin?: number;
  ymax?: number;
  w?: number;
  h?: number;
  right?: number;
  label: string;
}) {
  /* The index the pointer is over, or null. Held here rather than by the page
     so that hovering one chart cannot re-render the other five. */
  const [hoverI, setHoverI] = useState<number | null>(null);

  if (!x.length || !series.length) return null;

  const L = 64;
  const T = 16;
  const B = h - 30;
  const x0 = x[0];
  const x1 = x[x.length - 1];

  const all: number[] = [];
  series.forEach((s) => {
    [...s.y, ...(s.lo ?? []), ...(s.hi ?? [])].forEach((v) => {
      if (v !== null && v !== undefined && Number.isFinite(v)) all.push(v);
    });
  });
  if (zero) all.push(0);
  if (!all.length) return null;

  const lo = ymin ?? Math.min(...all);
  let hi = ymax ?? Math.max(...all);
  if (hi === lo) hi = lo + 1;

  const clamp = (v: number) => Math.max(lo, Math.min(hi, v));
  const X = (v: number) => L + ((v - x0) / (x1 - x0 || 1)) * (w - L - right);
  const Y = (v: number) => B - ((v - lo) / (hi - lo)) * (B - T);

  /* A missing point is a gap, not a shortcut.
     This used to drop the nulls and join what was left, which drew a straight
     line from the last known value to the next one -- a month the run has no
     figure for came out looking like a smooth trend through it. The series is
     cut into runs of consecutive known points instead, and each run is drawn
     as its own polyline, so a hole in the data reads as a hole. */
  const segmentsOf = (arr: (number | null)[]): string[] => {
    const out: string[] = [];
    let run: string[] = [];
    arr.forEach((v, i) => {
      if (v === null || v === undefined || !Number.isFinite(v)) {
        if (run.length) out.push(run.join(" "));
        run = [];
        return;
      }
      run.push(`${X(x[i]).toFixed(1)},${Y(clamp(v)).toFixed(1)}`);
    });
    if (run.length) out.push(run.join(" "));
    // A lone point has no line to draw, but dropping it would hide that the
    // run knows a value there; it is drawn as a one-point polyline, which the
    // round line cap renders as a dot.
    return out;
  };

  /* End labels: stack them 18px apart rather than letting them overlap, then
     shift the whole column up if that pushed the last one off the baseline. */
  const labels: { c: Slot; y: number; t: string }[] = [];
  series.forEach((s) => {
    if (s.endLabel === false) return;
    let i = s.y.length - 1;
    while (i >= 0 && (s.y[i] === null || s.y[i] === undefined || !Number.isFinite(s.y[i] as number))) i--;
    if (i >= 0) labels.push({ c: s.c, y: Y(clamp(s.y[i] as number)), t: fmt(s.y[i] as number) });
  });
  labels.sort((a, b) => a.y - b.y);
  for (let k = 1; k < labels.length; k++) {
    if (labels[k].y < labels[k - 1].y + 18) labels[k].y = labels[k - 1].y + 18;
  }
  if (labels.length && labels[labels.length - 1].y > B) {
    const shift = labels[labels.length - 1].y - B;
    labels.forEach((l) => (l.y -= shift));
  }

  const gridValues = [0, 1, 2, 3, 4].map((i) => lo + ((hi - lo) * i) / 4);

  return (
    <svg viewBox={`0 0 ${w} ${h}`} role="img" aria-label={label}>
      {gridValues.map((v, i) => (
        <Fragment key={`g${i}`}>
          <line className="grid" x1={L} x2={w - right} y1={Y(v).toFixed(1)} y2={Y(v).toFixed(1)} />
          <text x={L - 8} y={(Y(v) + 4).toFixed(1)} textAnchor="end">
            {fmt(v)}
          </text>
        </Fragment>
      ))}

      {zero && lo < 0 && hi > 0 && <line className="ax" x1={L} x2={w - right} y1={Y(0)} y2={Y(0)} />}

      {ticks.map((t, i) => (
        <text key={`t${i}`} x={X(t.x).toFixed(1)} y={h - 8} textAnchor="middle" className={t.b ? "b" : undefined}>
          {t.t}
        </text>
      ))}

      {/* Every checkpoint as a faint dashed rule, the chosen one solid: the
          reader can see what else they could have picked, not just the pick. */}
      {(cps ?? []).map((c) => (
        c === pin ? null : <line key={`cp${c}`} className="cp-line" x1={X(c)} x2={X(c)} y1={T} y2={B} />
      ))}

      {pin !== null && pin !== undefined && (
        <line className="cp-line is-sel" x1={X(pin)} x2={X(pin)} y1={T} y2={B} />
      )}

      {series.map((s, i) => {
        if (!s.lo || !s.hi) return null;
        const up: string[] = [];
        const down: string[] = [];
        x.forEach((xv, j) => {
          const a = s.hi?.[j];
          const b = s.lo?.[j];
          if (a !== null && a !== undefined && b !== null && b !== undefined) {
            up.push(`${X(xv).toFixed(1)},${Y(clamp(a)).toFixed(1)}`);
            down.unshift(`${X(xv).toFixed(1)},${Y(clamp(b)).toFixed(1)}`);
          }
        });
        if (!up.length) return null;
        return (
          <polygon
            key={`band${i}`}
            className="fade-in"
            points={[...up, ...down].join(" ")}
            style={{ fill: `var(--${s.c})`, opacity: s.bandOp ?? 0.13 }}
          />
        );
      })}

      {series.map((s, i) =>
        // pathLength normalises the dash units to 1, so the one `draw-in` rule
        // in dashboard.css draws every line on the page without measuring any.
        segmentsOf(s.y).map((pts, j) => (
          <polyline
            key={`l${i}-${j}`}
            className={`l-${s.c}${s.dash ? " l-bench" : " draw-in"}`}
            pathLength={1}
            points={pts}
          />
        )),
      )}

      {labels.map((l, i) => (
        <Fragment key={`e${i}`}>
          <circle cx={w - right + 10} cy={l.y.toFixed(1)} r={4.5} className={`pc-${l.c} fade-in`} />
          <text x={w - right + 18} y={(l.y + 4).toFixed(1)} className="b fade-in" style={{ fontSize: 12.5 }}>
            {l.t}
          </text>
        </Fragment>
      ))}

      {marks.map((m, i) => (
        <Fragment key={`m${i}`}>
          <circle
            cx={X(m.x).toFixed(1)}
            cy={Y(m.y).toFixed(1)}
            r={7}
            className={`pc-${m.c} fade-in`}
            stroke="var(--surface)"
            strokeWidth={3}
          />
          <text x={(X(m.x) + 10).toFixed(1)} y={(Y(m.y) - 14).toFixed(1)} className="b fade-in">
            {m.t}
          </text>
        </Fragment>
      ))}

      {/* ---- hover ----
          One transparent rect over the plot does all the listening. Reading
          the pointer against its own bounding box rather than the SVG's means
          the maths holds at any rendered width, which matters because the
          chart is laid out in a viewBox and scaled by CSS. */}
      <rect
        x={L} y={T} width={Math.max(0, w - L - right)} height={Math.max(0, B - T)}
        fill="transparent"
        style={{ cursor: onPick ? "pointer" : "crosshair" }}
        onPointerMove={(e) => setHoverI(nearest(e))}
        onPointerLeave={() => setHoverI(null)}
        onClick={(e) => { const i = nearest(e); if (onPick && i !== null) onPick(x[i]); }}
      />

      {hoverI !== null && (() => {
        const xv = x[hoverI];
        const rows = series
          .map((s) => ({ c: s.c, n: s.n, v: s.y[hoverI] }))
          .filter((r) => r.n && r.v !== null && r.v !== undefined && Number.isFinite(r.v as number)) as
          { c: Slot; n: string; v: number }[];

        const head = tipX ? tipX(xv) : String(xv);
        // No measuring API inside an SVG, so size from the longest row. The
        // chart's own type is 11px semibold, which runs about 6.2px a glyph.
        const tw = Math.max(
          head.length * 6.6 + 24,
          ...rows.map((r) => r.n.length * 6.2 + fmt(r.v).length * 7 + 46),
          110,
        );
        const th = 24 + rows.length * 17;
        const cx = X(xv);
        // Flip to the other side rather than let the box fall off the plot.
        const tx = cx + 14 + tw > w ? cx - 14 - tw : cx + 14;
        const ty = Math.min(T + 8, B - th);

        return (
          <g pointerEvents="none">
            <line className="hover-line" x1={cx} x2={cx} y1={T - 4} y2={B} />
            {rows.map((r, i) => {
              const v = series.find((s) => s.n === r.n)?.y[hoverI];
              return v === null || v === undefined ? null : (
                <circle key={`hd${i}`} className={`pc-${r.c}`} cx={cx} cy={Y(clamp(v))} r={4}
                        stroke="var(--surface)" strokeWidth={2} />
              );
            })}
            {rows.length > 0 && (
              <g className="tip-g">
                <rect className="tip-box" x={tx} y={ty} width={tw} height={th} rx={11} />
                <text className="tip-h" x={tx + 12} y={ty + 16}>{head}</text>
                {rows.map((r, i) => (
                  <Fragment key={`tr${i}`}>
                    <circle className={`pc-${r.c}`} cx={tx + 15} cy={ty + 30 + i * 17 - 4} r={3.5} />
                    <text className="tip-n" x={tx + 25} y={ty + 30 + i * 17}>{r.n}</text>
                    <text className="tip-v" x={tx + tw - 12} y={ty + 30 + i * 17} textAnchor="end">
                      {fmt(r.v)}
                    </text>
                  </Fragment>
                ))}
              </g>
            )}
          </g>
        );
      })()}
    </svg>
  );

  /** Pointer position to the nearest index of `x`. */
  function nearest(e: React.PointerEvent | React.MouseEvent): number | null {
    const r = (e.currentTarget as SVGRectElement).getBoundingClientRect();
    if (!r.width) return null;
    const f = Math.max(0, Math.min(1, (e.clientX - r.left) / r.width));
    const v = x0 + f * (x1 - x0);
    let best = 0;
    for (let i = 1; i < x.length; i++) if (Math.abs(x[i] - v) < Math.abs(x[best] - v)) best = i;
    return best;
  }
}

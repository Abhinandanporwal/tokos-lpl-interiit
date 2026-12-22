"""Render a projection result as a standalone HTML chart.

    python tools/projection_chart.py PROJECTION_JSON [OUT_HTML]
    python tools/projection_chart.py jobs/r_9ed8ff5f86cc783a [OUT_HTML]

The input is either a `projection/result.json`, a job folder containing one, or
any file of the same shape (the `/v1/projections` DTO, where every figure is a
`Quantity` wrapper, works too -- the page unwraps both).

WHAT IT CAN AND CANNOT DRAW

The ask was money on the y-axis. A projection result does not carry money by
age: it carries `money_left_curve`, which is the PROBABILITY the money lasts,
year by year, and three wealth figures at the final age only. So this draws the
quantity that is actually in the file -- survival by age -- and puts the three
terminal wealth figures beside it as figures, because three numbers at one age
are not a chart.

The per-age uncertainty is drawn, not just stated. Each year's value is the
fraction of paths still solvent, so its standard error is sqrt(p(1-p)/paths);
checked against the engine's own `p_success_stderr` (0.0498 at p=0.46, n=100),
it agrees to four decimals. Where p is 1.0 that formula gives zero, which is
wrong -- a run of n successes still only bounds the failure rate at 3/n -- so
the rule of three is used there instead.

Nothing is hardcoded from any one run: the page is handed the file's own JSON
and derives every series, axis and label from it.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def find_input(arg: str) -> Path:
    p = Path(arg).resolve()
    if p.is_dir():
        for cand in (p / "projection" / "result.json", p / "result.json"):
            if cand.exists():
                return cand
        raise SystemExit("no projection/result.json under %s" % p)
    if not p.exists():
        raise SystemExit("no such file: %s" % p)
    return p


TEMPLATE = r"""<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>__TITLE__</title>
<style>
  /* The slots live on :root, not on .viz-root -- body paints itself from them,
     and a variable only cascades DOWN, so a child cannot supply its parent. */
  :root {
    color-scheme: light;
    --surface-1: #ffffff;
    --surface-2: #f7f7f7;
    --text-primary: #191919;
    --text-secondary: #666666;
    --grid: #e6e6e6;
    --axis: #cccccc;
    --s1: #257de0; --s2: #f47230; --s3: #00b894; --s4: #f2a600;
    --s5: #ee7fac; --s6: #008a17; --s7: #6a4ce2; --s8: #ec4647;
  }
  @media (prefers-color-scheme: dark) {
    :root:where(:not([data-theme="light"])) {
      color-scheme: dark;
      --surface-1: #191919;
      --surface-2: #222222;
      --text-primary: #efefef;
      --text-secondary: #9c9c9c;
      --grid: #2e2e2e;
      --axis: #3d3d3d;
      --s1: #338ced; --s2: #e76624; --s3: #00a888; --s4: #d28e05;
      --s5: #e24d8b; --s6: #0aac23; --s7: #9887ef; --s8: #eb6263;
    }
  }
  :root[data-theme="dark"] {
    color-scheme: dark;
    --surface-1: #191919; --surface-2: #222222;
    --text-primary: #efefef; --text-secondary: #9c9c9c;
    --grid: #2e2e2e; --axis: #3d3d3d;
    --s1: #338ced; --s2: #e76624; --s3: #00a888; --s4: #d28e05;
    --s5: #e24d8b; --s6: #0aac23; --s7: #9887ef; --s8: #eb6263;
  }
  html, body { margin: 0; }
  body {
    background: var(--surface-1);
    font: 14px/1.5 ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif;
    color: var(--text-primary);
  }
  .viz-root { max-width: 980px; margin: 0 auto; padding: 32px 24px 56px; }
  h1 { font-size: 20px; font-weight: 600; margin: 0 0 4px; letter-spacing: -0.01em; }
  .sub { color: var(--text-secondary); font-size: 13px; margin: 0 0 24px; }
  .tiles { display: flex; flex-wrap: wrap; gap: 12px; margin: 0 0 28px; }
  .tile {
    background: var(--surface-2); border-radius: 8px; padding: 12px 16px;
    min-width: 140px; flex: 1 1 140px;
  }
  .tile .k { color: var(--text-secondary); font-size: 11px; text-transform: uppercase;
             letter-spacing: 0.04em; margin-bottom: 4px; }
  .tile .v { font-size: 20px; font-weight: 600; font-variant-numeric: tabular-nums; }
  .tile .n { color: var(--text-secondary); font-size: 11px; margin-top: 2px; }
  .chartwrap { position: relative; }
  svg { display: block; width: 100%; height: auto; overflow: visible; }
  .legend { display: flex; flex-wrap: wrap; gap: 16px; margin: 12px 0 0; font-size: 12px;
            color: var(--text-secondary); }
  .legend span { display: inline-flex; align-items: center; gap: 6px; }
  .swatch { width: 10px; height: 10px; border-radius: 2px; display: inline-block; }
  .tip {
    position: absolute; pointer-events: none; opacity: 0; transition: opacity .1s;
    background: var(--surface-1); border: 1px solid var(--axis); border-radius: 6px;
    padding: 8px 10px; font-size: 12px; box-shadow: 0 2px 10px rgba(0,0,0,.12);
    min-width: 130px; z-index: 5;
  }
  .tip .ta { font-weight: 600; margin-bottom: 4px; }
  .tip .tr { display: flex; justify-content: space-between; gap: 12px;
             font-variant-numeric: tabular-nums; }
  .tip .tr b { font-weight: 600; }
  .note { color: var(--text-secondary); font-size: 12px; margin: 20px 0 0;
          border-left: 2px solid var(--axis); padding-left: 12px; }
  details { margin-top: 24px; font-size: 13px; }
  summary { cursor: pointer; color: var(--text-secondary); }
  table { border-collapse: collapse; margin-top: 12px; font-variant-numeric: tabular-nums; }
  th, td { text-align: right; padding: 3px 12px 3px 0; }
  th:first-child, td:first-child { text-align: left; }
  th { color: var(--text-secondary); font-weight: 500; border-bottom: 1px solid var(--axis); }
</style>

<script type="application/json" id="projection">__DATA__</script>

<div class="viz-root">
  <h1 id="h1">Chance the money lasts</h1>
  <p class="sub" id="sub"></p>
  <div class="tiles" id="tiles"></div>
  <div class="chartwrap" id="wrap">
    <svg id="chart" viewBox="0 0 880 420" role="img" aria-labelledby="h1"></svg>
    <div class="tip" id="tip"></div>
  </div>
  <div class="legend" id="legend"></div>
  <p class="note" id="note"></p>
  <details>
    <summary>Table view</summary>
    <div id="tablewrap"></div>
  </details>
</div>

<script type="module">
const DATA = JSON.parse(document.getElementById('projection').textContent);

/* Every figure may be a plain number or a Quantity {value, basis, ...}.
   A null is "not computable" and must stay null, never 0. */
function num(q) {
  if (q === null || q === undefined) return null;
  if (typeof q === 'object') q = q.value;
  if (q === null || q === undefined) return null;
  const n = Number(q);
  return Number.isFinite(n) ? n : null;
}
function basisOf(q, fallback) {
  return (q && typeof q === 'object' && q.basis) ? q.basis : fallback;
}

const HUES = ['--s1','--s2','--s3','--s4','--s5','--s6','--s7','--s8'];

const PATHS = num(DATA.paths) || 0;

/* ---- build one series per candidate, from the file alone ---- */
const series = Object.entries(DATA.by_candidate || {}).map(([id, c], i) => {
  const curve = c.money_left_curve || {};
  const pts = Object.keys(curve)
    .map(a => ({ age: Number(a), p: num(curve[a]) }))
    .filter(d => Number.isFinite(d.age) && d.p !== null)
    .sort((a, b) => a.age - b.age);
  const n = num(c.paths) || PATHS;
  /* marginal binomial se; the rule of three where every path survived */
  for (const d of pts) {
    if (!n) { d.lo = d.p; d.hi = d.p; continue; }
    if (d.p >= 1) { d.lo = Math.max(0, 1 - 3 / n); d.hi = 1; }
    else if (d.p <= 0) { d.lo = 0; d.hi = Math.min(1, 3 / n); }
    else {
      const se = Math.sqrt(d.p * (1 - d.p) / n);
      d.lo = Math.max(0, d.p - 1.96 * se);
      d.hi = Math.min(1, d.p + 1.96 * se);
    }
  }
  return {
    id,
    label: c.label || (id === 'CI00' ? 'Current portfolio (CI00)' : id),
    hue: HUES[i % HUES.length],
    pts,
    paths: n,
    status: c.status,
    reason: c.reason,
    pSuccess: num(c.p_success),
    pSuccessSe: num(c.p_success_stderr),
    wP10: num(c.wealth_p10),
    wP50: num(c.wealth_median),
    wP90: num(c.wealth_p90),
    taxMedian: num(c.lifetime_tax_median),
    depletion: num(c.depletion_age_median),
    wealthBasis: basisOf(c.wealth_median, 'usd'),
  };
}).filter(s => s.pts.length > 0);

/* ---- header ---- */
const bits = [];
if (DATA.engine_version) bits.push(DATA.engine_version);
if (PATHS) bits.push(PATHS.toLocaleString() + ' simulated paths');
if (series.length) bits.push(series.length + (series.length === 1 ? ' portfolio' : ' portfolios'));
if (num(DATA.seconds) !== null) bits.push(num(DATA.seconds).toFixed(0) + 's');
document.getElementById('sub').textContent = bits.join(' · ');

if (!series.length) {
  document.getElementById('sub').textContent =
    'This result has no money_left_curve to draw' +
    (Array.isArray(DATA.reasons) && DATA.reasons.length ? ': ' + JSON.stringify(DATA.reasons) : '.');
}

/* ---- figures (three numbers at one age are not a chart) ---- */
const usd = v => {
  if (v === null) return '—';
  /* the engine can emit -0.00; that is a sign artefact, not a debt */
  if (Math.abs(v) < 0.5) return '$0';
  const a = Math.abs(v), s = v < 0 ? '−' : '';
  if (a >= 1e9) return s + '$' + (a / 1e9).toFixed(2) + 'B';
  if (a >= 1e6) return s + '$' + (a / 1e6).toFixed(2) + 'M';
  if (a >= 1e3) return s + '$' + (a / 1e3).toFixed(0) + 'k';
  return s + '$' + a.toFixed(0);
};
const pct = v => v === null ? '—' : (v * 100).toFixed(0) + '%';

const first = series[0];
const tiles = [];
if (first) {
  const lastAge = first.pts[first.pts.length - 1].age;
  const se = first.pSuccessSe;
  tiles.push({
    k: 'Money lasts to ' + lastAge,
    v: pct(first.pSuccess),
    n: se !== null ? '±' + (1.96 * se * 100).toFixed(0) + ' points (95%)' : '',
  });
  tiles.push({
    k: 'Median path runs dry',
    v: first.depletion === null ? '—' : 'age ' + first.depletion.toFixed(0),
    n: first.depletion === null ? 'never, in the median path' : '',
  });
  tiles.push({ k: 'Wealth at ' + lastAge + ' · median', v: usd(first.wP50), n: first.wealthBasis });
  tiles.push({ k: 'Wealth at ' + lastAge + ' · p10 → p90', v: usd(first.wP10) + ' → ' + usd(first.wP90), n: first.wealthBasis });
  if (first.taxMedian !== null) {
    tiles.push({ k: 'Lifetime tax · median', v: usd(first.taxMedian), n: first.wealthBasis });
  }
}
/* The tiles are one portfolio's figures. With several on the chart, say whose,
   or the reader takes them for the whole run. */
if (series.length > 1 && first) {
  document.getElementById('sub').textContent += ' · figures below are ' + first.label;
}
document.getElementById('tiles').innerHTML = tiles.map(t =>
  '<div class="tile"><div class="k">' + t.k + '</div><div class="v">' + t.v + '</div>' +
  (t.n ? '<div class="n">' + t.n + '</div>' : '') + '</div>').join('');

/* ---- chart ---- */
const W = 880, H = 420, M = { t: 16, r: 150, b: 46, l: 52 };
const PW = W - M.l - M.r, PH = H - M.t - M.b;
const svg = document.getElementById('chart');
const NS = 'http://www.w3.org/2000/svg';
const el = (name, attrs, text) => {
  const e = document.createElementNS(NS, name);
  for (const k in attrs) e.setAttribute(k, attrs[k]);
  if (text !== undefined) e.textContent = text;
  return e;
};

let ages = [];
for (const s of series) for (const d of s.pts) ages.push(d.age);
const aMin = Math.min(...ages), aMax = Math.max(...ages);
const X = a => M.l + (aMax === aMin ? 0 : (a - aMin) / (aMax - aMin)) * PW;
const Y = p => M.t + (1 - p) * PH;

if (series.length) {
  /* grid + y axis, recessive */
  for (const p of [0, 0.25, 0.5, 0.75, 1]) {
    svg.appendChild(el('line', { x1: M.l, x2: M.l + PW, y1: Y(p), y2: Y(p),
      stroke: 'var(--grid)', 'stroke-width': 1 }));
    svg.appendChild(el('text', { x: M.l - 10, y: Y(p) + 4, 'text-anchor': 'end',
      fill: 'var(--text-secondary)', 'font-size': 11 }, (p * 100) + '%'));
  }
  /* x axis: a tick every 10 years, plus the last age */
  const ticks = [];
  for (let a = Math.ceil(aMin / 10) * 10; a <= aMax; a += 10) ticks.push(a);
  if (ticks[ticks.length - 1] !== aMax) ticks.push(aMax);
  if (ticks[0] !== aMin) ticks.unshift(aMin);
  svg.appendChild(el('line', { x1: M.l, x2: M.l + PW, y1: Y(0), y2: Y(0),
    stroke: 'var(--axis)', 'stroke-width': 1 }));
  for (const a of ticks) {
    svg.appendChild(el('text', { x: X(a), y: Y(0) + 20, 'text-anchor': 'middle',
      fill: 'var(--text-secondary)', 'font-size': 11 }, a));
  }
  svg.appendChild(el('text', { x: M.l + PW / 2, y: H - 6, 'text-anchor': 'middle',
    fill: 'var(--text-secondary)', 'font-size': 11 }, 'age of the older partner'));

  /* uncertainty bands: only while they can still be told apart */
  if (series.length <= 3) {
    for (const s of series) {
      const up = s.pts.map(d => X(d.age) + ',' + Y(d.hi)).join(' ');
      const dn = s.pts.slice().reverse().map(d => X(d.age) + ',' + Y(d.lo)).join(' ');
      svg.appendChild(el('polygon', { points: up + ' ' + dn,
        fill: 'var(' + s.hue + ')', opacity: 0.14 }));
    }
  }
  /* the lines */
  for (const s of series) {
    svg.appendChild(el('polyline', {
      points: s.pts.map(d => X(d.age) + ',' + Y(d.p)).join(' '),
      fill: 'none', stroke: 'var(' + s.hue + ')', 'stroke-width': 2,
      'stroke-linejoin': 'round', 'stroke-linecap': 'round',
    }));
  }
  /* Where the median path runs dry. Past four portfolios these stack on top of
     one another at nearly the same age and read as one anonymous dashed line,
     so they are dropped rather than shown ambiguously. */
  for (const s of (series.length <= 4 ? series : [])) {
    if (s.depletion === null || s.depletion < aMin || s.depletion > aMax) continue;
    svg.appendChild(el('line', { x1: X(s.depletion), x2: X(s.depletion), y1: M.t, y2: Y(0),
      stroke: 'var(' + s.hue + ')', 'stroke-width': 1, 'stroke-dasharray': '3 3', opacity: 0.6 }));
    if (series.length <= 3) {
      svg.appendChild(el('text', { x: X(s.depletion) + 6, y: M.t + 12,
        fill: 'var(--text-secondary)', 'font-size': 11 },
        'median runs dry at ' + s.depletion.toFixed(0)));
    }
  }
  /* direct labels at the right end, for four series or fewer */
  if (series.length <= 4) {
    const placed = [];
    for (const s of series) {
      const last = s.pts[s.pts.length - 1];
      let y = Y(last.p) + 4;
      while (placed.some(p => Math.abs(p - y) < 14)) y += 14;
      placed.push(y);
      svg.appendChild(el('text', { x: M.l + PW + 10, y,
        fill: 'var(' + s.hue + ')', 'font-size': 12, 'font-weight': 600 },
        pct(last.p)));
      svg.appendChild(el('text', { x: M.l + PW + 10, y: y + 14,
        fill: 'var(--text-secondary)', 'font-size': 11 },
        s.label.length > 26 ? s.label.slice(0, 25) + '…' : s.label));
    }
  }

  /* hover: crosshair + tooltip */
  const cross = el('line', { y1: M.t, y2: Y(0), stroke: 'var(--text-secondary)',
    'stroke-width': 1, opacity: 0 });
  svg.appendChild(cross);
  const dots = series.map(s => {
    const c = el('circle', { r: 4.5, fill: 'var(' + s.hue + ')',
      stroke: 'var(--surface-1)', 'stroke-width': 2, opacity: 0 });
    svg.appendChild(c);
    return c;
  });
  const hit = el('rect', { x: M.l, y: M.t, width: PW, height: PH, fill: 'transparent' });
  svg.appendChild(hit);
  const tip = document.getElementById('tip');
  const wrap = document.getElementById('wrap');

  function move(ev) {
    const r = svg.getBoundingClientRect();
    const sx = (ev.clientX - r.left) / r.width * W;
    let age = Math.round(aMin + (sx - M.l) / PW * (aMax - aMin));
    age = Math.max(aMin, Math.min(aMax, age));
    cross.setAttribute('x1', X(age)); cross.setAttribute('x2', X(age));
    cross.setAttribute('opacity', 0.35);
    let rows = '';
    series.forEach((s, i) => {
      const d = s.pts.find(q => q.age === age);
      if (!d) { dots[i].setAttribute('opacity', 0); return; }
      dots[i].setAttribute('cx', X(age));
      dots[i].setAttribute('cy', Y(d.p));
      dots[i].setAttribute('opacity', 1);
      rows += '<div class="tr"><span>' + s.label + '</span><b>' + (d.p * 100).toFixed(0) + '%</b></div>' +
              '<div class="tr" style="opacity:.6"><span>95% range</span><span>' +
              (d.lo * 100).toFixed(0) + '–' + (d.hi * 100).toFixed(0) + '%</span></div>';
    });
    tip.innerHTML = '<div class="ta">age ' + age + '</div>' + rows;
    tip.style.opacity = 1;
    const px = X(age) / W * r.width;
    tip.style.left = Math.min(r.width - 160, Math.max(0, px + 14)) + 'px';
    tip.style.top = '12px';
  }
  hit.addEventListener('mousemove', move);
  hit.addEventListener('mouseleave', () => {
    tip.style.opacity = 0; cross.setAttribute('opacity', 0);
    dots.forEach(d => d.setAttribute('opacity', 0));
  });

  /* legend: always present for two or more */
  if (series.length >= 2) {
    document.getElementById('legend').innerHTML = series.map(s =>
      '<span><i class="swatch" style="background:var(' + s.hue + ')"></i>' + s.label + '</span>'
    ).join('');
  }

  /* the caveat, stated where it is read */
  const se0 = first.pSuccessSe;
  const notes = [];
  notes.push('The line is the share of simulated paths with money still left at that age; ' +
    'the shaded band is the 95% range from ' + PATHS.toLocaleString() + ' paths.');
  if (se0 !== null && 1.96 * se0 > 0.05) {
    notes.push('At ' + PATHS.toLocaleString() + ' paths the final figure carries ±' +
      (1.96 * se0 * 100).toFixed(0) + ' points, so portfolios closer together than that ' +
      'cannot be separated by this run.');
  }
  const bad = series.filter(s => s.status && s.status !== 'ok');
  for (const s of bad) notes.push(s.label + ': ' + (s.reason || s.status));
  document.getElementById('note').innerHTML = notes.join('<br>');

  /* table view */
  const shown = first.pts.filter(d => d.age % 5 === 0 || d.age === aMin || d.age === aMax);
  document.getElementById('tablewrap').innerHTML =
    '<table><thead><tr><th>Age</th>' +
    series.map(s => '<th>' + s.label + '</th>').join('') +
    '</tr></thead><tbody>' +
    shown.map(d => '<tr><td>' + d.age + '</td>' + series.map(s => {
      const q = s.pts.find(x => x.age === d.age);
      return '<td>' + (q ? (q.p * 100).toFixed(0) + '%' : '—') + '</td>';
    }).join('') + '</tr>').join('') +
    '</tbody></table>';
}
</script>
</html>
"""


def main() -> int:
    if len(sys.argv) < 2:
        raise SystemExit(__doc__.strip().splitlines()[2].strip())
    src = find_input(sys.argv[1])
    data = json.loads(src.read_text(encoding="utf-8"))

    out = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else HERE / "projection_chart.html"
    # The page is handed the file's own JSON; it derives everything else.
    blob = json.dumps(data).replace("<", "\\u003c").replace("&", "\\u0026")
    title = "Projection · " + (data.get("comparison_key") or src.parent.parent.name)
    out.write_text(
        TEMPLATE.replace("__DATA__", blob).replace("__TITLE__", title),
        encoding="utf-8",
    )

    n = len(data.get("by_candidate") or {})
    print("read   %s" % src)
    print("       %d candidate(s), %s paths, engine %s"
          % (n, data.get("paths"), data.get("engine_version")))
    print("wrote  %s" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main())

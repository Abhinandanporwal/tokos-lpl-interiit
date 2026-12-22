"""R layer, HTML. Two self-contained pages (no external files, fonts or libraries; inline SVG; light and dark themes; a
hover read-out on every chart; every chart's numbers also in a table):

    render(result, comparison=None, title=None)                    one portfolio: every output parameter of the back-test
    render_compare(result_a, result_b, comparison, title=None)     CI against PI, everything side by side

    from btengine.report_html import render, render_compare
    Path("ci.html").write_text(render(res), encoding="utf-8")
    Path("ci_vs_pi.html").write_text(render_compare(ci, pi, cmp), encoding="utf-8")

Colours: the validated categorical palette (dataviz reference instance), fixed order: CI blue, PI orange, then aqua,
yellow, magenta, violet. Text never wears a series colour.
"""
from __future__ import annotations

import html
import json

from .report import strip_internal

# ------------------------------------------------------------------------------------------------ style
CSS = """
:root{color-scheme:light;--bg:#f5f5f3;--card:#ffffff;--ink:#141413;--ink2:#52514e;--ink3:#86857f;--line:#e4e3df;--grid:#efeeea;--soft:#f3f2ee;
--s1:#2a78d6;--s2:#eb6834;--s3:#1baf7a;--s4:#eda100;--s5:#e87ba4;--s6:#6250d6;--good:#0b8a0b;--bad:#d03b3b;--accent:#1c5cab;--accent-soft:#e8f0fb}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){color-scheme:dark;--bg:#151514;--card:#1f1f1d;--ink:#f0efec;--ink2:#c3c2b7;--ink3:#8f8e86;--line:#34332f;--grid:#2a2a27;--soft:#262624;
--s1:#3987e5;--s2:#d95926;--s3:#199e70;--s4:#c98500;--s5:#d55181;--s6:#9085e9;--good:#2fb52f;--bad:#e66767;--accent:#86b6ef;--accent-soft:#1d2a3b}}
:root[data-theme="dark"]{color-scheme:dark;--bg:#151514;--card:#1f1f1d;--ink:#f0efec;--ink2:#c3c2b7;--ink3:#8f8e86;--line:#34332f;--grid:#2a2a27;--soft:#262624;
--s1:#3987e5;--s2:#d95926;--s3:#199e70;--s4:#c98500;--s5:#d55181;--s6:#9085e9;--good:#2fb52f;--bad:#e66767;--accent:#86b6ef;--accent-soft:#1d2a3b}
*{box-sizing:border-box}html{scroll-behavior:smooth}
body{margin:0;background:var(--bg);color:var(--ink);font:14.5px/1.55 "Segoe UI",system-ui,-apple-system,"Helvetica Neue",sans-serif;-webkit-font-smoothing:antialiased}
.top{background:var(--card);border-bottom:1px solid var(--line)}
.top .in{max-width:1240px;margin:0 auto;padding:22px 16px 18px}
.eyebrow{font-size:11.5px;letter-spacing:.09em;text-transform:uppercase;color:var(--accent);font-weight:600}
h1{font-size:27px;line-height:1.2;margin:6px 0 8px;letter-spacing:-.01em}
.meta{display:flex;flex-wrap:wrap;gap:6px 18px;color:var(--ink2);font-size:13px}
.meta b{color:var(--ink);font-weight:600}
.layout{max-width:1240px;margin:0 auto;padding:0 16px 80px;display:grid;grid-template-columns:200px minmax(0,1fr);gap:32px}
nav.toc{position:sticky;top:16px;align-self:start;padding-top:28px;font-size:13px;max-height:calc(100vh - 32px);overflow:auto}
nav.toc a{display:block;color:var(--ink2);text-decoration:none;padding:4px 0 4px 12px;border-left:2px solid var(--line)}
nav.toc a:hover{color:var(--accent);border-left-color:var(--accent)}
main{min-width:0}
section{padding-top:28px}
h2{font-size:19px;margin:0 0 4px;letter-spacing:-.005em}
.lede{color:var(--ink2);margin:0 0 12px;max-width:80ch}
h3{font-size:14.5px;margin:18px 0 6px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px 18px;margin:10px 0;min-width:0}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(185px,1fr));gap:10px;margin:12px 0}
.tile{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px 14px;min-width:0}
.tile .k{color:var(--ink2);font-size:12.5px}
.tile .v{font-size:23px;font-weight:650;font-variant-numeric:tabular-nums;margin:2px 0;letter-spacing:-.01em}
.tile .n{color:var(--ink3);font-size:12px}
.tile.hero{grid-column:span 2;background:var(--accent-soft);border-color:transparent}
.answer{font-size:16.5px;line-height:1.6;max-width:85ch;margin:4px 0 0}
.answer b{font-weight:650}
.callout{border-left:3px solid var(--accent);background:var(--accent-soft);padding:10px 14px;border-radius:0 8px 8px 0;margin:10px 0;max-width:90ch;font-size:13.5px}
.callout.warn{border-color:var(--s4)}
.grid2{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
.grid2>.card,.grid2>div>.card:first-child{margin-top:0}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums;font-size:13px}
th,td{padding:6px 10px;border-bottom:1px solid var(--line);text-align:right;vertical-align:top}
th:first-child,td:first-child{text-align:left}
thead th{color:var(--ink2);font-weight:600;font-size:12px;background:var(--soft)}
tbody tr:hover td{background:var(--soft)}
td.l,th.l{text-align:left}
tr.sub td{color:var(--ink2)}tr.sub td:first-child{padding-left:22px}
.scroll{overflow-x:auto}
.tag{display:inline-block;font-size:11.5px;font-weight:600;padding:1px 8px;border-radius:10px;border:1px solid var(--line);color:var(--ink2);white-space:nowrap}
.tag.good{color:var(--good);border-color:var(--good)}.tag.bad{color:var(--bad);border-color:var(--bad)}
.dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:6px;vertical-align:0}
.legend{display:flex;flex-wrap:wrap;gap:6px 16px;margin:2px 0 8px;color:var(--ink2);font-size:12.5px}
.legend i{display:inline-block;width:16px;height:3px;border-radius:2px;margin-right:6px;vertical-align:middle}
.legend i.dash{background:repeating-linear-gradient(90deg,currentColor 0 4px,transparent 4px 7px)!important;height:2px}
svg{display:block;width:100%;height:auto;overflow:visible}svg text{fill:var(--ink2);font-size:11px;font-family:inherit}
.tip{position:fixed;pointer-events:none;background:var(--card);color:var(--ink);border:1px solid var(--line);border-radius:8px;padding:8px 10px;font-size:12px;
box-shadow:0 6px 18px rgba(0,0,0,.16);display:none;z-index:9;font-variant-numeric:tabular-nums;max-width:300px}
details{margin-top:8px}details summary{cursor:pointer;color:var(--ink2);font-size:12.5px}details[open] summary{margin-bottom:6px}
.flag{color:var(--ink2);font-size:12.5px}
ul.clean{margin:6px 0;padding-left:18px}ul.clean li{margin:3px 0}
dl.gloss{display:grid;grid-template-columns:240px minmax(0,1fr);gap:6px 16px;margin:0}dl.gloss dt{font-weight:600}dl.gloss dd{margin:0;color:var(--ink2)}
footer{color:var(--ink3);font-size:12px;margin-top:40px;border-top:1px solid var(--line);padding-top:14px}
.pos{color:var(--good)}.neg{color:var(--bad)}
code{font-family:ui-monospace,Consolas,monospace;font-size:.9em;background:var(--soft);padding:1px 5px;border-radius:4px}
@media (max-width:900px){.layout{grid-template-columns:minmax(0,1fr)}nav.toc{display:none}.grid2{grid-template-columns:minmax(0,1fr)}.tile.hero{grid-column:auto}dl.gloss{grid-template-columns:minmax(0,1fr)}}
@media print{nav.toc{display:none}.layout{grid-template-columns:minmax(0,1fr)}.card,.tile{break-inside:avoid}body{background:#fff}}
"""

JS = r"""
const tip=document.querySelector('.tip');
function fmt(v,k){if(v===null||v===undefined)return'n/a';if(k==='pct')return(v*100).toFixed(2)+'%';if(k==='x')return v.toFixed(3);
 if(k==='usd')return(v<0?'−$':'$')+Math.abs(v).toLocaleString(undefined,{maximumFractionDigits:0});return v.toLocaleString(undefined,{maximumFractionDigits:2})}
function place(e){tip.style.display='block';const w=tip.offsetWidth,h=tip.offsetHeight;let x=e.clientX+14,y=e.clientY+14;
 if(x+w>innerWidth-8)x=e.clientX-w-14;if(y+h>innerHeight-8)y=e.clientY-h-14;tip.style.left=x+'px';tip.style.top=y+'px'}
document.querySelectorAll('svg[data-chart]').forEach(svg=>{
  const d=JSON.parse(svg.dataset.chart);const n=d.labels.length;const W=+svg.dataset.w,L=+svg.dataset.l,R=+svg.dataset.r;
  const cross=svg.querySelector('.cross');
  svg.addEventListener('mousemove',e=>{const b=svg.getBoundingClientRect();const x=(e.clientX-b.left)*W/b.width;
    let i=Math.round((x-L)/((W-L-R)/Math.max(1,n-1)));i=Math.max(0,Math.min(n-1,i));
    const px=L+i*(W-L-R)/Math.max(1,n-1);if(cross){cross.setAttribute('x1',px);cross.setAttribute('x2',px);cross.style.display='block'}
    let h='<b>'+d.labels[i]+'</b>';d.series.forEach(s=>{h+='<br><i style="display:inline-block;width:10px;height:3px;background:'+s.color+';margin-right:6px;vertical-align:middle"></i>'+s.name+': <b>'+fmt(s.values[i],d.kind)+'</b>'});
    tip.innerHTML=h;place(e)});
  svg.addEventListener('mouseleave',()=>{tip.style.display='none';if(cross)cross.style.display='none'})});
document.querySelectorAll('[data-tip]').forEach(el=>{el.addEventListener('mousemove',e=>{tip.innerHTML=el.dataset.tip;place(e)});
  el.addEventListener('mouseleave',()=>tip.style.display='none')});
"""

GLOSSARY = [
    ("After fees", "What the portfolio earned after advisory fees, contract charges and trading costs, before any tax."),
    ("After tax", "What the client could actually spend: yearly tax on dividends and gains is paid as it falls due, and at the end every "
                  "account is valued as spendable money (taxable holdings sold, IRA money taxed as it would be withdrawn, Roth in full)."),
    ("Yearly growth (CAGR)", "The steady yearly rate that turns the start value into the end value."),
    ("Real", "After inflation (CPI-U): growth in buying power."),
    ("Volatility", "How much the monthly returns swing, as a yearly figure. Higher = bumpier ride."),
    ("Worst fall (max drawdown)", "The largest drop from a high point to a later low point, before a new high."),
    ("Average of the worst 5% of months (CVaR)", "How bad the worst months were on average: a view of the left tail."),
    ("Sharpe ratio", "Growth above the T-bill rate per unit of volatility. Higher = more return for the risk taken."),
    ("Sortino ratio", "Like Sharpe, but only counts downside swings as risk."),
    ("Calmar ratio", "Yearly growth divided by the worst fall."),
    ("Beta", "How much the portfolio moved for each 1% move of the benchmark."),
    ("Alpha", "Yearly growth beyond what its beta to the benchmark explains."),
    ("Tracking error", "How far the portfolio's returns strayed from the benchmark's, as a yearly figure."),
    ("Up / down capture", "Share of the benchmark's up months (down months) the portfolio caught."),
    ("Same-risk mix", "A VTI/BND (stocks/bonds) mix with exactly the portfolio's volatility over the same months. Beating it means "
                      "the portfolio earned more than simply taking that much market risk cheaply."),
    ("M²", "The portfolio's return scaled to the stock market's volatility, so portfolios of different risk can be ranked on one scale."),
    ("Drift", "The same portfolio with no trades at all for the whole period: winners grow into a bigger share, losers into a smaller one."),
    ("Rebalanced", "Trades back to the starting weights by the rule (yearly by default), inside each account, paying trade costs and the tax its sales cause."),
    ("Rolling windows", "Every stretch of a given length, one per start month. They overlap, so they are not independent pieces of evidence."),
    ("Independent windows", "Back-to-back stretches with no shared months: fewer, but each one is separate evidence."),
    ("Holdout", "The last 24 months (Nov 2024 – Oct 2026), kept aside so an optimised portfolio can be checked on months it was never fitted on."),
    ("Walk-forward", "Learn on the past only, test on the next year, move forward a year, repeat."),
    ("Break-even", "The month from which the proposed portfolio's after-tax value stays at or above the current one's to the end."),
    ("Same risk", "The two portfolios' monthly returns are resampled together thousands of times; if the data cannot tell their volatility apart "
                  "(the middle 95% of resampled ratios includes 1), they count as the same risk. No tolerance is picked by hand."),
    ("Bands", "Ranges for inputs the data does not pin down (dividend tax type, trade cost figures, a missing cost basis): both ends are re-run."),
]

STEP_NAMES = {"start": "Start", "market_gain": "Market gain", "fees": "Fees", "trade_costs_and_compounding": "Trade costs + lost growth",
              "yearly_tax_and_compounding": "Yearly tax + lost growth", "tax_if_sold_and_deferred_liability": "Tax at the end", "after_tax_end": "After-tax end",
              "gross_advantage_same_start": "Better markets", "transition_cost_compounded": "Cost of switching",
              "fee_and_trade_cost_difference": "Fees and trading", "tax_difference": "Tax", "net_after_tax_advantage": "Net after tax"}
BENCH = {"60_40_VTI_BND": "60/40 stocks/bonds (VTI/BND)", "IVV_SP500": "S&P 500 (IVV)"}


# ------------------------------------------------------------------------------------------------ formatting
def _e(x):
    return html.escape("" if x is None else str(x))


def _g(d, *path):
    for p in path:
        if d is None:
            return None
        if isinstance(d, dict):
            d = d.get(p)
        elif isinstance(d, list) and isinstance(p, int) and -len(d) <= p < len(d):
            d = d[p]
        else:
            return None
    return d


def _pct(x, nd=2):
    return "n/a" if x is None else f"{x * 100:.{nd}f}%".replace("-", "−")


def _pp(x, nd=2):
    return "n/a" if x is None else f"{'+' if x > 0 else '−' if x < 0 else '±'}{abs(x) * 100:.{nd}f} pp"


def _usd(x, signed=False):
    if x is None:
        return "n/a"
    s = f"${abs(x):,.0f}"
    return ("−" + s if x < -0.5 else ("+" + s if signed and x > 0.5 else s))


def _usd_short(x):
    if x is None:
        return "n/a"
    a = abs(x)
    s = f"${a / 1e6:.2f}M" if a >= 1e6 else f"${a / 1e3:.0f}k" if a >= 1e4 else f"${a:,.0f}"
    return ("−" + s) if x < 0 else s


def _num(x, nd=2):
    return "n/a" if x is None else f"{x:.{nd}f}".replace("-", "−")


def _nz(x, alt="n/a"):
    return alt if x is None else x


def _share(x):
    """a contribution: share of the start value, signed"""
    return "n/a" if x is None else f"{'+' if x > 0 else '−' if x < 0 else ''}{abs(x) * 100:.1f}% of start"


def _fmt(x, kind):
    return {"pct": _pct, "usd": _usd, "x": _num, "n": lambda v: "n/a" if v is None else f"{v:,.0f}"}.get(kind, lambda v: _e(v))(x)


def _dfmt(x, kind):
    if x is None:
        return "n/a"
    return {"pct": _pp, "usd": lambda v: _usd(v, True), "x": lambda v: f"{v:+.2f}", "n": lambda v: f"{v:+,.0f}"}.get(kind, str)(x)


def _when(m):
    if not m:
        return "n/a"
    names = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
    try:
        return f"{names[int(str(m)[5:7]) - 1]} {str(m)[:4]}"
    except (ValueError, IndexError):
        return str(m)


# ------------------------------------------------------------------------------------------------ building blocks
class _Raw(str):
    """html that a table cell keeps as it is"""


def _table(head, rows, left_cols=1):
    th = "".join(f"<th class='{'l' if i < left_cols else ''}'>{_e(x)}</th>" for i, x in enumerate(head))
    out = []
    for r in rows:
        sub = isinstance(r, tuple) and r and r[0] == "__sub__"
        cells = r[1:] if sub else r
        out.append("<tr" + (" class='sub'" if sub else "") + ">" +
                   "".join(f"<td class='{'l' if i < left_cols else ''}'>{c if isinstance(c, _Raw) else _e(c)}</td>" for i, c in enumerate(cells)) + "</tr>")
    return f"<div class='scroll'><table><thead><tr>{th}</tr></thead><tbody>{''.join(out)}</tbody></table></div>"


def _tag(text, kind=""):
    return _Raw(f"<span class='tag {kind}'>{_e(text)}</span>")


def _dot(color):
    return f"<span class='dot' style='background:var({color})'></span>"


def _legend(items):
    out = []
    for it in items:
        n, c = it[0], it[1]
        d = len(it) > 2 and it[2]
        out.append(f'<span><i class="{"dash" if d else ""}" style="background:var({c});color:var({c})"></i>{_e(n)}</span>')
    return '<div class="legend">' + "".join(out) + "</div>"


def _tiles(items):
    out = []
    for it in items:
        k, v, n = it[:3]
        hero = len(it) > 3 and it[3]
        ln = 0 if isinstance(v, _Raw) else len(str(v))
        fs = " style=font-size:17px" if ln > 13 else " style=font-size:19px" if ln > 10 else ""
        out.append(f"<div class='tile{' hero' if hero else ''}'><div class='k'>{_e(k)}</div><div class='v'{fs}>{v if isinstance(v, _Raw) else _e(v)}</div><div class='n'>{_e(n)}</div></div>")
    return "<div class='tiles'>" + "".join(out) + "</div>"


def _section(sid, title, lede, body):
    return f"<section id='{sid}'><h2>{_e(title)}</h2>" + (f"<p class='lede'>{lede}</p>" if lede else "") + body + "</section>"


def _numbers(head, rows):
    return "<details><summary>Show the numbers</summary>" + _table(head, rows) + "</details>"


def _ticks(lo, hi, n=5):
    """round tick values covering [lo, hi]"""
    import math
    span = hi - lo
    if span <= 0:
        return [lo]
    raw = span / (n - 1)
    mag = 10 ** math.floor(math.log10(raw))
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
    t0 = math.floor(lo / step) * step
    out, t = [], t0
    while t <= hi + step * 0.5:
        out.append(round(t, 12) + 0.0)
        t += step
    return out


def _axis_fmt(v, kind):
    if kind == "pct":
        return _pct(v, 0)
    if kind == "usd":
        return _usd_short(v)
    return f"{v:.2f}"


def _line_chart(labels, series, kind="x", h=300, zero=None, end_labels=True):
    """series: [(name, colour var, values, dashed?)]; one y-axis; crosshair + tooltip; direct labels at the line ends"""
    W, L, R, T, B = 1000, 64, 170 if end_labels else 16, 14, 30
    series = [(tuple(s) + (False,))[:4] for s in series if s[2]]
    vals = [v for s in series for v in s[2] if v is not None]
    if not vals:
        return "<p class='flag'>no data</p>"
    extra = [zero] if zero is not None else []
    lo, hi = min(vals + extra), max(vals + extra)
    if hi - lo < 1e-12:
        lo, hi = lo - 0.01 * (abs(lo) or 1), hi + 0.01 * (abs(hi) or 1)
    ticks = _ticks(lo, hi)
    lo, hi = min(ticks[0], lo), max(ticks[-1], hi)
    n = len(labels)
    X = lambda i: L + i * (W - L - R) / max(1, n - 1)  # noqa: E731
    Y = lambda v: T + (hi - v) * (h - T - B) / (hi - lo)  # noqa: E731
    lab_txt = [_when(x) if len(str(x)) == 7 else str(x) for x in labels]
    spec = {"labels": lab_txt, "kind": kind, "series": [{"name": nm, "color": f"var({c})", "values": s} for nm, c, s, _ in series]}
    out = [f'<svg viewBox="0 0 {W} {h}" data-w="{W}" data-l="{L}" data-r="{R}" role="img" aria-label="{_e(", ".join(s[0] for s in series))}" data-chart=\'{_e(json.dumps(spec))}\'>']
    for v in ticks:
        out.append(f'<line x1="{L}" x2="{W - R}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="var(--grid)"/>'
                   f'<text x="{L - 8}" y="{Y(v) + 4:.1f}" text-anchor="end">{_axis_fmt(v, kind)}</text>')
    if zero is not None:
        out.append(f'<line x1="{L}" x2="{W - R}" y1="{Y(zero):.1f}" y2="{Y(zero):.1f}" stroke="var(--ink3)" stroke-width="1"/>')
    step = max(1, n // 8)
    for i in range(0, n, step):
        out.append(f'<text x="{X(i):.1f}" y="{h - 9}" text-anchor="middle">{_e(lab_txt[i])}</text>')
    ends = []
    for nm, c, s, dash in series:
        segs, cur = [], []
        for i, v in enumerate(s):
            if v is None:
                if cur:
                    segs.append(cur)
                cur = []
            else:
                cur.append(f"{X(i):.1f},{Y(v):.1f}")
        if cur:
            segs.append(cur)
        for sg in segs:
            out.append(f'<polyline points="{" ".join(sg)}" fill="none" stroke="var({c})" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"'
                       + (' stroke-dasharray="5 4"' if dash else "") + "/>")
        last = next(((i, v) for i, v in reversed(list(enumerate(s))) if v is not None), None)
        if last:
            ends.append([Y(last[1]), nm, c, last[1]])
    if end_labels:
        ends.sort()
        for j in range(1, len(ends)):
            ends[j][0] = max(ends[j][0], ends[j - 1][0] + 14)
        for y, nm, c, v in ends:
            out.append(f'<circle cx="{W - R + 6}" cy="{y:.1f}" r="3.5" fill="var({c})"/><text x="{W - R + 14}" y="{y + 4:.1f}" style="fill:var(--ink)">'
                       f'{_e(nm[:22])} {_pct(v, 1) if kind == "pct" else _axis_fmt(v, kind)}</text>')
    out.append(f'<line class="cross" x1="0" x2="0" y1="{T}" y2="{h - B}" stroke="var(--ink3)" stroke-dasharray="3 3" style="display:none"/></svg>')
    return "".join(out)


def _bars(labels, series, kind="pct", h=250):
    """grouped bars: series [(name, colour var, values)], zero baseline, rounded ends, tooltips"""
    W, L, R, T, B = 1000, 64, 12, 12, 30
    vals = [v for _, _, s in series for v in s if v is not None] + [0.0]
    ticks = _ticks(min(vals), max(vals) or 0.01)
    lo, hi = ticks[0], ticks[-1]
    Y = lambda v: T + (hi - v) * (h - T - B) / (hi - lo)  # noqa: E731
    gw = (W - L - R) / max(1, len(labels))
    k = len(series)
    bw = min(26, gw * 0.7 / k)
    out = [f'<svg viewBox="0 0 {W} {h}" role="img">']
    for v in ticks:
        out.append(f'<line x1="{L}" x2="{W - R}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="var(--grid)"/><text x="{L - 8}" y="{Y(v) + 4:.1f}" text-anchor="end">{_axis_fmt(v, kind)}</text>')
    out.append(f'<line x1="{L}" x2="{W - R}" y1="{Y(0):.1f}" y2="{Y(0):.1f}" stroke="var(--ink3)"/>')
    for i, lab in enumerate(labels):
        cx = L + gw * (i + 0.5)
        x0 = cx - (k * bw + (k - 1) * 2) / 2
        tipv = "<b>" + _e(lab) + "</b>" + "".join(f"<br>{_e(nm)}: {_fmt(s[i], kind)}" for nm, _, s in series)
        out.append(f'<rect x="{cx - gw / 2:.1f}" y="{T}" width="{gw:.1f}" height="{h - T - B}" fill="transparent" data-tip="{_e(tipv)}"/>')
        for j, (nm, c, s) in enumerate(series):
            v = s[i]
            if v is None:
                continue
            x = x0 + j * (bw + 2)
            y0, y1 = sorted((Y(0), Y(v)))
            out.append(f'<rect x="{x:.1f}" y="{y0:.1f}" width="{bw:.1f}" height="{max(1, y1 - y0):.1f}" rx="3" fill="var({c})" style="pointer-events:none"/>')
        out.append(f'<text x="{cx:.1f}" y="{h - 9}" text-anchor="middle">{_e(lab)}</text>')
    out.append("</svg>")
    return "".join(out)


def _waterfall(steps, h=270):
    """steps [{step, amount}]; 'start', 'after_tax_end' and 'net_after_tax_advantage' are totals, the rest add up between"""
    W, L, R, T, B = 1000, 64, 12, 18, 46
    totals = ("start", "after_tax_end", "net_after_tax_advantage")
    run, segs = 0.0, []
    for s in steps:
        a = s["amount"] or 0.0
        if s["step"] in totals:
            segs.append((s["step"], 0.0, a, a))
            run = a
        else:
            segs.append((s["step"], run, run + a, a))
            run += a
    allv = [x for sg in segs for x in (sg[1], sg[2])] + [0.0]
    ticks = _ticks(min(allv), max(allv) or 1.0)
    lo, hi = ticks[0], ticks[-1]
    Y = lambda v: T + (hi - v) * (h - T - B) / (hi - lo)  # noqa: E731
    gw = (W - L - R) / len(segs)
    out = [f'<svg viewBox="0 0 {W} {h}" role="img">']
    for v in ticks:
        out.append(f'<line x1="{L}" x2="{W - R}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="var(--grid)"/><text x="{L - 8}" y="{Y(v) + 4:.1f}" text-anchor="end">{_usd_short(v)}</text>')
    out.append(f'<line x1="{L}" x2="{W - R}" y1="{Y(0):.1f}" y2="{Y(0):.1f}" stroke="var(--ink3)"/>')
    prev_end = None
    for i, (nm, a, b, amt) in enumerate(segs):
        x = L + gw * i + gw * 0.18
        y0, y1 = sorted((Y(a), Y(b)))
        c = "--s1" if nm in totals else ("--good" if amt >= 0 else "--bad")
        label = STEP_NAMES.get(nm, nm.replace("_", " "))
        if prev_end is not None and nm not in totals:
            out.append(f'<line x1="{x - gw * 0.36:.1f}" x2="{x:.1f}" y1="{Y(prev_end):.1f}" y2="{Y(prev_end):.1f}" stroke="var(--ink3)" stroke-dasharray="2 3"/>')
        prev_end = b
        out.append(f'<rect x="{x:.1f}" y="{y0:.1f}" width="{gw * 0.64:.1f}" height="{max(1.5, y1 - y0):.1f}" rx="3" fill="var({c})" data-tip="<b>{_e(label)}</b><br>{_e(_usd(amt, nm not in totals))}"/>')
        out.append(f'<text x="{x + gw * 0.32:.1f}" y="{h - 26}" text-anchor="middle">{_e(label)}</text>'
                   f'<text x="{x + gw * 0.32:.1f}" y="{h - 10}" text-anchor="middle" style="fill:var(--ink);font-weight:600">{_e(_usd_short(amt) if nm in totals else ("+" if amt >= 0 else "") + _usd_short(amt))}</text>')
    out.append("</svg>")
    return "".join(out)


def _meter(rows, maxv=1.0):
    """horizontal bars for a few labelled shares: rows [(label, colour var, value 0..1, text)]"""
    out = []
    for lab, c, v, txt in rows:
        w = 0 if v is None else 100 * min(1, max(0, v / maxv))
        out.append(f"<div style='display:grid;grid-template-columns:70px minmax(0,1fr) 110px;gap:10px;align-items:center;margin:8px 0'>"
                   f"<span>{_e(lab)}</span><span style='background:var(--grid);border-radius:4px;height:14px;display:block'>"
                   f"<span style='display:block;height:14px;border-radius:4px;width:{w:.1f}%;background:var({c})'></span></span><b>{_e(txt)}</b></div>")
    return "".join(out)


def _page(title, eyebrow, meta, toc, body):
    nav = "".join(f"<a href='#{a}'>{_e(b)}</a>" for a, b in toc)
    return (f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>{_e(title)}</title><style>{CSS}</style></head><body>"
            f"<div class='top'><div class='in'><div class='eyebrow'>{_e(eyebrow)}</div><h1>{_e(title)}</h1><div class='meta'>{meta}</div></div></div>"
            f"<div class='layout'><nav class='toc' aria-label='Sections'>{nav}</nav><main>{body}</main></div>"
            f"<div class='tip'></div><script>{JS}</script></body></html>")


# ------------------------------------------------------------------------------------------------ shared pieces
def _household_line(r):
    h = r.get("household") or {}
    if not h:
        return []
    return [f"<span>Household <b>{_e(h.get('state'))}</b>, {_e(h.get('filing_status'))}, age {_e(h.get('age'))}</span>",
            f"<span>Income in the tax model <b>{_usd(h.get('ordinary_income'))}</b>" + (f" + Social Security {_usd(h.get('social_security'))}" if h.get("social_security") else "") + "</span>"]


def _meta(r):
    fp = r["full_period"]
    bits = [f"<span>Period <b>{_when(fp['window']['start'])} – {_when(fp['window']['end'])}</b> ({fp['window']['months']} months)</span>"]
    bits += _household_line(r)
    bits.append(f"<span>Rebalancing <b>{_e(r['settings']['rebalance'])}</b></span><span>Engine {_e(r.get('engine_version'))}</span>")
    return "".join(bits)


def _status_tags(r):
    ok = r.get("engine_status") == "ok"
    ts = r.get("tax_source") or {}
    tags = [_tag("self-checks pass" if ok else "a self-check failed", "good" if ok else "bad")]
    if ts:
        v2 = bool(ts.get("commit"))
        tags.append(_tag(f"tax: team tax engine v2 ({ts['commit']})" if v2 else "tax: fallback model (v2 not used)", "good" if v2 else "bad"))
        if v2 and ts.get("state_tax_by_fallback_model"):
            tags.append(_tag("state tax: fallback model for " + ", ".join(ts["state_tax_by_fallback_model"]), ""))
    if r.get("needs_input"):
        tags.append(_tag(f"{len(r['needs_input'])} inputs missing", "bad"))
    if r.get("data_warnings"):
        tags.append(_tag(f"{len(r['data_warnings'])} data warnings", "bad"))
    return " ".join(tags)


METRIC_ROWS = [("cumulative", "Total growth", "pct"), ("cagr", "Yearly growth (CAGR)", "pct"), ("cagr_real", "Yearly growth after inflation", "pct"),
               ("best_month", "Best month", "pct"), ("worst_month", "Worst month", "pct"), ("best_12m", "Best 12 months", "pct"), ("worst_12m", "Worst 12 months", "pct"),
               ("positive_month_share", "Months with a gain", "pct"), ("volatility", "Volatility (yearly)", "pct"), ("downside_deviation", "Downside deviation", "pct"),
               ("max_drawdown", "Worst fall from a peak", "pct"), ("drawdown_peak", "… peak month", "m"), ("drawdown_trough", "… low month", "m"),
               ("drawdown_recovery", "… back at the peak", "m"), ("months_to_recover", "… months from the low to recover", "n"), ("ulcer_index", "Ulcer index (depth × length of falls)", "pct"),
               ("var_95_monthly", "Monthly loss exceeded 1 month in 20 (VaR 95%)", "pct"), ("cvar_95_monthly", "Average of the worst 5% of months (CVaR)", "pct"),
               ("sharpe", "Sharpe ratio", "x"), ("sortino", "Sortino ratio", "x"), ("calmar", "Calmar ratio", "x")]


def _cell(v, kind):
    if kind == "m":
        return _when(v) if v else "not yet"
    if kind == "n" and v is None:
        return "not yet"
    return _fmt(v, kind)


def _assumptions_block(r):
    d = r.get("disclosure") or {}
    flags = (r.get("flags") or []) + [f"data: {w['series']}: {', '.join(map(str, w['flags']))}" for w in r.get("data_warnings") or []]
    out = ["<div class='card'><h3 style='margin-top:0'>What the numbers rest on</h3><ul class='clean'>" + "".join(f"<li>{_e(a)}</li>" for a in d.get("assumptions", [])) +
           f"<li>{_e(d.get('survivorship'))}</li><li>{_e(d.get('period'))}</li><li>IRA money: {_e((r.get('client') or {}).get('deferred_rule'))}</li></ul>"]
    if r.get("needs_input"):
        out.append("<h3>Inputs missing</h3><ul class='clean'>" + "".join(f"<li>{_e(x)}</li>" for x in r["needs_input"]) + "</ul>")
    if flags:
        out.append(f"<details><summary>{len(flags)} notes on the inputs</summary><ul class='clean'>" + "".join(f"<li class='flag'>{_e(f)}</li>" for f in flags) + "</ul></details>")
    if d.get("refused_windows"):
        out.append("<details><summary>Windows not run</summary><ul class='clean'>" + "".join(f"<li class='flag'>{_e(x)}</li>" for x in d["refused_windows"]) + "</ul></details>")
    out.append(f"<p style='margin-top:12px'><b>{_e(d.get('statement'))}</b></p></div>")
    return "".join(out)


def _glossary():
    return "<div class='card'><dl class='gloss'>" + "".join(f"<dt>{_e(a)}</dt><dd>{_e(b)}</dd>" for a, b in GLOSSARY) + "</dl></div>"


# ================================================================================================ one portfolio
def render(result, comparison=None, title=None):
    r = strip_internal(result)
    if r.get("status") != "ok" or "full_period" not in r:
        return _page("Back-test not run", "Back-test", "", [], f"<div class='card'><p><b>{_e(r.get('status'))}</b>: {_e(_g(r, 'error', 'message'))}</p>"
                     + ("<ul class='clean'>" + "".join(f"<li>{_e(x)}</li>" for x in r.get("needs_input") or []) + "</ul>" if r.get("needs_input") else "") + "</div>")
    fp, ch = r["full_period"], r["charts"]
    m, lv = fp["money"], fp["levels"]
    nf = lv["net_fees"]
    title = title or f"Back-test: {r.get('portfolio_id')}"
    parts = []

    # ---- summary
    at, a0 = m.get("end_value_after_tax"), m.get("start_value_after_tax")
    sentence = (f"<b>{_usd(m['start_value'])}</b> held in this portfolio from {_when(fp['window']['start'])} would have grown to "
                f"<b>{_usd(m['end_value_net_fees'])}</b> after fees by {_when(fp['window']['end'])}: <b>{_pct(nf['cagr'])}</b> a year. "
                + (f"After all tax it is worth <b>{_usd(at)}</b> in spendable money (from {_usd(a0)} at the start): <b>{_pct(m.get('after_tax_cagr'))}</b> a year, "
                   f"{_pct(m.get('after_tax_cagr_real'))} after inflation. " if at is not None else "Its after-tax value cannot be computed (an input is missing). ")
                + (f"Its worst fall was <b>{_pct(nf['max_drawdown'], 1)}</b> ({_when(nf.get('drawdown_peak'))} to {_when(nf.get('drawdown_trough'))})"
                   + (f", back at its peak by {_when(nf.get('drawdown_recovery'))}." if nf.get("drawdown_recovery") else ", and it had not recovered by the end.")
                   if (nf.get("max_drawdown") or 0) < 0 else "It never fell below a previous high."))
    tiles = [("End value after tax", _usd(at), f"pre-tax {_usd(m['end_value_pre_tax'])}", True),
             ("Yearly growth after tax", _pct(m.get("after_tax_cagr")), "spendable money, start to end"),
             ("Yearly growth after fees", _pct(nf["cagr"]), f"before fees {_pct(lv['gross']['cagr'])}"),
             ("Worst fall", _pct(nf["max_drawdown"], 1), f"recovered in {nf.get('months_to_recover')} months" if nf.get("months_to_recover") is not None else "not recovered"),
             ("Volatility", _pct(nf["volatility"], 1), f"Sharpe {_num(nf.get('sharpe'))}"),
             ("Fees and trade costs", _usd((m.get("advisory_and_contract_fees") or 0) + (m.get("trade_costs") or 0)), f"growth lost {_pct(_g(fp, 'drag', 'fee_and_cost_drag'))} a year"),
             ("Tax paid along the way", _usd(m.get("tax_paid_yearly")), f"plus {_usd(m.get('tax_at_end_if_sold'))} at the end if sold")]
    parts.append(_section("summary", "Summary", None, f"<p class='answer'>{sentence}</p><p style='margin:10px 0 0'>{_status_tags(r)}</p>" + _tiles(tiles)))

    # ---- growth
    g = ch["growth_of_1"]
    other = g.get("drift_net_fees") or g.get("rebalanced_net_fees")
    ser = [("After fees", "--s1", g.get("net_fees")), ("After tax", "--s2", g.get("after_tax")),
           ("Left to drift" if g.get("drift_net_fees") else "Rebalanced", "--s6", other, True),
           ("60/40 VTI/BND", "--s3", g.get("60_40_VTI_BND")), ("S&P 500 (IVV)", "--s4", g.get("IVV_SP500"))]
    ser = [s for s in ser if s[2]]
    rows = [[_when(mo)] + [_num(s[2][i], 3) if s[2][i] is not None else "n/a" for s in ser] for i, mo in enumerate(ch["months"])][::3]
    parts.append(_section("growth", "Growth of $1", "Each line starts at 1. After tax = one dollar of spendable money, valued at each month end as if everything were turned into cash.",
                          "<div class='card'>" + _legend([(s[0], s[1], len(s) > 3 and s[3]) for s in ser]) + _line_chart(ch["months"], ser) +
                          _numbers(["Month"] + [s[0] for s in ser], rows) + "</div>"))

    # ---- money
    money_rows = [["Start value", _usd(m["start_value"])], ["Start value after tax (if cashed in today)", _usd(m.get("start_value_after_tax"))],
                  ["End value before fees and tax", _usd(m.get("end_value_gross"))], ["End value after fees", _usd(m.get("end_value_net_fees"))],
                  ["End value after yearly tax (still invested)", _usd(m.get("end_value_pre_tax"))], ["End value after all tax (spendable)", _usd(at)],
                  ["End value if cashed out at once (penalties, surrender charges)", _usd(m.get("end_value_cash_out_today"))],
                  ["Advisory and contract fees", _usd(m.get("advisory_and_contract_fees"))], ["Trade costs", _usd(m.get("trade_costs"))],
                  ["Tax paid along the way", _usd(m.get("tax_paid_yearly"))], ("__sub__", "federal", _usd(m.get("tax_federal"))), ("__sub__", "state", _usd(m.get("tax_state"))),
                  ("__sub__", "NIIT (3.8%)", _usd(m.get("tax_niit"))), ["Tax at the end if taxable holdings are sold", _usd(m.get("tax_at_end_if_sold"))],
                  ["Tax still owed on IRA / deferred money", _usd(m.get("deferred_tax_liability_at_end"))],
                  ["… its average rate (withdrawn evenly)", _pct(m.get("deferred_average_rate"))], ["Marginal rate on extra ordinary income", _pct(m.get("marginal_ordinary_rate"))],
                  ["Surrender charges if cashed out", _usd(m.get("surrender_charges_if_cashed_out"))], ["Inflation over the period", _pct((m.get("inflation_factor") or 1) - 1)]]
    inc = m.get("income_by_character") or {}
    inc_names = {"q": "Qualified dividends", "o": "Ordinary dividends and interest", "lt": "Capital-gain distributions", "roc": "Return of capital",
                 "ex": "Tax-exempt interest", "unk": "Unknown type (taxed by the band rule)"}
    inc_rows = [[inc_names.get(k, k), _usd(v)] for k, v in inc.items()]
    dr = fp.get("drag") or {}
    drag_rows = [["Fees and trade costs", _pct(dr.get("fee_and_cost_drag"))], ["Tax paid each year", _pct(dr.get("yearly_tax_drag"))], ["Tax due at the end", _pct(dr.get("tax_at_end_drag"))]]
    parts.append(_section("money", "Where the money went", "From the start value to the spendable end value, step by step. Costs and yearly tax include the growth the money paid out would have earned.",
                          "<div class='card'>" + _waterfall(ch["waterfall"]) + "</div><div class='grid2'><div class='card'><h3 style='margin-top:0'>Dollars</h3>" + _table(["Item", "Amount"], money_rows) +
                          "</div><div><div class='card'><h3 style='margin-top:0'>Growth lost a year to</h3>" + _table(["Cause", "Per year"], drag_rows) +
                          "</div><div class='card'><h3 style='margin-top:0'>Income received (taxable accounts)</h3>" + (_table(["Type", "Amount"], inc_rows) if inc_rows else "<p class='flag'>none</p>") + "</div></div></div>"))

    parts.append(_section("bands", "How sure is the after-tax figure?", "Inputs the data does not pin down are run at both ends.", _bands_single(m)))

    head = ["Measure", "Before fees", "After fees", "After yearly tax"]
    rr = [[lab] + [_cell(lv[k].get(key), kind) for k in ("gross", "net_fees", "net_tax")] for key, lab, kind in METRIC_ROWS]
    parts.append(_section("risk", "Return and risk", "Every return and risk measure at three levels. The rest of the report reads risk on the after-fees line.",
                          "<div class='card'>" + _table(head, rr) + "</div>"))

    vb = fp.get("versus_benchmark") or {}
    bcagr = fp.get("benchmark_cagr") or {}
    brows = [[BENCH.get(k, k), _pct(bcagr.get(k)), _num(v.get("beta")), _pp(v.get("alpha")), _num(v.get("correlation")), _pct(v.get("tracking_error")),
              _num(v.get("information_ratio")), _pct(v.get("up_capture"), 0), _pct(v.get("down_capture"), 0)] for k, v in vb.items()]
    er = fp.get("equal_risk") or {}
    eq = (f"<p>Over the same months, a VTI/BND mix with <b>{_pct(er.get('stock_share'), 0)}</b> in stocks had exactly this portfolio's volatility and grew "
          f"<b>{_pct(er.get('mix_cagr'))}</b> a year. This portfolio grew <b>{_pp(er.get('excess_cagr_at_equal_risk'))}</b> a year against that mix. "
          f"Scaled to the stock market's volatility, its return (M²) is {_pct(er.get('m2'))}, {_pp(er.get('m2_minus_market'))} against the market.</p>")
    parts.append(_section("bench", "Against benchmarks", "Benchmarks are total-return funds, before fees and tax. Alpha and beta are on monthly returns after fees.",
                          "<div class='card'>" + _table(["Benchmark", "Its yearly growth", "Beta", "Alpha / yr", "Correlation", "Tracking error", "Information ratio", "Up capture", "Down capture"], brows) +
                          "</div><div class='card'><h3 style='margin-top:0'>At the same risk</h3>" + eq + "</div>"))

    parts.append(_section("drift", "Rebalanced or left to drift", "The same portfolio run twice: traded back to its starting weights by the rule, and left alone with no trades at all.",
                          _drift_block(fp.get("rebalancing_effect") or {}, r.get("stress") or [], ch)))

    stress = r.get("stress") or []
    srows = [[s["name"].replace("_", " "), f"{_when(s['window']['start'])} – {_when(s['window']['end'])}", _pct(s["return_net_fees"], 1), _pct(s["max_drawdown"], 1),
              _pct(s["benchmark_return"].get("60_40_VTI_BND"), 1), _pct(s["benchmark_return"].get("IVV_SP500"), 1),
              s["months_to_recover_after"] if s.get("months_to_recover_after") is not None else "not yet"] for s in stress]
    parts.append(_section("falls", "Falls and stress periods", "How far it fell from each high point, and how it did in the market shocks of the decade.",
                          "<div class='card'>" + _line_chart(ch["months"], [("Below the last peak", "--bad", ch["underwater"])], kind="pct", h=200, zero=0.0) + "</div>" +
                          ("<div class='card'>" + _table(["Period", "Months", "Portfolio after fees", "Worst fall inside", "60/40", "S&P 500", "Months to regain the level"], srows) +
                           "<p class='flag'>Each stress period starts from the starting weights. Months to regain: from the stress start until the full-period path is back at its level before the stress.</p></div>" if srows else "")))

    cal = r["calendar_years"]
    labs = [c["year"] + ("*" if c["partial"] else "") for c in cal]
    parts.append(_section("calendar", "Calendar years", "Each calendar year's return after fees, next to the 60/40 benchmark. * = part of a year.",
                          "<div class='card'>" + _legend([("Portfolio after fees", "--s1"), ("60/40 VTI/BND", "--s3")]) +
                          _bars(labs, [("Portfolio after fees", "--s1", [c["return_net_fees"] for c in cal]), ("60/40 VTI/BND", "--s3", [c["benchmark_60_40"] for c in cal])]) +
                          _table(["Year", "Months", "Before fees", "After fees", "After yearly tax", "60/40", "S&P 500", "Tax paid", "Income"],
                                 [[labs[i], c["months"], _pct(c["return_gross"]), _pct(c["return_net_fees"]), _pct(c["return_net_tax"]), _pct(c["benchmark_60_40"]),
                                   _pct(c["benchmark_ivv"]), _usd(c["tax_paid"]), _usd(c["income"])] for i, c in enumerate(cal)]) + "</div>"))

    parts.append(_section("windows", "Every start month", "The same portfolio started in every month: the spread of outcomes a client could have had, depending on when they began.",
                          _rolling_block(r, ch)))
    parts.append(_section("oos", "Held-out months and walk-forward", None, _oos_block(r)))
    parts.append(_section("holdings", "Holdings", "What each holding added, after fees and before tax, and how the mix moved.", _holdings_block(r, ch)))
    parts.append(_section("tax", "Tax", "Tax is the extra tax the portfolio causes on top of the household's own income, under 2026 law.", _tax_block(r)))
    if comparison and comparison.get("status") == "ok":
        parts.append(_section("compare", "Against the other portfolio", "The full side-by-side view is in the comparison report.", _compare_short(comparison)))
    cov = (r.get("coverage") or {}).get("per_holding") or {}
    covrows = [[k, v.get("series"), _when(v.get("first")), _when(v.get("last")), v.get("holes", "")] for k, v in cov.items()]
    checks = [[c["check"], _tag("pass", "good") if c["pass"] else _tag("FAIL", "bad"), c.get("difference", "")] for c in r.get("checks") or []]
    parts.append(_section("data", "Data, checks and assumptions", None,
                          "<div class='grid2'><div class='card'><h3 style='margin-top:0'>Self-checks on this run</h3>" + _table(["Check", "Result", "Difference"], checks) +
                          "</div><div class='card'><h3 style='margin-top:0'>Data per holding</h3>" + _table(["Holding", "Series", "From", "To", "Gaps"], covrows) + "</div></div>" +
                          _assumptions_block(r)))
    parts.append(_section("glossary", "Words used in this report", None, _glossary()))
    parts.append(f"<footer>Data built {_e(r['panel']['built'])} · tax: {_e((r.get('tax_source') or {}).get('provider'))} · run in {_e(r.get('runtime_ms'))} ms</footer>")
    toc = [("summary", "Summary"), ("growth", "Growth"), ("money", "Where the money went"), ("bands", "How sure"), ("risk", "Return and risk"), ("bench", "Benchmarks"),
           ("drift", "Rebalanced vs drift"), ("falls", "Falls and stress"), ("calendar", "Calendar years"), ("windows", "Every start month"), ("oos", "Holdout, walk-forward"),
           ("holdings", "Holdings"), ("tax", "Tax")] + ([("compare", "Comparison")] if comparison else []) + [("data", "Data and assumptions"), ("glossary", "Glossary")]
    return _page(title, "Back-test report · one portfolio", _meta(r), toc, "".join(parts))


def _bands_single(m):
    rows = []
    b = m.get("end_value_after_tax_band") or {}
    if b:
        rows.append(["Dividend tax type unknown for some payments", _usd(b.get("all_unknown_qualified")), _usd(b.get("base")), _usd(b.get("all_unknown_ordinary")),
                     "low tax: all qualified · high tax: all ordinary"])
    t = m.get("trade_cost_band") or {}
    if t:
        rows.append(["Trade cost figures", _usd(_g(t, "low_cost", "end_value_after_tax")), _usd(_g(t, "base", "end_value_after_tax")), _usd(_g(t, "high_cost", "end_value_after_tax")),
                     f"trade costs {_usd(_g(t, 'low_cost', 'trade_costs'))} / {_usd(_g(t, 'base', 'trade_costs'))} / {_usd(_g(t, 'high_cost', 'trade_costs'))}"])
    bb = m.get("end_value_after_tax_basis_band")
    if bb:
        rows.append(["Cost basis not given", "", _usd(bb.get("base")), _usd(bb.get("other_end")), f"{len(bb.get('holdings') or [])} holding(s); see the notes on the inputs"])
    if not rows:
        return "<div class='card'><p class='flag'>No band applies.</p></div>"
    return "<div class='card'>" + _table(["What is uncertain", "One end", "Used", "Other end", "Detail"], rows) + "<p class='flag'>After-tax end value at each end. A wide band means the input matters; it is reported, never hidden.</p></div>"


def _drift_block(re_, stress, ch):
    if "rebalanced" not in re_:
        return "<div class='card'><p class='flag'>not available</p></div>"
    a, d, df = re_["rebalanced"], re_["drift"], re_["difference_rebalanced_minus_drift"]
    rows_def = [("cagr_net_fees", "Yearly growth after fees", "pct"), ("after_tax_cagr", "Yearly growth after tax", "pct"), ("end_value_net_fees", "End value after fees", "usd"),
                ("end_value_after_tax", "End value after tax", "usd"), ("volatility", "Volatility", "pct"), ("max_drawdown", "Worst fall", "pct"), ("worst_12m", "Worst 12 months", "pct"),
                ("sharpe", "Sharpe ratio", "x"), ("sortino", "Sortino ratio", "x"), ("trade_costs", "Trade costs", "usd"), ("tax_paid_yearly", "Tax paid along the way", "usd"),
                ("trades", "Trades", "n"), ("turnover_per_year", "Share traded a year", "pct")]
    rows = [[lab, _fmt(a.get(k), kind), _fmt(d.get(k), kind), _dfmt(df.get(k), kind)] for k, lab, kind in rows_def]
    wd = re_.get("weight_drift") or {}
    moves = [[x["holding_id"], _pct(x["weight_start"], 1), _pct(x["weight_end_if_left"], 1), _pp(x["change"], 1)] for x in wd.get("largest_moves") or []]
    roll = re_.get("rolling") or {}
    rrows = [[k, v["windows"], _pct(v.get("rebalanced_ahead_share"), 0), _pct(v.get("drift_ahead_share"), 0), _pct(v.get("tie_share"), 0),
              _pp(_g(v, "yearly_growth_difference", "worst")), _pp(_g(v, "yearly_growth_difference", "median")), _pp(_g(v, "yearly_growth_difference", "best"))] for k, v in roll.items()]
    srows = [[s["name"].replace("_", " "), _pct(_g(s, "inside_full_period", "rebalanced", "return"), 1), _pct(_g(s, "inside_full_period", "drift", "return"), 1),
              _pct(_g(s, "inside_full_period", "rebalanced", "max_drawdown"), 1), _pct(_g(s, "inside_full_period", "drift", "max_drawdown"), 1)] for s in stress if s.get("inside_full_period")]
    g = ch["growth_of_1"]
    if g.get("drift_net_fees"):
        reb_line, drift_line = g.get("net_fees"), g.get("drift_net_fees")
    else:
        reb_line, drift_line = g.get("rebalanced_net_fees"), g.get("net_fees")
    verdict = df.get("end_value_after_tax")
    txt = (f"Rebalancing ({re_['rebalance_rule']}) ended <b>{_usd(abs(verdict))} {'ahead of' if verdict >= 0 else 'behind'}</b> leaving it alone, after tax. "
           f"Left alone, <b>{_pct(wd.get('share_of_portfolio_moved'), 0)}</b> of the portfolio would have moved away from its starting weights; "
           f"rebalancing changed the volatility by {_pp(df.get('volatility'))} and the worst fall by {_pp(df.get('max_drawdown'))}.") if verdict is not None else ""
    return ("<div class='card'><p class='answer' style='font-size:15px'>" + txt + "</p>" +
            _legend([(f"Rebalanced ({re_['rebalance_rule']})", "--s1"), ("Left to drift", "--s2", True)]) +
            _line_chart(ch["months"], [("Rebalanced", "--s1", reb_line), ("Left to drift", "--s2", drift_line, True)], h=240) + "</div>" +
            "<div class='grid2'><div class='card'><h3 style='margin-top:0'>Full period, side by side</h3>" + _table(["Measure", "Rebalanced", "Left to drift", "Difference"], rows) +
            "</div><div><div class='card'><h3 style='margin-top:0'>How far the mix drifts if left alone</h3>" + _table(["Holding", "Start", "End if left", "Change"], moves) +
            "</div>" + ("<div class='card'><h3 style='margin-top:0'>In the stress periods (inside the full run)</h3>" + _table(["Period", "Rebalanced", "Drift", "Worst fall, rebalanced", "Worst fall, drift"], srows) + "</div>" if srows else "") +
            "</div></div>" + ("<div class='card'><h3 style='margin-top:0'>Every start month (after fees, before tax)</h3>" +
                              _table(["Length", "Windows", "Rebalanced ahead", "Drift ahead", "Same", "Worst gap / yr", "Median gap / yr", "Best gap / yr"], rrows) +
                              "<p class='flag'>Gap = rebalanced minus drift. 'Same' = no rebalancing date inside the window.</p></div>" if rrows else ""))


def _rolling_block(r, ch):
    rows = []
    for k, v in r["rolling"].items():
        a, p, dd = v.get("cagr_after_tax") or {}, v.get("cagr_pre_tax") or {}, v.get("max_drawdown") or {}
        rows.append([k, v["windows"], _pct(p.get("worst")), _pct(p.get("p10")), _pct(p.get("median")), _pct(p.get("p90")), _pct(p.get("best")),
                     _pct(a.get("worst")), _pct(a.get("median")), _pct(a.get("best")), _pct(dd.get("worst"), 1), _pct(v.get("share_losing_money"), 0), len(r["nonoverlapping"].get(k, []))])
    no = []
    for k, lst in r["nonoverlapping"].items():
        for w in lst:
            no.append([k, f"{_when(w['start'])} – {_when(w['end'])}", _pct(w.get("cagr_pre_tax")), _pct(w.get("cagr_after_tax")), _pct(w.get("max_drawdown"), 1), _usd(w.get("end_after_tax"))])
    r12, v12 = ch.get("rolling_12m_return") or [], ch.get("rolling_12m_volatility") or []
    return ("<div class='card'>" + _table(["Length", "Windows", "Worst / yr", "P10", "Median", "P90", "Best", "Worst after tax", "Median after tax", "Best after tax", "Worst fall", "Share losing money", "Independent"], rows) +
            "<p class='flag'>Before tax = after fees. Overlapping windows share most of their months, so they are not separate evidence; the last column counts back-to-back windows.</p>" +
            "<details><summary>Independent (back-to-back) windows, each listed</summary>" + _table(["Length", "Months", "Growth / yr after fees", "After tax", "Worst fall", "End after tax"], no) + "</details></div>" +
            "<div class='card'><h3 style='margin-top:0'>Trailing 12 months</h3>" + _legend([("12-month return", "--s1"), ("12-month volatility", "--s2")]) +
            _line_chart(ch["months"], [("12-month return", "--s1", r12), ("12-month volatility", "--s2", v12)], kind="pct", h=220, zero=0.0) + "</div>")


def _oos_block(r):
    out = []
    hb = r.get("holdout") or {}
    if hb:
        out.append("<div class='card'><h3 style='margin-top:0'>Fitting months and held-out months</h3>" + _table(
            ["Period", "Months", "Growth / yr after fees", "After tax / yr", "Volatility", "Worst fall", "Sharpe"],
            [[("Before the holdout" if k == "in_sample" else "Holdout"), f"{_when(b['window']['start'])} – {_when(b['window']['end'])}", _pct(b["levels"]["net_fees"]["cagr"]),
              _pct(b["money"].get("after_tax_cagr")), _pct(b["levels"]["net_fees"]["volatility"]), _pct(b["levels"]["net_fees"]["max_drawdown"], 1), _num(b["levels"]["net_fees"].get("sharpe"))]
             for k, b in hb.items()]) + "<p class='flag'>An optimiser must choose its portfolio using months before Nov 2024 only; the holdout then shows how the choice did on months it never saw.</p></div>")
    wf = r.get("walk_forward") or {}
    if wf.get("status") == "ok":
        chn = wf["out_of_sample_chained"]
        out.append("<div class='card'><h3 style='margin-top:0'>Walk-forward</h3>" + _table(["Learn on", "Test on", "Learn: growth / yr", "Test: growth / yr", "Test: after tax / yr", "Test: worst fall"],
                   [[f"{_when(x['train']['window']['start'])} – {_when(x['train']['window']['end'])}", f"{_when(x['test']['window']['start'])} – {_when(x['test']['window']['end'])}",
                     _pct(x["train"]["cagr_net_fees"]), _pct(x["test"]["cagr_net_fees"]), _pct(x["test"]["after_tax_cagr"]), _pct(x["test"]["max_drawdown"], 1)] for x in wf["folds"]]) +
                   f"<p class='flag'>Test years chained: {_pct(chn.get('cagr'))} a year over {chn['months']} months, worst fall {_pct(chn.get('max_drawdown'), 1)}. "
                   f"The test year had the same sign as its learning period in {_e(wf['folds_test_same_sign_as_train'])} folds. For a fixed portfolio this checks consistency; "
                   "the optimiser's walk-forward re-chooses the portfolio each year.</p></div>")
    pr = r.get("proxy_run") or {}
    if pr.get("status") == "ok":
        out.append(f"<div class='callout warn'><b>{_e(pr['label'])}</b><br>Over {_when(pr['window']['start'])} – {_when(pr['window']['end'])}: {_pct(_g(pr, 'levels', 'net_fees', 'cagr'))} a year after fees, "
                   f"worst fall {_pct(_g(pr, 'levels', 'net_fees', 'max_drawdown'), 1)}. Proxies: " + _e(", ".join(f"{p['product']} ← {p['proxy']} (correlation {p['correlation']})" for p in pr["proxies"])) + "</div>")
    return "".join(out) or "<div class='card'><p class='flag'>Not run for this portfolio.</p></div>"


def _holdings_block(r, ch):
    at = r.get("attribution") or {}
    mk = r["full_period"].get("makeup") or {}
    rows = [[h["holding_id"], h["series"].replace("panel:", ""), h["account_id"], _pct(h.get("weight_start"), 1), _pct(h.get("weight_end"), 1), _usd(h.get("gain_after_fees")), _share(h.get("contribution"))]
            for h in sorted(at.get("by_holding") or [], key=lambda h: -(h.get("weight_start") or 0))]
    cls = [[k.replace("_", " "), _share(v)] for k, v in sorted((at.get("by_asset_class") or {}).items(), key=lambda kv: -(kv[1] or 0))]
    acc = [[k, _share(v)] for k, v in (at.get("by_account") or {}).items()]
    out = ["<div class='card'>" + _table(["Holding", "Product", "Account", "Weight at start", "Weight at end", "Gain after fees", "Contribution"], rows) +
           f"<p class='flag'>Contribution = gain / start value. {mk.get('holdings')} holdings; top 10 hold {_pct(mk.get('top10_share'), 0)}; concentration (HHI) {_num(mk.get('hhi'), 3)}; "
           f"traded {_pct(mk.get('turnover_per_year'), 1)} of the portfolio a year in {mk.get('trades')} trades; {_pct(_g(mk, 'locked_by_exit_charges', 'share'), 0)} held under surrender charges.</p></div>",
           "<div class='grid2'><div class='card'><h3 style='margin-top:0'>By asset class</h3>" + _table(["Class", "Contribution"], cls) +
           "</div><div class='card'><h3 style='margin-top:0'>By account</h3>" + _table(["Account", "Contribution"], acc) + "</div></div>"]
    alloc = (ch.get("allocation_over_time") or {}).get("by_holding_series")
    if alloc:
        items = sorted(alloc.items(), key=lambda kv: -(kv[1][0] or 0))
        show = items[:5]
        if len(items) > 5:
            show.append(("Other", [sum((v[i] or 0) for _, v in items[5:]) for i in range(len(ch["months"]))]))
        cols = ["--s1", "--s2", "--s3", "--s4", "--s5", "--s6"]
        out.append("<div class='card'><h3 style='margin-top:0'>Mix over time (rebalanced run)</h3>" + _legend([(k, cols[i]) for i, (k, _) in enumerate(show)]) +
                   _line_chart(ch["months"], [(k, cols[i], v) for i, (k, v) in enumerate(show)], kind="pct", h=230) + "</div>")
    return "".join(out)


def _tax_block(r):
    m = r["full_period"]["money"]
    cl = r.get("client") or {}
    h = r.get("household") or {}
    rows = [["State", h.get("state")], ["Filing status", h.get("filing_status")], ["Age", h.get("age")], ["People 65+", h.get("people_65_plus")],
            ["Ordinary income (wages, pensions, interest)", _usd(h.get("ordinary_income"))], ["Qualified dividends and gains outside the portfolio", _usd(h.get("qualified_dividends_and_gains"))],
            ["Social Security", _usd(h.get("social_security"))], ["Deduction", _usd(h.get("deduction"))],
            ["Plan-until age", f"{_g(cl, 'plan_until_age', 'value')} ({_g(cl, 'plan_until_age', 'source')})"],
            ["IRA withdrawals start at", f"{_g(cl, 'withdrawal_start_age', 'value')} ({_g(cl, 'withdrawal_start_age', 'source')})"]]
    trows = [["Federal", _usd(m.get("tax_federal"))], ["State", _usd(m.get("tax_state"))], ["NIIT", _usd(m.get("tax_niit"))], ["Total along the way", _usd(m.get("tax_paid_yearly"))],
             ["At the end if sold", _usd(m.get("tax_at_end_if_sold"))], ["Still owed on IRA money", _usd(m.get("deferred_tax_liability_at_end"))]]
    out = ["<div class='grid2'><div class='card'><h3 style='margin-top:0'>The household the tax used</h3>" + _table(["Fact", "Value"], rows) +
           f"<p class='flag'>{_e(cl.get('deferred_rule'))}</p></div><div class='card'><h3 style='margin-top:0'>Tax caused by the portfolio</h3>" + _table(["Part", "Amount"], trows) + "</div></div>"]
    ts = r.get("tax_source") or {}
    if ts:
        srows = [["Computed by", _e(ts.get("provider"))], ["Tax engine commit", _e(ts.get("commit") or "none")],
                 ["Law", _e(ts.get("law") or "2026 law, today's household every year")]]
        if ts.get("commit"):
            srows.append(["Calculations by v2 / by the fallback model", f"{ts.get('calculations_by_v2', 0):,} / {ts.get('calculations_by_fallback_model', 0):,}"])
        fb = ts.get("state_tax_by_fallback_model") or {}
        srows += [[f"State tax {k}: fallback model", _e(v)] for k, v in fb.items()]
        srows += [["Whole year by the fallback model", f"{_e(k)} ({n}x)"] for k, n in (ts.get("whole_year_fallback_reasons") or {}).items()]
        if ts.get("reason"):
            srows.append(["Why v2 was not used", _e(ts["reason"])])
        out.append("<div class='card'><h3 style='margin-top:0'>Where the tax figures come from</h3>" + _table(["", ""], srows) +
                   "<ul class='clean'>" + "".join(f"<li>{_e(x)}</li>" for x in ts.get("from_elsewhere") or []) + "</ul></div>")
    fc = r.get("tax_fallback_check") or {}
    if fc.get("status") == "ok":
        crow = [[k, v.get("agree"), v.get("differs"), v.get("not_checked"), _usd((fc.get("max_abs_difference") or {}).get(k))] for k, v in (fc.get("by_component") or {}).items()]
        out.append("<div class='card'><h3 style='margin-top:0'>Fallback model against v2 (diagnostic)</h3>" +
                   _table(["Part", "Agree", "Differ", "Not checked", "Largest difference"], crow) + f"<p class='flag'>{_e(fc.get('note'))}</p></div>")
    return "".join(out)


def _compare_short(c):
    la, lb = c["labels"]["a"], c["labels"]["b"]
    be = c["break_even"]
    return "<div class='card'>" + _table(["Measure", "Value"], [
        ["Cost of switching", _usd(c["transition_cost"]["amount"])], [f"After-tax end value, {lb} minus {la}", _usd(c["after_tax_end"]["difference"], True)],
        ["After-tax value stays ahead from month", be["historical_months_full_period"] if be["historical_months_full_period"] is not None else "never in the data"],
        ["Risk", _g(c, "risk_level", "text") or "n/a"], ["Client's risk answer", c["risk_answer_check"]["status"]], ["Better on every measure?", c["dominance"]["verdict"]]]) + "</div>"


# ================================================================================================ CI against PI
def render_compare(result_a, result_b, comparison, title=None):
    c = comparison or {}
    if c.get("status") != "ok":
        return _page("Comparison not run", "Back-test comparison", "", [], f"<div class='card'><p>{_e(c.get('status'))}: {_e(_g(c, 'error', 'message'))}</p></div>")
    live_a, live_b = result_a, result_b
    a, b = strip_internal(result_a), strip_internal(result_b)
    la, lb = c["labels"]["a"], c["labels"]["b"]
    fa, fb = a["full_period"], b["full_period"]
    ma, mb = fa["money"], fb["money"]
    title = title or f"{lb} against {la}"
    diff = c["after_tax_end"]["difference"]
    parts = []

    # ---- the answer
    be = c["break_even"]
    ws = c.get("win_share") or {}
    longest = max(ws, key=lambda k: int(k[:-1])) if ws else None
    ahead = diff is not None and diff > 0
    rel = diff / c["after_tax_end"][la] if (diff is not None and c["after_tax_end"].get(la)) else None
    rl = c.get("risk_level") or {}
    lw = ws.get(longest) if longest else None
    sent = (f"Over {_when(c['window']['start'])} – {_when(c['window']['end'])}, the client would have ended <b>{_usd(abs(diff)) if diff is not None else 'n/a'} "
            f"{'better' if ahead else 'worse'} off</b> after every cost and tax by moving to the {_e(lb)}"
            + (f" ({'+' if rel > 0 else '−'}{abs(rel) * 100:.1f}%)" if rel is not None else "") + ". "
            + f"Switching cost <b>{_usd(c['transition_cost']['amount'])}</b> on day one. "
            + (f"The {_e(lb)} was ahead after tax in <b>{lw['rolling_win_share_after_tax'] * 100:.0f}%</b> of the {lw['rolling_windows']} overlapping {longest} stretches "
               f"({lw['independent_wins_after_tax']} of {lw['independent_windows']} independent). " if lw and lw.get("rolling_win_share_after_tax") is not None else "")
            + (f"Risk: {_e(rl.get('text'))}." if rl.get("text") else "")
            + (f"<br><span style='font-size:15px;color:var(--ink2)'>Biggest holding changes: {_e(_g(c, 'holding_swaps', 'text'))}.</span>" if _g(c, "holding_swaps", "text") else ""))
    bem = be.get("historical_months_full_period")
    tiles = [(f"After-tax end, {lb} − {la}", _Raw(f"<span class='{'pos' if ahead else 'neg'}'>{_e(_usd(diff, True))}</span>"), f"{la} {_usd(c['after_tax_end'][la])} · {lb} {_usd(c['after_tax_end'][lb])}", True),
             ("Cost of switching", _usd(c["transition_cost"]["amount"]), f"{_pct(c['transition_cost']['share_of_start'], 2)} of the start value"),
             ("Stays ahead from", "day one" if bem == 0 else (f"month {bem}" if bem is not None else "never"), "after tax, full period"),
             ("Yearly growth after tax", f"{_pct(ma.get('after_tax_cagr'), 1)} → {_pct(mb.get('after_tax_cagr'), 1)}", f"{la} → {lb}"),
             ("Volatility", f"{_pct(fa['levels']['net_fees']['volatility'], 1)} → {_pct(fb['levels']['net_fees']['volatility'], 1)}", (rl.get("verdict") or "").replace("_", " ") + " risk"),
             ("Worst fall", f"{_pct(fa['levels']['net_fees']['max_drawdown'], 1)} → {_pct(fb['levels']['net_fees']['max_drawdown'], 1)}", f"{la} → {lb}")]
    flips = _g(c, "bands", "sign_changes_within") or []
    warn = (f"<div class='callout warn'><b>The answer depends on an uncertain input:</b> {_e(', '.join(x.replace('_', ' ') for x in flips))}. See 'Does the answer hold?'.</div>" if flips else "")
    parts.append(_section("answer", "The answer", None, f"<p class='answer'>{sent}</p>" + warn + _tiles(tiles) + f"<p class='flag'>{_e(c.get('note'))}</p>"))

    # ---- value over time
    months = a["charts"]["months"]

    def dollars(r, key, start_key):
        gl = r["charts"]["growth_of_1"].get(key)
        s = r["full_period"]["money"].get(start_key)
        return [None if (x is None or s is None) else x * s for x in gl] if gl else None
    ata, atb = dollars(a, "after_tax", "start_value_after_tax"), dollars(b, "after_tax", "start_value_after_tax")
    nfa, nfb = dollars(a, "net_fees", "start_value"), dollars(b, "net_fees", "start_value")
    gap = [None if (x is None or y is None) else y - x for x, y in zip(ata or [], atb or [])]
    n = len(months)
    parts.append(_section("path", "Value over time", "Spendable (after-tax) value of each portfolio at every month end, in dollars, and the gap between them. Dashed: after fees, before tax.",
                          "<div class='card'>" + _legend([(f"{la} after tax", "--s1"), (f"{lb} after tax", "--s2"), (f"{la} after fees", "--s1", True), (f"{lb} after fees", "--s2", True)]) +
                          _line_chart(months, [(f"{la} after tax", "--s1", ata), (f"{lb} after tax", "--s2", atb), (f"{la} after fees", "--s1", nfa, True), (f"{lb} after fees", "--s2", nfb, True)], kind="usd", h=320) +
                          _numbers(["Month", f"{la} after tax", f"{lb} after tax", "Gap"], [[_when(mo), _usd((ata or [None] * n)[i]), _usd((atb or [None] * n)[i]), _usd(gap[i] if gap else None, True)]
                                                                                         for i, mo in enumerate(months)][::3]) + "</div>" +
                          ("<div class='card'><h3 style='margin-top:0'>Gap after tax, " + _e(lb) + " minus " + _e(la) + "</h3>" +
                           _line_chart(months, [("Gap", "--s2", gap)], kind="usd", h=200, zero=0.0, end_labels=False) + "</div>" if any(x is not None for x in gap) else "")))

    # ---- where the difference comes from
    wf = c.get("waterfall")
    wf_rows = [[STEP_NAMES.get(s["step"], s["step"]), _usd(s["amount"], True)] for s in wf or []]
    expl = ("<ul class='clean'><li><b>Better markets</b>: what the " + _e(lb) + "'s holdings would have earned more than the " + _e(la) + "'s from the same start, before fees and tax.</li>"
            "<li><b>Cost of switching</b>: the day-one cost, grown at the " + _e(lb) + "'s return.</li><li><b>Fees and trading</b>: the difference in advisory fees, contract charges and trade costs.</li>"
            "<li><b>Tax</b>: the difference in yearly tax and in the tax due at the end.</li></ul>")
    hs = c.get("holding_swaps") or {}
    swap_html = ""
    if hs.get("rows"):
        act = {"added": "added", "removed": "removed", "more": "more", "less": "less", "same": "same"}
        srows = [[x["product"], _pct(x.get(f"weight_{la}"), 1), _pct(x.get(f"weight_{lb}"), 1), _tag(act[x["action"]], ""), _pct(x.get("product_cagr"), 1), _usd(x.get("effect"), True)]
                 for x in hs["rows"] if x["action"] != "same" or abs(x.get("effect") or 0) >= 1]
        srows.append([_Raw("<b>Sum of the swaps</b>"), "", "", "", "", _usd(hs.get("sum_of_effects"), True)])
        srows.append(["Rebalancing and the mix moving over time", "", "", "", "", _usd(hs.get("other"), True)])
        srows.append([_Raw("<b>Better markets (the first step)</b>"), "", "", "", "", _usd(hs.get("better_markets_step"), True)])
        swap_html = ("<div class='card'><h3 style='margin-top:0'>Which holdings moved the result</h3>" +
                     (f"<p>{_e(hs.get('text'))}.</p>" if hs.get("text") else "") +
                     _table(["Product", f"{la} weight", f"{lb} weight", "Change", "Its growth / yr", "Effect"], srows) +
                     f"<p class='flag'>Effect = start value × change in weight × (the product's growth − the {_e(la)}'s growth of {_pct(hs.get(la + '_cagr_before_fees'), 1)} a year), before fees and tax. "
                     "Money moved into a product that grew less than the current portfolio costs; into one that grew more, gains.</p></div>")
    parts.append(_section("why", "Where the difference comes from", "The after-tax gap split into its causes. The steps add up to the gap.",
                          ("<div class='card'>" + _waterfall((wf or [])[:-1] + [{"step": "net_after_tax_advantage", "amount": wf[-1]["amount"]}]) + "</div>" if wf else "") +
                          "<div class='grid2'><div class='card'>" + _table(["Cause", f"{lb} − {la}"], wf_rows) + "</div><div class='card'>" + expl + "</div></div>" + swap_html))

    # ---- side by side
    rows = []
    for x in c.get("side_by_side") or []:
        k = x["kind"]
        better = x.get("better")
        rows.append([x["label"], _fmt(x.get(la), k), _fmt(x.get(lb), k), _dfmt(x.get("difference"), k),
                     _tag(f"{better} better", "good" if better == lb else "bad") if better else _Raw("<span class='flag'>—</span>")])
    parts.append(_section("side", "Every measure, side by side", "Same months, same household, same tax rules. Differences are " + _e(lb) + " minus " + _e(la) + ".",
                          "<div class='card'>" + _table(["Measure", la, lb, "Difference", ""], rows) + "</div>"))

    # ---- risk
    rc = c.get("risk_answer_check") or {}
    ss = rl.get("equivalent_stock_share") or {}
    meter = _meter([(la, "--s1", ss.get(la), f"{_pct(ss.get(la), 0)} stocks"), (lb, "--s2", ss.get(lb), f"{_pct(ss.get(lb), 0)} stocks")])
    iv = rl.get("interval") or [None, None]
    test = ((f"<p>{_e(rl.get('reading'))}. Verdict: <b>{_e(rl.get('text'))}</b>.</p>" if rl.get("reading") else f"<p>{_e(rl.get('text') or rl.get('verdict'))}</p>") +
            f"<p class='flag'>How: the two portfolios' monthly returns over the same months are resampled together {(_g(rl, 'settings', 'resamples') or 4000):,} times in blocks of about "
            f"{_g(rl, 'settings', 'mean_block_months') or 6} months (so calm and stormy stretches stay together), and the volatility ratio is measured in each resampled history. "
            "If the middle 95% of those ratios includes 1, the data cannot tell the two risks apart and they count as the same risk. No tolerance is picked by hand. "
            f"The same test on the worst 5% of months gives {_num(_g(rl, 'downside_ratio_interval', 0))}x – {_num(_g(rl, 'downside_ratio_interval', 1))}x.</p>")
    ans = rc.get("answer")
    if rc.get("status") == "no_answer":
        ra_txt = "The household gives no risk answer."
    else:
        ra_txt = (f"The client asked for <b>{_e(ans)}</b> risk" + (f" and a worst fall of at most <b>{_pct(rc.get('max_tolerable_loss'), 0)}</b>" if rc.get("max_tolerable_loss") is not None else "") +
                  f". Rule: {_e(rc.get('rule'))}. Result: " + str(_tag("meets the answer", "good") if rc.get("status") == "ok" else _tag("breaks the answer", "bad")) +
                  (f" The {_e(lb)}'s worst fall, {_pct(_g(rc, 'max_drawdown', 'PI'), 1)}, is beyond the client's limit." if rc.get("worst_fall_within_limit") is False else ""))
    sa, sb = {s["name"]: s for s in a.get("stress") or []}, {s["name"]: s for s in b.get("stress") or []}
    srows = [[nm.replace("_", " "), _pct(sa[nm]["return_net_fees"], 1), _pct(sb[nm]["return_net_fees"], 1), _pct(sa[nm]["max_drawdown"], 1), _pct(sb[nm]["max_drawdown"], 1),
              sa[nm]["months_to_recover_after"] if sa[nm].get("months_to_recover_after") is not None else "not yet",
              sb[nm]["months_to_recover_after"] if sb[nm].get("months_to_recover_after") is not None else "not yet"] for nm in sa if nm in sb]
    parts.append(_section("risk", "Risk", "Is the proposed portfolio riskier, and does it respect what the client asked for?",
                          "<div class='grid2'><div class='card'><h3 style='margin-top:0'>Behaves like a stock/bond mix of</h3>" + meter +
                          "<p class='flag'>The VTI/BND mix that had the same volatility over the same months.</p></div><div class='card'><h3 style='margin-top:0'>The client's risk answer</h3><p>" + ra_txt + "</p></div></div>" +
                          "<div class='card'><h3 style='margin-top:0'>Is the risk really different?</h3>" + test + "</div>" +
                          "<div class='card'><h3 style='margin-top:0'>Falls from the peak</h3>" + _legend([(la, "--s1"), (lb, "--s2")]) +
                          _line_chart(months, [(la, "--s1", a["charts"]["underwater"]), (lb, "--s2", b["charts"]["underwater"])], kind="pct", h=220, zero=0.0) + "</div>" +
                          ("<div class='card'><h3 style='margin-top:0'>Stress periods</h3>" + _table(["Period", f"{la} return", f"{lb} return", f"{la} worst fall", f"{lb} worst fall", f"{la} months to regain", f"{lb} months to regain"], srows) + "</div>" if srows else "")))

    # ---- how often, from when
    wrows = [[k, v["rolling_windows"], _pct(v.get("rolling_win_share_after_tax"), 0), _pct(v.get("rolling_win_share_pre_tax"), 0),
              f"{v['independent_wins_after_tax']} of {v['independent_windows']}", _usd(_g(v, "after_tax_difference", "worst"), True), _usd(_g(v, "after_tax_difference", "median"), True),
              _usd(_g(v, "after_tax_difference", "best"), True)] for k, v in ws.items()]
    chart = ""
    try:
        ra, rb = live_a["_paths"]["rolling_rows"], live_b["_paths"]["rolling_rows"]
        cols = {"1y": "--s1", "2y": "--s2", "4y": "--s3", "8y": "--s4"}
        starts = [x["start"] for x in ra[min(ra, key=lambda k: int(k[:-1]))]]
        ser = []
        for L in sorted(ra, key=lambda k: int(k[:-1])):
            if L not in rb:
                continue
            d = {x["start"]: (None if None in (x["end_after_tax"], y["end_after_tax"]) else y["end_after_tax"] - x["end_after_tax"]) for x, y in zip(ra[L], rb[L])}
            ser.append((f"{L} windows", cols.get(L, "--s5"), [d.get(s) for s in starts]))
        if ser:
            chart = ("<div class='card'><h3 style='margin-top:0'>After-tax gap by start month</h3>" + _legend([(s[0], s[1]) for s in ser]) +
                     _line_chart(starts, ser, kind="usd", h=240, zero=0.0) + "<p class='flag'>Each point: start in that month and hold for the window length; " + _e(lb) + " minus " + _e(la) +
                     " after tax. Above zero = " + _e(lb) + " ahead.</p></div>")
    except (KeyError, TypeError, ValueError):
        pass
    dist = be.get("historical_over_rolling_starts") or {}
    berows = [["From the full-period start: stays ahead from month", bem if bem is not None else "never in the data"],
              ["… first time it caught up (it may fall back)", be.get("first_touch_months_full_period") if be.get("first_touch_months_full_period") is not None else "never"],
              [f"Over every {dist.get('length', '')} start: never caught up", _pct(dist.get("never_share"), 0)],
              ["… months to stay ahead: median (P10 – P90)", "never caught up" if dist.get("median_months") is None else f"{dist['median_months']} ({_nz(dist.get('p10_months'))} – {_nz(dist.get('p90_months'))})"],
              ["After-tax shortfall at the start", _usd(be.get("after_tax_gap_at_start"))],
              ["Forward estimate at the full-period growth rates (years)", be.get("forward_years") if be.get("forward_years") is not None else f"n/a: the {lb} does not grow faster after tax"]] + \
             [[f"Extra growth a year the {lb} needs to break even in {k}", _pct(v)] for k, v in (be.get("required_extra_return_per_year") or {}).items()]
    parts.append(_section("often", "How often, and from when", "Did the result depend on the start month? And how long until the switch paid for itself?",
                          "<div class='card'>" + _table(["Length", "Overlapping windows", f"{lb} ahead after tax", "… before tax", "Independent windows won", "Worst gap", "Median gap", "Best gap"], wrows) +
                          "<p class='flag'>Overlapping windows share most of their months; only the independent count is separate evidence.</p></div>" + chart +
                          "<div class='card'><h3 style='margin-top:0'>Break-even</h3>" + _table(["Measure", "Value"], berows) + "</div>"))

    # ---- year by year
    ca, cb = {x["year"]: x for x in a["calendar_years"]}, {x["year"]: x for x in b["calendar_years"]}
    yrs = [y for y in ca if y in cb]
    parts.append(_section("years", "Year by year", "Each calendar year's return after fees. * = part of a year. Tax is settled every 12 months from the start month, so the last part year's tax sits in the tax due at the end.",
                          "<div class='card'>" + _legend([(la, "--s1"), (lb, "--s2"), ("60/40", "--s3")]) +
                          _bars([y + ("*" if ca[y]["partial"] else "") for y in yrs], [(la, "--s1", [ca[y]["return_net_fees"] for y in yrs]), (lb, "--s2", [cb[y]["return_net_fees"] for y in yrs]),
                                                                                        ("60/40", "--s3", [ca[y]["benchmark_60_40"] for y in yrs])]) +
                          _table(["Year", f"{la} after fees", f"{lb} after fees", "Difference", f"{la} after yearly tax", f"{lb} after yearly tax", f"{la} tax paid", f"{lb} tax paid"],
                                 [[y + ("*" if ca[y]["partial"] else ""), _pct(ca[y]["return_net_fees"]), _pct(cb[y]["return_net_fees"]), _pp((cb[y]["return_net_fees"] or 0) - (ca[y]["return_net_fees"] or 0)),
                                   _pct(ca[y]["return_net_tax"]), _pct(cb[y]["return_net_tax"]), _usd(ca[y]["tax_paid"]), _usd(cb[y]["tax_paid"])] for y in yrs]) + "</div>"))

    # ---- rebalanced vs drift
    rv = c.get("rebalancing_vs_drift") or {}
    rrows = []
    for lab, kind, key in (("Yearly growth after fees", "pct", "cagr_net_fees"), ("End value after tax", "usd", "end_value_after_tax"), ("Volatility", "pct", "volatility"), ("Worst fall", "pct", "max_drawdown")):
        row = [lab]
        for L in (la, lb):
            row += [_fmt(_g(rv, L, "rebalanced", key), kind), _fmt(_g(rv, L, "drift", key), kind), _dfmt(_g(rv, L, "difference", key), kind)]
        rrows.append(row)
    rrows.append(["Trade costs"] + sum([[_usd(_g(rv, L, "rebalanced", "trade_costs")), _usd(_g(rv, L, "drift", "trade_costs")), ""] for L in (la, lb)], []))
    rrows.append(["Share of the mix that drifts if left"] + sum([["", _pct(_g(rv, L, "share_moved_if_left"), 0), ""] for L in (la, lb)], []))
    parts.append(_section("drift", "Rebalanced or left to drift", "Each portfolio run both ways: rebalanced by its rule, and left alone with no trades. Difference = rebalanced minus drift.",
                          "<div class='card'>" + _table(["Measure", f"{la} rebalanced", f"{la} drift", "Difference", f"{lb} rebalanced", f"{lb} drift", "Difference"], rrows) + "</div>"))

    # ---- bands
    bd = c.get("bands") or {}
    brows = []
    names = {"dividend_type": ("Dividend tax type", ("all_unknown_qualified", "base", "all_unknown_ordinary")), "trade_costs": ("Trade cost figures", ("low_cost", "base", "high_cost")),
             "cost_basis": ("Missing cost basis", (None, "base", "other_end"))}
    for k, (nm, keys) in names.items():
        if k in bd:
            brows.append([nm] + [(_usd(bd[k].get(x), True) if x else "") for x in keys] + [_tag("can flip the answer", "bad") if k in flips else _tag("same answer", "good")])
    parts.append(_section("hold", "Does the answer hold?", "The after-tax gap (" + _e(lb) + " minus " + _e(la) + ") at both ends of every uncertain input.",
                          "<div class='card'>" + (_table(["Uncertain input", "One end", "Used", "Other end", ""], brows) if brows else "<p class='flag'>No band applies.</p>") + "</div>"))

    # ---- holdings
    def hold_table(r):
        return _table(["Holding", "Product", "Account", "Weight", "Contribution"], [[h["holding_id"], h["series"].replace("panel:", ""), h["account_id"], _pct(h.get("weight_start"), 1), _share(h.get("contribution"))]
                                                                                for h in sorted(_g(r, "attribution", "by_holding") or [], key=lambda h: -(h.get("weight_start") or 0))])
    parts.append(_section("holdings", "Holdings", "What each portfolio holds, and what each holding added after fees and before tax.",
                          f"<div class='grid2'><div class='card'><h3 style='margin-top:0'>{_dot('--s1')}{_e(la)}</h3>" + hold_table(a) + f"</div><div class='card'><h3 style='margin-top:0'>{_dot('--s2')}{_e(lb)}</h3>" + hold_table(b) + "</div></div>"))

    # ---- tax and fees
    trows = [["Tax paid along the way", _usd(ma.get("tax_paid_yearly")), _usd(mb.get("tax_paid_yearly"))], ("__sub__", "federal", _usd(ma.get("tax_federal")), _usd(mb.get("tax_federal"))),
             ("__sub__", "state", _usd(ma.get("tax_state")), _usd(mb.get("tax_state"))), ("__sub__", "NIIT", _usd(ma.get("tax_niit")), _usd(mb.get("tax_niit"))),
             ["Tax at the end if sold", _usd(ma.get("tax_at_end_if_sold")), _usd(mb.get("tax_at_end_if_sold"))],
             ["Tax still owed on IRA money", _usd(ma.get("deferred_tax_liability_at_end")), _usd(mb.get("deferred_tax_liability_at_end"))],
             ["Advisory and contract fees", _usd(ma.get("advisory_and_contract_fees")), _usd(mb.get("advisory_and_contract_fees"))],
             ["Trade costs", _usd(ma.get("trade_costs")), _usd(mb.get("trade_costs"))]]
    fw = _g(c, "fees", "warning")
    pif = _g(c, "fees", "pi_fee_flags") or []
    unk = sum(((_g(c, "fees", "unknown_fee_accounts") or {}).values()), [])
    parts.append(_section("taxfees", "Tax and fees", None, "<div class='card'>" + _table(["Item", la, lb], trows) +
                          (f"<div class='callout warn'>{_e(fw)}: {_e(', '.join(unk))}</div>" if fw else "") +
                          ("<p class='flag'>" + _e(pif[0]) + (f" (and {len(pif) - 1} more accounts)" if len(pif) > 1 else "") + "</p>" if pif else "") + "</div>"))

    # ---- holdout and walk-forward
    ha, hb_ = a.get("holdout") or {}, b.get("holdout") or {}
    orows = []
    for k, nm in (("in_sample", "Before the holdout"), ("holdout", "Holdout")):
        if k in ha and k in hb_:
            orows.append([nm, f"{_when(ha[k]['window']['start'])} – {_when(ha[k]['window']['end'])}", _pct(ha[k]["levels"]["net_fees"]["cagr"]), _pct(hb_[k]["levels"]["net_fees"]["cagr"]),
                          _pct(ha[k]["money"].get("after_tax_cagr")), _pct(hb_[k]["money"].get("after_tax_cagr")), _pct(ha[k]["levels"]["net_fees"]["max_drawdown"], 1), _pct(hb_[k]["levels"]["net_fees"]["max_drawdown"], 1)])
    wa, wb = a.get("walk_forward") or {}, b.get("walk_forward") or {}
    wrows2 = []
    if wa.get("status") == "ok" and wb.get("status") == "ok":
        for x, y in zip(wa["folds"], wb["folds"]):
            xa, yb = x["test"]["after_tax_cagr"], y["test"]["after_tax_cagr"]
            win = lb if (None not in (xa, yb) and yb > xa) else la
            wrows2.append([f"{_when(x['test']['window']['start'])} – {_when(x['test']['window']['end'])}", _pct(xa), _pct(yb), _tag(win, "good" if win == lb else "")])
    body = (("<div class='card'>" + _table(["Period", "Months", f"{la} growth / yr", f"{lb} growth / yr", f"{la} after tax / yr", f"{lb} after tax / yr", f"{la} worst fall", f"{lb} worst fall"], orows) + "</div>" if orows else "") +
            ("<div class='card'><h3 style='margin-top:0'>Walk-forward test years</h3>" + _table(["Test year", f"{la} after tax / yr", f"{lb} after tax / yr", "Ahead"], wrows2) +
             "<p class='flag'>Both portfolios fixed; the optimiser's own walk-forward re-chooses the PI each year (Backtester.walk_forward).</p></div>" if wrows2 else ""))
    parts.append(_section("oos", "Held-out months and walk-forward", None, body or "<div class='card'><p class='flag'>Not run.</p></div>"))

    parts.append(_section("data", "Assumptions and notes", None, f"<h3>{_e(la)}</h3>" + _assumptions_block(a) + f"<h3>{_e(lb)}</h3>" + _assumptions_block(b)))
    parts.append(_section("glossary", "Words used in this report", None, _glossary()))
    parts.append(f"<footer>Data built {_e(a['panel']['built'])} · tax: {_e((a.get('tax_source') or {}).get('provider'))} · engine {_e(a.get('engine_version'))}</footer>")
    toc = [("answer", "The answer"), ("path", "Value over time"), ("why", "Where it comes from"), ("side", "Every measure"), ("risk", "Risk"), ("often", "How often, from when"),
           ("years", "Year by year"), ("drift", "Rebalanced vs drift"), ("hold", "Does it hold?"), ("holdings", "Holdings"), ("taxfees", "Tax and fees"), ("oos", "Holdout, walk-forward"),
           ("data", "Assumptions"), ("glossary", "Glossary")]
    meta = (f"<span>{_dot('--s1')}<b>{_e(la)}</b> {_e(a.get('portfolio_id'))}</span><span>{_dot('--s2')}<b>{_e(lb)}</b> {_e(b.get('portfolio_id'))}</span>"
            f"<span>Same months <b>{_when(c['window']['start'])} – {_when(c['window']['end'])}</b></span>" + "".join(_household_line(a)) +
            f"<span>Fee where a record states none: 1.00% a year on managed accounts, both sides</span>" +
            _proxy_line(a, b))
    return _page(title, "Back-test report · current against proposed", meta, toc, "".join(parts))


def _proxy_line(*results):
    """header note of a long-history run (B51): which product stood in for which, and until when"""
    seen = {}
    for r in results:
        for px in ((r or {}).get("proxies_used") or {}).get("proxies") or []:
            seen[px["product"]] = px
    if not seen:
        return ""
    txt = "; ".join(f"{k} uses {v['proxy']} for {v['proxy_months']}" for k, v in sorted(seen.items()))
    return f"<span><b>Long-history run with proxies</b>: {_e(txt)}</span>"

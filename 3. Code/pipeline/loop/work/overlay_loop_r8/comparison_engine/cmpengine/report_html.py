"""The comparison report: one self-contained HTML page per client (no external data; fonts from Google Fonts with fallbacks).

    html = render(out)          # out = compare_client(...)
Recommendation first, then how it was decided, the scorecard, suitability, the projection, the back-test, costs and tax,
the client facts used, and every flag. Tables are static HTML (complete without script); charts are inline SVG drawn by a
small script from the embedded data, with hover read-outs.
"""
from __future__ import annotations

import html as H
import json
import math

from .persona import PILLAR_NAMES, PILLARS
from .scoring import HURDLE_POINTS, SCALE_TEXT

SERIES = ["ci", "s1", "s2", "s3", "s4"]
MODE_NAME = {"dominance": "Dominance (decides)", "persona": "Persona weights (description)", "fixed": "Fixed weights (description)", "goals": "Goals-priority ladder (description)"}


# ------------------------------------------------------------------------------------------- formatting
def e(x):
    return H.escape("" if x is None else str(x))


def usd(x, d=0):
    if x is None or (isinstance(x, float) and not math.isfinite(x)):
        return "–"
    if abs(x) < 0.5 * 10 ** (-d):
        x = 0.0
    s = f"{abs(x):,.{d}f}"
    return f"−${s}" if x < 0 else f"${s}"


def pct(x, d=1, sign=False):
    if x is None or (isinstance(x, float) and not math.isfinite(x)):
        return "–"
    v = x * 100
    s = f"{v:+.{d}f}%" if sign else f"{v:.{d}f}%"
    return s.replace("-", "−")


def num(x, d=2):
    if x is None or (isinstance(x, float) and not math.isfinite(x)):
        return "–"
    return f"{x:.{d}f}".replace("-", "−")


def g(d, *ks):
    for k in ks:
        if not isinstance(d, dict):
            return None
        d = d.get(k)
    return d


def chip(text, kind="neutral"):
    return f'<span class="chip chip-{kind}">{e(text)}</span>'


def sw(i):
    return f'<i class="sw" style="background:var(--{SERIES[i % len(SERIES)]})"></i>'


# ------------------------------------------------------------------------------------------- tables
def metric_table(cands, rows, caption=None):
    """rows: (label, getter, formatter, better: 'hi'|'lo'|None, note)"""
    head = "".join(f'<th class="num">{sw(i)}{e(c["label"])}</th>' for i, c in enumerate(cands))
    body = []
    for label, get, fmt, better, note in rows:
        vals = []
        for c in cands:
            try:
                vals.append(get(c))
            except Exception:  # noqa: BLE001
                vals.append(None)
        nums = [v for v in vals if isinstance(v, (int, float)) and math.isfinite(v)]
        best = None
        if better and len(nums) > 1 and max(nums) != min(nums):
            best = max(nums) if better == "hi" else min(nums)
        tds = "".join(f'<td class="num{" best" if best is not None and v == best else ""}">{fmt(v)}</td>' for v in vals)
        nt = f'<span class="rownote">{e(note)}</span>' if note else ""
        body.append(f"<tr><th scope=\"row\">{e(label)}{nt}</th>{tds}</tr>")
    cap = f"<caption>{e(caption)}</caption>" if caption else ""
    return f'<div class="tw"><table class="mt">{cap}<thead><tr><th>Metric</th>{head}</tr></thead><tbody>{"".join(body)}</tbody></table></div>'


def B(k):
    return lambda c: c["bt"].get(k)


def R(k):
    return lambda c: c["rt"].get(k)


def VS(k):
    return lambda c: (c["bt"].get("vs_ci") or {}).get(k)


# ------------------------------------------------------------------------------------------- sections
def _summary(out):
    n, dec, cands = out["narrative"], out["decision"], out["candidates"]
    sel, conf = dec["selected"], dec["confidence"]
    kind = {"switch": "good", "keep": "neutral", "no_suitable_candidate": "bad", "no_single_answer": "warn"}[sel["verdict"]]
    vtxt = {"switch": "Switch", "keep": "Keep current", "no_suitable_candidate": "No suitable candidate", "no_single_answer": "No single answer"}[sel["verdict"]]
    if sel.get("keep_basis") == "default":
        vtxt = "Keep current (by default)"
    ckind = {"HIGH": "good", "MEDIUM": "warn", "LOW": "bad"}[conf["grade"]]
    f = out["client"]
    why = "".join(f"<li>{e(x)}</li>" for x in n["why"])
    gives = "".join(f"<li>{e(x)}</li>" for x in n["gives_up"]) or "<li>Nothing material.</li>"
    watch = "".join(f"<li>{e(x)}</li>" for x in n["watch"])
    modes = "".join(f'<div class="mode{" sel" if m == dec["mode"] else ""}"><span class="lbl">{e(MODE_NAME[m])}{" · deciding" if m == dec["mode"] else ""}</span>'
                    f'<b>{e(dec["decisions"][m]["winner"])}</b><span class="muted">{e(dec["decisions"][m]["verdict"].replace("_", " "))}</span></div>' for m in (("dominance",) if "dominance" in dec["decisions"] else ()) + ("persona", "fixed", "goals"))
    clear = conf.get("clearance_points")
    dom_mode = dec["mode"] == "dominance"
    tol_chip = chip("Tolerance: one standard error") if dom_mode else chip(('Clearance ' + num(clear, 1) + ' pts') if clear is not None else 'Clearance n/a') + chip('Hurdle ' + num(HURDLE_POINTS, 0) + ' pts')
    foot = (f"Confidence: {e(conf['meaning'])}. Nothing is weighted or scaled: the weighted views above are a description only." if dom_mode else
            f"Confidence: {e(conf['meaning'])}. Weight stability: the winner holds over {pct(conf.get('weight_stability'), 0)} of back-test weights from 0% to 100%.")
    return f"""
<section id="summary" class="hero">
  <div class="eyebrow">Recommendation · {e(f.get('persona_id'))} · {e(f.get('label') or '')}</div>
  <h1>{e(n['headline'])}</h1>
  <div class="pills">{chip(vtxt, kind)}{chip('Confidence ' + conf['grade'], ckind)}{chip('Decided by: ' + MODE_NAME[dec['mode']])}
  {tol_chip}</div>
  <div class="modes">{modes}</div>
  <div class="cols3">
    <div><h3>Why</h3><ul>{why}</ul></div>
    <div><h3>What the recommended portfolio gives up</h3><ul>{gives}</ul></div>
    <div><h3>What to watch</h3><ul>{watch}</ul></div>
  </div>
  <p class="muted small">{foot}</p>
</section>"""


def _dominance(out):
    """: the dominance test, criterion by criterion, for every proposal against the current portfolio (difference in the direction 'better for the client', with its standard error)"""
    from .dominance import CRITERIA, NAME, _fmt
    d = (out["decision"].get("decisions") or {}).get("dominance")
    if not d or not d.get("per_pi"):
        return ""
    kinds = {"dominates": "good", "dominated": "bad", "equivalent": "neutral", "trade_off": "warn", "unknown": "neutral", "immaterial": "neutral"}   # LOOP D-033: the D-019 class "immaterial" was missing and crashed the HTML for a client whose only proposal is immaterial (aborted the rest of a Param worker queue)
    labels = list(d["per_pi"])
    head = "".join(f'<th>{e(l)}<br>{chip(d["per_pi"][l]["class"].replace("_", " "), kinds.get(d["per_pi"][l]["class"], "neutral"))}</th>' for l in labels)
    body = ""
    for cid, name, grp, _h in CRITERIA:
        cells = ""
        for l in labels:
            r = next((x for x in d["per_pi"][l]["rows"] if x["crit"] == cid), None)
            cells += '<td class="muted">not applicable</td>' if r is None else f'<td>{chip(r["status"], {"better": "good", "worse": "bad", "same": "neutral", "unknown": "neutral"}[r["status"]])} <span class="small">{e(_fmt(r))}</span></td>'
        body += f'<tr><th scope="row">{e(name)}<br><span class="muted small">{e(grp)}</span></th>{cells}</tr>'
    from .dominance import limit_text                                  #: the red flag and what would flip a default keep
    _flag = limit_text(d, "")
    _flips = "".join('<p class="small">%s</p>' % e(x["sentence"]) for x in (d.get("flips") or []))
    flipshtml = ('<p class="small"><b>Red flag:</b> %s</p>' % e(_flag) if _flag else "") + ("<h3>What would flip the default</h3>" + _flips if _flips else "")
    tb = d.get("tie_break")
    tie = "" if not tb else '<p class="small"><b>Tie-break (needs-before-wants ladder, tolerance one paired standard error):</b> ' + e('; '.join(f"{s['rung']}: kept {', '.join(s['kept'])}" for s in tb['steps'])) + '</p>'
    return f'''
<section id="dominance"><h2>The decision: dominance</h2>
<p class="lede">{e(d['rule'])}. Differences are in the direction "better for the client"; a difference counts only beyond {num(d['k'], 0)} standard error{'s' if d['k'] != 1 else ''} of itself ({d.get('paths')} shared simulated paths; {d.get('months')} common back-test months). The verdict at two standard errors: <b>{e(str(d['at_2k']['verdict']).replace('_', ' '))}</b> ({e(d['at_2k']['winner'])}).</p>
<div class="panel"><table><thead><tr><th>Criterion</th>{head}</tr></thead><tbody>{body}</tbody></table></div>{tie}{flipshtml}</section>'''


def _disclosure(out):
    """LOOP R19 (report-only, D-037): what a reader needs next to a verdict so that a switch is never shown as a bare number: the back-test window and why it may be short, the money gain on both
    floor bases, years and basis points a year, the standard errors, the criteria that were better or worse, the share of paths that breach the client's loss limit, the cost to switch.
    Everything is read from the saved comparison; nothing is recomputed or decided here."""
    d = (out["decision"].get("decisions") or {}).get("dominance")
    if not d or not d.get("per_pi"):
        return ""
    cl = out["client"]
    w = d.get("winner")
    pi = d["per_pi"].get(w) if w and w != d.get("reference") else None
    items = [f"<li><b>Back-test window:</b> {e(d.get('months'))} months, the same for every row of max fall, tail loss and growth. The window is the shortest fund history among the current portfolio and all proposals." + ((" The window is shorter than the full data span (119 months, Dec 2016 to Oct 2026): a young fund shortened it." if (d.get("months") or 999) < 119 else "")
                                                                                                       + (" THE 2020 FALL (Feb-Mar 2020) IS NOT IN THIS BACK-TEST: the window starts after it." if (d.get("months") or 999) < 81 else "")) + "</li>"]
    rows = {r["crit"]: r for r in (pi or {}).get("rows", [])} if pi else {}
    wr = rows.get("wealth") or {}
    gain, base = wr.get("d"), wr.get("b")
    yrs = (cl.get("last_age") or 0) - (cl.get("age") or 0)
    w0 = cl.get("investable_wealth") or 0.0
    if gain is not None and base and wr.get("se"):
        share = gain / base
        bp = (10000 * ((1 + share) ** (1 / yrs) - 1)) if yrs and yrs > 0 and share > -1 else None
        items.append(f"<li><b>Money gain (after-tax end wealth, same paths):</b> {usd(gain)} = {pct(share, 2)} of the current portfolio's projected end wealth ({usd(base)}) and {pct(gain / w0, 2) if w0 else 'n/a'} of today's investable wealth; "
                     + (f"about {num(bp, 1)} basis points a year over {num(yrs, 0)} years; " if bp is not None else "") + f"{num(gain / wr['se'], 1)} standard errors. Materiality floor (D-031): 1% of the larger of today's wealth and the projected end wealth = {usd(0.01 * max(w0, base))}.</li>")
    if pi:
        for st, lab in (("better", "Better"), ("worse", "Worse")):
            xs = [f"{x['crit']} ({num(abs(x['d']) / x['se'], 1)} SE)" for x in pi["rows"] if x["status"] == st and x.get("se")]
            items.append(f"<li><b>Criteria {lab.lower()} than the current portfolio (beyond one standard error):</b> {e('; '.join(xs)) if xs else 'none'}.</li>")
        items.append("<li class=\"muted\">tax_costs is shown for information only (D-026): a one-standard-error row is a small trade-off or noise, the rows cannot tell which.</li>")
    lf = d.get("limit_flag") or {}
    bs = lf.get("breach_shares") or {}
    if bs:
        items.append(f"<li><b>Share of simulated paths that breach the client's loss limit ({pct(cl.get('loss_limit'), 0)}):</b> " + e("; ".join(f"{k}: {pct(v, 1)}" for k, v in bs.items())) + ".</li>")
    cand = next((c for c in out["candidates"] if c["label"] == w), None) if w else None
    if cand and (cand.get("day0_cost") or {}).get("amount") is not None:
        items.append(f"<li><b>Cost to switch on day one:</b> {usd(cand['day0_cost']['amount'])}.</li>")
    if d.get("verdict") == "switch" and (cl.get("risk_direction") == "less") and pi and gain is not None and base and gain < 0.01 * max(w0, base):
        items.append("<li><b>Note:</b> this switch is below the money floor (the gain is under 1% of wealth); it rests on the risk route, because the client asked for less risk, and that route has no money floor.</li>")
    items.append("<li class=\"muted\">The 1% floor is a materiality convention, not a statistical bound. A proposal that moves very little money and is credited with a large gain should be read as noise.</li>")
    return f'''
<section id="disclosure"><h2>Read this next to the verdict</h2>
<div class="panel"><ul class="small">{"".join(items)}</ul></div></section>'''


def _cards(out):
    cands, dec = out["candidates"], out["decision"]
    sc = dec["decisions"]["persona" if dec["mode"] in ("goals", "dominance") else dec["mode"]].get("scores") or {}
    win = dec["selected"]["winner"]
    cards = []
    for i, c in enumerate(cands):
        bt, rt, d0 = c["bt"], c["rt"], c.get("day0_cost") or {}
        gate = c.get("gate") or {}
        gk = "good" if gate.get("pass") else "bad"
        gt = "Passes suitability" if gate.get("pass") else "Fails suitability"
        if gate.get("pass") and gate.get("warnings"):
            gk, gt = "warn", "Passes, near a limit"
        notes = "".join(f"<li>{e(x)}</li>" for x in (c.get("notes") or [])[:3])
        cards.append(f"""
<article class="cand{' win' if c['label'] == win else ''}" style="--c:var(--{SERIES[i]})">
  <header><span class="dot"></span><h3>{e(c['label'])}</h3>{'<span class="chip chip-good">Recommended</span>' if c['label'] == win else ''}</header>
  <div class="kind">{e({'current': 'Current investments, kept as they are', 'advisor': "Advisor's proposal", 'optimiser': "Optimiser's proposal"}.get(c['kind'], 'Proposal'))}</div>
  <div class="score"><span class="big">{num(sc.get(c['label']), 1)}</span><span class="muted">/100 · {e(MODE_NAME['persona' if dec['mode'] == 'goals' else dec['mode']])}</span></div>
  <dl>
    <dt>Plan success</dt><dd>{pct(rt.get('success_probability'), 0)}</dd>
    <dt>Median wealth at {e(int(out['settings']['last_age']))}</dt><dd>{usd(rt.get('terminal_wealth_median'))}</dd>
    <dt>After-tax growth (back-test)</dt><dd>{pct(bt.get('after_tax_cagr'))} / yr</dd>
    <dt>Worst fall (back-test)</dt><dd>{pct(bt.get('max_drawdown'))}</dd>
    <dt>Day-0 cost to move</dt><dd>{usd(d0.get('amount'))} <span class="muted">({pct(d0.get('share_of_value'), 2)})</span></dd>
  </dl>
  <div>{chip(gt, gk)}</div>
  {f'<ul class="small muted">{notes}</ul>' if notes else ''}
  {f'<p class="small bad-t">{e(c.get("error"))}</p>' if c.get('error') else ''}
</article>""")
    return f'<section id="candidates"><h2>The candidates</h2><div class="cards">{"".join(cards)}</div></section>'


CLASS_NAMES = {"us_large_cap": "US large cap", "us_total_mid_small": "US total / mid / small", "international_equity": "International equity", "emerging_equity": "Emerging equity",
               "bonds_nominal": "Bonds (nominal)", "bonds_tips": "Bonds (inflation-linked)", "tips": "Bonds (inflation-linked)", "cash_and_t_bills": "Cash and T-bills",
               "bank_deposit_cd": "Bank deposits and CDs", "real_estate": "Real estate", "gold": "Gold", "commodities": "Commodities", "crypto": "Crypto",
               "single_stock": "Single stocks", "annuity": "Annuities", "unknown": "Other", "us_growth_nasdaq": "US growth (Nasdaq)",
               "balanced_target_date": "Balanced / target-date funds", "real_estate_listed": "Listed real estate", "gold_and_commodities": "Gold and commodities",
               "us_dividend_value": "US dividend / value", "us_sector": "US sectors", "corporate_bonds": "Corporate bonds", "municipal_bonds": "Municipal bonds"}


def _cname(k):
    return CLASS_NAMES.get(k, str(k).replace("_", " ").capitalize())


def _holdings(out):
    cands = out["candidates"]
    classes = sorted({k for c in cands for k in (c["bt"].get("allocation_start") or {})}, key=lambda k: -max((c["bt"].get("allocation_start") or {}).get(k, 0) for c in cands))
    head = "".join(f'<th class="num">{sw(i)}{e(c["label"])}</th>' for i, c in enumerate(cands))
    rows = []
    for k in classes:
        cells = []
        for i, c in enumerate(cands):
            v = (c["bt"].get("allocation_start") or {}).get(k)
            bar = f'<span class="sbar"><span style="width:{100 * (v or 0):.0f}%;background:var(--{SERIES[i]})"></span></span>' if v else ""
            cells.append(f'<td class="num">{pct(v, 1) if v else "–"}{bar}</td>')
        rows.append(f"<tr><th scope=\"row\">{e(_cname(k))}</th>{''.join(cells)}</tr>")
    rows.append("<tr><th scope=\"row\">Holdings</th>" + "".join(f'<td class="num">{e(c["bt"].get("holdings_count") or "–")}</td>' for c in cands) + "</tr>")
    mix = f'<div class="tw"><table class="mt"><thead><tr><th>Asset class (weight at the start)</th>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'
    contrib_rows = [(f"{_cname(k)}", (lambda kk: lambda c: (c["bt"].get("contribution_by_asset_class") or {}).get(kk))(k), lambda v: pct(v, 1, True), "hi", None)
                    for k in sorted({k for c in cands for k in (c["bt"].get("contribution_by_asset_class") or {})})]
    tops = []
    for i, c in enumerate(cands):
        trs = "".join(f"<tr><td>{e(h['product'])}</td><td class=\"num\">{pct(h['weight_start'], 1)}</td><td class=\"num\">{pct(h['own_cagr'], 1)}</td><td class=\"num\">{pct(h['contribution'], 1, True)}</td></tr>"
                      for h in (c["bt"].get("top_holdings") or [])[:8])
        tops.append(f'<div class="panel"><h4>{sw(i)}{e(c["label"])}: largest holdings</h4><div class="tw"><table class="dt"><thead><tr><th>Product</th><th class="num">Weight</th>'
                    f'<th class="num">Own growth / yr</th><th class="num">Contribution</th></tr></thead><tbody>{trs}</tbody></table></div></div>')
    return f"""<section id="holdings"><h2>What each portfolio holds</h2>
<p class="lede">Asset mix at the start of the common back-test window (by the back-test's exposure classes), the largest holdings, and how much each asset class added over the window (gain after fees divided by the start value).</p>
{mix}<div class="grid3">{''.join(tops)}</div><h3>Contribution to growth by asset class (back-test, after fees)</h3>{metric_table(cands, contrib_rows)}</section>"""


def _method(out):
    dec, cands, f = out["decision"], out["candidates"], out["client"]
    W = dec["weights"]
    pw, fw = W["persona"], W["fixed"]

    def wbars(w):
        mx = max(w.values())
        return "".join(f'<div class="wb"><span class="wl">{e(p)} · {e(PILLAR_NAMES[p])}</span><span class="wt"><span class="wf {"bt" if p[0] == "B" else "rt"}" style="width:{100 * w[p] / mx:.1f}%"></span></span>'
                       f'<span class="num">{pct(w[p], 1)}</span></div>' for p in PILLARS)
    drivers = "".join(f"<tr><th scope=\"row\">{e(d['driver'])}</th><td>{e(d['value'])}</td><td>{e(d['effect'])}</td>"
                      f"<td class=\"mono small\">{e(', '.join(f'{k} ×{v}' for k, v in d['multipliers'].items()))}</td></tr>" for d in pw["drivers"])
    ladder = ""
    for s in dec["decisions"]["goals"].get("ladder") or []:
        det = ""
        if s.get("detail"):
            det = "<div class=\"small muted\">" + " · ".join(
                f"{e(k)}: {e(_fmt_rung(s['rung'], v.get('value')))}" + (f" (gap {e(_fmt_rung(s['rung'], v.get('gap_to_best')))}, margin {e(_fmt_rung(s['rung'], v.get('margin')))})" if v.get('margin') is not None else "")
                for k, v in s["detail"].items()) + "</div>"
        ladder += (f'<li><b>{e(s["rung"])}</b> <span class="muted">{e(s["why"])}</span><div>Kept: {e(", ".join(s["kept"]) or "none")}'
                   f'{" · Dropped: " + e(", ".join(s["dropped"])) if s.get("dropped") else ""}</div>{det}</li>')
    swp = dec["sweep"]["rows"]
    labels = [c["label"] for c in cands]
    seg = "".join(f'<span class="seg" style="background:var(--{SERIES[labels.index(r["winner"]) if r["winner"] in labels else 0]})" title="back-test weight {pct(r["backtest_weight"], 0)}: {e(r["winner"])} ({e(r["verdict"])})"></span>' for r in swp)
    rng = " · ".join(f"{e(k)} wins from {pct(v['from'], 0)} to {pct(v['to'], 0)} back-test weight" for k, v in dec["sweep"]["ranges"].items())
    contrib = ""
    for m in ("persona", "fixed"):
        cs = dec["decisions"][m].get("contributions")
        if not cs:
            continue
        mx = max(abs(r["points"]) for r in cs) or 1
        rows = "".join(f'<div class="cb"><span class="wl">{e(r["name"])}</span><span class="ct"><span class="cf {"pos" if r["points"] >= 0 else "neg"}" style="width:{50 * abs(r["points"]) / mx:.1f}%;{"left:50%" if r["points"] >= 0 else f"right:50%"}"></span></span><span class="num">{r["points"]:+.1f}</span></div>' for r in cs)
        contrib += f'<div class="panel"><h4>{e(MODE_NAME[m])}: points by pillar, {e(dec["decisions"][m]["winner"])} vs {e(dec["decisions"][m].get("reference"))}</h4>{rows}<p class="small muted">Weighted points = pillar weight × (score of the selected − score of the reference). Positive bars favour the selected portfolio.</p></div>'
    scores = "".join(f"<tr><th scope=\"row\">{sw(i)}{e(c['label'])}</th><td class=\"num\">{num(dec['decisions']['persona']['scores'].get(c['label']), 1)}</td>"
                     f"<td class=\"num\">{num(dec['decisions']['fixed']['scores'].get(c['label']), 1)}</td><td>{chip('passes', 'good') if c['gate']['pass'] else chip('fails', 'bad')}</td></tr>" for i, c in enumerate(cands))
    return f"""
<section id="method"><h2>How the decision was made</h2>
<p class="lede">Five steps, every run: <b>suitability gates</b> (pass or fail, from the client's own answers) → <b>six pillars</b> scored 0–100 on scales anchored to the client's numbers → <b>combine</b> by the chosen mode → <b>incumbency hurdle</b> (a proposal must beat the current portfolio by {num(HURDLE_POINTS, 0)} points, or the current portfolio must fail a gate) → <b>robustness</b> (all three modes, a weight sweep, a confidence grade).</p>
<div class="grid2">
  <div class="panel"><h4>Persona weights for this client</h4>{wbars(pw['weights'])}<p class="small muted">Back-test block {pct(pw['blocks']['backtest'], 0)} · projection block {pct(pw['blocks']['retirement'], 0)}. The split is not chosen; it follows from the client's facts below.</p></div>
  <div class="panel"><h4>Fixed policy weights</h4>{wbars(fw['weights'])}<p class="small muted">{e(fw['rule'])}.</p></div>
</div>
<div class="panel"><h4>Why these persona weights: the drivers read from the client record</h4><div class="tw"><table class="dt"><thead><tr><th>Driver</th><th>Client value</th><th>Effect</th><th>Multipliers</th></tr></thead><tbody>{drivers}</tbody></table></div>
<p class="small muted">Base importance before drivers: {e(', '.join(f'{k} {v}' for k, v in pw['base_importance'].items()))}. Multipliers are applied, then normalised to 100%.</p></div>
<div class="grid2">
  <div class="panel"><h4>Total scores by weighted mode</h4><div class="tw"><table class="dt"><thead><tr><th>Candidate</th><th class="num">Persona</th><th class="num">Fixed</th><th>Gates</th></tr></thead><tbody>{scores}</tbody></table></div></div>
  <div class="panel"><h4>Goals-priority ladder (no weights)</h4><ol class="ladder">{ladder}</ol></div>
</div>
<div class="panel"><h4>Weight sweep: who wins as the back-test share moves from 0% to 100%</h4><div class="sweep">{seg}</div><div class="sweep-ax"><span>0% back-test<br>(projection only)</span><span>50%</span><span>100% back-test</span></div><p class="small">{rng}.</p></div>
<div class="grid2">{contrib}</div>
</section>"""


def _fmt_rung(rung, v):
    if v is None:
        return "–"
    if "wealth" in rung.lower():
        return usd(v)
    return pct(v, 1)


def _scorecard(out):
    cands = out["candidates"]
    head = "".join(f'<th class="num">{sw(i)}{e(c["label"])}</th>' for i, c in enumerate(cands))
    rows = []
    for p in PILLARS:
        cells = []
        for i, c in enumerate(cands):
            v = c["pillars"].get(p)
            bar = f'<span class="sbar"><span style="width:{v or 0:.0f}%;background:var(--{SERIES[i]})"></span></span>' if v is not None else ""
            cells.append(f'<td class="num">{num(v, 0)}{bar}</td>')
        rows.append(f'<tr class="pil"><th scope="row">{e(p)} · {e(PILLAR_NAMES[p])}</th>{"".join(cells)}</tr>')
        for k, (pp, w, txt) in SCALE_TEXT.items():
            if pp != p:
                continue
            mc = []
            for c in cands:
                d = (c.get("metric_values") or {}).get(k)
                mc.append(f'<td class="num small">{_raw(k, d.get("raw")) if d else "–"} <span class="muted">→ {num(100 * d["value"], 0) if d and d["value"] is not None else "–"}</span></td>')
            rows.append(f'<tr class="met"><th scope="row"><span class="mname">{e(k.replace("_", " "))}</span> <span class="muted small">weight {pct(w, 0)} · {e(txt)}</span></th>{"".join(mc)}</tr>')
    return f"""<section id="scorecard"><h2>Scorecard: six pillars, every metric behind them</h2>
<p class="lede">Each metric is shown as its raw value → its 0–100 score. Scales are anchored to the client's own numbers where the client gave one (loss limit, horizon, legacy goal); where there is no natural anchor (wealth, lifetime tax) the best candidate is 100. A metric that cannot be computed is left out of its pillar and the others re-weighted.</p>
<div class="tw"><table class="mt sc"><thead><tr><th>Pillar / metric</th>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table></div></section>"""


def _raw(k, v):
    if v is None:
        return "–"
    if k in ("terminal_wealth_median", "terminal_wealth_p10", "lifetime_tax_and_costs_median"):
        return usd(v)
    if k in ("sharpe", "sortino"):
        return num(v)
    if k == "months_to_recover":
        return f"{v:.0f} mo"
    if k == "break_even":
        return f"{v:.1f} yr"
    if k == "depletion_age_p10":
        return f"age {v:.0f}"
    return pct(v, 1)


def _gates(out):
    rows = []
    for i, c in enumerate(out["candidates"]):
        for name, gt in c["gate"]["gates"].items():
            k = "good" if gt["pass"] and not gt.get("warn") else "warn" if gt["pass"] else "bad"
            rows.append(f"<tr><th scope=\"row\">{sw(i)}{e(c['label'])}</th><td>{e(name.replace('_', ' '))}</td><td>{chip('pass' if gt['pass'] else 'fail', k)}{' ' + chip('near limit', 'warn') if gt.get('warn') else ''}</td><td>{e(gt['text'])}</td></tr>")
    return f"""<section id="gates"><h2>Suitability gates</h2><p class="lede">Pass or fail, from the client's own answers. A portfolio that fails is never recommended, whatever its score; the current portfolio is tested too.</p>
<div class="tw"><table class="dt"><thead><tr><th>Candidate</th><th>Gate</th><th>Result</th><th>Test</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div></section>"""


def _projection(out):
    cands, sc, f = out["candidates"], out["scenario"], out["client"]
    la = out["settings"]["last_age"]
    rows = [("Plan success (all spending funded to the last age)", R("success_probability"), lambda v: pct(v, 0), "hi", None),
            ("Money lasts to the last age", R("money_lasts_probability"), lambda v: pct(v, 0), "hi", None),
            ("Spending left unfunded (average share)", R("unfunded_share_mean"), lambda v: pct(v, 2), "lo", None),
            ("Shortfall, average (2026 $)", R("shortfall_mean"), usd, "lo", None),
            ("Years with a shortfall (average)", R("shortfall_years_mean"), lambda v: num(v, 1), "lo", None),
            ("Money runs out, bad case (10th pct age)", R("depletion_age_p10"), lambda v: "beyond last age" if v is not None and v > la else num(v, 0), "hi", None),
            ("Money runs out, median age", R("depletion_age_median"), lambda v: "beyond last age" if v is not None and v > la else num(v, 0), "hi", None),
            (f"Wealth at age {la}: 10th percentile", R("terminal_wealth_p10"), usd, "hi", "real, 2026 dollars"),
            (f"Wealth at age {la}: 25th percentile", R("terminal_wealth_p25"), usd, "hi", None),
            (f"Wealth at age {la}: median", R("terminal_wealth_median"), usd, "hi", None),
            (f"Wealth at age {la}: 75th percentile", R("terminal_wealth_p75"), usd, "hi", None),
            (f"Wealth at age {la}: 90th percentile", R("terminal_wealth_p90"), usd, "hi", None),
            ("Wealth when withdrawals start (median)", R("wealth_at_withdrawal_start_median"), usd, "hi", None),
            ("Legacy goal met (probability)", R("legacy_probability"), lambda v: pct(v, 0), "hi", f"goal {usd(f.get('legacy_goal'))}" if f.get("legacy_goal") else "no goal stated"),
            ("Average yearly spendable income in retirement (median)", R("avg_spendable_median"), usd, "hi", "after tax"),
            ("Lifetime tax (median)", R("lifetime_tax_median"), usd, "lo", None),
            ("Lifetime costs (median)", R("lifetime_costs_median"), usd, "lo", "fees, trading and rebalancing"),
            ("First-year tax (median)", R("first_year_tax_median"), usd, "lo", None),
            ("Paths where the proposal ends richer than the CI", lambda c: (c.get("paired_vs_ci") or {}).get("terminal_wealth_win_share"), lambda v: pct(v, 0), "hi", "same simulated paths"),
            ("Median end-wealth difference vs CI (paired)", lambda c: (c.get("paired_vs_ci") or {}).get("terminal_wealth_difference_median"), usd, "hi", None),
            ("Success difference vs CI (paired paths)", lambda c: (c.get("paired_vs_ci") or {}).get("success_difference"), lambda v: pct(v, 1, True), "hi", None),
            ("  its paired standard error", lambda c: (c.get("paired_vs_ci") or {}).get("success_difference_se"), lambda v: pct(v, 1), None, None),
            ("Paths with lower lifetime tax than the CI", lambda c: (c.get("paired_vs_ci") or {}).get("lifetime_tax_lower_share"), lambda v: pct(v, 0), "hi", None),
            ("Lifetime federal tax (median)", R("lifetime_tax_federal_median"), usd, "lo", None),
            ("Lifetime state tax (median)", R("lifetime_tax_state_median"), usd, "lo", None),
            ("Lifetime withdrawals from the portfolio (median, gross)", R("lifetime_withdrawn_median"), usd, None, None),
            ("Income need covered in the first withdrawal year", R("need_covered_share"), lambda v: pct(v, 0), "hi", "portfolio + guaranteed income vs the stated need")]
    for a in ("75", "85", "90"):
        rows.append((f"Money left at age {a}", (lambda aa: lambda c: (c["rt"].get("money_left_at") or {}).get(aa))(a), lambda v: pct(v, 0), "hi", None))
    pools = sorted({k for c in cands for k in (c["rt"].get("withdrawals_by_pool_median") or {})})
    for k in pools:
        rows.append((f"Withdrawn from {k.replace('_', ' ')} (median, lifetime)", (lambda kk: lambda c: (c["rt"].get("withdrawals_by_pool_median") or {}).get(kk))(k), usd, None, None))
    tbl = metric_table(cands, rows)
    notes = "".join(f"<li>{e(x)}</li>" for x in (sc.get("notes") or [])[:6])
    ages = sorted({r["age"] for c in cands for r in (c["rt"].get("cashflow_by_age") or [])})
    show = [a for a in ages if a == ages[0] or a % 5 == 0 or a == ages[-1]] if ages else []
    hdr = "".join(f'<th class="num" colspan="4">{sw(i)}{e(c["label"])}</th>' for i, c in enumerate(cands))
    sub = "".join('<th class="num">Median wealth</th><th class="num">Bad-case wealth</th><th class="num">Spendable</th><th class="num">Tax</th>' for _ in cands)
    body = []
    for a in show:
        tds = []
        for c in cands:
            r = next((x for x in (c["rt"].get("cashflow_by_age") or []) if x["age"] == a), None)
            tds.append("".join(f'<td class="num">{usd(r.get(k)) if r else "–"}</td>' for k in ("wealth_end", "wealth_p10", "net_spendable_after_tax", "tax_total")))
        body.append(f'<tr><th scope="row">{a}</th>{"".join(tds)}</tr>')
    cash = (f'<h3>Cash flow by age (medians across paths, 2026 dollars; bad case = 10th percentile)</h3><div class="tw"><table class="mt cft"><thead><tr><th rowspan="2">Age</th>{hdr}</tr>'
            f'<tr>{sub}</tr></thead><tbody>{"".join(body)}</tbody></table></div>') if body else ""
    return f"""<section id="projection"><h2>Retirement projection</h2>
<p class="lede">{sc['paths']} simulated market paths from the path generator V2 (seed {sc['seed']}), to age {la}, run through the retirement engine with the real tax engine every year. Every candidate sees the <b>same paths</b>, so differences are paired path by path. Amounts in 2026 dollars.</p>
<div class="grid2"><div class="panel"><h4>Share of paths with money left, by age</h4><div class="chart" id="ch-alive"></div></div>
<div class="panel"><h4>Wealth by age: median line, 10th–90th percentile band</h4><div class="chart" id="ch-fan"></div></div></div>
<div class="panel"><h4>Median spendable income after tax, by age (retirement years)</h4><div class="chart" id="ch-spend"></div></div>
{tbl}{cash}
<details><summary>Price-model notes</summary><ul class="small">{notes}</ul></details></section>"""


def _backtest(out):
    cands, w = out["candidates"], out.get("backtest_window") or {}
    rows = [("After-tax growth a year (CAGR)", B("after_tax_cagr"), pct, "hi", "nominal"),
            ("After-tax growth a year, real", B("after_tax_cagr_real"), pct, "hi", "after inflation"),
            ("Growth a year before fees and tax", B("cagr_gross"), pct, "hi", None),
            ("Growth a year after fees", B("cagr_net_fees"), pct, "hi", None),
            ("End value after tax", B("end_value_after_tax"), usd, "hi", "liquidated, after tax"),
            ("End value after fees (pre-tax)", B("end_value_pre_tax"), usd, "hi", None),
            ("Volatility (annualised)", B("volatility"), pct, "lo", None),
            ("Downside deviation", B("downside_deviation"), pct, "lo", None),
            ("Worst fall (max drawdown)", B("max_drawdown"), pct, "hi", None),
            ("Months to recover from it", B("months_to_recover"), lambda v: "not yet" if v is None else f"{v:.0f}", "lo", None),
            ("Ulcer index", B("ulcer_index"), lambda v: num(v, 3), "lo", None),
            ("VaR 95% (monthly)", B("var_95_monthly"), pct, "lo", None),
            ("CVaR 95% (monthly)", B("cvar_95_monthly"), pct, "lo", "average of the worst 5% of months"),
            ("Worst 12 months", B("worst_12m"), pct, "hi", None),
            ("Best 12 months", B("best_12m"), pct, "hi", None),
            ("Months with a gain", B("positive_month_share"), lambda v: pct(v, 0), "hi", None),
            ("Sharpe ratio", B("sharpe"), num, "hi", None),
            ("Sortino ratio", B("sortino"), num, "hi", None),
            ("Calmar ratio", B("calmar"), num, "hi", None),
            ("M² (return at equal risk)", B("m2"), pct, "hi", None),
            ("Equal-risk stock share (VTI/BND)", B("equal_risk_stock_share"), lambda v: pct(v, 0), None, None),
            ("Beta vs 60/40", B("beta_60_40"), num, None, None),
            ("Alpha vs 60/40 (a year)", B("alpha_60_40"), pct, "hi", None),
            ("Information ratio vs 60/40", B("info_ratio_60_40"), num, "hi", None),
            ("Up capture vs 60/40", B("up_capture_60_40"), num, "hi", None),
            ("Down capture vs 60/40", B("down_capture_60_40"), num, "lo", None),
            ("Beta vs S&P 500", B("beta_sp500"), num, None, None),
            ("Fee and trade-cost drag (a year)", B("fee_and_cost_drag"), pct, "lo", None),
            ("Tax drag (a year)", B("tax_drag"), lambda v: pct(v, 2), "lo", None),
            ("Advisory fees paid", B("fees_paid"), usd, "lo", None),
            ("Trade costs paid", B("trade_costs"), usd, "lo", None),
            ("Yearly tax paid (federal + state + NIIT)", B("tax_paid_yearly"), usd, "lo", None),
            ("Deferred tax owed at the end", B("deferred_tax_liability_at_end"), usd, "lo", "tax-deferred accounts"),
            ("Turnover a year", B("turnover_per_year"), pct, "lo", None),
            ("Holdings", B("holdings"), lambda v: num(v, 0), None, None),
            ("Concentration (HHI)", B("hhi"), lambda v: num(v, 3), "lo", None),
            ("Locked by exit charges", B("locked_share"), lambda v: pct(v, 0), "lo", None),
            ("Worst rolling-window after-tax CAGR", B("worst_rolling_cagr_after_tax"), pct, "hi", "longest rolling length")]
    vs = [("After-tax end value vs CI", VS("after_tax_end_difference"), usd, "hi", None),
          ("Rolling windows ahead of CI after tax", VS("win_share_after_tax"), lambda v: pct(v, 0), "hi", "longest length"),
          ("Historical break-even of the Day-0 cost", VS("break_even_months"), lambda v: "never in the window" if v is None else f"{v:.0f} months", "lo", None),
          ("Forward break-even (formula)", VS("break_even_forward_years"), lambda v: "–" if v is None else f"{v:.1f} years", "lo", None),
          ("Risk level vs CI (resampling test)", VS("risk_level"), lambda v: e(v or "–"), None, None),
          ("Volatility ratio vs CI", VS("volatility_ratio"), num, None, None),
          ("Dominance", VS("dominance"), lambda v: e(v or "–"), None, None),
          ("M² difference vs CI", VS("m2_difference"), pct, "hi", None)]
    stress_names = sorted({k for c in cands for k in (c["bt"].get("stress") or {})})
    srows = [(f"{k.replace('_', ' ')}: return", (lambda kk: lambda c: g(c["bt"].get("stress"), kk, "return"))(k), pct, "hi", None) for k in stress_names] + \
            [(f"{k.replace('_', ' ')}: worst fall", (lambda kk: lambda c: g(c["bt"].get("stress"), kk, "max_drawdown"))(k), pct, "hi", None) for k in stress_names]
    lengths = sorted({k for c in cands for k in (c["bt"].get("rolling") or {})}, key=lambda s: int(s[:-1]))
    rrows = []
    for L in lengths:
        for q in ("worst", "p10", "median", "p90", "best"):
            rrows.append((f"{L} after-tax CAGR, {q}", (lambda LL, qq: lambda c: g(c["bt"].get("rolling"), LL, "cagr_after_tax", qq))(L, q), pct, "hi", None))
        rrows.append((f"{L} windows losing money", (lambda LL: lambda c: g(c["bt"].get("rolling"), LL, "share_losing_money"))(L), lambda v: pct(v, 0), "lo", None))
    years = sorted({y["year"] for c in cands for y in (c["bt"].get("calendar_years") or [])})
    yrows = [(f"{y}", (lambda yy: lambda c: next((r["return_net_tax"] for r in c["bt"].get("calendar_years") or [] if r["year"] == yy), None))(y), pct, "hi", None) for y in years]
    yrows.append(("60/40 benchmark, last year", lambda c: (c["bt"].get("calendar_years") or [{}])[-1].get("benchmark_60_40"), pct, None, None))
    return f"""<section id="backtest"><h2>Back-test</h2>
<p class="lede">Every candidate on the same {w.get('months', '–')} months ({e(w.get('start'))} to {e(w.get('end'))}), annual rebalancing, real tax each year, the same advisory fee on accounts that state none ({pct(out['backtest_settings']['fee_for_unstated'], 2)}). Risk figures are after fees; returns at three levels.</p>
<div class="grid2"><div class="panel"><h4>Growth of $1, after tax (60/40 benchmark dashed)</h4><div class="chart" id="ch-growth"></div></div>
<div class="panel"><h4>Drawdown from the previous peak</h4><div class="chart" id="ch-under"></div></div></div>
<div class="grid2"><div class="panel"><h4>Rolling 12-month return</h4><div class="chart" id="ch-roll"></div></div>
<div class="panel"><h4>Contribution to growth by asset class</h4><p class="small muted">See the holdings section for the table; the back-test's attribution is after fees, before tax.</p>{_contrib_bars(out)}</div></div>
<h3>Full-period metrics</h3>{metric_table(cands, rows)}
<h3>Against the current portfolio</h3>{metric_table(cands, vs)}
<div class="grid2"><div><h3>Stress periods</h3>{metric_table(cands, srows)}</div><div><h3>Calendar years, after tax</h3>{metric_table(cands, yrows)}</div></div>
<h3>Rolling windows</h3>{metric_table(cands, rrows)}
<h3>Rebalancing (annual) against letting the mix drift</h3>{metric_table(cands, [
        ("Growth a year after fees, rebalanced", lambda c: (c["bt"].get("rebalancing_vs_drift") or {}).get("rebalanced_cagr"), pct, "hi", None),
        ("Growth a year after fees, drift", lambda c: (c["bt"].get("rebalancing_vs_drift") or {}).get("drift_cagr"), pct, "hi", None),
        ("Worst fall, rebalanced", lambda c: (c["bt"].get("rebalancing_vs_drift") or {}).get("rebalanced_mdd"), pct, "hi", None),
        ("Worst fall, drift", lambda c: (c["bt"].get("rebalancing_vs_drift") or {}).get("drift_mdd"), pct, "hi", None)])}
{_diffs(out)}</section>"""


def _contrib_bars(out):
    rows = []
    for i, c in enumerate(out["candidates"]):
        cb = c["bt"].get("contribution_by_asset_class") or {}
        if not cb:
            continue
        tot = sum(cb.values())
        rows.append(f'<div class="cb"><span class="wl">{sw(i)}{e(c["label"])}</span><span class="wt"><span class="wf" style="width:{min(100, max(0, 100 * tot / max(1e-9, max(sum((k["bt"].get("contribution_by_asset_class") or {}).values()) for k in out["candidates"])))):.1f}%;background:var(--{SERIES[i]})"></span></span><span class="num">{pct(tot, 1, True)}</span></div>')
    return "".join(rows) + '<p class="small muted">Total gain after fees over the window, as a share of the start value.</p>'


WATERFALL_NAMES = {"gross_advantage_same_start": "Market advantage (same start value)", "transition_cost_compounded": "Day-0 cost, compounded",
                   "fee_and_trade_cost_difference": "Fee and trade-cost difference", "tax_difference": "Tax difference", "net_after_tax_advantage": "Net after-tax advantage"}


def _diffs(out):
    cands = out["candidates"]
    panels = []
    for i, c in enumerate(cands[1:], start=1):
        vs = c["bt"].get("vs_ci") or {}
        wf = vs.get("waterfall") or []
        if not wf:
            continue
        mx = max(abs(r.get("amount") or 0) for r in wf) or 1
        wrows = "".join(f'<div class="cb"><span class="wl">{e(WATERFALL_NAMES.get(r["step"], r["step"]))}</span><span class="ct"><span class="cf {"pos" if (r.get("amount") or 0) >= 0 else "neg"}" '
                        f'style="width:{50 * abs(r.get("amount") or 0) / mx:.1f}%;{"left:50%" if (r.get("amount") or 0) >= 0 else "right:50%"}"></span></span><span class="num">{usd(r.get("amount"))}</span></div>' for r in wf)
        srows = "".join(f'<tr><td>{e(r.get("product"))}</td><td>{e(r.get("action"))}</td><td class="num">{pct(r.get("weight_CI"), 1)}</td><td class="num">{pct(r.get("weight_PI"), 1)}</td>'
                        f'<td class="num">{pct(r.get("product_cagr"), 1)}</td><td class="num">{usd(r.get("effect"))}</td></tr>' for r in vs.get("holding_swap_rows") or [])
        flips = vs.get("bands_sign_changes") or []
        panels.append(f"""<div class="panel"><h4>{sw(i)}{e(c['label'])} against the current portfolio: where the after-tax gap comes from</h4>{wrows}
<p class="small muted">{e(vs.get('holding_swaps') or '')}</p>
<div class="tw"><table class="dt"><thead><tr><th>Product</th><th>Change</th><th class="num">CI weight</th><th class="num">PI weight</th><th class="num">Own growth / yr</th><th class="num">Effect</th></tr></thead><tbody>{srows}</tbody></table></div>
<p class="small">{'Assumption bands that could flip the sign of the gap: ' + e(', '.join(flips)) if flips else 'No assumption band (dividend type, trade costs, cost basis) flips the sign of the gap.'}</p></div>""")
    return ('<h3>Where the differences come from</h3><div class="grid2">' + "".join(panels) + "</div>") if panels else ""


def _costs(out):
    cands = out["candidates"]
    cats = sorted({k for c in cands for k in ((c.get("day0_cost") or {}).get("by_category") or {})})
    rows = [("Day-0 cost to move, total", lambda c: (c.get("day0_cost") or {}).get("amount"), lambda v: usd(v, 2), "lo", None),
            ("as a share of the portfolio", lambda c: (c.get("day0_cost") or {}).get("share_of_value"), lambda v: pct(v, 3), "lo", None)]
    rows += [(f"  {k.replace('_', ' ')}", (lambda kk: lambda c: ((c.get("day0_cost") or {}).get("by_category") or {}).get(kk))(k), lambda v: usd(v, 2), "lo", None) for k in cats]
    rows += [("Tax on the move (Day 0)", lambda c: c["tax"].get("day0_tax"), lambda v: usd(v, 2), "lo", None),
             ("Yearly tax in the back-test", lambda c: c["tax"].get("backtest_yearly_tax_paid"), usd, "lo", None),
             ("Tax drag in the back-test (a year)", lambda c: c["tax"].get("backtest_tax_drag"), lambda v: pct(v, 2), "lo", None),
             ("First projected year's tax (median)", lambda c: c["tax"].get("projection_first_year_tax_median"), usd, "lo", None),
             ("Lifetime tax in the projection (median)", lambda c: c["tax"].get("projection_lifetime_tax_median"), usd, "lo", None)]
    src = "".join(f"<li>{sw(i)}{e(c['label'])}: {e((c.get('day0_cost') or {}).get('source'))}</li>" for i, c in enumerate(cands))
    return f"""<section id="costs"><h2>Transition cost and tax</h2><p class="lede">The Day-0 cost (tax, spreads, trade charges, surrender charges) is already deducted from every back-test and projection figure of a proposal: it is shown here, not scored twice.</p>
{metric_table(cands, rows)}<ul class="small muted">{src}</ul></section>"""


def _client(out):
    f = out["client"]
    items = [("Age", f"{f['age']:.0f}" + (f" (spouse {f['spouse_age']:.0f})" if f.get("spouse_age") else "")), ("Filing status · state", f"{f.get('filing_status')} · {f.get('state')}"),
             ("Withdrawals start at", f"{f['withdrawal_start_age']:.0f} ({f['years_to_withdrawals']:.0f} years from now)"), ("Investable wealth", usd(f["investable_wealth"])),
             ("Income need", f"{usd(f['income_need'])} a year ({f.get('income_need_basis')})"), ("Guaranteed income at the start", usd(f["guaranteed_income_at_start"])),
             ("Funding pressure", pct(f.get("funding_pressure"), 2) + " of wealth a year from the portfolio"), ("Loss tolerance", pct(f["loss_limit"], 0) + " max fall"),
             ("Risk vs today", f.get("risk_direction")), ("Legacy", f"{f['legacy_importance']}" + (f", goal {usd(f['legacy_goal'])}" if f.get("legacy_goal") else "")),
             ("Objectives", ", ".join(f.get("objectives") or []) or "not stated"), ("Experience", f.get("experience")), ("Essential spending share", f.get("essential_spending_share")),
             ("Guaranteed-income preference", f.get("guaranteed_income_preference")), ("Max lock-up", f.get("max_lockup_years") if f.get("max_lockup_years") is not None else "no limit stated"),
             ("Taxable share of the CI", pct(f.get("taxable_share"), 0)), ("Cash needs within 5 years", usd(f.get("near_term_needs")))]
    dl = "".join(f"<div><dt>{e(k)}</dt><dd>{e(v)}</dd></div>" for k, v in items)
    notes = "".join(f"<li>{e(x)}</li>" for x in f.get("notes") or [])
    return f'<section id="client"><h2>Client facts used</h2><dl class="facts">{dl}</dl>{f"<ul class=small>{notes}</ul>" if notes else ""}</section>'


def _notes(out):
    blocks = []
    for i, c in enumerate(out["candidates"]):
        fl = list(dict.fromkeys((c["bt"].get("flags") or []) + (c["rt"].get("flags") or [])))
        if fl:
            blocks.append(f"<details><summary>{sw(i)}{e(c['label'])}: {len(fl)} engine flags</summary><ul class=\"small\">{''.join(f'<li>{e(x)}</li>' for x in fl)}</ul></details>")
    s = out["seconds"]
    return f"""<section id="notes"><h2>Assumptions, flags and disclosures</h2>
<ul class="small"><li>Back-test: one decade of real prices (mostly a rising market), only funds alive today (survivorship), 2026 tax law applied to every year. Past results are evidence, not a guarantee of future results.</li>
<li>Projection: {out['scenario']['paths']} paths of a calibrated monthly price model; figures are a spread across those paths, not a forecast. Tax from the team's annual tax engine (latest branch), provisional by its own definition.</li>
<li>Every scale anchor, the hurdle ({num(HURDLE_POINTS, 0)} points) and the fixed weights are stated conventions, listed in DECISIONS.md and changeable.</li>
<li>Tax engines: back-test {e(_taxsrc(out))}; projection: the annual tax engine v2 copy in retirement_engine/tax_engine (the same copy), with the indexed rule lookup (RE-156).</li>
<li>An advisor PI built by the illustrative model (when no advisor proposal was supplied) is a stand-in, labelled as such; it is not advice.</li></ul>
{''.join(blocks)}
<p class="small muted">{e(out['engine_version'])} · run {e(out['run_at'])} · back-test {s['backtest']}s, projection {s['projection']}s, total {s['total']}s · scenario key {e(out['scenario'].get('key'))}</p></section>"""


def _taxsrc(out):
    parts = []
    for c in out["candidates"]:
        t = c["bt"].get("tax_source") or {}
        if t.get("provider"):
            fb = t.get("state_fallback") or {}
            parts.append(f"{c['label']}: {t.get('by_v2') or 0} calculations by tax engine v2 (commit {t.get('commit')}), {t.get('by_fallback') or 0} by the fallback model"
                         + (f", state tax by the fallback model for {', '.join(fb)}" if fb else ""))
    return "; ".join(parts) or "not reported"


# ------------------------------------------------------------------------------------------- chart data
def _chart_data(out):
    cands = out["candidates"]
    d = {"series": [], "months": None}
    for i, c in enumerate(cands):
        bt, rt = c["bt"], c["rt"]
        ch = bt.get("charts") or {}
        if ch.get("months") and d["months"] is None:
            d["months"] = ch["months"]
            d["bench"] = (ch.get("growth_of_1") or {}).get("60_40_VTI_BND")
        s = {"name": c["label"], "color": SERIES[i], "growth": (ch.get("growth_of_1") or {}).get("after_tax"), "under": ch.get("underwater"), "roll": ch.get("rolling_12m_return")}
        if rt.get("status") == "ok":
            s["fan"] = rt["fan"]
        d["series"].append(s)
    return d


CSS = """
/* Layout: one reading column (max 1180px) with a sticky section bar; recommendation first, evidence after. */
:root{--bg:#f5f6f8;--surface:#ffffff;--ink:#141820;--ink2:#465061;--muted:#76808f;--rule:#dde2ea;--accent:#1d4e89;--accent-soft:#e6eef8;
--ci:#6b7280;--s1:#2a78d6;--s2:#eb6834;--s3:#1baf7a;--s4:#6250d6;--good:#1a7f37;--good-bg:#e7f4ea;--warn:#9a6700;--warn-bg:#fbf1d9;--bad:#b42318;--bad-bg:#fbe9e7;
--display:"Instrument Sans","Segoe UI",system-ui,sans-serif;--body:"Inter","Segoe UI",system-ui,sans-serif;--mono:"IBM Plex Mono",ui-monospace,Consolas,monospace}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#0e1116;--surface:#161a21;--ink:#e8ebf0;--ink2:#b3bac6;--muted:#858e9d;--rule:#2a303a;--accent:#86b4ec;--accent-soft:#1b2a3d;
--ci:#9aa1ad;--s1:#3987e5;--s2:#d95926;--s3:#199e70;--s4:#9085e9;--good:#4ac26b;--good-bg:#12291a;--warn:#d9a53a;--warn-bg:#2d2412;--bad:#f0706a;--bad-bg:#331716;color-scheme:dark}}
:root[data-theme="dark"]{--bg:#0e1116;--surface:#161a21;--ink:#e8ebf0;--ink2:#b3bac6;--muted:#858e9d;--rule:#2a303a;--accent:#86b4ec;--accent-soft:#1b2a3d;
--ci:#9aa1ad;--s1:#3987e5;--s2:#d95926;--s3:#199e70;--s4:#9085e9;--good:#4ac26b;--good-bg:#12291a;--warn:#d9a53a;--warn-bg:#2d2412;--bad:#f0706a;--bad-bg:#331716;color-scheme:dark}
*{box-sizing:border-box}
body{background:var(--bg);color:var(--ink);font:14px/1.55 var(--body);margin:0}
.wrap{max-width:1180px;margin:0 auto;padding-left:max(16px,env(safe-area-inset-left,0px));padding-right:max(16px,env(safe-area-inset-right,0px));padding-block:0 48px}
body::before{content:"";position:fixed;inset:0 0 auto;height:env(safe-area-inset-top,0px);z-index:10;background:var(--surface)}
nav.bar{position:sticky;top:env(safe-area-inset-top,0px);z-index:5;background:var(--surface);border-bottom:1px solid var(--rule)}
nav.bar .in{max-width:1180px;margin:0 auto;display:flex;gap:4px 18px;flex-wrap:wrap;align-items:center;padding-block:10px;padding-left:max(16px,env(safe-area-inset-left,0px));padding-right:max(16px,env(safe-area-inset-right,0px))}
nav.bar b{font-family:var(--display);font-size:15px;margin-right:auto;letter-spacing:.01em}
nav.bar a{color:var(--ink2);text-decoration:none;font-size:13px}nav.bar a:hover,nav.bar a:focus-visible{color:var(--accent);text-decoration:underline}
h1,h2,h3,h4{font-family:var(--display);text-wrap:balance;margin:0}
h1{font-size:clamp(24px,3.4vw,34px);line-height:1.15;font-weight:600}
h2{font-size:22px;font-weight:600;margin-bottom:8px}h3{font-size:16px;font-weight:600;margin:18px 0 8px}h4{font-size:14px;font-weight:600;margin-bottom:10px}
section{padding-top:36px}
.hero{padding-top:28px}
.eyebrow,.lbl,caption{font-size:11px;text-transform:uppercase;letter-spacing:.08em;color:var(--muted)}
.lede{color:var(--ink2);max-width:80ch;margin:4px 0 14px}
.muted{color:var(--muted)}.small{font-size:12.5px}.mono{font-family:var(--mono)}.bad-t{color:var(--bad)}
.pills{display:flex;flex-wrap:wrap;gap:8px;margin:14px 0}
.chip{display:inline-block;font-size:12px;font-weight:500;padding:2px 10px;border-radius:999px;border:1px solid var(--rule);color:var(--ink2);background:var(--surface);white-space:nowrap}
.chip-good{color:var(--good);background:var(--good-bg);border-color:transparent}.chip-warn{color:var(--warn);background:var(--warn-bg);border-color:transparent}
.chip-bad{color:var(--bad);background:var(--bad-bg);border-color:transparent}
.modes{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:10px;margin:6px 0 18px}
.mode{border:1px solid var(--rule);border-radius:8px;padding:10px 12px;display:flex;flex-direction:column;gap:2px;background:var(--surface)}
.mode.sel{border-color:var(--accent);box-shadow:inset 0 0 0 1px var(--accent)}
.cols3{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:20px}
.cols3 ul{padding-left:18px;margin:6px 0}.cols3 li{margin-bottom:6px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:14px}
.cand{background:var(--surface);border:1px solid var(--rule);border-radius:10px;padding:16px;display:flex;flex-direction:column;gap:8px;min-width:0}
.cand.win{border-color:var(--c);box-shadow:inset 0 3px 0 var(--c)}
.cand header{display:flex;align-items:center;gap:8px}.cand header h3{margin:0;flex:1}
.dot{width:10px;height:10px;border-radius:50%;background:var(--c);flex:none}
.kind{font-size:12.5px;color:var(--muted)}
.score .big{font-family:var(--display);font-size:30px;font-weight:600;font-variant-numeric:tabular-nums}
.cand dl{display:grid;grid-template-columns:1fr auto;gap:4px 12px;margin:0}.cand dt{color:var(--ink2)}.cand dd{margin:0;text-align:right;font-variant-numeric:tabular-nums}
.grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(380px,1fr));gap:14px;margin-bottom:14px}
.grid2>*{min-width:0}
.grid3{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:14px;margin-bottom:14px}.grid3>*{min-width:0}.grid3 .panel{margin-bottom:0}
table.cft td,table.cft th{padding:5px 8px;font-size:12.5px}
.grid3 table.dt th,.grid3 table.dt td{padding:6px 6px;font-size:12.5px}
.panel{background:var(--surface);border:1px solid var(--rule);border-radius:10px;padding:16px;min-width:0;margin-bottom:14px}
.grid2 .panel{margin-bottom:0}
.wb,.cb{display:grid;grid-template-columns:minmax(120px,1.4fr) 2fr 56px;gap:10px;align-items:center;margin:5px 0;font-size:12.5px}
.wt,.ct{height:10px;background:var(--bg);border-radius:4px;position:relative;overflow:hidden}
.wf{position:absolute;inset:0 auto 0 0;border-radius:4px}.wf.bt{background:var(--s1)}.wf.rt{background:var(--s3)}
.cf{position:absolute;top:0;bottom:0}.cf.pos{background:var(--good)}.cf.neg{background:var(--bad)}
.ct::after{content:"";position:absolute;left:50%;top:-2px;bottom:-2px;width:1px;background:var(--muted)}
.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.tw{overflow-x:auto;margin-bottom:10px}
table{border-collapse:collapse;width:100%;font-size:13px}
th,td{padding:7px 10px;border-bottom:1px solid var(--rule);text-align:left;vertical-align:top}
thead th{font-weight:600;color:var(--ink2);border-bottom:1px solid var(--ink2);white-space:nowrap}
tbody th{font-weight:500}
.mt td.best{font-weight:650;color:var(--accent)}
.rownote{display:block;font-size:11.5px;color:var(--muted);font-weight:400}
.sc tr.pil th,.sc tr.pil td{background:var(--accent-soft);font-weight:600}
.sc tr.met th{padding-left:22px;font-weight:400}.mname{text-transform:capitalize}
.sbar{display:block;height:4px;background:var(--bg);border-radius:2px;margin-top:4px;overflow:hidden}.sbar span{display:block;height:100%;border-radius:2px}
.sw{display:inline-block;width:9px;height:9px;border-radius:2px;margin-right:6px;vertical-align:baseline}
.sweep{display:flex;height:22px;border-radius:5px;overflow:hidden;gap:2px;background:var(--surface)}.sweep .seg{flex:1}
.sweep-ax{display:flex;justify-content:space-between;font-size:11.5px;color:var(--muted);margin-top:4px}
.ladder{padding-left:18px;margin:0}.ladder li{margin-bottom:10px}
.facts{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:10px 24px;margin:0}
.facts div{border-bottom:1px solid var(--rule);padding-bottom:6px}.facts dt{font-size:12px;color:var(--muted)}.facts dd{margin:0}
details{margin:8px 0}summary{cursor:pointer;color:var(--ink2)}
.chart{position:relative;width:100%;max-width:820px}
.chart svg{width:100%;height:auto;display:block;overflow:visible}
.chart text{fill:var(--muted);font:11px var(--body)}
.chart .grid{stroke:var(--rule);stroke-width:1}
.chart .zero{stroke:var(--muted);stroke-width:1}
.legend{display:flex;flex-wrap:wrap;gap:4px 14px;font-size:12px;color:var(--ink2);margin-top:6px}
.tip{position:absolute;pointer-events:none;background:var(--surface);border:1px solid var(--rule);border-radius:6px;padding:6px 8px;font-size:12px;box-shadow:0 4px 14px rgba(0,0,0,.12);white-space:nowrap;z-index:3}
.tip b{display:block;margin-bottom:2px}
a:focus-visible,summary:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
@media (max-width:640px){.grid2{grid-template-columns:1fr}.wb,.cb{grid-template-columns:1fr 1.2fr 50px}}
"""

JS = r"""
(function(){
const D=JSON.parse(document.getElementById('cmp-data').textContent);
const css=n=>getComputedStyle(document.documentElement).getPropertyValue('--'+n).trim();
const NS='http://www.w3.org/2000/svg';
function el(t,a,p){const x=document.createElementNS(NS,t);for(const k in a)x.setAttribute(k,a[k]);if(p)p.appendChild(x);return x}
const fmtP=v=>v==null?'–':(v*100).toFixed(1).replace('-','−')+'%';
const fmtU=v=>v==null?'–':(v<0?'−':'')+'$'+Math.abs(v).toLocaleString('en-US',{maximumFractionDigits:0});
const fmtX=v=>v==null?'–':v.toFixed(2);
function nice(lo,hi,n){if(lo<0&&-lo<(hi-lo)*0.01)lo=0;const span=hi-lo||1;const step0=span/n;const mag=Math.pow(10,Math.floor(Math.log10(step0)));const st=[1,2,2.5,5,10].map(m=>m*mag).find(s=>s>=step0);const a=Math.floor(lo/st)*st,b=Math.ceil(hi/st)*st;const t=[];for(let v=a;v<=b+st/2;v+=st)t.push(+v.toFixed(10));return t}
function line(host,x,series,o){
  host.innerHTML='';const W=720,Hh=260,m={l:62,r:14,t:10,b:28};const iw=W-m.l-m.r,ih=Hh-m.t-m.b;
  const svg=el('svg',{viewBox:`0 0 ${W} ${Hh}`,role:'img','aria-label':o.label||''},host);
  let lo=Infinity,hi=-Infinity;series.forEach(s=>{(s.v||[]).forEach(v=>{if(v!=null){lo=Math.min(lo,v);hi=Math.max(hi,v)}});(s.band||[]).forEach(b=>b&&b.forEach(v=>{if(v!=null){lo=Math.min(lo,v);hi=Math.max(hi,v)}}))});
  if(o.zero){lo=Math.min(lo,0);hi=Math.max(hi,0)}if(!isFinite(lo))return;
  const ticks=nice(lo,hi,5);lo=ticks[0];hi=ticks[ticks.length-1];
  const X=i=>m.l+iw*(x.length>1?i/(x.length-1):0.5),Y=v=>m.t+ih*(1-(v-lo)/(hi-lo||1));
  ticks.forEach(t=>{el('line',{x1:m.l,x2:W-m.r,y1:Y(t),y2:Y(t),class:Math.abs(t)<1e-12&&o.zero?'zero':'grid'},svg);const tx=el('text',{x:m.l-8,y:Y(t)+4,'text-anchor':'end'},svg);tx.textContent=o.fy(t)});
  const every=Math.max(1,Math.ceil(x.length/8));x.forEach((v,i)=>{if((i%every===0&&x.length-1-i>=every*0.6)||i===x.length-1){const tx=el('text',{x:X(i),y:Hh-8,'text-anchor':i===0?'start':i===x.length-1?'end':'middle'},svg);tx.textContent=o.fx?o.fx(v):v}});
  series.forEach(s=>{if(!s.band)return;let d='';s.band[1].forEach((v,i)=>{d+=(i?'L':'M')+X(i)+','+Y(v)});for(let i=s.band[0].length-1;i>=0;i--)d+='L'+X(i)+','+Y(s.band[0][i]);el('path',{d:d+'Z',fill:css(s.c),'fill-opacity':0.12,stroke:'none'},svg)});
  series.forEach(s=>{let d='',pen=false;(s.v||[]).forEach((v,i)=>{if(v==null){pen=false;return}d+=(pen?'L':'M')+X(i).toFixed(1)+','+Y(v).toFixed(1);pen=true});el('path',{d,fill:'none',stroke:css(s.c),'stroke-width':s.dash?1.5:2,'stroke-dasharray':s.dash?'5 4':'none','stroke-linejoin':'round'},svg)});
  const vl=el('line',{y1:m.t,y2:m.t+ih,stroke:css('muted'),'stroke-width':1,visibility:'hidden'},svg);
  const dots=series.map(s=>el('circle',{r:4,fill:css(s.c),stroke:css('surface'),'stroke-width':2,visibility:'hidden'},svg));
  const tip=document.createElement('div');tip.className='tip';tip.hidden=true;host.appendChild(tip);
  const hit=el('rect',{x:m.l,y:m.t,width:iw,height:ih,fill:'transparent'},svg);
  function move(ev){const r=svg.getBoundingClientRect();const px=(ev.clientX-r.left)*W/r.width;let i=Math.round((px-m.l)/iw*(x.length-1));i=Math.max(0,Math.min(x.length-1,i));
    vl.setAttribute('x1',X(i));vl.setAttribute('x2',X(i));vl.setAttribute('visibility','visible');
    let h='<b>'+(o.fx?o.fx(x[i]):x[i])+'</b>';series.forEach((s,k)=>{const v=(s.v||[])[i];if(v==null){dots[k].setAttribute('visibility','hidden');return}dots[k].setAttribute('cx',X(i));dots[k].setAttribute('cy',Y(v));dots[k].setAttribute('visibility','visible');h+=`<div><i class="sw" style="background:var(--${s.c})"></i>${s.n}: ${o.fy(v)}</div>`});
    tip.innerHTML=h;tip.hidden=false;const hx=(X(i)/W)*r.width;tip.style.left=(hx>r.width*0.6?hx-tip.offsetWidth-12:hx+12)+'px';tip.style.top='8px'}
  hit.addEventListener('pointermove',move);hit.addEventListener('pointerleave',()=>{tip.hidden=true;vl.setAttribute('visibility','hidden');dots.forEach(d=>d.setAttribute('visibility','hidden'))});
  const lg=document.createElement('div');lg.className='legend';lg.innerHTML=series.map(s=>`<span><i class="sw" style="background:var(--${s.c})${s.dash?';opacity:.6':''}"></i>${s.n}</span>`).join('');host.appendChild(lg);
}
function draw(){
  const S=D.series;
  if(D.months){
    const ser=S.filter(s=>s.growth).map(s=>({n:s.name,c:s.color,v:s.growth}));if(D.bench)ser.push({n:'60/40 benchmark (pre-tax)',c:'muted',v:D.bench,dash:true});
    line(document.getElementById('ch-growth'),D.months,ser,{fy:fmtX,label:'growth of one dollar after tax'});
    line(document.getElementById('ch-under'),D.months,S.filter(s=>s.under).map(s=>({n:s.name,c:s.color,v:s.under})),{fy:fmtP,zero:true,label:'drawdown'});
    line(document.getElementById('ch-roll'),D.months,S.filter(s=>s.roll).map(s=>({n:s.name,c:s.color,v:s.roll})),{fy:fmtP,zero:true,label:'rolling 12 month return'});
  }
  const F=S.filter(s=>s.fan);if(F.length){const ages=F[0].fan.ages;
    line(document.getElementById('ch-alive'),ages,F.map(s=>({n:s.name,c:s.color,v:s.fan.alive})),{fy:v=>(v*100).toFixed(0)+'%',fx:a=>'age '+a,label:'share of paths with money left'});
    line(document.getElementById('ch-fan'),ages,F.map(s=>({n:s.name,c:s.color,v:s.fan.p50,band:[s.fan.p10,s.fan.p90]})),{fy:fmtU,fx:a=>'age '+a,label:'wealth by age'});
    const sp=document.getElementById('ch-spend');if(sp)line(sp,ages,F.map(s=>({n:s.name,c:s.color,v:s.fan.spend_p50})),{fy:fmtU,fx:a=>'age '+a,label:'median spendable income'});}
}
draw();
const mq=window.matchMedia('(prefers-color-scheme: dark)');if(mq.addEventListener)mq.addEventListener('change',draw);
new MutationObserver(draw).observe(document.documentElement,{attributes:true,attributeFilter:['data-theme']});
})();
"""


def render(out: dict, title: str | None = None) -> str:
    f = out["client"]
    t = title or f"Portfolio Decision {f.get('persona_id')}"
    data = json.dumps(_chart_data(out), default=lambda x: None).replace("</", "<\\/")
    nav = "".join(f'<a href="#{k}">{v}</a>' for k, v in (("summary", "Recommendation"), ("dominance", "Dominance"), ("disclosure", "Read with the verdict"), ("candidates", "Candidates"), ("holdings", "Holdings"), ("method", "Method"), ("scorecard", "Scorecard"), ("gates", "Suitability"),
                                                          ("projection", "Projection"), ("backtest", "Back-test"), ("costs", "Cost & tax"), ("client", "Client"), ("notes", "Disclosures")))
    return f"""<title>{e(t)}</title>
<meta name="an AI assistant:viewport-fit-sides" content="cover">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500&family=Instrument+Sans:wght@500;600&family=Inter:wght@400;500;600&display=swap">
<style>{CSS}</style>
<nav class="bar" aria-label="Sections"><div class="in"><b>CI vs PI · {e(f.get('persona_id'))}</b>{nav}</div></nav>
<main class="wrap">
{_summary(out)}{_dominance(out)}{_disclosure(out)}{_cards(out)}{_holdings(out)}{_method(out)}{_scorecard(out)}{_gates(out)}{_projection(out)}{_backtest(out)}{_costs(out)}{_client(out)}{_notes(out)}
</main>
<script type="application/json" id="cmp-data">{data}</script>
<script>{JS}</script>
"""

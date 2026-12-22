"use strict";
/* The dashboard. Everything on screen is built from the engine's own events and saved results; nothing is typed in here except explanations (content.js). */
const $ = (s, el = document) => el.querySelector(s);
function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === false || v == null) continue;
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "html") el.innerHTML = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  const add = (x) => { if (x == null || x === false) return; if (Array.isArray(x)) x.forEach(add); else el.append(x.nodeType ? x : document.createTextNode(String(x))); };
  kids.forEach(add);
  return el;
}
const money = (n, d = 2) => (n == null || isNaN(n)) ? "—" : (n < 0 ? "−$" : "$") + Math.abs(n).toLocaleString("en-US", {minimumFractionDigits: d, maximumFractionDigits: d});
const money0 = (n) => money(n, 0);
const num = (n, d = 0) => (n == null || isNaN(n)) ? "—" : Number(n).toLocaleString("en-US", {maximumFractionDigits: d});
const pct = (n, d = 2) => (n == null || isNaN(n)) ? "—" : n.toFixed(d) + "%";
const pill = (txt, kind) => h("span", {class: "pill " + (kind || "info")}, txt);
const COLORS = ["var(--s1)", "var(--s2)", "var(--s3)", "var(--s4)", "var(--s5)", "var(--s6)"];
const CAT_NAMES = {tax_federal_ordinary: "Federal tax on ordinary income", tax_federal_capital_gain: "Federal tax on capital gains", tax_niit: "Investment income tax (3.8%)", tax_state: "State income tax",
  tax_early_withdrawal_penalty: "10% early-withdrawal tax", spread: "Spreads (buy/sell gap)", trade_charge: "Trade charges", surrender_charge: "Annuity surrender charge", exit_charge: "Exit charges",
  account_fee: "Account transfer / conversion fees", commission: "Commission"};
const S = {tab: "guide", meta: null, cat: null, rows: null, run: null, events: [], timer: null, drawer: null, catFilter: {family: "", status: "", q: ""}, selStep: "propose", glos: ""};

async function api(path, opts) {
  const r = await fetch(path, opts);
  if (!r.ok) throw new Error(path + " → " + r.status);
  return r.json();
}

/* ------------------------------------------------------------------ chrome */
function setChips() {
  const c = $("#chips"); c.textContent = "";
  const m = S.meta;
  if (m) {
    const stale = m.meta && m.meta.engine_fingerprint && m.current_fingerprint && m.meta.engine_fingerprint !== m.current_fingerprint;
    c.append(h("span", {class: "chip", title: "fingerprint of the engine code and its data files"}, "engine " + (m.current_fingerprint || "?")));
  }
  c.append(h("span", {class: "chip"}, "data: final bundle, 15 Nov 2026"));
  if (S.cat && S.cat.built) {
    const mm = S.cat.meta;
    const fresh = S.meta && S.meta.current_fingerprint === mm.engine_fingerprint;
    c.append(h("span", {class: "chip " + (mm.n_ok === mm.n_cases ? "good" : "bad")}, "catalogue: " + mm.n_ok + " of " + mm.n_cases + " cases pass"));
    if (!fresh) c.append(h("span", {class: "chip warn", title: "the catalogue was run on a different version of the engine code"}, "catalogue is of an earlier engine"));
  } else c.append(h("span", {class: "chip warn"}, "catalogue not run yet"));
}
function showTab(t) {
  S.tab = t;
  document.querySelectorAll("#tabs button").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.tab === t)));
  location.hash = t;
  render();
  window.scrollTo(0, 0);
}
function render() {
  const main = $("#main");
  main.textContent = "";
  ({guide: renderGuide, live: renderLive, optimiser: renderOptimiser, catalogue: renderCatalogue, generated: renderGenerated, limits: renderLimits})[S.tab](main);
}

/* ------------------------------------------------------------------ shared pieces */
function costBar(cats, total) {
  const items = Object.entries(cats || {}).filter(([k, v]) => v > 0.005).sort((a, b) => b[1] - a[1]);
  const sum = items.reduce((a, [, v]) => a + v, 0);
  if (!sum) return h("p", {class: "sub"}, "No cost lines.");
  return h("div", {}, h("div", {class: "bar", role: "img", "aria-label": "cost split"}, items.map(([k, v], i) => h("i", {style: `width:${(100 * v / sum).toFixed(2)}%;background:${COLORS[i % 6]}`, title: (CAT_NAMES[k] || k) + " " + money(v)}))),
    h("div", {class: "legend"}, items.map(([k, v], i) => h("span", {}, h("i", {style: `background:${COLORS[i % 6]}`}), (CAT_NAMES[k] || k) + " " + money(v) + " (" + (100 * v / sum).toFixed(0) + "%)"))),
    Object.entries(cats).some(([, v]) => v < -0.005) ? h("p", {class: "sub"}, "Also a saving: " + Object.entries(cats).filter(([, v]) => v < -0.005).map(([k, v]) => (CAT_NAMES[k] || k) + " " + money(v)).join(", ")) : null);
}
function weightBars(ws, max = 12) {
  const top = ws.slice(0, max), m = Math.max(...top.map((x) => x.weight), 0.0001);
  return h("div", {}, top.map((x) => h("div", {class: "wbar"}, h("span", {class: "mono"}, x.product), h("span", {class: "tt"}, h("div", {class: "t", style: `width:${(100 * x.weight / m).toFixed(1)}%`})), h("span", {class: "n"}, pct(100 * x.weight, 1)))),
    ws.length > max ? h("p", {class: "sub"}, "and " + (ws.length - max) + " more small positions") : null);
}
function explainFlag(f) {
  const m = /^([a-z_]+):/.exec(f);
  const kind = m && FLAG_KINDS[m[1]] ? FLAG_KINDS[m[1]] : ["Note", "info", ""];
  let text = "";
  for (const [re, t] of FLAG_PATTERNS) if (re.test(f)) { text = t; break; }
  return {label: kind[0], cls: kind[1], text: text || kind[2], raw: f.replace(/^[a-z_]+:/, "")};
}
function flagList(flags) {
  if (!flags || !flags.length) return h("p", {class: "sub"}, "No flags: nothing was assumed beyond the standard rules.");
  return h("div", {}, flags.map((f) => { const e = explainFlag(f); return h("div", {class: "flag"}, pill(e.label, e.cls), h("div", {}, e.text, h("div", {class: "raw"}, e.raw))); }));
}
function renderChecks(checks) {
  return h("div", {}, checks.map((c) => h("details", {class: "check", open: !c.ok},
    h("summary", {}, pill(c.ok ? "✓ agrees" : "✗ differs", c.ok ? "ok" : "bad"), h("b", {}, c.id + " · " + c.title), c.independent === false ? pill("same code path", "warn") : pill("recomputed separately", "info"), c.tolerance ? h("span", {class: "sub"}, "tolerance " + c.tolerance) : null),
    h("div", {class: "body"},
      h("p", {class: "sub"}, (CHECK_HELP[c.id] || "")),
      h("div", {class: "formula"}, c.formula),
      c.inputs && Object.keys(c.inputs).length ? h("p", {class: "sub"}, "Inputs: " + Object.entries(c.inputs).map(([k, v]) => k + " = " + (typeof v === "number" ? num(v, 2) : v)).join("; ")) : null,
      c.rows && c.rows.length ? h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "What"), h("th", {}, "How"), h("th", {class: "n"}, "Recomputed"), h("th", {class: "n"}, "Engine"), h("th", {class: "n"}, "Difference"), h("th", {}, ""))),
        h("tbody", {}, c.rows.map((r) => h("tr", {}, h("td", {}, r.what), h("td", {class: "sub"}, r.formula || ""), h("td", {class: "n"}, r.expected == null ? "—" : num(r.expected, 2)), h("td", {class: "n"}, r.reported == null ? "—" : num(r.reported, 2)),
          h("td", {class: "n"}, r.diff == null ? "—" : num(r.diff, 4)), h("td", {}, r.ok ? "✓" : "✗"))))) : null,
      c.note ? h("p", {class: "note warn"}, c.note) : null))));
}

/* ------------------------------------------------------------------ 1. Guide */
function renderGuide(main) {
  main.append(
    h("div", {class: "card"}, h("h2", {}, "What this page is for"),
      h("p", {}, "A financial advisor has a client who holds one portfolio today, and an optimiser proposes a different one. Switching is not free: selling creates tax, every trade has a spread and a fixed charge, an annuity can have a surrender charge. ",
        h("b", {}, "This engine finds the cheapest way to make the switch and says exactly what it costs."), " The optimiser calls it once per proposal, so it also has to be fast."),
      h("div", {class: "grid"},
        h("div", {class: "note"}, h("b", {}, "In: "), "the client's current portfolio (accounts, holdings, tax lots), the client's tax situation, the proposed weights, and any decided moves (a Roth conversion, a rollover…)."),
        h("div", {class: "note good"}, h("b", {}, "Out: "), "the cost in dollars, an itemised ledger, the plan (what to sell and buy in which account), flags for everything assumed, and a proof that the arithmetic is right."))),
    h("div", {class: "card"}, h("h2", {}, "How it gets there"), h("p", {class: "sub"}, "Click a step. The dashed step is the calculation verification."), pipelineView(null, true), pipeDetail()),
    h("div", {class: "card"}, h("h2", {}, "How to read the answer"),
      h("dl", {class: "glos"},
        h("dt", {}, "Total cost"), h("dd", {}, "Everything the transition costs today: tax caused by the sales, trading costs, surrender charges and fees. A negative total means selling losses saves more tax than the trading costs."),
        h("dt", {}, "Cost as a % of the base"), h("dd", {}, "The total divided by the money the proposal applies to. 0.5% is cheap; 5% means a large embedded gain is being taxed."),
        h("dt", {}, "The story"), h("dd", {}, "The same total in sentences: what is sold, what gain that realises, what each part of the cost is."),
        h("dt", {}, "The proof"), h("dd", {}, "Each number recomputed a second way. A green tick means the two ways agree within the stated tolerance; a red cross is a real discrepancy."),
        h("dt", {}, "Flags"), h("dd", {}, "Plain-language notes on what was assumed. Nothing unknown is silently treated as zero."))),
    h("div", {class: "card"}, h("h2", {}, "How it is tested"),
      h("div", {class: "grid"},
        h("div", {}, h("h3", {}, "Live run"), h("p", {}, "Make a brand-new random client, or pick any catalogue case, and watch the engine price it step by step, then prove it. "), h("button", {onclick: () => showTab("live")}, "Open the live run")),
        h("div", {}, h("h3", {}, "Optimiser input"), h("p", {}, "Send the engine a request exactly as the portfolio optimiser will: a client's portfolio and proposed weights. See the answer, the refusals and the warnings."), h("button", {onclick: () => showTab("optimiser")}, "Open the optimiser input")),
        h("div", {}, h("h3", {}, "Test catalogue"), h("p", {}, "Every kind of case, hand-built, with the right answer stated in advance: tiny and huge portfolios, every tax-lot situation, every one of the 54 client profiles, every account type, every move, every annuity situation, stress cases and cases that must be refused."), h("button", {onclick: () => showTab("catalogue")}, "Open the catalogue")),
        h("div", {}, h("h3", {}, "Generated clients"), h("p", {}, "Thousands of random clients from the optimiser team's generator, priced and audited."), h("button", {onclick: () => showTab("generated")}, "Open generated clients")))),
    h("div", {class: "card"}, h("h2", {}, "Glossary"),
      h("input", {type: "search", placeholder: "Search a term…", "aria-label": "Search the glossary", oninput: (e) => { S.glos = e.target.value.toLowerCase(); fillGlossary(); }}), h("dl", {class: "glos", id: "glos"})));
  fillGlossary();
}
function fillGlossary() {
  const dl = $("#glos"); if (!dl) return; dl.textContent = "";
  GLOSSARY.filter(([t, d]) => !S.glos || (t + " " + d).toLowerCase().includes(S.glos)).forEach(([t, d]) => dl.append(h("dt", {}, t), h("dd", {}, d)));
}
function pipelineView(seen, clickable) {
  const wrap = h("div", {class: "pipe", role: "list"});
  PIPELINE.forEach((p, i) => {
    const st = seen ? seen[p.id] : null;
    const el = h("button", {class: "st " + (p.verify ? "verify " : "") + (st && st.done ? "done " : "") + (st && st.active ? "active " : "") + (clickable && S.selStep === p.id ? "sel" : ""), role: "listitem",
      onclick: clickable ? () => { S.selStep = p.id; const d = $("#pipedetail"); if (d) d.replaceWith(pipeDetail()); document.querySelectorAll(".pipe .st").forEach((b, j) => b.classList.toggle("sel", PIPELINE[j].id === p.id)); } : null},
      h("b", {}, (i + 1) + ". " + p.name), h("span", {class: "s"}, p.short), st && st.ms != null ? h("span", {class: "s"}, " · " + (st.ms / 1000).toFixed(2) + " s") : null);
    wrap.append(el);
  });
  return wrap;
}
function pipeDetail() {
  const p = PIPELINE.find((x) => x.id === S.selStep) || PIPELINE[0];
  return h("div", {id: "pipedetail", class: "note" + (p.verify ? " good" : "")}, h("b", {}, p.name), h("p", {}, h("b", {}, "What it does: "), p.what), h("p", {}, h("b", {}, "Why it matters: "), p.why), h("p", {}, h("b", {}, "How it is guarded: "), p.guard));
}

/* ------------------------------------------------------------------ 2. Live run */
function renderLive(main) {
  const reg = (S.cat && S.cat.registered) || [];
  const fams = [...new Set(reg.map((c) => c.family))];
  const sel = h("select", {id: "casepick", "aria-label": "Pick a catalogue case"}, h("option", {value: ""}, "— choose a case —"), fams.map((f) => h("optgroup", {label: f}, reg.filter((c) => c.family === f).map((c) => h("option", {value: c.id}, c.id + " · " + c.title.slice(0, 80))))));
  main.append(h("div", {class: "card"}, h("h2", {}, "Run the engine live"),
    h("p", {class: "sub"}, "Either make a NEW random client (never seen before) and price four proposals for it, or run one hand-built case. Each result is then proved: the arithmetic is recomputed a second way and other plans are tried."),
    h("div", {class: "row"}, h("button", {class: "primary", id: "go", onclick: () => startRun({})}, "New random client"),
      h("span", {class: "sub"}, "or"), sel, h("button", {id: "gocase", onclick: () => { const v = $("#casepick").value; if (v) startRun({case_id: v}); }}, "Run this case")),
    h("div", {class: "row"}, h("label", {}, h("input", {type: "checkbox", id: "o_audit", checked: true}), "prove it (verification + audits)"),
      h("label", {title: "slower: more candidate plans and a deep search"}, h("input", {type: "checkbox", id: "o_max"}), "maximum accuracy"),
      h("label", {title: "also solve with maximum accuracy and report whether the normal answer missed anything"}, h("input", {type: "checkbox", id: "o_deep"}), "compare with maximum accuracy"),
      h("label", {}, "seed ", h("input", {type: "number", id: "o_seed", placeholder: "random", style: "width:110px"})))),
    h("div", {id: "runbody"}));
  if (S.events.length) paintRun();
  const rid = new URLSearchParams(location.search).get("run");            // a link to a finished run: /?run=ID#live
  if (rid && !S.events.length && !S.run) { S.run = {id: rid, since: 0, done: false}; poll(); }
}
async function startRun(extra) {
  const body = Object.assign({n_pi: 4, mode: "exact", audit: $("#o_audit").checked, max_accuracy: $("#o_max").checked, deep_compare: $("#o_deep").checked, seed: $("#o_seed").value || undefined}, extra);
  $("#go").disabled = true; $("#gocase").disabled = true;
  S.events = []; S.run = null;
  try {
    const r = await fetch("/api/live/start", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
    const j = await r.json();
    if (!r.ok) { $("#runbody").replaceChildren(h("div", {class: "note bad"}, j.error || "could not start")); $("#go").disabled = false; $("#gocase").disabled = false; return; }
    S.run = {id: j.id, since: 0, done: false};
    paintRun(); poll();
  } catch (e) { $("#runbody").replaceChildren(h("div", {class: "note bad"}, String(e))); $("#go").disabled = false; $("#gocase").disabled = false; }
}
async function poll() {
  clearTimeout(S.timer);
  if (!S.run) return;
  try {
    const j = await api("/api/live/events?id=" + S.run.id + "&since=" + S.run.since);
    if (j.events.length) { S.events.push(...j.events); S.run.since += j.events.length; if (S.tab === "live") paintRun(); }
    if (j.done) { S.run.done = true; const g = $("#go"); if (g) { g.disabled = false; $("#gocase").disabled = false; } if (S.tab === "live") paintRun(); return; }
  } catch (e) { /* retry */ }
  S.timer = setTimeout(poll, 600);
}
function buildModel(events) {
  const m = {client: null, pis: {}, summary: null, error: null, gen: null};
  const pi = (i) => (m.pis[i] = m.pis[i] || {idx: i, stages: {}, seq: [], audit: {}, result: null, proposal: null, label: "", moves: [], unmapped: [], done: false, t0: null});
  for (const e of events) {
    const d = e.data || {};
    if (e.kind === "client") m.client = d;
    else if (e.kind === "error") m.error = d.message;
    else if (e.kind === "summary") m.summary = d;
    else if (e.kind === "proposal") pi(e.pi).proposal = d;
    else if (e.kind === "result" && e.pi != null) pi(e.pi).result = d;
    else if (e.kind === "result") m.intake = d;
    else if (e.kind === "audit") pi(e.pi).audit[e.stage] = d;
    else if (e.kind === "info" && e.pi != null) (pi(e.pi).infos = pi(e.pi).infos || []).push({stage: e.stage, ...d});
    else if (e.kind === "stage" && e.stage === "generate") m.gen = d;
    else if (e.kind === "stage" && e.pi != null) {
      const p = pi(e.pi);
      if (e.stage === "pi.start") { p.label = d.label; p.moves = d.moves || []; p.unmapped = d.unmapped || []; p.t0 = e.ms; p.kind = d.pi_kind; p.annuity = d.annuity; }
      else if (e.stage === "pi.end") { p.done = true; p.seconds = d.seconds; }
      else { p.stages[e.stage] = Object.assign({ms: e.ms}, d); p.seq.push(e.stage); }
    }
  }
  return m;
}
function stageStatus(p, running) {
  const out = {};
  PIPELINE.forEach((s) => { const seen = s.events.filter((n) => p.stages[n] || (n === "result" && p.result) || (n === "audit.start" && (p.audit.verify || p.stages["audit.start"]))); out[s.id] = {done: seen.length > 0, ms: seen.length ? (Math.min(...seen.map((n) => (p.stages[n] ? p.stages[n].ms : p.t0))) - (p.t0 || 0)) : null}; });
  if (running) { const last = [...PIPELINE].reverse().find((s) => out[s.id].done); if (last) out[last.id].active = true; }
  return out;
}
function paintRun() {
  const body = $("#runbody"); if (!body) return;
  const m = buildModel(S.events);
  const running = S.run && !S.run.done;
  const kids = [];
  if (running) kids.push(h("p", {}, h("span", {class: "spin"}), "Working… ", m.gen ? "generating the client" : ""));
  if (m.error) kids.push(h("div", {class: "note bad"}, "The run stopped: " + m.error));
  if (m.intake) kids.push(h("div", {class: "note bad"}, h("b", {}, "The client record was refused: "), m.intake.reason));
  if (m.client) kids.push(clientCard(m.client));
  Object.values(m.pis).sort((a, b) => a.idx - b.idx).forEach((p) => kids.push(piCard(p, running && !p.done)));
  if (m.summary) kids.push(h("div", {class: "card"}, h("h3", {}, "Run summary"), h("p", {}, m.summary.n + " proposal(s) priced, " + m.summary.ok + " passed every audit" + (m.summary.wall_seconds ? ", " + m.summary.wall_seconds + " s in all." : "."))));
  body.replaceChildren(...kids);
}
function clientCard(c) {
  const src = c.source === "case" ? h("div", {class: "note"}, h("b", {}, c.case.id + " · " + c.case.title), h("p", {}, h("b", {}, "What it tests: "), c.case.what), h("p", {}, h("b", {}, "Why it could go wrong: "), c.case.why)) : h("p", {class: "sub"}, "A new synthetic client (seed " + c.seed + ", generator " + c.version + "). Press the button again for another.");
  return h("div", {class: "card"}, h("h2", {}, "1. The client"), src,
    h("dl", {class: "kv"}, h("dt", {}, "Profile"), h("dd", {}, c.persona_id + " · " + c.state + " · " + c.filing_status.replace(/_/g, " ") + " · age " + c.age + (c.income != null ? " · earned income " + money0(c.income) : "") + (c.dependents ? " · " + c.dependents + " dependent(s)" : "")),
      h("dt", {}, "Portfolio"), h("dd", {}, money0(c.total_value) + " in " + c.accounts.length + " account(s), valued " + c.valuation_date)),
    h("details", {}, h("summary", {}, "Accounts, holdings and tax lots"),
      h("div", {class: "tablewrap"}, h("table", {}, h("thead", {}, h("tr", {}, ["Account", "Type", "Scope", "Value", "Holdings"].map((x, i) => h("th", {class: i === 3 ? "n" : ""}, x)))),
        h("tbody", {}, c.accounts.map((a) => h("tr", {}, h("td", {class: "mono"}, a.id), h("td", {}, a.type.replace(/_/g, " ") + (a.other_firm ? " (at another firm)" : "")), h("td", {}, a.scope.replace(/_/g, " ") + (a.in_kind === false ? " · cannot move in kind" : "")), h("td", {class: "n"}, money0(a.value)),
          h("td", {}, a.holdings.map((x) => h("div", {}, h("span", {class: "mono"}, x.ticker || x.type), " " + money0(x.value) + " ", h("span", {class: "sub"}, x.lots.map((l) => (l.basis == null ? "basis unknown" : (l.value >= l.basis ? "+" : "−") + money0(Math.abs(l.value - l.basis)) + (l.term ? " " + l.term : ""))).join(", "))))))))))));
}
function piCard(p, active) {
  const r = p.result, ok = r && r.status === "ok";
  const headCls = !r ? "info" : ok ? "ok" : "bad";
  const stat = stageStatus(p, active);
  const v = p.audit.verify;
  const kids = [h("div", {class: "row"}, h("h2", {style: "margin:0"}, "Proposal " + (p.idx + 1) + ": " + (p.label || "")), r ? pill(ok ? "priced" : (r.status === "infeasible" ? "refused: no plan" : r.status === "not_priced" ? "not priced" : r.status), headCls) : pill("working", "info"),
    r && ok ? h("span", {style: "font-size:22px;font-weight:700"}, money(r.grand_total_cost)) : null, r && ok ? h("span", {class: "sub"}, pct(r.cost_pct_of_base, 3) + " of the base") : null)];
  if (p.annuity && p.annuity !== "keep") kids.push(h("p", {class: "sub"}, "Annuity branch: " + p.annuity.replace(/_/g, " ") + " (every annuity is cashed in)."));
  // the proposal
  kids.push(h("h3", {}, "The proposal"));
  if (p.proposal) kids.push(weightBars(p.proposal.weights));
  if (p.moves && p.moves.length) kids.push(h("div", {class: "note"}, h("b", {}, "Moves decided first: "), h("ul", {}, p.moves.map((x) => h("li", {}, x)))));
  if (p.unmapped && p.unmapped.length) kids.push(h("div", {class: "note warn"}, h("b", {}, "Not priced: "), p.unmapped.join("; ")));
  if (p.proposal && p.proposal.fidelity && p.proposal.fidelity.priced_faithfully === false) kids.push(h("div", {class: "note warn"}, "This proposal moves money across the edge of what the engine can trade, so the cost is only PARTLY the cost of the whole proposal."));
  (p.infos || []).filter((x) => x.stage === "moves.refused").forEach((x) => kids.push(h("div", {class: "note bad"}, h("b", {}, "A move was refused and left out: "), x.reason, (x.move_errors || []).length ? h("ul", {}, x.move_errors.map((e) => h("li", {}, e))) : null)));
  // pipeline
  kids.push(h("h3", {}, "How the engine solved it"), pipelineView(stat, false));
  if (r && r.solver) kids.push(h("p", {class: "sub"}, "Solver: " + Object.entries(r.solver).map(([k, v]) => k.replace(/_/g, " ") + " " + v).join(" · ") + (r.candidate ? " · winning plan: " + r.candidate : "")));
  if (r && !ok) {
    kids.push(h("div", {class: "note bad"}, h("b", {}, "Why there is no price: "), r.reason || r.status, (r.move_errors || []).length ? h("ul", {}, r.move_errors.map((e) => h("li", {}, e))) : null,
      r.premium_limit ? h("p", {}, "The annuity premium cannot be raised from its account together with the other moves' tax. The proposal can be priced if the premium is cut to " + (100 * r.premium_limit.fundable_at_fraction) + "% of " + r.premium_limit.requested.map(money0).join(", ") + ".") : null));
  }
  if (r && ok) {
    const st = r.story;
    kids.push(h("h3", {}, "What it costs and why"), h("ul", {class: "story"}, st.lines.map((l) => h("li", {class: l.id === "total" ? "total" : l.id === "refund" ? "refund" : ""}, l.text))), costBar(st.categories, r.grand_total_cost));
    if (r.annuity_surrender_all) kids.push(h("div", {class: "note"}, "If every deferred annuity were also cashed in, the cost would be " + money(r.annuity_surrender_all.grand_total_cost) + " (" + money(r.annuity_surrender_all.extra_vs_keep) + " more). Keeping them costs nothing, so the optimiser, not this engine, decides."));
    kids.push(h("details", {}, h("summary", {}, "The plan: what to sell and buy, account by account"), planTables(st), h("details", {}, h("summary", {}, "Every ledger line"), ledgerTable(r.ledger))));
    kids.push(h("h3", {}, "What was assumed (read before relying on the number)"), flagList(r.flags_full));
  }
  // proof
  if (p.audit.expectations) kids.push(h("div", {class: "note " + (p.audit.expectations.ok ? "good" : "bad")}, h("b", {}, "Stated in advance for this case: "), h("ul", {}, p.audit.expectations.items.map((i) => h("li", {}, (i.ok ? "✓ " : "✗ ") + i.text)))));
  if (v) {
    kids.push(h("h3", {}, "Proof 1 · the arithmetic, recomputed"), h("p", {class: "note " + (v.ok ? "good" : "bad")}, (v.ok ? "All " + v.n_total + " checks agree. " : (v.n_total - v.n_ok) + " of " + v.n_total + " checks DISAGREE. ") + "Each check below shows the formula and the numbers; open any to see them."), renderChecks(v.checks));
    kids.push(h("h3", {}, "Proof 2 · other plans, and other ways of running the engine"), auditList(p));
  }
  if (p.done && p.seconds != null) kids.push(h("p", {class: "sub"}, "Total time for this proposal including the proof: " + p.seconds + " s" + (r && r.seconds != null ? " (the engine itself: " + r.seconds + " s)" : "")));
  return h("div", {class: "card"}, kids);
}
function planTables(st) {
  const row = (a, key) => h("tr", {}, h("td", {class: "mono"}, a.account), h("td", {class: "n"}, money0(a[key])), h("td", {}, Object.entries(a.products).sort((x, y) => y[1] - x[1]).slice(0, 8).map(([k, v]) => k + " " + money0(v)).join(", ")));
  return h("div", {}, h("h3", {}, "Sold"), st.sold_by_account.length ? h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "Account"), h("th", {class: "n"}, "Sold"), h("th", {}, "Products"))), h("tbody", {}, st.sold_by_account.map((a) => row(a, "sold")))) : h("p", {class: "sub"}, "Nothing is sold."),
    h("h3", {}, "Bought"), st.bought_by_account.length ? h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "Account"), h("th", {class: "n"}, "Bought"), h("th", {}, "Products"))), h("tbody", {}, st.bought_by_account.map((a) => row(a, "bought")))) : h("p", {class: "sub"}, "Nothing is bought."));
}
function ledgerTable(l) {
  return h("div", {class: "tablewrap"}, h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "Cost"), h("th", {class: "n"}, "Amount"), h("th", {}, "Where"), h("th", {}, "Rule"), h("th", {}, "Basis"))),
    h("tbody", {}, l.map((x) => h("tr", {}, h("td", {}, CAT_NAMES[x.category] || x.category), h("td", {class: "n"}, money(x.amount)), h("td", {class: "mono"}, x.scope || ""), h("td", {class: "mono"}, x.rule || ""), h("td", {class: "sub"}, x.basis))))));
}
function auditList(p) {
  const a = p.audit, items = [];
  if (a.checks) items.push([a.checks.ok, "The engine's own consistency checks", "Conservation of money, the proposal reached, tax funded, no loss-sale with a rebuy: " + (a.checks.ok ? "all true" : "some false")]);
  if (a.oracle) items.push([a.oracle.ok, "Other feasible plans must not be cheaper", a.oracle.tried + " other plans that also reach the proposal were built and priced the same way (" + Object.entries(a.oracle.families || {}).filter(([, v]) => v).map(([k, v]) => v + " " + k).join(", ") + "). " + (a.oracle.beaten ? a.oracle.beaten + " were CHEAPER, by up to " + money(a.oracle.worst_gap) + ": the engine missed something." : "None was cheaper.")]);
  if (a.fast) items.push([a.fast.ok, "FAST mode against exact mode", "FAST " + (a.fast.fast_cost == null ? "found nothing" : money(a.fast.fast_cost) + " in " + a.fast.fast_seconds + " s") + "; exact " + money(a.fast.exact_cost) + ". Difference " + money(a.fast.difference) + " (FAST may only be higher)."]);
  if (a.repeat) items.push([a.repeat.ok, "A repeat gives the same answer", "first " + money(a.repeat.first) + ", second " + money(a.repeat.second) + "."]);
  if (a.deep) items.push([a.deep.ok, "Maximum accuracy found nothing cheaper", "Normal " + money(a.deep.default_cost) + ", maximum accuracy " + money(a.deep.max_accuracy_cost) + " in " + a.deep.seconds + " s (gain " + money(a.deep.gain) + (a.deep.candidate ? "; plan " + a.deep.candidate : "") + ")."]);
  return h("div", {}, items.map(([ok, t, d]) => h("div", {class: "flag"}, pill(ok ? "✓" : "✗", ok ? "ok" : "bad"), h("div", {}, h("b", {}, t), h("div", {class: "sub"}, d)))));
}

/* ------------------------------------------------------------------ 3. Optimiser input: the call the portfolio optimiser makes */
const GW_STATUS = {ok: ["priced", "ok"], partial: ["some priced", "warn"], error: ["not priced", "bad"], infeasible: ["no plan exists", "bad"], refused: ["refused", "bad"], solver_timeout: ["no plan found in time", "warn"], check_failed: ["a check failed", "bad"], skipped: ["skipped", "warn"]};
async function renderOptimiser(main) {
  if (!S.contract) { try { S.contract = await api("/api/price/contract"); } catch (e) { S.contract = {error_codes: {}, options: {}}; } }
  const c = S.contract;
  main.append(h("div", {class: "card"}, h("h2", {}, "Send a request the way the portfolio optimiser does"),
    h("p", {}, "The optimiser sends this engine ", h("b", {}, "a client's current portfolio (CI)"), " and ", h("b", {}, "one or more proposed portfolios (PI weights)"), ". The persona (the client's tax household) is optional: if it is not sent, it is found from the CI's persona_id. The engine answers with the cheapest cost of switching, the plan, every assumption, and a proof that the arithmetic is right. Paste a request below, or load an example, and press Price it. This is exactly the call a script makes to POST /api/price, or to the Python function transition.gateway.price."),
    h("div", {class: "grid"},
      h("div", {class: "note"}, h("b", {}, "A request is"), h("ul", {}, h("li", {}, h("span", {class: "mono"}, "ci"), ": the client's portfolio (the final CI schema), required"), h("li", {}, h("span", {class: "mono"}, "pi"), " or ", h("span", {class: "mono"}, "pis"), ": {\"weights\": {\"VTI\": 0.6, \"AGG\": 0.4}} or a portfolio record; weights may be proportions, percent or dollars"),
        h("li", {}, h("span", {class: "mono"}, "persona"), ", ", h("span", {class: "mono"}, "moves"), ", ", h("span", {class: "mono"}, "annuity"), ", ", h("span", {class: "mono"}, "options"), ", ", h("span", {class: "mono"}, "request_id"), ": optional"))),
      h("div", {class: "note good"}, h("b", {}, "An answer always has"), h("ul", {}, h("li", {}, "a status and, for a refusal, a code with the reason in words"), h("li", {}, "the cost, its split by kind, and what to sell and buy"), h("li", {}, "warnings for everything the engine had to assume or change (for example weights that did not add to 1)"), h("li", {}, "the independent verification and a 'trusted' flag"), h("li", {}, "version hashes, so a result can be reproduced"))))),
    h("div", {class: "card"}, h("div", {class: "row"}, h("button", {onclick: () => loadExample("minimal")}, "Load a minimal example"), h("button", {onclick: () => loadExample("full")}, "Load a full example (3 proposals, a Roth conversion)"),
      h("label", {class: "filebtn"}, "Load from a file… ", h("input", {type: "file", accept: ".json,application/json", onchange: (e) => { const f = e.target.files[0]; if (f) f.text().then((t) => { $("#req").value = t; }); }}))),
      h("textarea", {id: "req", rows: 14, spellcheck: "false", "aria-label": "The request, as JSON", placeholder: "{ \"ci\": { ... }, \"pi\": { \"weights\": { \"VTI\": 0.6, \"AGG\": 0.4 } } }", style: "width:100%;font-family:ui-monospace,Consolas,monospace;font-size:12px"}),
      h("div", {class: "row"}, h("label", {}, "mode ", h("select", {id: "q_mode"}, h("option", {value: "exact"}, "exact (default)"), h("option", {value: "fast"}, "fast"), h("option", {value: "max_accuracy"}, "maximum accuracy (slow)"))),
        h("label", {}, h("input", {type: "checkbox", id: "q_bands"}), "also price the favours / against bands"), h("label", {}, h("input", {type: "checkbox", id: "q_verify", checked: true}), "verify the arithmetic"),
        h("label", {}, h("input", {type: "checkbox", id: "q_legacy"}), "accept an earlier-schema CI (flags every default)")),
      h("div", {class: "row"}, h("button", {class: "primary", id: "q_go", onclick: () => sendRequest("price")}, "Price it"), h("button", {id: "q_desc", onclick: () => sendRequest("describe")}, "Describe the client only (what will be traded)"), h("span", {class: "sub"}, "Nothing typed here is stored.")),
      h("details", {}, h("summary", {}, "Every error code the engine can answer with"), h("dl", {class: "glos"}, Object.entries(c.error_codes || {}).map(([k, v]) => [h("dt", {class: "mono"}, k), h("dd", {}, v)])))),
    h("div", {id: "optout"}));
  if (S.lastAnswer) paintAnswer(S.lastAnswer);
}
async function loadExample(which) {
  try {
    if (which === "minimal") { const c = S.contract && S.contract.example_request; if (c) { $("#req").value = JSON.stringify(c, null, 1); return; } }
    const r = await fetch("/examples/request_" + which + ".json"); if (!r.ok) throw new Error(String(r.status));
    $("#req").value = JSON.stringify(await r.json(), null, 1);
  } catch (e) { $("#optout").replaceChildren(h("div", {class: "note bad"}, "The example could not be loaded: " + e.message)); }
}
async function sendRequest(op) {
  const out = $("#optout"); let body;
  try { body = JSON.parse($("#req").value); } catch (e) { out.replaceChildren(h("div", {class: "note bad"}, h("b", {}, "That is not valid JSON: "), String(e.message))); return; }
  if (!body || typeof body !== "object" || Array.isArray(body)) { out.replaceChildren(h("div", {class: "note bad"}, "The request must be a JSON object.")); return; }
  body.options = Object.assign({}, body.options || {}, {mode: $("#q_mode").value});
  if ($("#q_bands").checked) body.options.bands = true;
  if (!$("#q_verify").checked) body.options.verify = false;
  if ($("#q_legacy").checked) body.options.upgrade_legacy_ci = true;
  $("#q_go").disabled = $("#q_desc").disabled = true;
  out.replaceChildren(h("p", {}, h("span", {class: "spin"}), "Working… (an exact solve takes seconds; maximum accuracy can take a minute)"));
  try {
    const r = await fetch("/api/" + op, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
    S.lastAnswer = await r.json(); S.lastAnswer.__op = op;
    paintAnswer(S.lastAnswer);
  } catch (e) { out.replaceChildren(h("div", {class: "note bad"}, "The server did not answer: " + e.message)); }
  const g = $("#q_go"); if (g) g.disabled = $("#q_desc").disabled = false;
}
function paintAnswer(a) {
  const out = $("#optout"); if (!out) return;
  const kids = [];
  const [lab, cls] = GW_STATUS[a.status] || [a.status, "info"];
  const codes = (S.contract && S.contract.error_codes) || {};
  kids.push(h("div", {class: "card"}, h("div", {class: "row"}, h("h2", {style: "margin:0"}, a.__op === "describe" ? "What the engine will trade" : "The answer"), pill(lab, cls), a.request_id ? h("span", {class: "sub"}, "request " + a.request_id) : null,
    h("span", {class: "sub"}, a.seconds != null ? a.seconds + " s" : "") , a.prepared_from_cache ? pill("client reused from the cache", "info") : null),
    a.error ? h("div", {class: "note bad"}, h("b", {}, "Refused: " + a.error.code), h("p", {}, a.error.message), codes[a.error.code] ? h("p", {class: "sub"}, "What this code means: " + codes[a.error.code]) : null,
      (a.error.details || []).length ? h("ul", {}, a.error.details.slice(0, 14).map((d) => h("li", {}, String(d)))) : null) : null,
    a.client ? h("dl", {class: "kv"}, h("dt", {}, "Client"), h("dd", {}, (a.client.ci_id || "") + " · persona " + a.client.persona_id + " (taken from the " + (a.client.persona_source === "reference" ? "reference personas, because none was sent" : "request") + ") · " + (a.client.state || "") + " · " + String(a.client.filing_status || "").replace(/_/g, " ")),
      h("dt", {}, "Portfolio"), h("dd", {}, money0(a.client.total_value) + " in " + a.client.n_accounts + " account(s), valued " + a.client.valuation_date)) : null,
    (a.warnings || []).length ? h("div", {}, h("h3", {}, "Warnings"), a.warnings.map((w) => h("div", {class: "flag"}, pill(w.code.replace(/_/g, " "), "warn"), h("div", {}, w.message)))) : null));
  if (a.weight_base) kids.push(describeCard(a));
  (a.results || []).forEach((r) => kids.push(resultCard(r, a)));
  kids.push(h("details", {class: "card"}, h("summary", {}, "The raw answer (JSON)"), h("div", {class: "row"}, h("button", {onclick: () => navigator.clipboard && navigator.clipboard.writeText(JSON.stringify(a, null, 1))}, "Copy"),
    h("button", {onclick: () => { const u = URL.createObjectURL(new Blob([JSON.stringify(a, null, 1)], {type: "application/json"})); const l = h("a", {href: u, download: "transition_answer.json"}); document.body.append(l); l.click(); l.remove(); }}, "Download")),
    h("pre", {class: "raw", style: "max-height:420px;overflow:auto;font-size:11px"}, JSON.stringify(a, (k, v) => (k === "transition_events" || k === "post_transition_record") ? "(left out of this view: " + k + ")" : v, 1))));
  out.replaceChildren(...kids);
}
function describeCard(a) {
  const b = a.weight_base;
  return h("div", {class: "card"}, h("h3", {}, "The weight base: the money the proposal's weights apply to"), h("p", {}, "Weights are shares of " + money0(b.value) + ", held in the accounts below. The engine decides which account holds which product. Everything else stays exactly where it is."),
    h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "Account"), h("th", {}, "Type"), h("th", {}, "Tax treatment"), h("th", {class: "n"}, "Value"))), h("tbody", {}, b.accounts.map((x) => h("tr", {}, h("td", {class: "mono"}, x.account_id), h("td", {}, x.type.replace(/_/g, " ")), h("td", {}, x.tax_bucket.replace(/_/g, " ")), h("td", {class: "n"}, money0(x.value)))))),
    a.out_of_base.length ? h("div", {}, h("h3", {}, "Outside the base (not traded)"), h("table", {}, h("tbody", {}, a.out_of_base.map((x) => h("tr", {}, h("td", {class: "mono"}, x.account_id), h("td", {}, x.type.replace(/_/g, " ")), h("td", {class: "n"}, money0(x.value)), h("td", {class: "sub"}, x.reason)))))) : null,
    h("p", {class: "sub"}, "Surrenderable annuity contracts: " + ((a.surrenderable_annuities || []).join(", ") || "none") + ". Moves the optimiser could name: " + (Object.entries(a.move_candidates || {}).filter(([, v]) => v.length).map(([k, v]) => k.replace(/_/g, " ") + " " + v.join("/")).join("; ") || "none") + ". " + (a.tradable_tickers || []).length + " tradable products (every one in the cost table; a ticker outside it is refused)."));
}
function resultCard(r, a) {
  const [lab, cls] = GW_STATUS[r.status] || [r.status, "info"];
  const s = r.summary, kids = [];
  kids.push(h("div", {class: "row"}, h("h2", {style: "margin:0"}, "Proposal " + (r.index + 1) + (r.label ? ": " + r.label : "")), pill(lab, cls), r.status === "ok" ? pill(r.trusted ? "trusted" : "NOT trusted", r.trusted ? "ok" : "bad") : null,
    s && r.status === "ok" ? h("span", {style: "font-size:22px;font-weight:700"}, money(s.grand_total_cost)) : null, s && r.status === "ok" && s.grand_cost_fraction_of_base != null ? h("span", {class: "sub"}, pct(100 * s.grand_cost_fraction_of_base, 3) + " of " + money0(s.base_value)) : null));
  if (r.error) {
    const codes = (S.contract && S.contract.error_codes) || {};
    kids.push(h("div", {class: "note " + (r.error.code === "solver_timeout" || r.error.code === "deadline" ? "warn" : "bad")}, h("b", {}, r.error.code), h("p", {}, r.error.message), codes[r.error.code] ? h("p", {class: "sub"}, codes[r.error.code]) : null));
  }
  (r.warnings || []).forEach((w) => kids.push(h("div", {class: "flag"}, pill(w.code.replace(/_/g, " "), "warn"), h("div", {}, w.message))));
  if (r.input_weights) kids.push(h("h3", {}, "The proposal as the engine read it"), weightBars(Object.entries(r.input_weights).map(([k, v]) => ({product: k, weight: v})).sort((x, y) => y.weight - x.weight)));
  if (s && r.status !== "infeasible") {
    kids.push(h("h3", {}, "What it costs, by kind"), costBar(s.cost_by_category, s.grand_total_cost));
    kids.push(h("dl", {class: "kv"}, h("dt", {}, "Trading and tax of the proposal"), h("dd", {}, money(s.weights_cost)), h("dt", {}, "Moves (conversion tax, exchange charges…)"), h("dd", {}, money(s.moves_cost)), h("dt", {}, "Tax in the total"), h("dd", {}, money(s.tax_total)),
      h("dt", {}, "Sold / bought"), h("dd", {}, money0(s.sold_total) + " / " + money0(s.bought_total)), h("dt", {}, "Net value after the costs"), h("dd", {}, money0(s.net_value_after_costs) + (s.kept_annuity_value ? " + " + money0(s.kept_annuity_value) + " in annuities kept outside the weights" : "")),
      s.band ? [h("dt", {}, "If the unknowns go each way"), h("dd", {}, money(s.band.min) + " to " + money(s.band.max) + (s.band.plan_flips_across_band ? " (the best plan changes inside this range)" : ""))] : null));
    const bp = Object.entries(s.non_tax_cost_by_product || {}).slice(0, 8);
    if (bp.length) kids.push(h("details", {}, h("summary", {}, "Trading and surrender costs by product"), h("table", {}, h("tbody", {}, bp.map(([k, v]) => h("tr", {}, h("td", {class: "mono"}, k), h("td", {class: "n"}, money(v))))))));
  }
  if (r.verification) {
    const v = r.verification;
    kids.push(h("div", {class: "note " + (v.ok ? "good" : "bad")}, h("b", {}, v.ok ? "Verified: " : "NOT verified: "), v.error ? v.error : (v.ok ? "all " + v.n_total + " independent checks agree" : (v.n_total - v.n_ok) + " of " + v.n_total + " checks disagree: " + (v.failed || []).join("; ")), v.what ? h("div", {class: "sub"}, v.what) : null));
  }
  const res = r.result;
  if (res && res.plan) {
    const rows = (o) => Object.entries(o || {}).filter(([, v]) => v > 0.005).sort((x, y) => y[1] - x[1]);
    kids.push(h("details", {}, h("summary", {}, "The plan: what to sell and buy"),
      h("p", {class: "sub"}, "Sales are per tax lot (account, holding, lot); purchases are per account and product. Tax is paid " + (Object.keys((res.plan.funding || {}).accounts || {}).length ? "from " + Object.entries(res.plan.funding.accounts).filter(([, v]) => v > 0.005).map(([k, v]) => k + " " + money0(v)).join(", ") : "from the sales proceeds") + "."),
      h("div", {class: "grid"}, h("div", {}, h("h3", {}, "Sell"), h("table", {}, h("tbody", {}, rows(res.plan.sells).slice(0, 25).map(([k, v]) => h("tr", {}, h("td", {class: "mono"}, k), h("td", {class: "n"}, money(v))))))),
        h("div", {}, h("h3", {}, "Buy"), h("table", {}, h("tbody", {}, rows(res.plan.buys).slice(0, 25).map(([k, v]) => h("tr", {}, h("td", {class: "mono"}, k), h("td", {class: "n"}, money(v)))))))),
      h("details", {}, h("summary", {}, "Every ledger line"), ledgerTable(((res.ledger || []).concat((res.moves || {}).ledger || [])).filter((x) => x.category !== "flag").map((x) => ({category: x.category, amount: x.amount_usd, scope: x.scope, rule: x.rule_id, basis: (x.basis || "").slice(0, 140)}))))));
    kids.push(h("h3", {}, "What was assumed (read before relying on the number)"), flagList(res.flags));
  }
  return h("div", {class: "card"}, kids);
}

/* ------------------------------------------------------------------ the optimiser-interface cases, inside the Testing tab */
async function gatewayCasesCard(box) {
  let g; try { g = await api("/api/gateway/cases"); } catch (e) { return; }
  if (!g.cases || !g.cases.length) return;
  const n = g.cases.length, ok = g.cases.filter((c) => c.ok === true).length, unrun = g.cases.filter((c) => c.ok == null).length;
  const GROUPS = {client: "The client: CI and persona", proposal: "The proposal: weights and portfolio records", options: "Options and the request envelope", moves: "Moves and annuity branches", output: "What the answer contains", loop: "The loop between the two engines"};
  box.replaceChildren(h("div", {class: "card"}, h("h2", {}, "The optimiser interface: every way the optimiser can call the engine"),
    h("p", {}, "The portfolio optimiser sends a CI and proposed weights. These cases are the calls it can make, normal, odd and wrong, each with the outcome stated in advance. Every one also has to return strict JSON, a documented error code, a reason in words, and no program trace."),
    h("div", {class: "tiles"}, tile(n, "calls tried"), tile(unrun ? "not run" : ok, unrun ? "run tools/run_gateway_cases.py" : "pass", !unrun && ok === n ? "good" : (unrun ? "" : "bad")), tile(Object.keys(GROUPS).length, "groups")),
    Object.entries(GROUPS).map(([k, t]) => {
      const cs = g.cases.filter((c) => c.group === k); if (!cs.length) return null;
      return h("details", {open: cs.some((c) => c.ok === false)}, h("summary", {}, h("b", {}, t), " · " + cs.length + " cases · " + (unrun ? "not run" : cs.filter((c) => c.ok).length + " pass")),
        h("div", {class: "tablewrap"}, h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "Id"), h("th", {}, "The call"), h("th", {}, "Result"), h("th", {}, "What must be true (and was)"))),
          h("tbody", {}, cs.map((c) => h("tr", {}, h("td", {class: "mono"}, c.id), h("td", {}, h("b", {}, c.title), h("div", {class: "sub"}, c.what)), h("td", {}, c.ok == null ? pill("not run", "warn") : c.ok ? pill("pass", "ok") : pill("FAIL", "bad"), h("div", {class: "sub"}, c.code ? "refused: " + c.code : (c.cost != null ? money(c.cost) : ""))),
            h("td", {}, (c.checks || []).filter((x) => x.kind === "expected").map((x) => h("div", {class: "sub"}, (x.ok ? "✓ " : "✗ ") + x.text)), (c.checks || []).some((x) => x.kind === "contract") ? h("div", {class: "sub"}, (c.checks.filter((x) => x.kind === "contract").every((x) => x.ok) ? "✓" : "✗") + " contract checks (strict JSON, fixed envelope, documented code, no trace)") : null)))))));
    })));
}

/* ------------------------------------------------------------------ 4. Test catalogue */
async function renderCatalogue(main) {
  main.append(h("div", {class: "card"}, h("h2", {}, "The test catalogue"), h("p", {}, "Every generalised kind of case, built by hand or from a seed. Each states what must be true BEFORE the engine ran: some cases to the exact dollar (worked by hand from the tax law and the cost table), some as a condition (for example 'nothing is sold from this account'), and the rest must at least price, pass the arithmetic proof and survive the other-plans audit. The strength of each case is shown in the table.")));
  main.append(h("div", {id: "gwcases"}));
  gatewayCasesCard($("#gwcases"));
  if (!S.cat) { try { S.cat = await api("/api/catalogue"); setChips(); } catch (e) { main.append(h("div", {class: "note bad"}, String(e))); return; } }
  if (!S.cat.built) { main.append(h("div", {class: "note warn"}, "The catalogue has not been run yet. Run  python tools/run_catalogue.py --max-accuracy  and reload. The cases it will run are listed below."), registeredTable(S.cat.registered)); return; }
  const c = S.cat, m = c.meta;
  const fresh = S.meta && S.meta.current_fingerprint === m.engine_fingerprint;
  if (!fresh) main.append(h("div", {class: "note warn"}, "This catalogue was run on a different version of the engine code than the one running now. Run it again before relying on it."));
  main.append(h("div", {class: "tiles"}, tile(m.n_cases, "cases"), tile(m.n_ok, "pass"), tile(m.n_cases - m.n_ok, "fail", m.n_cases - m.n_ok ? "bad" : "good"), tile(Object.keys(m.families).length, "families"),
    tile(c.cases.reduce((a, x) => a + (x.n_checks || 0), 0), "arithmetic checks re-done"), tile(c.cases.reduce((a, x) => a + ((x.audit && x.audit.tried) || 0), 0), "alternative plans tried"), tile(m.max_accuracy ? "yes" : "no", "maximum accuracy pass"), tile(c.cases.filter((x) => x.strength === "exact").length, "cases with an exact hand-worked dollar answer"), tile(c.cases.filter((x) => x.strength === "condition").length, "cases with a stated condition"), tile(c.cases.filter((x) => x.strength === "price_and_prove").length, "cases that must price, prove and survive the audit"), tile(c.cases.filter((x) => (x.default_gap || 0) > 0.5).length, "cases where the fast default left a saving that maximum accuracy found", c.cases.some((x) => (x.default_gap || 0) > 0.5) ? "bad" : "good")));
  main.append(h("div", {class: "card"}, h("h3", {}, "Coverage by family"),
    h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "Family"), h("th", {}, "What it covers"), h("th", {class: "n"}, "Cases"), h("th", {class: "n"}, "Pass"), h("th", {class: "n"}, "Of them, correct refusals"))),
      h("tbody", {}, Object.entries(m.families).map(([f, s]) => h("tr", {class: "clickable", onclick: () => { S.catFilter.family = f; paintCatTable(); }}, h("td", {}, h("b", {}, f)), h("td", {class: "sub"}, FAMILY_TEXT[f] || ""), h("td", {class: "n"}, s.cases), h("td", {class: "n"}, s.ok), h("td", {class: "n"}, s.refused_as_expected)))))));
  const fams = Object.keys(m.families);
  main.append(h("div", {class: "row"}, h("select", {id: "f_fam", onchange: (e) => { S.catFilter.family = e.target.value; paintCatTable(); }}, h("option", {value: ""}, "All families"), fams.map((f) => h("option", {value: f, selected: S.catFilter.family === f}, f))),
    h("select", {id: "f_st", onchange: (e) => { S.catFilter.status = e.target.value; paintCatTable(); }}, h("option", {value: ""}, "Any outcome"), h("option", {value: "fail"}, "Failing"), h("option", {value: "ok"}, "Passing"), h("option", {value: "refused"}, "Refused as expected")),
    h("input", {type: "search", placeholder: "Search titles…", "aria-label": "Search cases", oninput: (e) => { S.catFilter.q = e.target.value.toLowerCase(); paintCatTable(); }})),
    h("div", {class: "tablewrap", id: "cattable"}));
  main.append(h("div", {class: "card"}, h("h3", {}, "What this does NOT cover"), h("ul", {}, m.not_covered.map((x) => h("li", {}, x))), h("p", {class: "sub"}, "Run " + m.built_at + " on engine " + m.engine_fingerprint + " (" + m.git_head + ") in " + num(m.seconds) + " s.")));
  paintCatTable();
}
const FAMILY_TEXT = {structure: "120 seeded random-structure clients that hunt for solver misses: the same product in several accounts, fixed charges", basics: "The smallest, largest and strangest portfolios and proposals", lots: "Tax lots: gains, losses, short and long term, unknown basis, thresholds", clients: "Every one of the 54 client profiles (every state, filing status, age, income)",
  accounts: "Every account type and every way an account can be out of reach", moves: "Conversion, rollover, exchange, purchase, transfer: alone, together, refused", annuities: "Surrender by contract year, free share, bonus, variable, indexed, annuitised, unknown",
  costs: "Fund kinds, outside-firm fee, the advisory-fee clone, tiny trades", stress: "Many lots, accounts, products; concentration; a portfolio that cannot pay its tax", refusals: "Requests the engine must refuse, with a reason"};
const tile = (v, k, cls) => h("div", {class: "tile"}, h("div", {class: "v", style: cls === "bad" ? "color:var(--bad)" : cls === "good" ? "color:var(--good)" : ""}, typeof v === "number" ? num(v) : v), h("div", {class: "k"}, k));
function registeredTable(reg) {
  return h("div", {class: "tablewrap"}, h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "Id"), h("th", {}, "Family"), h("th", {}, "Case"))), h("tbody", {}, reg.map((c) => h("tr", {}, h("td", {class: "mono"}, c.id), h("td", {}, c.family), h("td", {}, c.title))))));
}
function paintCatTable() {
  const box = $("#cattable"); if (!box) return;
  const f = S.catFilter;
  const rows = S.cat.cases.filter((c) => (!f.family || c.family === f.family) && (!f.q || (c.title + " " + c.id).toLowerCase().includes(f.q)) &&
    (!f.status || (f.status === "fail" ? !c.ok : f.status === "ok" ? c.ok : c.ok && c.refusal)));
  box.replaceChildren(h("table", {}, h("thead", {}, h("tr", {}, ["Id", "Case", "Result", "Stated in advance", "Cost", "Proof", "Other plans", "Default vs max accuracy", "Seconds"].map((x, i) => h("th", {class: i > 3 ? "n" : ""}, x)))),
    h("tbody", {}, rows.map((c) => h("tr", {class: "clickable", tabindex: 0, onclick: () => openCase(c.id), onkeydown: (e) => { if (e.key === "Enter") openCase(c.id); }},
      h("td", {class: "mono"}, c.id), h("td", {}, c.title), h("td", {}, c.ok ? (c.refusal ? pill("refused, as it must be", "info") : pill("pass", "ok")) : pill("FAIL", "bad")),
      h("td", {}, c.strength === "exact" ? pill("exact $", "ok") : c.strength === "condition" ? pill("condition", "info") : pill("price + prove", "warn")), h("td", {class: "n"}, c.status === "ok" ? money(c.cost) : "—"), h("td", {class: "n"}, c.n_checks ? (c.verified ? "✓ " : "✗ ") + c.n_checks + " checks" : "—"),
      h("td", {class: "n"}, c.audit && c.audit.tried != null ? c.audit.tried + (c.audit.beaten ? " · " + c.audit.beaten + " cheaper!" : "") : "—"), h("td", {class: "n"}, c.deep && c.deep.max_accuracy_cost != null ? ((c.default_gap || 0) > 0.5 ? "missed " + money(c.default_gap) : "same") : "—"), h("td", {class: "n"}, c.seconds))))),
    rows.length ? null : h("p", {class: "sub", style: "padding:10px"}, "No case matches."));
}
async function openCase(id) {
  const d = $("#drawer"); d.hidden = false; d.replaceChildren(h("p", {}, h("span", {class: "spin"}), "loading…"));
  let c; try { c = await api("/api/catalogue/case?id=" + encodeURIComponent(id)); } catch (e) { d.replaceChildren(h("div", {class: "note bad"}, String(e))); return; }
  const b0 = (c.branches || [])[0] || {};
  d.replaceChildren(h("button", {class: "close", onclick: () => { d.hidden = true; }}, "Close"), h("h2", {style: "margin-top:0"}, c.id + " · " + c.title),
    h("p", {}, c.ok ? pill("pass", "ok") : pill("FAIL", "bad"), " ", c.tags && c.tags.length ? c.tags.join(", ") : ""),
    h("p", {}, h("b", {}, "What it tests: "), c.what), h("p", {}, h("b", {}, "Why it could go wrong: "), c.why),
    c.failures && c.failures.length ? h("div", {class: "note bad"}, h("b", {}, "What failed"), h("ul", {}, c.failures.map((x) => h("li", {}, x)))) : null,
    c.notes && c.notes.length ? h("div", {class: "note warn"}, h("b", {}, "Worth knowing"), h("ul", {}, c.notes.map((x) => h("li", {}, x)))) : null,
    h("h3", {}, "Stated in advance, and what happened"), h("ul", {}, (c.expectations || []).map((e) => h("li", {}, (e.ok ? "✓ " : "✗ ") + e.text))),
    (c.branches || []).map((b) => h("div", {class: "card"}, h("h3", {}, "Annuity branch: " + b.annuity), b.status === "ok" ? h("div", {},
      h("dl", {class: "kv"}, h("dt", {}, "Total cost"), h("dd", {}, h("b", {}, money(b.grand_total_cost)), " (" + pct(b.cost_pct, 3) + " of the base; trading and tax " + money(b.weights_stage_cost) + ", moves " + money(b.moves_cost) + ")"), h("dt", {}, "Time"), h("dd", {}, b.seconds + " s")),
      costBar(b.categories, b.grand_total_cost),
      h("details", {}, h("summary", {}, "Plan"), h("p", {}, "Biggest sales: " + (b.sells || []).slice(0, 6).map((x) => x.lot + " " + money0(x.usd)).join(", ")), h("p", {}, "Biggest purchases: " + (b.buys || []).slice(0, 6).map((x) => x.cell + " " + money0(x.usd)).join(", ")),
        b.tax_paid_from && Object.keys(b.tax_paid_from).length ? h("p", {}, "Tax paid from: " + Object.entries(b.tax_paid_from).map(([k, v]) => k + " " + money0(v)).join(", ")) : null),
      h("details", {}, h("summary", {}, "What was assumed (" + (b.n_flags || 0) + ")"), flagList(b.flags)),
      b.verification ? h("details", {open: !b.verification.ok}, h("summary", {}, "Proof: " + b.verification.n_ok + " of " + b.verification.n_total + " arithmetic checks agree"), renderChecks(b.verification.checks)) : null,
      b.audit ? h("p", {}, h("b", {}, "Other plans: "), b.audit.tried + " feasible alternatives priced the same way; " + (b.audit.beaten ? b.audit.beaten + " were cheaper (a miss)" : "none was cheaper")) : null,
      b.deep ? h("p", {}, h("b", {}, "Maximum accuracy: "), b.deep.max_accuracy_cost != null ? money(b.deep.max_accuracy_cost) + " in " + b.deep.seconds + " s; the normal answer " + (b.deep.gain_vs_default > 0.5 ? "MISSED " + money(b.deep.gain_vs_default) : "missed nothing") : b.deep.error) : null) :
      h("div", {class: "note " + (c.ok ? "" : "bad")}, h("b", {}, "Answer: " + (b.status || "—") + ". "), b.reason || "", (b.move_errors || []).length ? h("ul", {}, b.move_errors.map((e) => h("li", {}, e))) : null))),
    h("button", {class: "primary", onclick: () => { d.hidden = true; showTab("live"); setTimeout(() => { $("#casepick").value = c.id; startRun({case_id: c.id}); }, 50); }}, "Run this case live"));
  d.focus();
}

/* ------------------------------------------------------------------ 5. Generated clients */
async function renderGenerated(main) {
  main.append(h("div", {class: "card"}, h("h2", {}, "Generated clients"), h("p", {}, "Clients made by the optimiser team's generator, each with several proposals, priced and checked by the engine. They show how the engine behaves on the kind of case the optimiser will actually send. The hand-built cases (Test catalogue) show what it does on each situation one at a time.")));
  if (!S.rows) { try { S.rows = await api("/api/rows"); } catch (e) { main.append(h("div", {class: "note bad"}, String(e))); return; } }
  const rows = S.rows;
  if (!rows.length) { main.append(h("div", {class: "note warn"}, "No saved run of generated clients yet. Build one with  python dashboard/build.py  (it needs free memory; see the deployment notes) or use the Live run to make new random clients one at a time.")); return; }
  const ok = rows.filter((r) => r.status === "ok");
  const stale = S.meta && S.meta.meta && S.meta.meta.engine_fingerprint !== S.meta.current_fingerprint;
  if (stale) main.append(h("div", {class: "note warn"}, "This saved run was priced by an EARLIER version of the engine (before the final data bundle). Its numbers are history. Rebuild before relying on them; the Live run always uses the current engine."));
  const costs = ok.map((r) => r.cost_pct_of_base).filter((x) => x != null).sort((a, b) => a - b);
  const med = costs.length ? costs[Math.floor(costs.length / 2)] : null;
  main.append(h("div", {class: "tiles"}, tile(rows.length, "proposals priced"), tile(ok.length, "with a cost"), tile(med == null ? "—" : pct(100 * med, 3), "median cost, % of base"), tile(rows.filter((r) => r.priced_faithfully).length, "priced for the whole proposal")));
  const byBand = {};
  ok.forEach((r) => { const k = r.cost_pct_of_base < 0 ? "negative (tax saving)" : r.cost_pct_of_base < 0.001 ? "under 0.1%" : r.cost_pct_of_base < 0.005 ? "0.1% – 0.5%" : r.cost_pct_of_base < 0.02 ? "0.5% – 2%" : r.cost_pct_of_base < 0.05 ? "2% – 5%" : "over 5%"; byBand[k] = (byBand[k] || 0) + 1; });
  const order = ["negative (tax saving)", "under 0.1%", "0.1% – 0.5%", "0.5% – 2%", "2% – 5%", "over 5%"];
  const mx = Math.max(...Object.values(byBand), 1);
  main.append(h("div", {class: "card"}, h("h3", {}, "How much do transitions cost?"), order.map((k) => h("div", {class: "wbar", style: "grid-template-columns:170px 1fr 52px"}, h("span", {}, k), h("span", {class: "tt"}, h("div", {class: "t", style: `width:${100 * (byBand[k] || 0) / mx}%`})), h("span", {class: "n"}, byBand[k] || 0)))));
  main.append(h("div", {class: "tablewrap"}, h("table", {}, h("thead", {}, h("tr", {}, ["Row", "Kind", "Result", "Cost", "% of base", "Seconds"].map((x, i) => h("th", {class: i > 2 ? "n" : ""}, x)))),
    h("tbody", {}, rows.slice(0, 400).map((r) => h("tr", {}, h("td", {class: "mono"}, r.row_id), h("td", {}, r.pi_kind || r.source), h("td", {}, r.status === "ok" ? pill("priced", "ok") : pill(r.status, "warn")), h("td", {class: "n"}, r.status === "ok" ? money(r.grand_total_cost) : "—"),
      h("td", {class: "n"}, r.status === "ok" ? pct(100 * r.cost_pct_of_base, 3) : "—"), h("td", {class: "n"}, r.secs != null ? r.secs : "")))))), rows.length > 400 ? h("p", {class: "sub"}, "First 400 of " + rows.length + " rows.") : null);
}

/* ------------------------------------------------------------------ 6. Limits */
function renderLimits(main) {
  main.append(h("div", {class: "card"}, h("h2", {}, "What this engine does not claim"), h("p", {class: "sub"}, "Every item here is a decision or a boundary, stated so nobody over-trusts a number."),
    h("dl", {class: "glos"}, LIMITS.map(([t, d]) => [h("dt", {}, t), h("dd", {}, d)]))),
    h("div", {class: "card"}, h("h2", {}, "The data behind it"), h("p", {}, "Costs, asset facts, annuity catalogue, personas, the client-record schema and the tax parameters are the team's FINAL bundles of 15 Nov 2026 (every file checked against its manifest). Federal tax parameters were compared one by one with the final tax bundle: all agree except two filing-status edge cases, kept as the statute has them. The state file takes the tax team's values and fills the gaps the final bundle covers; disagreements are listed, not applied."),
      h("p", {}, "Where to read more: reference/FINAL_BUNDLE_SOURCE.md, reference/state/BUNDLE_DIFFERENCES.md, docs/01_DECISIONS.md, docs/04_LIMITATIONS.md.")));
}

/* ------------------------------------------------------------------ start */
(async function init() {
  const th = localStorage.getItem("theme"); if (th) document.documentElement.dataset.theme = th;
  $("#theme").onclick = () => { const d = document.documentElement.dataset.theme === "dark" ? "light" : "dark"; document.documentElement.dataset.theme = d; try { localStorage.setItem("theme", d); } catch (e) { /* private window */ } };
  document.querySelectorAll("#tabs button").forEach((b) => b.addEventListener("click", () => showTab(b.dataset.tab)));
  try { S.meta = await api("/api/meta"); } catch (e) { /* no saved run */ }
  try { S.cat = await api("/api/catalogue"); } catch (e) { /* no catalogue */ }
  setChips();
  const t = location.hash.replace("#", ""); S.tab = ["guide", "live", "optimiser", "catalogue", "generated", "limits"].includes(t) ? t : "guide";
  showTab(S.tab);
})();

// A real-browser check of the dashboard: starts headless Chrome / Edge, opens every tab, clicks through the optimiser tab (load an example, price it, describe it, send a bad request),
// fails on any uncaught page error or console error, and saves screenshots.
//   node tools/browser_check.mjs http://127.0.0.1:8765 [screenshot-folder] [path-to-chrome]
// Needs Node 22 (global WebSocket) and a Chromium browser. Exit code 0 = every step passed.
import { spawn } from "node:child_process";
import { mkdtempSync, writeFileSync, mkdirSync, existsSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const base = process.argv[2] || "http://127.0.0.1:8765";
const shots = process.argv[3] || join(tmpdir(), "transition_shots");
const candidates = [process.argv[4], "C:/Program Files/Google/Chrome/Application/chrome.exe", "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe", "/usr/bin/google-chrome", "/usr/bin/chromium"].filter(Boolean);
const exe = candidates.find((p) => existsSync(p));
if (!exe) { console.error("no Chrome / Edge / Chromium found"); process.exit(2); }
mkdirSync(shots, { recursive: true });
const port = 9300 + Math.floor(Math.random() * 500);
const profile = mkdtempSync(join(tmpdir(), "tb-"));
const chrome = spawn(exe, ["--headless=new", "--disable-gpu", "--no-first-run", `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`, "--window-size=1280,1800", "about:blank"], { stdio: "ignore" });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const fails = [];
let passed = 0;
const ok = (name, cond, extra = "") => { if (cond) { passed++; console.log("  ok    " + name); } else { fails.push(name); console.log("  FAIL  " + name + " " + extra); } };

async function main() {
  let targets;
  for (let i = 0; i < 60; i++) { try { targets = await (await fetch(`http://127.0.0.1:${port}/json`)).json(); if (targets.length) break; } catch (e) { /* not up yet */ } await sleep(250); }
  const page = targets.find((t) => t.type === "page");
  const ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((r) => (ws.onopen = r));
  let id = 0; const pending = new Map(); const errors = [];
  ws.onmessage = (m) => {
    const d = JSON.parse(m.data);
    if (d.id && pending.has(d.id)) { pending.get(d.id)(d); pending.delete(d.id); }
    else if (d.method === "Runtime.exceptionThrown") errors.push("exception: " + (d.params.exceptionDetails.exception?.description || d.params.exceptionDetails.text));
    else if (d.method === "Runtime.consoleAPICalled" && d.params.type === "error") errors.push("console.error: " + d.params.args.map((a) => a.value || a.description).join(" "));
    else if (d.method === "Log.entryAdded" && d.params.entry.level === "error" && !/favicon/.test(d.params.entry.url || "")) errors.push("log: " + d.params.entry.text + " " + (d.params.entry.url || ""));
  };
  const send = (method, params = {}) => new Promise((r) => { const i = ++id; pending.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
  const ev = async (js) => { const r = await send("Runtime.evaluate", { expression: js, awaitPromise: true, returnByValue: true }); if (r.result.exceptionDetails) throw new Error(JSON.stringify(r.result.exceptionDetails).slice(0, 300)); return r.result.result.value; };
  const shot = async (name) => { const r = await send("Page.captureScreenshot", { format: "png", captureBeyondViewport: true }); writeFileSync(join(shots, name + ".png"), Buffer.from(r.result.data, "base64")); };
  const waitFor = async (js, ms = 120000) => { const t0 = Date.now(); while (Date.now() - t0 < ms) { if (await ev(js)) return true; await sleep(300); } return false; };
  await send("Runtime.enable"); await send("Log.enable"); await send("Page.enable");
  await send("Page.navigate", { url: base + "/" });
  ok("the page loads", await waitFor("document.querySelectorAll('#tabs button').length === 6", 30000));
  for (const t of ["guide", "live", "optimiser", "catalogue", "generated", "limits"]) {
    await ev(`document.querySelector('#tabs button[data-tab=${t}]').click()`);
    ok("tab " + t + " renders", await waitFor("document.querySelector('#main').children.length > 0", 8000));          // the optimiser and catalogue tabs fetch before they draw
    await shot("tab_" + t);
  }
  // the optimiser tab, as the optimiser would use it
  await ev("document.querySelector('#tabs button[data-tab=optimiser]').click()");
  await sleep(600);
  await ev("[...document.querySelectorAll('button')].find((b) => /minimal example/.test(b.textContent)).click()");
  ok("the minimal example loads into the box", await waitFor("document.querySelector('#req') && document.querySelector('#req').value.length > 500", 20000));
  await ev("document.querySelector('#q_go').click()");
  ok("an exact answer comes back", await waitFor("/Proposal 1/.test(document.querySelector('#optout').textContent) && /Verified/.test(document.querySelector('#optout').textContent)", 180000));
  const txt = await ev("document.querySelector('#optout').textContent");
  ok("the answer shows a dollar cost and 'trusted'", /\$[\d,]+\.\d\d/.test(txt) && /trusted/.test(txt));
  ok("the answer shows what was assumed", /What was assumed/.test(txt));
  await shot("optimiser_answer");
  await ev("[...document.querySelectorAll('button')].find((b) => /Describe the client/.test(b.textContent)).click()");
  ok("describe shows the weight base", await waitFor("/weight base/i.test(document.querySelector('#optout').textContent)", 120000));
  await shot("optimiser_describe");
  await ev("document.querySelector('#req').value = '{\"ci\": {}}'; document.querySelector('#q_go').click()");
  ok("a bad request is refused with a code and a reason", await waitFor("/Refused: (ci_invalid|persona_missing)/.test(document.querySelector('#optout').textContent)", 60000));
  await ev("document.querySelector('#req').value = '{not json'; document.querySelector('#q_go').click()");
  ok("invalid JSON is caught in the page", await waitFor("/not valid JSON/.test(document.querySelector('#optout').textContent)", 5000));
  await ev("[...document.querySelectorAll('button')].find((b) => /full example/.test(b.textContent)).click()");
  await sleep(500);
  await ev("document.querySelector('#q_go').click()");
  ok("the full example (3 proposals, a Roth conversion) is priced", await waitFor("/Proposal 3/.test(document.querySelector('#optout').textContent)", 240000));
  await shot("optimiser_full");
  // the testing tab lists the interface cases
  await ev("document.querySelector('#tabs button[data-tab=catalogue]').click()");
  ok("the Test tab lists the optimiser-interface cases", await waitFor("/every way the optimiser can call the engine/.test(document.querySelector('#main').textContent)", 20000));
  await shot("catalogue_gateway");
  ok("no uncaught page error and no console error", errors.length === 0, JSON.stringify(errors.slice(0, 4)));
  ws.close();
}
try { await main(); } catch (e) { fails.push("crashed: " + e.message); console.log("  FAIL  crashed: " + e.message); }
chrome.kill();
console.log(`\n${passed} steps passed, ${fails.length} failed. Screenshots in ${shots}`);
process.exit(fails.length ? 1 : 0);

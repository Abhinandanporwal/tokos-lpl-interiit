/* A25: does the app still send the persona's STATED withdrawal rate?
 *
 *   npx tsx scripts/check-a25.ts <pack dir with CPnn subfolders>
 *
 * Loads each pack persona through the real upload parser, then asks
 * `personaToSend` for the record it would post, and compares the rate in it
 * against the rate the file states. Before the fix this printed need/wealth
 * for every client; CP30 came out at 35.27% against a stated 3.50%.
 *
 * Also checks the edit path still derives, which is the half that must NOT
 * change: an advisor who retypes the need has to get a rate that matches it.
 */
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { parsePersonaJson, personaToSend, saveRecord } from "../src/lib/store";

const PACK = process.argv[2];
if (!PACK) throw new Error("pass the pack directory");

const pct = (v: unknown) =>
  typeof v === "number" ? `${(v * 100).toFixed(2)}%` : String(v);

const at = (o: unknown, p: string): unknown => {
  let n: unknown = o;
  for (const k of p.split(".")) {
    if (typeof n !== "object" || n === null) return undefined;
    n = (n as Record<string, unknown>)[k];
  }
  return n;
};

let pass = 0;
let fail = 0;
const rows: string[] = [];

for (const client of readdirSync(PACK).filter((d) => /^CP\d+$/.test(d))) {
  const f = join(PACK, client, `${client}_persona.json`);
  let text: string;
  try {
    text = readFileSync(f, "utf8");
  } catch {
    continue;
  }
  const raw = JSON.parse(text) as Record<string, unknown>;

  const parsed = parsePersonaJson(text);
  if (!parsed.ok) {
    rows.push(`${client}  REFUSED: ${parsed.errors.join("; ")}`);
    fail++;
    continue;
  }

  saveRecord(parsed.raw);
  const sent = personaToSend(parsed.draft);

  const stated = at(raw, "retirement.withdrawal_rate");
  const sentRate = at(sent, "retirement.withdrawal_rate");
  const statedNeed = at(raw, "retirement.income_need.annual_amount");
  const sentNeed = at(sent, "retirement.income_need.annual_amount");

  const rateOk = stated === sentRate;
  const needOk = statedNeed === sentNeed;
  if (rateOk && needOk) pass++;
  else fail++;

  rows.push(
    `${client}  stated ${pct(stated).padStart(7)} -> sent ${pct(sentRate).padStart(7)}` +
      `  ${rateOk ? "ok " : "** RATE CHANGED **"}` +
      `   need ${String(statedNeed).padStart(9)} -> ${String(sentNeed).padStart(9)}` +
      ` ${needOk ? "ok" : "** NEED CHANGED **"}`,
  );
}

console.log(rows.join("\n"));
console.log(`\nuntouched upload: ${pass} pass, ${fail} fail`);

/* The other half: once the advisor edits the need, the rate MUST follow it,
   or the form would show one client and send another. */
const first = readdirSync(PACK).filter((d) => /^CP\d+$/.test(d))[0];
const firstText = readFileSync(join(PACK, first, `${first}_persona.json`), "utf8");
const p = parsePersonaJson(firstText);
if (p.ok) {
  saveRecord(p.raw);
  const wealth = Number(p.draft.investable_wealth);
  const edited = { ...p.draft, income_need: String(Math.round(wealth * 0.05)) };
  const sent = personaToSend(edited);
  const r = at(sent, "retirement.withdrawal_rate") as number;
  // The need is written as whole dollars, so the rate it implies cannot be
  // exactly 5%: 5019 of 100389 is 4.99955%. A tolerance below that rounding
  // would fail a derivation that is in fact correct.
  const ok = Math.abs(r - 0.05) < 1e-4;
  console.log(
    `\nedited need (5% of ${wealth}) -> rate ${pct(r)}  ${ok ? "ok, derivation still applies" : "** DERIVATION BROKEN **"}`,
  );
  if (!ok) process.exitCode = 1;
}
if (fail) process.exitCode = 1;

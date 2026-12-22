/* A18: is a rate the engine would refuse caught before the run starts?
 *
 *   node_modules/.bin/jiti scripts/check-a18.ts <pack dir>
 *
 * The trap this guards against: CP09 derives 147% and CP25 317% from their
 * spending need, but after the A25 fix neither is SENT -- their stated 4% is.
 * So the guard must let them through. It must still stop a rate that really
 * would reach the engine above 1, which is the hand-entered / edited case.
 */
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import {
  parsePersonaJson, rateToSend, saveRecord, spendingPlan,
} from "../src/lib/store";

const PACK = process.argv[2];
if (!PACK) throw new Error("pass the pack directory");

const pct = (v: number | null) => (v === null ? "n/a" : `${(v * 100).toFixed(2)}%`);
let bad = 0;

console.log("client   derived    sent    blocked?  (derived is what the OLD code sent)");
for (const c of readdirSync(PACK).filter((d) => /^CP\d+$/.test(d))) {
  const text = readFileSync(join(PACK, c, `${c}_persona.json`), "utf8");
  const p = parsePersonaJson(text);
  if (!p.ok) continue;
  saveRecord(p.raw);

  const derived = spendingPlan(p.draft).rate;
  const sent = rateToSend(p.draft);
  const blocked = sent !== null && sent > 1;

  // Nothing that arrives untouched should be blocked any more.
  if (blocked) bad++;
  const flag = derived !== null && derived > 1 ? "  <- old code would have been refused by the engine" : "";
  console.log(
    `${c}    ${pct(derived).padStart(8)} ${pct(sent).padStart(8)}   ${blocked ? "BLOCKED" : "ok     "}${flag}`,
  );
}

/* The other half: a hand-edited need above the portfolio must still block. */
const first = readdirSync(PACK).filter((d) => /^CP\d+$/.test(d))[0];
const p = parsePersonaJson(readFileSync(join(PACK, first, `${first}_persona.json`), "utf8"));
if (p.ok) {
  saveRecord(p.raw);
  const wealth = Number(p.draft.investable_wealth);
  const edited = { ...p.draft, income_need: String(Math.round(wealth * 1.5)) };
  const sent = rateToSend(edited);
  const blocks = sent !== null && sent > 1;
  console.log(`\nedited need to 150% of the portfolio -> sent ${pct(sent)}  ` +
    (blocks ? "BLOCKED, correct" : "** NOT BLOCKED -- the guard is dead **"));
  if (!blocks) bad++;
}

console.log(bad === 0 ? "\nA18 ok" : `\n${bad} problem(s)`);
if (bad) process.exitCode = 1;

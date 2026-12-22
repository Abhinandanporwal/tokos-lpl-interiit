"use client";

/* ---------------------------------------------------------------------------
   Step 3 -- the proposed portfolio, in the Tokos intake design.

   Laid out as proposed.html draws it: the forest hero, then a two-column grid
   with numbered white panels on the left and a sticky summary aside on the
   right that re-reads itself on every keystroke.

   What the page MEANS is unchanged. The reference's editor is a "moves" model
   -- one card per current holding, pick keep / switch / Roth / sell. Ours is a
   whole proposed portfolio in the same shape as the current one, because that
   is what `_pi_schema()` validates and what the engine scores. Porting the
   moves model would have meant sending the engine something it does not
   accept, so the design is the reference's and the record stays ours.
--------------------------------------------------------------------------- */

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  IntakeShell, Hero, HeroNote, GhostButton, Grid, Col, Panel, PANEL,
  ActionBar, BarButton, T, Inset, Callout, Tile, Tag, Seg, Fields, Field, Inp, MIX,
} from "@/components/intake";
import { PersonaStrip } from "@/components/Editorial";
import { AccountsEditor } from "@/components/AccountsEditor";
import { RunOverlay } from "@/components/RunOverlay";
import { Lasts } from "@/components/Lasts";
import { startRun } from "@/lib/api";
import {
  type CiAccount, loadCi, loadCiRecord, ciTotals, usdShort, checkCi, parseCiJson,
  recompute, embeddedGain, excludedValue,
} from "@/lib/ci-store";
import { SLEEVES, type Sleeve, allocationOf } from "@/lib/sleeves";
import { type Proposal, newProposal, savePi, loadPi } from "@/lib/pi-store";
import { today } from "@/lib/dates";
import { lab } from "@/lib/labels";
import {
  type Draft, loadDraft, personaFacts, personaDerived, personaToSend,
  draftForEngine,
} from "@/lib/store";

const money = (v: number) => `$${Math.abs(Math.round(v)).toLocaleString("en-US")}`;
const num = (v: string | null | undefined) =>
  v === null || v === undefined ? 0 : Number(String(v).replace(/[^0-9.-]/g, "")) || 0;

/** Sleeve colours, fixed by position so a sleeve is the same hue in both bars.
 *  Keyed off the bar and the legend alike, which is the only way the two bars
 *  can be read against each other. */
const sleeveColour = (s: Sleeve) => MIX[SLEEVES.indexOf(s) % MIX.length];

type Change = { id: string; name: string; from: number; to: number; kind: "added" | "removed" | "resized" };

/** What the proposal does to the current portfolio, holding by holding.
 *
 *  Copying the current investment preserves `holding_id`, so the two records
 *  can be matched on it: the same id at a different value is a resize, an id
 *  only on one side is an add or a drop. Nothing is inferred from names.
 *
 *  "Moved" is the larger of what left and what arrived. Where the two totals
 *  agree those are equal and it is exactly the money that changed position;
 *  where they do not -- a holding sold out of the portfolio entirely -- taking
 *  the larger side still counts the trade, which the sum of increases alone
 *  would report as nothing moving. */
function diffOf(ci: CiAccount[], pi: CiAccount[]) {
  const flat = (as: CiAccount[]) => {
    const m = new Map<string, { name: string; value: number }>();
    for (const a of as) {
      for (const h of a.holdings ?? []) {
        const fromLots = (h.lots ?? []).reduce((t, l) => t + num(l.market_value), 0);
        const prev = m.get(h.holding_id);
        m.set(h.holding_id, {
          name: h.holding_name || "Unnamed holding",
          value: (prev?.value ?? 0) + (fromLots || num(h.market_value)),
        });
      }
    }
    return m;
  };

  const a = flat(ci);
  const b = flat(pi);
  const changes: Change[] = [];
  let bought = 0;
  let sold = 0;

  for (const id of new Set([...a.keys(), ...b.keys()])) {
    const from = a.get(id)?.value ?? 0;
    const to = b.get(id)?.value ?? 0;
    if (to > from) bought += to - from;
    else sold += from - to;
    if (Math.abs(to - from) <= 1) continue;
    changes.push({
      id,
      name: (b.get(id) ?? a.get(id))!.name,
      from,
      to,
      kind: !a.has(id) ? "added" : !b.has(id) ? "removed" : "resized",
    });
  }

  changes.sort((x, y) => Math.abs(y.to - y.from) - Math.abs(x.to - x.from));
  return { changes, moved: Math.max(bought, sold), currentHoldings: a.size };
}

export default function ProposalsPage() {
  const [mode, setMode] = useState<"add" | "skip">("add");
  const [ci, setCi] = useState<CiAccount[]>([]);
  const [proposals, setProposals] = useState<Proposal[]>([newProposal("Advisor proposal")]);
  const [active, setActive] = useState(0);
  const [piErrors, setPiErrors] = useState<string[]>([]);
  const [running, setRunning] = useState(false);
  const [runId, setRunId] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  const [startError, setStartError] = useState<string | null>(null);
  const [touchedName, setTouchedName] = useState(false);
  const router = useRouter();
  const piFile = useRef<HTMLInputElement>(null);

  const [persona, setPersona] = useState<Draft | null | undefined>(undefined);
  useEffect(() => {
    setPersona(loadDraft());
    setCi(loadCi() ?? []);
    const saved = loadPi();
    if (saved?.length) setProposals(saved);
  }, []);
  if (persona === undefined) return null;
  if (persona === null) return <Locked />;

  const proposal = proposals[active] ?? proposals[0];
  const piAccounts = proposal?.accounts ?? [];
  const valuationDate = today();

  // A PI is a CI-shaped record, so it is held to the same rules.
  const problems = mode === "add" ? checkCi(piAccounts, valuationDate, persona.filing_status) : [];
  const piTotal = ciTotals(piAccounts);
  const ciTotal = ciTotals(ci);

  const gain = embeddedGain(ci, valuationDate);
  const curAlloc = allocationOf(ci);
  const proAlloc = allocationOf(piAccounts);
  const diff = diffOf(ci, piAccounts);
  const nameMissing = !proposal?.label?.trim();

  // Every bucket present, not the three headline ones. A non-qualified annuity
  // sits in a fourth, `after_tax_deferred_growth`, which is a different tax
  // treatment and a different answer.
  const byBucket = (() => {
    const order = ["taxable", "tax_deferred", "tax_free", "after_tax_deferred_growth"];
    const sums = new Map<string, number>();
    for (const a of ci) sums.set(a.tax_bucket, (sums.get(a.tax_bucket) ?? 0) + num(a.value));
    const keys = [...sums.keys()].sort(
      (x, y) => (order.indexOf(x) + 1 || 99) - (order.indexOf(y) + 1 || 99),
    );
    return keys.map((k, i): [string, number, string] => [
      lab("tax_bucket", k), sums.get(k) ?? 0, MIX[i % MIX.length],
    ]);
  })();

  /* Written to step memory as it is edited. savePi() used to run only when
     the analysis was started, so going back to the portfolio step and
     returning lost every proposal typed in between. */
  const keep = (next: Proposal[]) => { setProposals(next); savePi(next); return next; };

  /* WEB-05, for proposals. An untouched upload is sent whole; the moment the
     table is edited the record is dropped and the accounts become the truth,
     because the two would otherwise disagree and only one of them is what the
     advisor can see. `record` therefore clears on every patch that does not
     set it -- the same rule `saveCiRecord(null)` applies to the current
     portfolio on the previous step. */
  const upd = (patch: Partial<Proposal>) =>
    keep(proposals.map((x, j) => (
      j === active ? { ...x, record: null, ...patch } : x)));

  const copyFromCi = () => {
    // Deep copy so editing the proposal never touches the current investment.
    upd({ accounts: recompute(JSON.parse(JSON.stringify(ci)) as CiAccount[]) });
    setPiErrors([]);
  };

  const onPiFile = async (f: File) => {
    // A proposal is a target portfolio: its new buys carry no tax lot.
    const r = parseCiJson(await f.text(), { newBuyLots: true });
    if (!r.ok) { setPiErrors(r.errors); return; }
    // `record` rides along so an untouched upload reaches the engines whole.
    upd({ accounts: r.accounts, record: r.raw, label: proposal.label?.trim() || f.name });
    setPiErrors([]);
  };

  const runAnalysis = async () => {
    const pis = mode === "add" ? proposals : [];
    savePi(pis);
    /* Every exit from here now says something. The loader goes up first and
       the error states are set before it comes down, so the button is never
       pressed to no visible effect -- which is what a missing session or an
       unchecked portfolio used to do. */
    setStartError(null);
    setStarting(true);
    try {
      const draft = loadDraft();
      const accounts = loadCi();
      /* Step memory now survives reloads and new tabs (see lib/mem.ts), so
         the usual cause of this is no longer a lost tab -- it is a step that
         was never completed, or a different browser profile. It is still
         per ORIGIN, so localhost and 127.0.0.1 do not share it. Steps 1 and 2
         are gated on the persona; the portfolio is not, so this used to
         `return` with no request, no error and no spinner. */
      if (!draft || !accounts || accounts.length === 0) {
        const missing = !draft && (!accounts || accounts.length === 0)
          ? "the client and portfolio from steps 1 and 2 are"
          : !draft ? "the client from step 1 is" : "the portfolio from step 2 is";
        setStartError(
          `${missing} missing. Your work is saved in this browser and survives a `
          + "reload, so this usually means the step was not finished, or that this "
          + "is a different browser, profile, or address (localhost and 127.0.0.1 "
          + "are kept separately). Open step 1 to check.",
        );
        return;
      }

      /* Step 2 blocks Continue on these rules, but step 3 is reachable by a
         typed URL or Back/Forward after an edit, and nothing re-checks the CI
         here. The engine applies the SAME rules a few seconds into the run, so
         without this the click buys a started run that fails with
         `input_invalid` ("basis is an account fact outside a taxable account")
         and a minute of the advisor's attention. Say it before sending. */
      const ciProblems = checkCi(accounts, valuationDate, draft.filing_status);
      if (ciProblems.length > 0) {
        setStartError(
          `the current portfolio breaks ${ciProblems.length} rule`
          + `${ciProblems.length > 1 ? "s" : ""} the engine would reject: ${ciProblems[0]}`
          + `${ciProblems.length > 1 ? ` (and ${ciProblems.length - 1} more)` : ""}`
          + ", fix it in step 2.",
        );
        return;
      }

      // The server turns the form's answers into schema-valid documents; the
      // browser holds neither schema. WEB-04/05: an untouched upload travels
      // whole, edited portfolios fall back to the table.
      const run = await startRun({
        // `draftForEngine`, not the raw draft: the server requires a spending
        // need, and a rate-mode client leaves that field blank by design.
        persona: personaToSend(draft) ?? draftForEngine(draft),
        accounts,
        ci: loadCiRecord() ?? undefined,
        excluded_value: excludedValue(),
        proposals: pis.map((p) => ({
          label: p.label,
          accounts: p.accounts,
          // Only an untouched upload carries one; the server falls back to
          // `accounts` when it is absent, exactly as it does for `ci`.
          ...(p.record ? { record: p.record } : {}),
        })),
        // The spending question the advisor answered, carried through to the
        // engine so the figure they typed is the figure that is spent. Both
        // numbers are still in the persona -- the schema requires both -- but
        // only the one named here is read (RE-172).
        spending_mode:
          draft.spending_mode === "rate" ? "withdrawal_rate" : "income_need",
      });
      setRunId(run.run_id);
      setRunning(true);
    } catch (e) {
      setStartError(e instanceof Error ? e.message : "could not reach the engine");
    } finally {
      setStarting(false);
    }
  };

  const blocked = mode === "add" && (problems.length > 0 || nameMissing);

  return (
    <IntakeShell step={3}>
      <Hero
        step="Step 3 of 3"
        chip="Proposed portfolio"
        title={<>What is being<br />proposed?</>}
        lede={<>
          Enter the switch as it was pitched. Tokos prices the taxes and charges,
          projects both portfolios and builds its own recommendation alongside.
        </>}
        side={
          <HeroNote action={<GhostButton onClick={copyFromCi}>Copy current</GhostButton>}>
            {ci.length === 0
              ? <>No current portfolio on file yet, <b>add it on step 2</b> so there is something to propose against.</>
              : <>Fastest start: copy the <b>{usdShort(ciTotal.total)}</b> the client already
                 holds, then change only what the proposal changes.</>}
          </HeroNote>
        }
      />

      {/* `stack`: there is no aside any more, so the second column would be
          300px of nothing holding the panels to 1.6fr of the width. */}
      <Grid stack>
        <Col>
          {/* ============ 01 WHAT THE CLIENT HOLDS TODAY ============
              First, not last. This was the third panel, under a title that
              only makes sense once a proposal exists -- "what it has to beat"
              asks the reader to hold a comparison in mind before they have
              been shown either side of it. The existing portfolio is the
              thing every later number is measured against, and whether it
              already does the job decides whether the rest of the page is
              worth filling in at all. So it reads first. */}
          <Panel
            n="01"
            title="What the client holds today"
            sub="The portfolio the client already owns, what a sale would have to work around, and whether staying put already does the job. Everything proposed below is measured against it."
          >
            <PersonaStrip
              className="wp-persona"
              id={persona.date_of_birth ? "Client" : "Draft"}
              facts={personaFacts(persona)}
              derived={personaDerived(persona)}
              editHref="/client/"
            />
            <PersonaStrip
              className="wp-persona"
              label="Current investment"
              id={usdShort(ciTotal.total)}
              derivedLabel="+ account detail"
              editHref="/portfolio/"
              facts={[
                ["accounts", String(ciTotal.accounts)],
                ["holdings", String(ciTotal.holdings)],
                ["taxable", usdShort(ciTotal.taxable)],
                ["deferred", usdShort(ciTotal.deferred)],
                ["roth", usdShort(ciTotal.roth)],
                ["unknowns", String(ciTotal.unknowns)],
              ]}
              derived={ci.map((a): [string, string] => [
                [lab("account_type", a.account_type), a.account_id].filter(Boolean).join(" "),
                money(num(a.value)),
              ])}
            />

            {/* What the portfolio already holds in unrealised gain -- NOT what
                moving costs. Turning a gain into a tax bill needs rates,
                brackets, the client's other income, surrender schedules and the
                order the lots are sold in. The engine does exactly that during
                the run, to the cent. An estimate here would be a second tax
                model, disagreeing with the one that actually decides. */}
            <Inset label="WHAT THE PORTFOLIO ALREADY HOLDS IN GAIN" note="what any sale has to work around">
              <div style={{ display: "grid", gridTemplateColumns: "minmax(0,1fr) minmax(0,1.1fr)", gap: "clamp(20px,3vw,40px)", alignItems: "start" }}>
                <div>
                  <p style={{
                    margin: 0, fontSize: "clamp(36px,3.6vw,52px)", fontWeight: 850,
                    letterSpacing: "-.035em", lineHeight: 1, fontVariantNumeric: "tabular-nums",
                  }}>
                    {money(gain.totalGain)}
                  </p>
                  {/* "$0 · 0.0% of the portfolio" was being printed for a
                      record held entirely in a 401(k), IRA or Roth, where no
                      holding can carry a capital gain at all. That reads as a
                      computed finding -- this client happens to have no gain
                      -- when the truth is that the question does not arise.
                      Say which of the two it is. */}
                  <p style={{ margin: "8px 0 0", fontSize: 11.5, color: T.muted }}>
                    unrealised gain ·{" "}
                    {!ciTotal.total
                      ? "no portfolio value recorded"
                      : gain.gainableValue === 0
                        ? "nothing held in a taxable account, so no capital gain can arise"
                        : `${((gain.totalGain / ciTotal.total) * 100).toFixed(1)}% of the portfolio`}
                  </p>
                  {gain.unknownBasisValue > 0 && (
                    <div style={{ marginTop: 12 }}>
                      <Tag tone="warn">understated</Tag>
                      <p style={{ margin: "8px 0 0", maxWidth: "38ch", fontSize: 11.5, lineHeight: 1.5, color: T.muted }}>
                        Excludes <b style={{ color: T.ink }}>{gain.unknownBasisHoldings.join(", ")}</b>,
                        basis unknown on {usdShort(gain.unknownBasisValue)}, so the gain there is not
                        computable. The real figure is higher by an unknown amount.
                      </p>
                    </div>
                  )}
                </div>
                <div>
                  {([
                    ["Gains, if every winner were sold", gain.totalGain, true],
                    ["Losses available to offset them", gain.totalLoss, true],
                    /* The annuity row is not about capital gains, so it still
                       reads "none" when there is no annuity. */
                    ["Held in an annuity, not simply sellable", -gain.lockedValue, false],
                  ] as [string, number, boolean][]).map(([k, v, capital]) => (
                    <div key={k} style={{
                      display: "flex", alignItems: "baseline", justifyContent: "space-between",
                      gap: 12, padding: "9px 0", borderTop: `1px solid ${T.line}`, fontSize: 12.5,
                    }}>
                      <span style={{ color: T.muted }}>{k}</span>
                      <b className="num" style={{ fontVariantNumeric: "tabular-nums" }}>
                        {v === 0
                          ? <span style={{ color: T.muted, fontWeight: 500 }}>
                              {capital && gain.gainableValue === 0 ? "not applicable" : "none"}
                            </span>
                          : <>{v < 0 && "−"}{money(v)}</>}
                      </b>
                    </div>
                  ))}
                  <p style={{ margin: "12px 0 0", maxWidth: "46ch", fontSize: 11, lineHeight: 1.5, color: T.muted }}>
                    What this costs in tax is priced by the engine when the analysis runs, it
                    depends on which lots are sold, in what order, against the client&rsquo;s other
                    income. It is not estimated on this page.
                  </p>
                </div>
              </div>
            </Inset>

            {/* Bars, not rings: this is a part-to-whole comparison, and lengths
                from a common baseline can be read against each other where
                angles across two separate circles cannot. */}
            <div style={{ marginTop: 22, display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(260px,1fr))", gap: "clamp(20px,3vw,40px)" }}>
              <Split
                title="By tax treatment"
                total={ciTotal.total}
                rows={byBucket}
                note="Only the taxable sleeve creates capital-gains tax on a sale. A non-qualified annuity has its own treatment and is not tax-deferred money."
              />
              <Split
                title="By asset class"
                total={ciTotal.total}
                rows={SLEEVES.map((s): [string, number, string] => [
                  s, (curAlloc[s] ?? 0) * ciTotal.total, sleeveColour(s),
                ])}
                note="Coarse on purpose: the form collects product_type, not exposure, so every fund counts as equity. A finer split would be a guess wearing a chart."
              />
            </div>

            {/* Which sale would hurt, which would help. Scaled to the largest
                lot in THIS portfolio, so the chart redraws for any record. */}
            <Inset
              label="WHERE THE EMBEDDED GAIN IS"
              note={gain.lots.length === 1 ? "1 lot" : `${gain.lots.length} lots`}
            >
              {gain.lots.length === 0 ? (
                <p style={{ margin: 0, maxWidth: "80ch", fontSize: 12.5, lineHeight: 1.6, color: T.muted }}>
                  No lot in this portfolio has a known basis, so there is no gain to plot. Every
                  figure that depends on one stays missing until a basis is supplied.
                </p>
              ) : (() => {
                const biggest = Math.max(...gain.lots.map((l) => Math.abs(l.gain)), 1);
                const losses = gain.lots.filter((l) => l.gain < 0);
                const H = 14 + gain.lots.length * 30;
                return (
                  <>
                    <svg viewBox={`0 0 640 ${H + 6}`} style={{ width: "100%" }} role="img" aria-label="Unrealised gain by lot">
                      <line x1="150" y1="6" x2="150" y2={H} stroke={T.line} strokeWidth="1" />
                      {gain.lots.map((l, i) => {
                        const y = 14 + i * 30;
                        const w = (Math.abs(l.gain) / biggest) * 330;
                        const pos = l.gain >= 0;
                        return (
                          <g key={l.id}>
                            <rect x={pos ? 150 : 150 - w} y={y} width={w} height={16} rx={4}
                                  fill={pos ? MIX[1] : T.bad} />
                            <text x={pos ? 144 : 150 - w - 6} y={y + 12} textAnchor="end"
                                  style={{ fill: T.muted, fontSize: 10.5 }}>
                              {l.label}
                            </text>
                            <text x={pos ? 150 + w + 8 : 158} y={y + 12}
                                  style={{ fill: pos ? T.ink : T.bad, fontSize: 10.5, fontWeight: 700 }}>
                              {pos ? "+" : "−"}{money(l.gain)}{l.shortTerm ? "  SHORT TERM" : ""}
                            </text>
                          </g>
                        );
                      })}
                    </svg>
                    <p style={{ margin: "10px 0 0", maxWidth: "90ch", fontSize: 11.5, lineHeight: 1.6, color: T.muted }}>
                      {losses.length === 0 ? (
                        <>Every lot with a known basis is in gain, so there is nothing here to harvest
                          against the tax of a sale.</>
                      ) : (
                        <>
                          {losses.length === 1 ? "One lot sits" : `${losses.length} lots sit`} at a loss,
                          worth {money(gain.totalLoss)} in all
                          {losses.some((l) => l.shortTerm) && (
                            <>, and {losses.filter((l) => l.shortTerm).length === 1 ? "one is" : "some are"}{" "}
                              <b style={{ color: T.ink }}>short term</b>, a short-term loss offsets
                              ordinary income rather than capital gains, so selling it is worth more
                              than its size suggests</>
                          )}
                          . Those sales are a tax saving, not a cost.
                        </>
                      )}
                      {gain.unknownBasisHoldings.length > 0 && (
                        <> {gain.unknownBasisHoldings.join(", ")}{" "}
                          {gain.unknownBasisHoldings.length === 1 ? "is" : "are"} absent: basis
                          unknown, nothing to plot.</>
                      )}
                    </p>
                  </>
                );
              })()}
            </Inset>

            {/* If nothing changes: the retirement engine on this client's own
                record, or nothing at all. */}
            <Lasts
              persona={persona}
              personaRecord={personaToSend(persona)}
              accounts={ci}
              disabled={ci.length === 0 || checkCi(ci, valuationDate, persona.filing_status).length > 0}
              note={
                ci.length === 0
                  ? "No current investment on file, there is nothing to project."
                  : "Before proposing anything: does the portfolio the client already holds do the job? Simulated through their remaining life, with a full tax return each year."
              }
            />
          </Panel>

          {/* ============ 02 THE PROPOSAL ============ */}
          <Panel
            n="02"
            title="The proposal"
            sub="Name it, then either enter it holding by holding or hand the question to the optimiser."
          >
            <Seg
              label="How to handle the proposal"
              fill
              value={mode}
              onChange={setMode}
              options={[
                { key: "add", label: "Build a proposal" },
                { key: "skip", label: "Skip, let the engine propose" },
              ]}
            />

            {mode === "skip" ? (
              <p style={{ margin: "20px 0 0", maxWidth: "70ch", fontSize: 13.5, lineHeight: 1.6, color: T.muted }}>
                With no proposal the engine stops evaluating and starts proposing. The question
                changes from <i>&ldquo;is this proposal worth it?&rdquo;</i> to{" "}
                <i style={{ color: T.ink }}>&ldquo;what should this client move to?&rdquo;</i>, it
                generates its own candidates and ranks them against the current portfolio.
              </p>
            ) : (
              <>
                <Fields>
                  <Field
                    label="Proposal name"
                    span={4}
                    error={touchedName && nameMissing ? "The analysis labels every result with this" : null}
                    hint="How this option is named throughout the analysis and the client proposal."
                  >
                    <Inp bad={touchedName && nameMissing}>
                      <input
                        value={proposal.label}
                        maxLength={60}
                        placeholder="e.g. Advisor proposal"
                        onChange={(e) => upd({ label: e.target.value })}
                        onBlur={() => setTouchedName(true)}
                      />
                    </Inp>
                  </Field>
                  <Field label="Record id" span={2} hint="Generated; travels with the run.">
                    <Inp>
                      <input className="num" value={proposal.pi_portfolio_id} readOnly tabIndex={-1} />
                    </Inp>
                  </Field>
                </Fields>

                {/* which proposal is being edited */}
                <div style={{ marginTop: 20, display: "flex", flexWrap: "wrap", gap: 10, alignItems: "center" }}>
                  <Seg
                    label="Which proposal"
                    value={String(active)}
                    onChange={(k) => setActive(Number(k))}
                    options={proposals.map((pr, i) => ({
                      key: String(i),
                      label: pr.label?.trim() || `Proposal ${i + 1}`,
                      n: pr.accounts.length,
                    }))}
                  />
                  <button
                    className="wp-pill wp-pill-sm wp-pill-quiet"
                    onClick={() => {
                      keep([...proposals, newProposal(`Alternative ${proposals.length}`)]);
                      setActive(proposals.length);
                      setTouchedName(false);
                    }}
                  >
                    + another proposal
                  </button>
                  {proposals.length > 1 && (
                    <button
                      className="wp-pill wp-pill-sm wp-pill-quiet"
                      style={{ marginLeft: "auto" }}
                      onClick={() => { keep(proposals.filter((_, i) => i !== active)); setActive(0); }}
                    >
                      remove this one
                    </button>
                  )}
                </div>

                {/* What stood here was a three-way source picker -- copy /
                    upload / start empty -- read as a mode to choose before
                    any field appeared, which is the pattern step 1 dropped.
                    Copying and starting empty moved into the empty state
                    below, where step 2 puts its ways in.

                    Uploading did NOT move, and must not: the empty state is
                    gone the moment the proposal has an account, so an upload
                    offered only there cannot replace a proposal that already
                    has holdings -- which is exactly when an advisor has a
                    pi.json to drop in. It stays here, always reachable, the
                    way step 2 keeps "Add ci.json" in its header. */}
                <div style={{ marginTop: 14 }}>
                  <button className="wp-pill wp-pill-sm wp-pill-quiet"
                          onClick={() => piFile.current?.click()}>
                    Upload pi.json
                  </button>
                </div>

                <input
                  ref={piFile}
                  type="file"
                  accept="application/json,.json"
                  className="hidden"
                  onChange={(e) => e.target.files?.[0] && onPiFile(e.target.files[0])}
                />

                {piErrors.length > 0 && (
                  <Callout tone="bad" title="That file could not be read as a proposed investment">
                    {piErrors.map((e) => <div key={e} style={{ marginTop: 4 }}>{e}</div>)}
                  </Callout>
                )}
              </>
            )}
          </Panel>

          {/* ============ 03 HOLDING BY HOLDING ============ */}
          {mode === "add" && (
            <Panel
              n="03"
              title="Holding by holding"
              sub="What the proposal holds, account by account. The wrapper decides how each sale is taxed, so it is entered the same way the current portfolio was."
            >
              {/* The empty state step 2 gives, worded for a proposal: what an
                  account needs, then the add button with this step's two ways
                  in beside it. Per proposal, so switching to a fresh one in
                  the row above lands here rather than on a bare button. */}
              <AccountsEditor
                accounts={piAccounts}
                onChange={(next) => upd({ accounts: next })}
                valuationDate={valuationDate}
                emptyNote={
                  <>
                    This proposal is empty. Add the first account, a wrapper type, an owner,
                    and at least one holding with one lot &mdash; or start from what the client
                    already holds, or upload a <span className="num">pi.json</span> above. A
                    proposal is a portfolio in the same shape as the current investment, and
                    copying it keeps every <span className="num">holding_id</span>, which is
                    how the summary below knows what moved.
                  </>
                }
                emptyActions={
                  /* Copy only. Upload lives in panel 02, where it stays
                     reachable after this card is gone. */
                  <button onClick={copyFromCi}
                          className="wp-pill wp-pill-sm wp-pill-quiet flex-none">
                    or copy the current investment
                  </button>
                }
              />

              {problems.length > 0 && (
                <Callout
                  tone="bad"
                  title={`${problems.length} rule${problems.length > 1 ? "s" : ""} the engine would reject`}
                >
                  These are the engine&rsquo;s own rules. Each one would stop the run, so they are
                  caught here instead of seven minutes in.
                  {problems.slice(0, 10).map((x) => <div key={x} style={{ marginTop: 6 }}>{x}</div>)}
                </Callout>
              )}
            </Panel>
          )}

        </Col>
      </Grid>

      {/* ============ THE SUMMARY ============
          This was a sticky aside in a 1.6fr/1fr grid. A column 300px wide had
          to compress the one block on the page that is a list of specifics --
          what was sold, what was bought, for how much -- into a rail narrow
          enough that every trade wrapped onto three lines. It is the summary
          of everything above it, so it now sits under everything above it,
          across the full width, where a trade is one line. The grid above is
          single-column as a result. */}
      <ProposalSummary
        mode={mode}
        name={proposal?.label}
        proTotal={piTotal.total}
        curTotal={ciTotal.total}
        curAlloc={curAlloc}
        proAlloc={proAlloc}
        accounts={piTotal.accounts}
        holdings={piTotal.holdings}
        diff={diff}
      />

      <RunOverlay
        open={running}
        runId={runId}
        proposals={mode === "add" ? proposals.length : 0}
        onCancel={() => setRunning(false)}
        onDone={(id) => {
          setRunning(false);
          // Query param, not a path -- a static export cannot pre-build a route
          // for an id that did not exist at build time.
          router.push(`/analysis/?run=${id}`);
        }}
      />

      <ActionBar
        bad={blocked}
        status={startError
          ? <><b style={{ color: T.ink }}>Could not start.</b> {startError}</>
          : mode === "add" && problems.length > 0
            ? <><b style={{ color: T.ink }}>{problems.length} problem{problems.length > 1 ? "s" : ""}.</b> {problems[0]}</>
            : mode === "add" && nameMissing
              ? <><b style={{ color: T.ink }}>Name the proposal.</b> Every result in the analysis is labelled with it.</>
              : mode === "add"
                ? <><b style={{ color: T.ink }}>{diff.changes.length} change{diff.changes.length === 1 ? "" : "s"}, {usdShort(diff.moved)} moved.</b> Run the analysis to compare it with staying put.</>
                : <><b style={{ color: T.ink }}>No proposal.</b> The engine will search for a better mix on its own.</>}
        back={<BarButton kind="back" href="/portfolio/">&lsaquo; Current portfolio</BarButton>}
        next={<BarButton kind="run" onClick={runAnalysis} disabled={starting || blocked}>
          {starting ? "Starting…" : "Run the analysis ›"}
        </BarButton>}
      />
    </IntakeShell>
  );
}

/* ── the aside ──────────────────────────────────────────────────── */

/** The reference's `#proSummary`, re-read on every keystroke.
 *
 *  The two mix bars are the point of it: the same sleeve takes the same colour
 *  in both, so what the proposal actually changes about the shape of the
 *  portfolio is visible before any engine has run. */
function ProposalSummary({
  mode, name, proTotal, curTotal, curAlloc, proAlloc, accounts, holdings, diff,
}: {
  mode: "add" | "skip";
  name?: string;
  proTotal: number;
  curTotal: number;
  curAlloc: Record<Sleeve, number>;
  proAlloc: Record<Sleeve, number>;
  accounts: number;
  holdings: number;
  diff: ReturnType<typeof diffOf>;
}) {
  if (mode === "skip") {
    return (
      <section style={PANEL}>
        <p style={{ margin: 0, fontSize: 10.5, fontWeight: 600, letterSpacing: ".08em", textTransform: "uppercase", color: T.muted }}>
          No proposal
        </p>
        <p style={{ margin: "10px 0 0", fontSize: "clamp(30px,3.2vw,40px)", fontWeight: 850, letterSpacing: "-.03em", lineHeight: 1 }}>
          Engine only
        </p>
        <p style={{ margin: "10px 0 0", fontSize: 11.5, lineHeight: 1.55, color: T.muted }}>
          The run will build its own candidates and rank them against the{" "}
          {usdShort(curTotal)} the client holds today. Nothing on this screen is sent.
        </p>
      </section>
    );
  }

  const shown = SLEEVES.filter((s) => (curAlloc[s] ?? 0) > 0.0005 || (proAlloc[s] ?? 0) > 0.0005);
  const gap = proTotal - curTotal;

  return (
    <section style={PANEL}>
      <p style={{ margin: 0, fontSize: 10.5, fontWeight: 600, letterSpacing: ".08em", textTransform: "uppercase", color: T.muted }}>
        {name?.trim() || "Proposed portfolio"}
      </p>
      <p style={{
        margin: "10px 0 0", fontSize: "clamp(36px,3.6vw,50px)", fontWeight: 850,
        letterSpacing: "-.035em", lineHeight: 1, fontVariantNumeric: "tabular-nums",
      }}>
        {proTotal.toLocaleString("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 })}
      </p>
      <p style={{ margin: "8px 0 0", fontSize: 11.5, lineHeight: 1.5, color: T.muted }}>
        {proTotal === 0
          ? "Nothing entered yet."
          : Math.abs(gap) <= 1
            ? <>Same total as the current portfolio. Taxes and charges on the switch come off in the analysis.</>
            : <>{usdShort(Math.abs(gap))} {gap > 0 ? "more" : "less"} than the current {usdShort(curTotal)}, the engine will treat the difference as money entering or leaving the portfolio.</>}
      </p>

      {/* the two bars */}
      {shown.length > 0 && (
        <div style={{ marginTop: 18, display: "grid", gap: 10 }}>
          {([["Current", curAlloc], ["Proposed", proAlloc]] as [string, Record<Sleeve, number>][]).map(([label, a]) => {
            const sum = shown.reduce((t, s) => t + (a[s] ?? 0), 0);
            return (
              <div key={label} style={{ display: "grid", gridTemplateColumns: "72px minmax(0,1fr)", gap: 10, alignItems: "center" }}>
                <span style={{ fontSize: 11.5, fontWeight: 700 }}>{label}</span>
                {sum > 0 ? (
                  <div style={{ display: "flex", gap: 3, height: 28 }}>
                    {shown.filter((s) => (a[s] ?? 0) > 0.0005).map((s) => (
                      <div key={s} title={`${s} ${Math.round((a[s] / sum) * 100)}%`} style={{
                        flex: a[s], borderRadius: 8, background: sleeveColour(s),
                        display: "grid", placeItems: "center", fontSize: 10, fontWeight: 700,
                        color: SLEEVES.indexOf(s) === 0 || SLEEVES.indexOf(s) === 4 ? "#fff" : "#10200a",
                        overflow: "hidden",
                      }}>
                        {(a[s] / sum) >= 0.09 ? `${Math.round((a[s] / sum) * 100)}%` : ""}
                      </div>
                    ))}
                  </div>
                ) : (
                  <div style={{ height: 28, borderRadius: 8, background: T.surface2 }} />
                )}
              </div>
            );
          })}
        </div>
      )}

      {shown.length > 0 && (
        <div style={{ marginTop: 12, display: "flex", flexWrap: "wrap", gap: "6px 14px" }}>
          {shown.map((s) => (
            <span key={s} style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 10.5, color: T.muted }}>
              <i style={{ width: 9, height: 9, borderRadius: 2, background: sleeveColour(s) }} />
              {s}
            </span>
          ))}
        </div>
      )}

      {/* `auto-fit` rather than the old `1fr 1fr`: in the rail the four tiles had
          to stack two-by-two, but across the full width they fit on one line. */}
      <div style={{ marginTop: 18, display: "grid", gridTemplateColumns: "repeat(auto-fit,minmax(180px,1fr))", gap: 10 }}>
        <Tile
          k="Money moved"
          v={<>{usdShort(diff.moved)}
            {curTotal > 0 && <small style={{ fontSize: 12, fontWeight: 700, color: T.muted, letterSpacing: 0 }}>
              {" "}{Math.round((diff.moved / curTotal) * 100)}%
            </small>}</>}
        />
        <Tile
          k="Holdings changed"
          v={<>{diff.changes.length}
            <small style={{ fontSize: 12, fontWeight: 700, color: T.muted, letterSpacing: 0 }}>
              {" "}of {diff.currentHoldings}
            </small></>}
        />
        <Tile k="Accounts" v={accounts} />
        <Tile k="Holdings" v={holdings} />
      </div>

      {diff.changes.length > 0 && (
        <>
          <h3 style={{ margin: "20px 0 0", fontSize: 11, fontWeight: 700, letterSpacing: ".08em", textTransform: "uppercase", color: T.muted }}>
            What changes
          </h3>
          <div style={{ marginTop: 10, display: "grid", gap: 6 }}>
            {diff.changes.slice(0, 12).map((c) => (
              <div key={c.id} style={{
                display: "grid", gridTemplateColumns: "auto minmax(0,1fr) auto", gap: 10,
                alignItems: "center", fontSize: 11.5, padding: "8px 10px",
                borderRadius: 12, background: T.surface2,
              }}>
                <Tag tone={c.kind === "removed" ? "bad" : c.kind === "added" ? "ok" : "plain"}>
                  {c.kind === "removed" ? "Sold" : c.kind === "added" ? "New" : "Resized"}
                </Tag>
                <span style={{ color: T.muted, lineHeight: 1.35, overflow: "hidden", textOverflow: "ellipsis" }}>
                  <b style={{ color: T.ink }}>{c.name}</b>
                  {c.kind === "resized" && <> {usdShort(c.from)} → {usdShort(c.to)}</>}
                </span>
                <b className="num" style={{ fontVariantNumeric: "tabular-nums" }}>
                  {c.to >= c.from ? "+" : "−"}{usdShort(Math.abs(c.to - c.from))}
                </b>
              </div>
            ))}
            {diff.changes.length > 12 && (
              <p style={{ margin: 0, fontSize: 11, color: T.muted }}>and {diff.changes.length - 12} more</p>
            )}
          </div>
        </>
      )}

      {proTotal > 0 && diff.changes.length === 0 && (
        <p style={{ margin: "18px 0 0", fontSize: 11.5, lineHeight: 1.55, color: T.muted }}>
          The proposal holds exactly what the client holds today, so there is nothing to compare.
          Change a holding, or skip the proposal and let the engine search.
        </p>
      )}
    </section>
  );
}

/* ── pieces ─────────────────────────────────────────────────────── */

/** One portfolio split into parts: a stacked bar plus the rows that read it.
 *  Zero-value parts keep their row (stating a sleeve is empty is information)
 *  but take no bar, so nothing draws a sliver that rounds to 0.0%. */
function Split({ title, total, rows, note }: {
  title: string; total: number; rows: [string, number, string][]; note: string;
}) {
  const sum = rows.reduce((t, [, v]) => t + v, 0);
  const base = total > 0 ? total : sum;
  // A split that does not add up is a missing category, and a bar that quietly
  // stops short of its own total says nothing about which one. Say it.
  const missing = base > 0 && Math.abs(base - sum) > 1 ? base - sum : 0;
  return (
    <div style={{ minWidth: 0 }}>
      <div style={{ display: "flex", alignItems: "baseline", justifyContent: "space-between", marginBottom: 10 }}>
        <span style={{ fontSize: 11, color: T.muted }}>{title}</span>
        <b className="num" style={{ fontSize: 12.5 }}>{base > 0 ? money(base) : "—"}</b>
      </div>

      {base > 0 ? (
        <div style={{ display: "flex", gap: 3, height: 20 }}>
          {rows.filter(([, v]) => v > 0).map(([n, v, c]) => (
            <i key={n} title={`${n} ${money(v)}`}
               style={{ background: c, width: `${(v / base) * 100}%`, borderRadius: 6 }} />
          ))}
        </div>
      ) : (
        <div style={{ height: 20, borderRadius: 6, background: T.surface3 }} />
      )}

      <div style={{ marginTop: 10 }}>
        {rows.map(([n, v, c]) => (
          <div key={n} style={{
            display: "grid", gridTemplateColumns: "12px minmax(0,1fr) 48px 84px",
            alignItems: "center", gap: 8, padding: "7px 0",
            borderBottom: `1px solid ${T.line}`, fontSize: 11.5,
          }}>
            <i style={{ width: 9, height: 9, borderRadius: 2, background: c }} />
            <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{n}</span>
            <span className="num" style={{ textAlign: "right", color: T.muted }}>
              {base > 0 ? `${((v / base) * 100).toFixed(1)}%` : "—"}
            </span>
            <b className="num" style={{ textAlign: "right" }}>{money(v)}</b>
          </div>
        ))}
      </div>

      {missing !== 0 && (
        <p style={{ margin: "10px 0 0", fontSize: 11, lineHeight: 1.5, color: T.warnFg }}>
          {money(missing)} of the portfolio falls outside these categories, the rows above do not
          add to the total, and the difference is not attributed.
        </p>
      )}
      <p style={{ margin: "10px 0 0", fontSize: 11, lineHeight: 1.5, color: T.muted }}>{note}</p>
    </div>
  );
}

function Locked() {
  return (
    <IntakeShell step={3}>
      <Hero
        step="Step 3 of 3"
        chip="Proposed portfolio"
        title={<>Nothing to<br />propose against yet.</>}
        lede={<>
          A proposal is judged against what the client already holds. Without the persona and
          the current investment there is no baseline to beat.
        </>}
      />
      <ActionBar
        bad
        status={<><b style={{ color: T.ink }}>Steps 1 and 2 are not finished.</b> A proposal needs a client and a portfolio to beat.</>}
        next={<BarButton kind="next" href="/client/">Start at step 1 &rsaquo;</BarButton>}
      />
    </IntakeShell>
  );
}

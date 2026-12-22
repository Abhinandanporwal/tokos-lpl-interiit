"use client";

import { Fragment, Suspense, createContext, useContext, useEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import Link from "next/link";
import { getArtifact } from "@/lib/api";
import { BRAND, BRAND_GREEK } from "@/components/Shell";
import {
  MISSING, MISSING_PROSE, advisorRows, pickAdvisor, has, money, moneyShort, pct, pts, byKind, criterion, groupTone,
  declaresSynthetic,
  ageFromDob, FILING, STATE,
  text, type ProposalComparison, type ProposalDecision, type Persona, type RunSettings,
  type ScoreEntry, type Criterion,
} from "@/lib/proposal-contract";
import { annualise, maxDrawdown, volatility, windowReturn } from "@/lib/series";
import "@/styles/proposal-v5.css";
import { BrandMark } from "@/components/BrandMark";

/* ---------------------------------------------------------------------------
   The investor proposal, built to PROPOSAL_FIELDS.md.

   Five fixed 816x1056 sheets (US Letter at 96dpi), printed by the browser.
   Every number, every chart point and every sentence is read from the run:
   `comparison.json`, `decision.json` and the client's `persona.json`. The
   sentences are templates whose WORDING is chosen by the engine's own
   verdicts -- better / same / worse, retain / switch -- never written for a
   client.

   The standing rule from the contract: "If a value is missing from a run,
   show 'not available'. Never fill a gap." Every figure goes through the
   helpers in proposal-contract.ts so that holds everywhere.

   This is a separate route from /proposal on purpose. The older document
   reads the artifacts as runs before 3 Dec 2026 wrote them; this one reads
   the newer shape, which the server now produces (optimiser V24, retirement
   V27, comparison V33). Both can run, because a run made before the upgrade
   still lacks several of these fields.
--------------------------------------------------------------------------- */

const C = {
  ink: "#10261C",
  body: "#3E5247",
  mute: "#566A5F",
  line: "#D6DBD8",
  hair: "#E2E6E4",
  green: "#13714C",
  mid: "#3AB67D",
  light: "#A2E494",
  grey: "#8FA096",
  pale: "#C9D0CC",
  red: "#A8382F",
  amber: "#7A4F00",
};
/** The donut and the account bars share one ordered ramp, so a slice and its
 *  bar are the same colour without either knowing about the other. */
const RAMP = [C.green, C.mid, C.light, C.grey, C.pale];

export default function ClientProposalPage() {
  return (
    <Suspense fallback={null}>
      <Doc />
    </Suspense>
  );
}

function Doc() {
  const qs = useSearchParams();
  const runId = qs.get("run");
  /* Which proposal this copy of the document is about. Set from the picker
     beside "Client proposal" on the analysis page, so a run carrying two
     proposals prints one document per proposal rather than silently printing
     whichever happened to be first. Absent, the shared rule chooses. */
  const piId = qs.get("pi");
  const [cmp, setCmp] = useState<ProposalComparison | null>(null);
  const [dec, setDec] = useState<ProposalDecision | null>(null);
  const [per, setPer] = useState<Persona | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [missing, setMissing] = useState<string[]>([]);

  useEffect(() => {
    if (!runId) return;
    let live = true;
    const note = (what: string) =>
      setMissing((m) => (m.includes(what) ? m : [...m, what]));

    getArtifact<ProposalComparison>(runId, "comparison.json")
      .then((x) => live && setCmp(x))
      .catch(() => { if (live) { note("comparison.json"); setErr("the comparison result could not be read for this run"); } });
    getArtifact<ProposalDecision>(runId, "decision.json")
      .then((x) => live && setDec(x))
      .catch(() => live && note("decision.json"));
    // Not served as an artifact yet. The header degrades to "not available"
    // rather than inventing a client.
    getArtifact<Persona>(runId, "persona.json")
      .then((x) => live && setPer(x))
      .catch(() => live && note("persona.json"));
    return () => { live = false; };
  }, [runId]);

  if (!runId) return <Gate>No run selected. Open this from a finished analysis.</Gate>;
  if (err && !cmp) return <Gate>{err}</Gate>;
  if (!cmp) return <Gate>Loading the run&hellip;</Gate>;

  const cur = byKind(cmp, "current");
  const adv = pickAdvisor(cmp, piId);
  const opt = byKind(cmp, "optimiser");
  const advCount = advisorRows(cmp).length;
  const threeWay = !!opt;

  /* A run from before this contract has a scorecard, but none of its entries
     carry `kind`, so not one figure on any of the five pages can be found.
     Rendering it anyway would produce a document whose every cell reads "not
     available" -- technically honest and completely useless, and worse, it
     looks like the engines failed rather than like the run predates the
     format. Say which it is, and point at the document that does work. */
  const contractShaped = (cmp.scorecard ?? []).some((s) => !!s.kind);
  if (!contractShaped) {
    return (
      <Gate>
        <b>This run predates the investor-proposal format.</b>
        <br />
        Its <code>comparison.json</code> has {(cmp.scorecard ?? []).length} scorecard{" "}
        {(cmp.scorecard ?? []).length === 1 ? "entry" : "entries"}, none carrying the{" "}
        <code>kind</code> (current / advisor / optimiser) that this document keys every
        figure off, so there is nothing here it can fill in.
        <br />
        <br />
        <Link href={`/proposal/?run=${runId}`}>Open this run in the previous proposal format &rarr;</Link>
      </Gate>
    );
  }

  return (
    <SyntheticCtx.Provider value={declaresSynthetic(per)}>
    <div className="doc">
      <Style />
      <Page1 cmp={cmp} dec={dec} per={per} cur={cur} adv={adv} opt={opt} threeWay={threeWay} advCount={advCount} />
      <Page2 cur={cur} adv={adv} opt={opt} threeWay={threeWay} />
      <Page3 cur={cur} adv={adv} opt={opt} threeWay={threeWay} />
      <Page4 per={per} cur={cur} adv={adv} opt={opt} threeWay={threeWay} />
      <Page5 cmp={cmp} dec={dec} per={per} cur={cur} adv={adv} opt={opt} threeWay={threeWay} />

      <div className="no-print bar">
        <SaveAsPdf />
        <Link href={`/analysis/?run=${runId}`}>&larr; Back to the analysis</Link>
        {missing.length > 0 && (
          <span className="warn">
            not served by this run yet: {missing.join(", ")}
          </span>
        )}
      </div>
    </div>
    </SyntheticCtx.Provider>
  );
}

/* ══════════════════════ page 1 ══════════════════════ */

function Page1({ cmp, dec, per, cur, adv, opt, threeWay, advCount }: {
  cmp: ProposalComparison; dec: ProposalDecision | null; per: Persona | null;
  cur?: ScoreEntry; adv?: ScoreEntry; opt?: ScoreEntry; threeWay: boolean;
  advCount: number;
}) {
  const verdict = String(cmp.decision?.verdict ?? "");
  // no_suitable_candidate is a keep by another name (PROPOSAL_FIELDS.md).
  const retain = verdict === "keep" || verdict === "no_suitable_candidate";

  const accounts = dec?.final_portfolio?.accounts ?? [];
  const total = dec?.final_portfolio?.total_value
    ?? cur?.figures?.backtest?.start_value;

  /* The verdict, the "what it does" sentence and the client's own goals now
     open the document as a dark cover, which is the v5 design's arrangement.
     All three are the same values as before -- `cmp.decision.verdict`, the two
     allocations, and the persona -- only placed differently. */

  /* The same three fields `WhatItDoes` needs before it can say anything. The
     Retain cover runs its sentence on from "...would have ", so it has to
     know in advance whether there will be one. */
  const movesKnown = Boolean(
    cur?.figures?.backtest?.allocation_start &&
    adv?.figures?.backtest?.allocation_start &&
    has(cur?.figures?.backtest?.start_value),
  );

  return (
    <Sheet>
      <header className="dark cover">
        <BrandRow tag="Client proposal · Recommendation" />

        <div className="cover-grid">
          <div>
            <em className="kick">Our recommendation</em>
            <div className="retain">{retain ? "Retain" : "Switch"}</div>
          </div>
          <div className="does">
            {/* On a Retain the heading used to read "What the proposal does"
                over a sentence describing the money the REJECTED proposal
                would move -- "Moves about $371,591 (27.5% of the portfolio)
                out of ... into Bonds". Directly under the word "Retain", a
                reader takes that as the recommendation (APP_PROBLEMS A20).

                The figures are not dropped, because the cost of the rejected
                move is the evidence for keeping: they are kept and labelled
                as the thing we are NOT doing. */}
            <span className="eyebrow">
              {retain ? "What we recommend" : "What the proposal does"}
            </span>
            {retain ? (
              <>
                <p>No change is recommended: the client keeps today&rsquo;s holdings.</p>
                {/* Only when there is a real sentence to run on from. Without
                    the guard a run missing either allocation would print
                    "would have not available". */}
                {movesKnown && (
                  <p className="note" style={{ marginTop: 6, opacity: 0.85 }}>
                    For comparison, the proposal that was considered and not taken would have{" "}
                    <WhatItDoes cur={cur} adv={adv} lower />
                  </p>
                )}
              </>
            ) : (
              <p><WhatItDoes cur={cur} adv={adv} /></p>
            )}
            {/* The document is three columns on every sheet, by design. When
                the run carries more than one proposal it has to say which one
                it describes, or the client reads a document about a proposal
                they were never shown. One line, and only when it is true. */}
            {advCount > 1 && (
              <p className="note" style={{ marginTop: 6, opacity: 0.85 }}>
                {advCount} proposals were compared. This document reports{" "}
                <b>{text(adv?.label)}</b>; the others are in the run&rsquo;s analysis.
              </p>
            )}
          </div>
        </div>

        <ClientSpec per={per} cur={cur} />
      </header>

      <Content gap={4}>
        <section className="block" style={{ gap: 8 }}>
          <H2 n="i.">Client profile: Current investments (CI)</H2>
          <div className="profile">
            <Donut accounts={accounts} total={total} />
            <AccountBars accounts={accounts} total={total} />
          </div>
        </section>

        <section className="block">
          <H2 n="ii.">Basis for the recommendation</H2>
          <Basis cmp={cmp} adv={adv} opt={opt} threeWay={threeWay} />
        </section>

        <section className="block">
          <H2 n="iii.">Proposed changes</H2>
          <p className="note" style={{ fontSize: 10.5 }}>
            How the proposal changes the mix of investments
            {threeWay ? ", with the optimised portfolio's mix alongside" : ""}. Asset
            classes not listed stay as they are.
          </p>
          <Changes cur={cur} adv={adv} opt={opt} threeWay={threeWay} />
          <p className="note">
            The one-off cost of all trades together is {money(adv?.figures?.day0?.amount, { cents: true })} (page 2).
          </p>
        </section>
      </Content>

      <Foot n={1} />
    </Sheet>
  );
}

/* The client's goals as the design's four-cell strip rather than one running
   sentence. Every clause is computed exactly as `ClientGoals` computed it --
   same persona fields, same cashflow scan for the first spending year and the
   Social Security steps -- and a cell whose value the run did not carry is
   simply not rendered, rather than printing a blank. */
function ClientSpec({ per, cur }: { per: Persona | null; cur?: ScoreEntry }) {
  if (!per) {
    return (
      <div className="spec">
        <div>
          <span className="eyebrow">Client</span>
          <span>{MISSING_PROSE}, the client file was not served with this run.</span>
        </div>
      </div>
    );
  }

  const h = per.household ?? {};
  const a = ageFromDob(h.primary?.date_of_birth);
  const ret = h.primary?.retirement_age;
  const retired = has(a) && has(ret) && Number(a) >= Number(ret);

  const flow = cur?.figures?.retirement?.cashflow_by_age ?? [];
  const firstSpend = flow.find((r) => has(r.target_amount_after_tax) && Number(r.target_amount_after_tax) > 0);
  // Social Security is listed at each age the amount changes, not just once.
  const ssSteps: { age?: number; amount: number }[] = [];
  for (const r of flow) {
    const v = Number(r.social_security ?? 0);
    if (!v) continue;
    const last = ssSteps[ssSteps.length - 1];
    if (!last || Math.abs(last.amount - v) > 1) ssSteps.push({ age: r.age, amount: v });
  }

  const bits: React.ReactNode[] = [];
  if (has(a)) bits.push(<b key="a">Age {a}</b>);
  if (h.filing_status) bits.push(FILING[h.filing_status] ?? h.filing_status);
  if (h.state) bits.push(STATE[h.state] ?? h.state);

  return (
    <div className="spec">
      <div>
        <span className="eyebrow">Client</span>
        <span>{bits.length ? bits.map((x, i) => <span key={i}>{i ? ", " : ""}{x}</span>) : MISSING}</span>
      </div>

      <div>
        <span className="eyebrow">Retirement</span>
        <span>
          {has(ret) ? (retired ? "Retired" : <>Retiring at <b>{Math.round(Number(ret))}</b></>) : MISSING}
          {firstSpend && (
            <> &middot; plans to withdraw <b>{money(firstSpend.target_amount_after_tax)}</b> a year after tax from {firstSpend.age}</>
          )}
        </span>
      </div>

      <div>
        <span className="eyebrow">Social Security</span>
        <span>
          {ssSteps.length > 0 ? (
            <>
              <b>{money(ssSteps[0].amount)}</b> a year from {ssSteps[0].age}
              {ssSteps.slice(1, 3).map((s, i) => (
                <span key={i}>, rising to <b>{money(s.amount)}</b> a year at {s.age}</span>
              ))}
            </>
          ) : MISSING}
        </span>
      </div>

      <div>
        <span className="eyebrow">Risk</span>
        <span>
          {has(per.risk?.max_tolerable_loss)
            ? <>Accepts a fall of up to <b>{pct(per.risk?.max_tolerable_loss, 0)}</b></>
            : MISSING}
          {per.risk?.change_vs_current && (
            <> &middot; wants {per.risk.change_vs_current === "same" ? "the same risk as today"
              : `${per.risk.change_vs_current} risk than today`}</>
          )}
        </span>
      </div>
    </div>
  );
}

/** The client's own goals, as a sentence whose parts appear only when the
 *  persona carries them. A missing persona gives one honest clause rather
 *  than a sentence full of blanks. */
function ClientGoals({ per, cur }: { per: Persona | null; cur?: ScoreEntry }) {
  if (!per) return <>{MISSING_PROSE}, the client file was not served with this run.</>;
  const h = per.household ?? {};
  const a = ageFromDob(h.primary?.date_of_birth);
  const ret = h.primary?.retirement_age;
  const retired = has(a) && has(ret) && Number(a) >= Number(ret);

  const flow = cur?.figures?.retirement?.cashflow_by_age ?? [];
  const firstSpend = flow.find((r) => has(r.target_amount_after_tax) && Number(r.target_amount_after_tax) > 0);
  // Social Security is listed at each age the amount changes, not just once.
  const ssSteps: { age?: number; amount: number }[] = [];
  for (const r of flow) {
    const v = Number(r.social_security ?? 0);
    if (!v) continue;
    const last = ssSteps[ssSteps.length - 1];
    if (!last || Math.abs(last.amount - v) > 1) ssSteps.push({ age: r.age, amount: v });
  }

  const bits: string[] = [];
  if (has(a)) bits.push(`age ${a}`);
  if (h.filing_status) bits.push(FILING[h.filing_status] ?? h.filing_status);
  if (h.state) bits.push(STATE[h.state] ?? h.state);
  const head = bits.join(", ");

  return (
    <>
      {head}
      {has(ret) && <> &middot; {retired ? "retired" : `retiring at ${Math.round(Number(ret))}`}</>}
      {firstSpend && (
        <> &middot; plans to withdraw {money(firstSpend.target_amount_after_tax)} a year after tax from {firstSpend.age}</>
      )}
      {ssSteps.length > 0 && (
        <> &middot; Social Security {money(ssSteps[0].amount)} a year from {ssSteps[0].age}
          {ssSteps.slice(1, 3).map((s, i) => (
            <span key={i}>, rising to {money(s.amount)} a year at {s.age}</span>
          ))}
        </>
      )}
      {has(per.risk?.max_tolerable_loss) && (
        <> &middot; accepts a fall of up to {pct(per.risk?.max_tolerable_loss, 0)}</>
      )}
      {per.risk?.change_vs_current && (
        <> &middot; wants {per.risk.change_vs_current === "same" ? "the same risk as today"
          : `${per.risk.change_vs_current} risk than today`}</>
      )}
      .
    </>
  );
}

/** What the proposal moves, derived from the two allocations and the
 *  portfolio's starting value: no sentence is written per client, only the
 *  direction and the names change. */
function WhatItDoes({ cur, adv, lower = false }: {
  cur?: ScoreEntry; adv?: ScoreEntry;
  /** Open in lower case, for the Retain cover where this runs on from
   *  "...would have ..." instead of starting its own sentence. */
  lower?: boolean;
}) {
  const a = cur?.figures?.backtest?.allocation_start;
  const b = adv?.figures?.backtest?.allocation_start;
  const v0 = cur?.figures?.backtest?.start_value;
  // This slot is a sentence, not a cell: a bare "na" under the heading reads
  // as a broken field rather than as a fact about the run.
  if (!a || !b || !has(v0)) return <>{MISSING_PROSE}</>;

  const keys = Array.from(new Set([...Object.keys(a), ...Object.keys(b)]));
  const deltas = keys
    .map((k) => ({ k, d: (b[k] ?? 0) - (a[k] ?? 0) }))
    .filter((x) => Math.abs(x.d) > 0.0005);
  if (!deltas.length) return <>nothing: the proposal holds the same mix as the current portfolio.</>;

  const out = deltas.filter((x) => x.d < 0).sort((x, y) => x.d - y.d);
  const into = deltas.filter((x) => x.d > 0).sort((x, y) => y.d - x.d);
  const moved = out.reduce((s, x) => s + Math.abs(x.d), 0) * Number(v0);
  const share = Number(v0) > 0 ? moved / Number(v0) : null;
  /* Only the two largest on each side are named. Listing all eight turned
     one sentence into three lines and buried the point; the table below
     carries every class in full, so nothing is lost by summarising here. */
  const names = (xs: { k: string }[]) => {
    const top = xs.slice(0, 2).map((x) => assetName(x.k));
    const rest = xs.length - top.length;
    return top.join(" and ") + (rest > 0 ? ` and ${rest} other${rest > 1 ? "s" : ""}` : "");
  };

  /* Capitalised because this normally opens its own sentence on the cover.
     It used to run on from a "What the proposal does:" label, which is why
     it began lower-case -- and on the Retain cover it runs on again, so the
     caller can ask for that form back. */
  return (
    <>
      {lower ? "moved" : "Moves"} about <strong>{money(moved)}</strong> ({pct(share)} of the portfolio)
      {out.length > 0 && <> out of {names(out)}</>}
      {into.length > 0 && <> and into {names(into)}</>}.
    </>
  );
}

function Verdict({ retain }: { retain: boolean }) {
  return (
    <div style={{
      background: `linear-gradient(90deg, ${C.green} 0%, #0B4A31 100%)`,
      borderRadius: 18, padding: "14px 22px", textAlign: "center",
    }}>
      <div style={{
        fontSize: 10, fontWeight: 700, letterSpacing: "0.18em",
        textTransform: "uppercase", color: C.light,
      }}>Our recommendation</div>
      <div style={{
        fontFamily: "Archivo, Inter, sans-serif", fontWeight: 900, fontSize: 44,
        lineHeight: 1, letterSpacing: "-0.02em", textTransform: "uppercase",
        color: C.light, marginTop: 4,
      }}>{retain ? "Retain" : "Switch"}</div>
    </div>
  );
}

/* ---- the basis rows ---------------------------------------------------- */

const TONE = { worse: C.red, better: C.green, mixed: C.ink, none: C.mute } as const;

function Basis({ cmp, adv, opt, threeWay }: {
  cmp: ProposalComparison; adv?: ScoreEntry; opt?: ScoreEntry; threeWay: boolean;
}) {
  const c = (k: string) => criterion(adv, k);
  const rows: { label: string; tone: "worse" | "better" | "mixed" | "none"; text: React.ReactNode }[] = [];

  // 1. Transition cost
  const d0 = adv?.figures?.day0;
  const tax0 = adv?.figures?.tax?.day0_tax;
  const be = adv?.break_even_age;
  rows.push({
    label: "Transition cost", tone: has(d0?.amount) && Number(d0?.amount) > 0 ? "worse" : "mixed",
    text: (
      <>
        Switching costs <b>{money(d0?.amount, { cents: true })}</b>
        {has(d0?.share_of_value) && <> ({pct(d0?.share_of_value, 2)} of the portfolio)</>}
        {has(tax0) ? <>, of which {money(tax0)} is tax</> : <>, with no tax due</>}
        {has(be)
          ? <>; the proposal pays this back by age {Math.round(Number(be))}.</>
          : <>; in the typical scenario the proposal never makes this back.</>}
      </>
    ),
  });

  // 2. Retirement outlook
  const retGroup = [c("funded"), c("curve"), c("unfunded"), c("wealth")];
  rows.push({
    label: "Retirement outlook", tone: groupTone(retGroup),
    text: <Group rows={retGroup} />,
  });

  // 3. Lifetime tax and costs
  const tc = c("tax_costs");
  rows.push({
    label: "Lifetime tax and costs", tone: tc?.status === "better" ? "better" : tc?.status === "worse" ? "worse" : "mixed",
    text: tc
      ? <>Under the proposal, lifetime tax and costs ({moneyShort(tc.a)} vs {moneyShort(tc.b)}) is {tc.status}.</>
      : <>{MISSING}</>,
  });

  // 4. Back-test
  const btGroup = [c("growth"), c("maxdd"), c("cvar5")];
  rows.push({
    label: "Back-test", tone: groupTone(btGroup),
    text: <Group rows={btGroup} />,
  });

  if (threeWay) {
    rows.push({
      label: "Optimised portfolio", tone: "none",
      text: <>Our optimiser searched for a better portfolio for this client; its best is{" "}
        <b>{portfolioName(opt)}</b>.</>,
    });
  }

  /* The design states each row's direction twice over: a circular badge and a
     one-line caption under the label, so a reader skimming the left edge can
     see which way each test fell without reading the sentence. */
  const VIC: Record<string, { cls: string; glyph: string; say: string }> = {
    worse:  { cls: "v-neg", glyph: "✕", say: "Against the switch" },
    better: { cls: "v-pos", glyph: "✓", say: "For the switch" },
    mixed:  { cls: "v-mix", glyph: "∼", say: "Mixed" },
    none:   { cls: "v-mix", glyph: "=",      say: "No change" },
  };

  return (
    <div className="basis">
      {rows.map((r, i) => {
        const v = VIC[r.tone] ?? VIC.mixed;
        return (
          <div className="brow" key={i}>
            <span className={`vic ${v.cls}`}>{v.glyph}</span>
            <span className="lab">
              {r.label}
              <small style={{ color: TONE[r.tone] }}>{v.say}</small>
            </span>
            <span className="tx">{r.text}</span>
          </div>
        );
      })}
    </div>
  );
}

/** A group of criteria as one sentence: the ones that are worse, then the
 *  ones that are better, then the ones that are the same. The wording comes
 *  from `status`; only the names and numbers change. */
function Group({ rows }: { rows: (Criterion | undefined)[] }) {
  const live = rows.filter(Boolean) as Criterion[];
  if (!live.length) return <>{MISSING}</>;
  const say = (r: Criterion) => (
    <span key={r.crit}>{critName(r.crit)} ({fmtCrit(r)})</span>
  );
  const parts: React.ReactNode[] = [];
  for (const status of ["worse", "better", "same"] as const) {
    const group = live.filter((r) => r.status === status);
    if (!group.length) continue;
    parts.push(
      <span key={status}>
        {parts.length > 0 ? "; " : ""}
        {group.map((r, i) => <span key={r.crit}>{i > 0 ? ", " : ""}{say(r)}</span>)}
        {" "}{group.length > 1 ? "are" : "is"}{" "}
        {status === "same" ? "about the same" : status}
      </span>,
    );
  }
  return <>Under the proposal, {parts}.</>;
}

/* ---- the donut and the account bars ------------------------------------ */

function Donut({ accounts, total }: { accounts: { label?: string; value_before?: number | null }[]; total: number | null | undefined }) {
  const top = topAccounts(accounts);
  const sum = top.reduce((s, a) => s + a.value, 0);
  const R = 52, CIRC = 2 * Math.PI * R;
  let offset = 0;
  if (!top.length || sum <= 0) {
    return <div style={{ width: 124, fontSize: 10.5, color: C.mute }}>{MISSING}</div>;
  }
  return (
    <svg width={124} height={124} viewBox="0 0 140 140" role="img"
         aria-label={`Current investments by account, ${money(total)} in total`}
         style={{ display: "block", flex: "none" }}>
      {top.map((a, i) => {
        const len = (a.value / sum) * CIRC;
        const el = (
          <circle key={i} cx={70} cy={70} r={R} fill="none" stroke={RAMP[i % RAMP.length]}
                  strokeWidth={22} strokeDasharray={`${len.toFixed(2)} ${(CIRC - len).toFixed(2)}`}
                  strokeDashoffset={(-offset).toFixed(2)} transform="rotate(-90 70 70)" />
        );
        offset += len;
        return el;
      })}
      <text x={70} y={66} textAnchor="middle" fontFamily="Archivo, Inter, sans-serif"
            fontWeight={800} fontSize={17} fill={C.ink}>{moneyShort(total)}</text>
      <text x={70} y={82} textAnchor="middle" fontSize={9} fill={C.mute}>total, CI</text>
    </svg>
  );
}

function AccountBars({ accounts, total }: { accounts: { label?: string; owner?: string; value_before?: number | null }[]; total: number | null | undefined }) {
  const top = topAccounts(accounts);
  if (!top.length) {
    return <div style={{ flex: 1, fontSize: 11, color: C.mute }}>
      Account detail is {MISSING_PROSE} for this run.
    </div>;
  }
  const max = Math.max(...top.map((a) => a.value));
  return (
    <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: 5 }}>
      {top.map((a, i) => (
        <div key={i} style={{ display: "grid", gridTemplateColumns: "150px 1fr 76px 42px", alignItems: "center", gap: 10, fontSize: 11 }}>
          <span style={{ display: "flex", alignItems: "center", gap: 7 }}>
            <i style={{ width: 9, height: 9, borderRadius: 2, background: RAMP[i % RAMP.length], flex: "none" }} />
            {a.label}
          </span>
          <span style={{ height: 9, borderRadius: 5, background: C.hair, overflow: "hidden" }}>
            <span style={{ display: "block", height: "100%", borderRadius: 5, background: RAMP[i % RAMP.length], width: `${(a.value / max) * 100}%` }} />
          </span>
          <b style={{ textAlign: "right" }}>{money(a.value)}</b>
          <span style={{ textAlign: "right", color: C.mute }}>
            {has(total) && Number(total) > 0 ? pct(a.value / Number(total)) : ""}
          </span>
        </div>
      ))}
    </div>
  );
}

/** The four largest accounts, with the rest folded into one row -- the
 *  wireframe's rule, so a client with eleven accounts still gets five bars. */
function topAccounts(accounts: { label?: string; owner?: string; value_before?: number | null }[]) {
  const live = (accounts ?? [])
    .map((a) => ({
      label: [a.label, a.owner ? `(${a.owner})` : ""].filter(Boolean).join(" "),
      value: Number(a.value_before ?? 0),
    }))
    .filter((a) => a.value > 0)
    .sort((x, y) => y.value - x.value);
  if (live.length <= 5) return live;
  const rest = live.slice(4);
  return [...live.slice(0, 4), {
    label: `Other accounts (${rest.length})`,
    value: rest.reduce((s, a) => s + a.value, 0),
  }];
}

/* ---- the proposed-changes table ---------------------------------------- */

function Changes({ cur, adv, opt, threeWay }: {
  cur?: ScoreEntry; adv?: ScoreEntry; opt?: ScoreEntry; threeWay: boolean;
}) {
  const a = cur?.figures?.backtest?.allocation_start;
  const b = adv?.figures?.backtest?.allocation_start;
  const o = opt?.figures?.backtest?.allocation_start;
  const v0 = cur?.figures?.backtest?.start_value;
  if (!a || !b) return <p style={{ fontSize: 11, color: C.mute, margin: 0 }}>
    The asset-class breakdown is {MISSING_PROSE} for this run.
  </p>;

  const keys = Array.from(new Set([...Object.keys(a), ...Object.keys(b)]))
    .map((k) => ({ k, cur: a[k] ?? 0, pi: b[k] ?? 0, opt: o?.[k] }))
    .filter((r) => Math.abs(r.pi - r.cur) > 0.0005)
    .sort((x, y) => Math.abs(y.pi - y.cur) - Math.abs(x.pi - x.cur))
    /* The sheet is a fixed 1056px with overflow hidden, so a long table does
       not spill onto page 2 -- it is silently cut off mid-row. Six rows came
       to 1057px on this client, and that is with every asset name fitting on
       one line; a client whose names wrap would lose the footer and the last
       row without any sign. Five leaves room for that. The rest are
       summarised in the line beneath rather than dropped. The design's change
       column is taller than the plain percentage it replaced, and the .tbl
       cells carry real padding, so this is three now: at four the footer was
       pushed off the sheet. The rest are summarised in the line beneath. */
    .slice(0, 3);
  const hidden = Object.keys({ ...a, ...b })
    .filter((k) => Math.abs((b[k] ?? 0) - (a[k] ?? 0)) > 0.0005).length - 3;

  /* The design gives the change its own column pair: a bar growing left or
     right of a centre rule, scaled to the largest move in the table, and the
     signed pill beside it. The bar is what makes the shape of the rebalance
     readable without comparing five pairs of percentages. */
  const maxAbs = Math.max(...keys.map((r) => Math.abs(r.pi - r.cur)), 1e-9);
  const cols = threeWay
    ? "minmax(0,2.3fr) 70px 78px 96px 74px 74px 84px"
    : "minmax(0,2.3fr) 70px 78px 96px 74px 74px";

  return (
    <div className="tbl tight" style={{ gridTemplateColumns: cols }}>
      <span className="th first">Asset class</span>
      <span className="th r"><i className="d d-cur" />Current</span>
      <span className="th r"><i className="d d-pro" />Proposed</span>
      <span className="th c">Change</span>
      <span className="th r" />
      <span className={`th r${threeWay ? "" : " last"}`}>Amount</span>
      {threeWay && <span className="th r last"><i className="d d-opt" />Optimised</span>}

      {keys.map((r) => {
        const d = r.pi - r.cur;
        const amt = has(v0) ? d * Number(v0) : null;
        const w = (Math.abs(d) / maxAbs) * 50;
        const neg = d < 0;
        return (
          <Fragment key={r.k}>
            <b className="first">{assetName(r.k)}</b>
            <span className="r">{pct(r.cur)}</span>
            <span className="r">{pct(r.pi)}</span>
            <span>
              <div className="divbar">
                <i style={{
                  [neg ? "right" : "left"]: "50%",
                  width: `${w.toFixed(1)}%`,
                  background: neg ? "var(--neg)" : "var(--cur)",
                }} />
              </div>
            </span>
            <span className="r">
              <span className={`chg ${neg ? "chg-neg" : "chg-pos"}`}>{pts(d)}</span>
            </span>
            <span className={`r${threeWay ? "" : " last"}`}>
              {amt === null ? MISSING : money(amt, { sign: amt > 0 })}
            </span>
            {threeWay && (
              <span className="r last k-opt" style={{ fontWeight: 700 }}>
                {r.opt === undefined ? MISSING : pct(r.opt)}
              </span>
            )}
          </Fragment>
        );
      })}
      {hidden > 0 && (
        <span className="first" style={{ gridColumn: "1 / -1", fontSize: 10.5, color: "var(--muted)" }}>
          and {hidden} smaller change{hidden > 1 ? "s" : ""}, each under{" "}
          {pct(Math.abs(keys[keys.length - 1].pi - keys[keys.length - 1].cur))} of the portfolio.
        </span>
      )}
    </div>
  );
}

/* ---- shared furniture --------------------------------------------------- */

/* ---------------------------------------------------------------------------
   Sheet chrome, re-skinned to the v5 client-proposal mock-up.

   These five components carry the design across all five sheets, which is why
   the port starts here. Not one of them touches a figure: every number and
   sentence is still produced by the same expressions, read from the same
   artifacts, formatted through the same helpers in proposal-contract.ts.
--------------------------------------------------------------------------- */

/* A sheet is exactly one printed page: 816x1056px, US Letter at 96 dpi.
   `.sheet` clips at that height, so a block taller than the page used to
   vanish without a word -- sheets 4 and 5 lost the closing callout, the tail
   of the assumptions table and the footer.

   This measures the page unconstrained and, only when it does not fit,
   shrinks it to. The inner box is laid out at 816/s by 1056/s and then
   scaled by s, so after the transform it still covers the sheet edge to
   edge: no white gutter, no change to the proportions, just smaller type on
   the sheet that needed it.

   The floor is there because shrinking has a limit of taste. Past it the
   sheet reads visibly smaller than the four beside it, and the honest answer
   is to cut content rather than hide the problem in a transform. */
const SHEET_W = 816;
const SHEET_H = 1056;
const MIN_SCALE = 0.86;

/* ---------------------------------------------------------------------------
   Save as PDF.

   The PDF is the browser's own: `window.print()` and the dialog's "Save as
   PDF" destination. What was here before was that one call in an onClick,
   which printed whatever the document happened to look like at that instant.
   Two things can be unfinished at that instant, and both change the paper:

     the web fonts   three families are embedded as base64 in proposal-v5.css.
                     Until they resolve, every line breaks in a fallback face
                     and each sheet measures a different height, so the fit
                     pass has scaled the sheets to the wrong number.
     the layout      the fit pass re-measures on the next frame and again at
                     500ms. A click inside that window prints a half-measured
                     document.

   So the button waits for the fonts, asks every sheet to measure itself
   again, gives the browser two frames to do the layout, and only then opens
   the dialog.

   What this CANNOT fix: the dialog itself. Once `print()` returns, the file
   is Chrome's and the operating system's business -- a 0-byte PDF saved from
   the dialog means the browser never finished writing it (saving before the
   preview has rendered, an antivirus holding the folder, overwriting a PDF
   that is open elsewhere), and no code on this page reaches that far. The
   hint below says so, rather than leaving the adviser to guess, and it only
   appears when the browser never reported the print finishing.
--------------------------------------------------------------------------- */
function SaveAsPdf() {
  const [stage, setStage] = useState<"idle" | "preparing" | "printing" | "stalled">("idle");

  useEffect(() => {
    // `afterprint` fires whether the dialog was used or dismissed. Either way
    // the document is back and the button is free.
    const done = () => setStage("idle");
    window.addEventListener("afterprint", done);
    return () => window.removeEventListener("afterprint", done);
  }, []);

  const save = async () => {
    if (stage === "preparing" || stage === "printing") return;
    setStage("preparing");
    try {
      await document.fonts?.ready;
    } catch {
      /* no font loading API, or a face that never resolves: print regardless */
    }
    window.dispatchEvent(new Event("wp-refit"));
    // Two frames: one for the re-fit's style writes, one for the layout they
    // cause. One frame prints the document mid-measure.
    await new Promise<void>((r) =>
      requestAnimationFrame(() => requestAnimationFrame(() => r())),
    );
    setStage("printing");
    window.print();
    // Safari and some Chrome builds return from print() before the dialog is
    // dismissed, so `afterprint` is the real signal. If it never comes, the
    // print did not complete and the hint is the honest thing to show.
    window.setTimeout(() => setStage((s) => (s === "printing" ? "stalled" : s)), 1500);
  };

  return (
    <>
      <button className="btn" onClick={save} disabled={stage === "preparing"}>
        {stage === "preparing" ? "Preparing…" : "Save as PDF"}
      </button>
      {stage === "stalled" && (
        <span className="warn">
          If the saved file is empty: wait for the preview to draw all five pages
          before pressing Save, or choose “Microsoft Print to PDF” instead of
          “Save as PDF”. An empty file is written by the browser, not by this page.
        </span>
      )}
    </>
  );
}

function Sheet({ children }: { children: React.ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;

    const fit = () => {
      // Measure at the sheet's own width, with the height constraint off.
      el.style.transform = "none";
      el.style.width = `${SHEET_W}px`;
      el.style.height = "auto";
      const natural = el.offsetHeight;

      const s = natural > SHEET_H ? Math.max(MIN_SCALE, SHEET_H / natural) : 1;
      el.style.width = `${SHEET_W / s}px`;
      el.style.height = `${SHEET_H / s}px`;
      el.style.transform = s === 1 ? "none" : `scale(${s})`;
      el.dataset.fit = s === 1 ? "" : s.toFixed(3);
    };

    fit();
    // Line breaks move when the web fonts land, and again on the frame after
    // the artifacts render, so measure once more at each.
    const raf = requestAnimationFrame(fit);
    const timer = window.setTimeout(fit, 500);
    document.fonts?.ready.then(fit).catch(() => {});

    /* Measure again at the moment of printing.
     *
     * Everything above runs on a screen whose media is `screen`. The print
     * stylesheet changes the page -- no shadow, a white ground, a forced break
     * after each sheet -- and a sheet that measured 1056px on screen can
     * measure differently on paper. `beforeprint` is the browser's own
     * invitation to put the document in order before it is captured, and it
     * fires for Ctrl+P as well as for the button, so a print started from the
     * keyboard gets the same treatment.
     *
     * `wp-refit` is the same thing on demand, for the button below: it waits
     * for the fonts first, which `beforeprint` is too late to do. */
    window.addEventListener("beforeprint", fit);
    window.addEventListener("wp-refit", fit);

    return () => {
      cancelAnimationFrame(raf);
      window.clearTimeout(timer);
      window.removeEventListener("beforeprint", fit);
      window.removeEventListener("wp-refit", fit);
    };
  }, [children]);

  return (
    <section className="sheet">
      <div className="page" ref={ref}>{children}</div>
    </section>
  );
}

/** The white body between the dark header and the footer rule. */
const Content = ({ children, gap }: { children: React.ReactNode; gap?: number }) => (
  <div className="content" style={gap ? { gap } : undefined}>{children}</div>
);

/** The brand line that opens every header. */
const BrandRow = ({ tag }: { tag: string }) => (
  <div className="band-top">
    {/* The mark plus the wordmark as text, not the full lockup: at the
        26px this band allows, the lockup's tagline renders as unreadable
        mush. The letterspaced wordmark is also what the design specifies
        here. */}
    <span className="brandrow">
      <BrandMark tone="light" height={24} />
      {BRAND.toUpperCase()}
    </span>
    <span className="pill-dk">{tag}</span>
  </div>
);

function Head({ title }: { title: string }) {
  return (
    <header style={{ display: "flex", alignItems: "center", gap: 10, paddingBottom: 10, borderBottom: `2px solid ${C.green}` }}>
      <span style={{ width: 26, height: 26, borderRadius: 8, background: C.green, display: "flex", alignItems: "center", justifyContent: "center" }}>
        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke={C.light}
             strokeWidth={2.4} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M3 19 10 6l4 7 3-4 4 10z" />
        </svg>
      </span>
      <span style={{
        fontFamily: "Archivo, Inter, sans-serif", fontWeight: 800, fontSize: 15,
        letterSpacing: "0.02em", textTransform: "uppercase", marginRight: "auto",
      }}>
        {title}
        {/* The Greek beside the Latin, not instead of it: a reader who cannot
            place the script can still say the name. */}
        <span style={{
          marginLeft: 8, fontFamily: "Inter, sans-serif", fontWeight: 500,
          fontSize: 11, textTransform: "none", letterSpacing: 0, color: C.mute,
        }}>{BRAND_GREEK}</span>
      </span>
    </header>
  );
}

/** A numbered section heading. The number is the design's own device for
 *  letting a reader cite a figure ("see 2.1"), so it is passed in rather than
 *  counted: the sections are fixed. */
/* The design numbers the headings on pages 1 and 2 only (i./ii./iii., 2.1-2.3)
   and leaves pages 3-5 unnumbered at 15px. `sm` is that smaller step. */
const H2 = ({ n, sm, children }: { n?: string; sm?: boolean; children: React.ReactNode }) => (
  <h2 className="h2" style={sm ? { fontSize: 15 } : undefined}>
    {n ? <span className="n">{n}</span> : null}
    {children}
  </h2>
);

/* `declaresSynthetic` lives in the contract module: a Next route file may
   only export the handful of names the framework knows, so a helper
   exported from here fails the build's own type check. The analysis page
   needs the same rule anyway.

   Context rather than a prop: the five sheets are five sibling components
   and the footer is shared, so threading a boolean through all of them
   would touch every call site to say one thing. */
const SyntheticCtx = createContext(false);

const Foot = ({ n }: { n: number }) => {
  const synthetic = useContext(SyntheticCtx);
  return (
    <footer className="foot">
      <span>
        <i>{BRAND}</i> · Client proposal
        {synthetic && <> · <b>Synthetic data — illustrative only, not a real client</b></>}
      </span>
      <b>{String(n).padStart(2, "0")} / 05</b>
    </footer>
  );
};

/** Pages 2 to 5: the dark band with the page number, its question and title,
 *  and the lede that used to sit in the white body below it. */
function PageHead({ n, kick, title, children }: {
  n: number; kick: string; title: string; children?: React.ReactNode;
}) {
  return (
    <header className="dark band">
      <BrandRow tag="Client proposal" />
      <div className="band-main">
        <span className="big-no">{String(n).padStart(2, "0")}</span>
        <div>
          <em className="kick">{kick}</em>
          <h1>{title}</h1>
        </div>
      </div>
      {children ? <p className="band-lede">{children}</p> : null}
    </header>
  );
}

const Lede = ({ children }: { children: React.ReactNode }) => (
  <p style={{ margin: 0, fontSize: 11.5, color: C.body, lineHeight: 1.55 }}>{children}</p>
);

const H3 = ({ children }: { children: React.ReactNode }) => (
  <h3 style={{ margin: "0 0 2px", fontSize: 13, fontWeight: 700 }}>{children}</h3>
);

const Note = ({ children }: { children: React.ReactNode }) => (
  <p style={{ margin: "3px 0 0", fontSize: 10, color: C.mute, lineHeight: 1.45 }}>{children}</p>
);

const TH: React.CSSProperties = {
  fontSize: 9.5, fontWeight: 700, letterSpacing: "0.06em", textTransform: "uppercase",
  color: C.mute, borderBottom: `1px solid ${C.line}`, padding: "5px 0",
};
const TD: React.CSSProperties = {
  padding: "6px 0", borderBottom: `1px solid ${C.hair}`, fontSize: 11.5,
};

/** The three portfolios in the fixed order the document uses everywhere. */
function trio(cur?: ScoreEntry, adv?: ScoreEntry, opt?: ScoreEntry, threeWay = false) {
  const out: { key: "cur" | "pi" | "opt"; head: string; s?: ScoreEntry; tone: string }[] = [
    { key: "cur", head: "Current", s: cur, tone: C.green },
    { key: "pi", head: "Proposed", s: adv, tone: C.amber },
  ];
  if (threeWay) out.push({ key: "opt", head: "Optimised", s: opt, tone: C.mid });
  return out;
}

/* ══════════════════════ page 2 ══════════════════════ */

/** Cost categories in the client's language. The contract says every category
 *  the transition engine returns has a plain name; an unseen one is tidied
 *  rather than hidden. */
const COST_NAME: Record<string, string> = {
  trade_charge: "Trading charges",
  spread: "Bid–ask spread on funds sold and bought",
  tax: "Tax on the switch",
  tax_federal_ordinary: "Federal income tax on the switch",
  tax_federal_capital_gain: "Capital-gains tax on the switch",
  tax_state: "State income tax on the switch",
  tax_niit: "Net investment income tax",
  tax_early_withdrawal_penalty: "Early-withdrawal penalty",
  surrender: "Annuity surrender charge",
  advisory_fee: "Advisory fee",
  other: "Other charges",
};
const COST_BASIS: Record<string, string> = {
  trade_charge: "Per-trade charges from product cost data",
  spread: "Half the quoted spread on each trade",
  tax: "Tax due on gains realised by the switch",
  tax_federal_ordinary: "2026 federal rules on the income realised",
  tax_federal_capital_gain: "2026 federal rules on the gains realised",
  tax_state: "State rules on the income realised",
  surrender: "Product terms",
};
const costName = (k: string) => COST_NAME[k] ?? assetName(k);

function Page2({ cur, adv, opt, threeWay }: {
  cur?: ScoreEntry; adv?: ScoreEntry; opt?: ScoreEntry; threeWay: boolean;
}) {
  const d0 = adv?.figures?.day0;
  const cats = Object.entries(d0?.by_category ?? {})
    .map(([k, v]) => ({ k, v: Number(v) }))
    .filter((r) => Number.isFinite(r.v))
    .sort((x, y) => y.v - x.v);
  const total = Number(d0?.amount ?? cats.reduce((s, r) => s + r.v, 0));
  const hasTax = cats.some((r) => r.k.startsWith("tax"));
  const biggest = cats[0];
  const gap = adv?.figures?.placement_gap_usd;

  return (
    <Sheet>
      <PageHead n={2} kick="What switching would cost" title="Transition costs and tax impact">
        Retaining the current portfolio carries no transition cost. Switching carries a
        one-time charge payable on the switch date, plus the tax and costs each portfolio
        pays over the plan. The resulting effect on after-tax wealth is charted on the next page.
      </PageHead>
      <Content>

        <section>
          <H2 n="2.1">Up-front transition cost</H2>
          {/* The design lifts the total out of the table into a dark tile, so
              the one number a client cares about is not the last row of a
              five-row grid. Same figures, same breakdown beside it. */}
          <div className="split">
            <div className="dark bignum">
              <span className="eyebrow">Total transition cost, payable once on the switch date</span>
              <span className="num" style={{
                /* 44px is the design's size, set against "$148.98". A six-figure
                   total runs straight off the tile, so step it down by length. */
                fontSize: money(total, { cents: true }).length > 10 ? 30
                  : money(total, { cents: true }).length > 8 ? 36 : 44,
              }}>{money(total, { cents: true })}</span>
              {threeWay && (
                <p>
                  Optimised portfolio: total switching cost{" "}
                  <b style={{ color: "var(--lime)" }}>{money(opt?.figures?.day0?.amount, { cents: true })}</b>
                </p>
              )}
            </div>

            <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
              <CostBar cats={cats} total={total} />
              <div className="tbl" style={{ gridTemplateColumns: "16px minmax(0,1.5fr) minmax(0,1.7fr) 70px" }}>
                <span className="th first" />
                <span className="th">Cost item</span>
                <span className="th">Basis of calculation</span>
                <span className="th r last">Amount</span>
                {cats.length === 0 && (
                  <span className="first" style={{ gridColumn: "1 / -1", color: "var(--muted)" }}>
                    The breakdown is {MISSING_PROSE} for this run.
                  </span>
                )}
                {cats.map((r, i) => (
                  <Fragment key={r.k}>
                    <span className="first">
                      <span style={{ width: 10, height: 10, borderRadius: 3, background: COSTRAMP[i % COSTRAMP.length] }} />
                    </span>
                    <b style={{ fontWeight: 600 }}>{costName(r.k)}</b>
                    <span style={{ color: "var(--muted)" }}>
                      {COST_BASIS[r.k] ?? "From the transition engine's cost book"}
                    </span>
                    <span className="r last">{money(r.v, { cents: true })}</span>
                  </Fragment>
                ))}
                {!hasTax && (
                  <Fragment>
                    <span className="first">
                      <span style={{ width: 10, height: 10, borderRadius: 3, border: "1.5px solid var(--line-2)" }} />
                    </span>
                    <b style={{ fontWeight: 600 }}>Tax on the switch</b>
                    <span style={{ color: "var(--muted)" }}>No taxable gain or withdrawal is triggered</span>
                    <span className="r last">$0</span>
                  </Fragment>
                )}
              </div>
            </div>
          </div>
          <Note>
            {has(d0?.share_of_value)
              ? <>The one-off cost is {pct(d0?.share_of_value, 2)} of the portfolio</>
              : <>The one-off cost is {money(total, { cents: true })}</>}
            {biggest && total > 0 && <>; the largest item is {costName(biggest.k).toLowerCase()}, at{" "}
              {pct(biggest.v / total, 0)} of the total</>}.
            {has(gap) && <> Not yet included: matching the proposal exactly would move a further{" "}
              {money(gap)} between products inside accounts, so the true cost may be slightly higher.</>}
          </Note>
        </section>

        <section>
          <H2 n="2.2">Tax and costs over the plan</H2>
          <div className="cards">
            <TaxCard title="Federal income tax" sub="Every year to the last age · median case"
                     field="lifetime_tax_federal_median" cur={cur} adv={adv} opt={opt} threeWay={threeWay} />
            <TaxCard title="State income tax" sub="Every year to the last age · median case"
                     field="lifetime_tax_state_median" cur={cur} adv={adv} opt={opt} threeWay={threeWay} />
            <TaxCard title="Fees and trading costs" sub="Fund fees and rebalancing trades · median case"
                     field="lifetime_costs_median" cur={cur} adv={adv} opt={opt} threeWay={threeWay} />
            <TaxCard title="Total tax and costs" sub="All of the above, including the switch cost · median case"
                     field="lifetime_tax_and_costs_median" cur={cur} adv={adv} opt={opt} threeWay={threeWay} dark />
          </div>
          <Note><TaxSentence adv={adv} /></Note>
        </section>

        <section>
          <H2 n="2.3">Fees and tax in the back-test</H2>
          <ThreeCol rows={[
            { label: "Fees paid over the back-test", get: (s) => money(s?.figures?.backtest?.fees_paid) },
            { label: "Return lost to fees and trading costs, per year", get: (s) => pct(s?.figures?.backtest?.fee_and_cost_drag, 2) },
            { label: "Return lost to tax, per year", get: (s) => pct(s?.figures?.backtest?.tax_drag, 2) },
          ]} cur={cur} adv={adv} opt={opt} threeWay={threeWay} />
          <Note>
            Drag = how much a year fees or tax took off the return, over the{" "}
            {cur?.figures?.backtest?.window?.months ?? "—"}-month back-test (page 4).
          </Note>
        </section>

      </Content>

      <Foot n={2} />
    </Sheet>
  );
}

const COSTRAMP = ["var(--forest)", "var(--lime)", "var(--moss)", "var(--lime-2)", "var(--line-2)"];

function CostBar({ cats, total }: { cats: { k: string; v: number }[]; total: number }) {
  if (!cats.length || total <= 0) return null;
  return (
    <div className="stack" role="img" aria-label="Share of the up-front transition cost by item">
      {cats.map((r, i) => (
        <div key={r.k} style={{
          flex: r.v, background: COSTRAMP[i % COSTRAMP.length],
          minWidth: r.v / total < 0.06 ? 8 : undefined,
        }} />
      ))}
    </div>
  );
}

/** The design's cost card: a --paper tile with a 4px top rule, the figure at
 *  19px in its portfolio's ink, and a bar under each row scaled to the largest
 *  of the three so the gap between them is visible, not just stated. The
 *  "total" card is the dark variant, with the cheapest figure in lime. */
const DOT: Record<string, string> = { cur: "d-cur", pi: "d-pro", opt: "d-opt" };
const INK: Record<string, string> = { cur: "k-cur", pi: "k-pro", opt: "k-opt" };
const BAR: Record<string, string> = { cur: "var(--cur)", pi: "var(--pro)", opt: "var(--opt)" };

function TaxCard({ title, sub, field, cur, adv, opt, threeWay, dark }: {
  title: string; sub: string; field: keyof NonNullable<ScoreEntry["figures"]>["retirement"] | string;
  cur?: ScoreEntry; adv?: ScoreEntry; opt?: ScoreEntry; threeWay: boolean; dark?: boolean;
}) {
  const read = (s?: ScoreEntry) =>
    (s?.figures?.retirement as Record<string, unknown> | undefined)?.[field as string] as number | null | undefined;

  const ps = trio(cur, adv, opt, threeWay);
  const vals = ps.map((p) => read(p.s));
  const live = vals.filter((v) => has(v)).map(Number);
  const max = live.length ? Math.max(...live) : 0;
  // These are all costs, so the smallest is the good one.
  const best = live.length ? Math.min(...live) : null;

  return (
    <div className={`card${dark ? " dk" : ""}`}>
      <div>
        <h3>{title}</h3>
        <span className="cap">{sub}</span>
      </div>
      <div className="rows">
        {ps.map((p, i) => {
          const v = vals[i];
          const w = max > 0 && has(v) ? (Number(v) / max) * 100 : 0;
          const isBest = best !== null && has(v) && Number(v) === best;
          return (
            <div className="row" key={p.key}>
              <span><i className={`d ${DOT[p.key]}`} />{p.head}</span>
              <b className={dark ? (isBest ? "glow" : "") : INK[p.key]}>{moneyShort(v)}</b>
              <u><i style={{ width: `${w.toFixed(1)}%`, background: dark && p.key === "cur" ? "#fff" : BAR[p.key] }} /></u>
            </div>
          );
        })}
      </div>
    </div>
  );
}

function TaxSentence({ adv }: { adv?: ScoreEntry }) {
  const tc = criterion(adv, "tax_costs");
  const share = adv?.paired_vs_ci?.lifetime_tax_lower_share;
  const w = criterion(adv, "wealth");
  if (!tc) return <>{MISSING}</>;
  const less = has(tc.d) && Number(tc.d) > 0;
  const diff = has(tc.a) && has(tc.b) ? Math.abs(Number(tc.b) - Number(tc.a)) : null;
  return (
    <>
      The proposal pays {less ? "less" : "more"} over the plan
      {diff !== null && <>: {moneyShort(diff)} {less ? "less" : "more"} in the typical scenario</>}
      {has(share) && <>, and {less ? "less" : "more"} in {pct(share, 0)} of scenarios</>}.
      {w?.status === "worse" && <> It comes with lower after-tax wealth (page 3).</>}
      {w?.status === "better" && <> It also leaves more after-tax wealth (page 3).</>}
    </>
  );
}

/** A label and one cell per portfolio -- the shape used on pages 2 and 3. */
function ThreeCol({ rows, cur, adv, opt, threeWay, headers }: {
  rows: { label: string; get: (s?: ScoreEntry) => React.ReactNode }[];
  cur?: ScoreEntry; adv?: ScoreEntry; opt?: ScoreEntry; threeWay: boolean; headers?: boolean;
}) {
  const ps = trio(cur, adv, opt, threeWay);
  const cols = `minmax(0,1fr) ${ps.map(() => "110px").join(" ")}`;
  return (
    <div style={{ display: "grid", gridTemplateColumns: cols }}>
      <span style={TH} />
      {ps.map((p) => (
        <span key={p.key} style={{ ...TH, textAlign: "right", color: p.tone }}>
          {headers === false ? "" : p.head}
        </span>
      ))}
      {rows.map((r) => (
        <Fragment key={r.label}>
          <span style={TD}>{r.label}</span>
          {ps.map((p) => (
            <span key={p.key} style={{ ...TD, textAlign: "right" }}>{r.get(p.s)}</span>
          ))}
        </Fragment>
      ))}
    </div>
  );
}

/* ══════════════════════ page 3 ══════════════════════ */

function Page3({ cur, adv, opt, threeWay }: {
  cur?: ScoreEntry; adv?: ScoreEntry; opt?: ScoreEntry; threeWay: boolean;
}) {
  const R = cur?.figures?.retirement;
  const paths = R?.paths, lastAge = R?.last_age;
  const flow = R?.cashflow_by_age ?? [];
  const firstSpend = flow.find((r) => has(r.target_amount_after_tax) && Number(r.target_amount_after_tax) > 0);
  const ss = flow.find((r) => has(r.social_security) && Number(r.social_security) > 0);
  const ps = trio(cur, adv, opt, threeWay);

  // The checkpoint ages the contract names, kept only where the run reaches.
  const inHorizon = [60, 70, 80, 90].filter((a) => !has(lastAge) || a <= Number(lastAge));
  // An age the client has already passed has no figure of any kind in any
  // portfolio. If NO age has one, keep them all, so the table can say so.
  const withFigures = inHorizon.filter((a) => ps.some((p) => {
    const r = p.s?.figures?.retirement;
    return r?.success_by_age?.[String(a)] != null
      || [r?.wealth_fan_after_tax, r?.wealth_fan].some((f) => {
        const i = f?.ages?.indexOf(a) ?? -1;
        return i >= 0 && f?.middle?.[i] != null;
      });
  }));
  const checkpoints = withFigures.length ? withFigures : inHorizon;

  return (
    <Sheet>
      <PageHead n={3} kick="Will the money last?" title="Retirement income sustainability">
        We stress-tested {threeWay ? "all three portfolios" : "both portfolios"} across the same{" "}
        {has(paths) ? Number(paths).toLocaleString("en-US") : MISSING} simulated market scenarios
        {has(lastAge) && <> from today to age {Math.round(Number(lastAge))}</>}. In each scenario the
        household withdraws{" "}
        {firstSpend ? <>{money(firstSpend.target_amount_after_tax)} a year after tax from age {firstSpend.age}</> : MISSING}
        {ss && <>, Social Security pays {money(ss.social_security)} a year from {ss.age}</>},
        required minimum distributions begin at 75, and tax is recalculated every year. The
        &ldquo;median case&rdquo; is the middle outcome; the shaded range holds 8 in 10 outcomes
        for the current portfolio.
      </PageHead>
      <Content>

        <section>
          <FanChart ps={ps} title="Gross vs after-tax portfolio value, by age" />
        </section>

        <section>
          <H2 sm>Projected outcomes at checkpoint ages</H2>
          <CheckpointTable ps={ps} ages={checkpoints} need={firstSpend?.target_amount_after_tax} />
          <Note>
            CI = current investments; PI = proposed investments. Values are the median case.
            After-tax value deducts the tax still owed on 401(k) and IRA savings.
          </Note>
        </section>

        <section>
          <H2 sm>Retirement income</H2>
          <ThreeCol cur={cur} adv={adv} opt={opt} threeWay={threeWay} rows={[
            {
              label: "Yearly spending supported, after tax (middle; low–high)",
              get: (s) => {
                const y = s?.figures?.retirement?.yearly_amount;
                if (!y || !has(y.middle)) return MISSING;
                const lo = y.lowest_tenth, hi = y.highest_tenth;
                return <>
                  <b>{money(y.middle)}</b>
                  {has(lo) && has(hi) && <span style={{ color: C.mute }}> ({moneyShort(lo)}–{moneyShort(hi)})</span>}
                </>;
              },
            },
            { label: "Income need covered in the first withdrawal year", get: (s) => pct(s?.figures?.retirement?.need_covered_share, 0) },
            { label: "Essential spending met every year (scenarios)", get: (s) => pct(s?.figures?.retirement?.essential_spending_met, 0) },
            {
              label: "If savings run short: first year it happens",
              get: (s) => {
                const r = s?.figures?.retirement?.if_it_runs_out_age;
                return has(r?.middle) ? <>Age {Math.round(Number(r?.middle))}</> : "Does not run short";
              },
            },
            {
              label: "Withdrawals: taxable · tax-deferred · Roth",
              get: (s) => {
                const w = s?.figures?.retirement?.withdrawals_by_pool_median;
                if (!w) return MISSING;
                const tot = Object.values(w).reduce((a, b) => a + Number(b || 0), 0);
                if (tot <= 0) return MISSING;
                const g = (k: string) => pct(Number(w[k] ?? 0) / tot, 0);
                return `${g("taxable")} · ${g("tax_deferred")} · ${g("roth")}`;
              },
            },
          ]} />
          <Note>
            Withdrawals follow a fixed order: required distributions first, then taxable accounts,
            then tax-deferred accounts and, last, Roth accounts.
          </Note>
        </section>

      </Content>

      <Foot n={3} />
    </Sheet>
  );
}

type Port = { key: string; head: string; s?: ScoreEntry; tone: string };

/** The after-tax median for each portfolio, over an 80% band for the current
 *  one. Drawn from `wealth_fan_after_tax`; the gross fan is overlaid dashed
 *  only when the run actually carries it, so a missing gross fan leaves the
 *  chart honest instead of drawing the same line twice. */
function FanChart({ ps, title }: { ps: Port[]; title?: string }) {
  const base = ps[0]?.s?.figures?.retirement?.wealth_fan_after_tax;
  const ages = base?.ages ?? [];
  if (!ages.length) {
    return <div style={{ height: 180, display: "grid", placeItems: "center", color: C.mute, fontSize: 11 }}>
      The scenario chart is {MISSING_PROSE} for this run.
    </div>;
  }
  const W = 744, H = 190, M = { t: 10, r: 8, b: 20, l: 46 };
  const PW = W - M.l - M.r, PH = H - M.t - M.b;

  /* The axis is scaled to the MEDIANS, not to the top of the band.
     `highest_tenth` here reaches $113.4M against medians of $3-5M -- a few
     lucky paths compounding for 66 years -- and scaling to it drew every
     median as a flat line on the baseline, which is the one thing this
     chart exists to show. The band is still drawn and simply runs off the
     top, clipped, with the axis labelled "+" to say so. */
  const mids: number[] = [];
  for (const p of ps) {
    const f = p.s?.figures?.retirement?.wealth_fan_after_tax;
    const g = p.s?.figures?.retirement?.wealth_fan;
    for (const arr of [f?.middle, g?.middle]) if (arr) mids.push(...arr.filter(Number.isFinite));
  }
  const topMedian = Math.max(...mids, 1);
  const hi = topMedian * 1.45;
  const bandTop = Math.max(...(base?.highest_tenth ?? []).filter(Number.isFinite), 0);
  const clipped = bandTop > hi;
  const a0 = ages[0], a1 = ages[ages.length - 1];
  const X = (a: number) => M.l + ((a - a0) / Math.max(1, a1 - a0)) * PW;
  const Y = (v: number) => M.t + (1 - v / hi) * PH;
  const line = (arr?: number[]) =>
    arr ? ages.map((a, i) => `${X(a).toFixed(1)},${Y(arr[i] ?? 0).toFixed(1)}`).join(" ") : "";

  const band = base?.lowest_tenth && base?.highest_tenth
    ? `${ages.map((a, i) => `${X(a).toFixed(1)},${Y(base.highest_tenth![i] ?? 0).toFixed(1)}`).join(" ")} ` +
      `${[...ages].reverse().map((a, i) => {
        const j = ages.length - 1 - i;
        return `${X(a).toFixed(1)},${Y(base.lowest_tenth![j] ?? 0).toFixed(1)}`;
      }).join(" ")}`
    : "";

  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => f * hi);
  const xticks = ages.filter((a) => a % 10 === 0);

  /* The design seats this chart in a panel with its heading and a VERTICAL
     legend down the left, not a legend strip above a full-width chart. */
  return (
    <section
      className="panel"
      style={{
        display: "grid", gridTemplateColumns: "150px minmax(0,1fr)",
        gap: "4px 16px", alignItems: "center",
      }}
    >
      <div style={{ display: "flex", flexDirection: "column", gap: 10, paddingTop: 2 }}>
        {title && <h2 className="h2" style={{ fontSize: 14.5, lineHeight: 1.2 }}>{title}</h2>}
        <div className="legend" style={{ flexDirection: "column", gap: 5, fontSize: 9.5 }}>
          {ps.map((p) => (
            <span key={p.key}>
              <i style={{ width: 16, height: 3.5, borderRadius: 2, background: p.tone, display: "inline-block" }} />
              {p.head} median, after tax
            </span>
          ))}
          {base?.lowest_tenth && (
            <span>
              <i style={{ width: 16, height: 10, borderRadius: 2, background: "rgba(31,92,26,.16)", display: "inline-block" }} />
              Current 80% range
            </span>
          )}
          {ps.some((p) => p.s?.figures?.retirement?.wealth_fan) && (
            <span>
              <i style={{
                width: 16, height: 0, borderTop: "2px dashed var(--muted)",
                display: "inline-block", alignSelf: "center",
              }} />
              Gross, before tax (dashed)
            </span>
          )}
        </div>
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} width="86%" style={{ display: "block", overflow: "visible", justifySelf: "center" }} role="img"
           aria-label="Portfolio value by age, median and 80% range">
        <defs>
          <clipPath id="fanclip">
            <rect x={M.l} y={M.t} width={PW} height={PH} />
          </clipPath>
        </defs>
        {ticks.map((t, i) => (
          <g key={i}>
            <line x1={M.l} x2={M.l + PW} y1={Y(t)} y2={Y(t)} stroke={C.hair} strokeWidth={1} />
            <text x={M.l - 6} y={Y(t) + 3} textAnchor="end" fontSize={8.5} fill={C.mute}>
              {moneyShort(t)}{clipped && i === ticks.length - 1 ? "+" : ""}
            </text>
          </g>
        ))}
        {band && <polygon points={band} fill="#D7E8DE" opacity={0.75} clipPath="url(#fanclip)" />}
        {ps.map((p) => {
          const g = p.s?.figures?.retirement?.wealth_fan?.middle;
          return g ? <polyline key={`g${p.key}`} points={line(g)} fill="none" stroke={p.tone}
                               strokeWidth={1.4} strokeDasharray="4 3" opacity={0.75} /> : null;
        })}
        {ps.map((p) => (
          <polyline key={p.key} points={line(p.s?.figures?.retirement?.wealth_fan_after_tax?.middle)}
                    fill="none" stroke={p.tone} strokeWidth={2} strokeLinejoin="round" />
        ))}
        {xticks.map((a) => (
          <text key={a} x={X(a)} y={H - 6} textAnchor="middle" fontSize={8.5} fill={C.mute}>{a}</text>
        ))}
      </svg>
    </section>
  );
}

function CheckpointTable({ ps, ages, need }: { ps: Port[]; ages: number[]; need?: number | null }) {
  const at = (s: ScoreEntry | undefined, which: "wealth_fan_after_tax" | "wealth_fan", age: number) => {
    const f = s?.figures?.retirement?.[which];
    const i = f?.ages?.indexOf(age) ?? -1;
    return i >= 0 ? f?.middle?.[i] : null;
  };
  const success = (s: ScoreEntry | undefined, age: number) => {
    const m = s?.figures?.retirement?.success_by_age;
    return m ? m[String(age)] : null;
  };
  if (!ages.length) return <Note>No checkpoint age falls inside this run&rsquo;s horizon.</Note>;

  /* The design's shape: ages across as column groups, the portfolios (CI / PI /
     OPT) repeated under each, alternate groups washed with --paper so the eye
     keeps its place across twelve narrow columns. */
  const per = ps.length;
  const shade = (i: number): React.CSSProperties =>
    i % 2 === 1 ? { background: "var(--paper)" } : {};
  const KEY: Record<string, string> = { cur: "CI", pi: "PI", opt: "OPT" };
  const TONE: Record<string, string> = { cur: "k-cur", pi: "k-pro", opt: "k-opt" };

  const MEASURES: { label: string; get: (s: ScoreEntry | undefined, a: number) => React.ReactNode }[] = [
    { label: "After-tax value",
      get: (s, a) => moneyShort(at(s, "wealth_fan_after_tax", a)) },
    { label: "Gross value, before tax",
      get: (s, a) => moneyShort(at(s, "wealth_fan", a)) },
    { label: need ? `Chance the ${moneyShort(need)} yearly withdrawal is fully met` : "Chance the withdrawal is fully met",
      get: (s, a) => pct(success(s, a), 0) },
  ];

  return (
    <div
      className="tbl"
      style={{
        gridTemplateColumns: `minmax(0,2.5fr) repeat(${ages.length * per},minmax(0,.58fr))`,
        fontSize: 10,
      }}
    >
      <span className="th first" style={{ gridRow: "span 2" }} />
      {ages.map((a, gi) => (
        <b key={a} className="c" style={{
          gridColumn: `span ${per}`, fontSize: 12.5, fontWeight: 800,
          borderBottom: "1px solid var(--line-2)", padding: "3px 4px", ...shade(gi),
        }}>Age {a}</b>
      ))}
      {ages.flatMap((a, gi) => ps.map((p, pi) => (
        <span
          key={`h${a}${p.key}`}
          className={`th r ${TONE[p.key] ?? ""}${gi === ages.length - 1 && pi === per - 1 ? " last" : ""}`}
          style={{ padding: "4px 4px 5px", ...shade(gi) }}
        >{KEY[p.key] ?? p.head}</span>
      )))}

      {MEASURES.map((m) => {
        const cells = ages.flatMap((a, gi) => ps.map((p, pi) => ({
          k: `${m.label}${a}${p.key}`, v: m.get(p.s, a), gi,
          last: gi === ages.length - 1 && pi === per - 1,
        })));
        /* A measure the run cannot fill at ANY age says so once. Twelve cells
           each reading "not available" is the same fact repeated until it
           looks like a fault in the document rather than a gap in the data. */
        const allMissing = cells.every((c) => c.v === MISSING);
        return (
          <span key={m.label} style={{ display: "contents" }}>
            <span className="first" style={{ fontWeight: 600 }}>{m.label}</span>
            {allMissing ? (
              <span className="r last" style={{ gridColumn: `2 / -1`, color: "var(--muted)" }}>
                {MISSING_PROSE} for this run
              </span>
            ) : cells.map((c) => (
              <span
                key={c.k}
                className={`r${c.last ? " last" : ""}`}
                style={{ padding: c.last ? "4px 0 4px 3px" : "4px 4px 4px 3px", ...shade(c.gi) }}
              >{c.v}</span>
            ))}
          </span>
        );
      })}
    </div>
  );
}

/* ══════════════════════ page 4 ══════════════════════ */

/* windowReturn / annualise / volatility / maxDrawdown now live in
   `lib/series.ts`, shared with the analysis dashboard so that both pages
   compute a period's return and risk the same way. */

const SHOCKS: [string, string][] = [
  ["q4_2018", "Late-2018 sell-off"],
  ["covid_2020", "Covid crash, 2020"],
  ["rates_inflation_2022", "Rates and inflation, 2022"],
];

function Page4({ per, cur, adv, opt, threeWay }: {
  per: Persona | null; cur?: ScoreEntry; adv?: ScoreEntry; opt?: ScoreEntry; threeWay: boolean;
}) {
  const ps = trio(cur, adv, opt, threeWay);
  const B = cur?.figures?.backtest;
  const w = B?.window;
  const g0 = B?.charts?.growth_of_1?.after_tax;
  const startValue = B?.start_value;
  /* "worth X after the tax and charges due if it were all sold today".
     PROPOSAL_FIELDS.md derives this as end_value_after_tax divided by the
     LAST value of growth_of_1.after_tax -- that ratio is what the series was
     scaled by, so dividing recovers the after-tax value at the start. Using
     the first element instead gave $941,893 against a $939,638 portfolio,
     i.e. a liquidation that gains money, which is the opposite of the point
     the sentence is making. */
  const lastG = g0?.length ? g0[g0.length - 1] : null;
  const afterTaxStart =
    has(B?.end_value_after_tax) && has(lastG) && Number(lastG) !== 0
      ? Number(B?.end_value_after_tax) / Number(lastG)
      : null;

  const periods: { label: string; months: number }[] = [
    { label: "1 year", months: 12 },
    { label: "3 years", months: 36 },
    { label: "5 years", months: 60 },
  ];
  const full = g0?.length ? g0.length - 1 : 0;
  if (full > 0) periods.push({ label: `${(full / 12).toFixed(1)} years*`, months: full });

  const limit = per?.risk?.max_tolerable_loss;

  return (
    <Sheet>
      <PageHead n={4} kick="How it would have gone" title="Historical back-test">
        We back-tested {threeWay ? "all three portfolios" : "both portfolios"} against actual monthly
        fund prices{w?.start && w?.end && <> from {w.start} to {w.end} ({w.months} months)</>}, starting
        from the same {money(startValue)} portfolio
        {afterTaxStart !== null && <>, worth {money(afterTaxStart)} after the tax and charges due if it
        were all sold</>}. Results are net of fees, tax and transition costs, and each month&rsquo;s value
        is the after-tax liquidation value. Past performance is evidence, not a guarantee of future results.
      </PageHead>
      <Content>

        <section>
          <H2 sm>After-tax portfolio value, monthly</H2>
          <div className="panel"><MonthlyChart ps={ps} startValue={startValue} /></div>
        </section>

        <section>
          <H2 sm>Results by period</H2>
          <div style={{ display: "grid", gridTemplateColumns: `minmax(0,1.2fr) repeat(${ps.length * 2}, 56px) 96px 110px`, fontSize: 10.5 }}>
            {/* Without this row the three Cumul./A year pairs are
                indistinguishable: a reader cannot tell which portfolio a
                column belongs to. */}
            <span style={{ ...TH, borderBottom: "none" }} />
            {ps.map((p) => (
              <span key={`g${p.key}`} style={{ ...TH, gridColumn: "span 2", textAlign: "center", borderBottom: "none", color: p.tone }}>
                {p.key === "cur" ? "CI" : p.key === "pi" ? "PI" : "OPT"}
              </span>
            ))}
            <span style={{ ...TH, borderBottom: "none" }} />
            <span style={{ ...TH, borderBottom: "none" }} />

            <span style={TH}>Period</span>
            {ps.flatMap((p) => [
              <span key={`${p.key}c`} style={{ ...TH, textAlign: "right", color: p.tone }}>Cumul.</span>,
              <span key={`${p.key}a`} style={{ ...TH, textAlign: "right", color: p.tone }}>A year</span>,
            ])}
            <span style={{ ...TH, textAlign: "right" }}>Volatility</span>
            <span style={{ ...TH, textAlign: "right" }}>Max drawdown</span>
            {periods.map((pd) => {
              const cums = ps.map((p) => windowReturn(p.s?.figures?.backtest?.charts?.growth_of_1?.after_tax, pd.months));
              const best = Math.max(...cums.map((c) => (c === null ? -Infinity : c)));
              return (
                <span key={pd.label} style={{ display: "contents" }}>
                  <span style={{ ...TD, fontSize: 10.5, fontWeight: 600 }}>{pd.label}</span>
                  {ps.map((p, i) => {
                    const cum = cums[i];
                    const win = cum !== null && cum === best;
                    return (
                      <span key={`${p.key}${pd.label}`} style={{ display: "contents" }}>
                        <span style={{ ...TD, textAlign: "right", fontSize: 10.5, fontWeight: win ? 700 : 400, color: win ? C.green : C.ink, background: win ? "#F2F8F4" : undefined }}>
                          {cum === null ? MISSING : pct(cum)}
                        </span>
                        <span style={{ ...TD, textAlign: "right", fontSize: 10.5, fontWeight: win ? 700 : 400, color: win ? C.green : C.ink, background: win ? "#F2F8F4" : undefined }}>
                          {cum === null ? "" : pct(annualise(cum, pd.months))}
                        </span>
                      </span>
                    );
                  })}
                  <span style={{ ...TD, textAlign: "right", fontSize: 10, color: C.mute }}>
                    {ps.map((p) => {
                      const v = volatility(p.s?.figures?.backtest?.charts?.growth_of_1?.net_fees, pd.months);
                      return v === null ? "—" : (v * 100).toFixed(1);
                    }).join(" · ")}
                  </span>
                  <span style={{ ...TD, textAlign: "right", fontSize: 10, color: C.mute }}>
                    {ps.map((p) => {
                      const d = maxDrawdown(p.s?.figures?.backtest?.charts?.growth_of_1?.net_fees, pd.months);
                      return d === null ? "—" : (d * 100).toFixed(1);
                    }).join(" · ")}
                  </span>
                </span>
              );
            })}
          </div>
          <Note>
            Volatility and maximum drawdown are shown as {ps.map((p) => p.key === "cur" ? "CI" : p.key === "pi" ? "PI" : "OPT").join(" · ")},
            measured after fees, as percentages. Shaded: the portfolio with the higher cumulative return.
            {full > 0 && <> *Full {full}-month common data history.</>}
          </Note>
        </section>

        <section>
          <H2 sm>Market shocks and liquidity</H2>
          <div style={{ display: "grid", gridTemplateColumns: `minmax(0,1.3fr) repeat(${ps.length}, 1fr) 76px`, fontSize: 10.5 }}>
            <span style={TH}>Episode</span>
            {ps.map((p) => <span key={p.key} style={{ ...TH, textAlign: "right", color: p.tone }}>
              {p.key === "cur" ? "CI" : p.key === "pi" ? "PI" : "OPT"}</span>)}
            <span style={{ ...TH, textAlign: "right" }}>60/40</span>
            {SHOCKS.map(([k, label]) => {
              const any = ps.some((p) => p.s?.figures?.backtest?.stress?.[k]);
              // An episode before the price history starts is left out, not
              // shown as a zero.
              if (!any) return null;
              return (
                <span key={k} style={{ display: "contents" }}>
                  <span style={TD}>{label}</span>
                  {ps.map((p) => {
                    const e = p.s?.figures?.backtest?.stress?.[k];
                    return <span key={p.key} style={{ ...TD, textAlign: "right", fontSize: 10.5 }}>
                      {e ? <>{pct(e.return)}{has(e.months_to_recover) && <> · {Math.round(Number(e.months_to_recover))} mo</>}</> : MISSING}
                    </span>;
                  })}
                  <span style={{ ...TD, textAlign: "right", fontSize: 10.5, color: C.mute }}>
                    {pct(ps[0].s?.figures?.backtest?.stress?.[k]?.benchmark_60_40)}
                  </span>
                </span>
              );
            })}
            <span style={{ ...TD, fontWeight: 700, background: "#F7F8F7" }}>Locked up</span>
            {ps.map((p) => (
              <span key={p.key} style={{ ...TD, textAlign: "right", background: "#F7F8F7" }}>
                {pct(p.s?.figures?.backtest?.locked_share, 0)}
              </span>
            ))}
            <span style={{ ...TD, background: "#F7F8F7" }} />
          </div>
          <Note>
            Fall in each episode after fees · months to recover. Locked up = can only be sold with a
            penalty. 60/40 = 60% US shares, 40% US bonds.
          </Note>
        </section>

        {/* `.says li` is a 22px/1fr grid whose first cell is the counter badge,
            so everything after it must be ONE element -- the design wraps each
            item's prose in a single <span>. Without that wrapper each run of
            text becomes its own grid item and the sentence sets one word to a
            line. */}
        <section className="says">
          <h3>What the numbers say</h3>
          <ol>
            <li>
              <span>
                <b>Return:</b>{" "}
                {(() => {
                  const wins = periods.filter((pd) => {
                    const a = windowReturn(cur?.figures?.backtest?.charts?.growth_of_1?.after_tax, pd.months);
                    const b = windowReturn(adv?.figures?.backtest?.charts?.growth_of_1?.after_tax, pd.months);
                    return a !== null && b !== null && a > b;
                  }).length;
                  return <>the current portfolio finished ahead in {wins} of {periods.length} periods, after all costs.</>;
                })()}
              </span>
            </li>
            <li>
              <span>
                <b>Risk:</b> the largest fall from a peak was{" "}
                {pct(cur?.figures?.backtest?.max_drawdown)} for the current portfolio and{" "}
                {pct(adv?.figures?.backtest?.max_drawdown)} for the proposal
                {has(limit) && <>, against the client&rsquo;s {pct(limit, 0)} limit:{" "}
                  {[cur, adv].every((s) => has(s?.figures?.backtest?.max_drawdown)
                    && Math.abs(Number(s?.figures?.backtest?.max_drawdown)) <= Number(limit))
                    ? "both within it" : "not both within it"}</>}.
              </span>
            </li>
            {threeWay && (
              <li>
                <span>
                  <b>Optimised portfolio:</b> its own history is shown alongside; where its
                  holdings match the current portfolio the two lines coincide.
                </span>
              </li>
            )}
          </ol>
        </section>

      </Content>

      <Foot n={4} />
    </Sheet>
  );
}

function MonthlyChart({ ps, startValue }: { ps: Port[]; startValue?: number | null }) {
  const months = ps[0]?.s?.figures?.backtest?.charts?.months ?? [];
  const series = ps.map((p) => ({
    ...p, v: (p.s?.figures?.backtest?.charts?.growth_of_1?.after_tax ?? [])
      .map((g) => (has(startValue) ? g * Number(startValue) : g)),
  }));
  if (!months.length || !series[0].v.length) {
    return <div style={{ height: 170, display: "grid", placeItems: "center", color: C.mute, fontSize: 11 }}>
      The monthly series is {MISSING_PROSE} for this run.
    </div>;
  }
  const W = 744, H = 176, M = { t: 8, r: 54, b: 18, l: 52 };
  const PW = W - M.l - M.r, PH = H - M.t - M.b;
  const all = series.flatMap((s) => s.v).filter(Number.isFinite);
  const lo = Math.min(...all), hi = Math.max(...all);
  const X = (i: number) => M.l + (i / Math.max(1, months.length - 1)) * PW;
  const Y = (v: number) => M.t + (1 - (v - lo) / Math.max(1e-9, hi - lo)) * PH;
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => lo + f * (hi - lo));
  const years = months.map((m, i) => ({ m, i })).filter((x) => x.m.endsWith("-01"));

  return (
    <>
      <div className="legend" style={{ justifyContent: "flex-end", marginBottom: 2 }}>
        {series.map((s) => (
          <span key={s.key} style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
            <i style={{ width: 14, height: 2.5, background: s.tone, display: "inline-block" }} />
            {s.head} portfolio
          </span>
        ))}
      </div>
      <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} style={{ display: "block" }} role="img"
           aria-label="After-tax portfolio value, month by month">
        {ticks.map((t, i) => (
          <g key={i}>
            <line x1={M.l} x2={M.l + PW} y1={Y(t)} y2={Y(t)} stroke={C.hair} />
            <text x={M.l - 6} y={Y(t) + 3} textAnchor="end" fontSize={8.5} fill={C.mute}>{moneyShort(t)}</text>
          </g>
        ))}
        {series.map((s) => (
          <polyline key={s.key} fill="none" stroke={s.tone} strokeWidth={1.8} strokeLinejoin="round"
                    points={s.v.map((v, i) => `${X(i).toFixed(1)},${Y(v).toFixed(1)}`).join(" ")} />
        ))}
        {series.map((s) => {
          const last = s.v[s.v.length - 1];
          return <text key={s.key} x={M.l + PW + 5} y={Y(last) + 3} fontSize={9} fontWeight={700} fill={s.tone}>
            {moneyShort(last)}
          </text>;
        })}
        {years.map((y) => (
          <text key={y.m} x={X(y.i)} y={H - 5} textAnchor="middle" fontSize={8.5} fill={C.mute}>
            {y.m.slice(0, 4)}
          </text>
        ))}
      </svg>
    </>
  );
}

/* ══════════════════════ page 5 ══════════════════════ */

function Page5({ cmp, dec, per, cur, adv, opt, threeWay }: {
  cmp: ProposalComparison; dec: ProposalDecision | null; per: Persona | null;
  cur?: ScoreEntry; adv?: ScoreEntry; opt?: ScoreEntry; threeWay: boolean;
}) {
  const verdict = String(cmp.decision?.verdict ?? "");
  const retain = verdict === "keep" || verdict === "no_suitable_candidate";
  /* The counts must describe the portfolio the verdict NAMES, not the
     advisor's. On a run where the decider picked the optimiser's portfolio
     this read "worse on 2 of our 8 tests ... It is worse on none" in the
     same breath -- two different portfolios in one sentence. */
  const winnerEntry =
    (cmp.scorecard ?? []).find((s) => s.label === cmp.decision?.winner_label) ?? adv;
  const crits = (retain ? adv : winnerEntry)?.criteria ?? [];
  const subject = portfolioName(retain ? adv : winnerEntry, { lead: true });
  const worse = crits.filter((r) => r.status === "worse").length;
  const better = crits.filter((r) => r.status === "better").length;
  const same = crits.filter((r) => r.status === "same").length;
  /* `settings` is the contract's shape. `provenance` predates it and is
     kept only as a fallback: its `backtest_window` is an object, so every
     value taken from it goes through text(). */
  const prov = cmp.settings
    ?? (typeof cmp.provenance === "object" ? (cmp.provenance as RunSettings) : undefined);
  const fp = dec?.final_portfolio;
  const ps = trio(cur, adv, opt, threeWay);

  const rows: { label: string; get: (s?: ScoreEntry) => React.ReactNode; crit?: string }[] = [
    { label: "Up-front transition cost", get: (s) => money(s?.figures?.day0?.amount, { cents: true }) },
    { label: "After-tax wealth at the last age (median)", crit: "wealth", get: (s) => moneyShort(s?.figures?.retirement?.wealth_at_last_age_after_tax?.middle) },
    { label: "Spending fully funded to the last age", crit: "funded", get: (s) => pct(s?.figures?.retirement?.success_probability, 0) },
    { label: "Planned spending left unfunded", crit: "unfunded", get: (s) => pct(s?.figures?.retirement?.unfunded_share) },
    { label: "Lifetime tax and costs (median)", crit: "tax_costs", get: (s) => moneyShort(s?.figures?.retirement?.lifetime_tax_and_costs_median) },
    { label: "Back-test growth after fees", crit: "growth", get: (s) => has(s?.figures?.backtest?.cagr_net_fees) ? `${pct(s?.figures?.backtest?.cagr_net_fees)} a year` : MISSING },
    { label: "Back-test: largest fall from a peak", crit: "maxdd", get: (s) => pct(s?.figures?.backtest?.max_drawdown) },
    { label: "Time for a switch to pay back its cost", get: (s) => s === cur ? "Nothing to recover" : has(s?.break_even_age) ? `Age ${Math.round(Number(s?.break_even_age))}` : "Never" },
  ];

  return (
    <Sheet>
      {/* The design carries the conclusion INSIDE the dark band -- lime display
          title, the reasoning beside it, and the worse/better/same counts as
          three score cards -- rather than as a separate card on the white
          sheet. Same verdict, same counts, the design's arrangement. */}
      <header className="dark band" style={{ paddingBottom: 24 }}>
        <BrandRow tag="Client proposal · Final recommendation" />
        <div className="band-main" style={{ marginBottom: 14 }}>
          <span className="big-no">05</span>
          <div>
            <em className="kick">The decision</em>
            <h1>Final recommendation</h1>
          </div>
        </div>
        <div className="verdict" style={{ paddingTop: 16, borderTop: "1px solid rgba(255,255,255,.14)" }}>
          <div>
            <em className="kick">Conclusion</em>
            <div className="verdict-title">
              {retain ? "Retain the current portfolio" : `Switch to ${portfolioName(winnerEntry)}`}
            </div>
            <p>
              {crits.length > 0 && <>{subject} is worse on {worse} of our {crits.length} tests, better on{" "}
                {better} and the same on {same}. </>}
              {retain
                ? <>We recommend a switch only when a proposal is worse on none.</>
                : worse === 0
                  ? <>It is worse on none, which is what earns the move.</>
                  : <>A switch is recommended only when a proposal is worse on none.</>}
              {/* The engine writes its own reason as a sentence; the seeds basis
                  is a fragment. Joining them raw produced ". a single simulation
                  seed. Benchmark..." -- so the fragment is given a sentence. */}
              {cmp.decision?.reason && <> {sentence(cmp.decision.reason)}</>}
              {prov?.seeds?.basis && <> Run on {prov.seeds.basis}.</>}
            </p>
          </div>
          {crits.length > 0 && (
            <div className="score">
              <div><b>{worse}</b><span>Worse</span></div>
              <div><b>{better}</b><span>Better</span></div>
              <div><b>{same}</b><span>The same</span></div>
            </div>
          )}
        </div>
      </header>
      <Content gap={12}>

        <section>
          <H2>Key decision metrics: current, proposed and optimised</H2>
          {/* The design's .tbl, and its .win for the favourable cell -- mint
              fill with a lime edge -- rather than a flat tint. `tight` is the
              design's 5px row step; at 7px the footer fell off the sheet. */}
          <div className="tbl tight" style={{
            gridTemplateColumns: `minmax(0,2.3fr) repeat(${ps.length}, 1fr)`, fontSize: 12,
          }}>
            <span className="th first">Metric</span>
            {ps.map((p, i) => (
              <span key={p.key} className={`th r${i === ps.length - 1 ? " last" : ""}`}>
                <i className={`d ${DOT[p.key]}`} />{p.head}
              </span>
            ))}
            {rows.map((r) => {
              const c = r.crit ? criterion(adv, r.crit) : undefined;
              // Shaded only where the engine judged a real difference: never on
              // "same", which is the contract's rule.
              const won = (p: Port) =>
                !!c && c.status !== "same"
                && (p.key === "pi" ? c.status === "better" : c.status === "worse");
              return (
                <Fragment key={r.label}>
                  <span className="first" style={{ fontWeight: 600 }}>{r.label}</span>
                  {ps.map((p, i) => (
                    <span
                      key={p.key}
                      className={`r${i === ps.length - 1 ? " last" : ""}${won(p) ? " win" : ""}`}
                    >{r.get(p.s)}</span>
                  ))}
                </Fragment>
              );
            })}
          </div>
          <Note>Shaded: the more favourable result, only where the difference is larger than the uncertainty of the test.</Note>
        </section>

        <div style={{ display: "grid", gridTemplateColumns: "minmax(0,0.9fr) minmax(0,1.1fr)", gap: 24 }}>
          <section>
            <H2 sm>Final portfolio: {retain ? "current portfolio, unchanged" : "the proposal"}</H2>
            <Sleeves label="Today" mix={fp?.sleeves_before} />
            <Sleeves label="After the decision" mix={retain ? fp?.sleeves_before : fp?.sleeves_after} />
            <Note>
              {has(fp?.total_value) && <>Total value {money(fp?.total_value)}. </>}
              {/* "No trades" is only true when the decision is to keep. On a
                  switch an empty list means the run did not carry the trades,
                  which is a different statement and must not be reported as
                  "the client keeps every holding as it is". */}
              {(fp?.trades?.length ?? 0) > 0
                ? `${fp?.trades?.length} trades across ${new Set((fp?.trades ?? []).map((t) => t.account)).size} accounts.`
                  + (() => {
                      /* Who places them. An employer plan or a held-away
                         account is outside our discretion, so those trades are
                         the client's to make -- a list that does not say so
                         reads as though the advisor will do all of it. */
                      const mine = (fp?.trades ?? []).filter((t) => t.executed_by === "client").length;
                      return mine ? ` ${mine} of them are in accounts the client places themselves.` : "";
                    })()
                : retain
                  ? "No trades: the client keeps every holding as it is."
                  : `The trade list is ${MISSING_PROSE} for this run.`}
            </Note>
          </section>

          <section>
            <H2 sm>Assumptions and data</H2>
            <Facts rows={[
              ["Valuation date", [typeof per?.valuation_date === "string" ? per.valuation_date : null, has(per?.tax_year) ? `tax year ${per?.tax_year}` : null].filter(Boolean).join(" · ") || MISSING],
              ["Projection", has(prov?.paths)
                ? `${Number(prov?.paths).toLocaleString("en-US")} market scenarios${has(prov?.last_age) ? ` to age ${prov?.last_age}` : ""}${has(prov?.seeds_run) ? `, run ${prov?.seeds_run} time${Number(prov?.seeds_run) > 1 ? "s" : ""} independently` : ""}`
                : MISSING],
              ["Back-test", text(prov?.backtest_window ?? cur?.figures?.backtest?.window)],
              ["Tax", per?.household?.state
                ? `federal and ${STATE[per.household.state] ?? per.household.state} rules, recalculated every year`
                : "federal and state rules, recalculated every year"],
              ["Rebalancing", text(cmp.rebalancing_rule)],
              ["Decision rule", prov?.mode === "dominance"
                ? "a switch only when a proposal is worse on none of the tests; the result must hold on every independent run"
                : text(prov?.mode)],
            ]} />
          </section>
        </div>

      </Content>

      <Foot n={5} />
    </Sheet>
  );
}

/* Named sleeves keep a fixed colour so "Equity" is the same green on both
 * bars. Anything else -- the engine also reports by asset class, whose keys
 * are not these -- falls back to the shared ramp BY POSITION rather than to
 * one grey, which is what turned every bar on this run the same colour. */
const SLEEVE_COLOR: Record<string, string> = {
  Equity: C.green, equity: C.green, stocks: C.green,
  Cash: C.mid, cash: C.mid,
  Bonds: C.light, bonds: C.light,
  Annuity: C.grey, annuity: C.grey, Other: C.pale, other: C.pale,
};
const sleeveColor = (k: string, i: number) => SLEEVE_COLOR[k] ?? RAMP[i % RAMP.length];

/** A portfolio's name as a client should read it.
 *
 *  Engine labels are not written for clients: this run calls the advisor's
 *  proposal "pi.json", after the uploaded file, and it reached the first line
 *  of the conclusion as "pi.json is worse on 2 of our 8 tests". A label is
 *  used only when it looks like a name -- no file extension, no path -- and
 *  otherwise the portfolio is described by what it IS. */
function portfolioName(s?: ScoreEntry, opts: { lead?: boolean } = {}): string {
  const label = (s?.label ?? "").trim();
  /* A forward slash is not evidence of a file path: "Benchmark 1/N" is the
     engine's name for the equal-weight benchmark, and rejecting every slash
     turned the run's actual recommendation into the generic "the optimised
     portfolio". Only a file extension or a Windows separator disqualifies a
     label. */
  const usable = label && !/\.(json|csv|ya?ml|txt)$/i.test(label) && !label.includes("\\");
  if (usable) return label;
  const byKindName: Record<string, string> = {
    current: "the current portfolio",
    advisor: "the proposal",
    optimiser: "the optimised portfolio",
  };
  const name = byKindName[String(s?.kind ?? "")] ?? "the proposal";
  return opts.lead ? name.charAt(0).toUpperCase() + name.slice(1) : name;
}

/** A fragment from the engine turned into a sentence. */
const sentence = (s: string) => {
  const t = s.trim();
  if (!t) return t;
  return t.charAt(0).toUpperCase() + t.slice(1) + (/[.!?]$/.test(t) ? "" : ".");
};

function Sleeves({ label, mix }: { label: string; mix?: Record<string, number> }) {
  const rows = Object.entries(mix ?? {}).filter(([, v]) => Number(v) > 0.0005)
    .sort((a, b) => Number(b[1]) - Number(a[1]));
  return (
    <div style={{ marginTop: 6 }}>
      <div style={{ fontSize: 8.5, fontWeight: 700, letterSpacing: "0.1em", textTransform: "uppercase", color: C.mute }}>
        {label}
      </div>
      {rows.length === 0
        ? <div style={{ fontSize: 10.5, color: C.mute }}>{MISSING}</div>
        : (
          <>
            <div style={{ display: "flex", gap: 2, height: 12, marginTop: 3 }}>
              {rows.map(([k, v], i) => (
                <div key={k} title={`${k} ${pct(v, 0)}`} style={{
                  flex: Number(v), background: sleeveColor(k, i), borderRadius: 3,
                }} />
              ))}
            </div>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 10, marginTop: 4, fontSize: 9.5, color: C.body }}>
              {rows.slice(0, 4).map(([k, v], i) => (
                <span key={k} style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
                  <i style={{ width: 8, height: 8, borderRadius: 2, background: sleeveColor(k, i) }} />
                  {assetName(k)} {pct(v, 0)}
                </span>
              ))}
            </div>
          </>
        )}
    </div>
  );
}

function Facts({ rows }: { rows: [string, string][] }) {
  return (
    <div style={{ display: "grid", gridTemplateColumns: "92px minmax(0,1fr)", fontSize: 10.5 }}>
      {rows.map(([k, v]) => (
        <span key={k} style={{ display: "contents" }}>
          <span style={{ ...TD, fontWeight: 700, fontSize: 10.5 }}>{k}</span>
          <span style={{ ...TD, color: C.body, fontSize: 10.5, paddingLeft: 8 }}>{v}</span>
        </span>
      ))}
    </div>
  );
}

function Gate({ children }: { children: React.ReactNode }) {
  return (
    <div style={{ padding: 60, fontFamily: "system-ui", maxWidth: "60ch" }}>
      <p>{children}</p>
      <Link href="/client/">&larr; Start an analysis</Link>
    </div>
  );
}

/* ---- naming ------------------------------------------------------------- */

/** Asset-class keys in the client's language. An unmapped key is shown as it
 *  came, rather than hidden: a class we cannot name is still a class the
 *  client holds. */
const ASSET: Record<string, string> = {
  us_large_cap: "US large-company stocks",
  us_total_mid_small: "US mid and small-company stocks",
  us_mid_small_cap: "US mid and small-company stocks",
  us_growth_nasdaq: "US growth stocks",
  us_equity: "US stocks",
  international_equity: "International stocks",
  intl_equity: "International stocks",
  intl_developed: "International developed stocks",
  emerging: "Emerging-market stocks",
  bonds_nominal: "Bonds",
  bonds: "Bonds",
  us_bonds: "Bonds",
  tips: "Inflation-linked bonds",
  bank_deposit_cd: "Cash and deposits",
  cash: "Cash",
  real_estate_listed: "Property",
  reits: "Property",
  balanced_target_date: "Target-date funds",
  commodities: "Commodities",
  gold: "Gold",
  crypto: "Crypto",
  annuity: "Annuity",
};
/** An unmapped key is still shown, but tidied: "us_total_mid_small" became
 *  "Us total mid small", which reads like a typo in a client document.
 *  Known initialisms stay upper-case and the rest is sentence case. */
const UPPER = new Set(["us", "uk", "eu", "etf", "reit", "tips", "cd", "ira", "esg"]);
const assetName = (k: string) => {
  if (ASSET[k]) return ASSET[k];
  const words = k.split(/[_\s]+/).filter(Boolean);
  return words
    .map((w, i) => UPPER.has(w.toLowerCase()) ? w.toUpperCase()
      : i === 0 ? w.charAt(0).toUpperCase() + w.slice(1) : w)
    .join(" ");
};

/** Criterion names, matching the comparison engine's own wording where it
 *  states one. */
const CRIT: Record<string, string> = {
  funded: "the chance spending is met in full",
  curve: "the chance savings last at each age",
  unfunded: "the share of spending left unpaid",
  wealth: "after-tax wealth at the last age",
  tax_costs: "lifetime tax and costs",
  growth: "growth after fees",
  maxdd: "the largest fall",
  cvar5: "losses in the worst months",
  legacy: "the legacy goal",
};
const critName = (k?: string) => (k ? CRIT[k] ?? k : MISSING);

/** A criterion's two values, in the unit that criterion is measured in.
 *  Money criteria in dollars; everything else is a share shown as a
 *  percentage -- the engine's own rule. */
function fmtCrit(r: Criterion): string {
  /* The curve criterion compares the whole age-by-age survival curve, not two
     numbers, so the engine returns no `a` or `b` for it -- only the ages
     where the gap is widest. Running it through the normal formatter printed
     "(not available vs not available)", which reads as a failure when the
     engine in fact answered the question in a different shape. */
  if (r.crit === "curve") {
    if (r.status === "same") return "no age where the gap is larger than its noise";
    const at = r.status === "worse" ? r.worst_age : r.best_age;
    return has(at) ? `widest at age ${Math.round(Number(at))}` : "across the ages tested";
  }
  const moneyCrit = r.crit === "wealth" || r.crit === "tax_costs";
  const f = (v: typeof r.a) => (moneyCrit ? moneyShort(v) : pct(v));
  if (!has(r.a) && !has(r.b)) return MISSING;
  return `${f(r.a)} vs ${f(r.b)}`;
}

/* The sheet geometry, page rules and @font-face blocks now live in
   proposal-v5.css, imported at the top of this file. What stays here is only
   what that stylesheet does not cover: the screen chrome around the sheets
   (the grey backdrop and the toolbar), which is not part of the printed
   document. */
function Style() {
  return (
    <style>{`
      html, body { margin:0; background:#C9D0CC; }
      .doc { display:flex; flex-direction:column; align-items:center; gap:24px; padding:24px 0;
             -webkit-print-color-adjust:exact; print-color-adjust:exact; }
      .bar { display:flex; gap:18px; align-items:center; padding:0 0 40px; font-size:13px; }
      .bar .warn { color:#7A4F00; }
      @media print {
        .doc { padding:0; gap:0; background:#fff; }
        .no-print { display:none !important; }
      }
    `}</style>
  );
}

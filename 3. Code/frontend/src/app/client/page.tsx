"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  IntakeShell, Hero, HeroNote, GhostButton, Grid, Col, Aside, Panel,
  Snapshot, ActionBar, BarButton, T, Inset,
} from "@/components/intake";
import {
  Rule, Row, F, Sel, Mon, Seg, DateIn, NumIn, PctIn,
} from "@/components/Editorial";
import { values, lab } from "@/lib/labels";
import { stateTaxNote } from "@/lib/state-tax";
import { today, oldestPlausibleBirth } from "@/lib/dates";
import {
  type Draft, type SpendingMode,
  SAMPLE, EMPTY, loadDraft, saveDraft, isReady, missing, LABEL, toPersonaJson,
  personaSummary,
  saveRecord,
  personaToSend,
  ageFrom,
  parsePersonaJson,
  spendingPlan, usdNum, ratePct, rateToSend,
} from "@/lib/store";

/** All 50 states plus DC, ordered as the schema lists them. */
const STATES = values("state");

/* Field paths are persona.schema.json 0.9.0 -- see docs/PERSONA_FIELDS.md */

const FILING = [
  "married_joint", "single", "married_separate", "head_of_household",
  "qualifying_surviving_spouse",
];

/* ---------------------------------------------------------------------------
   Flags.

   Each flag is a yes/no fact that opens its own follow-up questions. That is
   how 216 schema fields stay askable: ~15 are always shown, the rest appear
   only when a flag says they are relevant.
--------------------------------------------------------------------------- */

const FLAGS: { key: string; label: string; title: string; note?: string }[] = [
  {
    key: "employer_stock", label: "Employer stock", title: "Employer stock",
    note: "Net unrealised appreciation may let the stock leave the plan at long-term rates instead of ordinary.",
  },
  {
    key: "concentrated_position", label: "Concentrated position", title: "Concentrated position",
  },
  {
    key: "equity_compensation", label: "Equity compensation", title: "Equity compensation",
    note: "Not modelled by the engine, recorded so the result can say so rather than ignore it.",
  },
  {
    key: "expected_inheritance", label: "Expected inheritance", title: "Expected inheritance",
  },
  {
    key: "business_sale_expected", label: "Business sale expected", title: "Business sale",
  },
  {
    key: "planned_state_move", label: "Planned state move", title: "Planned move",
    note: "A move changes the state tax layer part-way through the horizon.",
  },
  {
    key: "dependent_care", label: "Dependent care", title: "Dependants",
  },
  {
    key: "widowed_or_divorced", label: "Widowed or divorced", title: "Widowed or divorced",
  },
  {
    key: "phased_retirement", label: "Phased retirement", title: "Phased retirement",
  },
  {
    key: "health_driven_early_retirement", label: "Health-driven early retirement", title: "Health-driven early retirement",
    note: "Disability removes the §72(t) penalty on tax-deferred withdrawals before 59½.",
  },
  {
    key: "short_life_expectancy", label: "Short life expectancy", title: "Life expectancy",
    note: "Overrides the default life table and shortens the horizon the plan is tested against.",
  },
  {
    key: "foreign_income_or_assets", label: "Foreign income or assets", title: "Foreign income or assets",
    note: "Out of scope for the engine, disclosed in the result rather than modelled.",
  },
];

/* What the chosen risk direction actually does to a proposal.

   This used to be a fixed paragraph about "Less", shown even when the client
   had asked for more risk -- it described a setting that was not selected.

   The wording follows the engine's own rule, in `_risk_check`
   (decider/backtest_engine/btengine/compare.py), so the page cannot promise a
   test the engine does not run:
     less -> the proposal's volatility must come in BELOW the current
             portfolio's; strictest of the three.
     same -> passes when the resampling test cannot separate the two, or when
             the proposal is clearly calmer. Only a clearly more volatile
             proposal fails.
     more -> no volatility ceiling at all (`ok = True`).
   In all three, `max_tolerable_loss` is checked separately and still binds --
   which is the whole of the risk test under "more", so it is said out loud. */
function RiskNote({ direction }: { direction: string }) {
  const lead =
    direction === "more" ? (
      <>
        <b className="text-[var(--ink)]">“More”</b> sets no ceiling on volatility — every
        portfolio clears the direction test on its own.
      </>
    ) : direction === "same" ? (
      <>
        <b className="text-[var(--ink)]">“Same”</b> accepts any portfolio the engine&rsquo;s
        resampling test cannot tell apart from the current one, and any that is clearly
        calmer. Only a clearly more volatile portfolio is excluded.
      </>
    ) : (
      <>
        <b className="text-[var(--ink)]">“Less”</b> caps a proposal&rsquo;s volatility at the
        current portfolio&rsquo;s. It is the most restrictive of the three — it can exclude
        higher-returning portfolios outright.
      </>
    );

  return (
    <p className="mt-5 max-w-[80ch] text-[13px] leading-[1.6] text-[var(--muted)]">
      {lead}{" "}
      <span className={direction === "more" ? "text-[var(--ink)]" : undefined}>
        “Most they can stand to lose” is checked separately and applies whichever
        direction is chosen
        {direction === "more" ? ", and under “More” it is the only risk limit left" : ""}.
      </span>
    </p>
  );
}

export default function PersonaPage() {
  const router = useRouter();
  // WEB-10. The form used to open already filled with a married Illinois
  // client on $245,000 and $2.2M, and "fill in by hand" did not clear it --
  // so a demo could be run on invented data without anyone choosing to.
  const [d, setD] = useState<Draft>(EMPTY);
  const [paths, setPaths] = useState(false);
  const [tried, setTried] = useState(false);
  const [errors, setErrors] = useState<string[]>([]);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [loadedFrom, setLoadedFrom] = useState("");
  const file = useRef<HTMLInputElement>(null);

  // The schema requires a spouse object for exactly these two filing statuses
  // and forbids it for the rest, so the field appears and disappears with it.
  const hasSpouse = d.filing_status === "married_joint"
    || d.filing_status === "married_separate";

  // Restore a draft on mount rather than during render: localStorage does not
  // exist while the static HTML is being generated.
  useEffect(() => {
    const saved = loadDraft();
    if (saved) setD(saved);
  }, []);

  const set = <K extends keyof Draft>(k: K, v: Draft[K]) =>
    setD((p) => ({ ...p, [k]: v }));

  const toggle = (k: string) =>
    setD((p) => ({
      ...p,
      flags: p.flags.includes(k) ? p.flags.filter((f) => f !== k) : [...p.flags, k],
    }));

  const onFile = async (f: File) => {
    const r = parsePersonaJson(await f.text());
    if (!r.ok) {
      setErrors(r.errors);
      setWarnings([]);
      return;
    }
    // WEB-04: the record itself, not just the 16 fields we show.
    saveRecord(r.raw);
    setD(r.draft);
    setErrors([]);
    setWarnings(r.warnings);
    setLoadedFrom(`${f.name} · ${r.id}`);
    setTried(false);
  };


  const yrs = ageFrom(d.date_of_birth);

  /* The spending plan: whichever figure the client gave, and the other one
     worked out from it. Shown beside the field rather than left implicit --
     the advisor signs off on both numbers, so both are on the page. */
  const sp = spendingPlan(d);
  const spendingNote =
    sp.mode === "amount"
      ? sp.rate === null
        ? "The matching withdrawal rate needs the portfolio value, in “Income & assets” below."
        : `That is ${ratePct(sp.rate)} of the portfolio each year.`
      : sp.need === null
        ? "The matching yearly amount needs the portfolio value, in “Income & assets” below."
        : `That is ${usdNum(sp.need)} a year.`;
  /* A rate above 100% is refused by `retirement.withdrawal_rate` (max 1), and
     the run dies 37-59 s in with a raw engine schema message and no PDF
     (APP_PROBLEMS A18: CP09 at 147%, CP25 at 317%). So it is caught here
     instead, and it BLOCKS rather than only warning -- a warning the advisor
     may click past buys a minute of waiting for a certain failure.

     It asks `rateToSend` -- "what will the engine actually spend?" -- rather
     than reading a field. Those are the same number now that the spending
     mode decides which figure is sent and the other is derived from it, but
     the question is the one worth asking: a record that STATES a rate opens
     in rate mode and sends it, so such a client is never blocked for a
     derived figure that is never sent. A record with only a need still
     derives, and a derivation above 100% is blocked here -- which is what
     CP09 (148,000 / 100,389 = 147%) should get, a second after the file is
     loaded rather than a minute into a run that cannot succeed. */
  const sendRate = rateToSend(d);
  const rateRefused = sendRate !== null && sendRate > 1;
  const spendingWarn = rateRefused
    ? `More than the entire portfolio each year (${ratePct(sendRate)}) — the engine `
      + "will not accept a rate above 100%. Lower the amount, or state a rate instead."
    : undefined;

  const gaps = missing(d);
  const ready = gaps.length === 0 && !rateRefused;
  const opened = FLAGS.filter((f) => d.flags.includes(f.key));

  const onContinue = () => {
    setTried(true);
    if (!ready) return;
    saveDraft(d);
    // eslint-disable-next-line no-console
    router.push("/portfolio/");
  };

  return (
    <IntakeShell step={1}>
      <Hero
        step="Step 1 of 3"
        chip="Client"
        title={<>Who is<br />the client?</>}
        lede={<>
          Eight facts decide which tax rules apply to this household and what counts as
          success. Everything else only sharpens the result, and anything left
          blank is recorded as <b style={{ color: "#fff" }}>unknown</b>, never zero.
        </>}
        side={
          <>
            <HeroNote action={
              <GhostButton onClick={() => { setErrors([]); file.current?.click(); }}>
                Add persona.json
              </GhostButton>
            }>
              {loadedFrom
                ? <>Loaded from <b>{loadedFrom}</b>. Change any field to make it your own.</>
                : <>Fill the form in below, or load a <b>persona.json</b> to fill it for you.
                   Nothing is prefilled.</>}
            </HeroNote>
          </>
        }
      />

{errors.length > 0 && (
  <div className="mt-6 border-l-2 border-[var(--crit)] pl-5">
    <div className="text-[13px] font-semibold text-[var(--crit)]">
      That file could not be read as a persona
    </div>
    {errors.map((e) => (
      <div key={e} className="mt-1 font-mono text-[11.5px] text-[var(--ink-2)]">{e}</div>
    ))}
  </div>
)}

{warnings.length > 0 && (
  <div className="mt-6 border-l-2 border-[var(--warn)] pl-5">
    <div className="text-[13px] font-semibold text-[var(--warn)]">
      Loaded, but incomplete for the engine
    </div>
    {warnings.map((w) => (
      <div key={w} className="mt-1 max-w-[90ch] text-[12px] leading-[1.5] text-[var(--ink-2)]">{w}</div>
    ))}
  </div>
)}



      <Grid>
        <Col>
          <Panel n="01" title="About the client" sub={`${hasSpouse ? 5 : 4} fields. These decide which tax rules apply.`}>
            {/* The three-way source picker is gone. The form is always the
                form; loading a file is one button beside it, not a mode the
                advisor has to choose before any field appears. */}
            <input
              ref={file}
              type="file"
              accept="application/json,.json"
              className="hidden"
              onChange={(e) => e.target.files?.[0] && onFile(e.target.files[0])}
            />
      <Row cols={hasSpouse ? "repeat(3,1fr)" : "repeat(2,1fr)"}>
        <F label="Date of birth" path="household.primary.date_of_birth" show={paths}>
          <DateIn value={d.date_of_birth} min={oldestPlausibleBirth()} max={today()}
                  onChange={(v) => set("date_of_birth", v)} />
        </F>
        {hasSpouse && (
          <F label="Spouse's date of birth" path="household.spouse.date_of_birth" show={paths}
             note={d.spouse_date_of_birth ? undefined : "Left blank — the engine is told to assume the same age."}>
            <DateIn value={d.spouse_date_of_birth} min={oldestPlausibleBirth()} max={today()}
                    onChange={(v) => set("spouse_date_of_birth", v)} />
          </F>
        )}
        <F label="Filing status" path="household.filing_status" show={paths}>
          <Sel options={FILING} group="filing_status" value={d.filing_status} onChange={(v) => set("filing_status", v)} />
        </F>
        <F label="State of residence" path="household.state" show={paths}
           note={stateTaxNote(d.state)}>
          <Sel options={STATES} group="state" value={d.state} onChange={(v) => set("state", v)} />
        </F>
        <F label="Employment" path="household.primary.employment_status" show={paths}>
          <Sel options={values("employment_status")} group="employment_status" value={d.employment_status} onChange={(v) => set("employment_status", v)} />
        </F>
      </Row>
          </Panel>

          <Panel n="02" title="Retirement goals & risk" sub="When the money is needed, what it has to pay for, and how much risk the client will sit through.">
      <Row cols="repeat(3,1fr)">
        <F label="Stops working at" path="household.primary.retirement_age" show={paths}>
          <NumIn value={d.retirement_age} min={18} max={120} onChange={(v) => set("retirement_age", v)} />
        </F>
        <F label="Starts drawing at" path="retirement.withdrawal_start_age" show={paths}
           note="A separate event from stopping work.">
          <NumIn value={d.withdrawal_start_age} min={18} max={120} onChange={(v) => set("withdrawal_start_age", v)} />
        </F>
        <F label="Risk appetite vs today" path="risk.change_vs_current" show={paths}>
          <Seg options={["less", "same", "more"]} value={d.risk_change} onChange={(v) => set("risk_change", v)} />
        </F>
        <F label="Most they can stand to lose" path="risk.max_tolerable_loss" show={paths}>
          <PctIn value={d.max_tolerable_loss} min={0} max={100} onChange={(v) => set("max_tolerable_loss", v)} />
        </F>
      </Row>

      {/* WEB-01, now as a choice rather than a blank.
          A withdrawal rate left empty used to arrive at the engine as 0, so
          the client spent nothing for their whole retirement and every
          portfolio came back at 100% success. Asking for both figures instead
          invites a need and a rate that contradict each other, and nothing
          downstream would catch it. So the client answers ONE of them and the
          other is arithmetic, shown here under the field they are answering. */}
      <Row cols="repeat(3,1fr)" top>
        <F label="How is retirement spending stated?" show={paths}
           note="Answer one. The other is worked out from the portfolio value.">
          <Seg options={["amount", "rate"]} group="spending_mode"
               value={d.spending_mode}
               onChange={(v) => set("spending_mode", v as SpendingMode)} />
        </F>

        {d.spending_mode === "amount" ? (
          <F label="Spending a year in retirement"
             path="retirement.income_need.annual_amount" show={paths}
             note={spendingNote} warn={spendingWarn}>
            <Mon value={d.income_need} onChange={(v) => set("income_need", v)} />
          </F>
        ) : (
          <F label="Share of the portfolio drawn each year"
             path="retirement.withdrawal_rate" show={paths}
             note={spendingNote} warn={spendingWarn}>
            <PctIn value={d.withdrawal_rate} min={0} max={100}
                   onChange={(v) => set("withdrawal_rate", v)} />
          </F>
        )}

        {/* The basis belongs to the yearly amount whether the client stated
            it or it was derived, so it is asked in both modes. */}
        <F label="Is that before or after tax?" path="retirement.income_need.basis" show={paths}
           note="Changes the answer materially — the engine will not guess.">
          <Seg options={["pre_tax", "after_tax"]} group="income_basis" value={d.income_need_basis} onChange={(v) => set("income_need_basis", v)} />
        </F>
      </Row>

      <RiskNote direction={d.risk_change} />
          </Panel>

          <Panel n="03" title="Income & assets" sub="What comes in, what the portfolio is worth, and what is available to pay the tax.">
      {/* The spending need moved up to panel 02, where it is one half of the
          spending question rather than a figure stranded from the rate it
          contradicts. The portfolio value stays here and is what turns one
          into the other. */}
      <Row cols="repeat(3,1fr)">
        <F label="Income a year, before tax" path="household.primary.earned_income.annual_gross" show={paths}>
          <Mon value={d.annual_gross} onChange={(v) => set("annual_gross", v)} />
        </F>
        <F label="Portfolio under review" path="wealth.investable_wealth" show={paths}
           note="Spending in “Retirement goals & risk” is worked out against this figure.">
          <Mon value={d.investable_wealth} onChange={(v) => set("investable_wealth", v)} />
        </F>
        {/* The warning is about the field being EMPTY, so it has to be
            conditional on that -- `F` renders any `warn` it is given,
            unconditionally. Passed as a constant it sat under the field
            reading "Empty" while the client's own $5,000 was shown in it
            (APP_PROBLEMS A5). The Social Security field below is the
            pattern this now follows. */}
        <F label="Cash available for taxes" path="liquidity.cash_available_for_taxes" show={paths}
           warn={d.cash_for_taxes.trim() === ""
             ? "Empty — the transition tax will be funded by selling."
             : undefined}>
          <Mon value={d.cash_for_taxes} placeholder="0" onChange={(v) => set("cash_for_taxes", v)} />
        </F>
      </Row>
      <Row cols="1fr 1fr 1fr" top>
        {/* WEB-02. Blank is allowed and is recorded as unknown, but it is
            said out loud: a retirement projection with no Social Security is
            answering a different question than the advisor asked. */}
        <F label="Social Security, a year" path="household.primary.social_security.annual_benefit_at_claim_age"
           show={paths}
           warn={d.social_security === "" ? "Not given — projected as $0 a year." : undefined}>
          <Mon value={d.social_security} placeholder="0"
               onChange={(v) => set("social_security", v)} />
        </F>
        <F label="Claim age" path="household.primary.social_security.claim_age" show={paths}
           note={d.ss_claim_age === "" ? "Blank means not stated." : undefined}>
          <NumIn value={d.ss_claim_age} min={62} max={70}
                 onChange={(v) => set("ss_claim_age", v)} />
        </F>
        <div />
      </Row>
          </Panel>


          <Panel n="04" title="Flags" sub="Twelve yes/no facts that open further questions.">
            <div className="mt-5">
        <div className="grid grid-cols-2 gap-x-8">
          {FLAGS.map((f) => (
            <button
              key={f.key}
              onClick={() => toggle(f.key)}
              className="flex items-center gap-3 border-b border-[var(--rule)] py-[9px] text-left text-[13.5px]"
            >
              <span
                className={`flex h-[14px] w-[14px] flex-none items-center justify-center text-[9px] font-bold ${
                  d.flags.includes(f.key)
                    ? "bg-[var(--accent)] text-white"
                    : "border border-[var(--rule-2)] text-transparent"
                }`}
              >
                ✓
              </span>
              <span className={d.flags.includes(f.key) ? "font-semibold" : "text-[var(--ink-2)]"}>
                {f.label}
              </span>
            </button>
          ))}
        </div>
            </div>
          </Panel>
        </Col>

        <Aside>
          <Snapshot
            kicker="Client snapshot"
            name={ready ? personaSummary(d) : "Not yet complete"}
            meta={yrs !== null ? `Age ${yrs}` : "Date of birth not given"}
            stats={[
              { k: "Years to retirement", v: yrs !== null && d.retirement_age ? Math.max(0, Number(d.retirement_age) - yrs) : "—" },
              { k: "Retires at", v: d.retirement_age || "—" },
              // Both halves, with the computed one named as computed. The
              // advisor is answerable for the figure they did not type.
              { k: "Spending a year", v: `${usdNum(sp.need)}${sp.derived === "amount" && sp.need !== null ? " (derived)" : ""}` },
              { k: "Portfolio today", v: d.investable_wealth ? `$${Number(d.investable_wealth).toLocaleString("en-US")}` : "—" },
              { k: "Drawn each year", v: `${ratePct(sp.rate)}${sp.derived === "rate" && sp.rate !== null ? " (derived)" : ""}`, wide: true },
            ]}
            timeline={yrs !== null && d.retirement_age
              ? { from: yrs, at: Number(d.retirement_age), to: Math.max(Number(d.retirement_age) + 1, Number(d.withdrawal_start_age) || 95), label: `Retire ${d.retirement_age}` }
              : undefined}
            note="Simple sums from the answers on this page. The analysis adds tax, inflation, Social Security and a thousand market paths."
          />
        </Aside>
      </Grid>

  {tried && !ready && (
    <div className="mb-5 border-l-2 border-[var(--crit)] pl-5">
      <div className="text-[13px] font-semibold text-[var(--crit)]">
        {gaps.length} field{gaps.length > 1 ? "s" : ""} still needed before the portfolio step
      </div>
      <div className="mt-2 flex flex-wrap gap-x-5 gap-y-1">
        {gaps.map((g) => (
          <span key={g} className="text-[12.5px] text-[var(--ink-2)]">
            {LABEL[g]}
          </span>
        ))}
      </div>
    </div>
  )}



      <ActionBar
        bad={!ready}
        status={ready
          ? <><b style={{ color: T.ink }}>Ready.</b> Next, list what this client holds today.</>
          : <><b style={{ color: T.ink }}>{gaps.length} field{gaps.length > 1 ? "s" : ""} left.</b> {gaps.slice(0, 3).map((g) => LABEL[g]).join(" · ")}{gaps.length > 3 ? " …" : ""}</>}
        next={<BarButton kind="next" onClick={onContinue} disabled={!ready}>Current portfolio &rsaquo;</BarButton>}
      />
    </IntakeShell>
  );
}



function Lim({ ok, text, sub }: { ok?: boolean; text: string; sub: string }) {
  return (
    // These used to sit in the dark sidebar and were coloured for it. The
    // block now sits on the light page, so it takes the page's ink.
    <div className="flex gap-2 py-1 text-[11.5px] leading-[1.4] text-[var(--muted)]">
      <span className={`flex-none font-bold ${ok ? "text-[var(--ok)]" : "text-[var(--faint)]"}`}>
        {ok ? "✓" : "○"}
      </span>
      <span>
        <b className="block font-semibold text-[var(--ink-2)]">{text}</b>
        {sub}
      </span>
    </div>
  );
}

"use client";

import { Fragment, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  IntakeShell, Hero, HeroNote, GhostButton, Grid, Col, Panel, PortfolioSummary,
  ActionBar, BarButton, T, Inset, Callout, Tile, Tag,
} from "@/components/intake";
import { PersonaStrip } from "@/components/Editorial";
import { steps } from "../steps";
import { lab } from "@/lib/labels";
import {
  type Draft, loadDraft, saveDraft, personaFacts, personaDerived, personaSummary,
} from "@/lib/store";
import {
  type CiAccount, type CiHolding, type CiLot, parseCiJson, ciTotals, usdShort,
  saveCi, loadCi, bucketFor, retagBasis, newAccount, newHolding, newLot, recompute,
  checkCi, ciWarnings, basisOptions, saveCiRecord, loadCiRecord, embeddedGain,
  isSetAside, setAsideSummary, SET_ASIDE_RULE,
} from "@/lib/ci-store";
import { ACCOUNT_TYPE, PRODUCT_TYPE, BASIS_STATUS, HOW_ACQUIRED } from "@/lib/ci-schema";
import { Sel, Mon, DateIn } from "@/components/Editorial";
import { values } from "@/lib/labels";
import { EXPOSURE_CLASS, DATA_DOMAIN, EXIT_KIND, PERF_KIND } from "@/lib/ci-schema";
import { EARLIEST_LOT, boundedDate, today } from "@/lib/dates";

const OWNERS = ["primary", "spouse", "joint", "trust"];

/* Shapes follow ci.schema.json 0.1.0 -- accounts[] → holdings[] → lots[]. */

const SAMPLE: CiAccount[] = [
  {
    account_id: "····4471", account_type: "taxable_brokerage", tax_bucket: "taxable",
    owner: "joint", scope: "in_scope", value: "1165000", crediting_rate: null, investment_in_contract: null, facts: [],
    holdings: [
      {
        holding_id: "H1", holding_name: "Vanguard Total Stock Market", ticker: "VTI",
        exposure_class: "us_large_cap", product_type: "etf", market_value: "680000",
        lots: [
          { lot_id: "L1", acquisition_date: "2014-03-12", how_acquired: "purchase", units: "1200", market_value: "255000", basis_total: "96000", basis_status: "known" },
          { lot_id: "L2", acquisition_date: "2017-08-01", how_acquired: "purchase", units: "900", market_value: "191250", basis_total: "121500", basis_status: "known" },
          { lot_id: "L3", acquisition_date: "2021-11-19", how_acquired: "reinvested_dividends", units: "700", market_value: "148750", basis_total: "154000", basis_status: "known" },
          { lot_id: "L4", acquisition_date: "2026-02-03", how_acquired: "purchase", units: "400", market_value: "85000", basis_total: "108000", basis_status: "known" },
        ],
      },
      {
        holding_id: "H2", holding_name: "iShares Core US Aggregate Bond", ticker: "AGG",
        exposure_class: "bonds_nominal", product_type: "etf", market_value: "320000",
        lots: [{ lot_id: "L5", acquisition_date: null, how_acquired: "purchase", units: null, market_value: "320000", basis_total: null, basis_status: "unknown" }],
      },
      {
        holding_id: "H3", holding_name: "Cash & money market", ticker: null,
        exposure_class: null, product_type: "money_market_fund", market_value: "165000",
        lots: [{ lot_id: "L6", acquisition_date: null, how_acquired: "purchase", units: null, market_value: "165000", basis_total: "165000", basis_status: "known" }],
      },
    ],
  },
  {
    account_id: "employer plan", account_type: "plan_401k_traditional", tax_bucket: "tax_deferred",
    owner: "primary", scope: "in_scope", value: "540000",
    crediting_rate: null, investment_in_contract: null, facts: [["after_tax_basis", "$0"], ["prior_year_end_balance", "$498,000"], ["separation_date", "null"]],
    holdings: [{
      holding_id: "H4", holding_name: "Fidelity Freedom Index 2040", ticker: "FBIFX",
      exposure_class: "balanced_target_date", product_type: "mutual_fund", market_value: "540000",
      lots: [{ lot_id: "L7", acquisition_date: null, how_acquired: "employer_plan", units: null, market_value: "540000", basis_total: null, basis_status: "not_applicable" }],
    }],
  },
  {
    account_id: "····8812", account_type: "roth_ira", tax_bucket: "tax_free",
    owner: "primary", scope: "in_scope", value: "185000",
    crediting_rate: null, investment_in_contract: null, facts: [["first_contribution_year", "2012"], ["conversions[]", "none"]],
    holdings: [{
      holding_id: "H5", holding_name: "Vanguard S&P 500", ticker: "VOO",
      exposure_class: "us_large_cap", product_type: "etf", market_value: "185000",
      lots: [{ lot_id: "L8", acquisition_date: null, how_acquired: "purchase", units: null, market_value: "185000", basis_total: null, basis_status: "not_applicable" }],
    }],
  },
  {
    account_id: "contract A-7741", account_type: "annuity_nonqualified", tax_bucket: "after_tax_deferred_growth",
    owner: "primary", scope: "in_scope", value: "310000",
    crediting_rate: "0.035", investment_in_contract: "210000", facts: [["annuity_type", "fixed"], ["qualified", "false"], ["investment_in_contract", "$210,000"],
            ["annuitised", "false"], ["exit_terms.kind", "surrender_charge"], ["exit_terms.schedule[]", "unknown"]],
    holdings: [{
      holding_id: "H6", holding_name: "Deferred fixed annuity", ticker: null,
      exposure_class: null, product_type: "fixed_annuity", market_value: "310000",
      lots: [{ lot_id: "L9", acquisition_date: "2019-06-01", how_acquired: "purchase", units: null, market_value: "310000", basis_total: null, basis_status: "not_applicable" }],
    }],
  },
];

const HOUSEHOLDS = ["GEN_42 · $2.20M", "GEN_11 · $175K", "GEN_33 · $5.0M", "GEN_5731 · $453K"];

type Detail = {
  exposure_class: string; data_domain: string; perf_kind: string;
  expense_ratio_net: string | null; cost_to_sell_pct: string | null;
  exit_kind: string; exit_note?: string; sellable: boolean;
};

const DETAIL: Record<string, Detail> = {
  VTI: { exposure_class: "us_large_cap", data_domain: "etfs_and_mutual_funds", perf_kind: "price_series", expense_ratio_net: "0.03%", cost_to_sell_pct: "0.00%", exit_kind: "none", sellable: true },
  AGG: { exposure_class: "bonds_nominal", data_domain: "bonds_nominal_treasuries", perf_kind: "price_series", expense_ratio_net: "0.03%", cost_to_sell_pct: "0.00%", exit_kind: "none", sellable: true },
  FBIFX: { exposure_class: "balanced_target_date", data_domain: "etfs_and_mutual_funds", perf_kind: "price_series", expense_ratio_net: "0.08%", cost_to_sell_pct: "0.00%", exit_kind: "none", sellable: true },
  VOO: { exposure_class: "us_large_cap", data_domain: "etfs_and_mutual_funds", perf_kind: "price_series", expense_ratio_net: "0.03%", cost_to_sell_pct: "0.00%", exit_kind: "none", sellable: true },
};

const TAX_FLAGS = ["qsbs", "qof", "k1_reporting", "collectible", "foreign_tax_paid", "purchased_within_30_days"];
const BUCKET: Record<string, string> = { taxable: "var(--c1)", tax_deferred: "var(--c2)", tax_free: "var(--c3)" };
const usd = (s: string | null) => (s === null || s === "" ? null : Number(s).toLocaleString("en-US"));

/* The reconciliation disclosure shows whole dollars, not the $3.17M the tiles
   above it carry: the panel is refusing a $34,000 gap, and a reader cannot
   check a gap against figures that have been rounded to three digits. */
const usd2 = (n: number) => `$${Math.round(n).toLocaleString("en-US")}`;

/** One "label .... $value" row of the reconciliation arithmetic. */
function Line({ k, v, strong }: { k: string; v: string; strong?: boolean }) {
  return (
    <p className="wp-why-line" style={strong ? { fontWeight: 600 } : undefined}>
      {k}<b>{v}</b>
    </p>
  );
}

/** Long vs short term, from the acquisition date. */
function term(date: string | null): "long" | "short" | null {
  if (!date) return null;
  const held = (Date.now() - new Date(date).getTime()) / 86_400_000;
  return held > 365 ? "long" : "short";
}

export default function PortfolioPage() {
  const router = useRouter();
  const [persona, setPersona] = useState<Draft | null | undefined>(undefined);
  /* Nothing is prefilled on a first visit -- which is what the hero note
     beside this form has always claimed, while the page in fact opened on
     the GEN_42 sample household. An adviser arriving with a real client had
     to notice that the $2.20M on screen was not theirs and clear it; one
     who did not would have run the engines on a stranger's portfolio.
     The sample is still one click away, under "load a household". */
  const [accounts, setAccounts] = useState<CiAccount[]>([]);
  const [source, setSource] = useState<"library" | "upload" | "empty">("empty");
  const [open, setOpen] = useState<Set<string>>(new Set());
  const [errors, setErrors] = useState<string[]>([]);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [loaded, setLoaded] = useState("");
  const [adding, setAdding] = useState(false);
  /** The holding added last, so its name field can take the caret. */
  const [fresh, setFresh] = useState<string | null>(null);
  const file = useRef<HTMLInputElement>(null);

  useEffect(() => {
    setPersona(loadDraft());
    const saved = loadCi();
    if (saved) setAccounts(saved);
  }, []);

  if (persona === undefined) return null;
  if (persona === null) return <Locked />;

  const valuationDate = today();
  const problems = checkCi(accounts, valuationDate, persona.filing_status);
  // Not the upload `warnings` above: these are facts about the record
  // itself, and they never block.
  const recordNotes = ciWarnings(accounts);
  const t = ciTotals(accounts);
  // What the engine's input policy will take out before it runs. Empty for
  // every portfolio that holds no spot crypto or physical gold.
  const aside = setAsideSummary(accounts);
  const wealth = Number(persona.investable_wealth || 0);
  const annuities = accounts.filter((a) =>
    ["annuity_qualified", "annuity_nonqualified"].includes(a.account_type));

  /* The summary panel's own numbers. Each is summed from what the editor
     actually holds; where it holds nothing the panel shows an em-dash
     rather than a plausible figure. */
  const gainView = embeddedGain(accounts, valuationDate);
  const mix = (() => {
    const by = new Map<string, number>();
    for (const a of accounts) {
      for (const h of a.holdings) {
        const key = h.exposure_class || "unclassified";
        by.set(key, (by.get(key) ?? 0) + Number(h.market_value || 0));
      }
    }
    return [...by].map(([k, v]) => ({ label: k === "unclassified" ? "Not classified" : lab("exposure_class", k), value: v }));
  })();
  /* The editor does not collect an expense ratio per holding: ci.json has
     `costs.expense_ratio_net`, the table does not. What it does have is the
     catalogue the expanded row detail already shows, so the tile weights the
     ratios it knows by market value and states how much of the portfolio
     that covers. A ratio is never assumed for a ticker outside the
     catalogue -- those holdings are left out of the weighting and counted
     against the coverage instead, so the figure cannot quietly read as the
     whole portfolio's cost. */
  const expense = (() => {
    let weighted = 0, covered = 0, total = 0;
    for (const a of accounts) {
      for (const h of a.holdings) {
        const v = Number(h.market_value || 0);
        if (!Number.isFinite(v) || v <= 0) continue;
        total += v;
        const r = h.ticker ? DETAIL[h.ticker]?.expense_ratio_net : null;
        const pct = r ? Number(String(r).replace("%", "")) : NaN;
        if (!Number.isFinite(pct)) continue;
        weighted += v * pct;
        covered += v;
      }
    }
    if (covered <= 0) return null;
    return { rate: weighted / covered, share: total > 0 ? covered / total : 0 };
  })();

  // A surrender schedule is the same: its absence is the finding, not a gap.
  const payoutRates = annuities.map((a) => a.crediting_rate).filter(Boolean) as string[];

  /* WEB-14. The engine's rule is `total + excluded - wealth` within a
     tolerance; comparing the account total with the stated wealth alone made
     a correct file with assets held outside the review read FAIL.

     But `excluded` is `wealth_reconciliation.excluded_value`, NOT the
     held_away and restricted parts of `value_by_scope`. Those two are a
     breakdown OF total_value -- a held-away account is still in the record
     and already counted -- while excluded_value is money outside it.
     Summing the scope figures double-counts: CL004 holds 128,268 held away
     inside a 991,038 total and an excluded_value of 2, so the check came out
     128,266 adrift and refused a record the engine itself passes. */
  const excluded = (() => {
    const rec = loadCiRecord() as
      { wealth_reconciliation?: { excluded_value?: number } } | null;
    return Number(rec?.wealth_reconciliation?.excluded_value ?? 0);
  })();

  // One number, shown and enforced. They were two, so the reconciliation
  // panel could read PASS while Continue stayed disabled and nothing on the
  // page said why.
  const diff = Math.abs(t.total + excluded - wealth);

  // An uploaded record states the persona wealth it was built against. If
  // that disagrees with the persona we are about to send, the engine refuses
  // the pair -- so it is caught here rather than 22 seconds into a run.
  const statedWealth = (() => {
    const rec = loadCiRecord() as
      { wealth_reconciliation?: { persona_investable_wealth?: number } } | null;
    const v = rec?.wealth_reconciliation?.persona_investable_wealth;
    return typeof v === "number" ? v : null;
  })();
  const wealthClash =
    statedWealth !== null && wealth > 0 && Math.abs(statedWealth - wealth) > 1;

  const reconciles = !wealth || (diff <= 1000 && !wealthClash);

  /** Adopt the portfolio's total as the client's investable wealth.
   *
   *  The two numbers describe the same thing, and when they disagree the
   *  accounts are the better evidence: they are itemised down to the lot,
   *  while the persona figure is a round number typed from memory a step
   *  earlier. The engine requires them equal, so without this the advisor is
   *  sent back to retype a number the page already knows. */
  const adoptPortfolioTotal = () => {
    if (!persona) return;
    // WEB-14. The button used to adopt the account total alone. With assets
    // excluded from the review that is the wrong number by exactly the
    // excluded amount, and the engine then refuses the pair 22 seconds in
    // with "wealth_reconciliation holds a different persona wealth than the
    // persona record" -- for CL004 a difference of $2 against $991,038.
    // Investable wealth is what the client has, not what is in this record.
    const next = {
      ...persona,
      investable_wealth: String(Math.round(t.total + excluded)),
    };
    saveDraft(next);
    setPersona(next);
  };

  const pick = (mode: "library" | "upload" | "empty") => {
    setSource(mode);
    setErrors([]);
    setWarnings([]);
    if (mode === "empty") {
      saveCiRecord(null);
      setAccounts([]);
      saveCi([]);
      setLoaded("");
    }
    if (mode === "library") {
      saveCiRecord(null);
      keep(SAMPLE);
      setLoaded(HOUSEHOLDS[0]);
    }
  };

  const onFile = async (f: File) => {
    const r = parseCiJson(await f.text());
    if (!r.ok) {
      setErrors(r.errors);
      setWarnings([]);
      return;
    }
    saveCiRecord(r.raw);          // WEB-05: the upload, whole
    keep(r.accounts);
    setErrors([]);
    setWarnings(r.warnings);
    setLoaded(f.name);
  };

  /* ── mutations ─────────────────────────────────────────────
     Every change goes through `recompute`, so holding and account
     values are always the sum of their lots and cannot drift. */
  // WEB-05. Once a holding is edited by hand the uploaded record no longer
  // describes what is on screen, so it stops being the thing we send. The
  // flattened accounts take over -- losing the extra fields, but never
  // disagreeing with what the advisor sees.
  /* Every change is written to step memory as it is made, not only when
     "Proposed portfolio" is clicked. Continue was the single save point,
     so leaving by the step rail at the top -- back to the client, or
     forward to a step already visited -- silently threw away everything
     typed since the page opened. Now coming back shows the work. */
  const keep = (next: CiAccount[]) => {
    const done = recompute(next);
    setAccounts(done);
    saveCi(done);
    return done;
  };

  const apply = (next: CiAccount[]) => {
    saveCiRecord(null);
    keep(next);
  };

  /* A new holding is empty, and its money lives one level down in its lot.
     Added collapsed it reads as a $0 row with nowhere to type, so open it
     and put the caret in the name. Same for a new account's first holding. */
  const addAccount = (type: string) => {
    const a = newAccount(type);
    setOpen((s) => new Set(s).add(a.holdings[0].holding_id));
    setFresh(a.holdings[0].holding_id);
    apply([...accounts, a]);
    setAdding(false);
  };
  const dropAccount = (ai: number) => apply(accounts.filter((_, i) => i !== ai));

  const addHolding = (ai: number) => {
    const h = newHolding(accounts[ai].tax_bucket);
    setOpen((s) => new Set(s).add(h.holding_id));
    setFresh(h.holding_id);
    apply(accounts.map((a, i) => (i === ai ? { ...a, holdings: [...a.holdings, h] } : a)));
  };

  const dropHolding = (ai: number, hi: number) =>
    apply(accounts.map((a, i) =>
      i === ai ? { ...a, holdings: a.holdings.filter((_, j) => j !== hi) } : a));

  const addLot = (ai: number, hi: number) =>
    apply(accounts.map((a, i) =>
      i === ai
        ? { ...a, holdings: a.holdings.map((h, j) =>
            j === hi ? { ...h, lots: [...h.lots, newLot(a.tax_bucket)] } : h) }
        : a));

  const dropLot = (ai: number, hi: number, li: number) =>
    apply(accounts.map((a, i) =>
      i === ai
        ? { ...a, holdings: a.holdings.map((h, j) =>
            j === hi
              ? { ...h, lots: h.lots.length > 1 ? h.lots.filter((_, k) => k !== li) : h.lots }
              : h) }
        : a));

  const editAccount = (ai: number, patch: Partial<CiAccount>) =>
    apply(accounts.map((a, i) => {
      if (i !== ai) return a;
      const merged = { ...a, ...patch };
      // tax_bucket follows account_type; never asked for separately.
      if (!patch.account_type) return merged;
      merged.tax_bucket = bucketFor(patch.account_type);
      /* And the lots follow the bucket. Leaving them is how a basis entered
         under "taxable brokerage" survived a switch to an annuity and got the
         whole run refused in intake. */
      return merged.tax_bucket === a.tax_bucket ? merged : retagBasis(merged);
    }));

  const editHolding = (ai: number, hi: number, patch: Partial<CiHolding>) =>
    apply(accounts.map((a, i) =>
      i === ai
        ? { ...a, holdings: a.holdings.map((h, j) => (j === hi ? { ...h, ...patch } : h)) }
        : a));

  const editLot = (ai: number, hi: number, li: number, patch: Partial<CiLot>) =>
    apply(accounts.map((a, i) =>
      i === ai
        ? { ...a, holdings: a.holdings.map((h, j) =>
            j === hi
              ? { ...h, lots: h.lots.map((l, k) => (k === li ? { ...l, ...patch } : l)) }
              : h) }
        : a));

  const onContinue = () => {
    saveCi(accounts);
    router.push("/proposals/");
  };

  return (
    <IntakeShell step={2}>
      <Hero
        step="Step 2 of 3"
        chip="Current portfolio"
        title={<>What do they<br />hold now?</>}
        lede={<>
          Every holding, the account it sits in and what it costs to keep. Grouped by
          account, because the wrapper, not the fund, decides how a sale is
          taxed. This is the &ldquo;stay put&rdquo; case every proposal has to beat.
        </>}
        side={
          <HeroNote action={
            <GhostButton onClick={() => { setErrors([]); file.current?.click(); }}>
              Add ci.json
            </GhostButton>
          }>
            {loaded
              ? <>Loaded from <b>{loaded}</b>.</>
              : <>Add the accounts below, or load a <b>ci.json</b> to fill them in.
                 Nothing is prefilled.</>}
          </HeroNote>
        }
      />

      <Grid stack>
        <PortfolioSummary
          total={t.total}
          holdings={t.holdings}
          mix={mix}
          figures={[
            { k: "Average expense ratio", v: expense ? `${expense.rate.toFixed(2)}%` : "—" },
            { k: "Unrealised gain, taxable", v: gainView.totalGain ? usdShort(gainView.totalGain) : "$0" },
            { k: "Held in an annuity, not freely sellable", v: gainView.lockedValue ? usdShort(gainView.lockedValue) : "$0" },
            /* Hidden rather than dashed when the client holds no annuity: a
               dash reads as a figure that failed to arrive, and there is
               nothing here that could have arrived. */
            ...(payoutRates.length
              ? [{ k: "Payout holdings", v: payoutRates.map((r) => `${(Number(r) * 100).toFixed(2)}%`).join(", ") }]
              : []),
          ]}
          note={<>
            {expense
              ? <>The average expense ratio weights the catalogue&rsquo;s published ratios by market value
                 and covers {Math.round(expense.share * 100)}% of the portfolio; holdings with no listed
                 ratio are left out of it rather than counted as free.</>
              : <>Expense ratios are not collected by this table, and no holding matches a ticker whose
                 ratio is published, so none is averaged.</>}
            {gainView.unknownBasisValue > 0 && <> {usdShort(gainView.unknownBasisValue)} has no cost basis, so the gain above is understated by an unknown amount.</>}</>}
        />

        <Col>
          <Panel n="01" title="The portfolio" sub="One row per holding. Cost basis matters in taxable accounts, where selling realises a gain.">
            <PersonaStrip
              className="wp-persona"
              id={persona.date_of_birth ? "Client" : "Draft"}
              facts={personaFacts(persona)}
              derived={personaDerived(persona)}
              editHref="/client/"
            />

            {/* Same change as step 1: the form is always the form, and
                loading a file is one button in the header rather than a mode
                to pick first. */}
            <input
              ref={file}
              type="file"
              accept="application/json,.json"
              className="hidden"
              onChange={(e) => e.target.files?.[0] && onFile(e.target.files[0])}
            />

            {errors.length > 0 && (
              <Callout tone="bad" title="That file could not be read as a current investment">
                {errors.map((e) => (
                  <div key={e} className="mt-1">{e}</div>
                ))}
              </Callout>
            )}

            {warnings.length > 0 && (
              <Callout tone="warn" title="Loaded, but incomplete for the engine">
                {warnings.map((w) => (
                  <div key={w} className="mt-1 max-w-[90ch]">{w}</div>
                ))}
              </Callout>
            )}

            {/* ── accounts ───────────────────────────────────────────── */}
            {accounts.length === 0 ? (
              <div
                className="mt-8 px-[22px] py-[26px]"
                style={{ background: T.surface2, borderRadius: 24 }}
              >
                <div className="max-w-[52ch] text-[15px] leading-[1.6]">
                  No accounts yet. Add the first one, a wrapper type, an owner, and at
                  least one holding with one lot.
                </div>
                <div className="mt-6 flex items-center gap-5">
                  <AddAccount adding={adding} setAdding={setAdding} onAdd={addAccount} />
                  <button onClick={() => pick("library")}
                          className="wp-pill wp-pill-sm wp-pill-quiet flex-none">
                    or load a household to start from
                  </button>
                </div>
              </div>
            ) : (
              accounts.map((a, ai) => (
                /* One card per account: its strip, its facts and its holdings
                   are one unit, because the wrapper decides how a sale of
                   anything inside it is taxed. */
                <section className="wp-card" key={`${a.account_id || "acct"}-${ai}`}>
                  <div className="wp-acct">
                    <span className="h-[10px] w-[10px] flex-none rounded-[3px]"
                          style={{ background: BUCKET[a.tax_bucket] ?? "var(--c4)" }} />
                    <MiniSel value={a.account_type} options={[...ACCOUNT_TYPE]} group="account_type" bold
                             onChange={(v) => editAccount(ai, { account_type: v })} />
                    <MiniText value={a.account_id} placeholder="account id"
                              onChange={(v) => editAccount(ai, { account_id: v })} />
                    <MiniSel value={a.owner} options={OWNERS} group="owner"
                             onChange={(v) => editAccount(ai, { owner: v })} />
                    <Tag>{lab("tax_bucket", a.tax_bucket)} · derived</Tag>
                    <span className="num ml-auto text-[20px] font-[850] tracking-[-0.025em]">
                      <span style={{ color: T.muted }}>$</span>{usd(a.value)}
                    </span>
                    <button onClick={() => dropAccount(ai)} title="remove account"
                            aria-label="remove account"
                            className="icon-x">&times;</button>
                  </div>

                  {a.facts.length > 0 && (
                    <div className="wp-facts">
                      {a.facts.map(([k, v]) => (
                        <span key={k}>
                          {k} <b style={{ color: T.ink, fontWeight: 700 }}>{v}</b>
                        </span>
                      ))}
                    </div>
                  )}

                  {/* Same wrapper step 3 uses. A row of fixed-width controls
                      can out-measure a narrow card; scrolling the table keeps
                      the row pills inside its rounded edge instead of letting
                      them bleed past it. Wide enough here that it never
                      scrolls, but the two steps now hold the table the same
                      way, so a narrow window degrades the same on both. */}
                  <div className="wp-tscroll">
                  <table className="wp-htable w-full">
                    <thead>
                      <tr className="text-[10px] uppercase tracking-[0.1em] text-[var(--muted)]">
                        {["Holding", "Product", "Market value", "Basis", "Basis status", "Lots"].map((h, i) => (
                          <th key={h} className={`px-[6px] pb-[2px] font-semibold ${i < 2 ? "text-left" : "text-right"}`}>
                            {h}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {a.holdings.map((h, hi) => {
                        const key = h.holding_id;
                        const isOpen = open.has(key);
                        const st = h.lots[0].basis_status;
                        const basisSum = h.lots.reduce((s, l) => s + Number(l.basis_total ?? 0), 0);
                        return (
                          <Fragment key={key}>
                            <tr
                              onClick={() =>
                                setOpen((s) => {
                                  const n = new Set(s);
                                  if (n.has(key)) n.delete(key);
                                  else n.add(key);
                                  return n;
                                })
                              }
                              className="wp-hline cursor-pointer"
                            >
                              <td className="py-[6px] text-[14px]">
                                <span className="num mr-2 inline-block w-[12px] text-[11px] font-bold text-[var(--accent)]">
                                  {isOpen ? "–" : "+"}
                                </span>
                                {/* Two borderless inputs side by side: with
                                    nothing between them, a holding name that
                                    fills its 230px runs straight into the
                                    ticker and the pair reads as one field.
                                    The gap is the only thing separating them,
                                    so it has to be bigger than the space
                                    between two words. Step 3 has always set
                                    it; this row never did, which is why the
                                    two steps spaced the same inputs
                                    differently. */}
                                <span className="inline-flex items-center gap-5 align-middle"
                                      onClick={(e) => e.stopPropagation()}>
                                  <MiniText value={h.holding_name} placeholder="holding name" wide
                                            autoFocus={h.holding_id === fresh}
                                            onChange={(v) => editHolding(ai, hi, { holding_name: v })} />
                                  <MiniText value={h.ticker ?? ""} placeholder="ticker"
                                            onChange={(v) => editHolding(ai, hi, { ticker: v || null })} />
                                </span>
                              </td>
                              <td className="py-[6px] text-[12.5px] text-[var(--muted)]"
                                  onClick={(e) => e.stopPropagation()}>
                                <MiniSel value={h.product_type} options={[...PRODUCT_TYPE]} group="product_type"
                                         onChange={(v) => editHolding(ai, hi, { product_type: v })} />
                                {/* Said on the row that causes it, not only in
                                    the panel below: the advisor is looking at
                                    this line when they choose the product. */}
                                {isSetAside(h) && (
                                  <span className="ml-2 align-middle">
                                    <Tag tone="warn">not modelled</Tag>
                                  </span>
                                )}
                              </td>
                              <td className="num py-[6px] text-right text-[14px]">
                                {/* Struck through, because this money does not
                                    reach the analysis. The figure stays
                                    readable -- the client still owns it. */}
                                <span className={isSetAside(h) ? "line-through opacity-55" : undefined}>
                                  <span className="text-[var(--faint)]">$</span>{usd(h.market_value)}
                                </span>
                              </td>
                              <td className="num py-[6px] text-right text-[14px]">
                                {st === "known"
                                  ? <><span className="text-[var(--faint)]">$</span>{basisSum.toLocaleString("en-US")}</>
                                  : <span className="text-[var(--faint)]">—</span>}
                              </td>
                              <td className="py-[6px] text-right"><Status s={st} /></td>
                              <td className="num py-[6px] text-right text-[13px] text-[var(--muted)]"
                                  onClick={(e) => e.stopPropagation()}>
                                {h.lots.length}
                                <button onClick={() => dropHolding(ai, hi)} title="remove holding"
                                        aria-label="remove holding"
                                        className="icon-x ml-3 align-middle">&times;</button>
                              </td>
                            </tr>

                            {isOpen && h.ticker && DETAIL[h.ticker] && <HoldingDetail d={DETAIL[h.ticker]} />}

                            {isOpen && h.lots.map((l, li) => {
                              const tm = term(l.acquisition_date);
                              return (
                                <tr key={l.lot_id} className="wp-hlot text-[12.5px] text-[var(--ink-2)]">
                                  <td className="py-[5px] pl-[25px]">
                                    <input
                                      {...boundedDate(
                                        l.acquisition_date,
                                        (v) => editLot(ai, hi, li, { acquisition_date: v || null }),
                                        EARLIEST_LOT, valuationDate,
                                      )}
                                      className="num border-0 bg-transparent p-0 text-[12px] outline-none" />
                                    {tm && (
                                      <span className="ml-3 align-middle">
                                        <Tag tone={tm === "short" ? "warn" : "plain"}>{tm}</Tag>
                                      </span>
                                    )}
                                  </td>
                                  <td className="py-[5px] text-[11.5px]">
                                    <MiniSel value={l.how_acquired ?? "purchase"} options={[...HOW_ACQUIRED]}
                                             group="how_acquired"
                                             onChange={(v) => editLot(ai, hi, li, { how_acquired: v })} />
                                  </td>
                                  <td className="py-[5px] text-right">
                                    <MiniNum value={l.market_value}
                                             onChange={(v) => editLot(ai, hi, li, { market_value: v })} />
                                  </td>
                                  <td className="py-[5px] text-right">
                                    {l.basis_status === "known" ? (
                                      <MiniNum value={l.basis_total ?? ""}
                                               onChange={(v) => editLot(ai, hi, li, { basis_total: v || null })} />
                                    ) : (
                                      /* Was a stray ", " here -- a lone comma
                                         in a money column. Step 3 shows an em
                                         dash for a lot with no known basis,
                                         and that is also what the rest of this
                                         table uses for "not computable". */
                                      <span className="text-[var(--faint)]">&mdash;</span>
                                    )}
                                  </td>
                                  <td className="py-[5px] text-right">
                                    <MiniSel value={l.basis_status} options={basisOptions(a.tax_bucket)} group="basis_status" right
                                             onChange={(v) =>
                                               editLot(ai, hi, li, {
                                                 basis_status: v as CiLot["basis_status"],
                                                 basis_total: v === "known" ? (l.basis_total ?? "") : null,
                                               })} />
                                  </td>
                                  <td className="num py-[5px] text-right text-[var(--faint)]">
                                    {h.lots.length > 1 && (
                                      <button onClick={() => dropLot(ai, hi, li)} title="remove lot"
                                              aria-label="remove lot"
                                              className="icon-x">&times;</button>
                                    )}
                                  </td>
                                </tr>
                              );
                            })}

                            {isOpen && (
                              <tr>
                                <td colSpan={6} className="py-[6px] pl-[25px]">
                                  {a.tax_bucket === "taxable" ? (
                                    <button onClick={() => addLot(ai, hi)}
                                            className="wp-pill wp-pill-sm wp-pill-quiet">
                                      + add lot
                                    </button>
                                  ) : (
                                    <span className="text-[11px] text-[var(--faint)]">
                                      one lot only, no capital gain exists outside a taxable account
                                    </span>
                                  )}
                                </td>
                              </tr>
                            )}
                          </Fragment>
                        );
                      })}
                      <tr>
                        <td colSpan={6} className="py-[10px]">
                          <button onClick={() => addHolding(ai)} className="wp-add num">
                            + add holding
                          </button>
                        </td>
                      </tr>
                    </tbody>
                  </table>
                  </div>
                </section>
              ))
            )}

            {accounts.length > 0 && (
              <>
                <div className="mt-6">
                  <AddAccount adding={adding} setAdding={setAdding} onAdd={addAccount} />
                </div>

                {problems.length > 0 && (
                  <Callout
                    tone="bad"
                    title={`${problems.length} rule${problems.length > 1 ? "s" : ""} the engine would reject`}
                  >
                    {/* WEB-31: "validators/rules.py" means nothing to an advisor. */}
                    These are the engine&rsquo;s own rules. Each one would stop the run,
                    so they are caught here instead of seven minutes in.
                    {problems.slice(0, 10).map((x) => (
                      <div key={x} className="mt-[6px]">{x}</div>
                    ))}
                  </Callout>
                )}

                {/* The input policy, raised where the money is typed in.
                    Not a rule violation -- the record is valid and the run
                    goes ahead -- so it is a note, not a failure. It has to be
                    said HERE: by the time the proposal document is open, the
                    client's total has silently shrunk and nothing on the page
                    explains the missing money. */}
                {aside.any && (
                  <Callout
                    tone="warn"
                    title={`${usdShort(aside.setAside)} will not be modelled`}
                  >
                    {SET_ASIDE_RULE}
                    <div className="mt-[10px]">
                      {aside.items.map((i) => (
                        <div key={i.holdingId} className="mt-[4px]">
                          <b>{i.name}</b>
                          {i.ticker ? ` (${i.ticker})` : ""} in {i.accountId} ·{" "}
                          {usd2(i.value)} · {lab("product_type", i.productType)}
                        </div>
                      ))}
                    </div>
                    {aside.emptied.length > 0 && (
                      <div className="mt-[10px]">
                        {aside.emptied.join(", ")} hold{aside.emptied.length > 1 ? "" : "s"} nothing
                        else, so {aside.emptied.length > 1 ? "those accounts leave" : "that account leaves"}{" "}
                        the record entirely.
                      </div>
                    )}
                    <div className="mt-[10px]">
                      Everything after this step — the proposal, the projection,
                      the back-test, the recommendation — is about the remaining{" "}
                      <b>{usd2(aside.modelled)}</b>. The reconciliation below still
                      uses the full {usd2(t.total)}, because that is what the client
                      actually holds and what step 1 has to agree with.
                    </div>
                  </Callout>
                )}

                {/* Said, but never in the way. See ciWarnings. */}
                {recordNotes.length > 0 && (
                  <Callout
                    tone="warn"
                    title={`${recordNotes.length} thing${recordNotes.length > 1 ? "s" : ""} worth knowing`}
                  >
                    The engine will run. These change how much of the answer rests on
                    stated facts rather than filled-in ones.
                    {recordNotes.slice(0, 10).map((x) => (
                      <div key={x} className="mt-[6px]">{x}</div>
                    ))}
                  </Callout>
                )}

                <Inset label="WEALTH RECONCILIATION" note="wealth_reconciliation · value_by_scope">
                  {/* The captions were the schema's own field names --
                      `total_value`, `persona_investable_wealth`,
                      `reconciliation.pass`. The pointer belongs on this panel
                      (it is in the Inset's note, top right) but not on every
                      tile: the reader of this screen is an adviser checking a
                      client's money, and `persona_investable_wealth` is the
                      engine's word for "what the client told you". */}
                  <div className="grid grid-cols-5 gap-3">
                    <Tile v={usdShort(t.total)} k={`Entered here · ${t.accounts} account${t.accounts === 1 ? "" : "s"} · ${t.holdings} holding${t.holdings === 1 ? "" : "s"}`} />
                    <Tile v={wealth ? usdShort(wealth) : "—"} k="Stated on step 1" />
                    <Tile v={usdShort(Math.round(diff * 100) / 100)} k="Difference · tolerance $1,000" />
                    {/* `reconciles`, not `diff <= 1000`: the gate on Continue
                        also refuses a record whose own stated wealth differs
                        from the persona, so a tile reading PASS over a
                        disabled button said nothing useful. */}
                    {!wealth
                      // Nothing was stated on step 1, so there is no second
                      // number to agree with. PASS would claim a check that
                      // never ran.
                      ? <Tile v="—" k="Reconciliation · nothing stated to compare" />
                      : reconciles
                        ? <Tile tone="ok" v="PASS" k="Reconciliation" />
                        : <Tile tone="bad" v="FAIL" k="Reconciliation" />}
                    <Tile tone={t.unknowns > 0 ? "warn" : undefined} v={String(t.unknowns)} k="Lots without known basis" />
                  </div>

                  {/* Two different totals now exist and they are both right,
                      so both are named. Reconciliation is about what the
                      client HOLDS; the analysis is about what we will model.
                      Leaving the difference to be inferred from a tile is how
                      an advisor ends up reading the second figure as the
                      first. */}
                  {aside.any && (
                    <div className="mt-3 text-[12.5px] leading-[1.6] text-[var(--ink-2)]">
                      Of the {usd2(t.total)} entered, <b>{usd2(aside.modelled)}</b> is
                      analysed and <b>{usd2(aside.setAside)}</b> ({(aside.share * 100).toFixed(1)}%)
                      is set aside unmodelled. The tiles above reconcile the full
                      amount against step 1, which is the check the engine makes.
                    </div>
                  )}

                  {/* Why it failed, in the panel that failed it. The sentence
                      under the page used to be the only explanation, and it
                      names one cause without showing the arithmetic -- so an
                      adviser looking at FAIL beside a $34K difference could
                      not see which of the two numbers to trust, or that a
                      slice of the portfolio had been excluded from the
                      comparison at all. Closed by default: it is four lines
                      of arithmetic nobody needs while the panel reads PASS. */}
                  {!reconciles && wealth > 0 && (
                    <details className="wp-why mt-3">
                      <summary>Why this does not reconcile</summary>
                      <div className="wp-why-body">
                        <Line k="Accounts entered on this step" v={usd2(t.total)} />
                        {excluded > 0 && (
                          <Line k="Held outside the review (excluded_value)" v={usd2(excluded)} />
                        )}
                        <Line k="Compared against the persona" v={usd2(t.total + excluded)} strong />
                        <Line k="Investable wealth stated on step 1" v={usd2(wealth)} />
                        {statedWealth !== null && (
                          <Line k="Wealth the uploaded record was built against" v={usd2(statedWealth)} />
                        )}
                        <Line k="Difference" v={usd2(diff)} strong />
                        <p style={{ margin: "10px 0 0", fontSize: 12, lineHeight: 1.55, color: T.muted }}>
                          {wealthClash
                            ? <>The uploaded portfolio states a client wealth that is not the one on
                                step 1. The engine refuses that pair before it runs, because it cannot
                                tell which of the two describes the client.</>
                            : <>The engine requires the accounts to add up to the client&rsquo;s investable
                                wealth within <b>$1,000</b>. They are out by <b>{usd2(diff)}</b>, so either a
                                holding is missing or wrong here, or the figure typed on step 1 is.</>}
                          {" "}The accounts are itemised down to the lot and the step 1 figure is usually
                          typed from memory, so the accounts are normally the better evidence.
                        </p>
                        <button
                          onClick={adoptPortfolioTotal}
                          className="wp-pill wp-pill-sm"
                          style={{ marginTop: 12 }}
                        >
                          Use {usdShort(t.total + excluded)} as the client&rsquo;s wealth
                        </button>
                      </div>
                    </details>
                  )}

                  <div className="wp-facts mt-4">
                    <span>taxable <b style={{ color: T.ink, fontWeight: 700 }}>{usdShort(t.taxable)}</b></span>
                    <span>tax deferred <b style={{ color: T.ink, fontWeight: 700 }}>{usdShort(t.deferred)}</b></span>
                    <span>tax free <b style={{ color: T.ink, fontWeight: 700 }}>{usdShort(t.roth)}</b></span>
                  </div>
                </Inset>
              </>
            )}

            {/* "Will it last" used to sit here as well as on step 03, where a second
                block answered the same question from fabricated numbers. The fake one
                is gone and the real one stays on 03, next to the baseline it belongs
                to: this step is still being typed into, and projecting a record the
                advisor has not finished describing invites a verdict on a draft. */}

            {/* The "Continue to proposals" button that used to open this row is
                gone: the action bar at the end of the page is the same step,
                and two buttons a few inches apart doing one thing is a reader
                asking which is the real one. The sentence stays -- it is the
                only place that says WHY continuing is blocked, and it carries
                the one-click fix for a wealth that does not reconcile. */}
            <div className="mt-10 flex items-center gap-6 pt-6" style={{ borderTop: `1px solid ${T.line}` }}>
              <span className="text-[13px]" style={{ color: T.muted }}>
                {accounts.length === 0
                  ? "Add at least one account first"
                  : problems.length > 0
                    ? `${problems.length} rule violation${problems.length > 1 ? "s" : ""} to fix first`
                    : wealthClash
                      ? (
                        <>
                          The uploaded portfolio was built against a client wealth of{" "}
                          {usdShort(statedWealth ?? 0)}, but the client record says{" "}
                          {usdShort(wealth)}. The engine refuses the pair.{" "}
                          <button
                            onClick={adoptPortfolioTotal}
                            className="font-semibold text-[var(--accent)] underline underline-offset-2"
                          >
                            Use {usdShort(t.total + excluded)}
                          </button>
                        </>
                      )
                    : !reconciles
                      ? (
                        <>
                          The accounts total {usdShort(t.total)}, the persona says{" "}
                          {usdShort(wealth)}, the engine rejects a record that does not
                          reconcile.{" "}
                          <button
                            onClick={adoptPortfolioTotal}
                            className="font-semibold text-[var(--accent)] underline underline-offset-2"
                          >
                            Use {usdShort(t.total)} as the client&rsquo;s wealth
                          </button>
                        </>
                      )
                      : `${t.unknowns} unknown${t.unknowns === 1 ? "" : "s"} carried forward, neither blocks the run`}
              </span>
            </div>
          </Panel>
        </Col>
      </Grid>

      {/* The one way on from this step. `onContinue`, not a bare href: it
          calls saveCi() first, and leaving by a plain link navigated away
          without persisting anything typed since the page loaded -- step 03
          then read back the previous portfolio. Same gate the in-page button
          used, `!reconciles` included: the engine refuses a record whose
          accounts do not add up to the persona's wealth, so there is no point
          carrying it forward. */}
      <ActionBar
        bad={problems.length > 0 || accounts.length === 0 || !reconciles}
        status={accounts.length === 0
          ? <><b style={{ color: T.ink }}>Nothing entered yet.</b> Add a holding, or load a household.</>
          : problems.length > 0
            ? <><b style={{ color: T.ink }}>{problems.length} problem{problems.length > 1 ? "s" : ""}.</b> {problems[0]}</>
            : !reconciles
              ? <><b style={{ color: T.ink }}>{usdShort(t.total)} against a stated {usdShort(wealth)}.</b> The engine refuses a record that does not reconcile, see the note above.</>
              : <><b style={{ color: T.ink }}>{usdShort(t.total)} across {t.holdings} holdings.</b> Next, enter the proposal.</>}
        back={<BarButton kind="back" href="/client/">&lsaquo; Client</BarButton>}
        next={<BarButton kind="next" onClick={onContinue} disabled={accounts.length === 0 || problems.length > 0 || !reconciles}>Proposed portfolio &rsaquo;</BarButton>}
      />
    </IntakeShell>
  );
}

/* ── pieces ─────────────────────────────────────────────────────── */

function HoldingDetail({ d }: { d: Detail }) {
  return (
    <tr>
      <td colSpan={6} className="px-0 py-2">
        {/* The reference never rules a sub-block off; it insets it on a
            rounded surface-2 panel. */}
        <div
          className="grid grid-cols-4 gap-x-10 gap-y-6 px-[22px] py-[20px]"
          style={{ background: T.surface2, borderRadius: 22 }}
        >
          <Group title="Identity" source="catalogue">
            <Kv k="exposure_class" v={lab("exposure_class", d.exposure_class)} opts={EXPOSURE_CLASS.length} />
            <Kv k="data_domain" v={lab("data_domain", d.data_domain)} opts={DATA_DOMAIN.length} />
          </Group>
          <Group title="Costs" source="catalogue">
            <Kv k="expense_ratio_net" v={d.expense_ratio_net ?? "—"} />
            <Kv k="cost_to_sell_pct" v={d.cost_to_sell_pct ?? "—"} />
            <Kv k="performance_source.kind" v={lab("perf_kind", d.perf_kind)} opts={PERF_KIND.length} />
          </Group>
          <Group title="Exit terms" source="client record">
            <Kv k="exit_terms.kind" v={lab("exit_kind", d.exit_kind)} opts={EXIT_KIND.length} />
            {d.exit_note && (
              <div
                className="mt-2 rounded-[14px] px-3 py-2 text-[11px] leading-[1.45]"
                style={{ background: T.warnBg, color: T.warnFg }}
              >⚠ {d.exit_note}</div>
            )}
          </Group>
          <Group title="Liquidity & tax flags" source="client record">
            <Kv k="liquidity.sellable" v={lab("bool", String(d.sellable))} warn={!d.sellable} />
            <div className="wp-facts">
              {TAX_FLAGS.map((f) => (
                <span key={f} title={f}>{lab("tax_flags", f)}</span>
              ))}
            </div>
          </Group>
        </div>
      </td>
    </tr>
  );
}

function Group({ title, source, children }: { title: string; source: string; children: React.ReactNode }) {
  return (
    <div>
      <div className="mb-3 flex items-baseline gap-2">
        <span className="text-[10px] font-bold uppercase tracking-[0.14em]">{title}</span>
        <span className="ml-auto text-[9.5px]" style={{ color: T.muted }}>{source}</span>
      </div>
      {children}
    </div>
  );
}

function Kv({ k, v, opts, warn }: { k: string; v: string; opts?: number; warn?: boolean }) {
  return (
    <div className="flex items-baseline gap-2 py-[4px]">
      <span className="text-[10px]" style={{ color: T.muted }}>{k}</span>
      <span className="h-px flex-1" style={{ background: T.line }} />
      <span className="text-[12px] font-semibold" style={warn ? { color: T.warn } : undefined}>{v}</span>
      {opts && <span className="text-[9px]" style={{ color: T.muted }}>1/{opts}</span>}
    </div>
  );
}

function Locked() {
  return (
    <IntakeShell step={2}>
      <Hero
        step="Step 2 of 3"
        chip="Current portfolio"
        title={<>Start with<br />the client.</>}
        lede={<>
          A portfolio on its own cannot be analysed. Which tax rules apply, when
          penalties bite and what counts as success all come from the persona,
          so step 1 has to be finished before this one means anything.
        </>}
      />
      <ActionBar
        bad
        status={<><b style={{ color: T.ink }}>Step 1 is not finished.</b> The persona decides every rule applied here.</>}
        next={<BarButton kind="next" href="/client/">Build the client persona &rsaquo;</BarButton>}
      />
    </IntakeShell>
  );
}

function Status({ s }: { s: "known" | "unknown" | "not_applicable" }) {
  // Rule 5 of the README: a state is always a word, and the colour only
  // repeats it. The reference's unit for that pairing is the tag, which has
  // one size -- the `small` variant the hairline version needed is gone.
  return (
    <Tag tone={s === "known" ? "ok" : s === "unknown" ? "warn" : "plain"}>
      {lab("basis_status", s)}
    </Tag>
  );
}

function Lim({ warn, text, sub }: { warn?: boolean; text: string; sub: string }) {
  return (
    // Moved out of the dark sidebar with the shell; takes page ink now.
    <div className="flex gap-2 py-1 text-[11.5px] leading-[1.4]" style={{ color: T.muted }}>
      <span className="flex-none font-bold" style={{ color: warn ? T.warn : T.ok }}>{warn ? "⚠" : "✓"}</span>
      <span>
        <b className="block font-semibold" style={{ color: T.ink }}>{text}</b>
        {sub}
      </span>
    </div>
  );
}


/* ── inline editors ─────────────────────────────────────────────
   Deliberately plain: a table row is not the place for boxed inputs, so these
   read as text until focused. */

function MiniSel({
  value, options, group, onChange, bold, right,
}: {
  value: string; options: string[]; group?: string;
  onChange: (v: string) => void; bold?: boolean; right?: boolean;
}) {
  return (
    <select
      value={value}
      onChange={(e) => onChange(e.target.value)}
      className={`cursor-pointer border-0 bg-transparent p-0 outline-none ${
        bold ? "text-[14.5px] font-bold tracking-[-0.012em]" : "text-[12px]"
      } ${right ? "text-right" : ""}`}
    >
      {options.map((o) => (
        <option key={o} value={o}>{group ? lab(group, o) : o}</option>
      ))}
    </select>
  );
}

function MiniText({
  value, onChange, placeholder, wide, autoFocus,
}: { value: string; onChange: (v: string) => void; placeholder?: string; wide?: boolean;
     autoFocus?: boolean }) {
  return (
    <input
      value={value}
      placeholder={placeholder}
      autoFocus={autoFocus}
      onChange={(e) => onChange(e.target.value)}
      className={`${wide ? "w-[230px] text-[14px] font-medium" : "w-[86px] num text-[11.5px] text-[var(--muted)]"} border-0 bg-transparent p-0 outline-none placeholder:text-[var(--faint)]`}
    />
  );
}

/** Digits only, comma-grouped. The stored value stays a plain string. */
function MiniNum({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <span className="num">
      <span className="text-[var(--faint)]">$</span>
      <input
        inputMode="numeric"
        value={value === "" ? "" : Number(value).toLocaleString("en-US")}
        placeholder="0"
        onChange={(e) => onChange(e.target.value.replace(/[^0-9]/g, ""))}
        className="num w-[92px] border-0 bg-transparent p-0 text-right text-[12.5px] outline-none placeholder:text-[var(--faint)]"
      />
    </span>
  );
}

function AddAccount({
  adding, setAdding, onAdd,
}: { adding: boolean; setAdding: (v: boolean) => void; onAdd: (t: string) => void }) {
  const [type, setType] = useState<string>("taxable_brokerage");
  if (!adding) {
    return (
      <button onClick={() => setAdding(true)} className="wp-add">
        + add an account
      </button>
    );
  }
  return (
    <span className="wp-acct !mt-0">
      <select value={type} onChange={(e) => setType(e.target.value)} className="text-[13px]">
        {ACCOUNT_TYPE.map((t) => (
          <option key={t} value={t}>{lab("account_type", t)}</option>
        ))}
      </select>
      <Tag>{lab("tax_bucket", bucketFor(type))} &middot; derived</Tag>
      <button onClick={() => onAdd(type)} className="wp-pill wp-pill-sm ml-auto">
        add
      </button>
      <button onClick={() => setAdding(false)} className="wp-pill wp-pill-sm wp-pill-quiet">
        cancel
      </button>
    </span>
  );
}

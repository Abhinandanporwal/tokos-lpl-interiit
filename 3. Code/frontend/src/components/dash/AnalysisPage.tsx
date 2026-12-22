"use client";

/* ---------------------------------------------------------------------------
   The analysis dashboard.

   Design: the Tokos dashboard -- glass top bar, dark recommendation hero,
   pill tab bar, rounded panels, forest/lime. Structure and wording: the v2
   wireframe. The run's LOADER is not here on purpose; this app already runs
   one on the proposal step (components/RunOverlay).

   Everything is read from two immutable artifacts, comparison.json and
   decision.json, so the same ?run= id renders the same page tomorrow with no
   engine involved. A figure the engine could not compute renders as "not
   available" with its reason -- never as $0.
--------------------------------------------------------------------------- */

import { Fragment, Suspense, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";
import Link from "next/link";
import { pollRun, SAMPLE_RUN } from "@/lib/api";
import { adapt, checkCost, type AdaptReport } from "@/lib/adapt";
import {
  ARTIFACT_ORDER, getPortfolios, loadArtifacts, shortfalls, toRaw,
  type ArtifactSet, type RawHolding, type RawPortfolios,
} from "@/lib/artifacts";
import { capDp } from "@/lib/format";
import { loadDraft, ageFrom, type Draft } from "@/lib/store";
import { STATE, declaresSynthetic, type Persona } from "@/lib/proposal-contract";
import { BrandMarkSwap } from "@/components/BrandMark";
import { annualise, maxDrawdown, volatility, windowReturn } from "@/lib/series";
import { Chart, type Series, type Slot } from "./Chart";
import {
  BENCHMARKS, COST_LABEL, GROUPS, KIND_CLASS, KIND_NAME, critName, critValue, grouped,
  dprose, kfmt, mlabel, money, mprose, num, pct, plainSource, sentenceList, yearsWord,
  type Comparison, type DecisionDoc, type Criterion, type Fan, type ScoreRow,
} from "@/lib/dash";
import "@/styles/dashboard.css";

const NA = <span className="ph">not available</span>;

/** A formatted value, or the "not available" phrase. Never a silent zero. */
function V({ children }: { children: string | null | undefined }) {
  return <>{children ?? NA}</>;
}

/* A headline figure that counts up to itself, as the reference's hero stats
   do. It is handed the finished string rather than a number, because the
   formatting on this page carries meaning -- the sign, the K and M suffixes,
   the currency -- and reproducing it here would be a second, divergent
   formatter. So the digits are lifted out, counted, and put back between the
   same prefix and suffix.

   It only counts a string whose figure is at the front behind at most a sign
   or a currency mark. "Not by 100" is a sentence, not a quantity, and watching
   it tick up from "Not by 0" would be nonsense. */
/* The sign is deliberately left to the prefix group rather than captured with
   the digits. Counting a negative magnitude and re-rendering it behind a
   prefix that already carries the minus printed it twice -- "-$-5K". The
   figure counted here is always the magnitude; whatever marks it as a loss
   stays put. */
const COUNTABLE = /^([^0-9A-Za-z]{0,2})(\d[\d,]*(?:\.\d+)?)(.*)$/;

function Count({ children }: { children: string | null | undefined }) {
  const text = children ?? "";
  const m = COUNTABLE.exec(text);
  const target = m ? Number(m[2].replace(/,/g, "")) : null;
  const [shown, setShown] = useState<number | null>(target);

  useEffect(() => {
    if (target === null) return;
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) { setShown(target); return; }
    const t0 = performance.now();
    let raf = 0;
    const step = (now: number) => {
      const t = Math.min(1, (now - t0) / 1300);
      // Ease-out cubic: fast at first, settling onto the figure.
      setShown(target * (1 - Math.pow(1 - t, 3)));
      if (t < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [target]);

  if (!m || target === null || shown === null) return <V>{children}</V>;
  // Mirror the decimals the source figure carries, but never past the app's
  // display ceiling -- a raw artifact float would otherwise count in 16 places.
  const dec = capDp((m[2].split(".")[1] ?? "").length);
  const grouped = shown.toLocaleString("en-US", { minimumFractionDigits: dec, maximumFractionDigits: dec });
  return (
    // Tabular figures, or the whole headline jitters sideways as it counts.
    <span style={{ fontVariantNumeric: "tabular-nums" }}>{m[1]}{grouped}{m[3]}</span>
  );
}

type AccItem = { title: string; tag: "Watch" | "Holds"; body: string };

/* The reference's accordion: one open at a time, the first open to begin
   with, and the body opening on a grid-template-rows transition rather than a
   height -- which is what lets it animate to the content's own height without
   anyone measuring it. */
function Acc({ items }: { items: AccItem[] }) {
  const [open, setOpen] = useState(0);
  return (
    <div className="acc">
      {items.map((it, i) => (
        <div className={`acc-item${i === open ? " is-open" : ""}`} key={it.title}>
          <button
            type="button"
            className="acc-btn"
            aria-expanded={i === open}
            // Clicking the open one closes it: -1 is no selection, not item 0.
            onClick={() => setOpen(i === open ? -1 : i)}
          >
            <span className="t">{it.title}</span>
            <span className={`acc-tag ${it.tag.toLowerCase()}`}>{it.tag}</span>
            <span className="acc-ic" />
          </button>
          <div className="acc-body"><div><p>{it.body}</p></div></div>
        </div>
      ))}
    </div>
  );
}

const TABS = [
  { n: "01", id: "s1", label: "Wealth" },
  { n: "02", id: "s2", label: "Money lasts" },
  { n: "03", id: "s3", label: "Holdings" },
  { n: "04", id: "s4", label: "Back-test" },
  { n: "05", id: "s5", label: "Drivers" },
  { n: "06", id: "s6", label: "Final portfolio" },
];

const WINDOWS: [string, number][] = [["1Y", 12], ["3Y", 36], ["5Y", 60], ["8Y", 96], ["10Y", 0]];

/** Age on a stated date. Both arguments come from the run, so the answer is
 *  the same every time the run is opened -- which is the whole point of an
 *  immutable artifact. Returns null rather than guessing when either is
 *  absent or unparseable. */
function ageAt(dob?: string, onDate?: string): number | null {
  if (!dob || !onDate) return null;
  const d = new Date(dob);
  const t = new Date(onDate);
  if (Number.isNaN(d.getTime()) || Number.isNaN(t.getTime())) return null;
  let a = t.getFullYear() - d.getFullYear();
  const m = t.getMonth() - d.getMonth();
  if (m < 0 || (m === 0 && t.getDate() < d.getDate())) a -= 1;
  return Number.isFinite(a) ? a : null;
}

const SLEEVE_COLOUR: Record<string, string> = {
  Equity: "var(--ac-large)",
  Bonds: "var(--ac-bonds)",
  Cash: "var(--ac-other)",
  Annuity: "var(--ac-annuity)",
  Alternatives: "var(--ac-real)",
};
const SLEEVE_NAME: Record<string, string> = {
  Equity: "Shares", Bonds: "Bonds", Cash: "Cash", Annuity: "Annuity", Alternatives: "Other",
};

/* Where the year's money comes from. The keys are the ones this engine
   actually emits -- `withdrawn_from_portfolio_gross`, not `..._net`, and no
   `annuity_income` or `other_income`, which never existed in the artifact and
   so contributed nothing but two invisible bars. `contributions` is money
   going the other way, and is shown separately rather than mixed in here. */
const INCOME_PARTS: [string, string, string, string][] = [
  ["Savings", "withdrawn_from_portfolio_gross", "var(--rec)", "var(--ac-large-fg)"],
  ["Social Security", "social_security", "#3ab67d", "#0b2a1b"],
  ["Wages", "wages", "var(--cur)", "#0b2a1b"],
  ["Required withdrawals", "required_distribution", "var(--ac-annuity)", "#0b2a1b"],
];

/** `run` is for a page that has one fixed run and no query string -- the
 *  sample dashboard at /analysis-example. `?run=` still wins when present, so
 *  /analysis is unchanged. */
export default function AnalysisPage({ run }: { run?: string } = {}) {
  return (
    <Suspense fallback={<Frame><p className="panel-sub">Loading the run…</p></Frame>}>
      <Analysis fixedRun={run} />
    </Suspense>
  );
}

/** The chrome without the content: used for the empty, error and loading states. */
function Frame({ children, theme = "light" }: { children: React.ReactNode; theme?: string }) {
  return (
    <div className="dash" data-theme={theme}>
      <header className="topbar">
        <Brand />
        <div className="chips" />
        <div className="top-actions">
          <Link className="btn-edit" href="/client/">Edit inputs</Link>
        </div>
      </header>
      <main className="dash-main">
        <div className="panel panel-standalone">{children}</div>
      </main>
    </div>
  );
}

function Brand() {
  return (
    <Link className="brand" href="/about/" aria-label="Tokos: about">
      <BrandMarkSwap variant="lockup" height={24} />
    </Link>
  );
}

/* Why the page is not showing a dashboard. Each one is a different sentence
   to the reader, and they used to be one: any failure to read
   comparison.json started a poll and then, if the poll ended, printed the
   raw exception. A run that finished without writing a comparison waited
   twenty seconds to say "that run has no results". */
type Stage =
  | { k: "loading" }
  | { k: "ready" }
  | { k: "pending"; stage?: string }
  | { k: "unknown-run" }
  | { k: "failed"; detail?: string }
  | { k: "no-comparison"; detail?: string }
  | { k: "invalid"; detail?: string };

function Analysis({ fixedRun }: { fixedRun?: string }) {
  const runId = useSearchParams().get("run") ?? fixedRun ?? null;
  const isSample = runId === SAMPLE_RUN;
  const [cmp, setCmp] = useState<Comparison | null>(null);
  const [dec, setDec] = useState<DecisionDoc | null>(null);
  const [stage, setStage] = useState<Stage>({ k: "loading" });
  /* What this particular run could and could not supply. Kept so the page can
     say so rather than showing a blank panel with no explanation. */
  const [report, setReport] = useState<AdaptReport | null>(null);
  const [arts, setArts] = useState<ArtifactSet | null>(null);
  const [per, setPer] = useState<Persona | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [theme, setTheme] = useState("light");

  useEffect(() => setDraft(loadDraft()), []);

  useEffect(() => {
    if (!runId) return;
    let live = true;
    let stop: (() => void) | undefined;
    const ac = new AbortController();

    /* Seven artifacts, not two.
       Half of what this page shows lives in files it used to never open:
       the day-one cost and the sleeve mix are in candidates.json, every
       retirement figure is in projection.json, the portfolio the client ends
       up holding -- with the tax lots being sold -- is in plan.json, and the
       client themselves is in persona.json. adapt() reconciles all of it into
       the one shape the page reads.

       Only comparison.json is required. A run missing the optional six is
       degraded, not broken: the adapter blanks what it cannot source and
       reports it. portfolios.json (97 KB) is deliberately absent -- it is
       fetched on demand when a row is expanded.

       `loadArtifacts` never throws. It classifies each read, so the three
       reasons a file is unreadable -- still being written, never written,
       could not be fetched -- stay apart all the way to the screen. */
    const load = async (): Promise<boolean> => {
      const set = await loadArtifacts(runId, ac.signal);
      if (!live) return true;
      setArts(set);
      setPer(set.persona.data);

      const c0 = set.comparison;
      if (c0.state !== "ok") {
        if (c0.state === "unknown-run") setStage({ k: "unknown-run" });
        else if (c0.state === "pending") setStage({ k: "pending" });
        else if (c0.state === "missing") setStage({ k: "no-comparison", detail: c0.detail });
        else if (c0.state === "invalid") setStage({ k: "invalid", detail: c0.detail });
        else setStage({ k: "failed", detail: c0.detail });
        // Only "not yet" is worth waiting for.
        return c0.state !== "pending";
      }

      const raw = toRaw(set)!;
      const { cmp: c, dec: d, report } = adapt(raw);

      /* The itemised ledger and the headline cost are computed by different
         engines. If they disagree, one of them is wrong, and showing either
         is worse than saying so. */
      const cost = checkCost(raw);
      if (!cost.ok && cost.ledger !== null && cost.headline !== null) {
        report.warnings.push(
          `day-one cost disagrees: ledger ${cost.ledger.toFixed(2)} against headline ${cost.headline.toFixed(2)}`,
        );
      }
      shortfalls(set).forEach((s) => report.warnings.push(s));
      if (process.env.NODE_ENV !== "production" && report.warnings.length) {
        console.warn("[analysis] this run could not supply everything:", report);
      }

      setCmp(c);
      setDec(d);
      setReport(report);
      setStage({ k: "ready" });
      return true;
    };

    (async () => {
      const done = await load();
      if (done || !live) return;
      // Not there yet is not the same as not coming: wait for the pipeline,
      // then read the artifacts once rather than polling them.
      stop = pollRun(
        runId,
        (st) => live && setStage({ k: "pending", stage: st.stage }),
        () => { void load(); },
        2000,
        true,
      );
    })();

    return () => { live = false; stop?.(); ac.abort(); };
  }, [runId]);

  /* portfolios.json, read the first time a holdings list is opened and then
     kept: one fetch serves every row. */
  const [pf, setPf] = useState<{ state: string; data: RawPortfolios | null; detail?: string } | null>(null);
  const [pfBusy, setPfBusy] = useState(false);
  const loadPortfolios = () => {
    if (!runId || pf || pfBusy) return;
    setPfBusy(true);
    void getPortfolios(runId).then((r) => { setPf(r); setPfBusy(false); });
  };

  /* ----- shaping the scorecard ----- */
  const model = useMemo(() => {
    if (!cmp) return null;
    const sc = (cmp.scorecard ?? []).filter((s) => s.status === "ok" || s.kind === "current");
    const d = cmp.decision ?? {};
    const isSwitch = d.verdict === "switch";
    const cur = sc.find((s) => s.kind === "current") ?? null;

    /* The winner is resolved by ID. `winner_label` was being matched against
       `row.label`, which is a string the engine is free to retitle, and on a
       run where two shortlisted families share a wording it picks whichever
       comes first. `decision.winner_id` names the row outright. */
    const winner =
      sc.find((s) => s.id === d.winner_id)
      ?? sc.find((s) => s.label === d.winner_label)
      ?? null;
    const winLabel = winner?.label ?? d.winner_label;

    /* Real runs carry three to seven rows: the current portfolio, zero or
       more advisor proposals, and up to six shortlisted optimiser candidates.

       EVERY advisor proposal is drawn. An advisor who entered three proposals
       entered them to see them compared; collapsing to one and calling it "the
       stronger proposal" answered a question nobody asked, and -- see `merit`
       below -- could not even identify the stronger one reliably.

       The optimiser side still collapses to one row. Those candidates are the
       engine's own search output, not something the advisor chose, and all six
       on one axis is the noise the three-line rule was written against. */
    /* Ordering, best first.

       `rank` alone is not enough, and relying on it was a real defect: under
       the DOMINANCE mode the engine runs by default there is no score at all,
       so every row comes back `score: null, rank: 0`. The sort collapsed to a
       no-op and the page silently took whichever row happened to be first,
       while captioning it "the stronger proposal".

       `outcome` is what dominance mode actually decides with, so it is read
       first: a proposal that beats the current portfolio on something and
       loses on nothing outranks one that trades off, which outranks one that
       is beaten outright. Rank still breaks ties under the scoring modes,
       where it is populated and meaningful. */
    const OUTCOME_ORDER: Record<string, number> = {
      dominates: 0, trade_off: 1, dominated: 2,
    };
    const outcomeRank = (s: ScoreRow) => OUTCOME_ORDER[s.outcome ?? ""] ?? 1.5;
    /* The last tie-break is deliberately blunt. These figures arrive as
       paired differences and two equivalent proposals can differ by 5e-14 --
       floating-point residue, not a finding. Comparing them raw let that
       noise decide which proposal took the primary colour, and it could flip
       between runs of the same inputs. Below a dollar, call it a tie and let
       the sort's stability keep the order they were entered in. */
    const byWealth = (a: ScoreRow, b: ScoreRow) => {
      const va = Math.abs(num(a.wealth_vs_current_median) ?? 0);
      const vb = Math.abs(num(b.wealth_vs_current_median) ?? 0);
      return Math.abs(va - vb) < 1 ? 0 : vb - va;
    };
    const merit = (a: ScoreRow, b: ScoreRow) =>
      (a === winner ? -1 : b === winner ? 1 : 0)
      || outcomeRank(a) - outcomeRank(b)
      || (a.rank ?? 99) - (b.rank ?? 99)
      || byWealth(a, b);

    const bestOf = (of: ScoreRow[]) =>
      (winner && of.includes(winner) ? winner : null)
      ?? [...of].sort(merit)[0]
      ?? null;

    const advAll = sc.filter((s) => s.kind === "advisor");
    const opt = bestOf(sc.filter((s) => s.kind === "optimiser"));
    const props = [opt, ...[...advAll].sort(merit)].filter(Boolean) as ScoreRow[];

    /* Kept as a separate name because the criteria table is written against
       it, but it is now the same set the charts draw. */
    const allProps = props;

    const focus =
      (winner && props.includes(winner) ? winner : null) ??
      [...props].sort(
        (a, b) =>
          Math.abs(num(b.wealth_vs_current_median) ?? 0) - Math.abs(num(a.wealth_vs_current_median) ?? 0),
      )[0] ?? null;
    const shown = [...props, ...(cur ? [cur] : [])];
    return { sc, d, winner, winLabel, isSwitch, cur, props, allProps, advAll, focus, shown };
  }, [cmp]);

  /* ----- view state ----- */
  /** Keyed by row id, not label: a run can carry two rows worth the same
   *  words, and hiding one used to hide both. */
  const [off, setOff] = useState<Record<string, true>>({});
  const [basis, setBasis] = useState<"after" | "before">("after");
  const [age, setAge] = useState<number | null>(null);
  const [win, setWin] = useState("5Y");
  const [drvId, setDrvId] = useState<string | null>(null);
  const [tab, setTab] = useState("s1");
  /** The proposal the client document will report. Null until the advisor
   *  picks, so the report applies its own rule and the two agree by default. */
  const [piId, setPiId] = useState<string | null>(null);

  const prov = cmp?.provenance ?? {};
  const lastAge = prov.last_age ?? null;

  const R = (s: ScoreRow | null | undefined) => s?.figures?.retirement ?? {};
  const B = (s: ScoreRow | null | undefined) => s?.figures?.backtest ?? {};
  const F = (s: ScoreRow | null | undefined) => s?.figures ?? {};
  /* Colour and name keyed on KIND ALONE. Correct only while a kind holds one
     row: "Proposed", in the one orange the page means by it. These are the
     primitives; `cls` and `nm` below wrap them against the set actually being
     drawn, which is what every call site wants. */
  const kindSlot = (s: ScoreRow): Slot => KIND_CLASS[s.kind] ?? "pro";
  const kindName = (s: ScoreRow) => KIND_NAME[s.kind] ?? s.label;

  /* Put two advisor proposals side by side and kind alone breaks -- two
     columns, the same word, the same dot. These disambiguate against the set
     being drawn, so a row only takes the engine's own label, and its own
     colour slot, when it has a sibling to be told apart from. Single-proposal
     runs render exactly as before. */
  const peers = (set: ScoreRow[], s: ScoreRow) => set.filter((x) => x.kind === s.kind);
  const colName = (set: ScoreRow[], s: ScoreRow) =>
    peers(set, s).length > 1 ? s.label : kindName(s);

  /* The slot a row is DRAWN in, given the set it is drawn with. The first row
     of a kind keeps that kind's colour; a second and third advisor proposal
     take --pro2 / --pro3, which are their own validated hues rather than
     tints -- two orange lines at different opacities are indistinguishable the
     moment they cross. A fourth falls back to --pro plus a dot tint, which is
     a legend problem rather than a chart one. */
  const slotOf = (set: ScoreRow[], s: ScoreRow): Slot => {
    const base = kindSlot(s);
    if (base !== "pro") return base;
    const i = peers(set, s).findIndex((x) => x.id === s.id);
    return i === 1 ? "pro2" : i === 2 ? "pro3" : "pro";
  };
  const colDot = (set: ScoreRow[], s: ScoreRow) => {
    const sib = peers(set, s);
    const i = sib.findIndex((x) => x.id === s.id);
    const slot = slotOf(set, s);
    // Only tint once the dedicated slots are used up (the fourth sibling on).
    const tint = slot === "pro" && i > 2 ? ` d-alt${Math.min(i - 2, 3)}` : "";
    return `d d-${slot}${tint}`;
  };
  const isOn = (s: ScoreRow) => !off[s.id];

  /** A proposal that costs nothing and changes nothing is not a proposal. */
  const same = (s: ScoreRow) => {
    const d0 = num(F(s).day0?.amount);
    const w = num(s.wealth_vs_current_median);
    return s.kind !== "current" && d0 !== null && d0 < 0.5 && w !== null && Math.abs(w) < 0.5;
  };

  /* checkpoint ages: retirement, +10, +20, and the last age.

     The ages came from the wealth fan, which this engine does not produce --
     so with a real run the list was empty, and an empty list left `age` null,
     which closed the whole "will the money last" section and every chart with
     it. The ages the run genuinely knows about are the keys of
     success_by_age: 40 to 105, one per year. The fan is still preferred when
     it exists, so a richer artifact keeps working unchanged. */
  const fan0 = R(model?.cur).wealth_fan_after_tax ?? R(model?.focus).wealth_fan_after_tax;
  const AGES = useMemo(() => {
    if (fan0?.ages?.length) return fan0.ages;
    const curve = R(model?.cur).success_by_age ?? R(model?.focus).success_by_age;
    return Object.keys(curve ?? {}).map(Number).filter(Number.isFinite).sort((a, b) => a - b);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fan0, model?.cur, model?.focus]);
  const checks = useMemo(() => {
    /* The client's own file first, then the intake draft, and only then the
       first age the run simulated. `?? 0` used to sit at the end of that
       chain, which made age 0 a checkpoint candidate -- harmless because no
       run carries it, but it is a number nothing stated. */
    const stated = per?.household?.primary?.retirement_age
      ?? (draft?.retirement_age ? Number(draft.retirement_age) : null);
    const retAge = stated !== null && Number.isFinite(stated)
      ? Math.round(Number(stated))
      : AGES[0] ?? null;
    const out: number[] = [];
    [
      ...(retAge === null ? [] : [retAge, retAge + 10, retAge + 20]),
      ...(lastAge === null ? [] : [lastAge]),
    ].forEach((a) => {
      if (AGES.includes(a) && !out.includes(a)) out.push(a);
    });
    return out.length ? out : AGES.length ? [AGES[AGES.length - 1]] : [];
  }, [AGES, draft, per, lastAge]);

  useEffect(() => {
    if (age === null && checks.length) setAge(checks[checks.length - 1]);
  }, [checks, age]);

  /* Light the tab the reader is actually in. The last heading that has passed
     under the two sticky bars wins, which is what "where am I" means when a
     section is taller than the viewport. */
  useEffect(() => {
    if (!cmp || !dec) return;
    const els = TABS.map((t) => document.getElementById(t.id)).filter(Boolean) as HTMLElement[];
    if (!els.length) return;
    const onScroll = () => {
      let id = els[0].id;
      for (const el of els) if (el.getBoundingClientRect().top <= 140) id = el.id;
      setTab(id);
    };
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, [cmp, dec]);

  /* Reveal on scroll, as the reference dashboard does: a panel's lines draw,
     its bands fade up and its bars grow out of nothing at the moment it is
     scrolled to, rather than the whole page arriving already finished.

     `will-draw` is what arms the CSS, and it is put on a panel here, by the
     same code that starts watching it. So the rules that hold a panel back
     exist only where a reveal is genuinely pending: no JavaScript, no
     IntersectionObserver, or a panel that turns up after this has run, and
     the class is absent and the panel is simply drawn. */
  useEffect(() => {
    if (!cmp || !dec || !("IntersectionObserver" in window)) return;
    const panels = Array.from(document.querySelectorAll<HTMLElement>(".dash .panel"));
    if (!panels.length) return;

    const io = new IntersectionObserver(
      (entries) => entries.forEach((e) => {
        if (!e.isIntersecting) return;
        io.unobserve(e.target);
        e.target.classList.add("drawn");
      }),
      { threshold: 0.18 },
    );
    panels.forEach((p) => { p.classList.add("will-draw"); io.observe(p); });
    return () => {
      io.disconnect();
      panels.forEach((p) => p.classList.remove("will-draw", "drawn"));
    };
  }, [cmp, dec]);

  if (!runId) {
    return (
      <Frame>
        <p className="panel-no">No run</p>
        <h1 className="display panel-title">No run selected</h1>
        <p className="panel-sub">An analysis belongs to a run. Start one from the proposal step.</p>
        <p style={{ marginTop: 22 }}>
          <Link className="btn-proposal" href="/proposals/">← Back to proposals</Link>
        </p>
      </Frame>
    );
  }
  /* Five different sentences, where there used to be one. A run that finished
     without writing a comparison, a run id that does not exist, and a server
     that could not be reached are three distinct things to tell an adviser,
     and the page used to print the same raw exception for all of them --
     after waiting twenty seconds for a pipeline that had already stopped. */
  if (stage.k !== "ready" && stage.k !== "loading") {
    const head = {
      "pending": "Still running",
      "unknown-run": "No such run",
      "no-comparison": "That run produced no comparison",
      "invalid": "That run's comparison could not be read",
      "failed": "Could not reach the run",
    }[stage.k];
    const body = {
      "pending": stage.k === "pending" && stage.stage
        ? `The engines are still working, currently ${stage.stage}. This page will fill itself in when they finish.`
        : "The three engines are still working. This page will fill itself in when they finish.",
      "unknown-run": "The server has no run with this id. It may have been cleared, or the link may be mistyped.",
      "no-comparison": "The run finished, but comparison.json was never written. There is nothing to compare, and nothing here is being guessed at.",
      "invalid": "comparison.json came back, but not in the shape this page reads. It has not been rendered rather than rendered wrongly.",
      "failed": "The request did not complete. Check that the API is running, then reload.",
    }[stage.k];
    return (
      <Frame>
        <p className="panel-no">Run {runId}</p>
        <h1 className="display panel-title">{head}</h1>
        <p className="panel-sub">{body}</p>
        {"detail" in stage && stage.detail && (
          <p className="panel-sub" style={{ fontFamily: "monospace", fontSize: 12 }}>{stage.detail}</p>
        )}
        {arts && stage.k !== "pending" && (
          <p className="panel-sub" style={{ marginTop: 14 }}>
            What the server did answer:{" "}
            {ARTIFACT_ORDER.map((k) => `${arts[k].name} ${arts[k].state}`).join(" · ")}
          </p>
        )}
      </Frame>
    );
  }
  if (!cmp || !dec || !model || !model.cur) {
    return <Frame><p className="panel-sub">Reading the run&rsquo;s artifacts…</p></Frame>;
  }

  const { d, winner, winLabel, isSwitch, cur, props, allProps, advAll, focus, shown } = model;

  /* The set-aware colour and name, bound once to the set the page draws.
     Everything below calls these, so a second advisor proposal gets its own
     hue and its own label without thirty call sites having to know that. */
  const cls = (s: ScoreRow): Slot => slotOf(shown, s);
  const nm = (s: ScoreRow) => colName(shown, s);

  /** Is this row the one the decider picked? By identity, not by wording. */
  const isWinner = (s: ScoreRow) => !!winner && s.id === winner.id;
  const value = num(dec.final_portfolio?.total_value);
  /* Age is taken at the run's own valuation date, not today's date. A run is
     immutable: the same ?run= id must read the same tomorrow, and an age
     computed from the wall clock silently rolls over on a birthday, making a
     stored document disagree with itself. The client's own file wins; the
     local intake draft is the fallback for runs served without one. */
  const years = ageAt(per?.household?.primary?.date_of_birth, per?.valuation_date)
    ?? (draft ? ageFrom(draft.date_of_birth) : null);
  const retAge = per?.household?.primary?.retirement_age
    ?? (draft?.retirement_age ? Number(draft.retirement_age) : null);
  /* The loss the client said they would sit through. This read only the
     local intake draft, which lives in this browser -- so opening an
     immutable run anywhere else left it null, printing "?" in the hero and
     silently switching off every risk pill below it (they are gated on
     `lim !== null`). The run carries the figure; the draft is the fallback. */
  const limRaw = num(per?.risk?.max_tolerable_loss)
    ?? (draft?.max_tolerable_loss ? Number(draft.max_tolerable_loss) : null);
  const lim = limRaw === null ? null : limRaw > 1 ? limRaw / 100 : limRaw;

  /** Is the before-tax view supported by this run? The gross fan is null on
   *  every row of every run checked, and switching to it used to empty the
   *  whole section with no word about why. The toggle is disabled instead,
   *  and the basis stays on the one the run can actually draw. */
  const hasGross = shown.some((s) => !!R(s).wealth_fan?.ages?.length);
  const taxBasis: "after" | "before" = hasGross ? basis : "after";
  const fanOf = (s: ScoreRow) => (taxBasis === "after" ? R(s).wealth_fan_after_tax : R(s).wealth_fan);
  const idx = (a: number) => AGES.indexOf(a);
  /* The chance the money lasts, at an age.
   *
   * The decider states this at a handful of checkpoints -- 70, 75, 80 ... --
   * while the ages on screen come from the wealth fan, which has one entry a
   * year. An exact lookup therefore returned nothing for most of the slider,
   * and the gauges went blank between checkpoints. The nearest stated age is
   * the honest answer: it is a figure the engine computed, not an
   * interpolation between two of them. */
  const sba = (s: ScoreRow, a: number) => {
    const m = R(s).success_by_age ?? {};
    const exact = m[String(a)];
    if (exact !== undefined) return exact;
    let best: number | null = null;
    let bestD = Infinity;
    for (const k of Object.keys(m)) {
      const d = Math.abs(Number(k) - a);
      if (d < bestD) { bestD = d; best = m[k]; }
    }
    return best;
  };
  const gate = (s: ScoreRow, k: string) => F(s).suitability?.[k] ?? null;
  const fits = (s: ScoreRow) =>
    Object.values(F(s).suitability ?? {}).every((g) => g.pass !== false);

  /* The deepest fall this portfolio took, as a positive fraction.
   *
   * The hero's risk pills read `figures.suitability.G1_loss_tolerance`, which
   * is null on every run checked -- so the whole row rendered empty and
   * `fits()` passed vacuously. The back-test states the same quantity as
   * `max_drawdown`, signed negative, and that is what the investor proposal
   * compares against the client's limit. The gate is still preferred where a
   * run carries one; this is the fallback, and it is labelled as the
   * back-test figure rather than as a suitability verdict. */
  const worstFall = (s: ScoreRow): { v: number | null; stated: boolean } => {
    const g = gate(s, "G1_loss_tolerance");
    const fromGate = g ? num(g.value as number) : null;
    if (fromGate !== null) return { v: Math.abs(fromGate), stated: true };
    const dd = num(B(s).max_drawdown);
    return { v: dd === null ? null : Math.abs(dd), stated: false };
  };
  const critRow = (s: ScoreRow, c: string) => (s.criteria ?? []).find((r) => r.crit === c) ?? null;
  const rowsOf = (s: ScoreRow, st: string) => (s.criteria ?? []).filter((r) => r.status === st);
  const listOf = (rs: Criterion[]) => sentenceList(rs.map((r) => critName(r.crit, lastAge).toLowerCase()));

  const drvOf = props.find((s) => s.id === drvId) ?? focus;

  /* ----- hero sentences ----- */
  const verdictTitle = isSwitch && winLabel
    ? <>Switch to<br />{nm(props.find(isWinner) ?? props[0])}</>
    : d.verdict === "keep"
      ? <>Keep the<br />current</>
      : <>No suitable<br />option</>;

  const win0 = props.find(isWinner);
  const headline = isSwitch && win0
    ? `Move to the ${nm(win0).toLowerCase()} portfolio: it is better on ${listOf(rowsOf(win0, "better")) || "at least one measure"}, and worse on nothing.`
    : d.verdict === "keep"
      ? `Stay with the current portfolio: neither proposal is better on everything.${
          (prov.seeds_run ?? 0) > 1 && !prov.seeds_agree ? " A switch won some checks but not all." : ""
        }`
      : "No option fits the client’s answers on risk. Talk this through with the client.";

  /* "Does not pay back by 105" is a finding. The engine states no
     `break_even_age` and no `wealth_difference_by_age` on any run checked, so
     the page was reporting an absent figure as a result -- the one thing the
     rest of it is careful never to do. A verdict about paying back is only
     available when the run carried something to read it from. */
  /* A fan with ages but a null `middle` is a real shape: r_sample_contract
     carries 66 ages and no series against them. It is not a difference curve,
     so it does not count as one. */
  const diffFan = (s: ScoreRow) => {
    const w = s.wealth_difference_by_age;
    return w?.ages?.length && Array.isArray(w.middle) && w.middle.length ? w : null;
  };
  const beKnown = (s: ScoreRow) =>
    num(s.break_even_age) !== null || !!diffFan(s);

  /* The median crossing the adapter derives when the engine states no
     break-even. Shown only when there is no stated figure to show instead,
     and always worded as a crossing of medians rather than as a break-even,
     because they are not the same statistic. */
  const cross = (s: ScoreRow) =>
    num(s.break_even_age) !== null || same(s) || s.median_crossover_from_start
      ? null
      : num(s.median_crossover_age);

  const oneLine = (s: ScoreRow) => {
    if (same(s)) return "the same as the current portfolio: nothing needs to change.";
    const be = num(s.break_even_age);
    const w = num(s.wealth_vs_current_median);
    const cost = money(F(s).day0?.amount) ?? "an unknown amount";
    const xo = cross(s);
    const pay = be !== null
      ? `pays back at age ${Math.round(be)}`
      : beKnown(s)
        ? `does not pay back by ${lastAge}`
        : xo !== null
          ? `median catches staying put at age ${Math.round(xo)}`
          : s.median_crossover_from_start
            ? "never falls behind staying put"
            : "when it pays back was not computed";
    /* The paired difference is ~0 on most rows of most runs, and "ends $0
       behind" reads as a rounding failure rather than as the finding it is:
       the engine compared them and found no difference worth stating. */
    const end = w === null ? ""
      : Math.abs(w) < 0.5 ? `, and ends level with staying by age ${lastAge}`
        : `, ${w >= 0 ? `adds ${money(w)}` : `ends ${money(-w)} behind`} by age ${lastAge}`;
    return `${cost} to switch, ${pay}${end}.`;
  };

  const whyNot = (s: ScoreRow) => {
    if (!fits(s)) {
      const g2 = gate(s, "G2_risk_direction");
      const g1 = gate(s, "G1_loss_tolerance");
      return g2 && g2.pass === false
        ? "it takes more risk than today, and the client asked for less"
        : g1 && g1.pass === false
          ? "its falls in the past were deeper than the client can accept"
          : "it fails a suitability check";
    }
    const worse = rowsOf(s, "worse");
    if (worse.length) return `it is worse on ${listOf(worse)}`;
    if (s.outcome === "immaterial") return "its gain is too small to be worth the switch";
    return "it is not better on any measure";
  };

  /* ----- derived series ----- */
  const MONTHS = B(cur).charts?.months ?? [];
  const n = MONTHS.length;
  const winMonths = WINDOWS.find((x) => x[0] === win)?.[1] ?? 60;
  const s0 = winMonths && winMonths < n ? n - 1 - winMonths : 0;
  const xs = Array.from({ length: Math.max(0, n - s0) }, (_, i) => s0 + i);

  const btTicks = (() => {
    let t = xs
      .filter((i, k) => k === 0 || i === n - 1 || (MONTHS[i] ?? "").slice(5) === "01")
      .map((i) => ({ x: i, t: mlabel(MONTHS[i]) }));
    t = t.filter((q, k) => k === 0 || q.x - t[0].x >= 6);
    while (t.length > 7) t = t.filter((q, k) => k === 0 || k === t.length - 1 || k % 2 === 0);
    return t;
  })();

  const onSeries = shown.filter(isOn);

  /* Returns come from the after-tax series, risk from the net-of-fees one --
     the pairing the proposal contract documents and the investor document
     already uses. Both read `lib/series.ts`, so the two pages cannot drift. */
  const after = (s: ScoreRow) => B(s).charts?.growth_of_1?.after_tax;
  const netFees = (s: ScoreRow) => B(s).charts?.growth_of_1?.net_fees;
  /** Swings a year. The engine states none on any run checked, so this is
   *  derived from the monthly series and labelled as such. */
  const vol = (s: ScoreRow, months?: number) =>
    (months === undefined ? num(B(s).volatility) : null) ?? volatility(netFees(s), months);
  const volStated = shown.some((s) => num(B(s).volatility) !== null);

  return (
    <div className="dash" data-theme={theme}>
      {/* ============ TOP BAR ============ */}
      <header className="topbar">
        <Brand />
        {/* The client's own details are no longer up here.
            The bar used to carry their age, portfolio value, filing status,
            state, retirement age, the income they need and the fall they can
            stand -- a standing summary of one person's finances, pinned to
            the top of a screen that is shown in meetings and shared over a
            projector. None of it is needed to read the analysis: every figure
            below states the client facts it depends on where it uses them,
            and the full persona is one click away under "Edit inputs".
            What stays is what identifies the RUN rather than the client. */}
        <div className="chips">
          {prov.backtest_window?.start && (
            <span className="chip chip-opt2">
              Tested {mlabel(prov.backtest_window.start)} – {mlabel(prov.backtest_window.end)}
            </span>
          )}
          {/* The sample is a real finished run, read from committed artifacts
              rather than the server. Say so here, where the run id goes:
              nobody should take a demo for their own client's answer. */}
          <span className="chip chip-warn">
            <i />{isSample ? "Sample run · synthetic client" : `Run ${runId}`}
          </span>
        </div>
        <div className="top-actions">
          <div className="theme-toggle" role="group" aria-label="Theme">
            <button
              type="button" title="Light" aria-label="Light theme"
              className={theme === "light" ? "is-on" : undefined}
              onClick={() => setTheme("light")}
            >
              <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" strokeWidth={2.2} strokeLinecap="round">
                <circle cx="12" cy="12" r="4" />
                <path d="M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
              </svg>
            </button>
            <button
              type="button" title="Dark" aria-label="Dark theme"
              className={theme === "dark" ? "is-on" : undefined}
              onClick={() => setTheme("dark")}
            >
              <svg viewBox="0 0 24 24" width="13" height="13" fill="currentColor">
                <path d="M20.5 14.5A8.5 8.5 0 0 1 9.5 3.5a8.5 8.5 0 1 0 11 11z" />
              </svg>
            </button>
          </div>
          <Link className="btn-edit" href="/client/">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 20h4L19 9l-4-4L4 16zM14 6l4 4" /></svg>
            Edit inputs
          </Link>
          {/* Which proposal the client-ready document is about.
              The report is deliberately uniform -- three columns on every
              sheet -- so a run carrying two proposals produces two documents,
              not one wider one. This is where the advisor chooses between
              them. Shown only when there is a choice to make; the default is
              the same row the charts above draw. */}
          {advAll.length > 1 && (
            <label className="pi-pick">
              <span>Proposal</span>
              <select
                value={piId ?? ""}
                onChange={(e) => setPiId(e.target.value || null)}
                aria-label="Which proposal the client document reports"
              >
                {advAll.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.label}{s === winner ? " (recommended)" : ""}
                  </option>
                ))}
              </select>
            </label>
          )}
          <Link
            className="btn-proposal"
            href={`/client-proposal/?run=${runId}${piId ? `&pi=${encodeURIComponent(piId)}` : ""}`}
          >
            <svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" strokeWidth={2.4} strokeLinecap="round" strokeLinejoin="round">
              <path d="M12 4v11M7 11l5 5 5-5M5 20h14" />
            </svg>
            Client proposal
          </Link>
        </div>
      </header>

      <main className="dash-main">
        {/* ============ RECOMMENDATION ============ */}
        <section className="reco" aria-labelledby="recoTitle">
          <div>
            <div className="reco-tags">
              <span className="tag">Recommendation</span>
              {d.confidence && (
                <span className="tag tag-soft">
                  Confidence · {d.confidence.charAt(0) + d.confidence.slice(1).toLowerCase()}
                </span>
              )}
              {(prov.seeds_run ?? 0) > 1 && (
                <span className="tag tag-soft">
                  {prov.seeds_agree ? `${prov.seeds_run} of ${prov.seeds_run} checks agree` : "Checks disagree"}
                </span>
              )}
            </div>

            <h1 className={`display reco-title${isSwitch ? "" : " sm"}`} id="recoTitle">{verdictTitle}</h1>
            <p className="reco-lede">{headline}</p>

            <ul className="reco-points">
              {props.map((s) => (
                <li key={`p${s.id}`}>
                  <Tick />
                  <span><b>{nm(s)}:</b> {oneLine(s)}</span>
                </li>
              ))}
              {props.filter((s) => !isWinner(s) && !same(s)).map((s) => (
                <li key={`w${s.id}`}>
                  <Tick />
                  <span><b>Why not {nm(s)}:</b> {whyNot(s)}.</span>
                </li>
              ))}
            </ul>

            <div className="reco-risk">
              {/* A bare "?" reads as a broken page. If the run did not state
                  a loss limit, say so in the same words the rest of the
                  dashboard uses. */}
              <span className="risk-lbl">
                {pct(lim) !== null ? <>Loss limit <b>{pct(lim)}</b> a year</> : <>Loss limit {NA}</>}
              </span>
              {shown.map((s) => {
                const { v, stated } = worstFall(s);
                if (v === null) return null;
                const g = gate(s, "G1_loss_tolerance");
                // Without a limit there is nothing to pass or fail, so the
                // pill states the fall and says nothing about fitting.
                const over = lim === null ? null : v > lim;
                const tone = over === null ? "warn" : over ? "bad" : g?.pass === false ? "bad" : "ok";
                return (
                  <span key={`g${s.id}`} className={`risk-pill ${tone}`} title={stated ? undefined : "from the back-test's deepest fall"}>
                    {nm(s)}: worst fall {pct(v)}
                    {over === null ? "" : over ? " · over the limit" : " · fits"}
                  </span>
                );
              })}
            </div>
          </div>

          {/* four tiles */}
          <div className="reco-stats">
            {focus && (
              <article className="stat">
                <p className="stat-k">Wealth at {lastAge} against staying, after tax</p>
                <p className="stat-v"><Count>{money(focus.wealth_vs_current_median, true)}</Count></p>
                <Spark y={focus.wealth_difference_by_age?.middle} />
                <p className="stat-legend">
                  {props.filter((s) => s !== focus).map((s) => (
                    <span key={s.id}>
                      <i className={`d d-${cls(s)}`} />{nm(s)} <b>{money(s.wealth_vs_current_median, true) ?? "—"}</b>
                    </span>
                  ))}
                  <span>
                    <i className="d d-cur" />Stay{" "}
                    {/* The stated field, not the fan's last point. A run can
                        carry the scalar without the fan, and where it carries
                        both they agree. */}
                    <b>
                      {money(
                        R(cur).wealth_at_last_age_after_tax?.middle
                        ?? (R(cur).wealth_fan_after_tax?.middle ?? []).slice(-1)[0],
                      ) ?? "—"}
                    </b>
                  </span>
                </p>
              </article>
            )}

            <article className="stat">
              <p className="stat-k">Chance the money lasts to {lastAge}</p>
              <p className="stat-v"><Count>{pct(R(isSwitch && focus ? focus : cur).success_probability)}</Count></p>
              <p className="stat-legend">
                {shown.filter((s) => s !== (isSwitch && focus ? focus : cur)).map((s) => (
                  <span key={s.id}>
                    <i className={`d d-${cls(s)}`} />{nm(s)} <b>{pct(R(s).success_probability) ?? "—"}</b>
                  </span>
                ))}
              </p>
            </article>

            {focus && (
              <>
                <article className="stat">
                  <p className="stat-k">Cost to switch on day one</p>
                  <p className="stat-v plain"><Count>{money(F(focus).day0?.amount)}</Count></p>
                  <p className="stat-legend">
                    <span>
                      <i className={`d d-${cls(focus)}`} />
                      <b>{pct(F(focus).day0?.share_of_value, 1) ?? "—"}</b> of {money(value) ?? "—"}
                    </span>
                    {props.filter((s) => s !== focus).map((s) => (
                      <span key={s.id}>
                        <i className={`d d-${cls(s)}`} />{nm(s)} <b>{money(F(s).day0?.amount) ?? "—"}</b>
                      </span>
                    ))}
                  </p>
                </article>

                <article className="stat">
                  <p className="stat-k">When {nm(focus).toLowerCase()} pays back</p>
                  <p className="stat-v plain">
                    {num(focus.break_even_age) !== null
                      ? `Age ${Math.round(num(focus.break_even_age)!)}`
                      : beKnown(focus)
                        ? `Not by ${lastAge}`
                        : cross(focus) !== null
                          ? `Age ${Math.round(cross(focus)!)}`
                          : focus.median_crossover_from_start
                            ? "From the start"
                            : NA}
                  </p>
                  <p className="stat-legend">
                    {num(focus.break_even_age) !== null ? (
                      <span>
                        <i className={`d d-${cls(focus)}`} />
                        <b>{yearsWord(num(focus.break_even_years)) ?? "—"}</b> from today
                      </span>
                    ) : cross(focus) !== null ? (
                      /* The chips in this strip are one short phrase each and
                         are set `nowrap`, so the full caveat overflowed the
                         card. It belongs in Method, under the notes, where
                         the rest of the run's method already is. */
                      <span className="wrap">
                        <i className={`d d-${cls(focus)}`} />
                        where its <b>median wealth</b> catches staying put
                      </span>
                    ) : focus.median_crossover_from_start ? (
                      <span>its median never falls below staying put</span>
                    ) : !beKnown(focus) ? (
                      <span>this run did not compute a break-even age</span>
                    ) : isSwitch ? (
                      <span>Chosen for lower risk, not more money</span>
                    ) : null}
                    {props.filter((s) => s !== focus).map((s) => {
                      const b = num(s.break_even_age);
                      return (
                        <span key={s.id}>
                          <i className={`d d-${cls(s)}`} />{nm(s)}{" "}
                          <b>
                            {same(s) ? "no cost to recover"
                              : b !== null ? `age ${Math.round(b)}`
                                : beKnown(s) ? `not by ${lastAge}`
                                  : cross(s) !== null ? `median at age ${Math.round(cross(s)!)}`
                                    : s.median_crossover_from_start ? "never behind"
                                      : "not computed"}
                          </b>
                        </span>
                      );
                    })}
                  </p>
                </article>
              </>
            )}
          </div>
        </section>

        {/* ============ TAB BAR ============ */}
        <nav className="tabbar" aria-label="Analysis sections">
          <div className="tabs">
            {TABS.map((t) => (
              <a
                key={t.id}
                className={`tab${tab === t.id ? " is-active" : ""}`}
                href={`#${t.id}`}
                onClick={() => setTab(t.id)}
              >
                <b>{t.n}</b>{t.label}
              </a>
            ))}
          </div>
          <div className="legend-toggles" role="group" aria-label="Show or hide portfolios">
            {shown.map((s) => (
              <button
                key={s.id}
                type="button"
                className={`lg${isOn(s) ? " is-on" : ""}`}
                aria-pressed={isOn(s)}
                onClick={() =>
                  setOff((o) => {
                    const next = { ...o };
                    if (next[s.id]) delete next[s.id];
                    else next[s.id] = true;
                    return next;
                  })
                }
              >
                <i className={`d d-${cls(s)}`} />{nm(s)}
                {isWinner(s) && (
                  <span className="rec-badge">{isSwitch ? "Recommended" : "Kept"}</span>
                )}
              </button>
            ))}
          </div>
        </nav>

        {/* ============ 01 WEALTH BY AGE ============ */}
        <section className="panel panel-standalone" aria-labelledby="h-wealth">
          <div className="panel-head">
            <div>
              <span className="panel-no" id="s1">01 · How much will they have?</span>
              <h2 className="display panel-title" id="h-wealth">Wealth by age</h2>
              <p className="panel-sub">
                Each line is the middle result of many simulated futures, in today&rsquo;s dollars
                {taxBasis === "after" ? ", after the tax still owed on IRA and 401(k) money" : ""}. The shaded
                band runs from a bad case (1 future in 10 ends lower) to a good case (1 in 10 ends higher).
                {!hasGross && " This run states no before-tax figures, so only the after-tax view is available."}
              </p>
            </div>
            <div className="seg" role="group" aria-label="Tax basis">
              <button type="button" className={taxBasis === "after" ? "is-on" : ""} aria-pressed={taxBasis === "after"} onClick={() => setBasis("after")}>After tax</button>
              {/* Disabled rather than empty: pressing it used to clear the
                  chart, the checkpoint panel and the table at once, with
                  nothing on screen to say the run has no gross fan. */}
              <button
                type="button"
                className={taxBasis === "before" ? "is-on" : ""}
                aria-pressed={taxBasis === "before"}
                disabled={!hasGross}
                title={hasGross ? undefined : "this run states no before-tax wealth"}
                onClick={() => setBasis("before")}
              >
                Before tax
              </button>
            </div>
          </div>

          <div className="wealth-grid">
            <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 12, minWidth: 0 }}>
              <div className="seg" role="group" aria-label="Checkpoint age">
                {checks.map((a) => (
                  <button key={a} type="button" className={a === age ? "is-on" : ""} aria-pressed={a === age} onClick={() => setAge(a)}>
                    Age {a}
                  </button>
                ))}
              </div>
              <div className="chart" style={{ width: "100%" }}>
                <Chart
                  x={AGES}
                  series={onSeries.filter((s) => Array.isArray(fanOf(s)?.middle)).map((s): Series => {
                    const f = fanOf(s)!;
                    /* Three overlapping bands turn to mud. Only the baseline
                       and the proposal under discussion get one; the rest are
                       a line, and the table underneath carries their range. */
                    const band = s === cur || s === focus;
                    return {
                      c: cls(s),
                      n: nm(s),
                      y: f.middle,
                      lo: band && Array.isArray(f.lowest_tenth) ? f.lowest_tenth : null,
                      hi: band && Array.isArray(f.highest_tenth) ? f.highest_tenth : null,
                      bandOp: s.kind === "current" ? 0.08 : 0.14,
                    };
                  })}
                  fmt={kfmt}
                  ticks={AGES.filter((a) => a % 10 === 0 || a === AGES[0] || a === AGES[AGES.length - 1]).map((a) => ({ x: a, t: a, b: checks.includes(a) }))}
                  pin={age}
                  cps={checks}
                  /* Clicking the chart picks a checkpoint, the same as the
                     buttons above it: the reader is already pointing at the
                     age they mean. */
                  onPick={(v) => setAge(checks.reduce((b, c) => (Math.abs(c - v) < Math.abs(b - v) ? c : b), checks[0]))}
                  tipX={(v) => `Age ${v}`}
                  ymin={0}
                  /* The good case can be 20x the middle. Scaling to it would
                     flatten every line, so the ceiling follows the middle and
                     the band clips. */
                  ymax={Math.max(1, ...onSeries.flatMap((s) => (fanOf(s)?.middle ?? []).filter((v): v is number => v !== null))) * 1.8}
                  label="Wealth by age, with the range from a bad case to a good case for each portfolio"
                />
              </div>
            </div>

            <aside className="sub-panel" aria-live="polite">
              <span className="lbl">Checkpoint</span>
              <div className="display cp-age">Age {age}</div>
              {shown.map((s) => {
                const f = fanOf(s);
                if (!f || !Array.isArray(f.middle) || age === null) return null;
                const i = idx(age);
                const diff = s.kind === "current" ? null : diffFan(s);
                const di = diff ? diff.ages.indexOf(age) : -1;
                return (
                  <div className="cp-row" key={`cp${s.id}`}>
                    <div className="cp-top">
                      <span className="cp-name"><i className={`d d-${cls(s)}`} />{nm(s)}</span>
                      <span className="cp-val"><V>{money(f.middle[i])}</V></span>
                    </div>
                    <div className="cp-rng">
                      Bad case {money(f.lowest_tenth?.[i]) ?? "—"} · Good case {money(f.highest_tenth?.[i]) ?? "—"}
                    </div>
                    <div>
                      {s.kind === "current" ? (
                        <span className="pill pill-n">Baseline</span>
                      ) : same(s) ? (
                        <span className="pill pill-n">Same as today</span>
                      ) : di >= 0 && taxBasis === "after" ? (
                        <span className={`pill ${diff!.middle[di] >= 0 ? "pill-g" : "pill-b"}`}>
                          {money(diff!.middle[di], true)} vs staying
                        </span>
                      ) : null}
                    </div>
                  </div>
                );
              })}
            </aside>

            <div style={{ gridColumn: "1 / -1" }}>
              <div className="tw">
                <table className="tbl">
                  <thead>
                    <tr>
                      <th>Middle result (bad case – good case)</th>
                      {checks.map((a) => <th key={a} className="n">Age {a}</th>)}
                    </tr>
                  </thead>
                  <tbody>
                    {shown.map((s) => {
                      const f = fanOf(s);
                      if (!f || !Array.isArray(f.middle)) return null;
                      return (
                        <tr key={`t${s.id}`}>
                          <td><i className={`d d-${cls(s)}`} /> {nm(s)}</td>
                          {checks.map((a) => {
                            const j = idx(a);
                            return (
                              <td key={a} className={`n${a === age ? " best" : ""}`}>
                                <b>{money(f.middle[j]) ?? "—"}</b>
                                <br />
                                <span className="cp-rng">
                                  {money(f.lowest_tenth?.[j]) ?? "—"} – {money(f.highest_tenth?.[j]) ?? "—"}
                                </span>
                              </td>
                            );
                          })}
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          </div>

          <div className="src">
            Built from simulated markets to age {lastAge}, with tax worked out every year. A model, not a forecast.
          </div>
        </section>

        {/* ============ 02 MONEY LASTS ============ */}
        <MoneyLasts
          {...{ shown, onSeries, cur, focus, isSwitch, age, checks, setAge, cls, nm, sba, R, money, pct }}
        />

        {/* ============ 03 HOLDINGS AND COSTS ============ */}
        <section className="panel panel-standalone" aria-label="Holdings and costs">
          <span className="panel-no" id="s3">03 · What does the switch cost?</span>
          <h2 className="display panel-title">Holdings and costs</h2>
          <p className="panel-sub">What each portfolio holds, and the bill for switching on day one.</p>

          <div className="g r12">
            <div className="sub-panel">
              <h3 className="mini-h">What each portfolio holds</h3>
              <p className="panel-sub" style={{ marginTop: -6 }}>
                Each bar is the {money(value) ?? "portfolio"}, split by type of investment.
              </p>
              <div className="legend">
                {GROUPS.filter((G) => shown.some((s) => (grouped(B(s).allocation_start)[G.name] ?? 0) > 0.004)).map((G) => (
                  <span key={G.name}><i style={{ background: G.bg }} />{G.name}</span>
                ))}
              </div>
              <div className="mix-grid">
                {shown.map((s) => {
                  const g = grouped(B(s).allocation_start);
                  const used = GROUPS.filter((G) => (g[G.name] ?? 0) > 0.004);
                  return (
                    <Fragment key={`mix${s.id}`}>
                      <span className="mix-name"><i className={`d d-${cls(s)}`} />{nm(s)}</span>
                      <div className="stk">
                        {used.map((G) => (
                          <div key={G.name} style={{ flex: g[G.name], background: G.bg, color: G.fg }}>
                            {g[G.name] >= 0.06 ? `${Math.round(g[G.name] * 100)}%` : ""}
                          </div>
                        ))}
                      </div>
                    </Fragment>
                  );
                })}
              </div>

              {/* The individual holdings, fetched only when asked for.
                  portfolios.json is ~97 KB of every candidate's holdings and
                  is the ONLY source for a row the client did not pick --
                  plan.json carries them for the chosen candidate alone. The
                  file was named in a comment as "fetched on demand" and
                  nothing fetched it. */}
              <div style={{ marginTop: 14 }}>
                {shown.map((s) => (
                  <Holdings
                    key={`h${s.id}`}
                    name={nm(s)}
                    slot={cls(s)}
                    candidate={report?.rows.find((r) => r.id === s.id)?.candidate ?? null}
                    pf={pf}
                    onOpen={loadPortfolios}
                  />
                ))}
              </div>
            </div>

            <div className="sub-panel">
              <h3 className="mini-h">What you pay on day one</h3>
              <p className="panel-sub" style={{ marginTop: -6 }}>
                What switching costs, once, on the day of the switch. Open a row to see what it is made of.
              </p>
              {props.map((s) => {
                const d0 = F(s).day0 ?? {};
                const by = d0.by_category ?? {};
                return (
                  <details className="dd" key={`d0${s.id}`}>
                    <summary>
                      <span className="dd-name">
                        <i className={`d d-${cls(s)}`} />One-time cost for the {nm(s).toLowerCase()} portfolio
                      </span>
                      <b style={{ textAlign: "right", fontSize: 14 }}>{money(d0.amount) ?? "—"}</b>
                      <svg className="chev" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2.4} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                        <path d="m6 9 6 6 6-6" />
                      </svg>
                    </summary>
                    <div className="ddbody">
                      {/* An empty `by_category` is not a zero bill. The
                          decider ships it empty on every row, and the plan's
                          ledger fills it in for the chosen candidate only --
                          so this used to print "Nothing is bought or sold ·
                          $0" directly beneath a stated five-figure cost. The
                          two cases are now told apart by the headline. */}
                      {Object.keys(by).length === 0 && (
                        <div className="kv">
                          {(num(d0.amount) ?? 0) === 0
                            ? <><span>Nothing is bought or sold</span><b>{money(0)}</b></>
                            : <><span>This run does not itemise this candidate&rsquo;s cost</span><b>{NA}</b></>}
                        </div>
                      )}
                      {Object.entries(by).map(([k, v]) => (
                        <div className="kv" key={k}>
                          <span>{COST_LABEL[k] ?? k.replace(/_/g, " ")}</span>
                          <b>{money(v) ?? "—"}</b>
                        </div>
                      ))}
                      {/* Only when the itemisation carries no tax line of its
                          own. The ledger already breaks the tax out by kind,
                          and printing the engine's total underneath those
                          lines reads as a further charge rather than as their
                          sum. An absent tax line is still not evidence that
                          the switch is tax-free, which is why this is shown
                          at all. */}
                      {num(F(s).tax?.day0_tax) !== null
                        && !Object.keys(by).some((k) => k.startsWith("tax")) && (
                        <div className="kv">
                          <span>Tax on the switch</span>
                          <b>{money(F(s).tax?.day0_tax)}</b>
                        </div>
                      )}
                      {num(F(s).value_given_up) ? (
                        <div className="kv"><span>Income guarantee given up</span><b>{money(F(s).value_given_up as number)}</b></div>
                      ) : null}
                      <div className="kv">
                        <span className={`pill ${s === focus ? "pill-g" : "pill-n"}`}>
                          {pct(d0.share_of_value, 1) ?? "—"} of {money(value) ?? "—"}
                        </span>
                      </div>
                    </div>
                  </details>
                );
              })}
              <Day0Note {...{ props, F, nm }} />
            </div>
          </div>
        </section>

        {/* ============ LIFETIME TAX ============ */}
        <LifetimeTax {...{ shown, props, lastAge, cls, nm, R, F }} />

        {/* ============ 04 BACK-TEST + 05 DRIVERS ============ */}
        <div className="row row-b" style={{ marginTop: 16 }}>
          <section className="panel" aria-labelledby="h-bt">
            <div className="panel-head">
              <div>
                <span className="panel-no" id="s4">04 · Would it have worked?</span>
                <h2 className="display panel-title" id="h-bt">Back-test</h2>
                <p className="panel-sub">
                  What $1 would have become in each portfolio over the period you pick, after fees, tax and
                  the day-one cost of switching.
                </p>
              </div>
              <div className="seg" role="group" aria-label="Back-test window">
                {WINDOWS.filter((x) => !x[1] || x[1] < n).map(([k]) => (
                  <button key={k} type="button" className={k === win ? "is-on" : ""} aria-pressed={k === win} onClick={() => setWin(k)}>{k}</button>
                ))}
              </div>
            </div>

            <div className="chart" style={{ marginTop: 14 }}>
              <Chart
                x={xs}
                series={[
                  ...onSeries.map((s): Series => {
                    const a = B(s).charts?.growth_of_1?.after_tax ?? [];
                    const base = a[s0] || 1;
                    return { c: cls(s), n: nm(s), y: xs.map((i) => (a[i] === undefined ? null : a[i] / base)) };
                  }),
                  /* The engine ships two benchmarks inside the same
                     growth_of_1 block and we were drawing neither. They are
                     reference lines, not options, so they are drawn thin and
                     named as benchmarks -- "did it beat the market" is the
                     first thing anyone asks of a back-test. */
                  ...BENCHMARKS.flatMap(({ key, name }): Series[] => {
                    const a = B(shown[0]).charts?.growth_of_1?.[key] ?? [];
                    if (!a.length) return [];
                    const base = a[s0] || 1;
                    return [{
                      c: "bench" as Slot,
                      n: name,
                      dash: true,
                      y: xs.map((i) => (a[i] === undefined ? null : a[i] / base)),
                    }];
                  }),
                ]}
                fmt={(v) => `$${v.toFixed(2)}`}
                ticks={btTicks}
                tipX={(i) => mlabel(MONTHS[i])}
                w={810}
                label="Growth of one dollar after fees and tax"
              />
            </div>

            <h3 className="mini-h" style={{ marginTop: 16 }}>Drawdown: how far it fell below its previous high</h3>
            <p className="panel-sub" style={{ marginTop: 0 }}>Closer to 0% is better.</p>
            <div className="chart">
              <Chart
                x={xs}
                series={onSeries.map((s): Series => {
                  const u = B(s).charts?.underwater ?? [];
                  return { c: cls(s), n: nm(s), y: xs.map((i) => (u[i] === undefined ? null : u[i])) };
                })}
                fmt={(v) => `${Math.round(v * 100)}%`}
                ticks={btTicks}
                tipX={(i) => mlabel(MONTHS[i])}
                w={810}
                h={190}
                ymax={0}
                label="Drawdown below the previous high"
              />
            </div>

            <div className="g c3" style={{ marginTop: 6 }}>
              {shown.map((s) => {
                const months = n - 1 - s0;
                const r = windowReturn(after(s), months);
                const yr = annualise(r, months);
                const v = vol(s, winMonths && winMonths < n ? months : undefined);
                /* These are fractions (0.12), so the usual `, 1` floor would
                   make every track 12% wide. Guard against 0 instead. */
                const mxv = Math.max(...shown.map((q) => vol(q, winMonths && winMonths < n ? months : undefined) ?? 0)) || 1;
                const mxd = Math.max(...shown.map((q) => Math.abs(num(B(q).max_drawdown) ?? 0))) || 1;
                return (
                  <div className="hc" key={`bt${s.id}`}>
                    <span className="lbl" style={{ display: "flex", gap: 6, alignItems: "center" }}>
                      <i className={`d d-${cls(s)}`} />{nm(s)}
                    </span>
                    <div className="big"><V>{pct(r, 0, true)}</V></div>
                    <div className="row">
                      {/* The engine states growth-a-year after fees over the
                          FULL window. For a shorter window it states nothing,
                          so that one is annualised from the series. */}
                      <span>{pct(s0 === 0 ? num(B(s).cagr_net_fees) ?? yr : yr, 1) ?? "—"} a year</span>
                      {/* No run checked states a volatility, so it is computed
                          from the monthly net-of-fees series -- the same
                          calculation the investor proposal uses, which
                          reproduces the engine's own figure where one exists. */}
                      <span className="line"><span>Swings a year</span><b>{pct(v, 1) ?? "—"}</b></span>
                      <span className="tk"><i style={{ width: `${((v ?? 0) / mxv) * 100}%`, background: `var(--${cls(s)})` }} /></span>
                      <span className="line"><span>Max drawdown</span><b>{pct(B(s).max_drawdown) ?? "—"}</b></span>
                      <span className="tk"><i style={{ width: `${(Math.abs(num(B(s).max_drawdown) ?? 0) / mxd) * 100}%`, background: `var(--${cls(s)})` }} /></span>
                      {/* Stated fields that had no home on the page before:
                          what it started and finished at, and what fees and
                          tax took out along the way. */}
                      {money(B(s).start_value) && money(B(s).end_value_after_tax) ? (
                        <span className="line">
                          <span>Start → end after tax</span>
                          <b>{money(B(s).start_value)} → {money(B(s).end_value_after_tax)}</b>
                        </span>
                      ) : null}
                      {money(B(s).fees_paid) ? (
                        <span className="line"><span>Fees paid</span><b>{money(B(s).fees_paid)}</b></span>
                      ) : null}
                      {pct(B(s).fee_and_cost_drag, 2) ? (
                        <span className="line"><span>Fee and cost drag</span><b>{pct(B(s).fee_and_cost_drag, 2)} a year</b></span>
                      ) : null}
                      {pct(B(s).tax_drag, 2) ? (
                        <span className="line"><span>Tax drag</span><b>{pct(B(s).tax_drag, 2)} a year</b></span>
                      ) : null}
                    </div>
                  </div>
                );
              })}
            </div>

            <div className="src">
              Past results are evidence, not a promise. Each period starts with the day-one cost already taken off.
              {!volStated && " Swings a year is computed from the monthly after-fees series: this run states none."}
            </div>
          </section>

          <section className="panel" aria-labelledby="h-drv">
            <span className="panel-no" id="s5">05 · What drives the gain?</span>
            <h2 className="display panel-title" id="h-drv">How far ahead, and when</h2>
            {drvOf && (
              <p className="panel-sub">
                The {nm(drvOf).toLowerCase()} portfolio against staying put, after tax: the engine&rsquo;s own
                comparison at five, ten and twenty years, and its wealth difference at age {lastAge}.
              </p>
            )}
            {drvOf ? (
              <Drivers {...{ s: drvOf, props, lastAge, nm, drvId, setDrvId }} />
            ) : (
              <p className="panel-sub">{NA}</p>
            )}

            <h3 className="lbl" style={{ margin: "26px 0 10px" }}>What would change the call</h3>
            <Acc items={(() => {
              /* The reference fills this with a written sensitivity analysis.
                 Ours carries the findings the run actually produced: a gate
                 the portfolio failed, a guarantee it gives up, checks that
                 disagreed. A heading that opens onto the detail, rather than
                 a flat list of sentences that all have to be read at once. */
              const w: AccItem[] = [];
              shown.forEach((s) => {
                const g1 = gate(s, "G1_loss_tolerance");
                const g2 = gate(s, "G2_risk_direction");
                const v = num(g1?.value as number);
                if (g1 && v !== null && lim !== null && v > lim) {
                  w.push({
                    title: `${nm(s)} falls further than the client accepts`,
                    tag: "Watch",
                    body: `${nm(s)} fell ${pct(v)} at its worst in the past, more than the ${pct(lim)} the client can accept. A loss that size is the one the client said they would not sit through.`,
                  });
                }
                if (g2 && g2.pass === false) {
                  w.push({
                    title: `${nm(s)} adds risk the client did not ask for`,
                    tag: "Watch",
                    body: `${nm(s)} takes more risk than today, but the client asked for less. The gain it shows is partly payment for that extra risk, not skill.`,
                  });
                }
              });
              props.forEach((s) => {
                const g = num(F(s).value_given_up as number);
                if (g) {
                  w.push({
                    title: `${nm(s)} gives up an income guarantee`,
                    tag: "Watch",
                    body: `Switching out of the guaranteed product gives up an income guarantee worth ${money(g)}. That value is real but does not appear in the wealth figures, which count only what is invested.`,
                  });
                }
              });
              if ((prov.seeds_run ?? 0) > 1 && !prov.seeds_agree) {
                w.push({
                  title: "The checks did not agree with each other",
                  tag: "Watch",
                  body: `The same comparison was run ${prov.seeds_run} times on different random futures and did not reach the same answer every time, so the switch is not recommended yet. A verdict that moves with the random seed is not a verdict.`,
                });
              }
              if (d.confidence === "LOW") {
                w.push({
                  title: "Confidence is low",
                  tag: "Watch",
                  body: "Present this as a discussion with the client, not a firm recommendation. The margin between the options is inside the range the simulation itself can explain.",
                });
              }
              return w.length ? w : [{
                title: "Nothing stands out",
                tag: "Holds" as const,
                body: "No gate was failed, no guarantee is given up, and the checks that were run agreed with each other.",
              }];
            })()} />
          </section>
        </div>

        {/* ============ EACH OPTION AGAINST TODAY ============ */}
        <section className="panel panel-standalone" aria-label="Each option against today">
          <span className="panel-no">Each option against today</span>
          <h2 className="display panel-title sm">How the options compare</h2>
          <p className="panel-sub">
            A proposal replaces the current portfolio only if it is better on at least one measure and worse
            on none, by more than chance alone would explain.
          </p>
          {/* Every proposal entered, not just the one the charts above draw.
              Suppressed when there is nothing extra to explain. */}
          {/* The charts and this table now draw the same set, so the old
              "the charts show one, this shows the rest" caption would be a
              lie. Say what IS true: every proposal entered is scored on the
              same rows, against the same current portfolio. */}
          {advAll.length > 1 && (
            <p className="panel-sub" style={{ marginTop: 6 }}>
              {advAll.length === 2 ? "Both proposals" : `All ${advAll.length} proposals`} are
              scored on the same measures, against the same current portfolio.
            </p>
          )}
          <div className="tw" style={{ marginTop: 12 }}>
            <table className="tbl">
              <thead>
                <tr>
                  <th>What we compared</th>
                  <th className="n"><i className="d d-cur" /> Current</th>
                  {allProps.map((s) => (
                    <th key={s.id} className="n">
                      <i className={colDot(allProps, s)} /> {colName(allProps, s)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {(() => {
                  const crits: string[] = [];
                  allProps.forEach((s) => (s.criteria ?? []).forEach((r) => { if (!crits.includes(r.crit)) crits.push(r.crit); }));
                  return crits.map((c) => {
                    const anyB = allProps.map((s) => critRow(s, c)?.b).find((v) => v !== null && v !== undefined);
                    return (
                      <tr key={c}>
                        <td>{critName(c, lastAge)}</td>
                        <td className="n">{critValue(c, anyB) || "—"}</td>
                        {allProps.map((s) => {
                          const r = critRow(s, c);
                          if (!r) return <td key={s.id} className="n">{NA}</td>;
                          const t = r.status === "better" ? ["Better", "pill-g"]
                            : r.status === "worse" ? ["Worse", "pill-b"]
                            : ["Same", "pill-n"];
                          return (
                            <td key={s.id} className="n" style={{ whiteSpace: "nowrap" }}>
                              {critValue(c, r.a) || "—"}&nbsp;<span className={`pill ${t[1]}`}>{t[0]}</span>
                            </td>
                          );
                        })}
                      </tr>
                    );
                  });
                })()}
                <tr className="tot">
                  <td>Overall</td>
                  <td className="n">{!isSwitch && <span className="pill pill-g">Kept</span>}</td>
                  {allProps.map((s) => {
                    const word: Record<string, string> = {
                      dominates: "Better, worse on nothing",
                      trade_off: "A trade-off",
                      dominated: "Worse",
                      equivalent: "No real difference",
                      immaterial: "Better, but too little",
                    };
                    return (
                      <td key={s.id} className="n">
                        {s.label === winLabel && isSwitch && <span className="pill pill-g">Recommended </span>}
                        {fits(s) ? word[s.outcome] ?? s.outcome : "Does not fit the client"}
                      </td>
                    );
                  })}
                </tr>
              </tbody>
            </table>
          </div>
        </section>

        {/* ============ BREAK-EVEN ============ */}
        <section className="panel panel-standalone" aria-label="Break-even">
          <span className="panel-no">When does it pay back?</span>
          <h2 className="display panel-title sm">Break-even</h2>
          <p className="panel-sub">
            Each line is the wealth gained or lost compared with staying, after tax. Where it crosses $0 and
            stays above it, the switch has paid for itself, day-one cost included.
          </p>
          <div className="g r21" style={{ alignItems: "center" }}>
            <div className="chart">
              {(() => {
                /* `ages` without a `middle` crashed the whole page -- the
                   artifact can state 66 ages and no series against them, and
                   the chart then called .map on null. The presence of the
                   series is what makes the fan usable, not the presence of
                   its x axis. */
                const ps = props.filter((s) => isOn(s) && diffFan(s));
                if (!ps.length) {
                  return (
                    <p className="panel-sub">
                      This run states no wealth difference by age, so there is nothing to plot. {NA}
                    </p>
                  );
                }
                const bx = diffFan(ps[0])!.ages;
                const ser = ps.map((s): Series => {
                  const w = diffFan(s)!;
                  return {
                    c: cls(s),
                    n: nm(s),
                    y: w.middle,
                    lo: s === focus && Array.isArray(w.lowest_tenth) ? w.lowest_tenth : null,
                    hi: s === focus && Array.isArray(w.highest_tenth) ? w.highest_tenth : null,
                  };
                });
                const mm = Math.max(1, ...ser.flatMap((q) => (q.y ?? []).map((v) => Math.abs(v ?? 0))));
                return (
                  <Chart
                    x={bx}
                    series={ser}
                    fmt={kfmt}
                    ticks={bx.filter((a) => a % 10 === 0 || a === bx[bx.length - 1]).map((a) => ({ x: a, t: a }))}
                    tipX={(v) => `Age ${v}`}
                    zero
                    marks={ps.filter((s) => num(s.break_even_age) !== null && !same(s)).map((s) => ({
                      x: Math.round(num(s.break_even_age)!), y: 0, c: cls(s),
                      t: `${nm(s)}: age ${Math.round(num(s.break_even_age)!)}`,
                    }))}
                    w={700}
                    h={260}
                    ymin={-mm * 2.5}
                    ymax={mm * 2.5}
                    label="Wealth gained or lost against staying, by age, after tax"
                  />
                );
              })()}
            </div>
            <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
              {props.map((s) => {
                const be = num(s.break_even_age);
                return (
                  <div className="hc" key={`be${s.id}`} style={{ gap: 6 }}>
                    <span className="lbl" style={{ display: "flex", gap: 6, alignItems: "center" }}>
                      <i className={`d d-${cls(s)}`} />{nm(s)}
                    </span>
                    <div className="big" style={{ fontSize: 40, color: s === focus && be !== null && !same(s) ? "var(--rec)" : undefined }}>
                      {same(s) ? "No change" : be !== null ? `Age ${Math.round(be)}` : `Not by ${lastAge}`}
                    </div>
                    <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                      {same(s) ? (
                        <span className="pill pill-n">same as today: nothing to recover</span>
                      ) : be !== null ? (
                        <span className="pill pill-g">{yearsWord(num(s.break_even_years))} after switching</span>
                      ) : (
                        <span className="pill pill-w">
                          {s.label === winLabel && isSwitch ? "chosen for lower risk, not more money" : "does not pay back"}
                        </span>
                      )}
                      <span className="pill pill-n">Costs {money(F(s).day0?.amount) ?? "—"}</span>
                    </div>
                  </div>
                );
              })}
              {focus && (
                <p className="panel-sub" style={{ margin: 0 }}>
                  Shaded band: where 8 out of 10 futures land for {nm(focus)}.
                </p>
              )}
            </div>
          </div>
        </section>

        {/* ============ RETURN BY PERIOD ============ */}
        <section className="panel panel-standalone" aria-label="Return by period">
          <span className="panel-no">Evidence by period</span>
          <h2 className="display panel-title sm">Return by period</h2>
          <p className="panel-sub">
            Total return over each period, after tax, then the yearly rate, then the swings and the deepest
            fall within that period measured after fees. Green marks the best return in each row.
          </p>
          <div className="tw" style={{ marginTop: 12 }}>
            <table className="tbl">
              <thead>
                <tr>
                  <th>Period</th>
                  {shown.map((s) => <th key={s.id} className="n"><i className={`d d-${cls(s)}`} /> {nm(s)}</th>)}
                </tr>
              </thead>
              <tbody>
                {/* Return from the after-tax series, risk from the net-of-fees
                    one, both through `lib/series.ts` -- the same functions the
                    investor proposal uses, so the two documents cannot report
                    the same period differently. */}
                {WINDOWS.filter((x) => !x[1] || x[1] < n).map(([k, months]) => {
                  const span = months || n - 1;
                  const vals = shown.map((s) => windowReturn(after(s), span));
                  const best = Math.max(...vals.filter((v): v is number => v !== null));
                  return (
                    <tr key={k}>
                      <td><b>{months ? `${months / 12} year${months > 12 ? "s" : ""}` : "10 years*"}</b></td>
                      {shown.map((s, i) => {
                        const v = vals[i];
                        const sd = volatility(netFees(s), span);
                        const dd = maxDrawdown(netFees(s), span);
                        return (
                          <td key={s.id} className={`n${v !== null && v === best ? " best" : ""}`}>
                            {pct(v, 1, true) ?? NA}
                            {v !== null && span > 12 ? ` · ${pct(annualise(v, span), 1)} a year` : ""}
                            <br />
                            <span className="cp-rng">
                              swings {pct(sd, 1) ?? "—"} · worst fall {pct(dd, 1) ?? "—"}
                            </span>
                          </td>
                        );
                      })}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          {n < 121 && n > 0 && (
            <p className="panel-sub" style={{ marginTop: 8, maxWidth: "none" }}>
              * 10 years uses all the price data we hold: {n - 1} months, {mlabel(MONTHS[0])} to {mlabel(MONTHS[n - 1])}.
            </p>
          )}
        </section>

        {/* ============ MARKET SHOCKS AND LIQUIDITY ============ */}
        <section className="panel panel-standalone" aria-label="Market shocks and liquidity">
          <span className="panel-no">Downside and liquidity</span>
          <h2 className="display panel-title sm">Market shocks and liquidity</h2>
          <p className="panel-sub">
            How each option did through three real market falls, after fees, and how much of it is locked up.
            Green marks the smallest fall in each row.
          </p>
          <div className="tw" style={{ marginTop: 12 }}>
            <table className="tbl">
              <thead>
                <tr>
                  <th>Episode</th>
                  {shown.map((s) => <th key={s.id} className="n"><i className={`d d-${cls(s)}`} /> {nm(s)}</th>)}
                  <th className="n">60/40</th>
                </tr>
              </thead>
              <tbody>
                {([["q4_2018", "Late 2018"], ["covid_2020", "Covid, 2020"], ["rates_inflation_2022", "Rates, 2022"]] as [string, string][])
                  .filter(([key]) => shown.some((s) => B(s).stress?.[key]))
                  .map(([key, title]) => {
                    const rows = shown.map((s) => B(s).stress?.[key] ?? null);
                    const vals = rows.map((r) => (r ? num(r.return) : null));
                    const best = Math.max(...vals.filter((v): v is number => v !== null));
                    const bm = rows.find((r) => r)?.benchmark_60_40;
                    return (
                      <tr key={key}>
                        <td style={{ whiteSpace: "nowrap" }}><b>{title}</b></td>
                        {rows.map((r, i) => (
                          <td key={i} className={`n${vals[i] !== null && vals[i] === best ? " best" : ""}`}>
                            {r ? (
                              <>
                                {pct(vals[i], 1, true)}
                                {num(r.months_to_recover) !== null && (
                                  <><br /><span className="cp-rng">back in {Math.round(num(r.months_to_recover)!)} months</span></>
                                )}
                              </>
                            ) : NA}
                          </td>
                        ))}
                        <td className="n">{pct(bm, 1, true) ?? NA}</td>
                      </tr>
                    );
                  })}
                {/* The deepest fall each option took, against the fall the
                    client said they would sit through. Both are stated by the
                    run -- one by the back-test, one by the client's own file
                    -- and the comparison is the one the investor proposal
                    makes on its back-test page. */}
                <tr>
                  <td style={{ whiteSpace: "nowrap" }}><b>Worst fall</b></td>
                  {shown.map((s) => {
                    const { v } = worstFall(s);
                    const over = lim !== null && v !== null && v > lim;
                    return (
                      <td key={s.id} className="n">
                        {v === null ? NA : (
                          <>
                            {pct(v)}
                            {lim !== null && (
                              <><br /><span className="cp-rng">{over ? "over the limit" : "within the limit"}</span></>
                            )}
                          </>
                        )}
                      </td>
                    );
                  })}
                  <td className="n">{lim === null ? NA : <>limit {pct(lim)}</>}</td>
                </tr>
                <tr className="tot">
                  <td style={{ whiteSpace: "nowrap" }}>Locked up</td>
                  {shown.map((s) => {
                    const l = num(B(s).locked_share);
                    const f = B(s).locked_frees_on;
                    return (
                      <td key={s.id} className="n">
                        {l === null ? NA : (
                          <>
                            {pct(l, 0)}
                            {l > 0 && f && <><br /><span className="cp-rng">free from {f}</span></>}
                          </>
                        )}
                      </td>
                    );
                  })}
                  <td className="n" />
                </tr>
              </tbody>
            </table>
          </div>
          <p className="panel-sub" style={{ marginTop: 8, maxWidth: "none" }}>
            Locked up: the share that can only be sold with a surrender or exit penalty. 60/40: a fund mix of
            60% US shares and 40% US bonds, for reference.
          </p>
        </section>

        {/* ============ 06 FINAL PORTFOLIO ============ */}
        <FinalPortfolioCard fp={dec.final_portfolio ?? null} dec={dec} />

        {/* ============ NOTES ============ */}
        <footer className="notes">
          <div>
            <h4>History is evidence, not a guarantee</h4>
            <p>
              The back-test replays {prov.backtest_window?.months ?? "the"} months of real prices
              {prov.backtest_window?.start ? `, ${mprose(prov.backtest_window.start)} to ${mprose(prov.backtest_window.end)}` : ""}.
              One mostly rising decade favors a growth portfolio.
            </p>
          </div>
          <div>
            <h4>Method</h4>
            <p>
              Each portfolio is projected on {prov.paths ?? cmp.settings?.paths ?? "many"} shared market paths
              with the day-one cost taken out up front. A switch is only recommended when a proposal is better
              on at least one measure and worse on none.
              {cmp.settings?.last_age_source ? ` The plan runs to age ${lastAge}: ${plainSource(cmp.settings.last_age_source)}.` : ""}
              {/* Stated once, here, rather than in the tile: the card has room
                  for a phrase, and this is a sentence about method. */}
              {props.some((s) => cross(s) !== null)
                ? " This run stated no break-even age, so where a switch pays back is read off the median" +
                  " wealth curves; the engine’s own measure compares paths pairwise and can differ."
                : ""}
            </p>
          </div>
          <div>
            <h4>Basis</h4>
            <p>
              {[
                per?.valuation_date ? `Valued at ${dprose(per.valuation_date)}` : null,
                per?.tax_year ? `tax year ${num(per.tax_year)}` : null,
                per?.household?.state ? (STATE[per.household.state] ?? per.household.state) : null,
                cmp.rebalancing_rule ? `rebalanced ${cmp.rebalancing_rule}` : null,
              ].filter(Boolean).join(" · ") || "Not stated by this run."}
            </p>
          </div>
          <div>
            <h4>Disclosures</h4>
            <p>
              {/* Read from the record's own provenance, never assumed -- see
                  `declaresSynthetic`. The advisor report carried no such
                  wording on any of the 38 PDFs printed for the pack
                  (APP_PROBLEMS A19). */}
              {declaresSynthetic(per) && (
                <><b>Synthetic data: this client is generated and illustrative, not a real
                person.</b>{" "}</>
              )}
              Figures come from the run&rsquo;s own artifacts and are reproducible from the run id. AI-assisted
              build, disclosed in the README. Not investment advice.
            </p>
          </div>
        </footer>
      </main>
    </div>
  );
}

/* --------------------------------------------------------------------------
   Pieces lifted out of the page body only where they carry their own state or
   enough local arithmetic to be hard to read inline.
-------------------------------------------------------------------------- */

function Tick() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <circle cx="12" cy="12" r="10" />
      <path d="m7.5 12.5 3 3 6-7" />
    </svg>
  );
}

/* One portfolio's individual holdings, read from portfolios.json the first
   time a reader asks for them.

   The join is the candidate id the adapter already resolved for this row --
   scorecard rows are numbered D01..D05 and portfolios.json is keyed C00..C10,
   so a row that could not be matched to a candidate gets no holdings rather
   than a neighbour's. That is the same rule the adapter keeps for figures. */
function Holdings({ name, slot, candidate, pf, onOpen }: {
  name: string;
  slot: Slot;
  candidate: string | null;
  pf: { state: string; data: RawPortfolios | null; detail?: string } | null;
  onOpen: () => void;
}) {
  const entry = candidate && pf?.data ? pf.data[candidate] : undefined;
  const holdings: RawHolding[] = entry?.holdings ?? [];
  const total = holdings.reduce((a, h) => a + (num(h.value as never) ?? 0), 0);

  return (
    <details className="dd" onToggle={(e) => (e.currentTarget as HTMLDetailsElement).open && onOpen()}>
      <summary>
        <span className="dd-name">
          <i className={`d d-${slot}`} />What the {name.toLowerCase()} portfolio holds
        </span>
        <b style={{ textAlign: "right", fontSize: 13 }}>
          {holdings.length ? `${holdings.length} holdings` : ""}
        </b>
        <svg className="chev" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2.4} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="m6 9 6 6 6-6" />
        </svg>
      </summary>
      <div className="ddbody">
        {!candidate ? (
          <div className="kv"><span>This row could not be matched to a candidate, so its holdings are {NA}</span></div>
        ) : !pf ? (
          <div className="kv"><span>Reading portfolios.json…</span></div>
        ) : pf.state !== "ok" ? (
          <div className="kv"><span>portfolios.json {pf.state}{pf.detail ? `, ${pf.detail}` : ""}</span><b>{NA}</b></div>
        ) : !holdings.length ? (
          <div className="kv"><span>This run lists no holdings for {candidate}</span><b>{NA}</b></div>
        ) : (
          holdings.map((h, i) => {
            const v = num(h.value as never);
            return (
              <div className="kv" key={`${h.label ?? h.name ?? i}-${i}`}>
                <span>
                  {h.label ?? h.name ?? h.ticker ?? "—"}
                  {(h.account || h.sleeve) && (
                    <span className="cp-rng"> · {[h.account, h.sleeve].filter(Boolean).join(" · ")}</span>
                  )}
                </span>
                <b>
                  {money(v) ?? NA}
                  {v !== null && total > 0 && (
                    <span className="cp-rng"> · {pct(v / total, 0)}</span>
                  )}
                </b>
              </div>
            );
          })
        )}
      </div>
    </details>
  );
}

/** The lead-over-staying sparkline in the first hero tile. */
function Spark({ y }: { y?: number[] }) {
  if (!y || !y.length) return null;
  const lo = Math.min(...y, 0);
  const hi = Math.max(...y, 0) || 1;
  const pts = y
    .map((v, i) => `${((i / (y.length - 1)) * 120).toFixed(1)},${(32 - ((v - lo) / (hi - lo || 1)) * 28).toFixed(1)}`)
    .join(" ");
  const zero = (32 - ((0 - lo) / (hi - lo || 1)) * 28).toFixed(1);
  return (
    <svg className="spark" viewBox="0 0 120 36" role="img" aria-label="Lead over staying by age">
      <line x1="0" x2="120" y1={zero} y2={zero} stroke="#c8d3cc" strokeWidth={1.2} strokeDasharray="4 3" />
      <polyline points={pts} fill="none" stroke="#a2e494" strokeWidth={2.6} strokeLinecap="round" />
    </svg>
  );
}

/* eslint-disable @typescript-eslint/no-explicit-any */

function Day0Note({ props, F, nm }: any) {
  if (props.length !== 2) return null;
  const a = num(F(props[0]).day0?.amount);
  const b = num(F(props[1]).day0?.amount);
  if (!a || !b) return null;
  const hi = a > b ? props[0] : props[1];
  const lo = a > b ? props[1] : props[0];
  const x = Math.max(a, b) / Math.min(a, b);
  return (
    <p className="panel-sub">
      {x >= 1.2
        ? `The ${nm(hi).toLowerCase()} portfolio costs ${x.toFixed(1)} times more to switch to than the ${nm(lo).toLowerCase()} one.`
        : "Both proposals cost about the same to switch to."}
    </p>
  );
}

function MoneyLasts({ shown, onSeries, cur, focus, isSwitch, age, checks, setAge, cls, nm, sba, R }: any) {
  if (age === null) return null;
  const src = isSwitch && focus ? focus : cur;
  const keys = Object.keys(R(cur).success_by_age ?? {}).map(Number).sort((a: number, b: number) => a - b);
  const cf = (R(src).cashflow_by_age ?? []).find((r: any) => r.age === age);
  const yearly = R(cur).yearly_amount?.middle;

  const parts = INCOME_PARTS.filter(([, k]) => cf && Number(cf[k]) > 0);
  const total = parts.reduce((a, [, k]) => a + Number(cf?.[k] ?? 0), 0) || 1;

  const runouts = shown
    .filter((s: ScoreRow) => R(s).if_it_runs_out_age?.middle !== undefined && R(s).if_it_runs_out_age?.middle !== null)
    .map((s: ScoreRow) => `${Math.round(R(s).if_it_runs_out_age!.middle!)} for ${nm(s)}`);

  return (
    <section className="panel panel-standalone" aria-labelledby="h-lasts">
      <span className="panel-no" id="s2">02 · Will the money last?</span>
      <h2 className="display panel-title" id="h-lasts">Chance the money lasts</h2>
      <p className="panel-sub">
        Out of every 100 simulated futures, how many still pay the full {money(yearly) ?? "spending"} a year
        at age {age}.
      </p>

      {/* The reference's age slider. It is here because the artifact carries
          success_by_age for every single age, not only the checkpoints -- so
          dragging it reads a real figure at every stop rather than sliding
          between four of them. It moves the page's one age, which is why the
          checkpoint panel above follows it. */}
      {keys.length > 1 && (
        <div className="age-slider">
          <label htmlFor="ageRange">At age <b>{age}</b></label>
          <input
            type="range" id="ageRange" aria-label="Age"
            min={keys[0]} max={keys[keys.length - 1]} step={1} value={age}
            onChange={(e) => setAge(Number(e.target.value))}
            style={{ ["--p" as string]: `${((age - keys[0]) / Math.max(1, keys[keys.length - 1] - keys[0])) * 100}%` }}
          />
        </div>
      )}

      <div className="g r12" style={{ alignItems: "center" }}>
        <div className="gauges">
          {shown.map((s: ScoreRow) => {
            const p = sba(s, age);
            if (p === null) return null;
            return (
              <div className="gauge" key={`gg${s.id}`}>
                <svg viewBox="0 0 120 76" role="img" aria-label={`${nm(s)}: ${Math.round(p * 100)}% of futures still paying in full at ${age}`}>
                  <path className="g-track" d="M16 62 A44 44 0 0 1 104 62" />
                  <path className={`g-val ${cls(s)}`} d="M16 62 A44 44 0 0 1 104 62" strokeDasharray={`${(p * 138.2).toFixed(1)} 138.2`} />
                  <text className="g-pct" x="60" y="60">{Math.round(p * 100)}%</text>
                </svg>
                <span className="g-name"><i className={`d d-${cls(s)}`} />{nm(s)}</span>
              </div>
            );
          })}
        </div>
        <div className="chart">
          {keys.length ? (
            <Chart
              x={keys}
              series={onSeries.map((s: ScoreRow): Series => ({ c: cls(s), n: nm(s), y: keys.map((a) => sba(s, a)) }))}
              fmt={(v) => `${Math.round(v * 100)}%`}
              ticks={keys.filter((a) => a % 10 === 0 || a === keys[keys.length - 1]).map((a) => ({ x: a, t: a }))}
              pin={age}
              cps={checks}
              onPick={(v: number) => setAge(checks.reduce((b2: number, c: number) => (Math.abs(c - v) < Math.abs(b2 - v) ? c : b2), checks[0]))}
              tipX={(v) => `Age ${v}`}
              ymin={0}
              ymax={1}
              w={452}
              h={190}
              right={64}
              label="Share of futures still paying the full spending, by age"
            />
          ) : NA}
        </div>
      </div>

      <p style={{ marginTop: 14, fontWeight: 700, fontSize: 13.5, maxWidth: "90ch" }}>
        {runouts.length
          ? `In the futures that run short, the money runs out around age ${sentenceList(runouts)}.`
          : "The money lasted in every simulated future, for every portfolio."}
      </p>

      {/* How much of the spending is actually met, and where the money is
          drawn from. Both stated per row by the engine and unused until now.
          `unfunded_share` is the complement of `need_covered_share`, so only
          one of them is worth saying out loud. */}
      <Coverage s={src} nm={nm} R={R} />
      <Pools s={src} nm={nm} R={R} />

      {cf && (
        <div style={{ marginTop: 22, borderTop: "1px solid var(--line)", paddingTop: 18 }}>
          <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", gap: "6px 16px", alignItems: "baseline" }}>
            <span className="lbl">
              Where the money comes from at age {age}{src === cur ? "" : ` (${nm(src)})`}
            </span>
            <span style={{ fontWeight: 800, fontSize: 14 }}>
              {/* money() returns null for a figure the run did not state, and a
                  null dropped into a template literal prints the word "null".
                  The phase is still worth saying when the amount is missing. */}
              {cf.phase !== "withdrawing"
                ? `Still working and saving${money(cf.contributions) ? `, ${money(cf.contributions)} a year in` : ""}`
                : money(cf.withdrawn_from_portfolio_gross) === null
                  ? "Drawing on savings"
                  : `${money(cf.withdrawn_from_portfolio_gross)} a year has to come from savings`}
            </span>
          </div>
          <div style={{ display: "flex", height: 44, borderRadius: 12, overflow: "hidden", marginTop: 10, gap: 3 }}>
            {parts.map(([name, k, bg, fg]) => {
              const v = Number(cf[k]);
              return (
                <div key={k} style={{ flex: v, background: bg, color: fg, display: "flex", alignItems: "center", padding: "0 14px", fontWeight: 800, fontSize: 13, whiteSpace: "nowrap", overflow: "hidden" }}>
                  {v / total > 0.12 ? `${name} ${money(v)}` : ""}
                </div>
              );
            })}
          </div>
          <div className="legend" style={{ marginTop: 8 }}>
            {parts.map(([name, k, bg]) => (
              <span key={k}><i style={{ background: bg }} />{name} {money(Number(cf[k]))} a year</span>
            ))}
          </div>

          {/* The rest of the row the engine states for this age: what was
              needed against what arrived, and the tax in between. All stated
              fields -- nothing here is reconstructed. */}
          <p className="panel-sub" style={{ marginTop: 10 }}>
            {money(cf.target_amount_after_tax) && money(cf.net_spendable_after_tax) && (
              <>
                Needs {money(cf.target_amount_after_tax)} after tax, receives{" "}
                {money(cf.net_spendable_after_tax)}.{" "}
              </>
            )}
            {money(cf.tax_total) && (
              <>
                Tax that year {money(cf.tax_total)}
                {money(cf.tax_federal) && money(cf.tax_state)
                  ? ` (${money(cf.tax_federal)} federal, ${money(cf.tax_state)} state)`
                  : ""}
                .{" "}
              </>
            )}
            {Number(cf.shortfall) > 0 ? <b>Short by {money(cf.shortfall)}.</b> : null}
          </p>
        </div>
      )}

      <div className="src">
        How to read it: the lower a line ends, the more futures run short of money. &ldquo;Runs short&rdquo;
        means a year when the client cannot be paid their full spending.
      </div>
    </section>
  );
}


/* Share of the client's spending the plan actually covers across the whole
   run. Distinct from "chance the money lasts", which counts whole futures:
   this counts the spending itself, so a plan can have a 59% chance of lasting
   while still paying 82% of what was asked for. */
function Coverage({ s, nm, R }: any) {
  if (!s) return null;
  const covered = num(R(s).need_covered_share);
  const unfunded = num(R(s).unfunded_share);
  const share = covered ?? (unfunded === null ? null : 1 - unfunded);
  if (share === null) return null;
  return (
    <p className="panel-sub" style={{ marginTop: 8 }}>
      Across the whole run, the {nm(s).toLowerCase()} portfolio pays{" "}
      <b>{pct(share, 0)}</b> of the spending that was asked for
      {unfunded !== null ? `, leaving ${pct(unfunded, 0)} unmet` : ""}.
    </p>
  );
}

/* Which pots the withdrawals come out of, median across futures. The split
   matters because the three are taxed differently, and a plan that drains the
   tax-deferred pot first looks identical on a wealth chart while producing a
   very different tax bill. */
function Pools({ s, nm, R }: any) {
  if (!s) return null;
  const pools: Record<string, number> | undefined = R(s).withdrawals_by_pool_median;
  if (!pools) return null;
  /* "excluded" is the engine's own word and its meaning is not ours to
     interpret, so it is shown as-is rather than guessed at. */
  const NAMES: Record<string, string> = {
    taxable: "Taxed every year",
    tax_deferred: "Taxed when withdrawn",
    roth: "Tax-free",
    excluded: "Excluded",
  };
  const all = Object.keys(pools)
    .map((k) => [k, Number(pools[k])] as [string, number])
    .filter(([, v]) => Number.isFinite(v) && v > 0)
    .sort((a, b) => b[1] - a[1]);
  const grand = all.reduce((a, [, v]) => a + v, 0);
  /* The engine reports every pool, including rounding dust -- `excluded` is
     $4.50 against $5.6M here. A sliver that cannot be seen but can be read in
     the legend invites the question "why is $5 excluded", which the artifact
     does not answer. Anything under a tenth of a percent is dropped. */
  const rows = all.filter(([, v]) => v / grand >= 0.001);
  const total = rows.reduce((a, [, v]) => a + v, 0);
  if (!rows.length || total <= 0) return null;

  return (
    <div style={{ marginTop: 14 }}>
      <span className="lbl">Where the withdrawals come from, over the whole plan</span>
      <div style={{ display: "flex", height: 30, borderRadius: 9, overflow: "hidden", marginTop: 8, gap: 3 }}>
        {rows.map(([k, v], i) => (
          <div
            key={k}
            style={{
              flex: v,
              background: [ "var(--rec)", "var(--pro)", "#3ab67d", "var(--ac-other)" ][i % 4],
              color: "var(--ac-on-light)", display: "flex", alignItems: "center",
              padding: "0 12px", fontWeight: 800, fontSize: 12.5, whiteSpace: "nowrap", overflow: "hidden",
            }}
          >
            {v / total > 0.14 ? `${NAMES[k] ?? k} ${money(v)}` : ""}
          </div>
        ))}
      </div>
      <div className="legend" style={{ marginTop: 8 }}>
        {rows.map(([k, v], i) => (
          <span key={k}>
            <i style={{ background: ["var(--rec)", "var(--pro)", "#3ab67d", "var(--ac-other)"][i % 4] }} />
            {NAMES[k] ?? k} {money(v)}
          </span>
        ))}
      </div>
    </div>
  );
}

function LifetimeTax({ shown, props, lastAge, cls, nm, R, F }: any) {
  /* The tax the switch itself costs. The engine states it outright as
     `figures.tax.day0_tax`, so that is read first. Summing the `tax*` lines
     of `day0.by_category` is the fallback and only works where the ledger
     filled that block in -- which it does for the chosen candidate alone. An
     empty block therefore means "not itemised", and returning 0 for it put a
     confident zero of switching tax beside a five-figure switching cost. */
  const upfront = (s: ScoreRow): number | null => {
    const stated = num(F(s).tax?.day0_tax);
    if (stated !== null) return stated;
    const by = F(s).day0?.by_category ?? {};
    const keys = Object.keys(by).filter((k) => k.startsWith("tax"));
    if (!Object.keys(by).length) return null;
    return keys.reduce((a, k) => a + (num(by[k]) ?? 0), 0);
  };
  /* No zero default. Where the run states no lifetime tax, this returns null
     and the panel says so -- a fabricated $0 of tax reads as "this portfolio
     is tax-free", which is the opposite of "not computed". */
  const later = (s: ScoreRow): number | null => {
    const r = R(s);
    const m = num(r.lifetime_tax_median);
    if (m !== null) return m;
    const fed = num(r.lifetime_tax_federal_median);
    const st = num(r.lifetime_tax_state_median);
    return fed !== null && st !== null ? fed + st : null;
  };
  /* Only the part the run states. Where the switching tax was not itemised
     the total is the lifetime figure alone, and the bar says so rather than
     quietly treating "not itemised" as "nothing". */
  const total = (s: ScoreRow): number | null => {
    const l = later(s);
    return l === null ? null : l + (upfront(s) ?? 0);
  };
  const totals = shown.map(total).filter((v: number | null): v is number => v !== null);
  const mt = Math.max(...totals, 1);
  /* Only rows with a real total can be ranked, so "pays the least" is never
     awarded to a portfolio whose tax simply was not computed. */
  const least = shown
    .filter((s: ScoreRow) => total(s) !== null)
    .sort((a: ScoreRow, b: ScoreRow) => (total(a) as number) - (total(b) as number))[0];

  return (
    <section className="panel panel-standalone" aria-label="Lifetime tax">
      <span className="panel-no">Tax over the whole plan</span>
      <h2 className="display panel-title sm">Lifetime tax</h2>
      <p className="panel-sub">
        All the tax each portfolio pays from today to age {lastAge}, in a typical future, in today&rsquo;s
        dollars: the tax on the switch plus the yearly tax on income and withdrawals.
      </p>
      <div className="legend" style={{ margin: "16px 0 14px" }}>
        <span><i style={{ background: "#3ab67d" }} />Paid on the switch</span>
        <span><i style={{ background: "var(--rec)" }} />Paid over the plan</span>
      </div>
      <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        {shown.map((s: ScoreRow) => {
          const u = upfront(s);
          const l = later(s);
          return (
            <div key={`tax${s.id}`} style={{ display: "grid", gridTemplateColumns: "150px minmax(0,1fr) 84px", gap: 14, alignItems: "center", fontSize: 13 }}>
              <span style={{ fontWeight: 700, display: "flex", gap: 8, alignItems: "center" }}>
                <i className={`d d-${cls(s)}`} />{nm(s)}
              </span>
              <div style={{ display: "flex", height: 30, borderRadius: 9, overflow: "hidden", background: "var(--surface-2)", gap: 2 }}>
                {l === null ? null : (
                  <>
                    <div style={{ flex: u ?? 0, background: "#3ab67d" }} />
                    <div style={{ flex: l, background: "var(--rec)" }} />
                    <div style={{ flex: Math.max(0, mt - (u ?? 0) - l) }} />
                  </>
                )}
              </div>
              <b style={{ textAlign: "right", fontSize: 14 }}>
                {l === null ? NA : money(l + (u ?? 0)) ?? NA}
                {l !== null && u === null && (
                  <><br /><span className="cp-rng">switching tax not itemised</span></>
                )}
              </b>
            </div>
          );
        })}
      </div>
      {least && (
        <p style={{ marginTop: 16, fontWeight: 700, fontSize: 13.5, maxWidth: "84ch" }}>
          {nm(least)} pays the least tax overall.
          {props.filter((s: ScoreRow) => (upfront(s) ?? 0) > 0).map((s: ScoreRow) => (
            ` The ${nm(s).toLowerCase()} portfolio pays ${money(upfront(s))} of tax up front.`
          ))}
        </p>
      )}
    </section>
  );
}

/* This panel used to split the difference at the last age into three bars --
   the day-one cost, the change in tax and costs, and "growth and everything
   else" as the remainder. No artifact states that decomposition. It was
   arithmetic performed here and presented as a finding: the third bar in
   particular was defined as whatever the first two did not account for, so
   any error in either landed in it wearing the name of investment growth.

   What the engine does state is a horizon comparison against staying put at
   five, ten and twenty years (`candidates.json` -> `metrics.advantage_*`),
   and the paired wealth difference at the last age. Those are shown instead:
   fewer bars, each of them a number the run actually produced. */
function Drivers({ s, props, lastAge, nm, drvId, setDrvId }: any) {
  const total = num(s.wealth_vs_current_median);
  const adv = s.advantage ?? {};
  const parts: [string, number | null][] = [
    ["After 5 years", num(adv.y5)],
    ["After 10 years", num(adv.y10)],
    ["After 20 years", num(adv.y20)],
    [`At age ${lastAge}`, total],
  ];
  const known = parts.filter((p): p is [string, number] => p[1] !== null);
  const mx = Math.max(...known.map((p) => Math.abs(p[1])), 1);

  return (
    <>
      <div className="big" style={{ fontSize: 56, margin: "18px 0 10px", color: total !== null && total < 0 ? "var(--bad-fg)" : "var(--rec)" }}>
        <V>{money(total, true)}</V>
      </div>
      {props.length > 1 && (
        <div className="seg" role="group" aria-label="Proposal">
          {props.map((x: ScoreRow) => (
            <button
              key={x.id}
              type="button"
              className={x === s ? "is-on" : ""}
              aria-pressed={x === s}
              onClick={() => setDrvId(x.id === drvId ? null : x.id)}
            >
              {nm(x)}
            </button>
          ))}
        </div>
      )}
      <div className="bars" style={{ marginTop: 18 }}>
        {known.length ? parts.map(([name, v]) => (
          <div className="br" key={name} style={{ gridTemplateColumns: "minmax(0,1fr) 92px" }}>
            <span style={{ gridColumn: "1 / -1" }}>{name}</span>
            <span className="tk">
              <span
                className="bar"
                style={{
                  width: `${(Math.abs(v ?? 0) / mx) * 100}%`,
                  background: (v ?? 0) >= 0 ? "#3ab67d" : "var(--bad-fg)",
                }}
              />
            </span>
            <span className="v" style={{ color: (v ?? 0) >= 0 ? "var(--rec)" : "var(--bad-fg)" }}>
              {v === null ? NA : money(v, true)}
            </span>
          </div>
        )) : NA}
      </div>
      <p className="panel-sub" style={{ marginTop: 10 }}>
        Each figure is the engine&rsquo;s own comparison with staying put, after tax. The page does not
        split them into causes: no artifact states one.
      </p>
    </>
  );
}

function FinalPortfolioCard({ fp, dec }: {
  fp: import("@/lib/dash").FinalPortfolio | null;
  dec?: import("@/lib/dash").DecisionDoc;
}) {
  if (!fp) {
    return (
      <section className="panel panel-standalone" aria-label="Final portfolio">
        <span className="panel-no" id="s6">06 · What the client ends up with</span>
        <h2 className="display panel-title">Final portfolio</h2>
        <p className="panel-sub">{NA}</p>
      </section>
    );
  }
  const traded = (fp.trades ?? []).length > 0;
  /* These bars read the sleeve names the engine actually uses. They were
     keyed off SLEEVE_COLOUR -- "Equity", "Bonds", "Cash" -- while the
     allocations arrive either lowercased or as the eight fine sleeve names
     ("us_large_cap", "bank_deposit_cd"), so no key ever matched and both bars
     rendered empty. `grouped()` is the same mapping the holdings panel uses,
     and it handles both shapes. */
  const gBefore = grouped(fp.sleeves_before);
  const gAfter = grouped(fp.sleeves_after);
  const used = GROUPS.filter((G) => (gBefore[G.name] ?? 0) > 0.004 || (gAfter[G.name] ?? 0) > 0.004);
  const bar = (m: Record<string, number>) => (
    <div className="stk">
      {used.filter((G) => (m[G.name] ?? 0) > 0).map((G) => (
        <div key={G.name} style={{ flex: m[G.name], background: G.bg, color: G.fg }}>
          {m[G.name] >= 0.06 ? `${Math.round(m[G.name] * 100)}%` : ""}
        </div>
      ))}
    </div>
  );
  const trades = fp.trades ?? [];

  return (
    <section className="panel panel-standalone" aria-label="Final portfolio">
      <span className="panel-no" id="s6">06 · What the client ends up with</span>
      <h2 className="display panel-title">Final portfolio</h2>
      <p className="panel-sub">
        {traded
          ? `The ${(KIND_NAME[fp.kind as keyof typeof KIND_NAME] ?? "recommended").toLowerCase()} portfolio, as the client would hold it after the switch.`
          : "The current portfolio stays as it is."}{" "}
        Total {money(fp.total_value) ?? "—"}.
      </p>

      <div className="g r12">
        <div className="sub-panel">
          <h3 className="mini-h">Mix before and after</h3>
          <div className="legend">
            {used.map((G) => <span key={G.name}><i style={{ background: G.bg }} />{G.name}</span>)}
          </div>
          <div className="mix-grid">
            <span className="mix-name">Today</span>
            {bar(gBefore)}
            <span className="mix-name">After</span>
            {bar(gAfter)}
          </div>
          {/* Three of these columns used to be fabricated. `value_after` was
              defaulted to `value_before`, so "After" was a copy of "Today" on
              every run and read as "the switch moves nothing"; the tax-bucket
              sub-label was fed the account's OWNER and so matched nothing and
              printed empty; and `client_executes` is absent, so every row
              said "Adviser" as if that were stated. Each column now appears
              only when the artifact carries it. */}
          {(() => {
            const accounts = fp.accounts ?? [];
            const hasAfter = accounts.some((r) => num(r.value_after) !== null);
            const hasBucket = accounts.some((r) => !!r.tax_bucket);
            const hasOwner = accounts.some((r) => !!r.owner);
            const hasExec = accounts.some((r) => r.client_executes !== undefined);
            return (
              <div className="tw">
                <table className="tbl">
                  <thead>
                    <tr>
                      <th>Account</th>
                      {hasOwner && <th>Held by</th>}
                      <th className="n">Today</th>
                      {hasAfter && <th className="n">After</th>}
                      {hasExec && <th>Who places trades</th>}
                    </tr>
                  </thead>
                  <tbody>
                    {/* `account` is not reliably present or unique -- a household
                        can hold two Roth IRAs -- so the row's position is the key. */}
                    {accounts.map((r, i) => (
                      <tr key={`${r.account ?? r.label}-${i}`}>
                        <td>
                          <b>{r.label}</b>
                          {hasBucket && (
                            <><br /><span className="cp-rng">
                              {{ taxable: "taxed every year", tax_deferred: "taxed when withdrawn", tax_free: "tax-free" }[r.tax_bucket] ?? r.tax_bucket}
                            </span></>
                          )}
                        </td>
                        {hasOwner && <td>{r.owner ?? ""}</td>}
                        <td className="n">{money(r.value_before) ?? NA}</td>
                        {hasAfter && <td className="n">{money(r.value_after) ?? NA}</td>}
                        {hasExec && (
                          <td>{r.client_executes ? <span className="pill pill-w">Client</span> : <span className="pill pill-n">Adviser</span>}</td>
                        )}
                      </tr>
                    ))}
                  </tbody>
                </table>
                {!hasAfter && (
                  <p className="panel-sub" style={{ marginTop: 8 }}>
                    This run states no per-account values after the switch.
                  </p>
                )}
              </div>
            );
          })()}
        </div>

        <div className="sub-panel">
          <h3 className="mini-h">What changes</h3>
          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            {trades.length ? (
              <>
                {trades.slice(0, 14).map((t, i) => (
                  <div className="kv" key={i}>
                    <span>
                      <span className={`pill ${t.action === "sell" ? "pill-b" : "pill-g"}`}>{t.action === "sell" ? "Sell" : "Buy"}</span>{" "}
                      {t.name}{" "}
                      <span className="cp-rng">
                        · {t.account_label}{t.executed_by === "client" ? " · the client places this one" : ""}
                      </span>
                    </span>
                    <b>{money(t.value) ?? "—"}</b>
                  </div>
                ))}
                {trades.length > 14 && <p className="panel-sub">and {trades.length - 14} more</p>}
              </>
            ) : fp.kind === "current" ? (
              <p style={{ fontWeight: 700 }}>Nothing is bought or sold: the client keeps today&rsquo;s holdings.</p>
            ) : (
              /* An empty trade list is not evidence that there are no trades.
                 `_winner_trades` joins the decider's winner by label into
                 `portfolios.json`, and that file holds the OPTIMISER's
                 candidates only -- so whenever the winner is an advisor's
                 proposal there is no trade list to find, on a live run as
                 much as an imported one. Printing "nothing is bought or
                 sold" over a Switch headline that moves a quarter of the
                 portfolio is the one thing this panel must never say. */
              <>
                <p style={{ fontWeight: 700 }}>
                  The trade list is not available for this run.
                </p>
                <p className="panel-sub" style={{ margin: 0 }}>
                  The recommendation is to move to{" "}
                  <b>{fp.label ?? "the proposed portfolio"}</b>, and the mix above shows
                  what changes. The lot-level buys and sells that reach it were not
                  produced &mdash; they are priced for the optimiser&rsquo;s own candidates,
                  not for a proposal that came from outside it.
                </p>
              </>
            )}
          </div>
          {num(fp.placement_gap_usd) ? (
            <p className="panel-sub">
              {money(fp.placement_gap_usd)} ends up in slightly different places from the proposal as
              written, so the trades can be carried out.
            </p>
          ) : null}
        </div>
      </div>

      <PlannerNotes dec={dec} />
    </section>
  );
}

/* What the optimiser would have done instead, and what the planner had to
   assume. Both are deliberately set below the recommendation and worded as
   record rather than instruction: the optimiser's trades are real work, but
   on a "keep" verdict they are not advice, and presenting them as a list of
   buys and sells is how an adviser ends up executing the wrong plan. */
function PlannerNotes({ dec }: { dec?: import("@/lib/dash").DecisionDoc }) {
  if (!dec) return null;
  const alt = dec.optimiser_plan;
  const altTrades = alt?.trades?.length ?? 0;
  const flags = dec.plan_flags ?? [];
  const checks = dec.plan_checks ?? {};
  const failed = Object.keys(checks).filter((k) => checks[k] === false);
  const nothing = !dec.differs_from_optimiser && !flags.length && !Object.keys(checks).length;
  if (nothing) return null;

  return (
    <div style={{ marginTop: 20, borderTop: "1px solid var(--line)", paddingTop: 16 }}>
      {dec.differs_from_optimiser && (
        <p style={{ fontWeight: 700, fontSize: 13.5, maxWidth: "92ch", margin: 0 }}>
          The two stages did not agree. The optimiser picked{" "}
          <b>{alt?.label ?? dec.target_label ?? "a different portfolio"}</b>
          {altTrades ? `, which would have taken ${altTrades} trades` : ""}
          {dec.modes_agreeing ? `, ${dec.modes_agreeing}` : ""}. The recommendation above is the
          decider&rsquo;s, and it is the one to act on.
        </p>
      )}

      {(flags.length > 0 || failed.length > 0) && (
        <p className="panel-sub" style={{ marginTop: 10 }}>
          {failed.length > 0 && (
            <b style={{ color: "var(--neg, #b4452f)" }}>
              {failed.length} planner check{failed.length > 1 ? "s" : ""} did not pass:{" "}
              {failed.join(", ").replace(/_/g, " ")}.{" "}
            </b>
          )}
          {flags.length > 0 && (
            <>
              {flags.length} figure{flags.length > 1 ? "s were" : " was"} assumed rather than
              sourced: {flags.slice(0, 4).map((f) => f.replace(/_/g, " ").replace(/:/g, " ")).join("; ")}
              {flags.length > 4 ? `, and ${flags.length - 4} more` : ""}.
            </>
          )}
        </p>
      )}
    </div>
  );
}

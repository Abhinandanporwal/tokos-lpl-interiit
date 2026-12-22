"use client";

/* ---------------------------------------------------------------------------
   About us · Team TOKOS.

   A faithful port of the original about mock-up (`about.html` + `js/
   about.js`), kept as it was drawn: the same sections in the same order, the
   same words, the same mark, the same interactions. The stylesheet is
   `styles/about-tokos.css`, scoped under `.ab-root` so the design's own
   tokens cannot leak into the rest of the application.

   The four behaviours the mock-up's script provided are React here rather
   than DOM queries:

     reveal-on-scroll      an IntersectionObserver adding `.in`
     mark anatomy          hovering a piece or a line lights both
     the calculator        cost x (1 + r)^n, with the two bars
     the stat counters     counted up once, when they first appear

   Everything outside this file is untouched: the page is self-contained.
--------------------------------------------------------------------------- */

import Link from "next/link";
import { BrandMark } from "@/components/BrandMark";
import { useEffect, useRef, useState, type CSSProperties } from "react";
import "@/styles/about-tokos.css";

/* ---- the mark ---------------------------------------------------------- */

/** Six quarter circles on a golden spiral. The paths are the artwork's own. */
const PIECES: { part: string; d: string }[] = [
  { part: "1", d: "M358 343 L128 343 A230 230 0 0 1 358 113 Z" },
  { part: "2", d: "M369 252 L369 112 A140 140 0 0 1 509 252 Z" },
  { part: "3", d: "M430 264 L509 264 A79 79 0 0 1 430 343 Z" },
  { part: "4", d: "M417 295 L417 343 A48 48 0 0 1 369 295 Z" },
  { part: "5", d: "M387 283 L369 283 A18 18 0 0 1 387 265 Z" },
  { part: "6", d: "M398 264 L416 264 A18 18 0 0 1 398 282 Z" },
];

function MarkPaths({ on }: { on?: (part: string) => boolean }) {
  return (
    <>
      {PIECES.map((p) => (
        <path key={p.part} className={`pc p${p.part}${on?.(p.part) ? " on" : ""}`}
              data-part={p.part} d={p.d} />
      ))}
    </>
  );
}

/* ---- reveal on scroll -------------------------------------------------- */

/** Marks an element `data-in` the first time it comes into view.
 *
 *  A `data-` attribute rather than an `.in` class, on purpose. Several of the
 *  revealed elements -- the anatomy figure and its list rows -- also have a
 *  React-computed `className` that changes on hover. React owns `class` for
 *  those, so a class added here is silently wiped on the next render and,
 *  since the observer has already unobserved, never comes back: hovering a
 *  piece faded the whole figure out. React does not manage this attribute,
 *  so the two no longer overwrite each other. */
function useReveal() {
  const root = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const els = root.current?.querySelectorAll(".reveal");
    if (!els?.length) return;
    const io = new IntersectionObserver(
      (entries) => entries.forEach((e) => {
        if (e.isIntersecting) { e.target.setAttribute("data-in", ""); io.unobserve(e.target); }
      }),
      { threshold: 0.18, rootMargin: "0px 0px -6% 0px" },
    );
    /* One frame later, on purpose. Observing in the same tick as
       hydration can let the browser coalesce `opacity: 0` and the
       `.in` that removes it into a single paint -- the section is
       simply there, with no fade. Waiting for a frame guarantees the
       starting state is painted first, so the transition runs. */
    const raf = requestAnimationFrame(() => els.forEach((el) => io.observe(el)));
    return () => { cancelAnimationFrame(raf); io.disconnect(); };
  }, []);
  return root;
}

/* ---- a number that counts up once ------------------------------------- */

function Count({ end, children }: { end: number; children: string }) {
  const ref = useRef<HTMLElement>(null);
  const [shown, setShown] = useState<number | null>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;
    const io = new IntersectionObserver((entries) => {
      entries.forEach((e) => {
        if (!e.isIntersecting) return;
        io.unobserve(e.target);
        const t0 = performance.now(), dur = 1100;
        const step = (t: number) => {
          const k = Math.min(1, (t - t0) / dur);
          setShown(end * (1 - Math.pow(1 - k, 3)));
          if (k < 1) requestAnimationFrame(step);
        };
        requestAnimationFrame(step);
      });
    }, { threshold: 0.6 });
    io.observe(el);
    return () => io.disconnect();
  }, [end]);
  return (
    <b ref={ref} data-count={end}>
      {shown === null ? children : Math.round(shown).toLocaleString("en-US")}
    </b>
  );
}

/* ---- the anatomy list -------------------------------------------------- */

const ANATOMY = [
  { part: "5,6", sw: "sw6", h: "05–06 · The seed",
    p: "Two small leaves: the first dollar invested and the first dollar it earns. A parent and its offspring." },
  { part: "4", sw: "sw4", h: "04 · First return",
    p: "The offspring starts earning on its own. Growth now comes from growth." },
  { part: "3", sw: "sw3", h: "03 · Compounding",
    p: "Each quarter is about 1.618 times the last: one steady ratio, like a steady rate compounding year after year." },
  { part: "2", sw: "sw2", h: "02 · Momentum",
    p: "By now most of the wealth is past returns, not new deposits. This is what a careless switch can cut short." },
  { part: "1", sw: "sw1", h: "01 · Retirement wealth",
    p: "The largest piece rests on a flat base: income that lasts, built on ground that has been checked after tax." },
  { part: "gap", sw: "swg", h: "The gaps · Every step costs something",
    p: "Look between the pieces. Moving money from one stage to the next always leaves a gap: taxes, exit charges, fees. We drew them in on purpose, because Tokos measures them." },
];

const PALETTE = [
  { c: "#1b2b0e", name: "Deep forest", meaning: "established wealth" },
  { c: "#2c4621", name: "Pine", meaning: "momentum" },
  { c: "#456b2e", name: "Moss", meaning: "compounding" },
  { c: "#5e8b3d", name: "Fern", meaning: "first return" },
  { c: "#7aa950", name: "Sprout", meaning: "the offspring" },
  { c: "#97c671", name: "New leaf", meaning: "the first dollar" },
];

const FITS = [
  { n: "i.", h: "Compounding is the client's real asset",
    p: "Over a retirement horizon, most of a client's wealth is returns earned on earlier returns. Anything that interrupts that chain matters more than it looks on day one." },
  { n: "ii.", h: "Costs are paid by the offspring",
    p: "A dollar of capital-gains tax, surrender charge or trading cost paid today is not just a dollar. It is every dollar that dollar would have grown into." },
  { n: "iii.", h: "Aristotle's suspicion, as a rule",
    p: "Tokos recommends a switch only when the gain is material after tax, fees and exit charges, and shows the arithmetic behind every number." },
];

/* Every figure here is checkable against something in the repo, because the
   page claims three lines further down that we explain every number.

   What each one is read from:
     100  pipeline-api `config.ARMS` -- the arms run 100, 100 and 200 paths.
          The shipped sample run states `settings.paths: 100`. It was 1,000
          here, which no run has ever used.
     116  the sample run's own `provenance.backtest_window`
          (2017-03..2026-10, 116 months). It said "10 years, Dec 2015 to
          Oct 2025", which is wrong at both ends.
      54  retirement_engine/inputs/PERSONAS_FINAL/records -- P01..P54.
       3  optimiser, projection, verdict.
       6  the numbered questions on /analysis, s1..s6. It said 5. */
const STATS = [
  { end: 100, text: "100", note: "market paths simulated for each portfolio" },
  { end: 116, text: "116", note: "months of real price history, Mar 2017 to Oct 2026" },
  { end: 54, text: "54", note: "synthetic client personas designed for testing" },
  { end: 3, text: "3", note: "engines: optimiser, projection, verdict" },
  { end: 6, text: "6", note: "questions answered on one screen" },
];

const PRINCIPLES = [
  { n: "01", h: "After tax, always", p: "Every comparison is made after federal and state tax, with a pre-tax column alongside." },
  { n: "02", h: "Evidence, not a guarantee", p: "Back-tests show how a decision would have held up. The test period and data coverage are always disclosed." },
  { n: "03", h: "Explain every number", p: "Each figure traces back to an input, a documented assumption or a public source." },
  { n: "04", h: "Private by design", p: "Personas are synthetic and seeded. No real client data and no personal information." },
  { n: "05", h: "AI-assisted, disclosed", p: "AI helped build the tool and is disclosed in the README. It never produces the final numbers." },
];

const STREAMS = [
  { b: "Tax", s: "Federal and state rules, capital gains on every lot, Roth conversions, surrender charges." },
  { b: "Personas and retirement", s: "Client profiles, income needs, Social Security and outcome evaluation." },
  { b: "Market data", s: "US asset classes, proxy indices and a common history with no forward-fill." },
  { b: "Product and design", s: "Tokos itself: the intake, the analysis and the way it explains a verdict." },
];

const money = (v: number) => "$" + Math.round(v).toLocaleString("en-US");

export default function AboutClient() {
  const root = useReveal();

  /* The mark anatomy: null, a comma-separated piece list, or "gap". */
  const [focus, setFocus] = useState<string | null>(null);
  const lit = (part: string) =>
    focus !== null && focus !== "gap" && focus.split(",").includes(part);
  const litRow = (part: string) =>
    focus !== null && (focus === part
      || part.split(",").some((n) => focus.split(",").includes(n)));

  /* The calculator: cost x (1 + r)^n. */
  const [cost, setCost] = useState(8000);
  const [years, setYears] = useState(25);
  const [rate, setRate] = useState(6);
  const total = cost * Math.pow(1 + rate / 100, years);
  const offspring = total - cost;
  const max = Math.max(total, 1);
  /** The filled part of a range track, which the design draws itself. */
  const fill = (v: number, lo: number, hi: number) =>
    ({ "--p": `${((v - lo) / (hi - lo)) * 100}%` }) as CSSProperties;
  const d = (s: string) => ({ "--d": s }) as CSSProperties;

  /** The mock-up's anchors allowed for the fixed nav; keep that. */
  const jump = (id: string) => (e: React.MouseEvent) => {
    e.preventDefault();
    const t = document.getElementById(id);
    if (t) scrollTo({ top: t.getBoundingClientRect().top + scrollY - 56, behavior: "smooth" });
  };

  return (
    <div className="ab-root" ref={root}>
      <div className="landing about">

        {/* ============ NAV ============
            The app's own bar, not the mock-up's. The mock-up shipped a
            mock-up's own wordmark drawn as an inline triangle, which would be the
            one place in the product showing a different logo from every other
            page. The brand is the Tokos lockup, in its light tone because
            this bar is forest green, and it goes home like it does
            everywhere else. The section links and the two actions are the
            same ones the landing page carries. */}
        <header className="nav scrolled" id="nav">
          <Link className="brand" href="/" aria-label="Tokos — home">
            <BrandMark variant="lockup" tone="light" height={22} />
          </Link>
          <nav className="nav-links" aria-label="Sections">
            <a href="#name" onClick={jump("name")}>The name</a>
            <a href="#mark" onClick={jump("mark")}>The mark</a>
            <a href="#why" onClick={jump("why")}>Why it fits</a>
            <a href="#team" onClick={jump("team")}>The team</a>
          </nav>
          <div className="nav-actions">
            <Link className="pill pill-ghost" href="/analysis-example/">Sample dashboard</Link>
            <Link className="pill pill-lime" href="/client/">Start an analysis</Link>
          </div>
        </header>

        <main id="top">

          {/* ============ HERO ============ */}
          <section className="ab-hero" id="hero">
            <div className="ab-hero-glow" aria-hidden="true" />
            <div className="wrap ab-hero-grid">
              <div className="ab-hero-copy">
                <p className="eyebrow ab-in" style={d(".05s")}>About us · Team 5709</p>
                <h1 className="display ab-hero-title ab-in" style={d(".15s")}>
                  We are<br /><span className="tk-word">TOKOS</span>
                </h1>
                <p className="tagline ab-in" style={d(".3s")}>Money that bears offspring.</p>
                <p className="ab-hero-sub ab-in" style={d(".42s")}>
                  We built Tokos for LPL Financial&rsquo;s <b>Advisor Investment Transition</b> problem
                  at Inter IIT Tech Meet 15.0. Our name is a Greek word that means both <i>offspring</i> and{" "}
                  <i>interest</i>, which is exactly what a portfolio switch puts at stake.
                </p>
                <div className="hero-cta ab-in" style={d(".55s")}>
                  <a className="pill pill-lime pill-md" href="#name" onClick={jump("name")}>Read the story</a>
                  <Link className="pill pill-outline pill-md" href="/">Back to Tokos</Link>
                </div>
              </div>
              <figure className="ab-hero-mark"
                      aria-label="The TOKOS mark: six quarter circles on a golden spiral">
                <svg className="mark mark-grow" viewBox="122 106 394 244"><MarkPaths /></svg>
                <figcaption className="mono">FIG. 01 · SIX QUARTERS, ONE RATIO ≈ 1.618</figcaption>
              </figure>
            </div>
          </section>

          {/* ============ THE NAME ============ */}
          <section className="ab-name" id="name">
            <div className="wrap">
              <p className="eyebrow reveal">01 · The name</p>
              <div className="name-grid">
                <div className="reveal">
                  <p className="greek" lang="grc">τόκος</p>
                  <p className="pron mono">tó·kos &nbsp;·&nbsp; Ancient Greek, noun</p>
                </div>
                <dl className="defs reveal">
                  <div><dt>1.</dt><dd><b>Offspring</b>, a child; something born of a parent.</dd></div>
                  <div><dt>2.</dt><dd><b>Interest</b> on money; the return a sum produces over time.</dd></div>
                </dl>
              </div>

              <div className="name-body">
                <blockquote className="quote reveal">
                  <p>
                    &ldquo;And this term interest, which means the birth of money from money, is applied
                    to the breeding of money because the offspring resembles the parent.&rdquo;
                  </p>
                  <footer className="mono">
                    Aristotle, <cite>Politics</cite>, Book I · tr. Benjamin Jowett
                  </footer>
                </blockquote>

                <p className="name-note reveal">
                  Aristotle used the word as a warning: money that breeds money deserves suspicion. We
                  kept both halves of that idea. Growth is the point of investing, and every claim of
                  growth has to survive scrutiny. That is the spirit of Tokos.
                </p>
              </div>
            </div>
          </section>

          {/* ============ THE MARK ============ */}
          <section className="ab-mark" id="mark">
            <div className="wrap">
              <p className="eyebrow reveal">02 · The mark</p>
              <h2 className="display sec-title reveal">Read it from<br />the seed outward</h2>

              <div className="anat">
                <figure
                  className={`anat-fig reveal${focus === "gap" ? " show-gaps" : focus ? " focus" : ""}`}
                  id="anatFig"
                >
                  <svg className="mark mark-anat" viewBox="122 106 394 244" role="img"
                       aria-label="The TOKOS mark with its golden-spiral construction">
                    <g className="guides" aria-hidden="true">
                      <rect x="128" y="113" width="230" height="230" />
                      <rect x="369" y="112" width="140" height="140" />
                      <rect x="430" y="264" width="79" height="79" />
                      <rect x="369" y="295" width="48" height="48" />
                      <path className="spiral" d="M128 343 A230 230 0 0 1 358 113 L369 112 A140 140 0 0 1 509 252 L509 264 A79 79 0 0 1 430 343 L417 343 A48 48 0 0 1 369 295" />
                    </g>
                    <g className="pieces">
                      {PIECES.map((p) => (
                        <path
                          key={p.part}
                          className={`pc p${p.part}${lit(p.part) ? " on" : ""}`}
                          data-part={p.part}
                          d={p.d}
                          onMouseEnter={() => setFocus(["5", "6"].includes(p.part) ? "5,6" : p.part)}
                          onMouseLeave={() => setFocus(null)}
                        />
                      ))}
                    </g>
                    <g className="tags mono" aria-hidden="true">
                      <text x="243" y="300">01</text>
                      <text x="440" y="205">02</text>
                      <text x="470" y="320">03</text>
                      <text x="388" y="335">04</text>
                    </g>
                  </svg>
                  <figcaption className="mono">Hover a piece, or a line on the right</figcaption>
                </figure>

                <ol className="anat-list" id="anatList">
                  {ANATOMY.map((a) => (
                    <li
                      key={a.part}
                      className={`reveal${a.part === "gap" ? " gap-item" : ""}${
                        (a.part === "gap" ? focus === "gap" : litRow(a.part)) ? " on" : ""}`}
                      data-part={a.part}
                      onMouseEnter={() => setFocus(a.part)}
                      onMouseLeave={() => setFocus(null)}
                    >
                      <span className={`sw ${a.sw}`} />
                      <b>{a.h}</b>
                      <p>{a.p}</p>
                    </li>
                  ))}
                </ol>
              </div>
            </div>
          </section>

          {/* ============ WHY IT FITS ============ */}
          <section className="why ab-why" id="why">
            <div className="wrap">
              <p className="eyebrow reveal">03 · Why it fits</p>
              <h2 className="display why-title reveal">
                A switch is only worth it if the offspring grows
              </h2>
              <div className="fit-grid">
                {FITS.map((f) => (
                  <article className="fit reveal" key={f.n}>
                    <span className="qnum">{f.n}</span>
                    <h3 className="display">{f.h}</h3>
                    <p>{f.p}</p>
                  </article>
                ))}
              </div>

              {/* Interactive: the offspring a switching cost gives up */}
              <div className="calc reveal" id="calc" aria-labelledby="calcTitle">
                <div className="calc-head">
                  <h3 id="calcTitle" className="display">The offspring you give up</h3>
                  <p className="mono">Illustrative arithmetic · not a projection</p>
                </div>
                <div className="calc-grid">
                  <div className="calc-inputs">
                    <label>
                      Up-front cost of switching <output id="oCost">{money(cost)}</output>
                      <input type="range" id="iCost" min={1000} max={40000} step={500}
                             value={cost} style={fill(cost, 1000, 40000)}
                             onChange={(e) => setCost(+e.target.value)} />
                    </label>
                    <label>
                      Years until it is needed <output id="oYears">{years} yrs</output>
                      <input type="range" id="iYears" min={5} max={40} step={1}
                             value={years} style={fill(years, 5, 40)}
                             onChange={(e) => setYears(+e.target.value)} />
                    </label>
                    <label>
                      Assumed yearly growth{" "}
                      <output id="oRate">
                        {(rate / 100).toLocaleString("en-US", { style: "percent", minimumFractionDigits: 1 })}
                      </output>
                      <input type="range" id="iRate" min={2} max={10} step={0.5}
                             value={rate} style={fill(rate, 2, 10)}
                             onChange={(e) => setRate(+e.target.value)} />
                    </label>
                  </div>
                  <div className="calc-out">
                    <div className="bars" aria-hidden="true">
                      <div className="bar bar-cost">
                        <i id="bCost" style={{ height: `${(cost / max) * 100}%` }} /><span>Paid today</span>
                      </div>
                      <div className="bar bar-off">
                        <i id="bOff" style={{ height: `${(offspring / max) * 100}%` }} /><span>Offspring lost</span>
                      </div>
                    </div>
                    <p className="calc-read">
                      <span className="big" id="oTotal">{money(total)}</span> total given up, of which{" "}
                      <b id="oOff">{money(offspring)}</b> is growth that never gets born.
                    </p>
                    <p className="calc-note">
                      So a proposal has to earn back more than its price tag. Tokos tests that across
                      every market path it simulates.
                    </p>
                  </div>
                </div>
              </div>

              {/* Palette */}
              <div className="palette reveal" aria-label="The TOKOS colour palette">
                {PALETTE.map((p) => (
                  <div className="chip" key={p.c} style={{ "--c": p.c } as CSSProperties}>
                    <span>{p.name}</span><code>{p.c.toUpperCase()}</code><em>{p.meaning}</em>
                  </div>
                ))}
              </div>
              <p className="palette-note reveal">
                Six greens, from new leaf to deep forest: the colour of money, and of anything that grows
                slowly and on purpose. The lime and forest used across the product come from the same family.
              </p>
            </div>
          </section>

          {/* ============ WHAT WE BUILT ============ */}
          <section className="ab-built" id="built">
            <div className="wrap">
              <p className="eyebrow reveal">04 · What we built</p>
              <h2 className="display sec-title reveal">Tokos, by<br />the numbers</h2>
              <div className="stats">
                {STATS.map((s) => (
                  <div className="stat reveal" key={s.note}>
                    <Count end={s.end}>{s.text}</Count>
                    <span>{s.note}</span>
                  </div>
                ))}
              </div>

              <div className="principles">
                {PRINCIPLES.map((p) => (
                  <article className="pr reveal" key={p.n}>
                    <span className="qnum">{p.n}</span><h3>{p.h}</h3><p>{p.p}</p>
                  </article>
                ))}
              </div>
            </div>
          </section>

          {/* ============ TEAM ============ */}
          <section className="ab-team" id="team">
            <div className="wrap team-grid">
              <div className="team-card reveal">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img className="lockup" src="/about/tokos-lockup-light.png"
                     alt="TOKOS: Money that bears offspring" width={1200} height={240} />
                <dl className="team-meta">
                  <div><dt className="mono">Team ID</dt><dd className="teamid">5709</dd></div>
                  <div><dt className="mono">Event</dt><dd>Inter IIT Tech Meet 15.0</dd></div>
                  <div><dt className="mono">Problem statement</dt><dd>LPL Financial · Advisor Investment Transition</dd></div>
                </dl>
                <div className="team-logos">
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img src="/about/lpl-white.png" alt="LPL Financial" height={28} />
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img src="/about/interiit-white.png" alt="Inter IIT Tech Meet 15.0" height={24} />
                </div>
              </div>
              <div className="team-side">
                <p className="eyebrow reveal">05 · The team</p>
                <h2 className="display sec-title reveal">Four workstreams,<br />one verdict</h2>
                <ul className="streams">
                  {STREAMS.map((s) => (
                    <li className="reveal" key={s.b}><b>{s.b}</b><span>{s.s}</span></li>
                  ))}
                </ul>
              </div>
            </div>
          </section>

          {/* ============ CTA ============ */}
          <section className="cta" id="cta">
            <svg className="mark cta-mark reveal" viewBox="122 106 394 244" aria-hidden="true">
              <MarkPaths />
            </svg>
            <h2 className="display cta-title reveal">Let the money<br />bear offspring</h2>
            <Link className="pill pill-dark pill-lg reveal" href="/client/">
              Start an analysis <span aria-hidden="true">→</span>
            </Link>
            <Link className="cta-sub reveal" href="/">or go back to Tokos</Link>
          </section>
        </main>

        {/* ============ FOOTER ============ */}
        <footer className="foot">
          <div className="wrap foot-grid">
            <div>
              <h4>About the quote</h4>
              <p>Aristotle, Politics, Book I, in Benjamin Jowett&rsquo;s translation (public domain).</p>
            </div>
            <div>
              <h4>Illustrations</h4>
              <p>The calculator above is simple compound-growth arithmetic for illustration. It is not a forecast.</p>
            </div>
            <div>
              <h4>Disclosures</h4>
              <p>
                Built by Team TOKOS (5709) for the Inter IIT Tech Meet 15.0 problem statement.
                AI-assisted build, disclosed in the README. Not investment advice.
              </p>
            </div>
          </div>
        </footer>
      </div>
    </div>
  );
}

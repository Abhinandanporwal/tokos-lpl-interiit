"use client";

/* ---------------------------------------------------------------------------
   Landing page.

   A port of the static landing mock-up (index.html) onto this app's routes:

     client.html    -> /client/      (step 1, the persona intake)
     current.html   -> /portfolio/   (step 2)
     proposed.html  -> /proposals/   (step 3)
     dashboard.html -> /analysis/    (step 4)

   Styling lives in styles/landing.css, scoped under `.wp` so the forest/lime
   palette and the `.display` / `.nav` class names cannot leak into the intake
   and analysis pages, which run on the Tokos tokens.

   The scroll behaviour (nav state, reveals, hero parallax, the sticky frame
   that grows to full bleed while scrolling the embedded analysis) is the
   landing.js logic, moved into one effect with its listeners cleaned up.
--------------------------------------------------------------------------- */

import Link from "next/link";
import { useEffect, useRef } from "react";
import "@/styles/landing.css";
import { BrandMarkSwap } from "@/components/BrandMark";

export default function Landing() {
  const root = useRef<HTMLDivElement>(null);
  const navRef = useRef<HTMLElement>(null);
  const heroRef = useRef<HTMLElement>(null);
  const heroImg = useRef<HTMLImageElement>(null);

  useEffect(() => {
    const el = root.current;
    if (!el) return;

    /* Nav: glass over the photo, solid forest green after scrolling. */
    const setNav = () => navRef.current?.classList.toggle("scrolled", window.scrollY > 40);
    setNav();

    /* Reveal on scroll. */
    const io = new IntersectionObserver(
      (entries) => {
        entries.forEach((e) => {
          if (e.isIntersecting) {
            e.target.classList.add("in");
            io.unobserve(e.target);
          }
        });
      },
      { threshold: 0.18, rootMargin: "0px 0px -6% 0px" },
    );
    el.querySelectorAll(".reveal").forEach((n) => io.observe(n));

    /* The photo drifts at a twelfth of the scroll speed, so the hero has
       depth without the copy moving off it. */
    const update = () => {
      const hero = heroRef.current;
      const img = heroImg.current;
      if (!hero || !img) return;
      const hr = hero.getBoundingClientRect();
      if (hr.bottom > 0) img.style.transform = `translate3d(0, ${(-hr.top * 0.12).toFixed(1)}px, 0)`;
    };

    let ticking = false;
    const onScroll = () => {
      setNav();
      if (ticking) return;
      ticking = true;
      requestAnimationFrame(() => {
        update();
        ticking = false;
      });
    };

    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", onScroll);
    update();

    /* In-page anchors, offset for the fixed nav. */
    const onClick = (e: MouseEvent) => {
      const a = (e.target as HTMLElement).closest?.('a[href^="#"]') as HTMLAnchorElement | null;
      if (!a) return;
      const id = a.getAttribute("href") ?? "";
      const target = id.length > 1 ? el.querySelector(id) : null;
      if (!target) return;
      e.preventDefault();
      const y = target.getBoundingClientRect().top + window.scrollY - 56;
      window.scrollTo({ top: y, behavior: "smooth" });
    };
    el.addEventListener("click", onClick);

    return () => {
      io.disconnect();
      window.removeEventListener("scroll", onScroll);
      window.removeEventListener("resize", onScroll);
      el.removeEventListener("click", onClick);
    };
  }, []);

  return (
    <div className="wp" ref={root}>
      {/* ============ NAV ============ */}
      <header className="nav" id="nav" ref={navRef}>
        <Link className="brand" href="/about/" aria-label="Tokos: about">
          <BrandMarkSwap variant="lockup" height={26} />
        </Link>
        <nav className="nav-links" aria-label="Sections">
          <a href="#why">Why it matters</a>
          <a href="#inside">What&rsquo;s inside</a>
          <a href="#how">How it works</a>
        </nav>
        <div className="nav-actions">
          <Link className="pill pill-ghost" href="/analysis-example/">Sample dashboard</Link>
          <Link className="pill pill-lime" href="/client/">Start an analysis</Link>
        </div>
      </header>

      <main id="top">
        {/* ============ HERO ============ */}
        <section className="hero" id="hero" ref={heroRef}>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            className="hero-img"
            ref={heroImg}
            src="/hero.png"
            alt="A wooden desk with a laptop, notebook and coffee, set in a sunlit meadow with rolling hills behind"
            fetchPriority="high"
          />
          <div className="hero-scrim" aria-hidden="true" />

          <div className="hero-copy">
            <h1 className="display hero-title">
              Is the move
              <br />
              worth it?
            </h1>
            <p className="hero-sub">
              Compare a client&rsquo;s current portfolio with any proposal after taxes, exit
              charges, fees and a thousand retirement paths. Then get a recommendation you can
              explain.
            </p>
            <div className="hero-cta">
              <Link className="pill pill-dark" href="/client/">Start an analysis</Link>
              <Link className="pill pill-light" href="/analysis-example/">See a sample</Link>
            </div>
          </div>

          <a className="scroll-cue" href="#why" aria-label="Scroll down">
            <span>Scroll</span>
            <i />
          </a>
        </section>

        {/* ============ WHY IT MATTERS ============ */}
        <section className="why" id="why">
          <div className="wrap">
            <p className="eyebrow reveal">Why it matters</p>
            <h2 className="display why-title reveal">
              Higher returns don&rsquo;t make the case on their own
            </h2>
            <div className="why-grid">
              <p className="why-copy reveal">
                A proposal that earns more can still leave a client worse off once the switch is
                priced in: capital gains on the lots sold, a Roth conversion tax, surrender charges
                and trading costs, all due on day one.
              </p>
              <p className="why-copy reveal">
                Tokos puts those costs next to the upside, tests both against a thousand market
                paths and ten years of real history, and only says &ldquo;switch&rdquo; when the gain
                is material.
              </p>
            </div>
          </div>
        </section>

        {/* ============ WHAT'S INSIDE ============ */}
        <section className="inside" id="inside">
          <div className="wrap">
            <p className="eyebrow reveal">What&rsquo;s inside</p>
            <h2 className="display sec-title reveal">
              Five questions
              <br />
              on one screen
            </h2>

            <div className="cards">
              <article className="qcard reveal">
                <span className="qnum">01</span>
                <svg className="qviz" viewBox="0 0 160 90" aria-hidden="true">
                  <path d="M4 78 L60 62 L110 44 L156 22 L156 54 L110 62 L60 70 L4 80Z" fill="#b9ef9b" opacity=".75" />
                  <path d="M4 79 L60 66 L110 52 L156 38" fill="none" stroke="#12230a" strokeWidth="2.4" strokeLinecap="round" />
                  <path d="M4 80 L156 56" fill="none" stroke="#12230a" strokeWidth="1.4" strokeDasharray="4 4" opacity=".7" />
                </svg>
                <h3 className="display">Wealth by age</h3>
                <p>Median and the 10th to 90th percentile range at 60, 70, 80 and 90.</p>
              </article>

              <article className="qcard reveal">
                <span className="qnum">02</span>
                <svg className="qviz" viewBox="0 0 160 90" aria-hidden="true">
                  <path d="M32 80 A48 48 0 0 1 128 80" fill="none" stroke="#d3d8cf" strokeWidth="12" strokeLinecap="round" />
                  <path d="M32 80 A48 48 0 0 1 112 43" fill="none" stroke="#12230a" strokeWidth="12" strokeLinecap="round" />
                  <text x="80" y="84" textAnchor="middle" fontFamily="Inter Tight, sans-serif" fontWeight="700" fontSize="18" fill="#12230a">
                    80%
                  </text>
                </svg>
                <h3 className="display">Chance the money lasts</h3>
                <p>How many paths still pay the full income at every age.</p>
              </article>

              <article className="qcard reveal">
                <span className="qnum">03</span>
                <svg className="qviz" viewBox="0 0 160 90" aria-hidden="true">
                  <rect x="6" y="10" width="42" height="14" rx="7" fill="#12230a" />
                  <rect x="50" y="10" width="40" height="14" rx="7" fill="#8fe468" />
                  <rect x="92" y="10" width="22" height="14" rx="7" fill="#f9c5a6" />
                  <rect x="116" y="10" width="38" height="14" rx="7" fill="#d3d8cf" />
                  <rect x="6" y="32" width="48" height="14" rx="7" fill="#12230a" />
                  <rect x="56" y="32" width="30" height="14" rx="7" fill="#8ad8d4" />
                  <rect x="88" y="32" width="66" height="14" rx="7" fill="#d3d8cf" />
                  <rect x="6" y="56" width="74" height="14" rx="7" fill="#f9c5a6" />
                </svg>
                <h3 className="display">Holdings and costs</h3>
                <p>What each portfolio holds, and every dollar it costs to switch.</p>
              </article>

              <article className="qcard reveal">
                <span className="qnum">04</span>
                <svg className="qviz" viewBox="0 0 160 90" aria-hidden="true">
                  <path d="M6 66 L22 52 L32 60 L46 44 L58 52 L72 36 L84 42 L98 28 L112 34 L126 22 L154 18" fill="none" stroke="#12230a" strokeWidth="2.4" strokeLinejoin="round" strokeLinecap="round" />
                  <line x1="98" y1="12" x2="98" y2="80" stroke="#12230a" strokeWidth="1.2" strokeDasharray="3 3" />
                  <circle cx="98" cy="28" r="5.5" fill="#8fe468" stroke="#12230a" strokeWidth="1.6" />
                </svg>
                <h3 className="display">Back-test</h3>
                <p>Growth of $1 and the worst fall over 1, 2, 4 and 8 years.</p>
              </article>

              <article className="qcard reveal">
                <span className="qnum">05</span>
                <svg className="qviz" viewBox="0 0 160 90" aria-hidden="true">
                  <rect x="6" y="12" width="48" height="16" rx="8" fill="#8fe468" />
                  <rect x="42" y="38" width="64" height="16" rx="8" fill="#12230a" />
                  <rect x="94" y="64" width="58" height="16" rx="8" fill="#8fe468" />
                </svg>
                <h3 className="display">What drives the gain</h3>
                <p>The age 90 advantage split by action, and what would flip it.</p>
              </article>
            </div>
          </div>
        </section>

        {/* ============ HOW IT WORKS ============ */}
        <section className="how" id="how">
          <div className="wrap">
            <p className="eyebrow reveal">How it works</p>
            <h2 className="display sec-title reveal">
              Three engines,
              <br />
              one verdict
            </h2>
            <ol className="flow reveal" aria-label="Steps">
              <li>
                <Link href="/client/">
                  <b>1</b>Client<span>Age, retirement date, income need, tax</span>
                </Link>
              </li>
              <li>
                <Link href="/portfolio/">
                  <b>2</b>Current portfolio<span>Holdings, accounts, cost basis, fees</span>
                </Link>
              </li>
              <li>
                <Link href="/proposals/">
                  <b>3</b>Proposed portfolio<span>What the switch sells, buys and converts</span>
                </Link>
              </li>
              <li>
                <Link href="/analysis-example/">
                  <b>4</b>Analysis<span>The verdict and the five panels behind it</span>
                </Link>
              </li>
            </ol>

            <div className="engines">
              <article className="engine reveal">
                <span className="qnum">01</span>
                <h3 className="display">Optimiser and transition</h3>
                <p>
                  Loads ten years of returns, checks the persona and portfolio, then searches for a
                  lower-cost mix and prices every tax lot, surrender charge and trade.
                </p>
              </article>
              <article className="engine reveal">
                <span className="qnum">02</span>
                <h3 className="display">Retirement projection</h3>
                <p>
                  Runs a thousand market paths per portfolio with yearly tax on withdrawals, Social
                  Security from 67 and the client&rsquo;s after-tax income need.
                </p>
              </article>
              <article className="engine reveal">
                <span className="qnum">03</span>
                <h3 className="display">Comparison and verdict</h3>
                <p>
                  Back-tests each strategy on the same history, then picks the one with the best mix
                  of money lasting, wealth left and worst fall. It only recommends a switch when the
                  gain is material.
                </p>
              </article>
            </div>
          </div>
        </section>

        {/* ============ CTA ============ */}
        <section className="cta" id="cta">
          <h2 className="display cta-title reveal">
            Run it for
            <br />
            your client
          </h2>
          <Link className="pill pill-dark pill-lg reveal" href="/client/">
            Start an analysis <span aria-hidden="true">&rarr;</span>
          </Link>
          {/* The closing section asks for one thing. The sample is still a
              click away from the header and the hero; offering it again here,
              under the words "run it for your client", only competes with the
              action this section exists to ask for. */}
        </section>
      </main>

      {/* ============ FOOTER ============ */}
      <footer className="foot" id="footnotes">
        <div className="wrap foot-grid">
          <div>
            <h4>History is evidence, not a guarantee</h4>
            <p>
              Back-tests use Mar 2017 to Oct 2026. One mostly rising decade favors a growth
              portfolio.
            </p>
          </div>
          <div>
            <h4>Synthetic data</h4>
            <p>
              The sample client and every number here come from a seeded sample simulation, labelled as
              synthetic.
            </p>
          </div>
          <div>
            <h4>Disclosures</h4>
            <p>
              Built by Team TOKOS (5709) for the Inter IIT Tech Meet 15.0 problem statement,
              LPL Financial &middot; Advisor Investment Transition. AI-assisted build, disclosed
              in the README. Not investment advice.
            </p>
          </div>
        </div>
      </footer>
    </div>
  );
}

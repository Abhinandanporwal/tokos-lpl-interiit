"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { BrandMark } from "@/components/BrandMark";

/* Product name -- the single source of truth, for the app and the documents
 * alike. It was spelled three different ways across four files, so the
 * client proposal, the analyst screen and the browser tab each carried a
 * different name; importing from here is what stops that happening again.
 *
 * τόκος is the Greek for interest -- what money earns over time, which is
 * the thing this whole pipeline is arguing about. It appears beside the
 * Latin form where there is room for it, and never on its own: a reader who
 * cannot place the script should still be able to say the name. */
export const BRAND = "Tokos";
export const BRAND_GREEK = "τόκος";
export const BRAND_FULL = `${BRAND} (${BRAND_GREEK})`;
export const BRAND_SUB = "Tax-aware portfolio analysis";

export type StepState = "done" | "now" | "todo";

export interface Step {
  n: string;
  label: string;
  sub: string;
  href: string;
  state: StepState;
}

/* ---------------------------------------------------------------------------
   Shell.

   A narrow navy rail holds the mark and nothing else; the four steps run
   horizontally across the top of the content. That ordering is the point: an
   analysis is a sequence, and a horizontal stepper says "four stages, you are
   on the first" in a way a vertical list of links never does. It also returns
   the ~170px the old sidebar spent on step captions to the tables, which are
   the widest thing on every page after this one.

   Same rules as before inside the content: no cards, no shadows, no gradient.
   Structure comes from full-bleed hairlines, the serif, and whitespace.
--------------------------------------------------------------------------- */

export function Shell({
  steps,
  aside,
  children,
}: {
  steps: Step[];
  aside?: ReactNode;
  children: ReactNode;
}) {
  // WEB-48. An 84px rail plus a 46px-padded column overflowed a 390px screen
  // (the profile page measured 858px wide). The rail is hidden on a phone and
  // the padding shrinks, so nothing scrolls sideways.
  return (
    <div className="grid min-h-full grid-cols-[0px_1fr] sm:grid-cols-[84px_1fr]">
      {/* The rail. Deliberately almost empty -- it is an anchor and a way back,
          not a place to put things. */}
      {/* The gradient lives on the grid cell, which stretches to the full
          document height; the sticky viewport-height box is nested inside it.
          With `h-screen` on the cell itself the rail simply stopped one
          screen down and the page grew a pale stripe beside it. */}
      <nav
        className="no-print hidden text-[var(--nav-ink)] sm:block"
        style={{ background: "var(--nav-gradient)" }}
      >
        <div className="sticky top-0 flex h-screen flex-col items-center justify-between py-6">
          <Link
            href="/"
            aria-label={`${BRAND}: start again`}
            className="no-underline"
          >
            <BrandMark tone="light" height={26} />
          </Link>
          <Link
            href="/help"
            aria-label="Help"
            className="flex h-8 w-8 items-center justify-center rounded-full border
                       border-[var(--nav-line)] text-[13px] text-[var(--nav-muted)]
                       no-underline transition-colors hover:border-[var(--nav-accent)]
                       hover:text-[var(--nav-accent)]"
          >
            ?
          </Link>
        </div>
      </nav>

      <div className="relative min-w-0">
        {/* A single oversized mark, bled off the corner. The only ornament on
            the page, and it sits where no content ever goes. */}
        <span
          aria-hidden
          className="display pointer-events-none absolute right-[20px] top-[-12px]
                     select-none text-[92px] leading-none text-[var(--accent)]
                     opacity-[0.17]"
        >
          N
        </span>

        {/* The header reserves the corner the mark occupies, rather than
            letting "Help" slide underneath it. */}
        <header className="no-print pl-4 pr-4 pt-[26px] sm:pl-[46px] sm:pr-[108px]">
          <div className="flex items-baseline gap-6 border-b border-[var(--rule-2)] pb-[14px]">
            <Link
              href="/"
              className="no-underline"
            >
              <BrandMark variant="lockup" height={24} />
            </Link>
            <span className="flex-1" />
            {/* WEB-47. "All analyses" opened /analysis/ with no run, which
                shows "No run selected", and Help 404'd. There is no run list
                to link to -- runs live on the server by id -- so both are
                gone rather than left as dead ends. */}
            <Link
              href="/client/"
              className="text-[13.5px] text-[var(--ink-2)] no-underline hover:text-[var(--accent)]"
            >
              New analysis
            </Link>
          </div>

          <Stepper steps={steps} />
        </header>

        <main className="max-w-[1180px] overflow-x-auto px-4 pb-24 pt-[6px] sm:px-[46px]">{children}</main>

        {aside && (
          <div className="no-print mx-[46px] mb-16 border-t border-[var(--rule-2)] pt-5">
            {aside}
          </div>
        )}
      </div>
    </div>
  );
}

/** The four stages, left to right, joined by a rule. */
function Stepper({ steps }: { steps: Step[] }) {
  return (
    <ol className="m-0 flex list-none items-center gap-0 p-0 pt-[18px]">
      {steps.map((s, i) => {
        const now = s.state === "now";
        const done = s.state === "done";
        return (
          <li key={s.n} className="flex min-w-0 items-center">
            <Link
              href={s.href}
              title={s.sub}
              className={`flex items-baseline gap-[9px] border-b-2 pb-[11px] no-underline
                          transition-colors ${
                            now
                              ? "border-[var(--accent)]"
                              : "border-transparent hover:border-[var(--rule-2)]"
                          }`}
            >
              <span
                className={`num text-[14px] ${
                  now
                    ? "font-bold text-[var(--ink)]"
                    : done
                      ? "font-semibold text-[var(--accent)]"
                      : "text-[var(--faint)]"
                }`}
              >
                {s.n}
              </span>
              <span
                className={`truncate text-[15px] ${
                  now
                    ? "font-semibold text-[var(--ink)]"
                    : done
                      ? "text-[var(--ink-2)]"
                      : "text-[var(--muted)]"
                }`}
              >
                {s.label}
              </span>
            </Link>
            {i < steps.length - 1 && (
              <span
                aria-hidden
                className={`mx-[18px] mb-[11px] h-px w-[74px] flex-none ${
                  done ? "bg-[var(--accent-line)]" : "bg-[var(--rule-2)]"
                }`}
              />
            )}
          </li>
        );
      })}
    </ol>
  );
}

/** A rule-terminated block beneath the content. Not a card. */
export function NavCard({
  title,
  children,
}: {
  title: string;
  children: ReactNode;
}) {
  return (
    <div>
      <div className="mb-3 flex items-baseline gap-3">
        <span className="text-[10px] font-bold uppercase tracking-[0.18em] text-[var(--muted)]">
          {title}
        </span>
        <span className="h-px flex-1 bg-[var(--rule)]" />
      </div>
      <div className="flex flex-wrap gap-x-12 gap-y-1">{children}</div>
    </div>
  );
}

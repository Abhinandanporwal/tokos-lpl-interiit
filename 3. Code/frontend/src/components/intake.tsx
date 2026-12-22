"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import type { ReactNode } from "react";
import { BRAND } from "./Shell";
import { BrandMarkSwap } from "@/components/BrandMark";
import { memClearAll } from "@/lib/mem";

/* ---------------------------------------------------------------------------
   The intake design system.

   One place for the pieces the three input screens share -- the stepper, the
   hero, the panels, the fields, the snapshot and the action bar -- so the
   client, the current portfolio and the proposal cannot drift apart as they
   did before, where each page styled its own inputs.

   Tokens are the reference's own (base.css): forest greens, lime, paper. They
   live here rather than in globals.css because only these screens use them --
   the analysis page and the proposal document keep their own identities, and
   making all three share one palette is a decision for later, not a side
   effect of restyling a form.
--------------------------------------------------------------------------- */

/* Tokens as CSS variables, not hex, so a theme swap is one attribute on
 * <html> rather than a re-render of every inline style. The values are the
 * reference's own (dashboard.css, :root and [data-theme="dark"]).
 *
 * They are scoped to `.wp-intake`: the analysis page and the proposal
 * document have their own identities and are not designed for a dark
 * surface, so a toggle here must not reach them. */
export const T = {
  paper: "var(--wp-bg)",
  card: "var(--wp-surface)",
  surface2: "var(--wp-surface-2)",
  surface3: "var(--wp-surface-3)",
  ink: "var(--wp-text)",
  muted: "var(--wp-muted)",
  line: "var(--wp-line)",
  chip: "var(--wp-chip)",
  barGlass: "var(--wp-bar-glass)",
  segOnBg: "var(--wp-seg-on-bg)",
  segOnFg: "var(--wp-seg-on-fg)",
  // The greens do not change between modes: they are the brand, and the
  // forest cards are dark surfaces in both.
  forest950: "#0f2206",
  forest900: "#152d09",
  lime: "#8fe468",
  limeBright: "#9bef6f",
  bad: "var(--wp-bad)",
  warn: "var(--wp-warn)",
  ok: "var(--wp-ok)",
  // Callout grounds, from the reference's own set. A note on these screens is
  // a tinted rounded block, never a left rule in the margin.
  goodBg: "var(--wp-good-bg)",
  badBg: "var(--wp-bad-bg)",
  warnBg: "var(--wp-warn-bg)",
  warnFg: "var(--wp-warn-fg)",
  // A panel is lifted by a shadow, not outlined by a border. Copying the
  // border instead of the shadow is what made the first pass read as a
  // wireframe of the reference rather than the reference.
  shadow: "var(--wp-shadow)",
};

export const FONT = `"Inter Tight", Inter, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif`;

/* ---- the page frame ---------------------------------------------------- */

export function IntakeShell({ step, children }: { step: 1 | 2 | 3 | 4; children: ReactNode }) {
  return (
    <div className="wp-intake" style={{
      background: T.paper, color: T.ink, minHeight: "100vh", fontFamily: FONT,
      transition: "background .4s, color .4s",
    }}>
      <IntakeStyle />
      <Topbar step={step} />
      {/* 140px of bottom padding used to be here, reserved so the floating
          action bar could not cover the last panel. The bar sits in the flow
          at the end of the page now, so the page needs only a little room
          under it. */}
      <main style={{ width: "min(1180px, 100% - 48px)", margin: "0 auto", padding: "8px 0 40px" }}>
        {children}
      </main>
    </div>
  );
}

const STEPS = [
  { n: 1, label: "Client", href: "/client/" },
  { n: 2, label: "Current portfolio", href: "/portfolio/" },
  { n: 3, label: "Proposed portfolio", href: "/proposals/" },
  { n: 4, label: "Analysis", href: "/analysis/" },
];

function Topbar({ step }: { step: number }) {
  return (
    <header style={{
      position: "sticky", top: 0, zIndex: 30, display: "flex", alignItems: "center",
      gap: 16, height: 58, padding: "0 24px", background: T.barGlass,
      backdropFilter: "blur(12px)", borderBottom: `1px solid ${T.line}`,
    }}>
      {/* The logo opens About, here and in the dashboard's top bar. Home is
          the landing page, which an adviser mid-intake has no reason to want;
          what the mark is actually asked is "what is this thing". */}
      <Link href="/about/" aria-label="Tokos: about" style={{
        display: "inline-flex", alignItems: "center", gap: 8, textDecoration: "none",
        color: T.ink, fontWeight: 800, letterSpacing: ".02em", fontSize: 15, flex: "none",
      }}>
        <BrandMarkSwap variant="lockup" height={22} />
      </Link>

      <nav style={{ display: "flex", alignItems: "center", gap: 4, flex: 1, justifyContent: "center", minWidth: 0 }}>
        {STEPS.map((s, i) => {
          const done = s.n < step, on = s.n === step;
          // A step ahead of the current one is not a link: the pages depend on
          // one another, and jumping to the proposal before a portfolio
          // exists lands on an empty screen with no way to say why.
          const Tag = (s.n <= step ? Link : "span") as React.ElementType;
          return (
            <span key={s.n} style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
              {i > 0 && <i style={{ width: 18, height: 1, background: T.line, flex: "none" }} />}
              <Tag
                {...(s.n <= step ? { href: s.href } : {})}
                style={{
                  display: "inline-flex", alignItems: "center", gap: 8, height: 32,
                  padding: "0 14px 0 6px", borderRadius: 999, fontSize: 12, fontWeight: 600,
                  textDecoration: "none", whiteSpace: "nowrap",
                  background: on ? T.segOnBg : "transparent",
                  color: on ? T.segOnFg : T.muted,
                  opacity: s.n > step ? .55 : 1,
                }}
              >
                <b style={{
                  width: 20, height: 20, borderRadius: "50%", display: "grid", placeItems: "center",
                  flex: "none", fontSize: 10.5, fontWeight: 700,
                  background: done || on ? T.lime : T.chip,
                  color: done || on ? "#10200a" : T.muted,
                }}>{done ? "✓" : s.n}</b>
                {s.label}
              </Tag>
            </span>
          );
        })}
      </nav>
      <StartAgain />
      <ThemeToggle />
    </header>
  );
}

/* The client's details now persist in this browser until they are cleared,
   which is what makes steps 1-3 survive a reload. That needs a deliberate way
   out: without it there is no way to begin a second client, and a shared
   machine keeps the first one's data indefinitely. Confirmed, because it
   throws away real work. */
function StartAgain() {
  return (
    <button
      type="button"
      title="Clear the saved client, portfolio and proposals from this browser"
      onClick={() => {
        const ok = window.confirm(
          "Clear the saved client, portfolio and proposals from this browser?"
          + " This cannot be undone.",
        );
        if (!ok) return;
        memClearAll();
        window.location.href = "/client/";
      }}
      style={{
        height: 30, padding: "0 12px", borderRadius: 999, flex: "none",
        border: `1px solid ${T.line}`, background: "transparent",
        color: T.muted, fontSize: 12, fontWeight: 600, cursor: "pointer",
        whiteSpace: "nowrap",
      }}
    >
      Start again
    </button>
  );
}

/* ---- hero -------------------------------------------------------------- */

export function Hero({ step, chip, title, lede, side }: {
  step: string; chip: string; title: ReactNode; lede: ReactNode; side?: ReactNode;
}) {
  return (
    <section style={{
      marginTop: 8, borderRadius: 34, padding: "clamp(24px,4vw,44px)",
      display: "grid", gridTemplateColumns: "minmax(0,1.25fr) minmax(0,1fr)",
      gap: "clamp(20px,3vw,44px)", alignItems: "end", color: "#fff",
      position: "relative", overflow: "hidden",
      background: "radial-gradient(70% 90% at 92% 100%, rgba(120,200,70,.22), rgba(120,200,70,0) 60%), linear-gradient(135deg, #234a10 0%, #17330a 55%, #112808 100%)",
      boxShadow: "0 30px 60px -34px rgba(17,40,8,.8)",
    }}>
      <div>
        <div style={{ display: "flex", gap: 8, marginBottom: 18 }}>
          <Chip tone="plain">{step}</Chip>
          <Chip tone="soft">{chip}</Chip>
        </div>
        <h1 style={{
          margin: 0, fontSize: "clamp(40px,5vw,74px)", color: T.lime,
          letterSpacing: "-.03em", lineHeight: .93, fontWeight: 850, textTransform: "uppercase",
        }}>{title}</h1>
        <p style={{
          marginTop: 18, marginBottom: 0, fontSize: "clamp(14px,1.25vw,17px)",
          lineHeight: 1.45, fontWeight: 500, maxWidth: "36em", color: "#eef8e6",
        }}>{lede}</p>
      </div>
      <div style={{ display: "grid", gap: 10 }}>{side}</div>
    </section>
  );
}

function Chip({ children, tone }: { children: ReactNode; tone: "plain" | "soft" }) {
  return (
    <span style={{
      display: "inline-flex", alignItems: "center", height: 24, padding: "0 11px",
      borderRadius: 999, fontSize: 10, fontWeight: 600, letterSpacing: ".14em",
      textTransform: "uppercase",
      background: tone === "soft" ? "rgba(255,255,255,.09)" : "transparent",
      color: tone === "soft" ? "#eef8e6" : T.lime,
      paddingLeft: tone === "plain" ? 0 : 11,
    }}>{children}</span>
  );
}

/** The "prefilled with the sample client" note that sits beside the title. */
export function HeroNote({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <div style={{
      display: "flex", alignItems: "center", gap: 12, padding: "14px 16px", borderRadius: 20,
      background: "rgba(255,255,255,.06)", border: "1px solid rgba(255,255,255,.08)",
      fontSize: 12, lineHeight: 1.45, color: "rgba(238,248,230,.82)",
    }}>
      <p style={{ flex: 1, margin: 0 }}>{children}</p>
      {action}
    </div>
  );
}

export function GhostButton({ children, onClick }: { children: ReactNode; onClick?: () => void }) {
  return (
    <button type="button" onClick={onClick} style={{
      display: "inline-flex", alignItems: "center", gap: 6, height: 30, padding: "0 13px",
      borderRadius: 999, flex: "none", border: 0, cursor: "pointer",
      background: "rgba(143,228,104,.14)", color: T.lime, fontSize: 11.5, fontWeight: 700,
    }}>{children}</button>
  );
}

/* ---- layout ------------------------------------------------------------ */

export function Grid({ children, stack }: { children: ReactNode; stack?: boolean }) {
  return (
    <div style={{
      marginTop: 16, display: "grid", alignItems: "start", gap: 16,
      gridTemplateColumns: stack ? "1fr" : "minmax(0,1.6fr) minmax(300px,1fr)",
    }}>{children}</div>
  );
}

export const Col = ({ children }: { children: ReactNode }) => (
  <div style={{ display: "grid", gap: 16, minWidth: 0 }}>{children}</div>
);

export const Aside = ({ children }: { children: ReactNode }) => (
  <div style={{ position: "sticky", top: 78, display: "grid", gap: 16 }}>{children}</div>
);

/** The reference's `.panel`: a 30px white card lifted by a shadow, with the
 *  section number above a display-weight title. Not a bordered box -- the
 *  reference draws no 1px outline anywhere on these screens, and the border
 *  was what made a page of them read as a grid of boxes. */
export const PANEL: React.CSSProperties = {
  background: T.card, borderRadius: 30, boxShadow: T.shadow,
  padding: "26px clamp(20px,2.6vw,34px) 30px", minWidth: 0,
};

export function Panel({ n, title, sub, right, children }: {
  n?: string; title: string; sub?: ReactNode; right?: ReactNode; children: ReactNode;
}) {
  return (
    <section style={{
      ...PANEL,
      // Some blocks inside these pages (the dark `Band`) use negative margins
      // to run full-bleed in the old full-width layout. Inside a card that
      // made them spill over the rounded corners; clipping at the card turns
      // the bleed into a band within it, which is what it is meant to be.
      overflow: "hidden",
    }}>
      <div style={{ display: "flex", alignItems: "baseline", justifyContent: "space-between", gap: 12 }}>
        <div style={{ minWidth: 0 }}>
          {n && <div style={{ fontSize: 10.5, fontWeight: 600, color: T.muted, letterSpacing: ".04em" }}>{n}</div>}
          <h2 style={{
            margin: "8px 0 0", fontSize: "clamp(26px,2.9vw,38px)", fontWeight: 850,
            letterSpacing: "-.02em", textTransform: "uppercase", lineHeight: .93,
          }}>{title}</h2>
          {sub && <p style={{ margin: "10px 0 0", fontSize: 12.5, lineHeight: 1.5, color: T.muted, maxWidth: "52ch" }}>{sub}</p>}
        </div>
        {right}
      </div>
      {/* The heading block and the content need separating: without this the
          first child (a persona strip, a source picker, a field row) sat on
          top of the sub-text. */}
      <div style={{ marginTop: 18 }}>{children}</div>
    </section>
  );
}

/* ---- notes ------------------------------------------------------------- */

/** A finding, in the reference's language: a tinted rounded block.
 *
 *  It replaces the editorial callout -- a coloured rule in the left margin --
 *  which is the right gesture on a page built from hairlines and the wrong
 *  one on a page built from rounded surfaces. What it says is unchanged;
 *  these blocks carry the engine's own rejections and have to stay legible,
 *  so the tint is the reference's `--warn-bg` and `--bad-bg` rather than a
 *  wash of the accent. */
export function Callout({ tone, title, children }: {
  tone: "bad" | "warn"; title: ReactNode; children: ReactNode;
}) {
  const bad = tone === "bad";
  return (
    <div style={{
      marginTop: 18, padding: "14px 18px", borderRadius: 20,
      background: bad ? T.badBg : T.warnBg,
      color: bad ? T.bad : T.warnFg,
    }}>
      <div style={{ fontSize: 12.5, fontWeight: 700 }}>{title}</div>
      <div style={{ marginTop: 6, fontSize: 11.5, lineHeight: 1.5, opacity: .92 }}>{children}</div>
    </div>
  );
}

/** One figure in a `kv` tile -- the reference's unit for a derived number. */
export function Tile({ k, v, span, tone }: {
  k: ReactNode; v: ReactNode; span?: boolean; tone?: "ok" | "warn" | "bad";
}) {
  return (
    <div style={{
      background: tone === "ok" ? T.goodBg : tone === "warn" ? T.warnBg
        : tone === "bad" ? T.badBg : T.surface2,
      color: tone === "warn" ? T.warnFg : tone === "bad" ? T.bad : undefined,
      borderRadius: 18, padding: "12px 14px", gridColumn: span ? "span 2" : undefined,
    }}>
      <p style={{ margin: 0, fontSize: 10.5, color: tone ? undefined : T.muted, lineHeight: 1.3, opacity: tone ? .75 : 1 }}>{k}</p>
      <p style={{
        margin: "4px 0 0", fontSize: 22, fontWeight: 850, letterSpacing: "-.02em",
        fontVariantNumeric: "tabular-nums", lineHeight: 1.1,
      }}>{v}</p>
    </div>
  );
}

/** The reference's `.tag`: an uppercase pill. Used for a status word that has
 *  to stay a word -- colour alone never carries a state here. */
export function Tag({ tone = "plain", children }: {
  tone?: "plain" | "ok" | "warn" | "bad"; children: ReactNode;
}) {
  const bg = tone === "ok" ? T.goodBg : tone === "warn" ? T.warnBg : tone === "bad" ? T.badBg : T.chip;
  const fg = tone === "warn" ? T.warnFg : tone === "bad" ? T.bad : T.ink;
  return (
    <span style={{
      display: "inline-flex", alignItems: "center", height: 22, padding: "0 10px",
      borderRadius: 999, background: bg, color: fg,
      fontSize: 10, fontWeight: 700, letterSpacing: ".08em", textTransform: "uppercase",
      whiteSpace: "nowrap",
    }}>{children}</span>
  );
}

/** The reference's `.seg`: one choice from a handful of named options.
 *
 *  `aria-pressed` carries the selection rather than a class, so the state is
 *  announced as well as drawn -- the CSS keys off the attribute for the same
 *  reason, which keeps the two from ever disagreeing. */
export function Seg<K extends string>({ value, options, onChange, fill, label }: {
  value: K;
  options: { key: K; label: ReactNode; n?: ReactNode; disabled?: boolean; title?: string }[];
  onChange: (k: K) => void;
  fill?: boolean;
  label: string;
}) {
  return (
    <div className={`wp-seg${fill ? " wp-seg-fill" : ""}`} role="group" aria-label={label}>
      {options.map((o) => (
        <button
          key={o.key}
          type="button"
          aria-pressed={o.key === value}
          disabled={o.disabled}
          title={o.title}
          onClick={() => !o.disabled && onChange(o.key)}
        >
          {o.label}
          {o.n !== undefined && <span className="wp-seg-n">{o.n}</span>}
        </button>
      ))}
    </div>
  );
}

/* ---- fields ------------------------------------------------------------ */

export const Fields = ({ children }: { children: ReactNode }) => (
  <div style={{ marginTop: 20, display: "grid", gridTemplateColumns: "repeat(6, minmax(0,1fr))", gap: 14 }}>
    {children}
  </div>
);

/** One labelled control. `span` is in sixths, matching the reference grid.
 *
 *  `optional` and `hint` are first-class because this form's job is to be
 *  honest about what it does not know: a field left blank is recorded as
 *  unknown, never as zero, and the label has to say so where it is true. */
export function Field({ label, optional, hint, error, span = 3, children }: {
  label: string; optional?: boolean; hint?: ReactNode; error?: string | null;
  span?: 2 | 3 | 4 | 6; children: ReactNode;
}) {
  return (
    <div style={{ display: "grid", gap: 6, gridColumn: `span ${span}`, minWidth: 0 }}>
      <label style={{ fontSize: 11, fontWeight: 600, display: "flex", justifyContent: "space-between", gap: 8 }}>
        <span>{label}</span>
        {optional && <em style={{ fontStyle: "normal", fontWeight: 500, color: T.muted }}>optional</em>}
      </label>
      {children}
      {error
        ? <span style={{ fontSize: 10.5, color: T.bad, fontWeight: 600 }}>{error}</span>
        : hint ? <span style={{ fontSize: 10.5, color: T.muted, lineHeight: 1.4 }}>{hint}</span> : null}
    </div>
  );
}

/** The input shell: a rounded surface that a control, a prefix and a suffix
 *  all sit inside, so "$" and "yrs" read as part of the field rather than as
 *  stray text beside it. */
export function Inp({ pre, suf, bad, children }: {
  pre?: string; suf?: string; bad?: boolean; children: ReactNode;
}) {
  return (
    <div className={`wp-inp${bad ? " wp-bad" : ""}`} style={{
      position: "relative", display: "flex", alignItems: "center", height: 42,
      borderRadius: 14, background: T.surface2,
      boxShadow: bad ? `inset 0 0 0 1.5px ${T.bad}` : undefined,
    }}>
      {pre && <span style={{ flex: "none", fontSize: 12.5, fontWeight: 600, color: T.muted, paddingLeft: 14, marginRight: -10 }}>{pre}</span>}
      {children}
      {suf && <span style={{ flex: "none", fontSize: 12.5, fontWeight: 600, color: T.muted, paddingRight: 14, marginLeft: -8 }}>{suf}</span>}
    </div>
  );
}

/* ---- the snapshot ------------------------------------------------------ */

export function Snapshot({ kicker, name, meta, stats, timeline, note }: {
  kicker: string; name: ReactNode; meta?: ReactNode;
  stats: { k: string; v: ReactNode; wide?: boolean }[];
  timeline?: { from: number; at: number; to: number; label: string };
  note?: ReactNode;
}) {
  return (
    <section style={{
      borderRadius: 28, padding: "22px 24px", color: "#eef8e6",
      background: "linear-gradient(150deg, #1d3d0e 0%, #152d09 60%, #0f2206 100%)",
    }}>
      <div style={{ fontSize: 10.5, fontWeight: 700, letterSpacing: ".12em", textTransform: "uppercase", color: "rgba(238,248,230,.6)" }}>
        {kicker}
      </div>
      <div style={{
        marginTop: 8, fontSize: "clamp(26px,2.6vw,34px)", color: T.lime,
        letterSpacing: "-.02em", fontWeight: 800, lineHeight: 1.05, wordBreak: "break-word",
      }}>{name}</div>
      {meta && <div style={{ marginTop: 6, fontSize: 12, color: "rgba(238,248,230,.75)" }}>{meta}</div>}

      {/* minmax(0,…), not a bare 1fr. A bare `1fr` track has an automatic
          minimum of `auto`, so it cannot shrink below its content's
          max-content width -- and these cells hold unbreakable figures like
          "$2,953,154" at 26px. Two of those force the grid wider than the
          card and the whole page gains a horizontal scrollbar. */}
      <div style={{ marginTop: 18, display: "grid", gridTemplateColumns: "repeat(2, minmax(0,1fr))", gap: 10 }}>
        {stats.map((s) => (
          <div key={s.k} style={{
            background: "rgba(255,255,255,.06)", border: "1px solid rgba(255,255,255,.06)",
            borderRadius: 18, padding: "12px 14px",
            gridColumn: s.wide ? "span 2" : undefined,
          }}>
            <div style={{ fontSize: 10.5, color: "rgba(238,248,230,.68)", lineHeight: 1.3 }}>{s.k}</div>
            <div style={{
              marginTop: 4, fontSize: blank(s.v) ? 15 : 26, fontWeight: blank(s.v) ? 600 : 850,
              letterSpacing: "-.02em", fontVariantNumeric: "tabular-nums", lineHeight: 1.05,
              color: blank(s.v) ? "rgba(238,248,230,.45)" : s.wide ? T.lime : "#f4fbee",
            }}>{blank(s.v) ? "not given yet" : s.v}</div>
          </div>
        ))}
      </div>

      {timeline && (
        <div style={{ marginTop: 18 }}>
          <div style={{ position: "relative", height: 8, borderRadius: 4, background: "rgba(255,255,255,.12)", display: "flex", overflow: "hidden" }}>
            <i style={{
              height: "100%", background: "rgba(255,255,255,.35)",
              width: `${clamp01((timeline.at - timeline.from) / Math.max(1, timeline.to - timeline.from)) * 100}%`,
            }} />
            <i style={{ height: "100%", background: T.lime, flex: 1 }} />
          </div>
          <div style={{ marginTop: 6, display: "flex", justifyContent: "space-between", fontSize: 10, color: "rgba(238,248,230,.6)", fontVariantNumeric: "tabular-nums" }}>
            <span>{timeline.from}</span><span>{timeline.label}</span><span>{timeline.to}</span>
          </div>
        </div>
      )}

      {note && <p style={{ marginTop: 14, marginBottom: 0, fontSize: 10.5, lineHeight: 1.45, color: "rgba(238,248,230,.55)" }}>{note}</p>}
    </section>
  );
}

/** A stat the client has not supplied. Rendered as words, small and muted:
 *  an em-dash at 26px in the accent colour reads as a filled bar. */
const blank = (v: unknown) => v === "—" || v === "" || v === null || v === undefined;

/** Light / dark, as the reference has it: a two-button pill in the top bar.
 *
 *  The choice is written to <html data-theme> and to localStorage, and a
 *  small script in the document head applies it before first paint -- set
 *  from React alone, a dark-mode user gets a white flash on every
 *  navigation. */
function ThemeToggle() {
  const [theme, setTheme] = useState<"light" | "dark">("light");

  useEffect(() => {
    const now = (document.documentElement.getAttribute("data-theme") as "light" | "dark") || "light";
    setTheme(now);
  }, []);

  const pick = (t: "light" | "dark") => {
    setTheme(t);
    document.documentElement.setAttribute("data-theme", t);
    try { localStorage.setItem("wp-theme", t); } catch { /* private mode */ }
  };

  const btn = (t: "light" | "dark", label: string, icon: ReactNode) => (
    <button
      type="button"
      onClick={() => pick(t)}
      aria-label={label}
      aria-pressed={theme === t}
      style={{
        display: "grid", placeItems: "center", width: 28, height: 24, border: 0,
        borderRadius: 999, cursor: "pointer",
        background: theme === t ? T.segOnBg : "transparent",
        color: theme === t ? T.segOnFg : T.muted,
      }}
    >{icon}</button>
  );

  return (
    <div style={{
      display: "inline-flex", padding: 3, gap: 2, background: T.chip,
      borderRadius: 999, flex: "none",
    }} role="group" aria-label="Theme">
      {btn("light", "Light theme",
        <svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" strokeWidth={2.2} strokeLinecap="round">
          <circle cx="12" cy="12" r="4" /><path d="M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
        </svg>)}
      {btn("dark", "Dark theme",
        <svg viewBox="0 0 24 24" width="12" height="12" fill="currentColor">
          <path d="M20.5 14.5A8.5 8.5 0 0 1 9.5 3.5a8.5 8.5 0 1 0 11 11z" />
        </svg>)}
    </div>
  );
}

const clamp01 = (x: number) => (Number.isFinite(x) ? Math.max(0, Math.min(1, x)) : 0);

/* ---- the action bar ---------------------------------------------------- */

export function ActionBar({ status, bad, back, next }: {
  status: ReactNode; bad?: boolean; back?: ReactNode; next?: ReactNode;
}) {
  return (
    // Static, in the normal flow, at the end of the page. It was a floating
    // pill -- first `fixed`, then `sticky` -- and both meant the buttons that
    // end a step were chrome hovering over the page rather than part of it.
    // The last thing on the page IS "what now", so it is written where it
    // happens: after the last panel, scrolled to like anything else. Nothing
    // overlays the content, so the shell reserves no space for it.
    //
    // Still one component rather than three pages' worth of buttons: the
    // status line, the dot and the disabled rules are the same on every step
    // and must stay that way.
    <div style={{
      marginTop: 32, paddingTop: 20, borderTop: `1px solid ${T.line}`,
      display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap",
    }}>
      <div style={{
        flex: 1, minWidth: 220, fontSize: 12, color: T.muted,
        display: "flex", alignItems: "center", gap: 8,
      }}>
        <span style={{
          width: 8, height: 8, borderRadius: "50%", flex: "none",
          background: bad ? T.warn : T.lime,
          boxShadow: `0 0 0 3px ${bad ? "rgba(226,104,45,.2)" : "rgba(143,228,104,.25)"}`,
        }} />
        {status}
      </div>
      {back}
      {next}
    </div>
  );
}

export function BarButton({ kind, href, onClick, disabled, children }: {
  kind: "back" | "next" | "run"; href?: string; onClick?: () => void;
  disabled?: boolean; children: ReactNode;
}) {
  const style: React.CSSProperties = {
    display: "inline-flex", alignItems: "center", justifyContent: "center", gap: 8,
    height: 42, padding: "0 20px", borderRadius: 999, fontSize: 13, fontWeight: 700,
    whiteSpace: "nowrap", textDecoration: "none", border: 0,
    cursor: disabled ? "not-allowed" : "pointer", opacity: disabled ? .45 : 1,
    background: kind === "back" ? T.chip : kind === "run" ? T.lime : T.segOnBg,
    color: kind === "back" ? T.ink : kind === "run" ? "#10200a" : T.segOnFg,
  };
  if (href && !disabled) return <Link href={href} style={style}>{children}</Link>;
  return <button type="button" onClick={onClick} disabled={disabled} style={style}>{children}</button>;
}

/* The few rules that cannot be inline styles: placeholders, focus rings and
   the select arrow all need selectors. */
function IntakeStyle() {
  return (
    <>
      {/* Applied before first paint. Set from React alone, a dark-mode user
          gets a white flash on every navigation. */}
      <script dangerouslySetInnerHTML={{ __html:
        `(function(){try{var t=localStorage.getItem('wp-theme');` +
        `if(!t)t=matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light';` +
        `document.documentElement.setAttribute('data-theme',t);}catch(e){}})();` }} />
      <style>{`
      /* The reference bundles its faces rather than fetching them, and the
         difference is not only offline-safety: Inter Tight is a variable font
         and the design asks for weight 850. Served as the discrete Google
         weights that request silently became 800, so every display figure on
         these screens was a step lighter than the reference's. */
      @font-face {
        font-family: "Inter Tight";
        src: url("/fonts/inter-tight-latin-wght-normal.woff2") format("woff2");
        font-weight: 100 900; font-style: normal; font-display: swap;
      }
      @font-face {
        font-family: "JetBrains Mono";
        src: url("/fonts/jetbrains-mono-latin-400-normal.woff2") format("woff2");
        font-weight: 400; font-display: swap;
      }
      @font-face {
        font-family: "JetBrains Mono";
        src: url("/fonts/jetbrains-mono-latin-500-normal.woff2") format("woff2");
        font-weight: 500; font-display: swap;
      }

      /* The reference's own token sets (dashboard.css), scoped to the intake
         screens so the analysis page and the proposal document keep theirs. */
      .wp-intake {
        --wp-bg: #f2f4ef;
        --wp-surface: #ffffff;
        --wp-surface-2: #ecefe9;
        --wp-surface-3: #e4e8e0;
        --wp-text: #12230a;
        --wp-muted: #5d6857;
        --wp-line: #e1e5db;
        --wp-chip: #e9ece5;
        --wp-bar-glass: rgba(255,255,255,.82);
        --wp-seg-on-bg: #14290a;
        --wp-seg-on-fg: #8fe468;
        --wp-bad: #d4351c;
        --wp-warn: #e2682d;
        /* The reference only ever uses the lime as a ground or on a dark
           panel; a lime tick on white is unreadable, so the "good" ink is
           the forest the brand already owns. */
        --wp-ok: #2f7a16;
        --wp-good-bg: #dff6cf;
        --wp-bad-bg: #fde0d9;
        --wp-warn-bg: #fdf3c9;
        --wp-warn-fg: #7a5b00;
        --wp-shadow: 0 1px 2px rgba(15,34,6,.04), 0 18px 40px -26px rgba(15,34,6,.28);
      }
      /* The brand on the intake bar. The ink artwork is near-black green and
         disappears against the dark surface, so both tones are stacked and
         cross-faded on the theme attribute -- same mechanism as the landing
         nav and the dashboard bar, no React state. */
      .brand-swap { position: relative; display: block; line-height: 0; }
      .brand-swap img { transition: opacity .3s ease; }
      .brand-swap .bm-light { position: absolute; left: 0; top: 0; opacity: 0; }
      [data-theme="dark"] .brand-swap .bm-ink { opacity: 0; }
      [data-theme="dark"] .brand-swap .bm-light { opacity: 1; }
      @media (prefers-reduced-motion: reduce) {
        .brand-swap img { transition: none; }
      }
      [data-theme="dark"] .wp-intake {
        --wp-bg: #0f110e;
        --wp-surface: #181a17;
        --wp-surface-2: #222521;
        --wp-surface-3: #2b2f2a;
        --wp-text: #f1f5ec;
        --wp-muted: #a3ac9d;
        --wp-line: #2a2e28;
        --wp-chip: #232621;
        --wp-bar-glass: rgba(24,26,23,.86);
        --wp-seg-on-bg: #8fe468;
        --wp-seg-on-fg: #10200a;
        --wp-bad: #ff8a73;
        --wp-warn: #f4a97b;
        --wp-ok: #9bef6f;
        --wp-good-bg: #1e3216;
        --wp-bad-bg: #3d1d16;
        --wp-warn-bg: #3a3212;
        --wp-warn-fg: #f2d472;
        --wp-shadow: 0 1px 0 rgba(255,255,255,.03) inset, 0 18px 40px -26px rgba(0,0,0,.8);
      }

      /* ---- the app's own tokens, re-pointed inside this scope -------------
         These screens are full of small call sites that reach for --faint,
         --ink-2, --accent or --crit directly. Those are the Tokos palette --
         cool navy and teal -- and a single navy "x" or teal link inside a
         forest-green panel is exactly what gives a port away. Rather than
         rewrite every call site, the names are re-pointed here, so the leaf
         markup keeps saying what it means and the scope decides the hue.
         /analysis and the proposal document are outside this scope and are
         untouched.

         Deliberately NOT remapped: --c1..--c5. Those are the CVD-validated
         series colours and the README forbids substituting one; a chart that
         went green here would also break its own legend. */
      .wp-intake {
        --ink: var(--wp-text);
        --ink-2: var(--wp-text);
        --muted: var(--wp-muted);
        --faint: var(--wp-muted);
        --rule: var(--wp-line);
        --rule-2: var(--wp-line);
        --page: var(--wp-bg);
        --surface: var(--wp-surface);
        --surface-2: var(--wp-surface-2);
        --accent: var(--wp-ok);
        --accent-ink: var(--wp-ok);
        --accent-soft: var(--wp-good-bg);
        --accent-line: var(--wp-line);
        --ok: var(--wp-ok);
        --warn: var(--wp-warn);
        --warn-soft: var(--wp-warn-bg);
        --crit: var(--wp-bad);
      }

      /* The reference sets no figure in a monospace face. Its numbers are
         Inter Tight with tabular figures, which is why a total and the prose
         beside it share a colour and a weight rather than looking like output
         from a different program. The .num class is the app's monospace hook and is
         left alone everywhere else -- /analysis and the proposal document are
         built on it. */
      .wp-intake .num {
        font-family: inherit;
        font-variant-numeric: tabular-nums;
        font-feature-settings: normal;
        letter-spacing: -.01em;
      }

      /* The fields live in globals.css and are shared by all three intake
         screens; these are the dark steps for them. */
      /* background-COLOR, not the shorthand: the shorthand resets
         background-image, which is what draws the select's arrow -- every
         dropdown lost its chevron the moment the theme was applied. */
      /* The underline-tab control (Editorial's Seg -- "An amount a year" /
         "A share of the portfolio", "less / same / more"). Its track defaults
         to the light --field and its thumb to white, neither of which was
         themed: on the dark page it read as a bright white slab with the
         selected label invisible on top of it. Only the three tokens change;
         the control's own CSS is shared with light mode. */
      [data-theme="dark"] .wp-intake {
        --field: var(--wp-surface-2);
        --seg-thumb: var(--wp-surface-3);
        --seg-thumb-shadow: 0 0 0 1px rgba(241,245,236,.16), 0 2px 8px rgba(0,0,0,.45);
      }

      .wp-intake .uinput { background-color: var(--wp-surface-2); color: var(--wp-text); }
      .wp-intake .uinput:focus { background-color: var(--wp-surface); box-shadow: inset 0 0 0 1.5px var(--wp-text); }
      .wp-intake .uinput::placeholder { color: var(--wp-muted); }
      [data-theme="dark"] .wp-intake select.uinput {
        background-image:
          linear-gradient(45deg, transparent 50%, var(--wp-muted) 50%),
          linear-gradient(135deg, var(--wp-muted) 50%, transparent 50%);
      }
      [data-theme="dark"] .wp-intake .uinput option { background: #181a17; color: #f1f5ec; }

      /* Text the pages set through the app's own tokens, which do not swap. */
      [data-theme="dark"] .wp-intake [class*="text-[var(--ink)]"],
      [data-theme="dark"] .wp-intake [class*="text-[var(--ink-2)]"] { color: var(--wp-text) !important; }
      [data-theme="dark"] .wp-intake [class*="text-[var(--muted)]"],
      [data-theme="dark"] .wp-intake [class*="text-[var(--faint)]"] { color: var(--wp-muted) !important; }
      [data-theme="dark"] .wp-intake [class*="border-[var(--rule)]"],
      [data-theme="dark"] .wp-intake [class*="border-[var(--rule-2)]"] { border-color: var(--wp-line) !important; }

      .wp-inp:focus-within { box-shadow: inset 0 0 0 1.5px var(--wp-text); background: var(--wp-surface); }
      .wp-inp.wp-bad:focus-within { box-shadow: inset 0 0 0 1.5px var(--wp-bad); }
      .wp-inp input, .wp-inp select, .wp-inp textarea {
        width: 100%; height: 100%; min-width: 0; border: 0; outline: 0; background: transparent;
        color: var(--wp-text); font: inherit; font-size: 13.5px; font-weight: 600; padding: 0 14px;
        font-variant-numeric: tabular-nums;
      }
      .wp-inp input::placeholder, .wp-inp textarea::placeholder { color: var(--wp-muted); font-weight: 500; opacity: .75; }
      .wp-inp select { appearance: none; -webkit-appearance: none; padding-right: 32px; cursor: pointer; }
      .wp-inp textarea { padding: 12px 14px; min-height: 84px; resize: vertical; line-height: 1.5; font-weight: 500; height: auto; }

      /* ---- the holdings table, as the reference draws it ----------------
         A stack of rounded rows rather than a ruled grid: each holding is a
         surface-2 pill, each control inside it a white inset. The markup is
         still a <table> and every field in it is unchanged -- border-separate
         with a row gap gives the pill spacing without restructuring the
         rows, which is what carries the lots. */
      .wp-htable { border-collapse: separate; border-spacing: 0 8px; }
      .wp-htable thead th {
        font-size: 10px; font-weight: 600; letter-spacing: .08em;
        text-transform: uppercase; color: var(--wp-muted);
      }
      .wp-hline > td { background: var(--wp-surface-2); }
      .wp-hline > td:first-child { border-radius: 18px 0 0 18px; padding-left: 14px; }
      .wp-hline > td:last-child { border-radius: 0 18px 18px 0; padding-right: 14px; }
      .wp-hline:hover > td { background: var(--wp-surface-3, var(--wp-chip)); }

      /* The lot rows sit under their holding, quieter and indented. */
      .wp-hlot > td { background: color-mix(in srgb, var(--wp-surface-2) 55%, transparent); }
      .wp-hlot > td:first-child { border-radius: 14px 0 0 14px; padding-left: 26px; }
      .wp-hlot > td:last-child { border-radius: 0 14px 14px 0; padding-right: 14px; }

      /* Controls become the reference's white inset. Applied by element so
         the page's own Mini* components need no change. */
      .wp-hline input, .wp-hline select,
      .wp-hlot input, .wp-hlot select {
        background: var(--wp-surface); border-radius: 12px; height: 34px;
        padding: 0 10px; font-size: 12.5px;
      }
      .wp-hline input:focus, .wp-hline select:focus,
      .wp-hlot input:focus, .wp-hlot select:focus {
        box-shadow: inset 0 0 0 1.5px var(--wp-text); outline: 0;
      }

      .wp-add {
        margin-top: 4px; height: 40px; width: 100%; border-radius: 16px;
        border: 1.5px dashed var(--wp-line); display: inline-flex;
        align-items: center; justify-content: center; gap: 8px;
        font-size: 12px; font-weight: 600; color: var(--wp-muted);
        background: transparent; cursor: pointer; transition: border-color .2s, color .2s;
      }
      .wp-add:hover { border-color: var(--wp-text); color: var(--wp-text); }

      /* ---- the account strip --------------------------------------------
         The reference's holdings list is flat, so it has no equivalent of
         this. The record does: a holding belongs to a wrapper, and the
         wrapper decides how a sale is taxed. It is drawn in the reference's
         own language -- a rounded surface-2 bar with the figure on the right
         -- rather than the hairline rule it used to be, which was the one
         piece of the old page still visible between two Tokos panels. */
      /* One card per account. Without it the strips, fact chips and holding
         pills ran together down the panel at the same weight, so where one
         account ended and the next began was only a 22px gap -- and which
         holdings belonged to which wrapper was a guess. The wrapper decides
         how everything inside it is taxed, so it gets a boundary. */
      .wp-card {
        margin-top: 18px; padding: 14px; border-radius: 26px;
        border: 1.5px solid var(--wp-line); background: var(--wp-surface);
      }
      .wp-card + .wp-card { margin-top: 14px; }
      .wp-card > .wp-acct { margin-top: 0; }
      .wp-card .wp-htable { margin-top: 2px; }
      /* A row of fixed-width controls can out-measure a narrow card. Scroll
         the table rather than let the row pills bleed past its rounded edge. */
      .wp-tscroll { overflow-x: auto; padding-bottom: 2px; }
      .wp-tscroll > .wp-htable { min-width: 640px; }

      .wp-acct {
        display: flex; align-items: center; gap: 10px; flex-wrap: wrap;
        margin-top: 22px; padding: 10px 14px; border-radius: 18px;
        background: var(--wp-surface-2);
      }
      /* A second, quieter header line for terms that belong to the wrapper
         rather than to its identity -- annuity contract fields today. Tucked
         under the main row so that row keeps its shape: name on the left,
         figure on the right. */
      .wp-acct-sub {
        margin-top: 4px; padding-top: 8px; padding-bottom: 8px;
        background: transparent; border-radius: 0;
      }
      .wp-acct select, .wp-acct input {
        background: var(--wp-surface); border-radius: 10px; height: 30px;
        padding: 0 10px; border: 0; outline: 0; color: var(--wp-text);
      }
      .wp-acct select:focus, .wp-acct input:focus {
        box-shadow: inset 0 0 0 1.5px var(--wp-text);
      }
      /* Round, quiet remove control -- the reference never shows a bare
         monospace "x" next to a figure. */
      .icon-x {
        display: inline-flex; align-items: center; justify-content: center;
        width: 26px; height: 26px; flex: none; border: 0; border-radius: 999px;
        background: var(--wp-chip); color: var(--wp-muted);
        font: inherit; font-size: 15px; line-height: 1; cursor: pointer;
        transition: background .15s, color .15s;
      }
      .icon-x:hover { background: var(--wp-bad-bg); color: var(--wp-bad); }

      /* The per-account fact list reads as a row of chips, not as a line of
         monospace keys ruled off from the row above it. */
      /* ---- "why did this fail" disclosure --------------------------------
         A <details> inside a panel that is reporting a refusal. Closed, it is
         one quiet line; open, it shows the arithmetic the refusal came from.
         The marker is drawn here rather than left to the browser, whose
         default triangle sits at a different size and colour in every one. */
      .wp-why > summary {
        list-style: none; cursor: pointer; display: inline-flex; align-items: center; gap: 8px;
        font-size: 12px; font-weight: 700; color: var(--wp-bad, #b4432a);
        padding: 4px 2px; user-select: none;
      }
      .wp-why > summary::-webkit-details-marker { display: none; }
      .wp-why > summary::before {
        content: "›"; display: inline-block; font-size: 15px; line-height: 1;
        transition: transform .22s cubic-bezier(.22,1,.36,1);
      }
      .wp-why[open] > summary::before { transform: rotate(90deg); }
      .wp-why > summary:hover { text-decoration: underline; text-underline-offset: 3px; }
      .wp-why-body {
        margin-top: 8px; padding: 14px 16px; border-radius: 16px;
        background: var(--wp-surface-2); border: 1px solid var(--wp-line);
      }
      .wp-why-line {
        display: flex; align-items: baseline; gap: 10px; padding: 5px 0;
        font-size: 12.5px; color: var(--wp-muted);
      }
      .wp-why-line + .wp-why-line { border-top: 1px solid var(--wp-line); }
      .wp-why-line > b { margin-left: auto; font-variant-numeric: tabular-nums; color: var(--wp-ink); }

      .wp-facts { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; padding: 0 4px; }
      .wp-facts > span {
        padding: 3px 10px; border-radius: 999px; background: var(--wp-chip);
        font-size: 10.5px; color: var(--wp-muted);
      }

      /* ---- the persona strip --------------------------------------------
         Shared with /analysis, so it is restyled here by selector rather than
         edited in Editorial.tsx: the editorial pages still want the rule and
         the serif. */
      .wp-intake .wp-persona {
        margin: 0 0 18px; padding: 14px 16px; border: 0; border-radius: 20px;
        background: var(--wp-surface-2);
      }

      /* ---- buttons -------------------------------------------------------
         One pill per screen, as the action bar has it. The app's square
         .btn is the old identity and is left in place for /analysis. */
      .wp-pill {
        display: inline-flex; align-items: center; justify-content: center; gap: 8px;
        height: 42px; padding: 0 20px; border: 0; border-radius: 999px;
        font: inherit; font-size: 13px; font-weight: 700; white-space: nowrap;
        background: var(--wp-seg-on-bg); color: var(--wp-seg-on-fg); cursor: pointer;
        transition: transform .2s cubic-bezier(.22,.8,.24,1), opacity .2s;
      }
      .wp-pill:hover:not(:disabled) { transform: translateY(-1px); }
      .wp-pill:disabled { opacity: .45; cursor: not-allowed; }
      .wp-pill-quiet { background: var(--wp-chip); color: var(--wp-text); }
      .wp-pill-sm { height: 32px; padding: 0 14px; font-size: 12px; }

      /* ---- segmented control ---------------------------------------------
         The reference's seg: a chip-coloured tray of buttons where the chosen
         one takes the forest/lime pair. Used for a choice between a handful of
         named options -- a row of underlined text links was the old identity
         and read as navigation, not as a control.
         (No backticks in here: this whole block is one template literal.) */
      .wp-seg {
        display: inline-flex; gap: 2px; padding: 3px; border-radius: 999px;
        background: var(--wp-chip); max-width: 100%; overflow-x: auto;
      }
      .wp-seg.wp-seg-fill { display: flex; width: 100%; }
      .wp-seg.wp-seg-fill > button { flex: 1; }
      .wp-seg > button {
        display: inline-flex; align-items: center; justify-content: center; gap: 7px;
        height: 34px; padding: 0 16px; border: 0; border-radius: 999px; background: transparent;
        font: inherit; font-size: 12px; font-weight: 700; color: var(--wp-muted);
        white-space: nowrap; cursor: pointer; transition: background .2s, color .2s;
      }
      .wp-seg > button:hover:not(:disabled) { color: var(--wp-text); }
      .wp-seg > button[aria-pressed="true"] {
        background: var(--wp-seg-on-bg); color: var(--wp-seg-on-fg);
      }
      .wp-seg > button:disabled { opacity: .35; cursor: not-allowed; }
      .wp-seg > button .wp-seg-n {
        font-size: 10.5px; font-weight: 700; opacity: .7; font-variant-numeric: tabular-nums;
      }
    `}</style>
    </>
  );
}

/* ---- the current-portfolio summary ------------------------------------- */

/** The reference's `cur-sum`: three columns across one white panel -- the
 *  total with a mix bar, the mix broken out by asset class, and four figures
 *  about what a sale would have to work around.
 *
 *  A figure the editor does not collect shows an em-dash, as the reference's
 *  own does. Expense ratios are the live case: an uploaded record carries
 *  them but the table does not collect them, so there is nothing to average
 *  and nothing is invented. */
export const MIX = ["#13714C", "#8fe468", "#8ad8d4", "#fbc9e2", "#858a82", "#d9f5c8"];

export function PortfolioSummary({ total, holdings, name, mix, figures, note }: {
  total: number; holdings: number; name?: string;
  mix: { label: string; value: number }[];
  figures: { k: string; v: ReactNode }[];
  note?: ReactNode;
}) {
  const shown = mix.filter((m) => m.value > 0).sort((a, b) => b.value - a.value).slice(0, 6);
  const sum = shown.reduce((t, m) => t + m.value, 0) || 1;
  const money = (v: number) =>
    v >= 1e6 ? `$${(v / 1e6).toFixed(2)}M` : v >= 1e3 ? `$${Math.round(v / 1e3)}K` : `$${Math.round(v)}`;

  return (
    <section style={{
      ...PANEL, display: "grid",
      gridTemplateColumns: "minmax(0,1.1fr) minmax(0,1fr) minmax(0,1.05fr)",
      gap: "clamp(20px,3vw,40px)", alignItems: "start",
    }}>
      <div>
        <p style={{ margin: 0, fontSize: 9.5, fontWeight: 600, letterSpacing: ".14em", textTransform: "uppercase", color: T.muted }}>
          Portfolio today
        </p>
        <p style={{ margin: "10px 0 0", fontSize: "clamp(40px,4.2vw,56px)", fontWeight: 850, letterSpacing: "-.035em", lineHeight: 1, fontVariantNumeric: "tabular-nums" }}>
          {total.toLocaleString("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 })}
        </p>
        <p style={{ margin: "8px 0 0", fontSize: 11.5, color: T.muted }}>
          {holdings} holding{holdings === 1 ? "" : "s"}{name ? ` for ${name}` : ""}
        </p>
        {shown.length > 0 && (
          <div style={{ display: "flex", gap: 3, marginTop: 14 }}>
            {shown.map((m, i) => (
              <div key={m.label} title={`${m.label} ${Math.round((m.value / sum) * 100)}%`} style={{
                flex: m.value, height: 30, borderRadius: 8, background: MIX[i % MIX.length],
                display: "grid", placeItems: "center", fontSize: 10, fontWeight: 700,
                color: i === 0 || i === 4 ? "#fff" : "#10200a", overflow: "hidden",
              }}>
                {(m.value / sum) >= .08 ? `${Math.round((m.value / sum) * 100)}%` : ""}
              </div>
            ))}
          </div>
        )}
      </div>

      <div>
        {shown.length === 0
          ? <p style={{ fontSize: 11.5, color: T.muted, margin: 0 }}>The mix by asset class appears as you add values.</p>
          : shown.map((m, i) => (
            <div key={m.label} style={{
              display: "grid", gridTemplateColumns: "12px minmax(0,1fr) 72px 42px",
              alignItems: "center", gap: 8, padding: "7px 0",
              borderBottom: `1px solid ${T.line}`, fontSize: 11.5,
            }}>
              <i style={{ width: 9, height: 9, borderRadius: 2, background: MIX[i % MIX.length] }} />
              <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{m.label}</span>
              <b style={{ textAlign: "right" }}>{money(m.value)}</b>
              <span style={{ textAlign: "right", color: T.muted }}>{Math.round((m.value / sum) * 100)}%</span>
            </div>
          ))}
      </div>

      <div>
        {/* Same reason as the snapshot stats above: these cells carry full
            dollar figures at 22px, and a bare 1fr cannot shrink under them. */}
        <div style={{ display: "grid", gridTemplateColumns: "repeat(2, minmax(0,1fr))", gap: 10 }}>
          {figures.map((f) => (
            <div key={f.k} style={{ background: T.surface2, borderRadius: 18, padding: "12px 14px" }}>
              <p style={{ margin: 0, fontSize: 10.5, color: T.muted, lineHeight: 1.3 }}>{f.k}</p>
              <p style={{ margin: "4px 0 0", fontSize: 22, fontWeight: 850, letterSpacing: "-.02em", fontVariantNumeric: "tabular-nums" }}>
                {f.v}
              </p>
            </div>
          ))}
        </div>
        {note && <p style={{ margin: "10px 0 0", fontSize: 10.5, color: T.muted, lineHeight: 1.45 }}>{note}</p>}
      </div>
    </section>
  );
}

/** A block of derived figures inside a panel.
 *
 *  Replaces the navy `Band` on the intake screens. That component is built
 *  for the analysis page's dark column and carries a negative margin to run
 *  full-bleed there; dropped into a white card it became a solid blue slab
 *  across the middle of the form. The figures it held are kept -- only the
 *  slab goes. `Band` itself is untouched, because /analysis still wants it. */
export function Inset({ label, note, children }: {
  label: string; note?: string; children: ReactNode;
}) {
  return (
    <div style={{
      marginTop: 22, background: T.surface2, borderRadius: 22, padding: "18px 20px",
    }}>
      <div style={{ display: "flex", alignItems: "baseline", gap: 10, marginBottom: 14 }}>
        <span style={{ fontSize: 9.5, fontWeight: 600, letterSpacing: ".14em", textTransform: "uppercase", color: T.muted }}>
          {label}
        </span>
        <span style={{ flex: 1 }} />
        {note && <span style={{ fontSize: 10, color: T.muted }}>{note}</span>}
      </div>
      {children}
    </div>
  );
}

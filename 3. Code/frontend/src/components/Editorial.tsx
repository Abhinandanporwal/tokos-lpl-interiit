"use client";

import { useState, type ReactNode } from "react";
import Link from "next/link";
import { lab } from "@/lib/labels";
import { boundedDate } from "@/lib/dates";

/* ---------------------------------------------------------------------------
   Editorial primitives.

   No cards. Structure comes from rules and whitespace; inputs are underlines;
   every figure is monospace and tabular.
--------------------------------------------------------------------------- */

/* ---------------------------------------------------------------------------
   Established context.

   Once a step is done its facts stay on screen as a strip rather than
   disappearing -- the page accumulates instead of replacing. Collapsed by
   default; expanding reveals what the engine derived from those facts.
--------------------------------------------------------------------------- */
export function PersonaStrip({
  label = "Client persona",
  id,
  facts,
  derived,
  derivedLabel = "+ what we derived",
  editHref,
  className,
}: {
  label?: string;
  id: string;
  facts: [string, string][];
  derived?: [string, string][];
  derivedLabel?: string;
  /** Where "edit" goes. Omitted = this is the step you are already on. */
  editHref?: string;
  /** A hook for a page that draws the strip differently. The intake screens
   *  pass `wp-persona`, which turns the ruled band into a rounded surface;
   *  the analysis pages pass nothing and keep the rule. */
  className?: string;
}) {
  const [open, setOpen] = useState(false);

  return (
    <div className={className ?? "-mt-[6px] mb-10 border-b border-[var(--rule-2)] pb-[14px]"}>
      <div className="flex items-baseline gap-4">
        <span className="text-[10px] font-bold uppercase tracking-[0.18em] text-[var(--muted)]">
          {label}
        </span>
        <span className="h-px flex-1 bg-[var(--rule)]" />
        <button
          onClick={() => setOpen((o) => !o)}
          className="num text-[11px] font-semibold text-[var(--accent)]"
        >
          {open ? "– collapse" : derivedLabel}
        </button>
        {editHref && (
          <>
            <span className="num text-[11px] text-[var(--faint)]">·</span>
            <Link
              href={editHref}
              className="num text-[11px] font-semibold text-[var(--muted)] no-underline hover:text-[var(--accent)]"
            >
              edit
            </Link>
          </>
        )}
      </div>

      <div className="mt-[14px] flex flex-wrap items-baseline gap-x-9 gap-y-3">
        <span className="num text-[19px] font-bold tracking-[-0.02em]">{id}</span>
        {facts.map(([k, v]) => (
          <span key={k}>
            <span className="num block text-[14px] font-semibold tracking-[-0.015em]">
              {v}
            </span>
            <span className="mt-[2px] block text-[9.5px] uppercase tracking-[0.12em] text-[var(--muted)]">
              {k}
            </span>
          </span>
        ))}
      </div>

      {open && derived && (
        <div className="mt-5 flex flex-wrap gap-x-9 gap-y-3 border-t border-[var(--rule)] pt-4">
          {derived.map(([k, v]) => (
            <span key={k} className="font-mono text-[11px] text-[var(--muted)]">
              <span className="font-semibold text-[var(--ink-2)]">{v}</span> {k}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}

/**
 * Section heading: serif label, a teal rule to the edge, optional note.
 *
 * The rule sits *under* the whole row rather than between the label and the
 * note, so the heading reads as one band across the page. The note keeps its
 * place on the right because several pages use it to state a count -- "5 lots",
 * "200 simulated lives" -- which belongs with the heading it qualifies.
 */
export function Rule({
  label,
  n,
  tight,
}: {
  label: string;
  n?: ReactNode;
  tight?: boolean;
}) {
  return (
    <div
      className={`${tight ? "mt-10" : "mt-16"} mb-6 flex items-end justify-between
                  gap-6 border-b-[1.5px] border-[var(--accent-line)] pb-[7px]`}
    >
      {/* The old heading was CSS-uppercased, so a label written "will it last"
          and one written "Where the money sits" looked identical. The serif
          shows the string as typed, which exposed that inconsistency across
          every page at once -- capitalising the first letter here fixes all of
          them without a copy edit in a dozen files, and the labels are already
          written as sentences. */}
      <h2 className="display m-0 text-[27px] leading-[1.1] first-letter:uppercase">
        {label}
      </h2>
      {n && (
        <span className="pb-[5px] text-[12px] text-[var(--muted)]">{n}</span>
      )}
    </div>
  );
}

export function Row({
  cols,
  top,
  children,
}: {
  cols: string;
  top?: boolean;
  children: ReactNode;
}) {
  return (
    <div
      className={top ? "mt-11 grid gap-x-8 gap-y-9" : "grid gap-x-8 gap-y-9"}
      style={{ gridTemplateColumns: cols }}
    >
      {children}
    </div>
  );
}

/** A labelled field. `path` is the JSON pointer it writes to. */
export function F({
  label,
  path,
  show,
  note,
  warn,
  children,
}: {
  label: string;
  path?: string;
  show?: boolean;
  note?: string;
  warn?: string;
  children: ReactNode;
}) {
  // WEB-49. The caption was a plain <div>, so 40 of 41 inputs on step 1 had
  // no programmatic label: a screen reader announced "edit text" with no idea
  // what it was for. A real <label> wrapping the control names it without any
  // id plumbing, and clicking the caption now focuses the field too.
  return (
    <label className="block">
      <span className="mb-[9px] block text-[11px] leading-[1.3] text-[var(--muted)]">
        {label}
      </span>
      {children}
      {show && path && (
        <span className="mt-[9px] block font-mono text-[10px] leading-[1.3] text-[var(--faint)]">
          {path}
        </span>
      )}
      {/* A note used to be a bare <span> in the same 11px muted type as the
          caption above it, so help text read as another field label. It is
          marked instead -- and the marker, not the colour, is what carries
          the distinction: inside .wp-intake --faint is remapped to --muted,
          so a note tinted one step lighter would look identical.
          Both rows are flex so a wrapping second line aligns under the text
          rather than under the glyph. */}
      {note && (
        <span className="mt-[9px] flex gap-[6px] text-[11px] leading-[1.45] text-[var(--muted)]">
          <span aria-hidden="true" className="flex-none select-none opacity-70">ⓘ</span>
          <span>{note}</span>
        </span>
      )}
      {warn && (
        <span className="mt-[9px] flex gap-[6px] text-[11px] leading-[1.45] text-[var(--warn)]">
          <span aria-hidden="true" className="flex-none select-none">⚠</span>
          <span>{warn}</span>
        </span>
      )}
    </label>
  );
}

/**
 * Select. `group` names the label map in lib/labels.ts -- the option's *value*
 * stays the machine enum, only its text is humanised.
 */
export function Sel({
  options,
  value,
  group,
  onChange,
}: {
  options: string[];
  value?: string;
  group?: string;
  onChange?: (v: string) => void;
}) {
  return (
    <select
      className="uinput cursor-pointer"
      {...(onChange
        ? { value: value ?? "", onChange: (e) => onChange(e.target.value) }
        : { defaultValue: value })}
    >
      {options.map((o) => (
        <option key={o} value={o}>
          {group ? lab(group, o) : o}
        </option>
      ))}
    </select>
  );
}

/* ---------------------------------------------------------------------------
   Typed inputs.

   A bare <input> accepts anything, so a date of birth would take "banana" and
   an age would take "-4". Each control below constrains at the keystroke, and
   the ones that cannot be constrained natively (money) filter on change. The
   Zod schema in lib/ci-schema.ts is the second line of defence, not the first.
--------------------------------------------------------------------------- */

/** Date of birth and similar. Native picker; cannot be typed into freely. */
export function DateIn({
  value, min, max, onChange,
}: { value?: string; min?: string; max?: string; onChange?: (v: string) => void }) {
  return (
    <input
      className="uinput num"
      {...(onChange
        ? boundedDate(value ?? "", onChange, min, max)
        : { type: "date" as const, min, max, defaultValue: value })}
    />
  );
}

/** Integers with a real range -- ages, years. Rejects letters and out-of-range. */
export function NumIn({
  value,
  min,
  max,
  suffix,
  onChange,
}: {
  value?: string;
  min?: number;
  max?: number;
  suffix?: string;
  onChange?: (v: string) => void;
}) {
  return (
    <div className="relative">
      <input
        type="number"
        inputMode="decimal"
        step="0.1"
        min={min}
        max={max}
        className="uinput num"
        {...(onChange
          ? { value: value ?? "", onChange: (e) => onChange(e.target.value) }
          : { defaultValue: value })}
      />
      {suffix && (
        <span className="num pointer-events-none absolute right-[14px] top-1/2 -translate-y-1/2 text-[12.5px] font-semibold text-[var(--muted)]">
          {suffix}
        </span>
      )}
    </div>
  );
}

/** Percent, stored as a number. Step matches the precision the engine uses. */
export function PctIn({
  value, min, max, onChange,
}: { value?: string; min?: number; max?: number; onChange?: (v: string) => void }) {
  return (
    <div className="relative">
      <input
        type="number"
        inputMode="decimal"
        step="0.1"
        min={min}
        max={max}
        className="uinput num pr-[30px]"
        {...(onChange
          ? { value: value ?? "", onChange: (e) => onChange(e.target.value) }
          : { defaultValue: value })}
      />
      <span className="num pointer-events-none absolute right-[14px] top-1/2 -translate-y-1/2 text-[12.5px] font-semibold text-[var(--muted)]">
        %
      </span>
    </div>
  );
}

/**
 * Money. Digits only, grouped with commas as you type.
 * Commas are display; the value sent to the engine is the plain digit string.
 */
export function Mon({
  value,
  placeholder,
  onChange,
}: {
  value?: string;
  placeholder?: string;
  onChange?: (v: string) => void;
}) {
  const [local, setLocal] = useState(value ?? "");
  const raw = onChange ? (value ?? "") : local;
  const shown = raw ? Number(raw).toLocaleString("en-US") : "";

  return (
    <div className="relative">
      <span className="num pointer-events-none absolute left-[14px] top-1/2 -translate-y-1/2 text-[12.5px] font-semibold text-[var(--muted)]">
        $
      </span>
      <input
        className="uinput uinput-money num"
        inputMode="numeric"
        value={shown}
        placeholder={placeholder}
        onChange={(e) => {
          // Digits only; commas are display, the stored value is a plain string.
          const digits = e.target.value.replace(/[^\d]/g, "");
          onChange ? onChange(digits) : setLocal(digits);
        }}
      />
    </div>
  );
}

/** Underline tabs. Used for enums with 2–4 values. */
export function Seg({
  options,
  value,
  onChange,
  group,
}: {
  options: string[];
  value: string;
  onChange: (v: string) => void;
  group?: string;
}) {
  /* One thumb that slides, rather than a white background switching off one
     button and on at another. The old version could only animate colour --
     the selected pill appeared and disappeared instantly -- so the control
     never showed the reader WHICH WAY their choice moved. "less" to "more" is
     a direction, and seeing it travel is the whole point of a segmented
     control over three radio buttons.

     The thumb is one absolutely positioned element measured in slots, so the
     maths holds for two options or five, and the buttons sit above it with
     transparent backgrounds. `gap` is gone: the slots have to tile the track
     exactly or the thumb drifts from the label it is under. */
  const n = options.length || 1;
  const i = options.indexOf(value);
  const slot = `((100% - 8px) / ${n})`;

  return (
    <div
      role="group"
      className="relative flex min-h-[42px] rounded-[14px] bg-[var(--field,#eef0ea)] p-1"
    >
      {/* The thumb's fill is a token, not a literal white. On the dark intake
          theme a white pill is the brightest thing on the page, and the
          selected label -- which is --ink, i.e. near-white there -- vanishes
          into it. The fallbacks are the original light-mode values, so
          nothing outside the dark theme changes. */}
      <span
        aria-hidden="true"
        className="pointer-events-none absolute inset-y-1 rounded-[10px]
                   bg-[var(--seg-thumb,#fff)]
                   shadow-[var(--seg-thumb-shadow,0_1px_2px_rgba(15,34,6,.12))]
                   transition-[left,opacity] duration-300 ease-[cubic-bezier(.22,1,.36,1)]
                   motion-reduce:transition-none"
        style={{
          width: `calc${slot}`,
          left: `calc(${Math.max(i, 0)} * ${slot} + 4px)`,
          // A value outside the options is not "the first one": show no thumb
          // rather than pointing at a choice the client did not make.
          opacity: i < 0 ? 0 : 1,
        }}
      />
      {options.map((o) => (
        <button
          key={o}
          type="button"
          aria-pressed={o === value}
          onClick={() => onChange(o)}
          className={`relative z-10 flex-1 rounded-[10px] px-2 text-[12.5px] font-semibold
            leading-[1.25] text-balance tracking-[-0.01em] transition-colors duration-200
            ${group ? "" : "num"} ${
            o === value ? "text-[var(--ink)]" : "text-[var(--muted)] hover:text-[var(--ink)]"
          }`}
        >
          {group ? lab(group, o) : o}
        </button>
      ))}
    </div>
  );
}

/** Big figure inside the dark band. */
export function D({
  v,
  k,
  warn,
  ok,
  light,
}: {
  v: string;
  k: string;
  warn?: boolean;
  ok?: boolean;
  /** This figure sits on the page, not inside a dark Band. */
  light?: boolean;
}) {
  const value = warn
    ? light
      ? "text-[var(--warn)]"
      : "text-[#e0a94a]"
    : ok
      ? light
        ? "text-[var(--ok)]"
        : "text-[#4ec94e]"
      : light
        ? "text-[var(--ink)]"
        : "text-white";
  return (
    <div>
      <div className={`num text-[30px] font-bold leading-none tracking-[-0.03em] ${value}`}>
        {v}
      </div>
      <div
        className={`mt-[9px] text-[11.5px] leading-[1.4] ${
          light ? "text-[var(--muted)]" : "text-[#93a3c0]"
        }`}
      >
        {k}
      </div>
    </div>
  );
}

/** Full-bleed dark band. Pulls out of the main column's padding. */
export function Band({
  label,
  note,
  children,
}: {
  label: string;
  note?: string;
  children: ReactNode;
}) {
  return (
    // data-band is the hook the print stylesheet uses to turn this into a
    // ruled block instead of a page of solid navy.
    <div
      data-band
      // The negative margin must match the main column's padding, or the band
      // stops short of the edge and reads as a misaligned card.
      className="-mx-[46px] mt-16 bg-[var(--nav)] px-[46px] py-8 text-[var(--nav-ink)]"
    >
      <div className="flex items-baseline gap-4">
        <span className="num text-[11px] font-semibold tracking-[0.2em] text-[var(--nav-accent)]">
          {label}
        </span>
        <span className="h-px flex-1 bg-[var(--nav-line)]" />
        {note && (
          <span className="font-mono text-[11px] text-[var(--nav-muted)]">{note}</span>
        )}
      </div>
      <div className="mt-6">{children}</div>
    </div>
  );
}

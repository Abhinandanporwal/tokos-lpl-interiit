"use client";

import type { ReactNode } from "react";

/* ---------------------------------------------------------------------------
   Form primitives.

   Every field carries the JSON pointer it writes to, so the mapping to
   persona.schema.json 0.9.0 is visible rather than tribal knowledge. Toggle
   them off in the page header once the team has stopped checking.
--------------------------------------------------------------------------- */

export function Field({
  label,
  path,
  hint,
  warn,
  showPaths,
  children,
}: {
  label: string;
  path?: string;
  hint?: ReactNode;
  warn?: boolean;
  showPaths?: boolean;
  children: ReactNode;
}) {
  return (
    <div>
      <label className="mb-[5px] block text-[10px] font-bold uppercase tracking-[0.08em] text-[var(--muted)]">
        {label}
      </label>
      {children}
      {showPaths && path && (
        <div className="mt-[5px] font-mono text-[10px] text-[var(--faint)]">
          {path}
        </div>
      )}
      {hint && (
        <div
          className={`mt-[5px] text-[11px] leading-[1.4] ${
            warn ? "text-[var(--warn)]" : "text-[var(--muted)]"
          }`}
        >
          {hint}
        </div>
      )}
    </div>
  );
}

const control =
  "w-full rounded-[8px] border border-[var(--rule-2)] bg-[var(--surface)] px-[11px] py-[9px] text-[14px] text-[var(--ink)] tabular-nums outline-none focus:border-[var(--accent)] focus:ring-[3px] focus:ring-[rgba(42,120,214,0.13)]";

export function Text({
  value,
  placeholder,
}: {
  value?: string;
  placeholder?: string;
}) {
  return (
    <input className={control} defaultValue={value} placeholder={placeholder} />
  );
}

/** Money input with the currency sign set lighter than the digits. */
export function Money({
  value,
  placeholder = "0",
}: {
  value?: string;
  placeholder?: string;
}) {
  return (
    <div className="relative">
      <span className="pointer-events-none absolute left-[11px] top-1/2 -translate-y-1/2 text-[14px] text-[var(--faint)]">
        $
      </span>
      <input
        className={`${control} pl-[23px]`}
        defaultValue={value}
        placeholder={placeholder}
      />
    </div>
  );
}

export function Select({
  options,
  value,
}: {
  options: string[];
  value?: string;
}) {
  return (
    <select className={control} defaultValue={value}>
      {options.map((o) => (
        <option key={o}>{o}</option>
      ))}
    </select>
  );
}

export function Segmented({
  options,
  value,
  onChange,
}: {
  options: string[];
  value: string;
  onChange: (v: string) => void;
}) {
  return (
    <div className="flex gap-[3px] rounded-[9px] bg-[#f1f0ec] p-[3px]">
      {options.map((o) => (
        <button
          key={o}
          type="button"
          onClick={() => onChange(o)}
          className={`flex-1 rounded-[7px] py-2 text-[13px] font-semibold transition-colors ${
            o === value
              ? "bg-[var(--surface)] text-[var(--ink)] shadow-[0_1px_2px_rgba(11,11,11,0.09)]"
              : "text-[var(--ink-2)]"
          }`}
        >
          {o}
        </button>
      ))}
    </div>
  );
}

export function Check({
  label,
  on,
  onToggle,
}: {
  label: string;
  on: boolean;
  onToggle: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onToggle}
      className={`flex items-center gap-[9px] rounded-[9px] border px-[11px] py-[9px] text-left text-[12.5px] transition-colors ${
        on
          ? "border-[#bcd6f5] bg-[var(--accent-soft)] font-semibold text-[#1c5cab]"
          : "border-[var(--rule-2)] bg-[var(--surface)] text-[var(--ink-2)]"
      }`}
    >
      <span
        className={`flex h-[15px] w-[15px] flex-none items-center justify-center rounded-[4px] border text-[9px] font-bold ${
          on
            ? "border-[var(--accent)] bg-[var(--accent)] text-white"
            : "border-[var(--rule-2)] text-transparent"
        }`}
      >
        ✓
      </span>
      {label}
    </button>
  );
}

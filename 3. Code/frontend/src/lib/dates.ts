import type { ChangeEvent, FocusEvent } from "react";

/* ---------------------------------------------------------------------------
   Date bounds for the intake forms.

   ISO yyyy-mm-dd strings compare correctly with < and >, so no Date objects
   are needed to range-check one.
--------------------------------------------------------------------------- */

/** Today, local. `toISOString()` alone would give UTC -- a different day for
 *  most of the world for part of every day, which would reject a DOB typed
 *  this morning. */
export function today(): string {
  const d = new Date();
  return new Date(d.getTime() - d.getTimezoneOffset() * 60_000).toISOString().slice(0, 10);
}

/** The floor for a date of birth: nobody alive is older than this. */
export function oldestPlausibleBirth(): string {
  return `${Number(today().slice(0, 4)) - 120}-01-01`;
}

/** No security was bought before this. */
export const EARLIEST_LOT = "1900-01-01";

/**
 * Hold a date inside its bounds.
 *
 * `min`/`max` only constrain the picker's own controls -- a date typed or
 * pasted into the field still reaches the handler, so the bound has to be
 * applied again here or a future acquisition date gets in.
 */
export function clampDate(v: string, min?: string, max?: string): string {
  if (!v) return v;
  if (max && v > max) return max;
  if (min && v < min) return min;
  return v;
}

/**
 * Props for a bounded <input type="date">.
 *
 * The bound is applied on blur and never on change. Chrome reports a complete
 * date on every keystroke inside the year segment, so typing "2024" arrives as
 * 0002 → 0020 → 0202 → 2024; clamping as you type rewrites the field to `min`
 * before the second digit lands and the date can never be entered at all.
 */
export function boundedDate(
  value: string | null,
  onChange: (v: string) => void,
  min?: string,
  max?: string,
) {
  return {
    type: "date" as const,
    min,
    max,
    value: value ?? "",
    onChange: (e: ChangeEvent<HTMLInputElement>) => onChange(e.target.value),
    onBlur: (e: FocusEvent<HTMLInputElement>) => {
      const bounded = clampDate(e.target.value, min, max);
      if (bounded !== e.target.value) onChange(bounded);
    },
  };
}

import type { Quantity } from "./types";

/** Rendered for any quantity the engine could not compute. Never "$0". */
export const NOT_COMPUTABLE = "—"; // em dash

/**
 * The display precision ceiling for the whole app.
 *
 * Engine artifacts carry full float precision (`0.7183333333333334`), which is
 * right for arithmetic and wrong for a field a human reads. Nothing on screen
 * shows more than this many decimals; past it the figure is rounded and the
 * approximation is what the field displays. Rounding happens only at the
 * render edge -- every computation upstream still uses the full value.
 */
export const MAX_DP = 3;

/** Clamp a requested decimal count to the display ceiling. */
export const capDp = (digits: number) =>
  Math.max(0, Math.min(MAX_DP, Math.trunc(digits)));

/** Round for display. Returns the number, not a string. */
export function roundDp(n: number, max = MAX_DP): number {
  if (!Number.isFinite(n)) return n;
  const f = 10 ** capDp(max);
  return Math.round(n * f) / f;
}

/**
 * A bare number as display text: grouped, at most `max` decimals, trailing
 * zeros trimmed. `1234.56789` -> "1,234.568", `1234.5` -> "1,234.5".
 */
export function num(
  v: number | string | null | undefined,
  max = MAX_DP,
): string {
  if (v === null || v === undefined || v === "") return NOT_COMPUTABLE;
  const n = Number(v);
  if (!Number.isFinite(n)) return NOT_COMPUTABLE;
  const dp = capDp(max);
  /* A figure too small to survive the rounding is still not zero, and a
     displayed "0" means a real zero everywhere else in this app. Say the
     bound instead of claiming the value. */
  if (n !== 0 && roundDp(n, dp) === 0) {
    const eps = (10 ** -dp).toFixed(dp);
    return `${n < 0 ? "−" : ""}<${eps}`;
  }
  return n.toLocaleString("en-US", { maximumFractionDigits: dp });
}

/**
 * The same cap for a value going back into a form input: plain digits, no
 * grouping separators, trailing zeros trimmed, "" for absent.
 */
export function numInput(
  v: number | string | null | undefined,
  max = MAX_DP,
): string {
  if (v === null || v === undefined || v === "") return "";
  const n = Number(v);
  if (!Number.isFinite(n)) return "";
  return String(roundDp(n, max));
}

const usd = (digits: number) =>
  new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: capDp(digits),
    maximumFractionDigits: capDp(digits),
  });

/**
 * Format money for display.
 * Accepts the string the engine sent; converts to a number only here.
 */
export function money(q: Quantity | string | null, digits = 0): string {
  const raw = typeof q === "string" || q === null ? q : q.value;
  if (raw === null || raw === undefined || raw === "") return NOT_COMPUTABLE;
  return usd(digits).format(Number(raw));
}

/** Money with an explicit sign, for deltas. */
export function moneySigned(q: Quantity | string | null, digits = 0): string {
  const raw = typeof q === "string" || q === null ? q : q.value;
  if (raw === null || raw === undefined || raw === "") return NOT_COMPUTABLE;
  const n = Number(raw);
  return (n > 0 ? "+" : n < 0 ? "−" : "") + usd(digits).format(Math.abs(n));
}

/** Compact money for chart labels: 184000 -> "184.0k". */
export function moneyShort(raw: string | null): string {
  if (raw === null) return NOT_COMPUTABLE;
  const n = Number(raw);
  const a = Math.abs(n);
  const sign = n < 0 ? "−" : "";
  if (a >= 1_000_000) return `${sign}${(a / 1_000_000).toFixed(2)}M`;
  if (a >= 1_000) return `${sign}${(a / 1_000).toFixed(1)}k`;
  return `${sign}${a.toFixed(0)}`;
}

/** Percent from a decimal string: "0.718" -> "71.8%". */
export function pct(raw: string | null, digits = 1): string {
  if (raw === null || raw === undefined || raw === "") return NOT_COMPUTABLE;
  return `${(Number(raw) * 100).toFixed(capDp(digits))}%`;
}

/** Signed points, for "+6.6" style deltas. */
export function pts(raw: string | null, digits = 1): string {
  if (raw === null || raw === undefined || raw === "") return NOT_COMPUTABLE;
  const n = Number(raw);
  return `${n > 0 ? "+" : n < 0 ? "−" : ""}${Math.abs(n).toFixed(capDp(digits))}`;
}

/** True when the engine could not compute this. Drives the muted styling. */
export function isNull(q: Quantity | string | null): boolean {
  const raw = typeof q === "string" || q === null ? q : q.value;
  return raw === null || raw === undefined || raw === "";
}

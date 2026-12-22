"use client";

import type { ReactNode } from "react";
import type { Quantity } from "@/lib/types";
import { isNull, money, NOT_COMPUTABLE } from "@/lib/format";

/* ---------------------------------------------------------------------------
   Bento tiles.

   Sizes are deliberately uneven -- equal tiles are a card grid, not a bento,
   and size is how importance is encoded. Keep at most one `dark` tile per
   screen: it is the anchor, and a second one cancels the first.
--------------------------------------------------------------------------- */

export function Bento({ children }: { children: ReactNode }) {
  return (
    <div className="grid auto-rows-[minmax(0,auto)] grid-cols-12 gap-[13px]">
      {children}
    </div>
  );
}

export function Tile({
  span = 4,
  rows = 1,
  dark = false,
  warn = false,
  label,
  children,
  className = "",
}: {
  span?: number;
  rows?: number;
  dark?: boolean;
  warn?: boolean;
  label?: string;
  children: ReactNode;
  className?: string;
}) {
  const tone = dark
    ? "bg-[var(--nav)] border-[var(--nav)] text-[var(--nav-ink)]"
    : warn
      ? "bg-[var(--warn-soft)] border-[#f0e3c4]"
      : "bg-[var(--surface)] border-[var(--rule)]";

  return (
    <section
      style={{ gridColumn: `span ${span}`, gridRow: `span ${rows}` }}
      className={`min-h-0 rounded-[14px] border p-[18px_20px] ${tone} ${className}`}
    >
      {label && (
        <div
          className={`text-[9.5px] font-bold uppercase tracking-[0.12em] ${
            dark ? "text-[var(--nav-muted)]" : "text-[var(--muted)]"
          }`}
        >
          {label}
        </div>
      )}
      {children}
    </section>
  );
}

/** The one number a tile leads with. A stat tile, not a one-bar chart. */
export function Stat({
  value,
  note,
  color,
}: {
  value: ReactNode;
  note?: ReactNode;
  color?: string;
}) {
  return (
    <>
      <div
        className="num mt-[6px] text-[31px] font-bold leading-[1.1] tracking-[-0.03em]"
        style={color ? { color } : undefined}
      >
        {value}
      </div>
      {note && (
        <div className="mt-[6px] text-[11.5px] leading-[1.45] text-[var(--muted)]">
          {note}
        </div>
      )}
    </>
  );
}

/**
 * Money, rendered honestly.
 * A null value renders as an em dash with its caveat, never as $0.
 */
export function Amount({
  q,
  digits = 0,
  className = "",
}: {
  q: Quantity | string | null;
  digits?: number;
  className?: string;
}) {
  if (isNull(q)) {
    const caveat = typeof q === "object" && q !== null ? q.caveat : undefined;
    return (
      <span className={`not-computable ${className}`} title={caveat}>
        {NOT_COMPUTABLE}
      </span>
    );
  }
  const formatted = money(q, digits);
  return (
    <span className={`num ${className}`}>
      <span className="cur">{formatted.charAt(0)}</span>
      {formatted.slice(1)}
    </span>
  );
}

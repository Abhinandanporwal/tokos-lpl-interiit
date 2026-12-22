/* ---------------------------------------------------------------------------
   The Tokos mark.

   One component for every place the brand appears, because it previously
   appeared as five separate inline SVG triangles and a letter "N", and a logo
   change meant finding all six.

   Two variants and two tones:

     variant="lockup"  mark + wordmark + tagline, for wide light spaces
     variant="mark"    just the mark, for toolbars and small squares
     tone="ink"        the artwork's own greens, for light backgrounds
     tone="light"      a pale silhouette, for the dark headers on the proposal

   The PNGs are the supplied artwork with the white background removed by
   luminance, so the soft edge survives and the mark sits on any colour. The
   aspect ratios are fixed here so a caller only ever sets a height and cannot
   stretch the logo.
--------------------------------------------------------------------------- */

const RATIO = { lockup: 1208 / 256, mark: 402 / 249 };

export function BrandMark({
  variant = "mark",
  tone = "ink",
  height = 24,
  className,
  alt = "Tokos",
}: {
  variant?: "lockup" | "mark";
  tone?: "ink" | "light";
  height?: number;
  className?: string;
  /** Pass "" for a copy that is decorative, e.g. the second half of a swap. */
  alt?: string;
}) {
  const src = `/tokos-${variant === "lockup" ? "logo" : "mark"}${tone === "light" ? "-light" : ""}.png`;
  return (
    // eslint-disable-next-line @next/next/no-img-element
    <img
      src={src}
      alt={alt}
      className={className}
      width={Math.round(height * RATIO[variant])}
      height={height}
      style={{ height, width: "auto", display: "block", flex: "none" }}
    />
  );
}

/* ---------------------------------------------------------------------------
   A mark that survives the bar changing colour underneath it.

   The landing nav turns dark green once the page scrolls past the hero, and
   the dashboard bar follows the dark theme. A single ink logo vanishes into
   either. Both tones are rendered, stacked, and cross-faded by CSS on the
   parent's state -- no scroll listener and no React state, so the fade runs on
   the compositor and stays in step with the bar's own colour transition.

   The ink copy carries the layout and the alt text; the light copy is
   absolutely positioned over it and is decorative.
--------------------------------------------------------------------------- */
export function BrandMarkSwap({
  variant = "lockup",
  height = 26,
}: {
  variant?: "lockup" | "mark";
  height?: number;
}) {
  return (
    <span className="brand-swap">
      <BrandMark variant={variant} height={height} className="bm-ink" />
      <BrandMark variant={variant} tone="light" height={height} className="bm-light" alt="" />
    </span>
  );
}

/* ---------------------------------------------------------------------------
   Statistics over a growth-of-1 series.

   The engine states `cagr_net_fees`, `max_drawdown` and `fees_paid` for the
   full window, and nothing for a shorter one -- and on every run checked it
   states no `volatility` at all. These four functions are how a period figure
   is produced from the monthly series the artifact does carry.

   They were written for the investor proposal and are moved here unchanged so
   that the dashboard and the document compute the same number the same way.
   Two implementations of "volatility" that drift apart is how the same run
   ends up described differently by two pages of the same product.

   The check that these are the engine's own statistics and not lookalikes:
   over the FULL window they reproduce `max_drawdown` and, where the engine
   states one, `volatility` exactly. Run that comparison before trusting a
   period figure.

   Basis matters and is not interchangeable. Returns are read from the
   after-tax series; risk -- volatility and drawdown -- from the net-of-fees
   series, because that is the pairing the proposal contract documents.
--------------------------------------------------------------------------- */

/** Cumulative return over the last `n` months of a growth-of-1 series. */
export function windowReturn(series: number[] | undefined, n: number): number | null {
  if (!series || series.length < n + 1) return null;
  const end = series[series.length - 1], start = series[series.length - 1 - n];
  if (!Number.isFinite(end) || !Number.isFinite(start) || start === 0) return null;
  return end / start - 1;
}

export const annualise = (cum: number | null, months: number) =>
  cum === null || months <= 0 ? null : Math.pow(1 + cum, 12 / months) - 1;

/** Annualised volatility from monthly returns: the sample standard deviation
 *  times root 12. Needs at least two returns, so at least three levels. */
export function volatility(series: number[] | undefined, n?: number): number | null {
  if (!series || series.length < 3) return null;
  const s = n ? series.slice(-(n + 1)) : series;
  const r: number[] = [];
  for (let i = 1; i < s.length; i++) if (s[i - 1]) r.push(s[i] / s[i - 1] - 1);
  if (r.length < 2) return null;
  const mean = r.reduce((a, b) => a + b, 0) / r.length;
  const varr = r.reduce((a, b) => a + (b - mean) ** 2, 0) / (r.length - 1);
  return Math.sqrt(varr) * Math.sqrt(12);
}

/** Deepest fall below the running peak, as a negative fraction. The peak is
 *  local to the slice, so a period's drawdown is measured within the period
 *  rather than against a high the period never saw. */
export function maxDrawdown(series: number[] | undefined, n?: number): number | null {
  if (!series || series.length < 2) return null;
  const s = n ? series.slice(-(n + 1)) : series;
  let peak = -Infinity, worst = 0;
  for (const v of s) {
    if (!Number.isFinite(v)) continue;
    peak = Math.max(peak, v);
    if (peak > 0) worst = Math.min(worst, v / peak - 1);
  }
  return worst === 0 ? 0 : worst;
}

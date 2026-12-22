# Limitations (, 30 Nov 2026)

1. **Projection time.** A path costs about 1-2 s; the pipeline runs 100, 100 and 200 paths on three seeds. Fewer paths widen the paired standard errors, which the rule uses directly (a noisier difference is less often "better").
2. **One decade of history.** The back-test window is at most Nov 2016 - Oct 2026 (mostly a rising market), shortened to the latest-starting fund of any candidate. Accepted: it is the data we have.
3. **Thresholds are conventions.** 1 standard error (checked at 2), the 1% money floor, the 1-point income-security and less-risk floors: stated choices with reasons (`dominance.conventions`), not fitted. Nothing is weighted or scaled.
4. **Advisor PI.** The prototype supplies the advisor proposal from the optimiser; the illustrative advisor model stands in when none is given, and for a few clients it does not build (reported as unknown).
5. **Tax.** 2026 law every year (as the problem statement allows). States the tax engine refuses are flagged; the back-test falls back to the transition engine's state model there.
6. **Fees.** An account stating no advisory fee pays 1.00% on every side in the back-test. Accepted.
7. **Gate G3** needs a lock-up date; contracts without one are not gated.
8. **No phasing.** Each proposal is one immediate transition (the user's rule).
9. **Gold and crypto paths** are the colleague path model (equilibrium returns of retirement: crypto has a strongly negative compound average because of its swing). The decision reads them only through statistics a few paths cannot dominate.

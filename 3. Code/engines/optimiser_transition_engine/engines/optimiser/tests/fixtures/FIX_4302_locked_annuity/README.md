SYNTHETIC test fixture for optengine (15 Nov 2026), derived from generator  household GEN_4302 (seed 4302):
- account A03 (traditional IRA) held away at another firm -> its lots are locked (no generated CI has a locked account);
- annuity H010: exit schedule removed, dates kept (rules.py needs a schedule or dates) -> D108 catalogue per-year maximum
  (no generated CI has an annuity with missing terms).
- annuity H010 surrender period moved to 2025-05-05.. 2028-05-05, so on the valuation date (2026-11-07) it is in contract year 2 and the default is charged.

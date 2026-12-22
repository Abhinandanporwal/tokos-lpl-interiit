# comparison_engine_V22: what changed against V21 (30 Nov 2026)

V21 is unchanged. V22 = V21 with its back-test engine at backtest_engine_V14 (0.5.1; the teammate's V13 is V21's back-test, unchanged). The retirement engine (V18), transition engine and tax engine are byte-identical to V21's, and so is the decision logic.

## The back-test bands measured rebalancing noise, sometimes in the wrong direction

The back-test shows two bands around the after-tax end value:
- **The dividend band:** unknown dividends taxed as all qualified vs all ordinary.
- **The trade-cost band:** low vs high trade costs.

Each band re-ran the whole window with one thing changed. SR-1 is a threshold rule: rebalance when a class drifts more than 10% from its target and skip small trades. A few dollars more or less of tax cash could tip one extra trade, and that changed every later realised gain.

**Found by** the property test `test_value_order_cash_out_after_tax_pre_tax` (random clients), on generated client 308043567. This is a Virginia head of household, aged 80; their unknown-type dividends sit almost all in Roth accounts. The "all ordinary" case ended $6,763 ABOVE the base ($7,068,821 vs $7,062,058). It made 77 trades against 76 and paid less tax in years 6–8 because of the extra trade, not because of the dividends.

**The fix** (`backtest_engine/btengine/sim.py`, `api.py`):
- **The base run records its decisions:** the months it rebalanced and the legs it kept.
- **Every band run repeats them:** both the dividend band and the cost band. A band run sizes those legs on its own values, and applies no minimum-trade or cost filter of its own.
- **Result:** a band now differs from the base only by what it varies.
- **That client now:**
  - the "all ordinary" case is $7,052,396, below the base, as it should be;
  - the high-cost band is $7,017,570 after tax, with the same trades as the base.

`shared_rebalance.py` (the rule shared with the retirement engine, checked by its SHA-256) is NOT changed.

**Test:** `backtest_engine/tests/test_bands.py`. It runs client 308043567 plus 3 random generated clients, and checks that both bands are in order.

The decision itself does not read these bands: the comparison uses the base back-test and the projection. The fix makes the back-test report honest.

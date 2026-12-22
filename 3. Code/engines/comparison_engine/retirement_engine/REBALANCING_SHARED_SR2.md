# Rebalancing: the shared rule SR-2 (2 Dec 2026)

**SR-2 replaces SR-1 as the default trigger in retirement, back-test  and comparison.** The decision, the evidence and the limits are in `REBALANCING_ADOPTED_RULE_SR2.md` (verbatim from the rebalancing test kit). `REBALANCING_SHARED_SR1.md` still describes everything the rule does after the trigger (S3 to S12: targets, accounts, lots, minimum trades, costs): none of that changed. Only S1 and S2 change:

| # | Rule | Setting (default) |
|---|---|---|
| S1 | **When it looks:** at the end of month 6, 12, 18... counted from the first projected month, no break between years | `calendar_months` (6); `null` = watch every month |
| S2 | **When it trades:** only if some asset GROUP is more than 3 percentage points of the portfolio away from its target weight; the groups are equity, fixed income, cash, alternatives, balanced and other (`GROUP_MAP`), a group's target is the sum of its classes' targets, so a move between two equity classes never triggers. With every band off, every calendar date trades | `band_group_absolute` (0.03), `group_map` (null = `GROUP_MAP`); `band_relative` (null) and `band_absolute` (null) per class, if set, trigger as well |

| S2b | **The loss stop:** at a look, also trade when drift alone has pushed the client's 1-year risk estimate (normal-approximation CVaR95 of the current class weights, from the market model's 12-month returns pooled over all paths) above the client's own loss limit (`risk.max_tolerable_loss`), for a client whose estimate at the target mix was at or below it | `loss_stop` (true; false; or a risk-model dict handed in) |

**Rollback to SR-1:** `calendar_months` 3, `band_relative` 0.10, `band_group_absolute` null, `loss_stop` false (`SR1_SETTINGS` in `shared_rebalance.py`). `loss_stop` false alone gives the band without the stop.

**Status:** adopted by the user on 2 Dec 2026. The pre-registered re-check of the plain band failed on the loss-limit breach share (+3.07 points against a floor of 2); the loss stop was then tested under a rule written before the run (`REBALANCING_AMENDMENT5_LOSS_STOP.md`) and **passed** (breach +0.40 points on the same clients, no metric worse on 27 clients not used to design it). The review is closed.

**It is one file** (`retirement/shared_rebalance.py` = `btengine/shared_rebalance.py`, fingerprint in `shared_rebalance.sha256`): change it in both engines or in neither.

Pseudocode of the trigger:
```
at the end of month m (counted from 1):  if m % calendar_months != 0 or total <= 0: do nothing
now[g]  = sum of val[c] / total  over the classes c of group g
want[g] = sum of tgt[c]          over the classes c of group g
if any |now[g] - want[g]| > band_group_absolute + 1e-12 (or a class band, if one is set): trade every class back to target
elif loss_stop and the risk estimate at the target mix <= the client's limit and the estimate now > the limit: trade every class back to target
```
Where the risk model comes from: the retirement engine builds it from its own scenario set; the comparison engine builds it once from the full scenario set and hands the same model to the projection and to the back-test; the back-test alone has no scenario set and applies the band only (it says so).

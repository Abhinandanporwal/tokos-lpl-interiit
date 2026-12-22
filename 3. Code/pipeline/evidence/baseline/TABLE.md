# Baseline policies, within the model (fresh set 3, stage A rows r_813329)

200 clients with a stage-A row; 186 have an engine proposal (selection).

| policy | clients where it was built | fails the engine's suitability test (loss cap and requested risk direction against the current portfolio) | feasible (document stored) |
|---|---|---|---|
| always target date (Benchmark target-date) | 163 | 101 (62%) | 62 |
| always sixty forty (Benchmark 60/40) | 180 | 92 (51%) | 88 |
| always one over n (Benchmark 1/N) | 179 | 95 (53%) | 84 |
| always hrp (A3 HRP (λ5)) | 180 | 5 (3%) | 175 |

'Always keep' is the engine's default and has no infeasibility by construction; its cost is that it never acts. This table is WITHIN-MODEL: it says how often a naive policy fails the client's own risk rule under the engine's assumptions, not what it earns.
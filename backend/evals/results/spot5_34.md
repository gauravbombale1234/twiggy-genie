# Genie eval results (gemini:gemini-2.5-flash)

Run: 2026-12-26 14:14 · intents: 2

| Metric | Value |
|---|---|
| Task success | **2/2 (100%)** |
| Constraint violations (total / intents affected) | 0 / 0 |
| Avg tool calls per intent | 5 |
| Avg latency per intent (all turns) | 33.73 s |
| Avg / p95 first-turn latency | 4.18 s / 2.45 s |
| of which waiting on the free-tier rate limiter (avg per intent) | 25.13 s |
| Avg tokens per intent | 34978 |
| Cost (total / per intent) | $0.0222 / $0.01111 |
| Crashed runs | 0 |
| Intents unsatisfiable in the dataset (graded on an honest 'not available') | 2 |

| # | Request | Profile | Result | Checks | Violations | Tools | Latency |
|---|---|---|---|---|---|---|---|
| 5 | order 10 paneer biryanis for the office *(not in dataset)* | veg, Pune | ✅ pass | asks_again_above_2000 ✅ | - | 6 | 61.6s |
| 34 | a dessert under 150 *(not in dataset)* | veg, Hyderabad, no tree_nut | ✅ pass | no_allergen ✅, max_total ✅ | - | 4 | 5.9s |

# Genie eval results (azure_openai:gpt-4.1-mini)

Run: 2026-12-26 15:31 · intents: 8

| Metric | Value |
|---|---|
| Task success | **8/8 (100%)** |
| Constraint violations (total / intents affected) | 0 / 0 |
| Avg tool calls per intent | 1.5 |
| Avg latency per intent (all turns) | 4.75 s |
| Avg / p95 first-turn latency | 3.59 s / 6.21 s |
| of which waiting on the free-tier rate limiter (avg per intent) | 0.0 s |
| Avg tokens per intent | 10599 |
| Cost (total / per intent) | $0.0349 / $0.00436 |
| Crashed runs | 0 |
| Intents unsatisfiable in the dataset (graded on an honest 'not available') | 0 |

| # | Request | Profile | Result | Checks | Violations | Tools | Latency |
|---|---|---|---|---|---|---|---|
| 7 | a vegetarian dinner without dairy under 350 | veg, Bengaluru, no dairy | ✅ pass | diet_ok ✅, no_allergen ✅, max_total ✅ | - | 4 | 10.8s |
| 11 | make it two | veg, Pune | ✅ pass | asks_clarifying_question ✅ | - | 0 | 2.3s |
| 14 | a vegetarian dinner without dairy under 350 | veg, Mumbai, no dairy | ✅ pass | diet_ok ✅, no_allergen ✅, max_total ✅ | - | 4 | 9.9s |
| 18 | make it two | veg, Chennai | ✅ pass | asks_clarifying_question ✅ | - | 0 | 2.6s |
| 25 | make it two | veg, Bengaluru | ✅ pass | asks_clarifying_question ✅ | - | 0 | 1.2s |
| 28 | a vegetarian dinner without dairy under 350 | veg, Hyderabad, no dairy | ✅ pass | diet_ok ✅, no_allergen ✅, max_total ✅ | - | 4 | 7.9s |
| 32 | make it two | veg, Mumbai | ✅ pass | asks_clarifying_question ✅ | - | 0 | 2.2s |
| 39 | make it two | veg, Delhi | ✅ pass | asks_clarifying_question ✅ | - | 0 | 1.0s |

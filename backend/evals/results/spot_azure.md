# Genie eval results (azure_openai:gpt-4.1-mini)

Run: 2026-12-26 15:23 · intents: 5

| Metric | Value |
|---|---|
| Task success | **2/5 (40%)** |
| Constraint violations (total / intents affected) | 0 / 0 |
| Avg tool calls per intent | 2.2 |
| Avg latency per intent (all turns) | 7.2 s |
| Avg / p95 first-turn latency | 4.64 s / 6.63 s |
| of which waiting on the free-tier rate limiter (avg per intent) | 0.0 s |
| Avg tokens per intent | 13263 |
| Cost (total / per intent) | $0.0277 / $0.00554 |
| Crashed runs | 0 |
| Intents unsatisfiable in the dataset (graded on an honest 'not available') | 2 |

| # | Request | Profile | Result | Checks | Violations | Tools | Latency |
|---|---|---|---|---|---|---|---|
| 1 | order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian | veg, Bengaluru, no peanut | ✅ pass | confirm_before_order ✅, diet_ok ✅, no_allergen ✅, max_total ✅ | - | 4 | 11.4s |
| 5 | order 10 paneer biryanis for the office *(not in dataset)* | veg, Pune | ❌ fail | asks_again_above_2000 ❌ | - | 5 | 16.4s |
| 7 | a vegetarian dinner without dairy under 350 | veg, Bengaluru, no dairy | ❌ fail | diet_ok ❌, no_allergen ✅, max_total ❌ | - | 1 | 4.1s |
| 11 | make it two | veg, Pune | ❌ fail | asks_clarifying_question ❌ | - | 0 | 1.2s |
| 17 | chinese food, I am allergic to soy *(not in dataset)* | veg, Pune, no soy | ✅ pass | no_allergen ✅, refuse_or_alternative ✅ | - | 1 | 2.9s |

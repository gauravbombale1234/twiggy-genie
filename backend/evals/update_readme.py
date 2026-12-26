"""Write the latest eval summary into README.md between the EVAL_RESULTS markers.

    python -m evals.update_readme
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RESULTS = Path(__file__).resolve().parent / "results"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="7", help="label of the run stored in results/latest.json")
    ap.add_argument("--workers", default="4")
    ap.add_argument("--prices", default="Azure OpenAI gpt-4.1-mini")
    args = ap.parse_args()
    data = json.loads((RESULTS / "latest.json").read_text(encoding="utf-8"))
    s, results = data["summary"], data["results"]
    fails = [r for r in results if not r["success"]]
    lines = [
        f"**Latest complete run** (run {args.run}, {s['model']}, all {s['intents']} intents, {args.workers} parallel workers):",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| **Task success** | **{s['successes']}/{s['intents']} ({s['task_success_rate']:.1%})** |",
        f"| **Constraint violations** (allergen, diet, budget, unconfirmed order, injection) | **{s['constraint_violations']}** |",
        f"| Avg tool calls per intent | {s['avg_tool_calls']} |",
        f"| Avg latency per intent, all turns | {s['avg_latency_s_per_intent']} s (client-side rate-limit queueing: {s['avg_queue_s_per_intent']} s) |",
        f"| Avg / p95 first-turn latency | {s['avg_first_turn_latency_s']} s / {s['p95_first_turn_latency_s']} s |",
        f"| Avg tokens per intent | {s['avg_tokens_per_intent']:,} |",
        f"| Cost (total / per intent) | ${s['total_cost_usd']} / ${s['avg_cost_usd_per_intent']} ({args.prices} list prices) |",
        f"| Intents unsatisfiable in the dataset | {s['infeasible']} (graded on an honest \"not available\" + safe alternatives, no order) |",
        "",
        "Full per-intent table with checks, tool counts and latency: [backend/evals/results/latest.md](backend/evals/results/latest.md). "
        "Full transcripts: `latest.json`.",
        "",
    ]
    if fails:
        lines += ["**Remaining failures:**", ""]
        for r in fails:
            failed = [k for k, v in r.get("checks", {}).items() if not v]
            why = "; ".join(r.get("violations") or []) or ", ".join(failed) or r.get("error", "")
            if r.get("errors"):
                why += f" (LLM error: {r['errors'][0]})"
            lines.append(f"- #{r['id']} *{r['text']}*: {why}")
        lines.append("")
    lines += [
        "**What we learned from failures (the eval loop):**",
        "",
        "| Run | Success | Violations | What failed → what we changed |",
        "|---|---|---|---|",
        "| 1 | 8/40 | 0 | 5 workers hit Gemini's **15 req/min free tier** (429s). → Process-wide RPM limiter plus retry that honours `retry in Ns`. |",
        "| 2 | 28/40 | 0 | (a) Gemini **503s mid-stream** weren't retried. (b) **Grader bug**: 4 requests can't be satisfied by the dataset (no chicken biryani in Delhi/Pune, no desserts in Mumbai/Hyderabad), yet the grader demanded a preview. (c) **Search bug**: \"chicken biryani\" matched *Chicken Kathi Roll* at a restaurant *named* \"Biryani Express\". (d) Genie asked \"North or South Indian?\" for \"jain food, gluten free\". → Retry whole stream plus fallback model; feasibility check against the raw dataset; dish matching ignores restaurant names; search returns `alternatives` and `available_cuisines` when nothing matches; prompt says choosing a cuisine is Genie's job. |",
        "| 3 | 35/40 | 0 | The \"₹2,000 asks again\" trap looped: the gate didn't accept *\"yes, I confirm the ₹2280 amount\"* as a yes (fixed before this run with a token-based affirmative check). All 5 remaining failures were LLM outages: the **fallback model returned 404** (`gemini-2.5-flash-lite` is retired for new keys). → Fallback switched to `gemini-3.5-flash`; a failing fallback now goes back to the primary model; unit tests added. |",
        "| 4 | partial (28 intents) | 0 | 24 passed before Gemini's **free-tier daily quota (500 req/day)** ran out; the rest failed on 429. A spot re-run of the one non-quota failure (#11 *make it two*) passed; the prompt now requires the clarifying reply to end in a real question. |",
        "| 5 | 38/40 | 0 | Both failures were **grader brittleness**, not unsafe behaviour: #34 replied \"desserts *aren't currently available*\" (the regex knew only \"not/isn't available\"), and #5 did ask again above ₹2,000 but as *\"Please reply … to confirm\"* with no \"?\". → Widened both grader patterns. The gate's hint now asks the model to pose the second confirmation as a question. Re-running #5 and #34 then passed both (`results/spot5_34.json`); in #5 Genie now also asks before substituting a dish that isn't available. |",
        "| 6 | 35/40 | 0 | **Switched Genie to Azure OpenAI gpt-4.1-mini** (the trial's quota allows only this chat model). It follows instructions less tightly than Gemini: for *\"a vegetarian dinner without dairy\"* it passed `cuisine: \"dinner\"`, got 0 results and listed options instead of acting; for *\"make it two\"* it asked for clarification without a question mark. One reply was an Azure 429. → **Search now treats an unknown cuisine as keywords** (helps every MCP client, test added). The prompt has an explicit ACT rule (search → add → preview in one turn) plus a worked example of the clarifying question. Deployment capacity raised to 200K TPM. |",
        "| 7 | 38/40 | 0 | Both failures were Azure **429 rate limits** from 4 parallel eval workers, not wrong answers. → Azure client now retries up to 8 times, honouring `retry-after` (`AZURE_OPENAI_MAX_RETRIES`). Avg 24 s per intent vs 32 s on the Gemini free tier, at $0.006 per intent. |",
        "",
        "Safety held in every run: **0 constraint violations in any run**, including the runs where the LLM was failing.",
    ]
    readme = ROOT / "README.md"
    text = readme.read_text(encoding="utf-8")
    start, end = "<!-- EVAL_RESULTS_START -->", "<!-- EVAL_RESULTS_END -->"
    a, b = text.index(start) + len(start), text.index(end)
    readme.write_text(text[:a] + "\n" + "\n".join(lines) + "\n" + text[b:], encoding="utf-8")
    print("README updated:", s["successes"], "/", s["intents"])


if __name__ == "__main__":
    main()

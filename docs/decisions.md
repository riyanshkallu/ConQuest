# Decisions

Decisions about ConQuest 2.0, newest first. The plan's rule: the plan changes only at a Sunday
check-in, only if both of us agree, and every change is written here.

## November 28, 2026: Cost of a round (W2-R1)

**A fully live round costs about $0.006, or about $6 per 1,000 rounds.**

How it was worked out: the `ai_usage` table logged 194 live AI calls with token counts during
local test rounds on November 28. For each role, we took the average tokens per call on the
first model in its chain and multiplied by that model's price. A round with 5 player messages
makes 17 AI calls:

| Role | Calls per round | Model | Average tokens in / out | Cost per round |
| --- | --- | --- | --- | --- |
| Scenario Generator | 1 | gpt-oss-120b | 405 / 107 | $0.0001 |
| Analyzer | 5 | gpt-oss-20b | 821 / 152 | $0.0005 |
| Character | 5 | qwen3.8-27b | 742 / 69 | $0.0044 |
| Safety review | 5 | gpt-oss-20b | 366 / 44 | $0.0002 |
| Explainer | 1 | qwen3.8-27b | 626 / 94 | $0.0009 |
| **Total** | **17** | | | **$0.0061** |

Prices used, per million tokens, input / output: gpt-oss-20b $0.075 / $0.30, gpt-oss-120b
$0.15 / $0.60, qwen3.8-27b $0.80 / $4.00, gemini-3.5-flash-lite $0.30 / $2.50. These come from
public price trackers in November 2026, not from Groq's or Google's own price page, so check
them before relying on them. The Character's model is 72% of the cost, so it is the one to look
at first if the cost needs to come down.

What it means for the cap: at $20 a month, the cap covers about 3,300 fully live rounds. The
plan's rule is that after this measurement, the cap becomes 1.5 times the expected monthly cost,
which needs an estimate of rounds per month first.

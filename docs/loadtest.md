# Load tests

Plan task W2-R1. Each simulated player (`backend/scripts/loadtest.py`, Locust) creates a player
with a session code, starts a round, sends 5 messages (fewer if the round ends sooner), ends the
round with an action, and opens the result. Players wait 2 seconds between requests.

All runs below were on a laptop against a local server running the `v2-main` code (with the
W2-R3 safety review) and a throwaway SQLite database. The live site still runs the judged v1.0,
so the run against it waits until `v2-main` is merged into `main` after CAC grading.

## November 28, 2026

| Run | Players at once | Requests | Errors | Message turn, median | 95th percentile | AI answers from live AI |
| --- | --- | --- | --- | --- | --- | --- |
| Mock AI | 40 | 360 | 0 | 96 ms | 400 ms | none (mock) |
| Live AI, free tier | 40 | 360 | 0 | 21 ms | 670 ms | 48 of 480 (10%) |
| Live AI, free tier | 4 | 36 | 0 | 1.7 s | 2.2 s | 39 of 48 (81%) |

### What the 40-player live run shows

- **No errors, but the fast turns are fallback lines.** Groq answered 29 requests with
  `429 Too Many Requests` within seconds, and every model went into its 20-second cooldown.
  Only 48 of 480 AI answers came from a live model: 40 of 40 Scenario Generator calls, 8 of 200
  Analyzer calls, 0 of 200 Character messages and 0 of 40 Explainer calls. The 21 ms median is
  the speed of pre-written lines, not of the AI.
- **The limit is tokens per minute, not requests per day.** Right after the run, Groq's
  rate-limit headers showed 970 of 1,000 requests left for the day on each model, but each model
  allows only 8,000 tokens a minute. One Analyzer call uses about 820 input tokens, so the free
  tier gives each model about 10 calls a minute: enough for a few players at once, not a class.
- **The safety review is the first thing to run out.** It uses the Analyzer's models, so when
  those are rate limited it can't answer, and the game uses a pre-written line instead (the safe
  choice). In this run, the Character model answered 4 times, but all 4 messages were replaced
  because the review couldn't run.

### What the 4-player live run shows

With a few players, live AI works as designed. The median message turn, including the
Analyzer, the Character and the safety review, was 1.7 seconds (95th percentile 2.2 seconds),
well under the plan's 4-second target. 81% of answers came from live AI.

## Still to do

- Turn on paid Groq billing with the $20 monthly limit (needs a payment card), then run the
  40-player live test again. The plan's 4-second median target is only meaningful once most
  answers come from live AI.
- Test that the paid tier takes over when the free quota runs out.
- Run against the live site once `v2-main` is merged into `main`.
- Consider giving the safety review its own model, so it doesn't share the Analyzer's
  per-minute limit.

## How to run it

```bash
cd backend
.venv/Scripts/python -m pip install -r requirements-dev.txt
.venv/Scripts/python scripts/make_code.py session "load test"     # prints a code
.venv/Scripts/python -m locust -f scripts/loadtest.py --headless -u 40 -r 40 --run-time 150s \
    --host http://127.0.0.1:8000 --code <the code> --csv loadtest
```

Run the server with `DATABASE_URL` pointing at a throwaway SQLite file, so test players don't go
into Supabase. 40 players from one computer need a session code, because the normal limit is 30
new players per IP an hour. A 40-player live run uses about 650 AI calls from the same daily
quota as the live site.

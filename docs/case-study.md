# Does an AI agent beat free math at triaging alarms? A test-first case study

**Role:** Product manager, sole owner (problem framing, evaluation design, decisions, prototype UI). Built with Claude Code.
**Data:** Public San Francisco fire-alarm dispatch records, about 130,000 alarms. No proprietary content.
**Links:** [Repository](REPO-URL) · [Live console demo](DEMO-URL)

## The question

Operations centers receive far more alarms than people can check closely. If software could rank them, operators could look at the ones that need the biggest response first. Before building a product, I asked a prior question: **does an AI agent actually rank alarms better than simple, free statistics?**

## How I tested it

- **Defined success first.** The public data has no "real vs. false alarm" label, so I defined an honest proxy: did the alarm need a *substantial* response (a long stay or five or more units) or a *routine* one. The README says plainly that this measures response effort, not danger.
- **Set the bar before the AI.** Two free baselines: past alarms at the same address and area, and the same with time of day and weekday.
- **Gave the agent real tools.** Claude Haiku 5.5 could look up address history, area history and time patterns, then had to return a score and cite the numbers it relied on.
- **Kept the test honest.** Time-based split, so the future never leaks into the past. I wrote down my expectations before the final run, ran the held-out test **once**, and committed to reporting the result whatever it said.
- **Checked the explanations mechanically.** Every number the agent cited was compared with what its tools actually returned.

## What I found

| System (400 held-out alarms) | Ranking quality (AUC, 0.5 = chance) | Cost per alarm |
|---|---|---|
| Free baseline: area history | 0.660 | none |
| Free baseline: history + time of day | 0.655 | none |
| AI agent | 0.634 | about $0.0007 |

1. **The agent did not beat the free baselines.** It was slightly worse than the time-of-day baseline and no better than the simplest one.
2. **Its explanations were trustworthy.** All 3,294 numbers it cited matched real tool output. (Early on, 93% matched; the misses turned out to be label formatting, which I fixed by constraining the field names.)
3. **No version is safe to automate.** Setting aside the lowest-ranked 20% of alarms would still miss about one substantial alarm in eight.
4. **The limit is the information, not the AI.** The public data has no alarm type, building, video or sensor feed. A smarter model can't rank on information the data doesn't contain.

## What I'd do as a product decision

- **Don't ship the LLM as the scorer.** A transparent statistical score is cheaper, repeatable and at least as accurate.
- **Use the AI, if at all, to explain a score, never to set it,** and verify every cited number automatically.
- **Keep a human in charge.** The prototype console makes the trade-off visible: a slider shows how many routine alarms a cutoff clears against how many substantial ones it misses.
- **Where an LLM could add value:** with richer inputs such as alarm type, site records, or video and sensor data, which is where I would test next.

## What this case study shows about how I work

I define the success measure before building, set a cheap baseline before reaching for AI, protect the test from my own tuning, and report a negative result as a result. I also found and fixed two of my own measurement mistakes on the way (a too-strict checker and a misleading time-slot label) and documented both in a decision log.

## Limits

One model, one prompt, one run. Balanced test samples overstate how common substantial alarms are. The label is a proxy for response effort. A larger model was not tested.

---

### Short version for LinkedIn

I tested whether an AI agent can triage fire alarms better than free statistics, using 130,000 public San Francisco alarms. It couldn't. On 400 held-out alarms, the agent scored 0.634 against 0.655 and 0.660 for two free baselines (0.5 is a coin flip), and no version was safe to automate. Its explanations were solid, though: all 3,294 numbers it cited matched its tool output. My product call: don't ship the LLM as the scorer. Use it, if at all, to explain a transparent score, with every number checked. I wrote down my expectations before the single final test run and published the loss. Repo and live console demo: REPO-URL

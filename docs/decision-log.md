# Decision log

Each entry: what was decided, why, and the evidence. Newest first.

## 011 - Final held-out test result (agent v3, run once)
- **Setup as pre-registered in 009:** 400 balanced test alarms (200/200, from 2025-07-01), claude-haiku-5-5, agent v3, no changes after seeing results.
- **AUC:** B1 0.660, B2 0.655, Agent v3 0.634. Agent minus B2: 95% interval [-0.039, -0.002], baseline better. Agent minus B1: [-0.056, +0.006], no clear difference.
- **Deprioritization:** setting aside the lowest 20% misses 13.0% (B1), 13.5% (B2), 14.5% (agent) of substantial alarms; at 50% the three are within 0.5 points.
- **Cost:** $0.28 for 400 alarms ($0.0007 per alarm), about 3,450 input and 700 output tokens, 2.0 API turns.
- **Faithfulness:** 3,294/3,294 cited items match tool output (strict and normalized); 400/400 alarms fully supported. This checks cited numbers, not the soundness of the reasoning.
- **Against the expectation in 009:** AUCs fell inside 0.60-0.70 and B2 was at or above the agent, as expected. One thing differed from dev: B2 did not beat B1 on test (0.655 vs 0.660), so the time-slot signal did not carry over to the later period. On dev it added 0.013.
- **Conclusion:** the LLM agent does not beat free statistical baselines on this public data and costs real money; it is statistically no better than the simplest baseline and worse than B2. Product consequence unchanged from 007: do not ship an LLM as the scorer here. Use it, if at all, to explain a transparent score, with automatic checking of every cited number.
- **Limits:** one model (Haiku 5.5), one run, one prompt; balanced samples overstate how common substantial alarms are; the label measures response effort, not danger; public data has no alarm type, building, video or sensor information, which is where an LLM could plausibly add value. A larger model was not tested.

## 010 - Time-slot label bug found in the dev rationale screen; agent v3
- **Dev result, agent v2:** AUC 0.650 vs B2 0.668 (interval [-0.034, -0.002]), $0.28, faithfulness 3,214/3,214 items supported (strict and normalized), 400/400 alarms fully supported. The rationale screen flagged 2 of 400: one is a slot boundary ("03-07h"), one is "about 7,100", a rounded tool count.
- **Bug found by reading the flags:** the time-slot label "00-03h" means 00:00-03:59, but reads as ending at 03:00. One agent noticed a 03:36 alarm "outside" the slot and discounted the evidence. The scoring was always correct; only the label was misleading, and it could have lowered the agent's use of a valid signal. B1/B2 are unaffected.
- **Change (agent v3):** labels now read "00:00-03:59". Nothing else changed. Dev is re-run (about $0.28) before the final test. The v2 dev numbers stay in this log; the v3 result is reported next to them whatever it shows.

## 008 - Faithfulness: the 93.4% was a formatting problem, so the agent now uses a fixed field list
- **Finding:** all 196 "unsupported" evidence items in the dev run were the same thing: the agent wrote a field label with an annotation (for example `n_alarms (730d)`) instead of the exact tool field name. My strict checker rejected the label without comparing the value. No item had a wrong value, near-miss value, or invented tool. The rationale-text screen flagged 11 of 400 alarms; the three I read were harmless (a checker bug on "1,072", the agent's own estimate, a correct subtraction). Eight flagged rationales are still unread.
- **Change (agent v2):** the evidence `field` is constrained by the tool schema to the exact numeric field names the tools return, and the prompt says to describe windows and slots in the rationale. The checker was fixed (thousands separators, own score, derived counts, annotated labels as their own class).
- **Disclosure:** faithfulness is reported strict and normalized. The v1 headline (93.4% / 83.5%) understated v1 on the normalized measure and is not a v2 number. v2 must be re-measured on dev before the test run.
- **Limit:** this checks that cited numbers match tool output, not that the reasoning from them is sound.

## 009 - Pre-registration of the final test run
Written BEFORE the test set is run, so the result cannot be reinterpreted afterward.
- **What is run:** B1, B2 and agent v3 (claude-haiku-5-5) once on `test.jsonl` (400 alarms, 200/200, from 2025-07-01) via `scripts/run_final_test.py`, which refuses a second run. Baselines are also scored on all labeled test-period calls.
- **Expectation:** all three systems land near AUC 0.60-0.70 on the balanced sample, with B2 at or above the agent, as on dev. An agent advantage larger than the bootstrap interval would surprise me.
- **Reporting rule:** numbers are reported as they come out, including if the agent loses. No prompt, threshold, or label changes after seeing test results; any later change gets a new entry and is not retro-fitted to this result.
- **Faithfulness is reported two ways** (strict and normalized, see 008).

## 005 - Label validated on real data; leak-safe history features and baseline B1
- **Decision:** keep the operational label. Add area-history features with a 1-day lag and a 2-year window, and a baseline (B1) that shrinks address rate toward station-area rate toward the pre-test prior.
- **Why:** on 129,733 real calls the label split into routine 26.6%, substantial 6.2%, excluded 67.3%. Official dispositions agree with it: Cancelled is 74.7% routine, Duplicate 88.9% routine, and the transport dispositions are 79-100% substantial. The lag keeps in-progress calls out of history; the pre-test prior keeps test-period labels out of everything.
- **Scope caveat:** two thirds of all calls are `excluded`, so the golden sets cover only the clear-cut third. Results do not describe the ambiguous middle.
- **Evidence (dev, 33,362 labeled calls):** B1 AUC 0.605. Deprioritizing the lowest-scored 20% would miss 13.0% of substantial alarms and remove 21.7% of routine ones, so B1 is a weak ranking aid, not automation. Time of day and weekends carry separate signal: substantial share 25.1% at 00-03h vs 16.3% at 12-15h; 23-24% on weekends vs 17-18% on weekdays. Tests: `tests/test_features.py`.

## 006 - Fair bar for the agent (B2) and how the agent is built
- **Decision:** add baseline B2 (B1 plus a 12-cell time-slot shift) before testing the agent, so the agent is compared with a baseline that uses every known signal. The agent sees only alarm-time inputs and reads history through three tools that take no address or date arguments (`address_history`, `station_area_history`, `time_pattern`), and returns a structured triage through `submit_triage`.
- **Why:** an agent that beats a baseline ignoring a known signal proves nothing. Tools without place or date arguments make it structurally impossible for the agent to query other locations or later times.
- **Evaluation:** AUC with a bootstrap interval for the difference against B1 and B2 on the same dev alarms; deprioritization table; tokens and turns per alarm; and faithfulness, meaning the share of cited evidence values that match what a tool actually returned in that run.
- **Implementation choices:** standard-library HTTP client (no SDK), keys only from the `ANTHROPIC_API_KEY` environment variable, results saved per alarm so a run can resume. The eval script reads only the dev set.
- **Evidence:** see entry 007.

## 007 - First full agent result (dev, 400 balanced alarms): the agent does not beat the free baseline
- **Result:** AUC B1 0.655, B2 0.668, agent (Claude Haiku 5.5 with tools) 0.651. Agent minus B2: 95% interval [-0.033, -0.002], so B2 is slightly better; agent minus B1 shows no clear difference. Deprioritization tables are nearly identical across systems.
- **Cost and effort:** about 3,190 input and 650 output tokens and 2 API turns per alarm; $0.26 in total ($0.0006 per alarm) at the prices passed to the report. B2 costs nothing and runs in milliseconds.
- **Separation:** mean agent score was 0.221 on substantial alarms and 0.184 on routine ones, so the agent barely separates them.
- **Faithfulness:** 2,784 of 2,980 cited evidence items (93.4%) matched a real tool result; 334 of 400 alarms (83.5%) had fully supported evidence. Roughly one alarm in six carried at least one unsupported claim.
- **Interpretation:** all systems cluster near AUC 0.65-0.67, which points to the information in the public data as the limit, not model capability. This does not show that LLMs add nothing in real operations, where video, sensor, and site data exist.
- **Product consequence:** do not ship an LLM as the scorer here. A transparent statistical score (B2) is cheaper, reproducible, and at least as good. If an LLM is used, its job is explanation, and only if faithfulness can be raised and verified automatically.
- **Next:** no-tools ablation (what do the tools contribute?), failure analysis of unsupported claims (`scripts/analyze_faithfulness.py`), optional larger-model run, then the one-time held-out test run.

## 004 - Time-based split, class-balanced sampling, audit file for outcomes
- **Decision:** dev = earlier period, test = on/after 2025-07-01. Sample 400 dev and 200 test calls, balanced across `routine` and `substantial`. Outcome fields are written only to `audit_outcomes.jsonl`.
- **Why:** a time split avoids leaking area history from the future and resembles deployment. Balanced sampling gives enough `substantial` cases to estimate miss rate. A separate audit file makes leakage structurally hard.
- **Trade-off:** balanced sets overstate how common `substantial` alarms are; natural prevalence is reported and results are not presented as real-world accuracy.
- **Evidence:** leakage and time-split tests in `tests/test_golden.py`.

## 003 - Operational label instead of "real vs false alarm"
- **Decision:** label alarms `routine` / `substantial` / `excluded` from on-scene time, units dispatched, and whether any unit arrived (see `docs/label-definition.md`).
- **Why:** profiling 129,733 calls showed 98.6% have disposition "Fire", alarm level 1 for all, and priority 3 to 3 for 99.1%. None of these separates real from false alarms. On-scene time (median 9 min, p90 22, 5% over 30), 1.5% never reaching the scene, and 1.9% sending 5+ units do carry signal.
- **Trade-off:** the label is a proxy for response effort, not danger. Stated in the README.

## 002 - Drop synthetic alarm narratives
- **Decision:** no LLM-written narratives or verification evidence.
- **Why:** the public data has almost nothing known at alarm time beyond place, time, and weather. Narratives generated with the outcome in view would leak the label; generated without it, they add noise but no signal. Either way the evaluation would be circular.
- **Consequence:** the question becomes whether an agent beats cheap baselines on structured features, and at what cost. A negative result is still a valid result.

## 001 - Scope: fire-alarm activations on public data
- **Decision:** use only the `Alarms` call type from the DataSF fire calls dataset.
- **Why:** closest public analog to automatic alarm triage, with real outcomes, and no proprietary material.
- **Evidence:** none at the time (pre-profiling).

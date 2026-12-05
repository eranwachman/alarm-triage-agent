# Alarm Triage Agent

An eval-first experiment: **can an AI agent triage automatic alarm activations better than simple baselines, and is it worth the cost?** The project builds a labeled golden set from public data, a transparent rules baseline, and a Claude-based agent, then measures all of them on the same held-out data. The result, including a negative one, is the deliverable.

> **Status:** data and evaluation foundation. See [Roadmap](#roadmap).

## Why this exists

Most automatic alarms need little or no response, and operators handling hundreds per shift can miss the one that matters. The product question is not "can an LLM guess?" but "does it beat a cheap baseline enough to justify its cost, and where does it fail?"

## Users and problem

- **User:** an operations-center operator working a queue of automatic alarm activations.
- **Job to be done:** surface the alarms most likely to need a substantial response, and close clearly routine ones faster, with evidence for each call.

## What the label means (important)

The public record cannot say whether an alarm was a "real fire." Almost every call in the data has the disposition "Fire" (resolved by the fire department), alarm level 1, and priority 3. So this project uses an **operational label**, a proxy for how much response the alarm turned out to need:

| Label | Rule |
|---|---|
| `routine` | no unit reached the scene (cancelled en route), or a stay of 6 minutes or less with a standard 3-4 unit response |
| `substantial` | 30+ minutes on scene, or an enlarged response (5+ units) with more than a trivial stay |
| `excluded` | the ambiguous middle, conflicting signals, or missing durations; not used in evaluation |

Full details and known limitations: [docs/label-definition.md](docs/label-definition.md).

## Data

- **Source:** San Francisco Fire Department and EMS Dispatched Calls for Service ([DataSF](https://data.sfgov.org/d/nuek-vuh3)), filtered to the `Alarms` call type, 2018 onward (about 130,000 unique calls).
- **Weather (planned):** [Open-Meteo](https://open-meteo.com/) historical archive, CC BY 4.0.
- **No fabricated evidence.** An earlier plan included LLM-written alarm narratives. It was dropped: narratives written with knowledge of the outcome would leak the label, and narratives written without it would add noise but no signal, making the evaluation circular.
- **Known limits:** locations are intersection-level, not buildings. The alarm type, building, and sensor data that real operators see are not in the public record. Conclusions here are about method, not about any real alarm center.

## Method rules

1. **No label leakage.** The agent sees only alarm-time fields (time, place, weather, history from *earlier* alarms). Outcome fields live in a separate audit file.
2. **Time-based split.** Dev is the earlier period, test is the later one (default: test = on/after 2025-07-01), so evaluation resembles deployment.
3. **Test set is run once**, at the end.
4. **Class-balanced golden sets** for statistical power; natural prevalence is reported alongside so balanced-set results are never presented as real-world accuracy.
5. **Baselines first:** base rate, then area history, then the agent.

## Repo layout

```
data/            raw downloads, processed calls, golden sets (git-ignored; regenerate)
docs/            label definition, decision log
scripts/         fetch, profile, explore, build golden set
src/alarm_triage/ label rule, golden-set builder (standard library only)
tests/           unit tests including leakage and time-split checks
```

## Quick start

No third-party packages are needed except `pytest` for tests.

```bash
python scripts/fetch_data.py --since 2018-01-01        # raw alarms -> data/raw/alarms.csv
python scripts/profile_data_lite.py data/raw/alarms.csv
python scripts/explore_labels_lite.py data/raw/alarms.csv
python scripts/build_golden.py data/raw/alarms.csv      # labels + golden dev/test sets
python scripts/run_baselines.py                         # baselines B1, B2 on the dev period only
pytest

# Agent experiment (needs an Anthropic API key in your environment, never in the repo):
#   PowerShell: $env:ANTHROPIC_API_KEY = 'your-key'      bash: export ANTHROPIC_API_KEY='your-key'
python scripts/run_agent_eval.py --limit 10             # smoke test
python scripts/run_agent_eval.py                        # all dev alarms; writes evals/results/
python scripts/run_agent_eval.py --no-tools             # ablation: agent without history tools
python scripts/analyze_faithfulness.py                  # how the explanations fail to match the data
```

## Success metrics (reported on the held-out test set)

| Metric | Why it matters |
|---|---|
| Miss rate: `substantial` alarms scored as routine | the failure that matters most |
| False-escalation rate: `routine` alarms scored as substantial | operator workload |
| Share of alarms safely deprioritized | the workload benefit |
| Cost and latency per alarm | viability |

Targets are set after the baselines run, from data rather than guesses.

## Review console (prototype UI)

`docs/console_template.html` is a static, dependency-free page that shows how the result would look to an operator: a ranked alarm queue, a set-aside slider that shows the cost of deprioritizing (alarms removed vs substantial alarms missed), the agent's explanation with each cited number marked as verified against tool output, and outcomes hidden until revealed. Build it from your saved evaluation with `python scripts/build_console.py`, then open `docs/index.html`. A full explanation of every control and the data behind it is in [docs/user-guide.md](docs/user-guide.md). It is a demonstration on public data, not an operational tool.

## Final result (held-out test set, run once)

400 balanced alarms from 2025-07-01 onward (200 routine, 200 substantial), agent v3 with Claude Haiku 5.5. Higher AUC is better, 0.5 means no information.

| System | AUC | Cost per alarm |
|---|---|---|
| B1: area history | 0.660 | free |
| B2: area history + time slot | 0.655 | free |
| Agent v3: Claude Haiku 5.5 with history tools | 0.634 | about $0.0007 |

- The agent does **not** beat the free baselines. Against B2 the 95% interval is [-0.039, -0.002]; against B1 it is [-0.056, +0.006], no clear difference.
- All 3,294 numbers the agent cited match a real tool result, so its explanations are checkable. That does not show its reasoning is sound.
- Setting aside the lowest-scored 20% of alarms still misses 13-14.5% of substantial ones for every system. None of these is automation; at best a weak ranking aid.
- Limits: one model, one run, balanced samples, an effort-based label, and no alarm-type, building, video or sensor data. A larger model was not tested. A one-page write-up is in [docs/case-study.md](docs/case-study.md). Full numbers and the reasoning are in [docs/decision-log.md](docs/decision-log.md) (entries 009 and 011).

## Development results (dev set)

400 balanced dev alarms (200 routine, 200 substantial); higher AUC is better, 0.5 means no information.

| System | AUC | Cost per alarm |
|---|---|---|
| B1: area history | 0.655 | free |
| B2: area history + time slot | 0.668 | free |
| Agent: Claude Haiku 5.5 with history tools | 0.651 | about $0.0006 |

- The agent does **not** beat the free baseline: against B2 the 95% interval is [-0.033, -0.002].
- On all 33,362 labeled dev calls, B1 reaches 0.605 and B2 0.634, so even the best system is a weak ranking aid, not automation. Setting aside the lowest-scored 20% of alarms would still miss 11% of substantial ones.
- Agent v1: 93.4% of cited numbers matched a real tool result under a strict checker, but the 196 misses were all label formatting, not wrong numbers (decision log 008). Agent v2 constrains the evidence field names; its dev numbers are to be re-measured, and faithfulness is reported strict and normalized.
- Reading: the limit is the information in public data (no alarm type, building, video, or sensor data), not model capability. Details and caveats are in [docs/decision-log.md](docs/decision-log.md).

## Non-goals

- No autonomous closing of alarms; the agent recommends, a human decides.
- No claim of production readiness or real-world accuracy.
- No proprietary data, scoring logic, or customer material.

## Roadmap

- [x] Repo, PRD, data fetch and profiling
- [x] Label exploration; decision to use an operational label
- [x] Label rule, golden-set builder, leakage and time-split tests
- [x] Run the builder on real data; label validated against official dispositions
- [x] Leak-safe area-history features and baseline B1 (code and tests)
- [x] B1 on dev: weak signal (AUC 0.605 on 33,362 calls); time of day and weekends add separate signal
- [x] Baseline B2 (history + time slot); Claude agent with anchored tools and faithfulness check (code and tests)
- [x] Agent run on dev: does not beat B2; cost and faithfulness measured
- [ ] No-tools ablation, faithfulness failure analysis, optional larger-model run
- [ ] One-time held-out test run; write-up and demo
- [ ] Weather features; eval harness in CI
- [ ] Ablations, operator view, final held-out results and write-up

## Decision log

See [docs/decision-log.md](docs/decision-log.md).

## License

MIT. Data is subject to the terms of its publishers (DataSF, Open-Meteo).

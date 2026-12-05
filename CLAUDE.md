# CLAUDE.md

Project: an eval-first alarm triage experiment on public data. See README.md for the PRD and docs/label-definition.md for the label.

## Rules that must not be broken

1. **No label leakage.** The agent and any feature may use only `INPUT_FIELDS` (src/alarm_triage/golden.py). Never pass disposition, units dispatched, on-scene or available times, or the label itself for the alarm being scored. History features may use only alarms received strictly before the scored alarm.
2. **Never tune on the held-out test set.** `data/golden/test.jsonl` is run once at the end. Iterate on `dev.jsonl`.
3. **Outcomes stay in the audit file.** `data/golden/audit_outcomes.jsonl` is for audit and analysis, never for prompts or features.
4. **Keep it public-safe.** Public data only. No proprietary scoring logic, bands, customer names, or internal material.
5. **The agent recommends; a human decides.** Nothing in the code may auto-close an alarm.
6. **Secrets never touch the repo.** The API key comes only from the `ANTHROPIC_API_KEY` environment variable. Never write it to files, logs, results, or error messages.
7. **Agent tools stay anchored.** Agent tools take no address, date, or call-number arguments; history is always for the alarm being scored, at least one day back. Do not add a tool that can read outcomes or other alarms.
8. **No fabricated evidence.** Do not generate alarm narratives or sensor data (see decision log 002). Report balanced-set metrics together with natural prevalence.

## Conventions

- Python 3.11+. **Standard library only** for project code; `pytest` for tests. (The author's machine blocks compiled packages such as pandas.)
- American English in all docs and comments.
- Every prompt or model change gets an entry in `docs/decision-log.md` with eval numbers before and after.
- Run `pytest` before each commit. Commit in small steps.

## Common commands

```bash
python scripts/fetch_data.py --since 2018-01-01
python scripts/profile_data_lite.py data/raw/alarms.csv
python scripts/explore_labels_lite.py data/raw/alarms.csv
python scripts/build_golden.py data/raw/alarms.csv
python scripts/run_baselines.py        # dev period only; never reads test.jsonl
python scripts/run_agent_eval.py --limit 10   # needs ANTHROPIC_API_KEY; dev set only
python scripts/run_agent_eval.py --no-tools   # ablation
python scripts/analyze_faithfulness.py
pytest
```

## Data notes

- DataSF has one row per responding unit; always collapse to one record per call number first.
- Addresses are intersection-level, so "site history" means area history.
- The `Alarms` call type likely excludes alarms that escalated into other call types.

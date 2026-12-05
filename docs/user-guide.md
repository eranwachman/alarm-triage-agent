# Review console: user guide

The review console (`docs/index.html`) is a prototype that shows how the evaluation results would look to an operator who triages incoming fire alarms. It is a demonstration on public San Francisco data, not an operational tool. This guide explains each part of the screen: what it is, which data it uses, and how to read the result.

## 1. What you are looking at

The page replays the held-out test set: 400 alarms received from 2025-07-01 onward (200 labeled `routine`, 200 labeled `substantial`). The agent and both baselines scored each alarm using only information available at the time the alarm came in. The page then lets you rank the queue three different ways and see what would happen if the lowest-ranked alarms were set aside.

Two things to keep in mind throughout:

- **The label is a proxy for response effort, not danger.** `substantial` means a long stay (30 minutes or more) or five or more units. `routine` means no unit reached the scene, or a short stay (6 minutes or less) with four or fewer units. Calls in between were excluded. See [label-definition.md](label-definition.md).
- **The sample is balanced.** Half the alarms are substantial, which overstates how common they are in reality (about 19% of labeled alarms). Read the miss rates as a comparison between systems, not as real-world rates.

## 2. Header

| Element | What it shows | Where it comes from |
|---|---|---|
| Title | Alarm triage / review console | static |
| Center line | Number of alarms, test start date, agent version and model | the saved final test run (`FINAL_test_<model>_<version>.json`) |
| Red tag "Prototype · public SF data" | A reminder that this is a demonstration | static |

## 3. Rank queue by (three buttons)

Choose which score orders the queue. Each button shows the system's name, its role, and its AUC on the full 400-alarm test set. AUC measures how well a score separates substantial from routine alarms: 0.5 is a coin flip, 1.0 is perfect.

| Button | What it is | Data it uses | Test AUC |
|---|---|---|---|
| **1 B2 history+time** (shipped) | The recommended score. Address history, then area history, then a time-of-day and weekday adjustment. | Past alarms only, from the two years before the alarm and at least one day old; 12 time slots (4-hour block × weekday/weekend) fitted on pre-test data | 0.655 |
| **2 B1 area history** (baseline) | The same, without the time adjustment. | Past alarms at the same address, shrunk toward the station area, shrunk toward the overall rate | 0.660 |
| **3 Agent (LLM)** (compared) | Claude Haiku 5.5 given three lookup tools and asked for a probability. | The same three history tools; no outcome data for the alarm itself | 0.634 |

Why B2 is labeled "shipped": it is free, reproducible and explainable, and the evidence did not support putting an LLM in charge of the ranking. B2 was the stronger baseline on the dev set (0.668 vs 0.655); on the test set B1 and B2 are within noise of each other (0.660 vs 0.655), so the time-of-day adjustment did not clearly carry over (decision log 011). You can switch to B1 to see the difference.

All scores are shown as a number between 0 and 1: the estimated chance the alarm is substantial. B2 is stored as a log-odds value and converted to a probability so the three scores are comparable.

## 4. Set aside the lowest N% of the queue (slider and readout)

This is the main product decision on the page.

- **The slider** goes from 0% to 50% in steps of 5. It sets aside the lowest-ranked share of the queue, for example the bottom 20% (80 of 400 alarms).
- **The dashed line** in the queue marks where the set-aside group begins. Rows below it are dimmed.
- **The readout** says three things:
  - how many alarms are set aside;
  - how many routine alarms that clears (the workload saved), as a count and a share of all routine alarms;
  - how many substantial alarms it misses (the cost), as a count and a share of all substantial alarms, shown in red.

**Where the numbers come from.** The readout counts the real outcome labels of the alarms below the line. It is an evaluation view: in live use the outcomes are unknown, which is exactly why the quality of the ranking matters. It matches the deprioritization table in the final report (for example, at 20%: B1 misses 13.0%, B2 13.5%, the agent 14.5%).

**How to read it.** Slide to 20% and look at the red number. Even the best system misses more than one substantial alarm in eight, so none of these scores is safe to automate. At best it is a weak ranking aid for an operator who still decides.

## 5. Reveal outcomes (button, key `r`)

By default the real outcome is hidden, as it would be in live use. Press the button or `r` to show a tag in the queue and an outcome box in the detail panel:

- **SUB** (red): the alarm turned out substantial.
- **RTN** (green): the alarm turned out routine.

Use this to check the ranking by eye: a good score puts red tags near the top and green near the bottom. With these systems you will see plenty of both in every part of the queue, which is what AUC around 0.65 looks like.

## 6. The queue (left side)

Each row is one alarm, sorted from highest to lowest score for the chosen system.

| Column | Meaning | Data source |
|---|---|---|
| # | Rank in the current queue | computed |
| Received | Time the alarm came in | `received_dttm` from the dispatch data |
| Location | Nearest intersection (the public data only has intersection-level addresses) | `address` |
| Area | Fire station area | `station_area` |
| Score | Block bar and number for the chosen system | see section 3 |
| Tag | SUB or RTN, shown only after reveal | outcome label (evaluation only) |

Click a row, or press `j`/`k` (or the arrow keys) to move up and down.

## 7. Detail panel (right side)

It shows the selected alarm in six blocks.

### 7.1 Alarm
Call number, received time, location, neighborhood, station area and battalion. These are the only alarm-time fields the agent and baselines see. Outcome fields are never part of the inputs.

### 7.2 Scores
The three scores for this alarm side by side, with the active ranking marked "◄ ranking". Use this to see where the systems disagree.

### 7.3 Agent reasoning (explanation only)
A short written rationale the agent produced for this alarm. It is for the operator's understanding; it does not change the ranking when B2 or B1 is selected. Treat the text as an explanation to check, not as proof: the verification below covers the numbers, not whether the argument is good.

### 7.4 Cited evidence and verification
Each line is a number the agent said it relied on, in the form `tool.field` and its value, such as `address_history.n_alarms = 14`.

- **✓ matches tool output (green):** the same value appears in the output of that tool during this alarm's run.
- **✗ (red) with a reason:** the value or field did not match. The reasons are `wrong_value`, `near_miss`, `percent_scale`, `unknown_field`, `tool_not_called` and `malformed`.

The header of the block shows how many items were verified. On the final test run all 3,294 cited items across the 400 alarms matched. This is made possible by two rules in the agent: evidence field names are restricted to the exact names the tools return, and every number is checked mechanically after the fact.

What this does and does not prove: it shows the agent did not invent or misquote a number. It does not show that its reasoning from those numbers is sound.

### 7.5 Tool calls
Click to expand the raw tool outputs the agent saw: address history (alarms at this address in the last 730 days, how many had a clear outcome, how many were substantial), station-area history (the same for the area), and the time pattern (the share of substantial alarms in this alarm's time slot). All three look only at alarms received at least one day before this one. Time slots are written as a range such as `00:00-03:59|weekend`.

### 7.6 Outcome (evaluation view)
Hidden until you reveal outcomes. It then shows the alarm's actual label and its rank in the current queue.

## 8. Keyboard shortcuts

| Key | Action |
|---|---|
| `j` / `k` or arrow down / up | next / previous alarm |
| `1` `2` `3` | rank by B2 / B1 / Agent |
| `[` `]` | decrease / increase set-aside by 5% |
| `r` | reveal or hide outcomes |

## 9. A short walk-through

1. Open the page. The queue is ranked by B2 with 20% set aside. Read the red number: it shows what that decision would cost.
2. Press `3` to rank by the agent. Compare the readout: the agent misses slightly more and clears slightly fewer routine alarms.
3. Press `r` and scroll the queue. Red and green tags are mixed throughout, so no ranking is clean.
4. Select an alarm near the top, read the reasoning, and check the evidence lines are all green.
5. Open "Tool calls" to see exactly what the agent was shown.
6. Move the slider to 50%. The system clears about 60% of routine alarms but misses about 40% of substantial ones, which is too many to ignore.

## 10. What the page does not do

- It is not connected to live alarms or a dispatch system.
- It makes no calls to any AI service when you open it. Everything shown was computed earlier and embedded in the page.
- It does not know alarm type, building, occupancy, video or sensor data. The public data has none, and that is the main reason the scores are weak.
- It uses one model (Claude Haiku 5.5) from one run. A larger model was not tested.

## 11. Building and publishing the page

1. Run the evaluations so the saved final test run exists in `evals/results/`.
2. Build the page: `python scripts/build_console.py`. This reads the saved results and writes `docs/index.html`; it makes no API calls.
3. Open `docs/index.html` by double-click. It is a single self-contained file.
4. To publish on GitHub Pages, set the Pages source to the `docs/` folder of the main branch. Before publishing, confirm no API keys or raw data files are in the repository (see the decision log and CLAUDE.md).

## 12. Data and where each piece comes from

| Piece | Source |
|---|---|
| Alarm records | DataSF "Fire Department and EMS Dispatched Calls for Service" (call type Alarms, 2018 onward), one record per call |
| Labels | Derived from on-scene time, units sent, and whether any unit arrived (see [label-definition.md](label-definition.md)) |
| Test set | 400 balanced alarms from 2025-07-01 onward, sampled with a fixed seed |
| B1, B2 scores | Computed from past alarms only, with a one-day lag and a 730-day window |
| Agent score, rationale, evidence, tool log | Saved output of the single final test run |
| AUC figures | The final test summary file |

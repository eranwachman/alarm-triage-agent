# Label definition

## Task

For each automatic alarm activation (`call_type = Alarms`), predict whether it will need a **routine** or **substantial** response, using only information known when the alarm arrives.

## Why not "real fire vs false alarm"

Profiling 129,733 unique calls (2018 to mid-2026) showed:

- 98.6% have the disposition "Fire" (resolved by the fire department), so disposition cannot separate real from false alarms.
- The alarm level is 1 for every call and the priority goes 3 to 3 for 99.1%, so neither carries signal.
- The alarm level never exceeds 1, which suggests incidents that escalated are filed under another call type and are missing from this subset.

So the label is an operational proxy for response effort.

## Rule (`src/alarm_triage/labels.py`)

Per call, after collapsing the one-row-per-unit export:

| Label | Condition |
|---|---|
| `routine` | no unit reached the scene; or longest unit time on scene is 6.0 minutes or less and 4 or fewer units were dispatched |
| `substantial` | longest unit time on scene is 30.0 minutes or more; or 5+ units were dispatched and the longest stay exceeds 6.0 minutes |
| `excluded` | everything else: the middle band, a short stay with 5+ units (conflicting), or reached the scene with no usable duration |

Thresholds come from the observed distribution of the longest on-scene time (median 9 minutes, bottom quarter at about 6, top 5% at 30+) and from the standard 3-unit response (89.5% of calls).

## Known limitations

- It measures response effort, not danger. A quick real event is `routine`; a long benign standby is `substantial`.
- "Never reached the scene" mixes cancellations with possible data gaps (1.5% of calls).
- The thresholds are judgment calls. Sensitivity to them should be checked before the final run.
- Likely selection effect: escalated incidents may be filed under other call types and absent here.
- The golden sets are class-balanced, so they are not representative of real prevalence.

## Sanity check

`scripts/build_golden.py` prints label share by official disposition. Calls officially marked Cancelled, No Merit, or Duplicate should skew `routine`; if they don't, revisit the rule.

# Label definition

**Status: DRAFT. Fill in after running `scripts/profile_data.py` on real data.**

## Task

For each automatic alarm activation (`call_type = Alarms`), predict whether it is a **real incident** or a **routine/false** activation.

## Ground truth

Derived from the call's `call_final_disposition` after deduplicating to one row per call number.

| Class | Dispositions (to be confirmed from the data dictionary and profile output) |
|---|---|
| Routine / false | e.g., cancelled, no merit, unable to locate (TO VERIFY) |
| Real incident | e.g., resolved by fire department, fire, or other action taken (TO VERIFY) |
| Excluded | ambiguous or administrative dispositions (document each exclusion here) |

## Rules

1. One row per call number. If units on the same call have different dispositions, use a documented tiebreak (proposed: the most severe disposition wins).
2. Document every disposition code you map, with the count it covers.
3. Record the share of calls excluded and why. If it is large, say so in the README.

## Known limitations

- Disposition is a proxy for "real". Some real events may be coded as no-action, and some false alarms may be coded as resolved.
- This is fire-alarm data, not a security-alarm system. Conclusions about the method may transfer; the rates will not.

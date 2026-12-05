# Decision log

Each entry: what was decided, why, and the eval evidence. Newest first.

## 001 - Scope: fire-alarm activations on public data
- **Decision:** use only the `Alarms` call type from the DataSF fire calls dataset.
- **Why:** it is the closest public analog to automatic alarm triage, with real outcomes as ground truth, and it keeps the project free of proprietary material.
- **Trade-off:** narratives and verification evidence do not exist in the public data, so a synthetic layer is needed and will be disclosed.
- **Evidence:** none yet (pre-baseline).

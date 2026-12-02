---
name: status
description: Show where an AgentEDA-Parts or AgentEDA-Blocks checkout stands - maturity labels (DRAFT/CHECKED/REVIEWED), footprint state, live versus released, running check jobs. Use when asked for status, "where are we", before planning work, or after a session starts.
---
Run `agenteda status` (add `--json` when you need fields) from the repo you are in and relay the verdict line and
findings as they are. Do not compute a label yourself: labels come only from `lib.label` (AgentEDA-Parts
`docs/spec/labels.md`). A label below REVIEWED is not a failure. If jobs are running, say a CHECKED label may arrive
in a later session. Next steps: `agenteda review list` for what blocks REVIEWED, `agenteda verify` after a change.

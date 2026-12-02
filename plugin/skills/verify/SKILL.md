---
name: verify
description: Run the repo's after-change gates through `agenteda verify` (Parts - lib.check, generators, builds, tests; Blocks - env, builds, reports, sync, equations check; `--ci` runs the Blocks preflight). Use after every change and before a push or PR.
---
Run `agenteda verify [paths or benches]` (Blocks before a push: `agenteda verify --ci`). Relay the verdict line, the
first failures and the log path; read the log only for the first failure. The exit code means broken or not; a label
below REVIEWED is not broken. Fix the first failure, then rerun. Never skip a gate or use `--no-verify`.

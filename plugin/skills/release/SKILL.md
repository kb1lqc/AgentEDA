---
name: release
description: Release AgentEDA-Parts or AgentEDA-Blocks - the mentor types `/agenteda:release parts <version>` or `/agenteda:release blocks`. Shows the dry-run plan, then dispatches the release workflow, which the mentor approves at the permission prompt.
argument-hint: parts <vX.Y.Z> | blocks
disable-model-invocation: true
---
Only the mentor starts this (they typed the command; you never run it on your own). Arguments: `$ARGUMENTS`.

1. Repo: `parts` is `kb1lqc/AgentEDA-Parts` (needs a version such as `v0.14.0`; if missing, ask once), `blocks` is
   `kb1lqc/AgentEDA-Blocks` (no version: each changed block gets its own tag). Anything else: ask once.
2. Plan first: one plain command, `gh workflow run release -R <repo>` (add `-f version=<v>` for parts). `dry_run`
   defaults to true. Wait for that run (`gh run watch <id> -R <repo> --exit-status`) and relay its plan in at most five
   lines: the tags it would create and any gate that fails. A failing gate stops here.
3. Ask "release these?" Only on a plain yes: one plain command, `gh workflow run release -R <repo> -f dry_run=false`
   (plus `-f version=<v>` for parts). The permission prompt shows it; their approval is the release.
4. Watch the run and report the verdict and the tags created. For parts, offer the next step: "bump Parts to <v>" in
   AgentEDA-Blocks.
Never create a tag with git, never edit the workflow, never retry a failed release without asking.

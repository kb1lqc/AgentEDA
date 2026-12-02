# AgentEDA

Agentic EDA run from Claude Code: the plugin, the `agenteda` CLI and (later) the board template that tie
[AgentEDA-Parts](https://github.com/kb1lqc/AgentEDA-Parts) (datasheet numbers, equations, KiCad files) and
[AgentEDA-Blocks](https://github.com/kb1lqc/AgentEDA-Blocks) (reusable circuit blocks with worst-case analysis)
together. The user is the mentor (intent, constraints, library curation, review, stamps); the agent is the mentee.
Plan: [`docs/plan.md`](docs/plan.md). Tool map: [`docs/command-map.md`](docs/command-map.md).

## Install

Claude Code on your computer (after you trust the folder):

```
/plugin marketplace add kb1lqc/AgentEDA
/plugin install agenteda@agenteda
```

The AgentEDA-Parts and AgentEDA-Blocks repos declare this marketplace in `.claude/settings.json`, so Claude Code
offers the plugin when you open either one. Cloud sessions (claude.ai/code) do not read a repo's marketplaces: add
the marketplace `kb1lqc/AgentEDA` once at claude.ai/customize/plugins, then start a new session.

## What it adds

- **Skills** (one copy each): `agent-roles`, `ee-design`, `reusable-blocks`, `schematic-style`, `zener-language`,
  `zener-wrapper`; commands `/agenteda:status`, `verify`, `review`, `part`, `show`.
- **CLI** `agenteda` (the SessionStart hook puts `plugin/cli/path` on the Bash tool's PATH; the plugin has no `bin/`,
  which claude.ai refuses): `status [--brief]`, `verify [--ci]`, `review list [--by-cause |
  --layout-critical | --feeds]`, `part new | quick | status`, `jobs`, `show`. Every command prints one verdict line
  with the label and counts, at most 5 findings and a log path; `--json` has a versioned schema; the exit code means
  broken (1) or not (0), 2 for a usage error.
- **Labels**: DRAFT, CHECKED, REVIEWED and footprint state (VERIFIED, DIFF, PLACEHOLDER, UNCHECKED), computed by
  AgentEDA-Parts `lib.label` (`docs/spec/labels.md` there), never typed.
- **Hooks**: SessionStart brief (10 lines or fewer); the stamp tools are denied (agents never stamp); warnings on
  edits to generated files and on layout actions; the post-edit hook (`pcb fmt`, part checks) of the edited repo.
- **Output style** `mentee` (on while the plugin is enabled).
- **Status line** (`plugin/scripts/statusline.py`, wired in each repo's settings): session tokens and cost, the label, running
  check jobs. It shows in the terminal; the claude.ai app has no status line.

Requirements: python3.12 (or `AGENTEDA_PYTHON`), git, and checkouts of AgentEDA-Parts and AgentEDA-Blocks side by side
(Blocks reads the library at `../AgentEDA-Parts` or `$AGENTEDA_PARTS`). Tests: `python3 -m unittest discover -s tests`.

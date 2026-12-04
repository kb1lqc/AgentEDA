# AgentEDA: plugin and CLI rules

The Claude Code plugin (`plugin/`: `skills/`, `hooks/`, `output-styles/`, `scripts/`) and the `agenteda` CLI
(`plugin/cli/path/agenteda`, `plugin/cli/agenteda/`) that drive AgentEDA-Parts and AgentEDA-Blocks; the marketplace is
`.claude-plugin/marketplace.json`. Plan: `docs/plan.md` (the source of truth for the epic); tool map:
`docs/command-map.md`. I review every PR.

## Autonomy (`docs/plan.md`, "Autonomy policy")
- **Agent alone:** work inside the confirmed intent; branches, commits, pushes, PRs (log decisions in the PR).
- **Ask (one decision card):** leaving the scope; architecture; a trade-off the plan does not settle.
- **Mentor only:** merging to `main`; release tags; human stamps; confirming `design.toml`.

## Rules
- Deterministic first: the CLI wraps the repos' own tools (`docs/command-map.md`); it never recomputes a number or a
  label itself. Labels come from AgentEDA-Parts `lib.label` only.
- Output contract (every command): one verdict line, at most 5 findings, a log path, `--json` with a versioned schema,
  exit 0 not broken, 1 broken, 2 usage. A change to the contract bumps the schema and its test.
- Stdlib-only Python 3.12; the CLI runs repo tools with `$AGENTEDA_PYTHON` or python3.12.
- One copy of each skill, here. Skills stay short and load reference files on demand. CLAUDE.md files stay 40 lines or
  fewer; SessionStart prints 10 lines or fewer.
- Hooks are convenience, except the stamp-tool deny. A warning never blocks.

## After every change
`python3 -m unittest discover -s tests` and `.github/scripts/validate-plugin.sh` (strict validation of `.` and `plugin`, minus the accepted no-version warning; CI runs both). After a push, read the
PR's CI result; the work is not done until it is green.

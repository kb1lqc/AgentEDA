# AgentEDA

[![ci](https://github.com/kb1lqc/AgentEDA/actions/workflows/ci.yml/badge.svg)](https://github.com/kb1lqc/AgentEDA/actions/workflows/ci.yml)

Electronics design run from Claude Code. You are the **mentor**: you set the intent and constraints, curate the
library, review, stamp, merge and tag. The agent is the **mentee**: it does the work, reports in short verdict lines,
pushes back with evidence, and asks you one decision at a time.

This repo is the front door: the Claude Code plugin and the `agenteda` command-line tool. They drive two repos:

| Repo | What it holds |
|---|---|
| [AgentEDA-Parts](https://github.com/kb1lqc/AgentEDA-Parts) | The component library: datasheet numbers with page cites, datasheet equations, KiCad files, generated Zener wrappers |
| [AgentEDA-Blocks](https://github.com/kb1lqc/AgentEDA-Blocks) | Reusable circuit blocks, each with a worst-case analysis, a test bench and a reference schematic |

Plan: [`docs/plan.md`](docs/plan.md). How each old tool maps to a command: [`docs/command-map.md`](docs/command-map.md).

## Get started

### In the cloud (claude.ai/code): nothing to install locally

1. Once per account: open [claude.ai/customize/plugins](https://claude.ai/customize/plugins), choose **Add
   marketplace**, enter `kb1lqc/AgentEDA`, and turn on **agenteda**. Leave "Sync automatically" on.
2. Once per cloud environment: give it the tools the repos' scripts need (pcb at CI's pins, Python 3.12 with matplotlib,
   zsh, poppler, KiCad through docker). Put this one line in the environment's **setup script**, and allow the hosts
   `github.com`, `raw.githubusercontent.com`, `release-assets.githubusercontent.com`, `objects.githubusercontent.com`,
   `registry-1.docker.io`, `auth.docker.io` and `production.cloudflare.docker.com`:

   ```sh
   curl -fsSL https://raw.githubusercontent.com/kb1lqc/AgentEDA/main/plugin/scripts/setup-env.sh | bash
   ```

   The script reads the pins from the repos' own CI files, so it never goes stale. A session without it still opens;
   its brief then carries one `[env]` line naming what is missing, and `agenteda doctor` lists it.
3. Start a new Claude Code session with **AgentEDA-Blocks** and **AgentEDA-Parts** selected. Use just one of them if
   that is all the work needs.
4. The session opens with a short AgentEDA brief: each repo's label line. Start talking (see the test drive below).

Blocks' analyses read the library at the version pinned in `analysis/_zl.py` (`PARTS_VERSION`). In the cloud, both repos
are cloned from `main`. Ask the agent to "check out the pinned library version" before it runs Blocks gates; it runs
`git -C ../AgentEDA-Parts checkout <PARTS_VERSION>`.

### On your computer

You need [Claude Code](https://code.claude.com), git, [`uv`](https://docs.astral.sh/uv/) (`brew install uv`, or
`curl -LsSf https://astral.sh/uv/install.sh | sh`; it fetches Python 3.12 if your machine lacks it),
[`pcb`](https://docs.pcb.new) 0.4.x, and KiCad 10 (for schematics only). `agenteda doctor` checks them against what CI pins.

```sh
mkdir agenteda-work && cd agenteda-work
git clone https://github.com/kb1lqc/AgentEDA-Blocks.git
git clone --branch "$(sed -n 's/^PARTS_VERSION = "\(.*\)"/\1/p' AgentEDA-Blocks/analysis/_zl.py)" \
  https://github.com/kb1lqc/AgentEDA-Parts.git AgentEDA-Parts
uv venv --python 3.12 .venv && uv pip install --python .venv matplotlib && source .venv/bin/activate
cd AgentEDA-Blocks && claude
```

Trust the folder when Claude Code asks. Both repos declare this plugin in their `.claude/settings.json`, so Claude Code
offers to install it. If it does not, run these two commands inside Claude Code:

```
/plugin marketplace add kb1lqc/AgentEDA
/plugin install agenteda@agenteda
```

Restart Claude Code after installing. In the terminal, the status line shows the model, the session's tokens and cost,
the label and running check jobs.

`AgentEDA-Parts` next to Blocks is the pinned, clean checkout that Blocks analyses read. To change the library itself,
use a second clone of AgentEDA-Parts on a branch, and start Claude Code there.

## Test drive (10 minutes)

Ask in plain words; the agent picks the right skill. You can also type the slash commands. Each step names what to
expect, so you can tell it works.

| # | Ask | What happens |
|---|---|---|
| 1 | "Where do things stand?" or `/agenteda:status` | One verdict line per repo, such as `DRAFT · 2 of 2 reports DRAFT`, and the label of each report. Nothing is called final unless the label says REVIEWED. |
| 2 | "What has to be checked by a person before the TPS48000 block can be REVIEWED?" | `agenteda review list --feeds` and `--by-cause`: unstamped datasheet rows, unstamped formulas and unverified footprints, grouped. |
| 3 | "Is INA229AIDGS safe to use?" | `agenteda part status INA229AIDGS`: its label (for example `DRAFT · fp UNCHECKED`), whether every row that matters is checked, and why the label is not higher. |
| 4 | "Run the gates." | `agenteda verify`: the repo's own checks, one PASS or FAIL line, the first failures and a log path. |
| 5 | "Stamp INA229AIDGS:vs_abs." (in AgentEDA-Parts) | A permission prompt shows the exact stamp command. Your approval is the stamp; without it nothing is written. See "Stamp rows" below. |
| 6 | "Show me the INA229 bench schematic." | `agenteda show INA229HighSideMonitor sheets`: PNG paths of the sheets. Needs KiCad's `kicad-cli`. |
| 7 | "What would it take to add part X?" (in AgentEDA-Parts) | The agent explains the quick import: vendor symbol in `docs/vendor/<Value>/`, then `agenteda part quick`. A part you did not name triggers a decision card first. |

The same commands work in a terminal, outside Claude Code. After one session has run, the CLI is at
`<plugin>/cli/path/agenteda`. Add `--json` for scripts. Exit codes: 0 means not broken, 1 broken, 2 a usage error.

## Worked examples (all in Claude Code)

Each example is the shortest working path: what to type, what runs, what you read. Every one costs few tokens because
the commands print a verdict line, at most five findings and a log path, never a whole log or file.

**Token habits that hold everywhere**
- Ask for the verdict, not the explanation: "status", "run the gates", "what blocks REVIEWED?".
- Name the item: `INA229AIDGS:vs_abs`, `TPS48000HighSideSwitch`. Naming skips the agent's search.
- Do not ask the agent to read datasheets, logs or generated files. It reads summaries; open the log path yourself.
- One row, one card, one verdict per turn when reviewing. Use `/clear` between unrelated jobs.
- Numbers come from a run or a cite. If the agent states one without either, ask "which run?".

### 1. Start of day (about 3 lines of output)
```
status
```
Runs `agenteda status`: one line per repo, such as `DRAFT · 2 of 2 reports DRAFT · v0.13.0 library`, and one line per
block with its footprint, part, row and formula counts. The session-start brief already shows this, so in a new session
you can skip asking.

### 2. What is left before REVIEWED
```
what blocks INA229HighSideMonitor, by cause
```
Runs `agenteda review list --by-cause`: a table of rows with no stamp, stale stamps, machine stamps, footprint state and
formulas. `--feeds` shows which block each item feeds; `--layout-critical` shows footprints and pinouts.

### 3. Stamp rows (you check, the agent writes)
Work in the AgentEDA-Parts clone, on a branch; start Claude Code there.

1. **Look.** `show me INA229AIDGS:vs_abs` runs `agenteda review show INA229AIDGS:vs_abs`. It opens the row's datasheet
   crop in your viewer, row boxed in red, and prints one short card: part and key, datasheet file and page, value and
   conditions. If it says "no local datasheet", give the link or path once; it offers the library's URL.
2. **Judge.** Compare the card with the image. Reply `ok`, or what is wrong. A wrong row goes back as a fix, not a stamp.
3. **Stamp.** Say "stamp the ok rows". The agent runs one `stamp.py` command with `--approved-in-claude-code` and the
   `INA229AIDGS:<key>` rows you confirmed. Claude Code's permission prompt shows that exact command: read the row
   list, and approve only if it is the rows you confirmed. The stamp is your GitHub login, the day and the row's hash.
   In your own shell, run the same command without the flag.
4. **PR.** Say "commit and PR". The stamp command already ran `tools/verify.py --regen` on the stamped parts and printed
   its one `regen: PASS` line, so the stamps are re-pinned and each README rewritten. The agent commits, pushes and opens
   the PR. If the line says `FAIL`, the stamps are written but the regeneration failed: ask the agent to rerun the
   command it printed and fix what it names. (`--no-regen` skips the step; a stale README is what turns `verify` red.)
5. **CI.** The PR author must equal the stamp's login and `verify` must be green. You merge.

Equation stamps and footprint verification are different: the agent never runs them. It lists what needs a person
(`review list`) and you stamp in your own shell.

### 4. Release the library, then pick it up in Blocks
1. **Tag.** You trigger the release; agents never tag. Type this at Claude Code's prompt (the `!` runs it as you, not the
   agent): `! gh workflow run release -R kb1lqc/AgentEDA-Parts -f dry_run=false -f version=v0.14.0`. The workflow runs the
   full gate and creates the tags. Leave out `-f dry_run=false` to see the plan first.
2. **Bump PR.** Blocks' `bump-parts` workflow notices the new tag within 6 hours (run it by hand to skip the wait) and opens
   "Bump AgentEDA-Parts to v0.14.0": it pins `PARTS_VERSION` and every dependency tag, rebuilds, regenerates reports,
   restamps sheet hashes and re-exports PDFs on CI's own toolchain. Nothing to type.
3. **Review.** Say "check the bump PR". The agent reads the PR's CI result and reports the verdict line, any change to a
   reported number, and the label counts. You merge. Then `git checkout main && git pull`, and put the library on the
   new tag: `git -C ../AgentEDA-Parts checkout v0.14.0`.

By hand, if the workflow is off or failed: "bump Parts to v0.14.0" makes the agent run
`python3 tools/bump_library.py v0.14.0 --commit`, `agenteda verify`, push and open the same PR.

If preflight says `PARITY MISMATCH`, your local `pcb` or Python differs from CI's. That is not a pass; CI's result on the
PR decides. `agenteda doctor` lists the difference.

### 5. Add a part
In AgentEDA-Parts: "add part <Mfr> <Value>, datasheet <URL>". For a part you named, the agent runs
`agenteda part quick <Mfr> <Value> --datasheet-url URL` and reports its label (DRAFT, footprint PLACEHOLDER or
UNCHECKED). A part you did not name triggers one decision card first. `part status <Value>` says why it is not higher.

### 6. See the design
`show INA229HighSideMonitor pdf` prints the schematic PDF path; `sheets` prints PNG paths; `report` prints the
design-analysis PDF path. Open the file yourself; do not ask the agent to describe it.

### 7. After any change
"Run the gates" runs `agenteda verify` (Blocks: env, builds, reports, sync); before a push or PR, `agenteda verify --ci`.
After the push, "check CI": the agent reads the PR's result, and the work is not done until it is green.

### Keeping the plugin up to date
A marketplace you added yourself does not update by itself. When the AgentEDA repo changes, run in Claude Code:

```
/plugin marketplace update agenteda
/reload-plugins
```

The first prints how many plugins were bumped (`0` means you are current); the second applies it to the open session. A
new session loads it anyway. `plugin.json` carries no `version`, so Claude Code versions the plugin by the commit: every
merge to `main` is an update, with no bump to remember. Updating stays manual on purpose; auto-update is off.

## Labels: how far a result can be trusted

Every part, report and status line carries two labels. They are computed by AgentEDA-Parts `lib.label`, never typed
([labels spec](https://github.com/kb1lqc/AgentEDA-Parts/blob/main/docs/spec/labels.md)).

| Design maturity | Meaning |
|---|---|
| `DRAFT` | A part is a quick import or uses a text-derived number, a footprint is not verified, or a library check fails |
| `CHECKED` | Every machine check passes and every footprint is verified; some datasheet rows or formulas are not stamped yet |
| `REVIEWED` | `CHECKED`, and a person has stamped every row and formula the result uses |

| Footprint state | Meaning |
|---|---|
| `VERIFIED` | The footprint's pads match the datasheet's land-pattern rows |
| `DIFF` | They differ; the differences are listed |
| `PLACEHOLDER` | A KiCad stock footprint matched by package, not yet checked against the datasheet |
| `UNCHECKED` | No land-pattern check yet |

A label below REVIEWED is not a failure. Releases are allowed at any label; the label says what a release is worth.

## Who does what

| Agent alone | Asks you first (one decision card) | Only you |
|---|---|---|
| Work inside the agreed intent; standard-series values; DRAFT imports of parts you named; branches, commits, pushes, PRs | Scope changes, topology, a trade-off the constraints don't settle, a margin below target, parts you didn't name, MCU pin moves | Stamps, merging to `main`, release tags |

The plugin enforces the stamp rule: a hook refuses the review-page and equation-stamp tools to the agent. A row stamp is
written only by the one `stamp.py --approved-in-claude-code` command that you approve at Claude Code's permission
prompt; the stamp line then says it was made that way.

## Commands

| Command | What it does |
|---|---|
| `agenteda status [--brief]` | Labels, live versus the last release, check jobs (`--brief`: the session-start summary) |
| `agenteda verify [--ci]` | The repo's after-change gates; `--ci` runs Blocks' preflight (CI's steps) |
| `agenteda review list [--by-cause \| --layout-critical \| --feeds]` | What stands between a result and REVIEWED |
| `agenteda part new \| quick <Mfr> <Value> --datasheet-url URL` | Scaffold a part; `quick` is a fast DRAFT import (`--stock-footprint Lib:Name`, `--pdf`) |
| `agenteda part status <Value>...` | A part's label and release status |
| `agenteda jobs [start verify \| part-check <Value> \| resume]` | Background checks; a job a session ended resumes in the next |
| `agenteda show <Bench> [sheets \| pdf \| report]` | Render a bench; prints the paths |

Each command prints one verdict line with the label and counts, at most 5 findings, and a log path. `--json` gives a
versioned schema.

## What the plugin contains

- **Skills:** `agent-roles`, `ee-design`, `reusable-blocks`, `schematic-style`, `block-diagram`, `zener-language`, `zener-wrapper`, and
  the command skills `status`, `verify`, `review`, `part`, `show`. This is the one copy; the repos no longer carry
  their own.
- **Hooks:**
  - a session-start brief of 10 lines or fewer, which also puts `agenteda` on the shell's PATH;
  - the stamp-tool refusal;
  - warnings on edits to generated files and on layout actions;
  - `pcb fmt` and part checks after an edit.
- **Output style `mentee`:** verdict first, no arithmetic in prose, and pushback with evidence.
- **Status line:** `plugin/scripts/statusline.py`, wired in each repo's settings. It is terminal only; the claude.ai
  app shows no status line.

On claude.ai chat, only the skills apply. Claude Code sessions, local and cloud, get all of it.

## Troubleshooting

| Symptom | Fix |
|---|---|
| No AgentEDA brief at session start | The plugin is not on: check `/plugin` (local) or claude.ai/customize/plugins (cloud), then start a new session |
| `agenteda: command not found` | The session-start hook adds it to PATH; start a new session. Or run `<plugin>/cli/path/agenteda` directly |
| `no label (this library release predates lib.label)` | The library checkout is older than v0.12.0; check out the version in `analysis/_zl.py` |
| `is not a clean checkout of vX.Y.Z` | `git -C ../AgentEDA-Parts checkout <PARTS_VERSION>`, with no local changes there |
| Equation states read `UNKNOWN` | Use Python 3.12 (set `AGENTEDA_PYTHON` if `python3.12` is not on PATH) |
| `show` fails | Install KiCad 10, or set `KICAD_CLI` to its `kicad-cli` |
| claude.ai says a plugin "failed validation" | Click the message for the reason; a plugin with a `bin/` folder is refused there |

## Developing the plugin

Layout: `.claude-plugin/marketplace.json` (the marketplace) and `plugin/` (the plugin). Repo rules: `CLAUDE.md`.

```sh
python3 -m unittest discover -s tests
.github/scripts/validate-plugin.sh
```

CI runs both. To try a local change, run `/plugin marketplace add /path/to/AgentEDA` and
`/plugin install agenteda@agenteda`, then restart Claude Code.

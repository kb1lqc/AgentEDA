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
git -C AgentEDA-Blocks config core.hooksPath tools/git   # commit checks: env and schematic IN SYNC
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

`AgentEDA-Parts` next to Blocks is the pinned, clean checkout that Blocks analyses read. Never edit it. To change the
library itself (add a part, stamp rows), make a second clone on a branch and start Claude Code there:

```sh
git clone https://github.com/kb1lqc/AgentEDA-Parts.git AgentEDA-Parts-dev   # from agenteda-work
cd AgentEDA-Parts-dev && git switch -c <branch> && claude
```

## First session (10 minutes)

Ask in plain words; the agent picks the right skill. You can also type the slash commands. Each step names what to
expect, so you can tell it works. Only step 5 writes stamps, and only if you approve it; `verify` and `show pdf` can
regenerate tracked reports and PDFs, which `git status` shows.

| # | Ask | What happens |
|---|---|---|
| 1 | "Where do things stand?" or `/agenteda:status` | One verdict line per repo, such as `DRAFT · 2 of 2 reports DRAFT`, and the label of each report. Nothing is called final unless the label says REVIEWED. |
| 2 | "What has to be checked by a person before the TPS48000 block can be REVIEWED?" | `agenteda review list --feeds` and `--by-cause`: unstamped datasheet rows, unstamped formulas and unverified footprints, grouped. |
| 3 | "Is INA229AIDGS safe to use?" | `agenteda part status INA229AIDGS`: its label (for example `DRAFT · fp UNCHECKED`), whether every row that matters is checked, and why the label is not higher. |
| 4 | "Run the gates." | `agenteda verify`: the repo's own checks, one PASS or FAIL line, the first failures and a log path. |
| 5 | "Stamp INA229AIDGS:vs_abs." (in your AgentEDA-Parts-dev clone) | A permission prompt shows the exact stamp command. Your approval is the stamp; deny it and nothing is written. See example 3. |
| 6 | "Show me the INA229 bench schematic." | `agenteda show INA229HighSideMonitor sheets`: PNG paths of the sheets. Needs KiCad's `kicad-cli`. |
| 7 | "What would it take to add part X?" (in AgentEDA-Parts-dev) | The agent explains the quick import: vendor symbol in `docs/vendor/<Value>/`, then `agenteda part quick`. A part you did not name triggers a decision card first. |

If a step fails with a missing tool, say "doctor": `agenteda doctor` lists each tool against the version CI pins.

The same commands work in a terminal, outside Claude Code. After one session has run, the CLI is at
`<plugin>/cli/path/agenteda`. Add `--json` for scripts. Exit codes: 0 means not broken, 1 broken, 2 a usage error.

## Examples (all in Claude Code)

Each example is the shortest path that works: what to say, what runs, and what you read or decide. The commands print
a verdict line or a short table, at most five findings and a log path. They never print a whole log or file, so every
example uses few tokens.

| # | Example | Where to start Claude Code |
|---|---|---|
| 1 | [Every session](#1-every-session) | AgentEDA-Blocks or AgentEDA-Parts-dev |
| 2 | [Add a part](#2-add-a-part) | AgentEDA-Parts-dev, on a branch |
| 3 | [Verify a part parameter](#3-verify-a-part-parameter-stamp-a-row) | AgentEDA-Parts-dev, on a branch |
| 4 | [Create a reusable block](#4-create-a-reusable-block-the-ina229-path) | AgentEDA-Blocks, on a branch |
| 5 | [A larger circuit made of blocks](#5-a-larger-circuit-made-of-blocks-a-board) | AgentEDA-Blocks (or your own board repo) |
| 6 | [Release the library, then pick it up in Blocks](#6-release-the-library-then-pick-it-up-in-blocks) | both |

**Token habits that hold everywhere**
- Ask for the verdict, not the explanation: "status", "run the gates", "what blocks REVIEWED?".
- Name the item: `INA229AIDGS:vs_abs`, `TPS48000HighSideSwitch`. Naming skips the agent's search.
- Do not ask the agent to read datasheets, logs or generated files. It reads summaries; open the log path yourself.
- One row, one card, one verdict per turn when reviewing. Use `/clear` between unrelated jobs.
- Numbers come from a run or a cite. If the agent states one without either, ask "which run?".

### 1. Every session

| When | Say | What runs, what you read |
|---|---|---|
| Start | nothing | The session-start brief already shows `agenteda status`: one line per repo, such as `DRAFT · 2 of 2 reports DRAFT · v0.13.0 library`, and one line per block with footprint, part, row and formula counts. |
| Planning | "what blocks INA229HighSideMonitor, by cause" | `agenteda review list --by-cause`: rows with no stamp, stale stamps, machine stamps, footprint state, formulas. `--feeds` shows which block each item feeds; `--layout-critical` shows footprints and pinouts. |
| After any change | "run the gates" | `agenteda verify`. Blocks: env, builds, reports, sync and `equations.py check`. Parts: `lib.check`, generators, builds, tests. You get one PASS or FAIL line. |
| To see it | "show INA229HighSideMonitor pdf" | The schematic PDF path (`sheets`: PNG paths; `report`: the design-analysis PDF). Open the file yourself. |
| Before a push | "get it ready to push" | `agenteda verify --ci` (Blocks' `tools/preflight.py`, CI's steps in one verdict). `PARITY MISMATCH` means your local `pcb` or Python differs from CI's. That is not a pass; CI's result on the PR decides. |
| After a push | "check CI" | The agent reads the PR's CI result. The work is not done until it is green. You merge. |

### 2. Add a part
Start in AgentEDA-Parts-dev, on a branch.

1. **Ask.** "Add part TexasInstruments INA229AIDGS, datasheet <URL>." A part you did not name gets one decision card
   first. The agent asks you once for the datasheet link or file, so you confirm it is the intended part.
2. **Files.** Put the vendor symbol (and footprint) in `docs/vendor/<Value>/` and the PDF in `docs/datasheets/`. Both
   folders are git-ignored and never committed.
3. **Import.** The agent runs `agenteda part quick <Mfr> <Value> --datasheet-url URL`. Add `--stock-footprint Lib:Name`
   to use a KiCad stock footprint (state PLACEHOLDER) and `--pdf docs/datasheets/<file>.pdf` to check the symbol's pins
   against the datasheet pin table. You get the label (`DRAFT · fp UNCHECKED` or `PLACEHOLDER`), and a background
   part-check job starts.
4. **Fill.** The agent fills `[part]`, each pin's function and cite, and only the rows the design needs, from the page
   images (library `docs/briefs/extractor.md`). It never types a number from memory. For a full import instead of a
   quick one: `agenteda part new`, then `docs/briefs/orchestrator.md`.
5. **Gate and PR.** "Run the gates", then "commit and PR". The PR holds the part and its generated files, with no
   stamps. A bot comment shows `<k> of <n> rows that matter checked`. "Is INA229AIDGS safe to use?" runs
   `agenteda part status` and says why the label is not higher.

Next, a person checks the rows (example 3), and the library is released (example 6) before a block can use the part.

### 3. Verify a part parameter (stamp a row)
Start in AgentEDA-Parts-dev, on a branch. You check the row and the agent writes the stamp.

1. **Look.** "Show me INA229AIDGS:vs_abs" runs `agenteda review show INA229AIDGS:vs_abs`. It opens the row's datasheet
   crop in your viewer, with the row boxed in red, and prints one short card: part and key, datasheet file and page,
   value and conditions. If it says "no local datasheet", give the link or path once; it offers the library's URL. To go
   through every row one block reads: "show the rows INA229HighSideMonitor reads" (`review show --block <Bench>`).
2. **Judge.** Compare the card with the image: value and sign, unit, the min, typ and max columns, conditions,
   footnotes, and the cite. Reply `ok`, or say what is wrong. A wrong row goes back as a fix, never a stamp.
3. **Stamp.** Say "stamp the ok rows". The agent runs one `stamp.py` command with `--approved-in-claude-code` and the
   `INA229AIDGS:<key>` rows you confirmed. Claude Code's permission prompt shows that exact command. Read the row list,
   and approve only if it is the rows you confirmed. The stamp is your GitHub login, the day and the row's hash.
4. **PR.** Say "commit and PR". The stamp command already ran `tools/verify.py --regen` on the stamped parts and printed
   its one `regen: PASS` line. The agent commits, pushes and opens the PR. If the line says `FAIL`, the stamps are
   written but regeneration failed: ask the agent to rerun the command it printed.
5. **CI.** The PR author must equal the stamp's login, and `verify` must be green. You merge.

Prefer a browser page with tick boxes? In your own terminal: `python3 tools/review.py INA229AIDGS` (or
`--block INA229HighSideMonitor --blocks-repo ../AgentEDA-Blocks`). Its **Stamp N rows and open PR** button does steps 3
to 4. Equation stamps and footprint verification are always yours, in your own shell. The agent never runs them.

### 4. Create a reusable block (the INA229 path)
Start in AgentEDA-Blocks, on a branch. This is how `INA229HighSideMonitor` was built. The block's rules are
`docs/spec/blocks.md` ("New block checklist") and [CONTRIBUTING](https://github.com/kb1lqc/AgentEDA-Blocks/blob/main/CONTRIBUTING.md).
Schematic phase only: no layout.

1. **Intent.** Say what the block must do and the limits it must meet, for example "New block INA229HighSideMonitor:
   measure current, voltage, power and energy on a 12-40 V, 6 A rail, report over SPI; use the INA229." The agent
   writes `blocks/<Block>/spec.md`: purpose, ports from the standard table, settings with valid ranges, the part list
   with a reason for each part, and the requirements to bound. Whatever your intent does not settle (topology, a
   trade-off, a part you did not name) comes back as one decision card. You answer it.
2. **Parts.** Every part comes from a released library. A missing part is example 2 in AgentEDA-Parts, then a release
   and a bump here (example 6).
3. **Circuit and bench.** The agent writes `<Block>.zen` (ports and configs), `reference.zen`, `pcb.toml` (through
   `pcb add`), `benches/<Block>/bench.zen` and `params.json`. Each analysis-only input has a stated basis. Gates:
   `pcb build -Dwarnings benches/<Block>/bench.zen` is clean, and `python3 tools/bind.py --init <Block>` drafts
   `topology.toml`, which ties the analysis to the circuit.
4. **Equations, then analysis.** `python3 tools/equations.py new-block <Block>`. Every reported calculation becomes a
   registered equation that `analysis.py` calls. The analysis writes the bench report, `design-analysis.md` with a PDF,
   and judges every requirement with a margin. A margin below target comes to you as a decision card.
5. **Schematic.** This follows the library's `docs/briefs/schematic-capture.md`. You make the naming, port, note and box
   decisions once. A generator script then places every part (for INA229, `benches/INA229HighSideMonitor/arrange_sheet.py`),
   followed by `update_notes.py` twice, `export_pdf.sh`, and `check_sync.sh`, which must print `IN SYNC`. Notes carry
   numbers only from the spec and the report. Say "show INA229HighSideMonitor pdf" to look.
6. **Gates and PR.** "Run the gates" also covers `verify --schematic`. Then "get it ready to push". The PR text names
   every UNVERIFIED net, waiver and open item, and the agent reads CI.
7. **Your part.** Review the formulas in your own terminal: `python3 tools/equations.py review <Block>` opens one card
   per formula and a **Stamp** button. Then stamp the datasheet rows the block reads (example 3, `--block`), merge, and
   tag the block: `! gh workflow run release -R kb1lqc/AgentEDA-Blocks -f dry_run=false`. Leave out the flag to see
   the plan first.

A new block is DRAFT while any part it uses is DRAFT (a quick import, a footprint not verified, a failing library
check). It reaches
REVIEWED only when every row and formula it uses carries your stamp.

### 5. A larger circuit made of blocks (a board)
A board connects released blocks, pulled in by URL at a version and used unchanged. The first board is
`boards/FourStringSwitchMonitor` in AgentEDA-Blocks: one 28 V input feeds four strings, each a `TPS48000HighSideSwitch`
then an `INA229HighSideMonitor`, with one host header. It is in
[PR #38](https://github.com/kb1lqc/AgentEDA-Blocks/pull/38), not yet on `main`. Read its PR text as the worked example.

1. **Intent.** "New board: one 28 V input feeding four strings, each TPS48000HighSideSwitch then
   INA229HighSideMonitor; one host header with shared SPI." The agent comes back with one card for hierarchy, string
   order, connectors and the host interface. PR #38 lists the answers it applied.
2. **Composition.** The board `.zen` imports each block by URL, for example
   `Module("github.com/kb1lqc/AgentEDA-Blocks/blocks/INA229HighSideMonitor/INA229HighSideMonitor.zen")`. In another repo,
   pull the block in first with `pcb add github.com/kb1lqc/AgentEDA-Blocks/blocks/<Block>@<version>`. A repeated
   channel is one wrapper module (`SwitchString.zen`) instanced four times. Every port net declares its voltage range.
   Gate: `pcb build -Dwarnings` is clean.
3. **Block diagram.** "Make a block diagram of the board" uses the `block-diagram` skill. It writes a TOML spec, which
   is rendered to SVG. The board's top sheet is that block diagram.
4. **Schematic reuse.** Block internals are never re-arranged on a board. The agent stamps each block's reference
   sheet into each instance (`tools/schematic/stamp_block.py`; `--parent` for block sheets nested in a channel sheet,
   added in PR #38), then arranges the root and channel sheets with the board's script. It applies twice, diffs the
   netlist and runs ERC (`docs/spec/blocks.md`, "Schematic reuse").
5. **Per-instance analysis.** Each block's analysis runs with the board's own values:
   `python3 blocks/<Block>/analysis.py --params <instance.json> --out <dir> --instance <NAME>`, from a checkout at the
   block's tag. A board-level runner, for results that span blocks, is not built yet. PR #38's notes cite the bench
   reports instead. That is why it flags its main open item: the TPS overvoltage ladder is the 12 V bench ladder, so
   at 28 V the switch would sit in overvoltage. Treat any bench number reused at a different operating point as an
   open item until the instance analysis runs.

### 6. Release the library, then pick it up in Blocks
1. **Tag.** You trigger the release; agents never tag. Type this at Claude Code's prompt (the `!` runs it as you, not the
   agent): `! gh workflow run release -R kb1lqc/AgentEDA-Parts -f dry_run=false -f version=v0.14.0`. The workflow runs the
   full gate and creates the tags. Leave out `-f dry_run=false` to see the plan first.
2. **Bump PR.** In AgentEDA-Blocks say "bump Parts to v0.14.0". The agent runs
   `python3 tools/bump_library.py v0.14.0 --commit` (pins `PARTS_VERSION` and every dependency tag, rebuilds, regenerates
   reports, restamps sheet hashes, re-exports PDFs), then `agenteda verify`, pushes and opens "Bump AgentEDA-Parts to
   v0.14.0" with a table of old and new tags.
3. **Review.** The agent reads the PR's CI result and reports the verdict line, any change to a reported number, and the
   label counts. You merge. Then `git checkout main && git pull`, and put the library on the new tag:
   `git -C ../AgentEDA-Parts checkout v0.14.0`.

### Keeping the plugin up to date
Claude Code updates a marketplace you added yourself only if you turn on auto-update for it (`/plugin`,
Marketplaces). To update by hand, run in Claude Code:

```
/plugin marketplace update agenteda
/reload-plugins
```

The first prints how many plugins were bumped (`0` means you are current); the second applies it to the open session. A
new session loads it anyway. `plugin.json` carries no `version`, so Claude Code versions the plugin by the commit: every
merge to `main` is an update, with no bump to remember.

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
| `agenteda review show <Part>[:<key>] \| --block <Bench>` | A row's datasheet crop and one card, for you to judge |
| `agenteda doctor` | Each tool the repos' scripts need, against the version CI pins (read-only; never installs) |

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

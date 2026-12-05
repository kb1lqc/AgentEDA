# Reference: what the agent runs

You work in Claude Code ([README](../README.md)). This page is what sits underneath, for anyone who wants to look:
the setup by hand, the `agenteda` command-line tool the skills call, what the plugin contains, and how to develop it.

## Cloud environment in detail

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

## Setup by hand (what "set me up" does)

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
  the command skills `status`, `verify`, `review`, `part`, `show`, `setup` ("set me up"), and `release`, which only
  the mentor can start (`/agenteda:release parts <version>` or `blocks`; the model cannot invoke it). This is the one
  copy; the repos no longer carry their own.
- **Hooks:**
  - a session-start brief of 10 lines or fewer, which also puts `agenteda` on the shell's PATH;
  - the stamp rule: a row stamp (`tools/stamp.py`) or a formula stamp (the `stamp` subcommand of `tools/equations.py`)
    runs only as one plain command with `--approved-in-claude-code`, and the mentor approves it at the permission
    prompt; the browser review pages and every other stamp route are refused; a release dispatch
    (`gh workflow run release`) always asks the mentor;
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

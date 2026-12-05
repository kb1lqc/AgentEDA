---
name: setup
description: Set up an AgentEDA workspace from inside Claude Code - clone AgentEDA-Blocks, the pinned AgentEDA-Parts and a Parts-dev clone, make the Python 3.12 venv, set the git hooks, install the tools the repos pin, then `agenteda doctor`. Use when the person says "set me up", "get started", or a session brief shows an `[env]` line.
---
Goal: a folder holding `AgentEDA-Blocks/`, `AgentEDA-Parts/` (clean, at Blocks' `PARTS_VERSION`), `AgentEDA-Parts-dev/`
(for library changes), and `.venv/` (Python 3.12 with matplotlib), with every tool `agenteda doctor` checks. Work in
the folder Claude Code was opened in, or its parent when that is already `AgentEDA-Blocks` or `AgentEDA-Parts*`. Skip
any step already done; never delete or reset an existing checkout (report it and continue).

1. Clone `https://github.com/kb1lqc/AgentEDA-Blocks.git`. Read `PARTS_VERSION` from `AgentEDA-Blocks/analysis/_zl.py`
   and clone `https://github.com/kb1lqc/AgentEDA-Parts.git` at that tag as `AgentEDA-Parts`; never edit it. Clone it
   again as `AgentEDA-Parts-dev` (on `main`).
2. Python: if `uv` is missing, install it (macOS: `brew install uv`; else the official installer from astral.sh, after
   saying so). Then `uv venv --python 3.12 .venv` and `uv pip install --python .venv matplotlib`. Tell the person
   nothing about activating it: the agent uses `.venv/bin/python` (set `AGENTEDA_PYTHON` to it for `agenteda`).
3. Hooks: `git -C AgentEDA-Blocks config core.hooksPath tools/git`.
4. Tools: run `agenteda doctor` in AgentEDA-Blocks. On Debian/Ubuntu as root, `bash <plugin>/scripts/setup-env.sh`
   installs everything at CI's pins. Elsewhere install what doctor lists: `pcb` from docs.pcb.new, poppler and zsh with
   the system package manager (macOS: `brew install poppler`). KiCad 10 is a desktop install the person does (macOS:
   `brew install --cask kicad`, which asks for their password: say so and let them approve it); only schematics need it.
   Ask before any install that needs a password or changes system settings.
5. Finish: rerun `agenteda doctor`, then `agenteda status`. Report one line per repo and anything still missing,
   including a `pcb` version other than CI's pin (preflight then reports PARITY MISMATCH; CI decides). Tell them to
   open Claude Code in `AgentEDA-Blocks` for block work, and in `AgentEDA-Parts-dev` for parts and row stamps.

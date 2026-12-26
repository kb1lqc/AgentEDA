---
description: Lifecycle of parts and blocks - /lifecycle [status | where-used <item> | board <Board> | revise <item> | release <item> ...]
argument-hint: [what you want, in words]
---

Handle the lifecycle request: $ARGUMENTS

Use `.venv/bin/python -m eda.lc` (docs/CLI.md has every subcommand and its output). With no request, run `status`.

- Questions (`status`, `where-used <item>`, `board <Board>`): run it, report the PASS/FAIL line and at most five
  findings (a frozen revision whose content changed, items without a `lifecycle.toml`, what holds a board's effective
  state down).
- `revise <item>` (a frozen revision changed, or new work starts): run it and say which revision opened.
- `change <Block>`: the version and changelog entry of a design change (what changed and why), then `eda.readme <Block>`. "What changed in <Block>": show its README's Changelog.
- `dscheck <item> <pdf>` when the engineer gives a new datasheet PDF for a part.
- Promotion (Draft -> InReview -> Released -> Deprecated -> Obsolete) is the engineer's decision. Only when they name
  the item and the state in chat: restate it, run one plain `eda.lc promote <item> <State> --who <login>` (ask once for
  their login), and let the permission prompt be their approval. If the guard lists problems (unreviewed pins or
  footprint, a used row not reviewed, a block test failing, a part not Released), report them and do not work around
  them: offer `/review` for the rows.

---
name: review
description: List and look at what stands between a design and REVIEWED - library rows and equation records without a current human stamp, and footprints not VERIFIED - with `agenteda review list` (filters --by-cause, --layout-critical, --feeds) and `agenteda review show <Part>[:<key>] | --block <Bench> [--pdf <link or file>]` (the rows with their datasheet crops). Use when asked what needs review, to review rows, what blocks a release label, or what layout depends on.
---
**Default way to review parts: in Claude Code, no browser page.**
1. `agenteda review list --feeds` names the rows. To look at them: `agenteda review show <Part>[:<key>]` or
   `agenteda review show --block <Bench>` (the block's rows: the same list `review list` gives).
2. The datasheet comes from the person, so they confirm it is the intended part. When the command prints "no local
   datasheet", ask one question for the link or file path (offer the library's `datasheet_url`, which it prints, as
   the suggestion), then rerun with `--pdf <link or file>` for that part. A hash that differs from the library pin is
   a note, not a stop.
3. The command opens each datasheet crop in the desktop viewer (`--open none` only prints the paths). The person
   compares each row with its image and gives the verdict; keep the list in the chat. Read an image only if they ask.
4. Stamping is theirs. Either they run `python3 tools/stamp.py` in a normal terminal, or they ask you to: then run
   exactly one plain command `python3 <Parts>/tools/stamp.py --approved-in-claude-code --from <file>` (rows they
   confirmed in chat, one `Part:key` per line; no `&&`, `;` or pipes) and let the permission prompt reach them; the
   stamp line is marked as made through Claude Code. Only rows they confirmed; never write `verified` by hand, never
   run the library's browser review page or equation stamps.

Run `agenteda review list` with the filter that answers the question: `--by-cause` (no stamp, STALE, PDF_CHANGED,
machine stamp, footprint state, formula), `--layout-critical` (footprints, land rows, pinouts) or `--feeds` (which
block each item feeds). Relay the table. Never run `tools/equations.py review`; say which items a person should
check, and show them with `agenteda review show`.

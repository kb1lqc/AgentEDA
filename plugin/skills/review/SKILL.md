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
   Open each row's images yourself (`open -a Preview <absolute paths>`, from `.git/agenteda/review-root/.review-cache/`
   when `--open none` prints relative ones) and confirm the command succeeded, one row per turn.
   **Card format, every row:** `Part:key`, the datasheet filename and PDF page (from the row's cite), then the value and
   conditions. Add a "check" line only when the row has a real trap (sibling row, sign, condition). No image paths, no
   restated history, no next-row list. Acknowledge a verdict in one short line ("recorded, not stamped"; give the stamp
   command once per session). Output tokens are the cost: one row, one short card.
4. Stamping is theirs, in a normal terminal (the stamp tool refuses under `CLAUDECODE`). Never stamp, never write
   `verified`, never run the stamp tool or the library's browser review page.

Run `agenteda review list` with the filter that answers the question: `--by-cause` (no stamp, STALE, PDF_CHANGED,
machine stamp, footprint state, formula), `--layout-critical` (footprints, land rows, pinouts) or `--feeds` (which
block each item feeds). Relay the table. Never run `tools/equations.py review`; say which items a person should
check, and show them with `agenteda review show`.

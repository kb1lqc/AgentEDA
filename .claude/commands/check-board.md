---
description: Check a schematic sheet or board netlist against the library and the blocks - /check-board [<Block or Board>]
argument-hint: [<Block> | <Board>]
---

Check the KiCad netlist(s) for: $ARGUMENTS (no argument: every block sheet and board sheet).

1. Find `kicad-cli` (`command -v kicad-cli`, else `/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli`). If it is
   missing, say so and stop.
2. For each sheet (`blocks/<Block>/<Block>.kicad_sch`, `boards/<Board>/<Board>.kicad_sch`): export
   `kicad-cli sch export netlist --format kicadsexpr <sheet> -o out/net/<name>.net` (make `out/net/` first), then run
   `.venv/bin/python -m eda.netcheck out/net/<name>.net`. For a board add `--lock out/net/<name>.lock` and compare it
   with `boards/<Board>/parts.lock`.
   A board drawn by `eda.board` lives in its own folder or repository: ask for the folder if it is not known, first run
   `.venv/bin/python -m eda.board check <folder>` (it restores edited block sheets and keeps the edited version), and use that folder's
   `parts.lock` and `stress.toml`. When it notes that the PDF, README or its review is out of date, load `board-readme`, bring them up to
   date and commit the result. When the engineer asks what is new for a board, or to update it: `.venv/bin/python -m eda.board updates <folder>`, show the list, and on their word
   `draw`, export the netlist, `eda.netcheck --lock`, `docs`, then the review of the change.
   When it notes that a repository file is missing or older, run `eda.board repo <folder>`, commit and push.
3. Report each PASS/FAIL line (components, block instances, problems). On FAIL list the problems as printed: a part
   not in the library, a stale PartRev, a missing or extra role, a connection that does not hold. Do not edit the
   schematic or `parts.lock` to make it pass; say what differs and ask.
4. Stress check (docs/CLI.md section 15). A board's operating conditions are `boards/<Board>/stress.toml`, a block's
   `blocks/<Block>/stress.toml`. If there is none, propose one in chat: ambient, derating policy and a rail for each
   net, each number with its basis (the block's `[design]` values and `[basis]`, or ask), using named-net bounds for
   nets that move together (a shunt's two sides, a gate on its source, a logic line under its supply). Write it only
   after the engineer approves it. Then run `.venv/bin/python -m eda.stress out/net/<name>.net <stress.toml> --md
   out/stress/<name>.md`.
5. Report the stress verdict line, every FAIL (part, check, applied, limit, margin, the row's cite and page), the
   OPEN count with what they are (a pin no row covers, a net with no rail), and the not-reviewed rows the board relies
   on (offer `/review` for them). Never change a rail, derating factor or ambient to make a FAIL pass; a FAIL is a
   finding for the engineer.

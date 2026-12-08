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
3. Report each PASS/FAIL line (components, block instances, problems). On FAIL list the problems as printed: a part
   not in the library, a stale PartRev, a missing or extra role, a connection that does not hold. Do not edit the
   schematic or `parts.lock` to make it pass; say what differs and ask.

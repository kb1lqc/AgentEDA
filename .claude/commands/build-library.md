---
description: Build the KiCad library from the parts, verify it loads in KiCad, and (if you say yes) install it
---

Build and check the KiCad library, then offer to wire it into the engineer's KiCad.

1. Run `.venv/bin/python -m eda.kicad build`. It prints one PASS line with counts, or lists the parts whose symbol,
   footprint and `[[pin]]` numbers disagree and writes nothing: report those parts and stop.
   Drawn 3D models are made again from the part rows in this build. If it prints `no 3D model: ...`, run `eda.intake fill` on those parts first.
   Also run `.venv/bin/python -m eda.step`: report each DIFF (a 3D model of the wrong height, or not lying on the board).
2. Find `kicad-cli` (`command -v kicad-cli`, else `/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli`). If found,
   load the output with it, as in docs/CLI.md ("Verify with KiCad"): `sym export svg` on each `out/kicad/AgentEDA_*.kicad_sym`
   and `fp export svg` on `out/kicad/AgentEDA.pretty`, into new folders under `out/svg/`. Report symbols and
   footprints built against SVGs produced. If not found, say the library was not loaded in KiCad.
3. Report: the PASS line, the load result, how many symbols are derived (variants) or orderable passives (part numbers in
   `parts/series_used.toml`; series have no symbol of their own, add part numbers by asking or with `/import-part`).
   Each symbol carries its ratings fields (docs/CLI.md section 11); the fields carry no review state (the `Lifecycle`
   field does: a Draft part's rows may be unreviewed), and the symbol chooser finds parts by value and rating (`10k 0603 1%`).
4. Ask the engineer whether to install it into their KiCad (library tables and the `AGENTEDA_KICAD` path variable;
   each config file is backed up; KiCad should be closed). Only on a yes, run
   `.venv/bin/python -m eda.kicad install` and report its PASS line. Tell them to restart KiCad and that the
   symbol libraries appear as `AgentEDA_ICs`, `AgentEDA_Resistors` and so on, and the footprints as `AgentEDA`.

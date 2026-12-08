---
description: Build the KiCad library from the parts, verify it loads in KiCad, and (if you say yes) install it
---

Build and check the KiCad library, then offer to wire it into the engineer's KiCad.

1. Run `.venv/bin/python -m eda.kicad build`. It prints one PASS line with counts, or lists the parts whose symbol,
   footprint and `[[pin]]` numbers disagree and writes nothing: report those parts and stop.
2. Find `kicad-cli` (`command -v kicad-cli`, else `/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli`). If found,
   load the output with it, as in docs/CLI.md ("Verify with KiCad"): `sym export svg` on `out/kicad/AgentEDA.kicad_sym`
   and `fp export svg` on `out/kicad/AgentEDA.pretty`, into new folders under `out/svg/`. Report symbols and
   footprints built against SVGs produced. If not found, say the library was not loaded in KiCad.
3. Report: the PASS line, the load result, how many symbols are derived (variants and series part numbers) and that
   `parts/series_used.toml` lists the passives with a part number (add more with `/import-part` or by asking).
4. Ask the engineer whether to install it into their KiCad (library tables and the `AGENTEDA_KICAD` path variable;
   each config file is backed up; KiCad should be closed). Only on a yes, run
   `.venv/bin/python -m eda.kicad install` and report its PASS line. Tell them to restart KiCad and that the
   libraries appear as `AgentEDA` in the symbol and footprint choosers.

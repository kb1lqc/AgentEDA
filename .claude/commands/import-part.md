---
description: Import a part - /import-part <Mfr> <Value> [<datasheet-url>], datasheet PDF dragged into the prompt
argument-hint: <Mfr> <Value> [<datasheet-url>]
---

Import a new library part: $ARGUMENTS

Follow "Importing a part" in CLAUDE.md, step by step (data for a whole series or many parts: load the `library-data` skill):

1. Get the files, asking only for what you cannot get yourself:
   - Datasheet: with a URL, download the PDF yourself (and pass the URL as `--datasheet-url`). A PDF the engineer
     dragged in or uploaded comes as a file path (any location; `eda.newpart` copies it into `docs/datasheets/`).
     If the PDF arrived with no usable path, ask for its path or the URL.
   - Vendor symbol, footprint and STEP: if they are not already in `docs/vendor/<Value>/`, look in `~/Downloads`
     (local) or at the files the engineer uploaded (cloud). Download them yourself only where the vendor offers its
     KiCad files without a login. File what you have with `.venv/bin/python -m eda.vendor <Value> <zip or file> ...`
     (zips and loose files alike); for each kind line that is not OK, ask the engineer for exactly that file (e.g.
     "the KiCad 6+ footprint of the DGK0008A package").
2. Run `eda.newpart part <Mfr> <Value> [--datasheet-url <url>] --datasheet-pdf <pdf-path>` (it copies and indexes the
   datasheet and checks every pin against the Pin Functions table). Fill `category`, `package` and `description`, then run
   `eda.intake fill <Value>`: scripts write the rows, pin functions, land map and body sizes, draw the 3D
   model when no STEP came with the part, and print a short question list. Answer
   the questions from the page crops (docs/CLI.md section 17: a rule where the answer will come back, a hand-written row
   otherwise), and run it again until only questions for the engineer are left. Then run `eda.extract.table_xcheck` for the rows
   you wrote yourself, `eda.step <Value>`, and `eda.gates`. Set `category` to a snake_case kind that names the
   KiCad library group the part goes into (ICs, MOSFETs, Resistors, Capacitors, Inductors, Connectors, Diodes, Misc:
   e.g. `current_sense_amplifier`, `mosfet`, `inductor_power`, `connector_header`, `tvs_diode`, `misc_crystal`);
   `eda.check` fails a category that names none, and the report says which library the part lands in. Add the
   `[ratings]` table (the rows the KiCad symbol shows as fields; docs/CLI.md section 11) and, for an IC or MOSFET,
   `check_pins` on each abs max or operating row that limits pin voltages (with `min_ref` / `max_ref` when the row is
   stated against another pin) and `check_ambient = true` on the operating temperature row, so `/check-board` can
   stress-check the part.
   The part is not finished while `eda.step <Value>` says `UNCHECKED` or `DIFF`: answer the 3D model question (rows read from the package outline
   page, or a new shape in `eda/step_shapes.py` with a test), run `eda.intake fill` again and it draws the model. If the outline is not in the
   datasheet, ask the engineer for the maker's package drawing or STEP file.
3. Report one verdict line (the `eda.check` PASS/FAIL), then at most five findings: UNSURE or DISAGREE rows, open
   items, anything the engineer must decide. Quote numbers only from tool output or cited pages.
4. The part is `unreviewed`. Offer `/review <Value>` next; never mark anything.

If a script cannot do a repeatable step, write the script and its test first (CLAUDE.md, Scripts first).

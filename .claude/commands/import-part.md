---
description: Import a part - /import-part <Mfr> <Value> [<datasheet-url>], datasheet PDF dragged into the prompt
argument-hint: <Mfr> <Value> [<datasheet-url>]
---

Import a new library part: $ARGUMENTS

Follow "Importing a part" in CLAUDE.md, step by step:

1. Ask for the vendor symbol, footprint and STEP only if they are not already in `docs/vendor/<Value>/`; look in
   `~/Downloads` first. The datasheet PDF is usually dragged into the prompt: use the file path it gives you (any
   location; `eda.newpart` copies it into `docs/datasheets/`). With only a URL, download it first. If the PDF arrived
   with no usable path, ask for its path or the URL.
2. Run `eda.newpart part <Mfr> <Value> [--datasheet-url <url>] --datasheet-pdf <pdf-path>` (it copies and indexes the
   datasheet and checks every pin against the Pin Functions table), then fill `component.toml` from the page crops, run
   `eda.extract.table_xcheck`, then `eda.check` and `pytest`. Set `category` to a snake_case kind that names the
   KiCad library group the part goes into (ICs, MOSFETs, Resistors, Capacitors, Inductors, Connectors, Diodes, Misc:
   e.g. `current_sense_amplifier`, `mosfet`, `inductor_power`, `connector_header`, `tvs_diode`, `misc_crystal`);
   `eda.check` fails a category that names none, and the report says which library the part lands in. Add the
   `[ratings]` table (the rows the KiCad symbol shows as fields; docs/CLI.md section 11) and, for an IC or MOSFET,
   `check_pins` on each abs max or operating row that limits pin voltages (with `min_ref` / `max_ref` when the row is
   stated against another pin) and `check_ambient = true` on the operating temperature row, so `/check-board` can
   stress-check the part.
3. Report one verdict line (the `eda.check` PASS/FAIL), then at most five findings: UNSURE or DISAGREE rows, open
   items, anything the engineer must decide. Quote numbers only from tool output or cited pages.
4. The part is `unreviewed`. Offer `/review <Value>` next; never mark anything.

If a script cannot do a repeatable step, write the script and its test first (CLAUDE.md, Scripts first).

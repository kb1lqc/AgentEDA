---
description: Import a part - /import-part <Mfr> <Value> [<datasheet-url>], datasheet PDF dragged into the prompt
argument-hint: <Mfr> <Value> [<datasheet-url>]
---

Import a new library part: $ARGUMENTS

Follow "Importing a part" in CLAUDE.md, step by step (data for a whole series or many parts: load the `library-data` skill):

1. Get the datasheet. With a URL, download the PDF yourself (and pass the URL as `--datasheet-url`). A PDF the engineer
   dragged in or uploaded comes as a file path (any location; `eda.newpart` copies it into `docs/datasheets/`).
   If the PDF arrived with no usable path, ask for its path or the URL. Nothing else is needed at the start: symbol, footprint and 3D model are drawn by
   script. Never ask for a vendor's KiCad files; only if the engineer gave some unasked, file them with `eda.vendor <Value> <zip or file> ...`.
2. Run `eda.newpart part <Mfr> <Value> [--datasheet-url <url>] --datasheet-pdf <pdf-path>` (it copies and indexes the
   datasheet). Fill `category`, `package` and `description`, then run
   `eda.intake fill <Value>`: scripts write the rows, pins, land map and body sizes, draw the symbol,
   footprint and 3D model, and print a short question list. Answer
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
   The part is not finished while `eda.step <Value>` says `UNCHECKED` or `DIFF`: or `eda.intake fill` still asks about the symbol, footprint or 3D model: answer it
   (rows read from the page, or for a new kind of part a new layout in `eda/libdraw.py` or shape in `eda/step_shapes.py`, with a test), run `eda.intake fill` again and
   it draws them.
   When the datasheet does not print the land pattern or the package outline, run `eda.pkgdoc find <Value>` and then `eda.intake fill <Value>` again.
   On `READ BY EYE` read the pages it names. On `MISSING` follow its `named` lines: search the maker's own site (any maker), file the document with
   `eda.pkgdoc file <Value> <URL>`, and keep its address with `eda.pkgdoc learn <Value> "<URL>"`. If the site refuses scripts, web search still finds
   its pages: give the engineer the link to the PDF, or to the product page that offers it, on the maker's own site, and say what to download. Say when you could not open the
   link yourself. Never give a distributor's or a footprint library's copy. If search finds none either, ask the engineer for exactly that PDF (maker, package code, land pattern or outline) and file what they give with `eda.pkgdoc file <Value> <pdf>`.
3. Report one verdict line (the `eda.check` PASS/FAIL), then at most five findings: UNSURE or DISAGREE rows, open
   items, anything the engineer must decide. Quote numbers only from tool output or cited pages.
4. The part is `unreviewed`. Offer `/review <Value>` next; never mark anything.

If a script cannot do a repeatable step, write the script and its test first (CLAUDE.md, Scripts first).

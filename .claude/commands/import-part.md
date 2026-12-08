---
description: Import a part - /import-part <Mfr> <Value> <datasheet-url>
argument-hint: <Mfr> <Value> <datasheet-url>
---

Import a new library part: $ARGUMENTS

Follow "Importing a part" in CLAUDE.md, step by step:

1. Ask for the vendor symbol, footprint and STEP only if they are not already in `docs/vendor/<Value>/`; look in
   `~/Downloads` first. Download the datasheet PDF from the URL into `docs/datasheets/`.
2. Run `eda.newpart part <Mfr> <Value> --datasheet-url <url> --datasheet-pdf docs/datasheets/<file>.pdf` (the PDF
   makes it index the datasheet and check every pin against the Pin Functions table), then fill `component.toml` from the page crops, run
   `eda.extract.table_xcheck`, then `eda.check` and `pytest`.
3. Report one verdict line (the `eda.check` PASS/FAIL), then at most five findings: UNSURE or DISAGREE rows, open
   items, anything the engineer must decide. Quote numbers only from tool output or cited pages.
4. The part is `unreviewed`. Offer `/review <Value>` next; never mark anything.

If a script cannot do a repeatable step, write the script and its test first (CLAUDE.md, Scripts first).

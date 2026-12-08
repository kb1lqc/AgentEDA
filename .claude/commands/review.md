---
description: Show the evidence for rows waiting for review - /review [<Value> | <Value>:<key> ...]
argument-hint: [<Value> | <Value>:<key> ...]
---

Prepare a review session for: $ARGUMENTS

0. Run `.venv/bin/python -m eda.review pdfs <Value>` for the part(s) first. For any `missing` datasheet, download the
   PDF from the URL it prints to the path it prints (`docs/datasheets/`), then continue; without the PDF `show` has no
   page evidence. If the download fails, say so and stop for that part.
1. No argument: run `.venv/bin/python -m eda.review list` and propose the first part, pins and footprint rows first.
   A bare `<Value>`: list its rows with `eda.review list` and take that part's.
2. Run `.venv/bin/python -m eda.review show <Ref> ...` for the rows (a few at a time) and read the crops it writes
   under `out/review/`.
3. For each row give: the row as written, the cited page, the `table_xcheck` verdict, and your read of the crop. Flag
   every row that is UNSURE, DISAGREE or missing its datasheet file. Do not mark anything yet.
4. Ask which rows are OK. "OK", "verified", "correct" or "approved" count only when they name rows or say "all of
   those" about the list you just showed; a bare "correct" stamps nothing, so ask which rows. Restate the exact rows,
   then for exactly those rows, and no others, run one plain command (no
   `cd`, `&&`, `;` or pipe): `.venv/bin/python -m eda.review mark <Ref> <Ref> ... --who <login>`. Ask once for their
   login; never guess it. The permission prompt that appears is their approval: do not work around it. If they
   decline, nothing is stamped.
5. Run `eda.review list` again and report the remaining count, and anything the engineer did not name.

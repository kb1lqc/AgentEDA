---
description: Show the evidence for rows waiting for review - /review [<Value> | <Value>:<key> ... | <Value> tables | <Value> table <title>]
argument-hint: [<Value> | <Value>:<key> ... | <Value> tables | <Value> table <title>]
---

Prepare a review session for: $ARGUMENTS

The engineer's standing rules for a session:
- Pictures: send only the review picture, with the printed table under it. Footprints in the maker's callout order, radii included.
- Do not open the picture when the printed table needs no attention. Comment only on rows that differ or are unsure.
- Requirements: no picture. A table, then each margin's contributors (value, source) and what could make it less real.
- A script improvement goes in `docs/IMPROVEMENTS.md`. Fix a script mid-review only if it would show the engineer the wrong thing.
- Mark only the rows the engineer names. A marks-only commit runs `eda.check` and `eda.lc status`, then push.
- Stop after each block, so the engineer can /clear.

0. Run `.venv/bin/python -m eda.fetch <Value>` for the part(s) first: it downloads every PDF the part cites from its
   recorded URL and checks each against its recorded sha256 (a cloud session starts with none). Without the PDF
   there is no page evidence. A `FAIL` line means the vendor changed the datasheet: tell the engineer, review nothing
   on it, and offer the datasheet-change check. For each `NEEDS UPLOAD` line:
   - If the engineer dropped or uploaded a PDF (you have its file path), run
     `.venv/bin/python -m eda.review attach <Value> <pdf-path>`; it files the PDF where the part expects it.
   - Otherwise ask the engineer for that PDF (dragged in locally, uploaded in a cloud session), and stop for that
     part until they give it. A PDF that arrived with no usable path cannot be used: ask for its path or a URL.
1. No argument: run `.venv/bin/python -m eda.review next`. It prints the next batch in the engineer's order
   (`docs/review_queue.toml`, written only on their word), the command that shows it, the item's `raise` lines (put them to
   the engineer: at once, or at the item's requirements when they are about those), their login and what is left. Do step 0
   for that part, then run the command it prints (steps 2 to 4, or 1a for requirements); run `next` again after the marks.
   Without a queue file, run `.venv/bin/python -m eda.review list` once (it is slow: save and reuse its output) and propose
   the first part, pins and footprint rows first, then rows an analysis uses. In its output `R | <Block>:<REQ-ID> | ...` lines are a block's requirements: releasing the block
   needs each reviewed; review them by step 1a, never as a picture. The `2 | <Value> | <n> rows | ...` lines are rows no analysis uses: say they are not
   needed for release, and offer a table review (step 6) only if the engineer wants them reviewed anyway.
   A bare `<Value>`: run `eda.review list --unused` and take that part's rows, rank 0 and 1 first. If it has more than
   a few dozen rank-2 rows, offer a table review (step 6) for them instead of row by row.
1a. Block requirements, five at a time (a check or specification, `kind = "check"` or `"spec"`, is never reviewed: `eda.review` does not list or mark one): run `.venv/bin/python -m eda.review reqs <Block>:<REQ-ID> ...` (a bare `<Block>` gives all not reviewed) and
   give the engineer that table in the chat, the statement and the limit's source shortened to plain words, the numbers as printed. Send no
   picture. A margin alone does not show whether it is real: under the table give, per requirement (those that share their math together), what it is made of,
   from the inputs, the `total:` and reviewed-rows lines and math the same command prints: each contributor in plain words with the part it belongs to, its worst-case value, its source (datasheet page
   and table, or our design value), then the total beside the limit. Say in one line whether every datasheet row used is reviewed. Compute a term the page does not
   print by running the block's own functions, never by hand. End with what could make the number less real: assumptions, estimates, what is left out, and a row used for something other than what it states. Read the `req_<id>()` functions yourself and add a line only for a finding: a FAIL, an ASSUMPTION or ESTIMATE the margin rests on, a limit that is not
   reviewed, an analysis that does not do what the statement says, or a fitted
   part that affects the result and is not counted, in the minimum or the maximum (compare with the roles in `topology.toml`; "on the safe side" is no reason to leave one out). Then steps 4 and 5.
2. Take the rows up to six at a time. Run `.venv/bin/python -m eda.review show <Ref> ...` for the stored values and hashes (read its text, not
   the crops), then `.venv/bin/python -m eda.review sheet <Ref> ...` for the same refs: one picture with each
   row's stored values over its datasheet line, outlined in red (pins: the stored pins over the pin table;
   footprint: our pads, custom pads in their own outline, with the same dimensions and letters as the maker's land drawing and a leader
   to one arc of each corner radius ("R0.05 TYP", "3X R0.223"), a close-up of that drawing, a table of each dimension beside its
   datasheet row, the land check, the land-pattern page, and last the callout table: every callout printed on the maker's drawing, in
   the drawing's order, beside the quantity of ours it is, our measured value and OK, DIFF or not compared). The script chooses the
   dimensions and the crop: do not draw or crop by hand. When a footprint sheet shows a dimension the maker does not print, or misses one it
   prints, the `[land]` map or `eda.kicad.land_dims` is what to correct, with a test. For a footprint, the table under the picture follows
   the callout table, in the drawing's order (callout as printed, ours, match), radii included; then list every `not compared` callout
   and every radius of ours that no callout prints, and say that these are not checked. A pad whose legs count in the maker's pad width
   ("24X (0.25)" for 16 pads and 8 corner legs) is said so. For a many-pin part the script writes one picture per side of
   the package and compares every pin with the pin table itself: show one side at a time, and mark after the last. Read the datasheet lines in that picture yourself first.
   After the `sheet:` line the command prints the table to give the engineer (rows), one line per pin table and, per footprint, the
   callout table, the quantity table and what no callout checks. A row needs the engineer's attention, and your look, when `match` is not
   `OK` or `xcheck` is `DISAGREE`; do not open the PNG for any other row, or for a footprint or pin table with nothing flagged. For a row
   that needs it, or anything not compared or not read, read the sheet (or `pdftotext -layout`). `match` compares numbers only: an `OK (columns)`
   means each number was placed under its MIN, TYP or MAX header by position: settled, read nothing more. A plain `OK` on
   a `line` (not an `exact cell`) does not say they stand in the right column, and `xcheck` other than `AGREE` means no second reader.
   The engineer sees every image you open. Open the review sheet and nothing else: no datasheet page, crop or test picture before it. When a line on
   the sheet cannot be read, use the PDF's text (`pdftotext -layout`); when only the page image can settle it, say so in words before you open it.
3. A picture earns its place only when it shows a datasheet page to compare with our value. Never send one that only repeats our own text: a line
   `NO PICTURE` means that there is no page evidence, so say so and get the PDF (step 0). Show the engineer the picture: if you have a tool that sends files to the user (a cloud session does), send the
   `out/review/sheet-...png` it printed, displayed inline; otherwise (a local terminal cannot draw images) give its
   path. Under it, paste the table the command printed (the number on the picture, the Ref, our value, the datasheet's value, whether
   they match, the cross-check and where it was found; for a footprint its two tables and the closing line). Correct a cell only where your reading
   differs, and say so.
   Comment only on rows that differ or are unsure. Flag every row whose `match` is not `OK`, whose `xcheck` is DISAGREE, or that says `(and 1 more)`, `row line not found`
   or missing its datasheet file, and every place your reading differs from the stored row. Do not mark anything
   yet.
4. Ask which rows are OK. "OK", "verified", "correct" or "approved" count only when they name rows or say "all of
   those" about the list you just showed; a bare "correct" stamps nothing, so ask which rows. Restate the exact rows,
   then for exactly those rows, and no others, run one plain command (no
   `cd`, `&&`, `;` or pipe): `.venv/bin/python -m eda.review mark <Ref>@<hash12> <Ref>@<hash12> ... --who <login>`. Each `<hash12>` is the one the engineer was shown with
   that row: the `hash` column of the `sheet` or `reqs` table (pins and footprint: the `<Ref>@<hash12>` head of their lines). Never take it from a
   later command, from `next`'s batch line for a row not shown since, or from the files. A `FAIL: <Ref> changed since it was shown` marks nothing:
   show the row again and ask again. Ask once for their
   login (or use the `who` of the queue, the login they gave); never guess it. The permission prompt that appears is their approval: do not work around it. If they
   decline, nothing is stamped.
5. Run `eda.review list` again and report the remaining count, and anything the engineer did not name. Before committing marks alone, run
   `eda.check` and `eda.lc status`, not `eda.gates`: the pull request runs every gate. Any other change in the commit needs the gates.

Table review (`<Value> tables`, `<Value> table <title>`, or words such as "review Table 29 of the STM32"):

6. `.venv/bin/python -m eda.review tables <Value>`: show the engineer the tables, largest `table mark covers` first,
   as a short list (title, rows, how many a table mark covers, the xcheck counts). Propose one table at a time.
7. `.venv/bin/python -m eda.review show <Value> --table "<title>"`. Read every crop it writes and compare every MARK
   row's numbers, unit and conditions with the page. The cross-check is a second reader (for ST grids its AGREE
   names the cell it read), not the review: compare every row, not a sample. Report: the table title, the row count, the hash,
   the xcheck counts, each row where your reading differs from the stored row (with the page; these are findings to
   fix, and the table is not offered for a mark until they are), and the SKIP rows with their reasons (they go row by
   row, steps 2 to 4). Show the engineer one crop (the first page) the same way as a sheet (sent inline where you can, else its path) so they see the table.
8. Ask whether the table is OK. It counts only when the engineer names the table (or says "that table" right after
   you showed it). Restate: part, table title, the number of rows it marks, the hash. Then run one plain command:
   `.venv/bin/python -m eda.review mark <Value> --table "<title>" --hash <hash> --who <login>`. The permission prompt
   is their approval. A `FAIL: ... changed since it was shown` means a row changed: go back to step 7.
9. Report the PASS line (marked, left for row-by-row review, already reviewed) and the next table.

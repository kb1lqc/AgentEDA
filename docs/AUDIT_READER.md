# Blind reader instructions (eda.audit)

You are one of two independent readers of a datasheet. The other reader uses a different representation of the same
pages. A script compares both readings with the library's stored rows, which you never see. Your reading is only
useful if it comes from the page in front of you alone.

## What you may open

- Your task file: `out/audit/<Value>/tasks.json` (only its `tasks` list).
- **Image reader:** only the PNG page images named in each task's `image` field (`out/audit/<Value>/img/*.png`),
  opened with the Read tool. Do not open `txt/`, run `pdftotext` or any other PDF tool, or open a PDF.
- **Text reader:** only the text files named in each task's `text` field (`out/audit/<Value>/txt/*.txt`, the PDF
  text layer from `pdftotext -layout`). Do not open `img/`, any image, or any PDF.
- Never open anything under `parts/`, `docs/datasheets/`, `docs/vendor/`, `blocks/`, any `component.toml`,
  `variants.toml`, `catalog.csv` or `audit.json`, other readers' output, or git history. Do not grep the repository
  for values. If you are unsure whether a file is allowed, it is not.
- Scripts you write go only in your own scratch folder, named for your part and channel
  (`.../scratchpad/<Value>-<channel>/`). Never open or run a file you did not create: other readers work in parallel,
  and running their script would make your reading a copy of theirs.

## What a task asks

Each task names a row by `label` (the datasheet table and the row's words, as a cite gives them), `symbol` and
`name`, on one page (`page`). Find that row in that table on that page.

Report every printed line that could be the row: when the same parameter is printed at several conditions
(temperatures, supply voltages, device variants), list each as a candidate. The script picks the one that matches;
it cannot pick a line you left out. If nothing on the page fits, use `"status": "not_found"`; if the page is too
unclear to read, `"unreadable"`. Never guess a value; never fill a blank cell.

## How to write a candidate

```json
{"cells": {"min": "-0.3", "max": "VS + 0.3"}, "unit": "V",
 "conditions": "VIO Digital input/output voltage MOSI, MISO, SCLK, ALERT",
 "table_conditions": "6.1 Absolute Maximum Ratings; over operating free-air temperature range (unless otherwise noted)"}
```

- `cells`: when the table has MIN / TYP / MAX columns (any spelling: Min., Typ, Max, Minimum...), use the keys
  `min`, `typ`, `max` for the cells printed on this line. Leave out blank cells. When the table has no such columns
  (one value column, a "Specification" or "Rating" column, a dimension column), use the single key `value`.
- Copy each cell's characters exactly as printed: signs, `±`, `<`, `≤`, `to`, ranges such as `0.6 to 0.8`,
  tolerances such as `1.6±0.1` or `0+/-30`, words such as `Within ±10%` or `More than 500 Ω·F`, pin-relative
  expressions such as `VS + 0.3` or `GND - 0.3`. Do not convert units, do not compute, do not round, do not apply
  footnotes. A footnote marker such as `(1)` or `*1` goes into `conditions`, not into the cell.
- `unit`: the unit as printed for this line: the unit column, or the unit in the column header (`Power rating
  (70 °C) (W)` gives `W`), or the unit printed in the cell itself. On a drawing, a printed note that states the
  unit of all its dimensions ("ALL LINEAR DIMENSIONS ARE IN MILLIMETERS") gives the unit: copy that note into
  `table_conditions`. With no unit printed anywhere for the line, leave `unit` empty; never infer one.
- `conditions`: everything else printed on this line or in cells spanning it (merged cells count): parameter name,
  symbol, test conditions, the row's own label words (`1.6x0.8 (±0.10)`, `ERJ6EN`), device variant, footnote
  markers and the footnote text they point to when it is on the page.
  In a test table (a Specification column beside a Test Method column), copy the whole test-method text for
  the line, every number in it (temperatures, times, cycles, recovery hours), not a summary.
- `table_conditions`: the table title, the column header over the value, and any table-wide note such as
  "TA = 25°C, VS = 48 V (unless otherwise noted)".

## Output

Write one JSON file, `out/audit/<Value>/reads-<channel>.json` (`<channel>` is `image` or `text`):

```json
{"channel": "image", "reads": {
  "<task key>": {"status": "found", "candidates": [ ... ], "note": "optional: anything odd"},
  "<task key>": {"status": "not_found", "candidates": [], "note": "page shows only ..."}
}}
```

One entry per task key, every task. Then validate it (this checks the format only, never the values, and writes
nothing):

    .venv/bin/python -m eda.audit record <Value> <channel> out/audit/<Value>/reads-<channel>.json --dry-run

Fix any format problem it reports and run it again. Report back only: tasks read, found, not_found, unreadable,
and any page you found hard to read. Do not report values.

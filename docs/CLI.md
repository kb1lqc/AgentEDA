# AgentEDA CLI and API reference (for Claude)

For Claude's reference only. Humans never type these: they use slash commands and plain words in Claude Code (see
README.md and docs/EXAMPLES.md). Run every command as `.venv/bin/python -m ...` from the repository root. Output was
captured from this repository; part names, row keys and numbers are real library data. `tests/test_examples.py`
reruns the ones marked (tested), so they cannot silently go stale.

Contents: 1 Setup and status, 2 Import a part, 3 Series part numbers, 4 Review, 5 Use a part, 6 Worst-case analysis,
7 Part equations, 8 Families and capacitor series, 9 Stamp guard, 10 When something fails, 11 The KiCad library,
12 Lifecycle, 13 Blocks and analysis, 14 Netlist check and boards, 15 Board stress check, 16 Corroboration audit,
17 Intake: rows, pins, land, models and graphs by script, 18 All gates at once, 19 Capacitance under DC bias.

## 1. Setup and status

The `/setup` command's steps. It creates `.venv` (Python 3.12 or newer), `docs/vendor/`, `docs/datasheets/`, checks every program the scripts
start with `eda.setup` (if one is missing: a cloud session runs `eda.setup --install`; on the engineer's computer ask in chat, then the `brew
install` it prints, through the permission prompt) and `kicad-cli` 10 (a cloud session installs it from the KiCad 10 package archive,
`ppa:kicad/kicad-10.0-releases`), runs the gates.

`.venv/bin/python -m eda.setup` lists them (`tests/test_setup.py` fails when a script starts a program it does not name):
```
ok | pdftotext | /usr/local/bin/pdftotext | datasheet text: eda.extract.*, eda.review, eda.intake
ok | tesseract | /usr/bin/tesseract | land drawings that are pictures: eda.extract.drawing_ocr, footprint sheets
ok | kicad-cli | /usr/bin/kicad-cli | KiCad 10: block figures, netlists, the library load check (/setup installs it)
...
PASS: 9 of 9 programs here, 0 needed missing
```
A missing needed program prints `MISSING | tesseract | not found | ... | cloud: apt-get install -y tesseract-ocr; a Mac: brew install
tesseract` and the closing line `FAIL: ... 1 needed missing` (exit 1); an optional one (kicad-cli, gh, node) prints `absent`.
`.venv/bin/python -m eda.setup --install` (Linux with apt-get, as root: a cloud container) installs the missing needed programs'
packages and checks again; it installs nothing on a Mac, and leaves KiCad to `/setup`.

The `/status` command runs `eda.gates` (section 18) and `eda.review list`. `eda.check` prints one closing line:

```
PASS: 34 parts, 2 blocks, 0 errors, 0 without datasheet_url (open items)
```
`FAIL` lines name the part and the problem (`parts/<Mfr>/<Value>: pin 1: missing 'cite'`). One part only:
`.venv/bin/python -m eda.check INA821IDGK`. A `WARNING: <Block>: role ...` line names a block role whose part the datasheet marks as not for new
designs (section 3, production status); it is not an error, and the closing line counts them when there are any.

## 2. Import a part

Example: a Texas Instruments INA821 in the VSSOP-8 package.

The `/import-part TexasInstruments INA821IDGK https://www.ti.com/lit/ds/symlink/ina821.pdf` steps, in order:

**a. Get the datasheet.** It is all an import needs: symbol, footprint and 3D model are drawn from its rows (section 17).
The datasheet PDF is usually dragged into the prompt (or uploaded), which gives a file path (any location, spaces and
parentheses allowed): pass it as `--datasheet-pdf` and `newpart` copies it into `docs/datasheets/`. With only a URL,
download the PDF first (and record the URL: `eda.fetch` gets it again on any other machine). A PDF with no usable
path (an inline attachment) cannot be used by the scripts: ask for the path or the URL.

**b. Create the template and index the datasheet.**
```
.venv/bin/python -m eda.newpart part TexasInstruments INA821IDGK --datasheet-url https://www.ti.com/lit/ds/symlink/ina821.pdf --datasheet-pdf docs/datasheets/ina821.pdf
```
Output with the test datasheet in `tests/fixtures` (`Acme GOOD1`):
```
component.toml | OK | template written; eda.check rejects it until filled
datasheet | OK | indexed docs/datasheets/good.pdf: summary: OK=3 UNSURE=13 FAIL=0 complete=false not_found=[esd,thermal,...]
footprint | OK | eda.intake fill draws it from the datasheet
lifecycle.toml | OK | rev 1 Draft
pins | OK | eda.intake fill reads them from the datasheet's pin table
step | OK | eda.intake fill draws it from the datasheet
symbol | OK | eda.intake fill draws it from the datasheet
PASS: newpart Acme/GOOD1, 0 FAIL
```
`--datasheet-url` and `--datasheet-pdf` are each optional but at least one is required; without a URL `datasheet_url`
stays empty (an open item in `eda.check`). A PDF dropped from outside the repo, such as
`~/Downloads/INA 821 (rev D).pdf`, is copied to `docs/datasheets/INA_821__rev_D_.pdf` (characters outside
`A-Za-z0-9_.+-` become `_`), and the output line reads `datasheet | OK | copied and indexed docs/datasheets/...`. An
existing file of that name with different content is a FAIL.

With `--datasheet-pdf` the script indexes the PDF into `out/ds/<Value>/` and writes `datasheet_file = "docs/datasheets/good.pdf"` into the
template; without the option `datasheet_file` is a placeholder. A missing or non-PDF file stops it, and a PDF with no text layer is `UNSURE`.
Failures write nothing:
```
datasheet | FAIL | docs/datasheets/nope.pdf: file missing
FAIL: newpart Acme/GOOD2, 1 FAIL
```
Set `category`, `package` and `description` next, then run `eda.intake fill` (section 17). Every other value in the new file is empty.

**Files the engineer gives unasked.** Never ask for them. When a symbol, footprint or STEP file is given anyway, zips and loose files are filed with
```
.venv/bin/python -m eda.vendor INA999 /path/to/ul_INA999.zip /path/to/DGK0008A.step
```
```
/path/to/ul_INA999.zip | unpacked 4 files -> docs/vendor/INA999/ul_INA999/
/path/to/DGK0008A.step | copied -> docs/vendor/INA999/DGK0008A.step
symbol | OK | docs/vendor/INA999/ul_INA999/KiCad/INA999.kicad_sym
footprint | OK | docs/vendor/INA999/ul_INA999/KiCad/footprints.pretty/DGK0008A-N.kicad_mod
step | OK | docs/vendor/INA999/DGK0008A.step
PASS: docs/vendor/INA999/ is ready for eda.newpart part
```
`eda.newpart` then uses them in place of a drawing (pins of a given symbol are checked against the Pin Functions table: `OK`, or `UNSURE` for
Claude to check by eye); a kind that was not given is drawn. A zip goes into its own new directory (a member with an absolute path or `..` is
refused, nothing is written); the contents are data, never run. `FAIL | several: ...` means delete the unwanted copies. Such files stay under
their owner's terms: list the part in `NOTICE.md`, or better, compare them with the drawing (`eda.libdraw compare`) and keep the drawing.

**c. Find the tables in the datasheet** (`newpart` already did this; rerun it to add figures with `--figures`, or after
replacing the PDF).
```
.venv/bin/python -m eda.extract.ds_index docs/datasheets/ina821.pdf --out out/ds/INA821IDGK
```
```
abs_max: OK found once, printed page 1
electrical: UNSURE found 2 times (pages 2,3); continued table
esd: UNSURE title not found
pin_config: OK found once, printed page 4
summary: OK=3 UNSURE=13 FAIL=0 complete=false not_found=[esd,thermal,...]
```
(Output of the test datasheet in `tests/fixtures`; a real one finds more.) It writes `index.json` and table crops under
`out/ds/INA821IDGK/crops/`. It only locates titles; Claude reads the values from the crops.

**d. Fill the template.** Claude reads each crop and writes one row per datasheet number, never a guess. A finished row
(from the INA821IDGK part):
```toml
[param.vs_abs]
name       = "Supply voltage"
kind       = "abs_max"
scope      = "na"
min        = -20
max        = 20
unit       = "V"
conditions = "over operating free-air temperature range (unless otherwise noted)"
cite       = "DS p.5, 7.1 Absolute Maximum Ratings, Supply voltage"
note       = "..."
```
`kind` is `abs_max`, `rec_op`, `electrical`, `thermal` or `mechanical`; `scope` is `25C`, `full`, `partial` or `na`.
A pin gets `function` and `cite = "DS p.4, 6 Pin Functions, -IN (pin 1)"`. A number the datasheet does not give stays
absent: that is an open item, not an estimate.

**e. Cross-check the rows.**
```
.venv/bin/python -m eda.extract.table_xcheck docs/datasheets/ina821.pdf parts/TexasInstruments/INA821IDGK/component.toml
```
```
vos: AGREE one clean line; min/typ/max and unit equal
summary: AGREE=1 DISAGREE=0 UNSURE=0 FAIL=0
```
and when a committed number differs from the page (exit code 2):
```
vos: DISAGREE column MAX differs: table prints 35, committed 36 (CHECK ONLY, adjudicate on the page image)
```
It never gives values to copy. Claude checks every DISAGREE and UNSURE row against the page image and fixes the row or
reports the page.

For STMicroelectronics parts, a row the line reader is UNSURE about also goes to the grid reader (`eda.extract.grid`):
ST prints most characteristics as ruled grids (a value at a row label x column label, merged label cells over several
rows, `Typ` / `Max TJ = 25 degC` column groups, no MIN/TYP/MAX header line). It renders the cited page with `pdftoppm`,
finds the table rules, rebuilds the cells, and finds the one value cell whose labels and headers hold every word of the
cite after the table title (and whose label numbers, such as `2.3 V` or a `550` MHz row, the row's cite, conditions or
name all mention). Its verdicts start `grid:`; an AGREE names the cell it read:
```
.venv/bin/python -m eda.extract.table_xcheck docs/datasheets/stm32h723ze.pdf parts/STMicroelectronics/STM32H723ZET6/component.toml
```
```
adc12_tsrain_r12_47_dir: AGREE grid: one cell per stored column; number and unit equal: MIN cell [Minimum sampling time (s) | (3) Direct channels | 12 bits | Resolution | 47 | R (Ω ) AIN]
idd_run_itcm_pdis_vos0b_520mhz_typ: UNSURE no MIN/TYP/MAX header on the cited page; grid: 2 TYP cells match the cite
idd_run_periph_ahb3_mdma_vos0: AGREE grid: one cell per stored column; number and unit equal: TYP cell [I DD(Typ) | VOS0 | AHB3 | Peripheral | MDMA | Peripheral | µA/MHz | Unit]
...
summary: AGREE=1476 DISAGREE=0 UNSURE=616 FAIL=0
```
Several matching cells (the cite names `vos0b`, which the table prints as `VOS0` with a footnote, so two VOS0 groups
match), no matching cell, no unit, or a cell this row does not store (grid tables often keep each Max column as its own
row) stay UNSURE.

ST's newer template (the VNF1248F: dark filled header cells with white text, light rules) reads the same way: the
filled header blocks count as cell edges. Its `Value` column (absolute maximum ratings) holds `a to b` for a stored
min / max, or one number for a row that stores one; continuation pages (no caption, the table runs on from the page
before) are read too:
```
.venv/bin/python -m eda.extract.table_xcheck docs/datasheets/DS_vnf1248f.pdf parts/STMicroelectronics/VNF1248F/component.toml
```
```
abs_ignd: AGREE grid: one Value cell; number(s) and unit equal: Value cell [Value | mA | Unit | -I GND | Symbol | GND pin reverse DC current | Parameter]
...
summary: AGREE=195 DISAGREE=0 UNSURE=102 FAIL=0
```
Its UNSURE rows are mostly convention rows the table does not print (tolerances, `_ref` values), formulas, ESD
ratings and unit spellings the reader does not equate (kSample/s against kHz). Other vendors keep the line reader
alone (`GRID_VENDORS`).

A row whose symbol is nowhere on the cited page, and whose cite ends with the printed value in parentheses (`...,
Temp. coeff. or Cap. Change (-15 to 15 %)`), is located by that value: AGREE or DISAGREE when exactly one line prints it,
UNSURE otherwise. Its reason starts `quote:`. It needs no MIN/TYP/MAX header and no tested vendor.

```
tc_x7r: AGREE quote: the quoted value is on one line of the page; numbers and unit equal
```

**f. Gates.** `.venv/bin/python -m eda.check INA821IDGK` and `.venv/bin/python -m eda.gates`; Claude then reports the
verdict line and at most five findings. The part is `unreviewed` until the engineer reviews it (section 4).

Alternate functions of every GPIO of an ST microcontroller, from the datasheet's pin description table (one reader, the PDF text:
pin assignments only, never a number; a page whose rows and function lists do not pair up is refused). A block that assigns pins reads
the file, so `STM32H723Core` checks each bank pin against it (`BANKS-AF`):
```
.venv/bin/python -m eda.extract.st_af STM32H723ZET6
```
```
PASS: 108 GPIOs, pages 57 to 71; wrote parts/STMicroelectronics/STM32H723ZET6/alternate_functions.toml
```
`--check` reads the datasheet again and compares it with the stored file, writing nothing.

Pin skeleton alone, from any symbol (vendor names unchecked, so a pin cannot be OK without `--datasheet-index`):
```
.venv/bin/python -m eda.extract.pins_from_sym parts/Panasonic/ERJ-3EKF/ERJ-3EKF.kicad_sym
```
```
# status: UNSURE name is just the pin number
[[pin]]
number   = "1"
name     = "1"
type     = "passive"
...
# summary: pins=2 OK=0 UNSURE=2 FAIL=0
```

## 3. Series part numbers (tested)

Resistor and capacitor orderables are decoded from the series in `parts/`:
```
.venv/bin/python -m eda.newpart pn ERJ3EKF1002V GCM1885C1H101JA16D GCM188R71H104KA57D
```
```
ERJ3EKF1002V | OK | Panasonic/ERJ-3EKF: 10000 ohm
GCM1885C1H101JA16D | OK | Murata/GCM188: 100pF ±5% 50Vdc C0G
GCM188R71H104KA57D | OK | Murata/GCM188: 0.1μF ±10% 50Vdc X7R
PASS: 3 part numbers, 0 FAIL
```
They are appended to `parts/series_used.toml` (created on first use). A capacitor number includes the package letter
(`...16D`); without it the decode fails, and one failing number writes none of them:
```
GCM1885C1H101JA16 | FAIL | GCM1885C1H101JA16: no series in parts/ makes this part number
FAIL: 2 part numbers, 1 FAIL
```
The standard set of a series (so the library has the usual values without asking one by one): every E96 value of a
resistor series, and for a capacitor series each E12 capacitance with a C0G ±5 % and an X7R ±10 % row at 50 Vdc in its
`catalog.csv` (the first row by part number when several thicknesses exist):
```
.venv/bin/python -m eda.newpart std ERJ-2RKF ERJ-3EKF GCM155 GCM188
```
```
ERJ-2RKF | OK | 481 part numbers
ERJ-3EKF | OK | 481 part numbers
GCM155 | OK | 56 part numbers
GCM188 | OK | 40 part numbers
PASS: std 4 series, 1050 part numbers added, 8 already listed
```
A name that is not a resistor or capacitor series is a FAIL and nothing is written.

**Production status.** Where a datasheet prints that a part is not recommended for new designs, its `[part]` table says so:
```toml
production_status      = "NRFND"
production_status_cite = "DS p.10, Ratings <+/-1 %>, ERJ8EN row: ..."
```
No field means "not stated", never "active": nobody checked more than the datasheet. `eda.check` accepts only the words in
`eda.part.PRODUCTION_STATUS` and needs the cite. `pn` and `std` add a line when they add such a part number:
```
ERJ8ENF1002V | OK | Panasonic/ERJ-8ENF: 10000 ohm
ERJ8ENF1002V | WARNING | NRFND: not recommended for new designs (DS p.10, Ratings <+/-1 %>, ERJ8EN row: NRFND mark, legend 'Not recommended for new design' (also pp.9 and 11))
PASS: 1 part numbers, 0 FAIL
```
Tell the engineer about every WARNING.

In Python: `eda.series.decode("ERJ3EKF1002V")` returns an object with `.pn`, `.series` (`ERJ-3EKF`), `.value`
(`10000.0` ohm), `.code` and `.folder`.

## 4. Review

The `/review INA821IDGK` steps: list the part's rows, show the evidence, wait for the engineer's verdict in chat.

**First, get the datasheets.** PDFs are never committed: a part records where each one is downloaded from, and any
machine (a cloud session too) fetches them. `.venv/bin/python -m eda.fetch INA821IDGK GCM32D` (no argument: every part)
downloads each missing PDF the part cites into `docs/datasheets/`: the main datasheet (`datasheet_file` from
`datasheet_url`) and every second sheet a cite names in parentheses (`DS p.5 (GCM32D5C2J123FX01-00B-EN.pdf), ...`),
whose URL is in the part's `[sources]` table:
```
[sources]
"GCM32D5C2J123FX01-00B-EN.pdf" = { url = "https://pim.murata.com/asset/pim4/ceramicCapacitorSMD/GCM32D5C2J123FX01-00B-EN_PDF_CERAMICCAPACITORSMD", sha256 = "ca5ccfb6..." }
```
One line per PDF and a count:
```
INA821IDGK | docs/datasheets/ina821.pdf | fetched | https://www.ti.com/lit/ds/symlink/ina821.pdf
GCM32D | docs/datasheets/GCM32D5C3A682GX01-00B-EN.pdf | present | https://pim.murata.com/asset/pim4/ceramicCapacitorSMD/GCM32D5C3A682GX01-00B-EN_PDF_CERAMICCAPACITORSMD
...
LTC4364MS | docs/datasheets/ltc4364.pdf | NEEDS UPLOAD download refused: no download (Remote end closed connection without response) (by the vendor, or by this session's network allowlist) | https://www.analog.com/media/en/technical-documentation/data-sheets/ltc4364-1-4364-2.pdf
ERA-2AEB | docs/datasheets/panasonic-fixed-resistors-catalog-2026-05.pdf | NEEDS UPLOAD no URL recorded | -
6 NEEDS UPLOAD, 49 present
```
Each file is checked against the sha256 recorded for it (the main datasheet's in `lifecycle.toml` through `eda.lc
dscheck`, a second sheet's in `[sources]`). A download that differs prints `FAIL downloaded sha256 <new> differs from
recorded <old> (kept in out/fetch/<Value>/<file>)`, keeps nothing in `docs/datasheets/` and exits 1: the vendor changed
the datasheet, so tell the engineer and run the datasheet-change check (section 12) on that copy. `NEEDS UPLOAD`
means no URL is recorded, the download was refused or the URL gave a page instead of a PDF. A refusal comes from the
vendor (some, such as analog.com, refuse cloud machines; never work around one) or from a cloud environment whose
network allowlist does not name the vendor's host (www.ti.com, www.st.com, pim.murata.com, www.infineon.com,
industrial.panasonic.com, www.vishay.com): tell the engineer which, ask for that PDF and `attach` it (below). A dropped connection is retried twice. `--dry-run` downloads nothing.
After you checked the rows against newly downloaded PDFs, `.venv/bin/python -m eda.fetch --record` records the sha256
of every present PDF that has none recorded (`PASS: GCM32D GCM32ER71C226ME19-01A-EN.pdf: sha256 recorded
(7276cd9d7e54)`; the main datasheet's line is `eda.lc dscheck`'s). It never replaces a recorded sha256.

**Are the datasheets here?** `.venv/bin/python -m eda.review pdfs INA821IDGK` (no argument: every part) prints
one line per part and a count:
```
INA821IDGK | missing (file missing) | docs/datasheets/ina821.pdf | https://www.ti.com/lit/ds/symlink/ina821.pdf
1 parts, 1 datasheets missing
```
`missing` means `show` has no page evidence for that part. (`present` replaces `missing (...)` once the file is there
and is a readable PDF.) To fix it, file a PDF the engineer dragged into the prompt (you get its path) with `attach`:
```
.venv/bin/python -m eda.review attach ERJ-3EKF "/Users/me/Downloads/AOA0000C304 resistors.pdf"
```
```
PASS: ERJ-3EKF datasheet at docs/datasheets/AOA0000C304.pdf
```
`attach` copies the file to the part's `datasheet_file` (the name `pdfs` prints), whatever the source was called. It
fails, writing nothing, when the file is not a PDF (`FAIL: <path>: not a PDF (no %PDF header)`), when `datasheet_file`
is not `docs/datasheets/<name>.pdf`, or when a different file of that name exists (`FAIL: docs/datasheets/<name>.pdf
already exists with different content`). The same file again passes. A second sheet (a cite's `(<file>.pdf)`) is filed
with `--source <file>.pdf` after its URL is in the part's `[sources]` table (a recorded sha256 must match; record it
afterwards with `eda.fetch --record`):
```
.venv/bin/python -m eda.review attach ISC750P10LM "/root/uploads/infineon-pg-tdson-8-58-fpd-pdf-footprint-en.pdf" --source infineon-pg-tdson-8-58-fpd-pdf-footprint-en.pdf
```
```
PASS: ISC750P10LM second sheet at docs/datasheets/infineon-pg-tdson-8-58-fpd-pdf-footprint-en.pdf
``` With no dropped PDF, run `eda.fetch` first; only
for its `NEEDS UPLOAD` lines ask the engineer for the PDF (dragged in locally, uploaded in a cloud session); a PDF with
no usable path cannot be used. An uploaded PDF lives only in that session: when the vendor refuses cloud downloads,
record a URL that serves the same file (a distributor's copy whose sha256 matches) so later sessions can fetch it.

**The next batch.** `.venv/bin/python -m eda.review next` reads `docs/review_queue.toml` (`who`, then `[[item]]` with `part = "<Value>"` or
`block = "<Block>"`, optional `raise = [...]`; written only on the engineer's word) and prints the first item with anything due: a part's
pins, footprint and rows an analysis uses, up to six, in one batch (one look and one answer for the whole part; more rows follow six at a
time); a block's parts one at a time, then its requirements, five at a time. Its first line is how far the whole queue is: every row
and requirement it holds, reviewed or not:
```
progress: [####################----------] 66% (242 of 366 reviewed)
next: item 1 of 5, part GCM32E (who: kb1lqc)
batch: GCM32E:pins GCM32E:footprint GCM32E:rated_v
show: .venv/bin/python -m eda.review sheet GCM32E:pins GCM32E:footprint GCM32E:rated_v
left in the queue: 179 rows, 105 requirements
```
The item's `raise` lines are printed with every batch of that item; `first: .venv/bin/python -m eda.fetch <Value> ...` when a PDF is missing.
With nothing left: `nothing due in the queue`.

**Preflight.** `.venv/bin/python -m eda.review preflight [<Value>|<Block> ...]` (no argument: the queue) runs before a session: it fetches
each part's PDFs as `eda.fetch` does, builds the sheets of its due rows (`out/review/sheet-preflight-<Value>-<n>.png`) and sorts each row
into READY, LOOK (with the reason) or TOOL (a script could not do it: the error); rows whose PDF is missing wait. For a block it then
checks each requirement not reviewed (FAIL margin, ESTIMATE or ASSUMPTION, limit not reviewed) and `eda.counted`:
```
## GCM32E (part): 2 READY, 1 LOOK, 0 TOOL; 2 PDFs present
  LOOK GCM32E:pins: 2 pins, the script's pin-table check read none of them: UNSURE, compare every pin by eye
PREFLIGHT: 2 READY, 1 LOOK, 0 TOOL, 0 NEEDS UPLOAD
```
The full result, READY rows included, is in `out/review/preflight.md`. Exit 1 on any TOOL, NEEDS UPLOAD or FAIL.

`.venv/bin/python -m eda.review list` prints the rows due for release, `<rank> | <Value>:<key> | <state> | <score> |
<cite>`: rank 0 is pins and footprints, 1 rows a block analysis reads (largest sensitivity first). Rows no analysis
reads are not needed to release a part (`eda.lc` asks only for the pins, the footprint and the rows an analysis uses,
section 12), so they are one rank-2 summary line per part, largest first:
```
0 | ISC035N10NM5LF2:footprint | unreviewed | 1 | ISC035N10NM5LF2.kicad_mod
...
1 | ISC035N10NM5LF2:norm_rds_100c | unreviewed | 0 | DS p.9, Diagram 10 figure Normalized drain-source on resistance, RDS(on)=f(Tj), ID = 50 A, VGS = 10 V, read at Tj = 100 degC
...
2 | STM32H723ZET6 | 2379 rows | - | not used by any analysis: not needed for release
2 | VNF1248F | 303 rows | - | not used by any analysis: not needed for release; 290 corroborated
...
137 rows due for release: 34 block requirements, 53 pins/footprint, 50 used by an analysis; 4180 other rows, not used by any analysis, not needed for release; 1228 of them corroborated
```
A block's requirements come first, as `R | <Block>:<REQ-ID> | <state> | - | requirement: <statement>` lines (all blocks,
or the one `--block` names; none with `--board`), and the closing line then counts them (`<n> block requirements, `):
releasing a block needs every requirement reviewed (section 12). A requirement Ref works like a row's in `show`
and `mark`: `show` prints the `[[req]]` row as written, its limit resolved (the library row and its review
state, the `[design]` value and its basis, or the number written), the worst margin from the block's analysis
(`eda.report`), each input with its min / typ / max, its span of the margin, library row and review state, and the
library rows the analysis reads that are not reviewed. `sheet` refuses a requirement,
because there is no page to compare. `.venv/bin/python -m eda.review reqs <Block>` prints what the engineer reviews instead, a Markdown table of the
requirements not reviewed yet (or of the `<Block>:<REQ-ID>` refs named): id, statement, limit, where the limit comes from, worst margin, result, hash (for `mark`).
Under it, per requirement, comes what the margin is made of (`eda.buildup`): every datasheet row and `[design]` value that its function reaches in `analysis.py`, with
its min / typ / max, the row's own conditions (the table-wide header sentences are cut), cite, review state or basis; a `total:` line (worst margin against the
limit, PASS or FAIL); a line that says whether every datasheet row used, the limit's included, is reviewed (or names those that are not); and its section of
`ANALYSIS.md`. A read whose key is only known while the code runs is listed as written, and is not counted in the review line.
`mark <Block>:<REQ-ID>@<hash12>` (the `hash` column of `reqs`) writes `reviewed = "<who> <date> <hash12>"` into that `[[req]]` row of `requirements.toml` (a text edit:
comments stay; the file must re-read differing only in the mark), and any edit to the row makes the mark stale.
```
.venv/bin/python -m eda.review show HighSideSwitchMonitor:DIFF-SHORT
== HighSideSwitchMonitor:DIFF-SHORT  unreviewed  hash f07a647d27d1  mark -
[[req]]
id = "DIFF-SHORT"
...
limit: library row INA229AIDGS:vin_diff_abs.max (reviewed); cite: DS p.3, 6.1 Absolute Maximum Ratings, ...
limit value: 40 V   worst margin: 2.2 V (best 2.2 V)   PASS   analysis: req_diff_short() in analysis.py
inputs by sensitivity (input | its min / typ / max | span of the margin | library row | review):
  vbus | 37.8 V / - / 37.8 V | 0 V | design value | -
library rows this block's analysis reads that are not reviewed: GCM188[GCM1885C2A682JE02]:capacitance, ...
```
`--unused` lists the rank-2 rows one by one instead of the summary lines; `--all` lists every row, reviewed ones too,
and closes with `<n> rows: <n> pins/footprint, <n> used by an analysis, <n> other`. Never tell the engineer the
rank-2 rows are "due": they matter only once an analysis reads them, and then they move to rank 1.
`--block <Block>` and `--board <Board>` limit the list to the parts that block or board uses (section 13); a name with no
directory fails with `FAIL: no blocks/<name> in this repository.` and exit 2.

`.venv/bin/python -m eda.review show ERJ-3EKF:p70 ERJ-3EKF:pins` shows, per row, the row as written, its state, and the
evidence:
```
== ERJ-3EKF:p70  reviewed  hash dd577a2703b9  mark kb1lqc 2026-11-22 dd577a2703b9
[param.p70]
reviewed = "kb1lqc 2026-11-22 dd577a2703b9"
name       = "Rated power at 70 degC"
...
cite       = "DS PDF p.3, Ratings <+/-1 %>, Power rating (70 degC) (W), ERJ3EK row"
datasheet: docs/datasheets/AOA0000C304.pdf not on this machine (file missing); open item
```
With the PDF present it also prints the resolved page, the `table_xcheck` verdict, the text-layer lines holding the
row's symbol, and writes a crop to `out/review/<Value>/<key>.png` for Claude to read. A row with no PDF has no evidence:
get the PDF first. Pass `<Value>:pins` and `<Value>:footprint` for the pin table and the `.kicad_mod`; a family
variant's own row is `<Variant>:<key>`.

**The review sheet: what the engineer looks at.** A picture is made only where there is a datasheet page to compare with: a ref without one
is printed as `NO PICTURE: <why>` and left out. `show` writes crops for you to read; the engineer should see the
page too, not only your reading of it. `.venv/bin/python -m eda.review sheet TPS48000QDGXQ1:v_g_good
TPS48000QDGXQ1:v_scp_r10k5 ISC035N10NM5LF2:vbr_dss VNF1248F:pins INA229AIDGS:footprint` writes one picture per six
refs: per row a label (number, Ref, state, name, the stored `min / typ / max unit` and conditions, the cite and the
`table_xcheck` verdict) over a tight crop of the cited page, the table's column header and the row's line with one line
of context above and below, the row's line outlined in red:
```
1 | TPS48000QDGXQ1:v_g_good | line found: 'V (G_GOOD) VGS good threshold 5.32 7 8.48 V' | DS p.7, 5.5 Electrical Characteristics, Gate Driver Outputs, V(G_GOOD)
2 | TPS48000QDGXQ1:v_scp_r10k5 | line found: 'V (SCP) SCP threshold R (ISCP) = 10.5 kΩ 31.1 40 48.9 mV' | DS p.7, 5.5 Electrical Characteristics, Short Circuit Protection, V(SCP), R(ISCP) = 10.5 kohm
3 | ISC035N10NM5LF2:vbr_dss | line found: 'Drain‑source breakdown voltage V 100 ‑ ‑ V V =0 V, I =1 mA' | DS p.5, Table 4 Static characteristics, Drain-source breakdown voltage V(BR)DSS
4 | VNF1248F:pins | pin table: p.4 whole page | [[pin]] table
5 | INA229AIDGS:footprint | drawing of 10 pads; land rows' page p.45 (whole page) | INA229AIDGS.kicad_mod
sheet: out/review/sheet-tps48000qdgxq1-1.png
```
After the `sheet:` lines the command prints what the engineer reads under the picture, so the picture need not be opened to write it:
```
| # | Ref | ours | datasheet | match | xcheck | found | hash |
|---|---|---|---|---|---|---|---|
| 1 | GCM32E:tc_x7r | -15 / - / 15 % | -15 to 15 % -55 to 125℃ 25℃ DC 16V 22μF +/-20% -55 to 125℃ Reflow | OK | AGREE | line | ff0abd6efc85 |

#1 GCM32E:pins@b78130ca19ed: 2 pins, the script's pin-table check read none of them: UNSURE, compare every pin by eye
```
`found` is `exact cell`, `line`, `whole page` or `not found`. `match` compares the stored `min / typ / max` with the numbers of that cell or line only: `OK` when
each is printed there with its sign, `DIFF (<keys>)` when one is not, `UNSURE: <why>` when nothing exact was found (whole page, not found, several lines match) or the
line does not say which number is which (two rows on one line, numbers out of min/typ/max order, stated against a pin, no number), or `UNSURE: number also a condition` when a stored number is printed only as a test condition (after `=` or `at`, or a number of the row's own `conditions`). On a found line under a header that prints MIN, TYP (or NOM) and MAX, each number is placed under the header word nearest it on the page, and `match` is `OK (columns)` or `DIFF (columns: <keys>)`: that settles which number is which. `xcheck` is `table_xcheck`'s
verdict on the PDF the row's cite names: `AGREE`, `DISAGREE`, `UNSURE`, `not independent` (a script wrote the row from the same text layer) or `not checked`
(family-variant rows). A row needs a look when `match` is not `OK` or `xcheck` is `DISAGREE`. On a `line`, `OK` does not say the numbers are in the right column.

`<Value>:pins` gets one line: the pins that match `eda.extract.pin_grid`, those it could not read, and the mismatches. It reads ST-style pin tables (a number
column per package) and the one-package `NAME | NO | TYPE` table of Texas Instruments and most other makers. There it compares the name (an en dash
reads as a hyphen, `~{EF}` as `EF`) and the type: `O` allows output, open collector or tri-state, and a word that fixes no KiCad type (`A`, `ANALOG`,
`DIGITAL`) is not compared. For a table it cannot read, the pins are compared by eye.

Every footprint picture draws the part itself over the pads, from the 3D model `eda.step_shapes` draws from its rows (`eda.outline`):
orange, each terminal at the nominal rows, drawn as its metal up to the 0.25 mm gage plane where a datasheet measures a foot
(so a gullwing's shoulder, in the air, is left out) and, on the side away from the part's centre, to its outer face (a J-bend's toe);
a flat terminal with a slot cut in from its outer end (a Kelvin strip's sense finger, a TDSON's drain fingers) is drawn as its prongs
and the bar that joins them, each with its own envelope; purple dashed, the furthest it can reach and green dashed, where it always
stands, with every row the model reads taken at its min and its max and the shifts of each edge added up (a worst-case stack: span,
foot length, lead width and the rest together); black dotted, the furthest the part reaches. So the sheet shows how the pads sit under
the leads over all their tolerances, not only their sizes.

`<Value>:footprint` gets the callout table (`maker's callout | ours | our value (mm) | check`, in the drawing's order), the quantity table
(`quantity | datasheet row | datasheet | ours | check`), the land check, and a last line with every `not compared` callout and every corner radius of ours that
no callout prints:
```
#1 XAL6060:footprint@<hash12>:
| maker's callout | ours | our value (mm) | check |
|---|---|---|---|
| 0.159 | inch: the mm callout 4,04 under it | - | - |
| 4,04 | pitch | 4.04 | OK |
...
callouts not compared: none; corner radii of ours that no callout prints (mm): none
```
In a fully ruled table the row is found by its cells (`eda.extract.grid.locate`): the value cells are outlined thick, the cells that label them
thin, and the note says `DIFFERS` when a cell prints another number than the row. A limit printed as a share of a rail (`0.3VDD`) is matched to the row's `text`, and one `+/-` cell to its min and max. In any other table the row's line is the one that prints its symbol (or its name) and the most of its stored numbers, with words of the
cite's last part breaking ties. `(and 1 more)` means two lines match equally (both are outlined, and the label says
so: the engineer picks); `row line not found` shows the cited table or the whole page instead, and the label says
that too. `<Value>:pins` lists the stored pins over the cited pin table page(s). When the table runs over
more than two pages and the maker prints a pinout drawing with every pin, it writes one picture per side of the package instead:
each pin of the drawing with ours on the same line (ours red, the datasheet black). `eda.extract.pin_grid` compares each pin with its row of the pin
table (name, type, I/O structure, every function our text names); what differs is listed on the picture and in the output.
The picture leaves the function text out: the script checks the names in it, and a sentence of ours in it is checked by you and reported in words. `<Value>:footprint` draws the
footprint's pads (numbered, corners rounded as the file gives them, with a 1 mm scale bar) with the dimensions that the
maker's own land drawing prints, and its letters (`a = 0.65`), so the two compare one to one. They come from the `[land]` map. A part without a
map (most connectors) gets a general set: the size of pad 1 with the count of pads that size ("10X 0.3"), its pitch with the count of equal
steps ("8X 0.5"), the centre-to-centre span across the rows (two pads: centre-to-centre and the gap), and the overall
extent. Every number on the drawing is measured from the footprint file, never read from the datasheet. Corner radii are
given as a land drawing prints them: one red leader for each distinct radius measured on the pads (to 0.001 mm), its arrow on
the midpoint of one arc that has it. The label is `3X R0.223` when one pad alone has the radius, on 3 arcs (arcs are counted,
not pads); else `R0.05 TYP` when more than half of the pads have it; else `R0.1`. Square corners (under 0.01 mm) get none. The
leader's place is chosen by script to keep clear of the copper, the dimensions and the other labels, as far as the drawing
has room. A custom pad's number is drawn in its copper (an L-shaped pad's box centre is its inner corner). Above the drawing a
table sets each of these quantities beside the `[land]` row it is checked against (`quantity | datasheet row | datasheet
| footprint | check`), then the land check. Under the drawing, with a `[land]` map, comes a close-up of the maker's drawing with the same numbers
outlined in red, where the page prints them on the drawing, then the whole land-pattern page (a drawing with letters has its numbers in a table there).
The label also ends with a table of the drawing's callouts, to read the maker's drawing one by one (`maker's callout |
ours | our value (mm) | check`): every line of the page's text that is one dimension, as printed ("24X (0.25)",
"(R0.05) TYP", "3X (R0.223)", "0.000 PKG"), first those written upwards from left to right, then the level ones left of
the middle and right of it, each top to bottom. A callout is compared with a `[land]` row whose cite is on that page and
ends with the same text (`, top`, `, left`, `, right` or `, bottom` after it picks the outermost of equal callouts), and
an `R` callout with the arc radii measured on the pads (OK within the land tolerance, the pads named).
A drawing that prints only letters (Murata "a, b, c" with the numbers in a table by chip code, Panasonic and Vishay land tables) is read by its letters:
when every `[land]` row on the page is named by one letter that is its `symbol`, ends its cite (`, a` or `, column a`) and stands on the page, the callout
table has one line per letter (`a = 2 to 2.4 | gap between pads | 2.2 | OK`, the ranges of its rows) and no numbers from the table are read as callouts. Every other one is
`not compared`: nothing is guessed. Counts ("24X") are not checked, and a diameter sign missing from the PDF text is
not shown.
`--name <name>` names the picture (default: the first ref's part). An unknown ref fails with `FAIL: <ref>: no such
row` and exit 2 (as `show` does).

Show the picture to the engineer: in a cloud session send the PNG with the file-sending tool, displayed inline
(`display: render`); in a local terminal, which cannot draw images, give its path for them to open. Then list the same
rows in text (Ref, stored values, verdict, anything you saw differ) and ask which are OK.

**Stamping.** Only for rows the engineer named as OK in chat, and only the rows they named. Run one plain command;
the engineer's approval at the permission prompt is the stamp (the guard in section 9 forces that prompt). Pass
`--who` with the engineer's login (ask once per session), never a guess:
```
.venv/bin/python -m eda.review mark INA821IDGK:pins@<hash12> INA821IDGK:footprint@<hash12> INA821IDGK:vs_abs@<hash12> --who <login>
```
Each `<hash12>` is the row's hash as the engineer was shown it (`sheet`'s `hash` column or `<Ref>@<hash12>` head, `show`'s `hash`, `reqs`' column). A Ref with no hash, or whose row changed since, fails with `FAIL: <Ref> changed since it was shown (shown <h>, now <h>): show it
again` (or `has no @<hash12>`), and nothing is marked for any Ref. It writes `reviewed = "your-login <today> <hash12>"` into each table and prints `MARKED <Ref> = "..."` per row, then
`PASS: <n> marks written`. Every Ref is checked first, so one typo marks nothing. `--who` can be replaced by the
environment variable `AGENTEDA_WHO`.

**Table review: one decision per datasheet table.** A large part (the STM32H723ZET6 has 2379 rows in 106 tables)
is reviewed a table at a time. `.venv/bin/python -m eda.review tables STM32H723ZET6` groups the part's rows by the
table their cite names (`DS p.<n>, <table title>, <row>`; a `(continued)` page joins its table) and prints one line
per table and a total. Needs the datasheet on this machine (`pdfs`, `attach`):
```
STM32H723ZET6 | Table 29. Peripheral current consumption in Run mode | 568 rows | reviewed 0 stale 0 unreviewed 568 | used 0 | xcheck AGREE 564 DISAGREE 0 UNSURE 4 | table mark covers 568 | hash b88627aeafec
STM32H723ZET6 | Table 84. Minimum sampling time vs RAIN (12-bit ADC) | 156 rows | reviewed 0 stale 0 unreviewed 156 | used 0 | xcheck AGREE 156 DISAGREE 0 UNSURE 0 | table mark covers 156 | hash a8e2ce6312db
...
STM32H723ZET6: 106 tables, 2379 rows; table marks would cover 2353 rows
```
A table mark leaves out, for row-by-row review: rows already reviewed, rows a block analysis uses (they move a margin),
rows `table_xcheck` DISAGREEs with, and rows whose cited page is not found once in the PDF (no page evidence). UNSURE
rows are in: the script could not read them, so the evidence is the page image, as in a row-by-row review. Without the
PDF the line reads `xcheck -` and `table mark covers 0`.

`.venv/bin/python -m eda.review show STM32H723ZET6 --table "Table 29"` (the title as `tables` prints it, or a unique
start of it that ends at a word boundary) prints the table hash, one line per row (rows a table mark would skip first,
with the reason) and one crop per cited page:
```
== STM32H723ZET6 table "Table 29. Peripheral current consumption in Run mode"  568 rows  hash b88627aeafec  table mark covers 568
key | state | symbol | conditions | min / typ / max unit | table_xcheck | table mark
idd_run_periph_ahb3_mdma_vos0 | unreviewed | IDD(Typ) | TA = 25 degC; VDD = 3.3 V; VOS0; typical, per MHz of fCK (DS p.104 conditions) | - / 3.7 / - uA/MHz | AGREE | MARK
...
page p.104 (PDF p.104): crop: out/review/STM32H723ZET6/table-29-peripheral-current-consumption-in-run-mode-p104.png (table 'Table 29. Peripheral current consumption in Run mode')
page p.105 (PDF p.105): crop: out/review/STM32H723ZET6/table-29-peripheral-current-consumption-in-run-mode-p105.png (full page (cited table title not found once))
...
```
Read every crop and compare every MARK row's numbers, unit and conditions with the page yourself. The cross-check is
a second reader, not the review: it is UNSURE on many layouts (merged rows it cannot tell apart, formulas, rows the table
does not print), and an AGREE row still gets your reading. Report to the engineer: the row count, the
table_xcheck counts, every row where your reading differs from the stored row (with the page), and every SKIP row with
its reason. Do not offer a table for a table mark while any of your readings differ; fix the row first (a mismatch is a
finding, never something to stamp).

When the engineer names the table as OK in chat, restate the part, the table title, the number of rows it marks and
the hash, then run one plain command (the guard asks first, section 9):
```
.venv/bin/python -m eda.review mark STM32H723ZET6 --table "Table 29" --hash b88627aeafec --who <login>
```
It writes each row's own mark (`reviewed = "<login> <today> <row hash12>"`, the same as a row mark, so an edit later
makes only that row stale) and prints `MARKED <Ref> = "..."` or `SKIPPED <Ref>: <reason>` per row, then
`PASS: <n> marks written for table "<title>"; <n> rows left for row-by-row review, <n> already reviewed`. It fails,
writing nothing, with `FAIL: table "<title>" is now hash <h>, not <h>: it changed since it was shown. ...` when any
row of the table changed, was added or was removed since `show` (show it again and re-present), and with
`FAIL: <Value>: datasheet ... not on this machine ...; a table mark needs the page evidence. Nothing marked` without
the PDF. A mark command, row or table, writes each file once: every Ref is checked first, so one typo marks nothing.

**States.** `reviewed`: the mark's hash equals the row's hash today. `stale`: the row was edited after the mark;
review it again. `unreviewed`: no mark. A part's `eda.part.load(...).review_state("pins")` returns the state in code.

## 5. Use a part in code (tested)

```python
from eda import part
r = part.load("ERJ-3EKF")
r.param("p70")             # Param(max=100 mW)       the datasheet row, in SI units (W), with its cite and state
r.param("tol")             # Param(min=-0.01, max=0.01)
r.review_state("p70")      # 'reviewed'
r.review_state("pins")     # 'reviewed'
r.mpn(10000.0)             # 'ERJ3EKF1002V'         the orderable number for a value
```
A `Param` holds `min`, `typ`, `max` in SI base units plus `unit`, `cite`, `conditions`, `ref` (`ERJ-3EKF:p70`) and
`review`. Build your own with `Param.tol(5, 0.02, "V")` (5 V ±2 %) or `Param.exact(10, "kohm")`.

## 6. Worst-case analysis (tested)

The method every block follows, and the format it is written up in: [BLOCK_ANALYSIS.md](BLOCK_ANALYSIS.md).

A resistor divider from a 5 V ±2 % supply with two 10 kohm ±1 % resistors:
```python
from eda.param import Param
from eda.wca import wca, sweep, sensitivity

def vout(vin, r1, r2):
    return vin * r2 / (r1 + r2)

vin, r1, r2 = Param.tol(5, 0.02, "V"), Param.tol(10, 0.01, "kohm"), Param.tol(10, 0.01, "kohm")

wca(vout, unit="V", vin=vin, r1=r1, r2=r2)
# Param(min=2.425 V, typ=2.5 V, max=2.575 V)          every min/max corner of every input

sensitivity(vout, vin=vin, r1=r1, r2=r2)
# {'vin': 0.0999..., 'r1': 0.0250..., 'r2': 0.0250...}   volts of output span per input, largest first

for x, p in sweep(vout, "vin", [4.5, 5, 5.5], r1=r1, r2=r2):
    print(x, p)
# 4.5 Param(min=2.228, typ=2.25, max=2.272)
# 5 Param(min=2.475, typ=2.5, max=2.525)
# 5.5 Param(min=2.723, typ=2.75, max=2.777)
```
`wca(..., samples=N)` also tries N interior points per input, for a function that is not monotonic. An input with no
`min` or `max` (a typical-only or text rating) raises an error that names it: give it a bound explicitly. Inputs read
through `part.param(...)` carry their row, so an analysis can report which rows it used and whether they are reviewed.

### Worst-case resistor (eda.resistor)

One factor R / R_nominal for a Panasonic ERA or ERJ resistor, from the rows of its series, at one of three stages:

| Stage | Holds |
|---|---|
| `new` | (1 ± tolerance)(1 ± TCR x (t - t_ref)); t_ref is where the tolerance is measured, read from its row (20 degC) |
| `soldered` | `new`, plus the soldering heat test limit |
| `aged` | `soldered`, plus the endurance test limit |

```
.venv/bin/python -m eda.resistor show ERA3AEB103V 0 70
ERA3AEB103V | ERA-3AEB | 10000 ohm | resistor at 0 to 70 degC
new | 9977.512 to 10022.51 ohm | -0.2249 % to +0.2251 % | factor 0.997751 to 1.002251
soldered | 9967.512 to 10032.51 ohm | -0.3249 % to +0.3251 % | factor 0.996751 to 1.003251
aged | 9957.512 to 10042.51 ohm | -0.4249 % to +0.4251 % | factor 0.995751 to 1.004251
new adds:
  tolerance | +/-0.1 % | ERA-3AEB:tol | unreviewed | ...
  ...
aged adds:
  endurance test limit | +/-0.1 % | ERA-3AEB:perf_endurance_85c | unreviewed | 85 degC, rated voltage, 1.5 h ON / 0.5 h OFF, 1000 h | ...
not in any window (separate tests):
  overload test limit | +/-0.1 % | ERA-3AEB:perf_overload | unreviewed | ...
  ...
```
In code:
```python
from eda.resistor import window
w = window("ERA-3AEB", 0, 70, "aged")   # or a loaded part; the temperature of the resistor itself, self-heating included
w.factor    # Param, typ = 1, min 0.995751, max 1.004251: an input for eda.wca
w.terms     # the rows in it: .name, .ref, .param, .cite, .review, .conditions
w.others    # the five other performance tests, which are not in it
```
- **Endurance test limit** is its only name. It is the change allowed after the hours, temperature and load in the row. It is not a limit for
  the life of a product, and a longer or hotter use is not covered.
- The two test limits are added. Each is printed as a change (ΔR) in its test, so multiplying the terms would put the
  maximum slightly higher (ERJ-3EKF, 0 to 70 degC, aged: 1.045705, not 1.045050).
- The seven performance tests are separate tests, so they are never all added. When a board really sees one of the other
  five (damp heat, say), that is a decision for the engineer.
- `ValueError`: a part outside the seven series, a temperature outside `category_temp`, a missing, doubled or uncited row, an unexpected
  unit. WSK shunts are refused because their limits add a fixed resistance to the percentage.
- `.venv/bin/python -m eda.resistor check` tests the rows of all seven series offline, and `eda.check` runs the same test.

HighSideSwitchMonitor uses it: `RF_AGED` and `RJ_AGED` are the `aged` factors, and `RF` is the `new` one, for the rows that never held the
soldering limit (engineer, 2026-12-24). Which stage another block is judged at is the engineer's decision.

## 7. Part equations (tested)

A part with `calc.py` holds datasheet formulas that import only `math`, with worked `EXAMPLES` that `eda.check`
reproduces, and an `INPUTS` map from each function's arguments to rows:
```python
r = part.load("ERJ-3EKF")
r.inputs("rated_voltage")                # {'p70': 0.1, 'v_limit': 75.0}   arguments from the rows
r.calc.rated_voltage(10e3, 0.1, 75.0)    # 31.622776601683793 V            min(sqrt(P x R), limiting voltage)
```
An `EXAMPLES` entry is `(function, kwargs, expected, tolerance, cite)`:
```python
("rated_voltage", {"r": 1.0e6, "p70": 0.1, "v_limit": 75.0}, 75.0, 1e-9, "DS PDF p.3, Ratings <+/-1 %>, ...")
```

A function that holds a row's number in its own code (a printed formula, or a table value written as a constant or a
default) names the row in `ROWS`: `ROWS = {"vil_boot0_max": ["io_vil_boot0_max"]}`. Calling that function then records
the row as read, like `Part.param`, so `eda.review list` shows it as used by an analysis. Rows passed in as arguments
(`INPUTS`) need no entry. `eda.check` fails a `ROWS` name that is not a function or a row of the part.

## 8. Families and capacitor series (tested)

A family directory with `variants.toml` holds several orderable values that share rows; load one with `variant=`:
```python
v = part.load("INA241DGK", variant="INA241A2IDGK")
v.value                # 'INA241A2IDGK'
v.param("gain")        # Param(typ=20)        this variant's own row
v.info["mpn"]          # 'INA241A2IDGKR'
```
A capacitor series lists its orderables in `catalog.csv`; `select` picks one and returns the rows that apply to it:
```python
c = part.load("GCM188")
s = c.select(100e-12, 50, "C0G", "±5%")
s.mpn          # 'GCM1885C1H101JA16D'
s.capacitance  # Param(min=95 pF, typ=100 pF, max=105 pF)
s.part.param("tc")   # Param(min=-3e-05 1/degC, max=3e-05 1/degC)
```
A new dielectric of a Murata series is added from the CSV export of Murata's product search, which the engineer supplies:
```
.venv/bin/python -m eda.catalog add series-product-list.csv GCM32D X7S
GCM32DC72A475KE02 | added
GCM32DC72A475ME02 | added
PASS: 2 rows added to GCM32D/catalog.csv
```
It writes nothing when a part is not in production, is not rated -55 to 125 degC, or a row the catalog has differs from the export.
`eda.catalog compare <export.csv> [<Series> ...]` only compares. Add the dielectric's rows and `tc_param` entry to `component.toml` by hand,
and fetch its DC bias curves (section 19).

Catalog rows are always `unreviewed`: no mark covers them. `s.capacitance_at(volts)` gives the typical capacitance of a Murata X7R or X7S
part under DC bias (section 19).

## 9. Stamp guard

`.claude/hooks/guard_review.py` makes any command or edit that records an engineer's decision ask first: `eda.review
mark` (row or `--table`) or `eda.lc promote` in any spelling (venv path, `cd ... &&`, an environment prefix), a `sed` or `tee` that writes
`reviewed = ` into a `component.toml` or `variants.toml` or `state = ` into a `lifecycle.toml`, and an Edit or Write
that adds a `reviewed` key to the first two or a `state` key to the third. Reading commands (`eda.review list`, `tables`, `show`,
`pdfs`, `eda.lc status`, `where-used`, `board`) and `eda.lc revise` never ask. It is wired in `.claude/settings.json` as a `PreToolUse` hook on Bash, Edit, Write and MultiEdit, together with
the permission rule `Bash(*eda.review mark*)`; `tests/test_guard.py` tests the hook. The approval prompt it forces is
the engineer's stamp: if it does not appear, stop and tell the engineer, and do not run the command another way.

## 10. When something fails

| Output | Meaning and fix |
|---|---|
| `footprint UNCHECKED: not drawn: ...` from `eda.intake fill` | A row is missing: answer the question it lists, then run `fill` again (section 17). |
| `MISSING` from `eda.pkgdoc find` | No document prints the package drawing: search the maker's site, then ask the engineer for that PDF (section 17). |
| `directory FAIL: ... already exists` | The part exists. Edit it, or pick another `<Value>`. |
| `symbol FAIL: ambiguous: a.kicad_sym, b.kicad_sym` | Keep one file of each kind in the vendor folder. |
| `pin 1: missing 'function'` from `eda.check` | The template is not filled yet; fill from the pin table. |
| `datasheet: ... not on this machine (file missing)` | File the PDF with `eda.review attach <Value> <pdf>` (a dragged-in file or a download; `eda.review pdfs <Value>` prints the path and URL); review has no evidence without it. |
| `datasheet FAIL: <pdf>: file missing` from `newpart` | The `--datasheet-pdf` path is wrong, the download failed, or the file is not a PDF. |
| `datasheet FAIL: docs/datasheets/<name> already exists with different content` | A different PDF of that name is already there. Ask the engineer which is right; rename or remove one. |
| `no series in parts/ makes this part number` | Wrong or incomplete number (capacitors need the package letter), or the series is not in the library. |
| a `stale` row | The row changed after review. Review it again; never edit a reviewed row to pass a test. |
| `FAIL: table "<title>" is now hash ..., not ...` | A row of the table changed since `show --table`. Show it again, re-present the evidence, and ask again; nothing was marked. |
| `KeyError: <Value>: table '<name>': ...` | The table name matched no table or several. Use the title as `eda.review tables <Value>` prints it. |
| `FAIL: give --who <login>` | Add `--who <login>` or set `AGENTEDA_WHO`. |
| `FAIL: no blocks/X in this repository.` | `--block`/`--board` name a directory that does not exist; `ls blocks boards`. |

## 11. The KiCad library

`.venv/bin/python -m eda.kicad build` turns the parts into a KiCad 10 library under `out/kicad/` (git-ignored):
```
PASS: out/kicad/ 1088 symbols, 34 footprints, 26 3d models
symbols per library: AgentEDA_ICs 23, AgentEDA_MOSFETs 3, AgentEDA_Resistors 964, AgentEDA_Capacitors 98, AgentEDA_Inductors 0, AgentEDA_Connectors 0, AgentEDA_Diodes 0, AgentEDA_Misc 0
```
- `AgentEDA_<Group>.kicad_sym`, one per group: ICs, MOSFETs, Resistors, Capacitors, Inductors, Connectors, Diodes, Misc
  (all eight are always written, empty or not, so the installed library tables never change). A part goes to its
  group by the `category` in its `[part]` table (`eda.kicad.group_of`: `mosfet` to MOSFETs, anything with `resistor`
  to Resistors, `capacitor_mlcc` to Capacitors, amplifiers, controllers, drivers, monitors and the like to ICs, and
  a category that matches nothing to Misc; a test fails when a library part lands in Misc). A derived symbol stays
  in its parent's library. Each holds every non-series part's symbol, a derived symbol (`extends`) for each variant of a family, and
  one standalone symbol per orderable part number in `parts/series_used.toml` (add with section 3). A series (ERJ,
  ERA, WSK, GCM) has no symbol of its own: only real orderable part numbers appear in the library. Fields: `MPN`, `Manufacturer`, `Datasheet`, `PartRev`,
  `Lifecycle`, `Footprint` = `AgentEDA:<Value>`, and an empty `Role`. A derived resistor reads `Value` `10 kohm`.
- **Ratings fields** (`eda.ratings`): each symbol also carries the rows its part's `[ratings]` table names, as printed
  (no per-field review state: the `Lifecycle` field says how far the part is), and a hidden `Ratings source` field
  with each cite. A series
  orderable adds its own: a resistor's tolerance (its code) and TCR (the row whose range holds its value), a
  capacitor's capacitance, tolerance, rated voltage and dielectric (its catalog.csv row: unreviewed, no mark covers
  catalog rows) and TC (`tc_param`). `ERJ3EKF1002V` gets `Tolerance` `±1 %`, `Power` `0.1 W`, `Voltage` `75 V`,
  `Temperature` `-55 to 155 °C`, `AEC-Q200` `Grade 0`, `TCR` `±100 ppm/°C`; its Description starts
  `10 kohm: Tolerance ±1 %, Power 0.1 W, ...` and its keywords add `ERJ3EKF1002V 10k 10kohm 10kΩ ±1% 0.1W 75V 0603`
  (tested in `tests/test_ratings.py`). The usual `[ratings]` per kind:

  | kind | fields |
  |---|---|
  | resistor | `Power`, `Voltage`, `Temperature`, `AEC-Q200`, `TCR` (+ `Tolerance` on a plain part) |
  | capacitor series | `Temperature = { X7R = "op_temp_x7r", C0G = "op_temp_c0g" }` (the rest come from the catalog) |
  | MOSFET | `VDS`, `VGS`, `ID`, `RDS(on)` (`rds_on_10v.max`), `Qg`, `Tj` |
  | IC | `Supply`, `Supply abs max`, `Common mode` (an amplifier), `Temperature`, `Tj` |
  | inductor family | `Inductance`, `Tolerance`, `DCR` (`dcr.max`), `Isat`, `Irms`, `Voltage`, `Temperature` |

  In a family (`variants.toml`) a field may name a row that every variant carries: each variant's symbol shows its own value
  and the family's symbol leaves the field out. A variant with an inductance row `l` also gets the keywords `6.8u 6.8uH 6.8µH`.

  `eda.check` fails a `[ratings]` entry naming a row the part does not have, or a column the row does not print.
- `AgentEDA.pretty/`: the footprints, with the 3D model pointed at `${AGENTEDA_KICAD}/AgentEDA.3dshapes/<Value>.step`.
- `AgentEDA.3dshapes/`: a maker's STEP file is copied; a model with `[model] draw` (section 17) is drawn from the part's rows in the build itself, so
  it follows `component.toml` even when the stored `.step` is older (`eda.step` reports that as `DIFF`). A drawing that fails stops the build, and parts
  without any model are named: `no 3D model: <Value>, ...`.
- `AgentEDA.3dshapes/`, `sym-lib-table` and `fp-lib-table` (snippets that use `${AGENTEDA_KICAD}`).
- The build is byte-identical between runs. It writes nothing and exits 1 when a part's symbol pin numbers, footprint
  pad numbers and `[[pin]]` numbers disagree (the lines name the part and the numbers).

**Verify with KiCad** (`kicad-cli` is `/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli` on macOS, and on the path in a cloud session after `/setup`):
```
K=/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli
mkdir -p out/svg/sym out/svg/fp
for f in out/kicad/AgentEDA_*.kicad_sym; do $K sym export svg $f -o out/svg/sym; done
$K fp export svg out/kicad/AgentEDA.pretty -o out/svg/fp
```
Each export prints `Done.` on success. Here: 1088 symbols gave 1090 SVGs (a multi-unit symbol is one SVG per unit) and 34
footprints gave 34. CI runs the same check (`kicad10` job); fewer SVGs than symbols or footprints is a failure.

**Install into the engineer's KiCad** (only after they say yes in chat; close KiCad first):
```
.venv/bin/python -m eda.kicad install [--out <built dir>] [--config <KiCad 10 config dir>]
```
```
sym-lib-table | OK | AgentEDA -> ${AGENTEDA_KICAD}/AgentEDA.kicad_sym
fp-lib-table | OK | AgentEDA -> ${AGENTEDA_KICAD}/AgentEDA.pretty
kicad_common.json | OK | AGENTEDA_KICAD = /Users/<you>/dev/AgentEDA/out/kicad
PASS: AgentEDA installed in <config dir>; restart KiCad to load it (backups: *.bak-20261208-135311)
```
The config directory defaults to `~/Library/Preferences/kicad/10.0` (macOS) or `~/.config/kicad/10.0`. Each of the
three files is copied to `<name>.bak-<time>` first. Running it again replaces the entry; there is never more than one
`AgentEDA` line per table. `.venv/bin/python -m eda.kicad uninstall [--config <dir>]` removes the entries and the variable, restoring the tables
byte for byte (tested). It fails without writing when nothing is built (`FAIL: <dir> holds no built library; run
python -m eda.kicad build first`) or no config directory is found. The values above were captured against a scratch
copy of the real config.

**Land pattern check.** A part may carry a `[land]` table mapping measured footprint quantities (`pad_w`, `pad_l`,
`pitch`, `pad_gap`, `row_span`, `positions`, ... listed in `eda.kicad`) to `[param.<key>]` rows with the datasheet's land
numbers (unit `mm`; `pad_count` and `positions` unitless). A quantity names one row or a list of rows
(`pad_w = ["land_b_015", "land_b_020"]`): with a list the footprint must pass every row, for a datasheet that prints one
land row per chip tolerance and a footprint drawn to fit them all. `eda.kicad.land_check(folder, data)` returns
`VERIFIED` (every mapped row matches the footprint within 0.01 mm), `DIFF` (it lists each difference) or `UNCHECKED`
(no map, an incomplete map, or a footprint shape it cannot measure). Measured: custom-shape pads as their bounding box,
two square pads as one row, and a row gap of a whole number of pitches as a position without a pad (`positions` counts
it, `pad_count` does not; `VERIFIED` then carries a `note:` naming the pads either side). A two-row power package with
a drain tab measures `row1_pos` (origin to the pad-1 row centre line) and `ep_far` (origin to the tab edge away from
pin 1): the drawing dimensions both from its crosshair, the footprint's origin; when the other row's pads lie inside the
tab, those two stand in for a row dimension, and that row's pad size counts as tab copper, not a second signal size. `eda.check` validates the
table; `eda.lc promote <part> InReview` refuses a `DIFF`. A four-sided package with four corner pads of their own size (TI's
WQFN-FCRLF, RZT0020A) measures `corner_w`, `corner_l` and the lines of the corner pad's two legs from the origin (`corner_x`,
`corner_y`: the legs are as wide as the signal pads); side rows at different distances measure `col_x` and `row_y`; and
`along_x`, `along_y` are the sets of pad-centre distances from the origin along the rows ("2X (0.55)"), mapped to a list of
rows that together must give the same set: they stand in for `pitch`, and are needed where the steps are uneven. `ep_x` and
`ep_y` are the exposed pad's centre from the origin. The footprint picture draws a custom pad as its own outline. Here: 52
parts with a `[land]` map, all `VERIFIED`.

**Through-hole land patterns** (`[land.holes]`). A connector's land drawing places hole centres from each other and prints each
drill; its holes follow no row pattern. `[land.holes]` names, for each land row, in the order the drawing prints them, what the
row measures on the footprint: `"drill <sel>"` (every selected drill), `"x <sel>"` (the span of the selected centres along x;
`y` likewise), `"x <sel> <sel>"` (the distance along x between two selections, each on one line across x) and `"x pitch <sel>"`
(every step between neighbouring centres). `<sel>` is comma-separated pad numbers, ranges (`1-8`) and `hole` (the unnumbered,
non-plated holes):
```
[land.holes]
land_pin_span = "x 1-8"
land_pitch    = "x pitch 1-8"
land_hole     = "drill 1-12"
land_row1     = "y 1,3,5,7 hole"
```
A datasheet that prints an SMB diode's solder pads only as limits (Littelfuse: pad I and J at least, gap K at most) needs no
`[land]` map: `eda.kicad.smb_map` maps `land_i`, `land_j` and `land_k` itself, a row with only `min` or only `max` passes on its one
side ("at least 2.26"), and the review sheet adds how `eda.libdraw.pads_smb` chose our pads inside them (gap from the lead rows
E and G, rounded to 0.05).

`eda.kicad.hole_check` (what `land_check` runs for such a part) gives `VERIFIED` when every row matches within the land
tolerance and every hole's drill, place along x and place along y is named by some row; `UNCHECKED` names the holes no row
places (`[land.holes] names no row for y: 9, 10, 11, 12`) or a spec it cannot measure; `DIFF` lists each difference
(`land_pitch (x pitch 1-8): datasheet 1.27 +/- 0.01, footprint 1.3`). Where two rows cite the same printed number, the cite
ends `, top` or `, left` to tell them apart. The footprint sheet prints one callout line per row, in that order (`8.89 (top) |
span along x, pads 1-8 (land_pin_span) | 8.89 | OK`), and under our pads the maker's drawing, cropped by `eda.review.drawing_box`
under the title that ends the rows' cite heading ("8 Pins, w/ LED"), each dimension it read outlined in red. The pad drawing
carries the same dimensions, measured on our holes (`eda.kicad.hole_dims`): every spec between the hole centres it names, drills
as `12X Ø0.9`, non-plated holes drawn with a centre cross and `NPTH`; y dimensions on the left, x dimensions above the copper when
their holes stand in the top third of the part, else below, as a connector drawing prints them.

Such a drawing is often a picture: its numbers are not in the PDF's text. `eda.extract.drawing_ocr` reads them off the rendered
page with tesseract (installed by `/setup`):
```
.venv/bin/python -m eda.extract.drawing_ocr docs/datasheets/ARJM11.pdf 12 301.4 195 612 452.5
```
```
8.89 | - | up | 331 397 | READ (6 reads: 8.89 [.350], 8.89[.350])
...
0.9 | Ø | level | 364 260 | READ (6 reads: 0.90[.035], @0.90 [B.035], @O.90 [B.035], B0.90 [B.035])
1.27 | - | level | 499 260 | READ (2 reads: 1.27 [.050], 1.27[.050])
1.7 | Ø | level | 519 302 | READ (6 reads: 1.70[.067], 1.70[9.067], 21.70[.067], @1.70 [.067], @1.70 [9.067], @1.70 [O.067])
```
A dimension counts only when its mm and its bracketed inch value agree (mm / 25.4 within 0.0008 in): a misread digit ("7.27
[.050]", "13.39 [.526]") is dropped, never kept. The box is read at 200, 300 and 400 dpi, with and without a digit whitelist,
level and turned a quarter turn for text written upwards; reads at one place that pass but differ make it `UNSURE`. A sign before
the number, read as a letter, or as a digit whose removal makes the inch check pass ("21.70 [.067]"), makes it a diameter. On the
footprint sheet each read dimension is compared with our holes through the `[land.holes]` row of the same value and kind (a
diameter with a `drill` spec, text written upwards with a `y` spec, level text with an `x` spec): `8.89 (up) | pads 2,4,6,8 to the
pegs along y (land_row2) | 8.89 | OK`. A read dimension no row measures is `not compared`, and a row the drawing does not print is
listed as `not on the drawing`: both need a look. Which holes a dimension line runs between is not read from the picture: the row's
spec says it. Without tesseract the callout column falls back to the rows as stored, read by eye.

## 12. Lifecycle

Parts and blocks have revisions with a state (Draft, InReview, Released, Deprecated, Obsolete) in `lifecycle.toml`.
An item is a part directory name (or `Mfr/Dir`, or a variant value) or a block name.
```
.venv/bin/python -m eda.lc status [<item> ...]
part INA821IDGK | rev 1 | Draft | effective Draft
block HighSideSwitchMonitor | rev 1 | Draft | effective Draft
PASS: 2 items, 0 frozen revisions changed, 0 without lifecycle.toml
```
`effective` is no higher than the lowest state of the parts an item uses. Released, Deprecated and Obsolete revisions
are frozen: a changed hash fails `status` (CI runs it) and the way out is `revise`.
```
.venv/bin/python -m eda.lc where-used INA229AIDGS
block HighSideSwitchMonitor
1 uses of INA229AIDGS

.venv/bin/python -m eda.lc board <Board>      (a board is boards/<Board>/ with board.toml and parts.lock; none ships)
```
Not run here, because they change state:
- `eda.lc revise <item> [--who <login>] [--reason <text>]` opens revision N+1 in Draft.
- `eda.lc change <Block> --text "<what changed and why>"` records a design change of a block. Its version is `<revision>.<change>`: 1.3 is the third change within revision 1; `revise` starts 2.0.
  `status` (and so the gates) fails while the block's requirements, topology, analysis or sheet differ from its last entry. `--amend` keeps the version, for more of the change just recorded or a
  reworded note; never for a change a board may already have. The README's status line and its Changelog section come from these entries (`eda.readme`), `eda.board draw` records each block's
  version in `locked/blocks.lock`, and `eda.board updates` quotes the entries a board does not have.
- `eda.lc dscheck <item> <pdf>` records the datasheet's sha256; a changed datasheet opens a new Draft revision.
- `eda.lc promote <item> <State> [--who <login>] [--reason <text>]` is the engineer's decision (the guard in section 9
  asks first). The move must be a transition (Draft->InReview->Released->Deprecated->Obsolete). To InReview it runs
  `eda.check`, the pin/pad/`[[pin]]` agreement and the land check (a DIFF blocks). To Released a part needs reviewed
  pins and footprint, every row a block analysis uses reviewed, and a recorded `datasheet_rev`; a block needs passing
  tests, part numbers that agree with its design numbers (`eda.roles`), every requirement reviewed and every part it uses Released, the
  `[external]` parts its analysis reads included (`where-used` and `eda.review list --block` count them too). The refusals are listed, one per line.

## 13. Blocks and analysis

A block is `blocks/<Block>/`:
- `topology.toml`: `[role.<name>]` (library `part` and orderable `mpn` at that position), `[[connect]]` groups (role
  pins that share one net, `exact` meaning nothing else), and `[design]` (every non-datasheet number with its basis).
  A resistor or capacitor role also has `design = {value = "<key>", ...}`: see "Part numbers and design numbers" below.
- `requirements.toml`: `[[req]]` rows with `id`, `statement`, `limit` and `unit`, plus the engineer's `reviewed` mark. A row
  without `kind` is a requirement (a need the user fails without); `kind = "check"` holds a part within its own rating or a datasheet's design
  guidance, and `kind = "spec"` is a specification (what the finished design turns out to be). Checks and specifications are analyzed, reported
  and gated like requirements, but never listed, shown or marked by `eda.review`, and not needed for release (docs/BLOCK_ANALYSIS.md, Method 1).
  `limit` is a number in `unit`, a library row `"<Value>:<key>.<min|typ|max>"`, or `"design:<key>"`.
- `analysis.py`: one function `req_<id>` per requirement (id lower case, `-` becomes `_`) returning the margin as a
  `Param` from `eda.wca` (`min` is the worst margin; `>= 0` passes). `test_<Block>.py` checks every margin.
- `<Block>.kicad_sch`: the schematic sheet.
- `README.md`, `ANALYSIS.md` and `figures/` (HighSideSwitchMonitor has them): how to use, program and trust the block, and the
  math behind it, see "Block README" below.

Here: `HighSideSwitchMonitor`, a high-side switch and power monitor on one shunt. Propose
`requirements.toml` first and wait for approval before writing `analysis.py` (CLAUDE.md).
```
.venv/bin/python -m eda.report HighSideSwitchMonitor
  PASS VSENSE-HEADROOM (check): margin 113.9 mV
  PASS INA-TJ (check): margin 78.99 degC
  ...
PASS: HighSideSwitchMonitor 13 of 13 requirements, 40 of 40 checks and 4 of 4 specifications met; <repo>/out/report/HighSideSwitchMonitor.md
```
`out/report/<Block>.md` has a table of limits, worst margins and results, then per requirement the inputs ranked by
how far they move the margin, each with its library row and review state (`reviewed` / `unreviewed`). `eda.review list
--block HighSideSwitchMonitor` lists the rows due for release among the parts that block uses, the rows its analysis
reads first (largest sensitivity first), and one summary line per part for the rest:
```
R | HighSideSwitchMonitor:VSENSE-HEADROOM | unreviewed | - | requirement: Self-heated worst sense voltage at the design current (both directions, sold ...
...
0 | ERA-3AEB:footprint | unreviewed | 1 | ERA-3AEB.kicad_mod
...
2 | GCM188 | 61 rows | - | not used by any analysis: not needed for release; 31 corroborated
...
176 rows due for release: 58 block requirements, 6 pins/footprint, 112 used by an analysis; 316 other rows, not used by any analysis, not needed for release; 149 of them corroborated
```

### Part numbers and design numbers (eda.roles)

The analysis reads a resistance from `[design]`; the board gets the role's `mpn`. Each series role therefore names the
`[design]` keys that repeat what its MPN says: `value`, `tolerance`, and for capacitors `voltage` and `dielectric`.
`design = {}` states that the analysis uses no number of that part. `eda.roles` decodes every MPN and compares:
```
.venv/bin/python -m eda.roles HighSideSwitchMonitor
HighSideSwitchMonitor:
  SHUNT | WSK25125L000FEA | value 0.005, tolerance F | value = rshunt_ohm, tolerance = rshunt_tol
  ...
  C_VS_MON | GCM188R71H104KA57D | value 1e-07, tolerance ±10%, voltage 50, dielectric X7R | the analysis uses no number of it
  R_MISO | ERJ3EKF33R0V | value 33 | value = r_miso_ohm
  ...
PASS: 1 blocks, 0 problems
```
It also fails when a `[[connect]]` group names a role that does not exist, when an MPN is not of the role's `part`, when `analysis.py` does not load a compared part, and when it loads
a part no role uses. A part on the other side of the block's ports whose rows the analysis reads (the MCU of an interface)
goes in `topology.toml` as `[external]`, `<part> = "why"`; `eda.coverage` leaves its limits to the block that holds it. `eda.check` (all blocks), `eda.report`, `eda.netcheck` and `eda.lc promote` of a block run it, so a
swapped part cannot keep the old margins. On a disagreement ask the engineer which of the two is right; never change
one only to make the check pass. A property a role leaves out is not compared: the line shows both sides.

### Schematic figures (eda.figures)

`eda.figures <Block>` plots the sheet with `kicad-cli` and writes `blocks/<Block>/figures/`: `sheet.svg` and one SVG per
circuit. `figures/figures.toml` names the circuits by function and the group boxes each covers; every box belongs to
exactly one. Without the file only the sheet is drawn and the boxes are listed.
```
current-measurement = ["INA229 MONITOR", "SPI"]
```
```
.venv/bin/python -m eda.figures HighSideSwitchMonitor
blocks/HighSideSwitchMonitor/figures/sheet.svg | 1762 KiB
...
PASS: 3 figures
```
Each file carries the sha256 of the sheet it was drawn from. `eda.figures --check` needs no KiCad and fails when a sheet
changed after its figures were drawn, or when a figure is missing (`tests/test_figures.py` runs it in the gates).
```
.venv/bin/python -m eda.figures --check
PASS: 3 figures, 0 problems
```
A group box with no bold title at its top-left corner, or two, is an error.

### Block README (eda.readme)

`blocks/<Block>/README.md` is generated from `README.in.md`, which holds the prose; the `block-readme` skill says what
belongs in it. `ANALYSIS.md`, the math behind the README, is generated from `ANALYSIS.in.md` in the same run; its format is in
[BLOCK_ANALYSIS.md](BLOCK_ANALYSIS.md). Draw the figures first. `eda.readme new <Block>` writes a first template of each: the ports, a
section and figure per circuit, and `TODO` where prose is due (one that exists is kept). The template also draws a block diagram from the
sheet's connections and lists the `Set by` parts. Every README needs `{{status}}`, the `Specification`/`Value`
and `Port`/`Function` tables, a `## Theory of Operation` of at least 120 words with a `mermaid` block diagram, `## Open Risks`, and in each section with a circuit's figure
a `### How It Works` of at least 80 words, a `math` block with numbers from tags, and a `Set by`/`Function`/`Worst case` table (the section with the port table needs neither).
A designator the sheet does not have, or an unmet requirement not named under Open Risks, is an error too.
Without one of them nothing is written and the gates fail, and they fail on a block that has a schematic but no `README.in.md`. `eda.readme <Block>` renders it:
```
.venv/bin/python -m eda.readme HighSideSwitchMonitor
TYPED | line 14: 12 ft
...
PASS: wrote blocks/HighSideSwitchMonitor/README.md, blocks/HighSideSwitchMonitor/ANALYSIS.md; 0 to write, 61 typed numbers to check
```
`TODO` and `PORT` lines (a sheet port the text never names) are work left; `TYPED` lines are numbers typed into the prose,
to be looked at: a constant with a source, or something that should be a tag. The tags:

| Tag | Becomes |
|---|---|
| `{{name}}`, `{{name:.2f}}`, `{{name*1e3:.1f}}` | a number, scaled and formatted |
| `{{figure <circuit> \| <caption>}}` | the figure of a circuit with its numbered caption |
| `{{caption figure <label> \| <caption>}}`, `{{caption table ...}}` | the numbered caption of any other figure or table |
| `{{ref figure <label>}}`, `{{ref table <label>}}` | "Figure 3" |
| `{{status}}` | the state line: lifecycle state, requirements met, links |
| `{{requirements}}` (ANALYSIS.in.md only) | the table of every requirement: limit, margin, method, math section |

Names: `design.<key>`; per requirement `limit.<ID>`, `margin.<ID>`, `most.<ID>` (limit less margin, the worst case under an
upper limit) and `least.<ID>` (limit plus margin); `n_req`, `n_met`; and what `values(A, results)` in the block's
`readme_values.py` returns, computed by calling `analysis.py` (`A`) and the parts' `calc.py`. An unknown tag, one that
cannot be read (`{{2*name}}`), or a value the text does not use, is an error and nothing is written. `eda.readme --check` fails when a README is not what its
template renders to now, so a changed margin shows up in the gates (`tests/test_readme.py`); rerun `eda.readme <Block>`
and reread the prose around it.

### Building a block (eda.block)

`eda.block <Block>` runs the steps of a block in order, does each that a script can do, and stops at the first that needs a person or an agent: requirements, topology,
analysis, coverage, counted (eda.counted, below), schematic, figures, drafts, design review, changelog, pages, page review. Run it again after each step; it exits 0 only with `DONE`. For a block just changed:
```
.venv/bin/python -m eda.block LM65635Buck3V3
ok | requirements
...
design review | give out/peer/LM65635Buck3V3-design.md to a fresh agent, fix what it finds, then eda.peer record
NEXT: LM65635Buck3V3: design review, 8 of 12 steps done
```
An unmet requirement stops it, unless the engineer has it on the `# KNOWN FAILS:` line of `requirements.toml` (ids up to the first full stop or bracket).

### Every fitted part counted (eda.counted)

A fitted part that affects a result is counted in the minimum as in the maximum. `eda.counted` reads the source of each
`blocks/<Block>/analysis.py` (nothing is run) and lists, for every resistor and capacitor role, the requirements that
read it. NOT READ alone is no finding. `PARALLEL NOT COUNTED` (two parts on the same two nets, one left out) and `LOAD
NOT COUNTED` (a crystal's capacitor) are, and give exit code 1. An exception is the engineer's word in the block's
`topology.toml`: `[counted] exclude = {"<role>:<req id>" = "reason"}`, or `"<role>"` for every requirement.

    .venv/bin/python -m eda.counted LM65635Buck3V3

```
LM65635Buck3V3:
  C_OUT1, C_OUT2, C_OUT3, C_OUT4, C_OUT5: COUNTED (VOUT-STEADY, VOUT-STEP-CORE, VOUT-STEP-MAX, PG-STEP, COUT-EFF, PG-VPU)
  C_IN1, C_IN2: COUNTED (CIN-RIPPLE, CIN-RMS, CIN-EFF, VIN-PK)
  C_INHF1, C_INHF2: COUNTED (VIN-PK)
  R_ENT, R_ENB: COUNTED (UVLO-RISE, UVLO-FALL)
  C_BOOT, C_VCC: NOT READ
  R_PG: COUNTED (PG-PULLUP)
  PARALLEL NOT COUNTED C_INHF1 beside C_IN1 in CIN-RIPPLE
  PARALLEL NOT COUNTED C_INHF1 beside C_IN1 in CIN-RMS
  PARALLEL NOT COUNTED C_INHF1 beside C_IN1 in CIN-EFF
  PARALLEL NOT COUNTED C_INHF2 beside C_IN1 in CIN-RIPPLE
  PARALLEL NOT COUNTED C_INHF2 beside C_IN1 in CIN-RMS
  PARALLEL NOT COUNTED C_INHF2 beside C_IN1 in CIN-EFF
FAIL: 1 blocks, 6 findings
```

Without a name it does every block. It does not see a wrong count (`n_cin`), a design value the code reads and then
does not use, or a part that is in no role.

### Independent reviews (eda.peer)

Every block has two, each by a fresh agent that wrote none of it: `design` (requirements, topology, analysis, tests, schematic) and `page` (README, ANALYSIS, figures).
```
.venv/bin/python -m eda.peer brief LM65635Buck3V3 design      # writes out/peer/LM65635Buck3V3-design.md: parts, datasheets, what to check, the report format
.venv/bin/python -m eda.peer record LM65635Buck3V3 out/peer/LM65635Buck3V3-design.json
.venv/bin/python -m eda.peer --check
```
`record` writes `blocks/<Block>/peer.toml` with the sha256 of every file reviewed. It refuses a report on older content, and one with a finding left. A finding only the
engineer can settle goes under Open Risks, and its `risk` field repeats words of that entry. After any later change the record is out of date, `--check` and the gates
(`tests/test_peer.py`) fail, and the next brief names the changed files. It is not an engineer's review mark, and marks do not make it out of date.

### What-if on another board (eda.report --design)

`eda.report <Block> --design <key>=<value> ...` reruns every requirement on a temporary copy of the block with those
`topology.toml [design]` values replaced (TOML values: `48.0`, `[5.0, 85.0]`) and writes nothing. It is how the grill
commands test a block on a second board. An unknown key or a value that is not TOML fails. A `NOTE` line names each part
number the changed values no longer describe; it does not fail the what-if.
```
.venv/bin/python -m eda.report HighSideSwitchMonitor --design vbus_hi_v=48.0
  ...
  FAIL TURNON-SOA: margin -0.3443
  FAIL BUS-IN-PEAK: margin -1.147 V
  ...
FAIL: HighSideSwitchMonitor what-if (vbus_hi_v = 48.0): 51 of 58 requirements met; nothing written
```
At 37.8 V TURNON-SOA has 0.0601 of margin; at 48 V the turn-on breaks the FET's SOA and a cable short takes the bus past a rating.
So the block as designed does not carry to a 48 V board.

### Rating coverage (eda.coverage)

`eda.coverage <folder>` takes a draft folder holding only a `topology.toml` (no requirements or analysis yet): every
row then starts OPEN or `stress`, which is the list a new block's grill works through. A role of a family part is checked as the
variant its `mpn` orders.

Every limiting row of every part a block's topology names (abs_max and rec_op rows that apply to the role's
orderable, and SOA curve families), and what checks it: `limit <ID>` (a requirement's limit), `read` (the analysis
reads it: an input, or a rating it checks; confirm which), `stress` (left to `eda.stress` on a board: `check_pins`,
`check_ambient`, a resistor's power and voltage, a capacitor series' rated voltage), `excluded` (named in
`topology.toml [coverage]` with the reason and owner) or `OPEN` (nothing checks it). An OPEN row prints the row's own
`unchecked` note. The grill commands turn each OPEN line into a question: add a requirement, or an exclusion.
```
.venv/bin/python -m eda.coverage HighSideSwitchMonitor
TPS48000QDGXQ1 (U)
  read | abs_vs_cs_gnd | abs_max | VS, CS+, CS- voltage to GND | reviewed
  ...
  limit OV-PIN-VBUS-HI | abs_input_vs_pos | abs_max | EN/UVLO, OV, INP, CS_SEL voltage (V(VS) > 0 V) | reviewed
  excluded | abs_input_vs_neg | abs_max | EN/UVLO, OV, INP, CS_SEL voltage (V(VS) <= 0 V) | reviewed | accepted by the engineer 2026-12-22: ...
  ...
ISC035N10NM5LF2 (Q1)
  limit AVALANCHE-E | eas | abs_max | Avalanche energy, single pulse | reviewed
  read | soa_tc125_* | curve | Drain current limit (31 curve rows) | 0/31 reviewed
  ...
PASS: HighSideSwitchMonitor 84 limiting rows: 15 a requirement limit, 31 read by the analysis, 20 left to the board stress check, 18 excluded, 0 OPEN
```
An exclusion is the engineer's decision, written only after they agree in chat (a grill round):
```
[coverage]   # topology.toml: "<Value>:<key>" or "<Value>:<family>_*" = "why; owner"
"ISC035N10NM5LF2:soa_tc25_*" = "TC 125 degC curves (soa_tc125_*) are the worst case for this block; owner: this block"
```
Exit 1 on any OPEN line or a `[coverage]` key that names no limiting row. Reads are recorded per block, not per
requirement (analysis helpers may cache), so only a requirement's limit names its ID.

## 14. Netlist check and boards

`eda.netcheck` checks a KiCad netlist against the library and the block topologies: every block component's MPN is in the
library (a part on a board's own sheet that the library lacks, such as a mounting hole, is a NOTE) and its `PartRev` is the part's latest revision; each block instance has exactly one component per role with
the role's MPN and no extras; the block's MPNs agree with its `[design]` numbers (`eda.roles`); each `[[connect]]` holds; repeated instances of a block are identical. Export the
netlist with KiCad first:
```
K=/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli
mkdir -p out/net
$K sch export netlist --format kicadsexpr blocks/HighSideSwitchMonitor/HighSideSwitchMonitor.kicad_sch -o out/net/HighSideSwitchMonitor.net
.venv/bin/python -m eda.netcheck out/net/HighSideSwitchMonitor.net
PASS: out/net/HighSideSwitchMonitor.net: 23 components, 1 block instances, 0 problems
```
(`kicad-cli` may print Fontconfig warnings first; they are harmless.) A board is `boards/<Board>/` (none ships; the netlist
test uses `tests/fixtures/netlist/`): a `board.toml`
naming its `[[block]]`s, the sheet, and `parts.lock` (`<MPN>@<PartRev> <sheet path> <reference>` lines). `--lock` writes
the lock from the netlist, and it must equal the committed one:
```
.venv/bin/python -m eda.netcheck tests/fixtures/netlist/Fixture.net --lock out/net/Fixture.lock
PASS: tests/fixtures/netlist/Fixture.net: 46 components, 2 block instances, 0 problems; wrote out/net/Fixture.lock
diff tests/fixtures/netlist/parts.lock out/net/Fixture.lock      (no output: identical)
```
On FAIL it prints one problem per line and writes nothing. The fixture is a real KiCad export of a board with two
`HighSideSwitchMonitor` instances: after a part or connection of that block changes, rebuild it (with its lock) with
`.venv/bin/python tests/fixtures/netlist/make_fixture.py`, which needs `kicad-cli`.

## 15. Board stress check

`eda.stress` checks every part on a netlist against its cited ratings at the board's operating conditions. The netlist
holds no voltages, so the engineer states them once in a `stress.toml` (Claude proposes it from the blocks' `[design]`
values with each number's basis and waits for approval): the ambient range, the derating policy, and a rail per net.
A rail is a number, `[lo, hi]`, or `{ min, max }` whose sides may name another net plus or minus volts, so nets that
move together stay together (a shunt's far side within 34 mV of its near side, a logic line never above its supply):
```
ambient = [0, 70]
[derating]
resistor_power = 0.5
resistor_voltage = 0.8
capacitor_voltage = 0.8
[rails]
"*/GND" = 0
"*/V3V3" = [3.201, 3.399]
"*/BUS_IN" = [10.8, 37.8]
"*/DRAIN" = { min = "BUS_IN - 0.034", max = "BUS_IN" }
"*/BUS_OUT" = { min = 0, max = "DRAIN" }
"*/GATE" = { min = "BUS_OUT", max = "BUS_OUT + 13.86" }
"*/CS_N" = { min = 0, max = "V3V3" }
```
Patterns are globs on the netlist's net names; the most specific one wins, and two equally specific patterns that
disagree are a problem. A named net is looked up on the same sheet first. The checks, each against one cited row:

- **pins**: every row with `check_pins`: each listed pin's voltage to board ground, or to its `min_ref` / `max_ref`
  pin, within the row's min and max (abs max and operating rows alike, no derating);
- **ambient**: every row with `check_ambient` holds the board's ambient range;
- **resistors**: V^2 / Rmin against `calc.rated_power` at the ambient maximum x `resistor_power`, and the voltage
  against `calc.rated_voltage` (or `calc.max_working_voltage`) x `resistor_voltage`, across `series_pins` for a
  four-terminal shunt;
- **capacitors**: the voltage across against the rated voltage (its catalog row, or the `rated_v` row of a capacitor with its own part folder) x `capacitor_voltage`.

A pin on a net with no rail, or a pin that no row covers, is OPEN: listed, with the part's `unchecked` note when it
has one, and not a failure. The fixture board (two HighSideSwitchMonitor instances, `tests/fixtures/netlist/`):
```
.venv/bin/python -m eda.stress tests/fixtures/netlist/Fixture.net tests/fixtures/netlist/stress.toml --md out/stress/Fixture.md
```
```
OPEN | /SW1/R105 ERA3AEB104V | voltage across 1-2 | no rail for /SW1/ISCP_NET or /SW1/GND |  | margin -
OPEN | /SW1/U102 INA229AIDGSR | pin CS | no row checks this pin |  | margin - |  | note: MISO not checked: push-pull output driven by the part; owner: module. CS: not listed in the DS VIO row (DS omission); no
...
PASS | /SW1/U102 INA229AIDGSR | vbus_abs VBUS | -150 mV to 37.8 V | abs_max min -300 mV, max 85 V | margin 150 mV | reviewed | DS p.3, 6.1 Absolute Maximum Ratings, VBUS
PASS | /SW1/Q101 ISC035N10NM5LF2 | vgs G | 0 V to 13.86 V to S | abs_max min -20 V to S, max 20 V to S | margin 6.14 V | reviewed | DS p.3, Table 2 Maximum ratings, Gate source voltage VGS
PASS | /SW1/R110 WSK25125L000FEA | resistor power | 233.5 mW (34 mV, V^2 / Rmin) | 1 W at 70 degC x 0.5 | margin 266.5 mW | reviewed | DS p.1, Standard Electrical Specifications, POWER RATING P70 degC, W, 1.0
PASS | /SW1/C103 GCM21BR71H474KA55L | capacitor voltage | 37.8 V | 50Vdc x 0.8 | margin 2.2 V | unreviewed | catalog.csv GCM21BR71H474KA55
...
rows the board relies on: 34, reviewed 29, not reviewed 5
not reviewed: ERA-3AEB:category_temp, GCM188[GCM1885C2A682JE02], GCM188[GCM188R71H104KA57], GCM21B[GCM21BR71H474KA55], TPS48000QDGXQ1:ta_grade_1
PASS: tests/fixtures/netlist/Fixture.net: 166 checks, 0 FAIL, 8 OPEN, 158 PASS
```
FAIL lines come first, then OPEN, then PASS. `--md` also writes the table as Markdown. Exit 1 on any FAIL or problem
(a rail naming no net, patterns that disagree, an MPN not in the library). The last lines list the rows the board
relies on that are not reviewed: those are the rows worth reviewing for this board. Tested in `tests/test_stress.py`
(the fixture, a 90 V bus failing the INA229 inputs, a hot ambient and a tighter derating failing, a missing rail
giving OPEN, and a MOSFET whose gate rides on its source).

## 16. Corroboration audit (eda.audit)

Status (2026-12-18): shelved. 30 of the 33 non-STM32 parts have both reads (GCM155, GCM31C and ERA-3AEB have one,
STM32 none): 1405 rows corroborated, 123 MISMATCH, 213 UNSURE. Checking the 10 likeliest MISMATCH rows against the
page found no library error: each was already an open item in the row's note, a derived value, or a reader or
comparison quirk. Blind reads cost about 100k tokens per reader agent; run new ones only when the engineer asks.
The committed `audit.json` evidence and `eda.audit check` stay in use.

Two blind readings of every cited row, compared with the stored row by a script. One reader sees only the page
images, the other only the PDF text layer (`pdftotext -layout`); neither sees `component.toml`. Readers follow
`docs/AUDIT_READER.md` (Claude subagents, one per part and channel). A corroboration is **not a review mark**: the
`reviewed` state stays the engineer's. The engineer's policy (2026-12-18): a row no block analysis reads is accepted
for the library when it is reviewed **or corroborated**; rows an analysis reads, pins and footprints still need the
engineer's review.

Steps for a part:
1. `.venv/bin/python -m eda.audit tasks INA229AIDGS` writes the blind tasks (`out/audit/<Value>/tasks.json`: key,
   page, the cite's table and row words, symbol, name; never the stored numbers, unit or conditions), the cited pages
   as PNG (`img/`) and as text (`txt/`). Curve rows are not tasks (no text layer to corroborate a reading by eye).
   ```
   INA229AIDGS | 80 tasks on 6 pages | 0 not audited | 0 without a page | out/audit/INA229AIDGS/tasks.json
   ```
2. One image reader and one text reader write `out/audit/<Value>/reads-image.json` and `reads-text.json` and
   check the format with `eda.audit record <Value> <channel> <file> --dry-run`.
3. `.venv/bin/python -m eda.audit record INA229AIDGS image out/audit/INA229AIDGS/reads-image.json` (and `text`)
   files the reads into `parts/<Mfr>/<Value>/audit.json` (committed evidence, one read per line). Each read keeps the
   task's ident (a hash of key, PDF, page, cite words, symbol, name) and the datasheet sha256: a row whose cite,
   symbol or name changes, or a changed datasheet, makes its reads STALE. It also stores the numbers printed on
   each line of each cited page (from the task's `pdftotext` page), so `check` needs no PDF; `eda.audit pages [<Value> ...]`
   stores them for reads recorded before.
4. `.venv/bin/python -m eda.audit check [<Value> ...] [--rows]` compares:
   ```
   INA229AIDGS | 80 rows | CORROBORATED 74 | MISMATCH 1 | UNSURE 5 | STALE 0 | NO READ 0 | NOT AUDITED 0
     INA229AIDGS:shunt_tempco_lsb | UNSURE | image: printed: unknown unit 'ppm/degC/LSB'; text: printed: unknown unit 'ppm/degC/LSB'
     INA229AIDGS:shunt_tempco_fs | MISMATCH | image: printed one number, stored ['max', 'min']; ...
   total | CORROBORATED 74 | MISMATCH 1 | UNSURE 5 | STALE 0 | NO READ 0 | NOT AUDITED 0
   ```
   CORROBORATED: in both channels exactly one printed line equals the row (same numbers in the same MIN/TYP/MAX
   columns in SI; stored conventions sym, typ_pm, tol_pct, `*_ref` and the numeric-order storage of negative bounds
   honoured; a bound relative to GND is absolute; pin spellings `-VS`/`V-` and `VOUT`/`OUT` are one pin; a rating
   stored as min = -max against one pin may be printed as its magnitude, `DC 50`; a compound cell such as
   `± 0.5 % + 0.0005 Ω`, `100 || 7` (GΩ || pF) or `-0.3 to V3V3 + 0.3, < 4.6` is compared term by term; an
   unlabeled value column may hold any one stored field), every number in the stored conditions is
   printed with that line or its table (or, when the one line that equals the row leaves some out, as a reader
   does with a test-method column, those numbers are printed within 6 lines of its value in the cited page's text
   and every number it did copy is in the stored conditions), and `table_xcheck` does not
   DISAGREE. MISMATCH: a channel read the row and it differs (a stored condition
   number the reader left out is UNSURE when none it copied changed, or when the number is printed elsewhere on the
   cited page; printed nowhere on the page, it is MISMATCH). UNSURE: anything else. Every MISMATCH and UNSURE is
   adjudicated against the page image, like a table_xcheck DISAGREE. Exit 2 on any MISMATCH.
5. `.venv/bin/python -m eda.audit plant [<Value> ...]` measures the comparison: it plants transcription errors in a
   copy of every corroborated row (a digit, x1000 / /1000 prefix, decimal shift, sign, swapped or moved column,
   dropped bound, the neighbour row's numbers, a condition number) and counts how many still pass:
   ```
   digit | 127 planted | 127 caught | 0 missed | 100.0 %
   ...
   total | 953 planted | 951 caught | 2 missed | 99.8 %
     missed: INA229AIDGS:lsb_vshunt_adcr0_25c condition number
   ```
6. `.venv/bin/python -m eda.audit sample --n 60 --seed 1` picks corroborated unused rows across parts and kinds for
   the engineer's spot check (show them with `eda.review sheet`). 0 errors in n rows bounds the corroborated error
   rate below 3/n at 95 % confidence; the closing line says so.

`eda.review list` counts corroborated rows among the rows no analysis reads (`...; 70 corroborated` per part, and
in the closing line) and shows a corroborated unreviewed row as `unreviewed (corroborated)`. It never needs the PDFs:
it compares the committed reads with the rows (`eda.audit check` adds the table_xcheck veto when the PDF is here).
Tested in `tests/test_audit.py`.

## 17. Intake: rows, pins, land, models and graphs by script

After `eda.newpart part`, one command fills what scripts can settle and lists the rest as questions:
```
.venv/bin/python -m eda.intake fill INA229AIDGS
```
Output of a fresh import of that part (into a copy of the repository, `category`, `package` and `description` filled
first), about 4 s:
```
rows | 68 new | 85 printed rows read, 17 need judgement
pins | 10 read | from the datasheet's pin table
pins | 0 filled | 0 need judgement
land | 5 rows | map written
land finish | 1 rows | land_mask_clear
symbol | OK | drew it
footprint | OK | drew it
size | 7 rows | height, lead_span, body_l, body_w, foot_l, lead_t, stand_off
step | UNCHECKED | step = "none"
14 x 6.6 Timing Requirements (SPI) | at what temperature do the limits of this table hold?
    983a65 p.7 | SPI bit frequency, fSPI | - / - / 10 MHz
    ...
1 x 3D model | drawing it as gullwing (eda/step_shapes.py) still needs the rows lead_w; lead_w: the page image reads '?' where the text says '0.17' (lead_w)
1 x component.toml | which pins does each of these rows limit?
```
Fill `category` before the first run: it decides whether the part has sister parts (below). `fill --dry-run` writes
nothing. A row, pin field or land map that exists is never touched, so it can be run again after every answer.

Rows it writes carry `origin = "script"` and no mark: they are `unreviewed`. The text layer and the rendered page
(read by shape, `eda.extract.ink`) agree on their numbers. `eda.extract.table_xcheck` answers `UNSURE | not
independent` for them, because it reads the same text layer. They need the same review as any other row.

A row also carries, as printed, the test setup listed above its table and the text of the notes its cells point to. A
printed row that the library holds in another form (another name, a limit stored against a pin, a variant's row) is not
written again; rows of another package, and running text, are left out.

The questions are the only part that needs you. Answer each kind once:

| Question | What to do |
|---|---|
| `at what temperature do the limits of this table hold?` | Read the page. `eda.intake rule <Value> scope "<table title>" 25C\|full\|partial\|na`; one statement for the whole datasheet: `rule <Value> scope "*" full --this-part` |
| `what kind of table is this?` | `eda.intake rule <Value> kind "<table title>" abs_max\|rec_op\|electrical\|thermal\|mechanical\|skip` |
| `unknown unit '..'` | `eda.intake rule <Value> unit "<printed>" <unit>` |
| `the page image reads .. where the text says ..`, `several lines`, `between two columns`, `same labels` | Read the crop and write that row by hand (no `origin`); it leaves the list at the next fill |
| `no pin table the script can read`, `a number column per package`, `read .. pins of ..` | Write the `[[pin]]` rows (number, name, type, function, cite) from the page image, then run `fill` again: it draws the rest |
| `the I/O column says .. is this pin ..?`, `active low: .. a bar over the name?`, `the package has no pin 16` | Read the page; correct the `[[pin]]` row it wrote (`~{CS}` for a bar), then run `fill` again and it redraws the symbol |
| `footprint ... cannot be drawn yet` | Write the `[land]` rows it names from the land pattern drawing; for a new kind of package add its layout to `eda/libdraw.py` |
| `which pins does each of these rows limit?` and the other `component.toml` ones | Fill `check_pins`, `check_ambient`, `[ratings]` or the `[part]` fields |
| a row that needs no entry (text of a figure, a duplicate) | `eda.intake drop <Value> <id> ... --why "<reason>"` |

A rule is saved in `rules/<Manufacturer>.toml` with the part it was read on and answers the same question on every
later part of that maker (titles are matched without their number). `--this-part` keeps it to this part: use it when
the answer depends on this datasheet. `eda.intake questions <Value> --all` prints the open list again.
`tests/test_intake.py` checks every saved rule.

The readers can be run alone; none of these write anything:

- `.venv/bin/python -m eda.extract.rows <pdf> [--pages a-b] [--package text] [--out json]`: every parameter table row with
  its cells, unit, conditions and state, `READY` or `ASK` with the reasons.
- `.venv/bin/python -m eda.extract.ink <pdf> <page> <x0> <y0> <x1> <y1>`: what the picture of one box reads as.
- `.venv/bin/python -m eda.extract.pins <Value>`: function and cite per pin, from the row that holds its number and name. For a part
  without `[[pin]]` rows `eda.intake fill` takes the pins themselves from the table, all or none: every number once, and seen in the page image too.
- `.venv/bin/python -m eda.extract.land <Value>`: land rows from the datasheet's land pattern drawing: Texas Instruments
  drawings by their printed counts (`8X (0.45)`) and, with an exposed pad, by measuring the drawing; others (ST, Microchip) by measuring the drawn pads. The library
  footprint is not looked at, so `eda.kicad.land_check` stays an independent check.
- `.venv/bin/python -m eda.extract.landfinish <Value>`: what a footprint needs beyond its copper, from a Texas Instruments land drawing
  and the stencil page after it: `land_pad_radius` and `land_ep_radius` (`(R0.05) TYP`, taken only where the pads are drawn with that radius at
  the drawing's scale), `land_mask_clear` (the non solder mask defined detail, `0.07 MAX` stored as `max`; inches take the `[mm]` under them) and the
  exposed pad's paste apertures `land_paste_ep_n`, `_w`, `_l`, `_x`, `_y`, `_radius` (the rectangles drawn in the paste colour inside the pad;
  the printed coverage must agree). `eda.intake fill` writes them as `land finish` rows, for a part with a land map too; they are read by their keys, with no `[land]` entry.
  `eda.libdraw` draws them (a `solder_mask_margin` on every pad, so the footprint and not the board sets the mask opening; the apertures as printed);
  without them it keeps its own choices (TI's 0.05 mm lead radius, 2 x 2 apertures over 60 % of the pad, no mask margin). `eda.kicad.land_check` checks each
  row against the footprint (`eda.kicad.finish`), and the footprint review sheet compares the stencil page's callouts too. Output for DP83826ERHB (rows cut short):
  ```
  [param.land_mask_clear]
  max        = 0.07
  cite       = "DS PDF p.112, Example Board Layout RHB0032M, Solder Mask Details, 0.07 MAX"
  [param.land_paste_ep_w]
  typ        = 0.94
  cite       = "DS PDF p.113, Example Stencil Design RHB0032M, Solder Paste Example, 4X (0.94)"
  9 rows
  ```
  What the drawing does not settle (exposed pad corners drawn with another radius, apertures not drawn in a colour of their own) prints as `QUESTION:`.
- `.venv/bin/python -m eda.extract.landdraw <pdf> <page>`: the pad rows drawn on one page and the printed number each size
  fits. `eda.intake` takes them only for two or four rows whose pad count is the part's pin count,
  or one less with a rectangle in the middle: then that is the exposed pad. Power packages with a drain tab, ball grids, chip parts and drawings stored as pictures stay questions: read those yourself.
- `.venv/bin/python -m eda.extract.sibling <Value>`: rows of a new size of a series from its sister parts (same maker
  and `category`, `series` set). A row is taken only when the new sheet prints the same block word for word or the
  cell under the same heading (in ruled tables too, merged cells included), and the sisters agree. Where the sisters'
  test conditions hold different numbers, or name other types, the row is a question. `eda.intake fill` uses it in place of the row reader for such parts.

**Graphs.** `.venv/bin/python -m eda.extract.curves <pdf> <page>` lists the graphs of a page that are drawn as lines, with their
axes and curves; add a graph number and x values to read every curve there:
```
.venv/bin/python -m eda.extract.curves docs/datasheets/infineon/infineon-isc035n10nm5lf2-datasheet-en.pdf 7 3 --x 12,20,40
```
Which curve is which is your judgement: compare the order of the curves with their labels on the page image, then
write the rows with `curve = true`. `NOT READ` gives the reason; a graph stored as a picture is not listed.

**A package drawing the datasheet does not print** (`eda.pkgdoc`, for any maker). After a `fill` that asks for the land pattern or the outline:
```
.venv/bin/python -m eda.pkgdoc find TPS61093QDSK
```
Output for that part's datasheet with its drawing pages taken out, 8 s:
```
datasheet | scripts cannot read the land pattern and the package outline | docs/datasheets/nodraw.pdf
maker's package list | OK | TPS61093QDSKRQ1 is in drawing DSK0010A, package document MPDS326A
package | OK | now "WSON-10 (DSK0010A)"
other places | 0 | 0 learned for Texas Instruments, 0 from the datasheet's links to the maker's site
mpds326a.pdf | NO | no readable drawing of this package | https://www.ti.com/lit/pdf/MPDS326A
ina223.pdf | FILED | gives the land pattern and package outline | https://www.ti.com/lit/ds/symlink/ina223.pdf
```
The document is a second sheet of the part (`[sources]`, with its sha256; `eda.fetch` gets it on any machine). Run `eda.intake fill` again: it reads the rows from
it, with cites such as `DS PDF p.30 (ina223.pdf), Example Board Layout DSK0010A, ...`, and draws the footprint and the 3D model. `--dry-run` files nothing.

| Last lines | What to do |
|---|---|
| `FILED` | run `eda.intake fill` again |
| `READ BY EYE \| <file> PDF p.<n>` | the drawing is printed, but as a picture or in a form no script reads: write its rows from the page image |
| `MISSING \| <maker>'s own drawing of package ...` | look at the datasheet's drawing pages; follow the `named` lines (what the datasheet says about the drawing) and search the maker's own site; then `file` and `learn`. Only when that fails ask the engineer for the PDF the line names |

The maker's own list is asked first where a script can ask one:

| Maker | Asked by | Gives |
|---|---|---|
| Texas Instruments | `mpn` | drawing code, package document, other TI parts in the same drawing |
| Infineon | `mpn` | exact package (`PG-TDSON-8-58`), footprint and outline drawings |
| Samtec | `mpn` | print and footprint of the part number |
| Vishay | document number in `datasheet_url` | package drawings and pad guidelines (none for the resistors) |
| Panasonic | an orderable number | land pattern document |

A family or a series is asked by its first orderable number (`variants.toml`, `parts/series_used.toml`). `list` asks about every part, or the ones you name, and changes nothing:
```
.venv/bin/python -m eda.pkgdoc list BSC040N10NS5 LM5163 LM5164
```
```
BSC040N10NS5 | SAME | BSC040N10NS5 is in package PG-TDSON-8-7, 2 drawings there | https://www.infineon.com/assets/... | https://www.infineon.com/assets/...
LM5163 | DIFFERS | the part names DDA0008B, which stays; LM5163DDAR is in drawing DDA0008E, package document MPDS092F
LM5164 | SAME | LM5164DDAR is in drawing DDA0008B, package document MPDS092F
```
`ADDS`: the list is more exact than the part's `package`; put the code there when the datasheet's drawing is that one. `DIFFERS`: the maker's list names another drawing than
the part. The part's own datasheet wins (the engineer's decision, 2026-12-26): change nothing. TI's list puts LM5163, LM5163-Q1 and LM5164-Q1 in DDA0008E, which no TI document
found prints; each part follows the drawing in its own datasheet.
`NOTHING`, `NO LIST`: nothing to compare. `NO ANSWER`: the site refused or is busy; try later, never around it.

- `.venv/bin/python -m eda.pkgdoc file <Value> <pdf or URL> [--url <URL>]` files a document you found (URL, on the maker's own site) or the engineer gave (PDF). A site with other
  people's symbols and footprints is refused.
- `.venv/bin/python -m eda.pkgdoc learn <Value> "<URL>"` keeps an address in `rules/<Manufacturer>.toml` for every later part of the maker, after checking that it gives this part's
  drawing. `{mpn}`, `{value}`, `{series}` and `{package}` stand for the part's own words, `{package_lc}` for lower case. Without them it is one document for many parts:
  Panasonic's land pattern guide for chip resistors is the first one kept.

**Symbols and footprints.** `eda.intake fill` draws them when they are not there, and redraws one that `eda.libdraw` drew when its rows changed. A
file with another origin is only compared (`DIFF` is a question). By hand:
```
.venv/bin/python -m eda.libdraw symbol GCM188
.venv/bin/python -m eda.libdraw footprint GCM319 --dry-run
.venv/bin/python -m eda.libdraw model GCM188
.venv/bin/python -m eda.libdraw compare INA229AIDGS /path/to/other.kicad_mod
```
```
GCM319 | footprint | would be drawn | 2 differences
    pad 1: 1.1 x 1.7 at -1.525, 0 | was 1.1 x 1.7 at -1.5, 0
```
- `symbol` draws from the `[[pin]]` rows. The pins of a new part are placed by kind (two terminals, MOSFET, box with supplies and inputs left, outputs right);
  a part that has a symbol keeps the place and the unit of every pin, so sheets that use it stay connected. The body follows the category: capacitor, resistor,
  MOSFET, TVS diode, LED, crystal, inductor, push button, D-sub, RJ45 jack with magnetics; every other part is a box. A connector with no room for pin names shows a contact at each pin.
- `footprint` draws from the `[land]` rows: chip parts, two or four rows of leads, an exposed pad (with its mask opening), four-terminal shunts,
  a TDSON-8 with drain tab, a TDSON-8 with fused leads (Infineon's "Boardpads & Apertures": drain and source solder mask defined, each on one copper rectangle the size of its openings' outline, openings with no mask margin, and the printed stencil; the origin at the drawing's crosshair; the review sheet turns it to stand as the maker draws it and dimensions copper and stencil apart), two-row pin headers, tactile switches, SMB diodes from their solder pad limits. Connectors whose holes follow no row (`eda/connector_pads.py`: RJ45, USB-C,
  banana socket, Powerpole pair) come from their own rows. A missing row is refused, never copied from the old file.
- `model` replaces a maker's 3D model by one drawn from the size rows (below), reading the rows it lacks from the package outline.
- `compare` lists pins or pads that differ from another file. The datasheet page decides, not the other file.

What no datasheet prints (text, silkscreen, courtyard) is a drawing choice in `eda/libdraw.py`. The courtyard stands 0.25 mm off every pad and the body, 0.5 mm for a
connector; a test measures it on every footprint of the library. A new kind of package gets its own function there, with a test in
`tests/test_libdraw.py`; look at it once rendered. A redrawn footprint makes a reviewed one `stale`.

**Symbols inside a sheet.** A KiCad sheet holds its own copy of each symbol, so a new drawing does not reach it by itself. After `eda.kicad build`:
```
.venv/bin/python -m eda.sheet_symbols <Block or sheet.kicad_sch>...
.venv/bin/python -m eda.sheet_symbols --write <Block or sheet.kicad_sch>...
```
The first names each symbol drawn differently from the library, the second replaces the drawings. Fields, wires and placed parts stay as they are. A symbol whose
pins have another place, unit or number is refused. A pin that only takes a new name or type keeps its wires: it is drawn, and the line says so
(`drawn (pin 1 renamed EN -> STBY)`, `drawn (pin 28 type bidirectional -> output)`). A board's `locked/` sheets follow their blocks (`eda.board draw`); its top sheet is the engineer's: ask first.
Look at the sheet once rendered: a field may now stand in a drawing. A block's symbols that differ from the library fail `tests/test_sheet_symbols.py`.

**3D models.** `.venv/bin/python -m eda.step [<Value> ...]` reads each STEP file (units, assembly positions, body box after the
footprint's own turn and offset) and compares it with the part's body rows and pads:
```
GCM188 | OK | 1.60 x 0.81 x 0.89 mm | ...
ERJ-2RKF | OK | 1.05 x 0.50 x 0.35 mm | -
```
`OK`, `DIFF` with what is wrong (too tall, on its edge, not on the board), or `UNCHECKED` (no model, or a file it cannot read). A size without a row is listed as `no row`. Exit 1
on any DIFF. A part with stakes or pins through the board names the row of their length below it, `[model] below_board = "<param key>"`:
the lowest point must lie within that row's min and max below the board, and the height is counted from the board surface.
`.venv/bin/python -m eda.step fit <Value>` scales a block model drawn at a generic height (chip resistors) to
the datasheet's nominal height; the footprint file does not change.

**A model for every new part, by script.** `eda.intake fill` does this without a reader (`size` and `step` lines):
1. It chooses the shape: from a part of the same maker in the same package, else from `category` and `package` (`KINDS` in `eda/step_shapes.py`).
2. It reads the sizes that shape needs: chip parts through their sister parts, ICs from the package outline (`eda.extract.outline`: Texas Instruments
   outline drawings, and tables with the JEDEC letters A, D, E, b, L). Text and page image must agree on each number, a quantity with two candidates is
   left out, and an outline that does not fit the footprint is refused. The rows carry `origin = "script"` and are unreviewed.
3. When all are there it writes `[model]`, draws `<Value>.step`, sets `step` and checks it: `step | OK | drew INA821IDGK.step (gullwing)`.
4. Else it asks one question that names the missing rows and the page. Write those rows from the page image and run `fill` again: it draws the model.
A maker's STEP file is never replaced; its size rows are still written, so that `eda.step` can compare them. Connectors and other one-off parts have no
general shape: add one to `eda/step_shapes.py`.

`.venv/bin/python -m eda.extract.outline <Value>` prints what the outline gives, without writing:
```
lead_span | 4.75 / - / 5.05 mm | DS PDF p.40, Package Outline DGK0008A, 5.05 / 4.75 TYP
...
gullwing | 8 rows | all there
```

The optional `[model]` table of a part steers the check. It names rows, never numbers:

| Key | Meaning |
|---|---|
| `length`, `width`, `height` | the row (or a list of rows) that holds this size, when its key does not say so; needed for a row with only a `typ` |
| `below_board` | the row with the length of stakes or pins below the board |
| `flexible` | the first words of the names of solids left out of the size, for example the EMI fingers of a jack |
| `draw` | the shape `eda.step draw` uses |
| any other | the row a shape reads in place of its own key, for example `ep_w = "ep_size"` |

`.venv/bin/python -m eda.step draw <Value>` draws the model itself, for a part whose maker gives no usable model or one that may not be shared in
this repository. The shapes are in `eda/step_shapes.py`, each with the rows it reads: `chip_capacitor`, `chip_resistor`, `kelvin_strip` (four-terminal
current-sense resistor), `j_bend` (SMA, SMB, SMC diodes), `molded_inductor`, `ceramic_can` (oscillator, crystal), `chip_led`, `gullwing` (SOIC, SSOP, MSOP, SOT-23, QFP), `qfn`, `tdson8`, `tdson8_fused` (three source leads in one strap), `smt_header_keyed`, `rj45_jack`, `vhdci_vertical`, `vhdci_right_angle`, `powerpole_right_angle`, `dsub_right_angle`,
`usb_c_receptacle`, `banana_socket`, `tactile_switch` and
`stacked_frame` (two chip capacitors in a metal frame, `eda/step_draw.py`). Sizes are nominal: the typ, else the middle of min and max, else the one
limit printed (`stacked_frame`: the highest height). Terminals stand where the footprint has its pads, so the footprint file does not
change, except that an offset or turn that an earlier maker's model needed is taken out of its model line. What the datasheet does not dimension is a drawing choice in those files, never a row. It never replaces a file it did not draw: move a
maker's file away first. A drawn model is not a clearance reference for features the datasheet does not dimension.
Changing a footprint's model line makes a reviewed footprint `stale`: ask the engineer first.

## 18. All gates at once

`.venv/bin/python -m eda.gates` runs every test file, `eda.check`, `eda.lc status`, `eda.step` (3D models) and `eda.kicad build`, up to four at a time, one
line each, and prints the output of any that fails. It runs the same tests as `pytest`; use it before every commit.
Its closing line is `PASS: <n> gates, 0 failed, <n> s`.

## 19. Capacitance under DC bias (eda.simsurfing)

The GCM datasheets print only an example DC bias curve. `parts/Murata/<Series>/simsurfing.csv` holds points of Murata's own
SimSurfing curves for every X7R and X7S row of the catalog, read by script from the page's CSV export. They are **typical curves,
not limits**: never use one as a min or max, and apply tolerance and temperature on top, once each. C0G rows have none
(Murata states no DC bias loss).
```
.venv/bin/python -m eda.simsurfing show GCM188R71A225KE02 1.2
GCM188R71A225KE02 | 2.2μF ±10% 10Vdc X7R
1.2 V DC, 0.01 Vrms, 25 degC | TYPICAL 1.489 uF | -32.3% against nominal
1.2 V DC, 0.5 Vrms, 25 degC | TYPICAL 2.36 uF | +7.3% against nominal
source | Murata SimSurfing, exported 2026-12-25, In Production; tolerance and temperature not included
```
In Python (existing analyses do not read it; one opts in by calling it):
```python
s = part.load("GCM188").select("2.2μF", "10Vdc", "X7R", "±10%")
s.capacitance_at(1.2)          # Param(typ=...) with typ only, at the lowest AC level held (0.01 Vrms for most, see its cite)
s.temperature_ratio(-40)       # Param(typ=0.7558...): capacitance at -40 degC over that at 25 degC, 0 V DC, lowest AC level
s.temperature_rise(0.5, 1e6)   # Param(typ=...): self-heating in degC at 0.5 Arms and 1 MHz, a frequency the part has a curve at
s.capacitance_at(1.2, ac=0.5)  # the curve at the page's preset AC level (0.5 or 1 Vrms, by part)
```
`temperature_ratio` is a factor, not farads, because both curves already hold the low-ripple loss: multiply
`capacitance_at` at its lowest AC level by it, once. The 0 V DC curve every
part has makes that product an approximation on a biased part; `temperature_ratio(degC, volts)` reads a curve taken at that voltage,
which exists only for the parts of a block, at its working voltages (`fetch --curves temp --dc <V>,...`), and raises for any other. At 0.01 Vrms some parts move far more than the +/-15 % of X7R, which is rated at the datasheet's test level.
`show` takes a temperature as a third argument.

A voltage or temperature outside the curve, a part SimSurfing does not list and a C0G part raise `ValueError`: nothing is extrapolated or
taken from a similar part.

- `.venv/bin/python -m eda.simsurfing check [<Series> ...]` is offline and part of `eda.check`: every X7R or X7S catalog row has a DC bias curve
  over its whole rated voltage or a `not_listed` or `no_data` row, numbers are finite and plausible, no row is for a part outside the
  catalog. A new X7R or X7S catalog row therefore needs a fetch.
- `.venv/bin/python -m eda.simsurfing fetch [<Series or value> ...] [--curves dc,temp,rise] [--dc <V>,...]` drives https://ds.murata.com/simsurfing/ in
  one browser, one part at a time (`eda/simsurfing_browser.js`; needs Node and Playwright), 5 to 15 s a curve and part. The engineer allowed up to three runs at once,
  each with its own part names. Raw exports
  go to the git-ignored `docs/simsurfing/`, and files that already pass are skipped. A file counts only when the part and
  the conditions in its header match the request. When it prints `STOPPED`, the site refused or slowed down: tell the
  engineer, do not work around it. Run it only when the engineer asks.
- `.venv/bin/python -m eda.simsurfing reduce [<Series> ...] [--keep]` writes `simsurfing.csv` from those files: DC bias at 0, 5, 10, 20 ... 100 % of
  rated voltage, plus points wherever linear interpolation would miss the export by more than 1 % of nominal. The same
  input gives the same bytes. It writes nothing for a series with a part missing; with `--keep` a part without an export on this machine keeps the rows it has, which is how parts are added to a series. The file is part of the part's content
  hash (`eda.lc`), so a new export of a frozen part needs a revision.

Columns: `value, characteristic, temperature_c, ac_vrms, x, y, production_status, source_date`. `characteristic` is `dc_bias` (x in V, y in F),
`temp` (x in degC, y in F, at 0 V DC), `temp_dc<V>V` (the same at that DC voltage), `temp_rise_<frequency>` (x in Arms, y in degC), `not_listed`, or `no_data` (Murata lists the part but exports zeros only).

## 20. Draw a board from blocks (eda.board)

A board is a folder with a `board.toml`, normally its own repository. `/grill-board` settles what goes in it. The library must be built first (section 11).

```
.venv/bin/python -m eda.board pins <folder>     # processor pins for the repeated signals: a line for board.toml
.venv/bin/python -m eda.board draw <folder>     # the KiCad project
.venv/bin/python -m eda.board check <folder>    # block sheets unchanged? top sheet fits? documents current?
.venv/bin/python -m eda.board docs <folder>     # schematic PDF, figures and README.md (needs kicad-cli)
.venv/bin/python -m eda.board repo <folder>     # its own repository: files, git, and the GitHub side
.venv/bin/python -m eda.board updates <folder>  # what changed in AgentEDA for this board since its sheets were drawn
```

| File | Whose |
|---|---|
| `<name>.kicad_sch`, `.kicad_pro` | The engineer's. Drawn once, never written again. |
| `locked/*.kicad_sch` | The script's, read-only: block copies numbered for this board, and one sheet per `repeat`. |
| `locked/blocks.lock` | The AgentEDA commit, each block's version and the sha256 of each locked sheet. |
| `<name>.pdf`, `<name>.pdf.sha256` | Every sheet as a PDF, and the fingerprint of the sheets it was plotted from. `.github/workflows/schematic-pdf.yml` plots it again on GitHub after a push of a changed sheet. |
| `README.in.md`, `readme_values.py` | The board's application note, written by hand; `docs` renders `README.md` and `figures/`. |
| `edited/` | An edited block sheet, saved before it is restored (git-ignored). |

`board.toml`: `name` (the KiCad project's name; write it, because a repository can be cloned under any folder name), `title`, `date`, `rev`, `company`, `author`, `repo` (title block); `ground_at`; `fed_by_connector` (nets that get a power flag, so KiCad's
rule check knows they are fed). `at` is in 2.54 mm grid units on a USLedger sheet.

| `[[block]]` key | Meaning |
|---|---|
| `name`, `as` | The block, and its sheet name (the prefix of each copy's name when repeated). |
| `ref`, `ref_step` | Added to the block's reference numbers; the step per copy (default 100). |
| `repeat = [0, 3]`, `sheet`, `each` | Copies, the sheet that holds them, and the ports that become one net per copy (`EN0`..`EN3`, bus `EN[0..3]`). |
| `at`, `width`, `left`, `right` | Placement and pin order (`""` leaves a gap). Ports not listed fill the shorter side. |
| `nets = {PORT = "NET"}` | A port joins the net of its own name unless it is renamed here. |
| `notes` | Lines under the sheet; `{key}` and `{key*1e6}` print a `[design]` value. |
| `pins`, `interrupt` | For `pins`: the signals per copy that need a processor pin, and those that need their own interrupt line. |

`[[part]]`: `ref`, `part` (a library part) or `plain` (`"hole"`, `"resistor"`: KiCad's own symbols, no library part), `value`, `at`, `nets` by pin number, `notes`,
`note_dy`. A pin alone on its net gets a no-connect mark, and `draw` lists it.

`docs` renders `README.in.md`, in the form of a block README (the `board-readme` skill), with the tags of `eda.readme`. A block's numbers carry its sheet name: `{{CH.design.i_design_a}}`,
`{{MCU.most.TJ-MAX}}`. `values(blocks, find)` in the board's `readme_values.py` computes the board's own. `{{connector J1}}` and `{{processor MCU}}` are pin tables from the netlist, so they
follow the engineer's edits. `{{agenteda}}` links to the block pages at the locked commit. `[figures]` in `board.toml` names what each figure shows of the top sheet: `power = ["J1", "J2", "Supply"]`. The first run takes under a minute, because it runs every
block's analysis; the results are kept in `out/board/` until a file they depend on changes. LOOK lines are numbers typed into the prose: check each one's source.
Without a `README.in.md`, `docs` writes a draft with a TODO wherever prose is due. A TODO left, a part the board does not have, or a length in mm or cm (board dimensions are in mils) stops it.

The page gets an independent review, as a block's does: `check` notes when it is missing or out of date.
```
.venv/bin/python -m eda.peer brief <folder> board             # out/peer/<name>-board.md, for a fresh agent
.venv/bin/python -m eda.peer record <folder> <report.json>    # <folder>/peer.toml, only without an open finding
```

`updates` compares the last commit here with the one in `locked/blocks.lock`, for the board's blocks and the parts in `parts.lock`: ports, sheets, requirements, `[design]` values, README
sections, datasheet rows, footprints, lifecycle. Review marks and notes do not count. It writes `out/board/<name>-updates.md` when there is something and changes nothing on the board.
`.github/workflows/agenteda-updates.yml` in the board's repository runs it every Monday against `main` and keeps one issue open until the board has taken the changes over (`draw`, then `docs` and
the review). It can be started by hand on GitHub, against another AgentEDA branch too. The locked commit has to stay in AgentEDA's history: merge with a merge commit, not a squash.

`repo` makes the board's own repository ready to use AgentEDA, and can be run at any time. It writes the two workflows, `.gitignore` and `CLAUDE.md` (the rules for a Claude session opened in the
board's repository; the engineer's own rules go below the marked part and are kept), and starts git. Then it checks GitHub: everything pushed, issues on, both workflows active, their last run good, the
locked AgentEDA commit on `main`. It starts the weekly check once if it never ran. It never creates a repository, commits or pushes. `draw` writes the same files, and `check` notes one that is
older than AgentEDA's. A board kept in `boards/` here has none of this.

`check` ignores reference numbers. An edited block sheet is a PROBLEM: it is saved in `edited/` and restored. A block that is newer in AgentEDA than
on the board is a NOTE; `draw` takes it over. If the sheet was edited and the block has changed since, it is not restored: use the board's git history.
When `repeat` changes, `draw` redraws the repeat sheet and lists the pins to change on the top sheet.

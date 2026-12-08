# AgentEDA CLI and API reference (for Claude)

For Claude's reference only. Humans never type these: they use slash commands and plain words in Claude Code (see
README.md and docs/EXAMPLES.md). Run every command as `.venv/bin/python -m ...` from the repository root. Output was
captured from this repository; part names, row keys and numbers are real library data. `tests/test_examples.py`
reruns the ones marked (tested), so they cannot silently go stale.

Contents: 1 Setup and status, 2 Import a part, 3 Series part numbers, 4 Review, 5 Use a part, 6 Worst-case analysis,
7 Part equations, 8 Families and capacitor series, 9 Stamp guard, 10 When something fails.

## 1. Setup and status

The `/setup` command's steps. It creates `.venv` (Python 3.12 or newer), `docs/vendor/`, `docs/datasheets/`, checks `pdftotext` and `pdftoppm` (if missing, ask the engineer in chat, then `brew install poppler`
through the permission prompt), runs the gates.

The `/status` command runs pytest, `eda.check` and `eda.review list`. The check prints one closing line:

```
PASS: 34 parts, 0 errors, 19 without datasheet_url (open items)
```
`FAIL` lines name the part and the problem (`parts/<Mfr>/<Value>: pin 1: missing 'cite'`). One part only:
`.venv/bin/python -m eda.check INA821IDGK`.

## 2. Import a part

Example: a Texas Instruments INA821 in the VSSOP-8 package.

The `/import-part TexasInstruments INA821IDGK https://www.ti.com/lit/ds/symlink/ina821.pdf` steps, in order:

**a. Get the files.** The engineer saves the vendor symbol, footprint and STEP in `~/Downloads` (or tells Claude
where they are); copy them to `docs/vendor/INA821IDGK/`. The datasheet PDF is usually dragged into the prompt, which
gives a file path (any location, spaces and parentheses allowed): pass it as `--datasheet-pdf` and `newpart` copies it
into `docs/datasheets/`. With only a URL, download the PDF first. A PDF with no usable path (an inline attachment)
cannot be used by the scripts: ask for the path or the URL. Rules for the vendor folder: one
`.kicad_sym`; one `.kicad_mod` (among several, the one whose name ends `-N`); zero or one `.step`.

**b. Create the template, indexing the datasheet and checking the pins against it.**
```
.venv/bin/python -m eda.newpart part TexasInstruments INA821IDGK --datasheet-url https://www.ti.com/lit/ds/symlink/ina821.pdf --datasheet-pdf docs/datasheets/ina821.pdf
```
Output below is from the 3-pin test symbol and the test datasheet in `tests/fixtures` (`Acme GOOD1`), since the real
datasheets are not on this machine:
```
component.toml | OK | template written; eda.check rejects it until filled
datasheet | OK | indexed docs/datasheets/good.pdf: summary: OK=3 UNSURE=13 FAIL=0 complete=false not_found=[esd,thermal,...]
footprint | OK | docs/vendor/GOOD1/GOOD1.kicad_mod -> GOOD1.kicad_mod
pins | OK | 3 OK, 0 UNSURE, 0 FAIL from the symbol; fill function and cite from the DS pin table
step | UNSURE | no STEP: step = "none", open item
symbol | OK | docs/vendor/GOOD1/GOOD1.kicad_sym -> GOOD1.kicad_sym
PASS: newpart Acme/GOOD1, 0 FAIL
```
`--datasheet-url` and `--datasheet-pdf` are each optional but at least one is required; without a URL `datasheet_url`
stays empty (an open item in `eda.check`). A PDF dropped from outside the repo, such as
`~/Downloads/INA 821 (rev D).pdf`, is copied to `docs/datasheets/INA_821__rev_D_.pdf` (characters outside
`A-Za-z0-9_.+-` become `_`), and the output line reads `datasheet | OK | copied and indexed docs/datasheets/...`. An
existing file of that name with different content is a FAIL.

With `--datasheet-pdf` the script indexes the PDF into `out/ds/<Value>/`, checks every pin name and number against the
datasheet's Pin Functions table (a pin that matches is `OK`, the rest `UNSURE` for Claude to check by eye) and writes
`datasheet_file = "docs/datasheets/good.pdf"` into the template. Without the option the pins are all `UNSURE`
(`pins | UNSURE | 0 OK, 8 UNSURE ...`) and `datasheet_file` is a placeholder. A missing or non-PDF file stops it, and
a PDF with no text layer is `UNSURE` (pins unchecked). `UNSURE` is a to-do for Claude, not an error. Failures write
nothing:
```
datasheet | FAIL | docs/datasheets/nope.pdf: file missing
vendor | FAIL | missing: docs/vendor/GOOD2/ (put the vendor .kicad_sym, .kicad_mod and .step there first)
FAIL: newpart Acme/GOOD2, 2 FAIL
```
The new `component.toml` has every value empty except the pin names, numbers and types copied from the symbol:
```toml
# status: OK parsed cleanly, unique, and matched on a DS pin-table line
[[pin]]
number   = "1"
name     = "OUT"
type     = "output"
```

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

**f. Gates.** `.venv/bin/python -m eda.check INA821IDGK` and `.venv/bin/python -m pytest`; Claude then reports the
verdict line and at most five findings. The part is `unreviewed` until the engineer reviews it (section 4).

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
In Python: `eda.series.decode("ERJ3EKF1002V")` returns an object with `.pn`, `.series` (`ERJ-3EKF`), `.value`
(`10000.0` ohm), `.code` and `.folder`.

## 4. Review

The `/review INA821IDGK` steps: list the part's rows, show the evidence, wait for the engineer's verdict in chat.

**First, are the datasheets here?** `.venv/bin/python -m eda.review pdfs INA821IDGK` (no argument: every part) prints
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
already exists with different content`). The same file again passes. With no dropped PDF, try the URL `pdfs` printed:
download to a temporary path, then `attach`. If that fails too, ask the engineer to drag the PDF in; a PDF with no
usable path cannot be used.

`.venv/bin/python -m eda.review list` prints `<rank> | <Value>:<key> | <state> | <score> | <cite>`; rank 0 is pins and
footprints, 1 rows an analysis uses, 2 the rest. `--all` also lists reviewed rows:
```
0 | BSC040N10NS5:footprint | unreviewed | - | BSC040N10NS5.kicad_mod
0 | BSC040N10NS5:pins | unreviewed | - | [[pin]] table
...
4159 rows: 68 pins/footprint, 0 used by an analysis, 4091 other
```
`--block` and `--board` fail here with a clear message: blocks and boards live in the separate Blocks library.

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

**Stamping.** Only for rows the engineer named as OK in chat, and only the rows they named. Run one plain command;
the engineer's approval at the permission prompt is the stamp (the guard in section 9 forces that prompt). Pass
`--who` with the engineer's login (ask once per session), never a guess:
```
.venv/bin/python -m eda.review mark INA821IDGK:pins INA821IDGK:footprint INA821IDGK:vs_abs --who <login>
```
It writes `reviewed = "your-login <today> <hash12>"` into each table and prints `MARKED <Ref> = "..."` per row, then
`PASS: <n> marks written`. Every Ref is checked first, so one typo marks nothing. `--who` can be replaced by the
environment variable `AGENTEDA_WHO`.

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
Catalog rows are always `unreviewed`: no mark covers them.

## 9. Stamp guard

`.claude/hooks/guard_review.py` makes any command or edit that writes a review mark ask first: `eda.review mark` in any
spelling (venv path, `cd ... &&`, an environment prefix), a `sed` or `tee` that writes `reviewed = ` into a `component.toml`
or `variants.toml`, and an Edit or Write that adds a `reviewed` key to one. `eda.review list`, `show` and `pdfs` never
ask. It is wired in `.claude/settings.json` as a `PreToolUse` hook on Bash, Edit, Write and MultiEdit, together with
the permission rule `Bash(*eda.review mark*)`; `tests/test_guard.py` tests the hook. The approval prompt it forces is
the engineer's stamp: if it does not appear, stop and tell the engineer, and do not run the command another way.

## 10. When something fails

| Output | Meaning and fix |
|---|---|
| `vendor FAIL: missing: docs/vendor/<Value>/` | Put the vendor files there first (section 2a). |
| `directory FAIL: ... already exists` | The part exists. Edit it, or pick another `<Value>`. |
| `symbol FAIL: ambiguous: a.kicad_sym, b.kicad_sym` | Keep one file of each kind in the vendor folder. |
| `pin 1: missing 'function'` from `eda.check` | The template is not filled yet; fill from the pin table. |
| `datasheet: ... not on this machine (file missing)` | File the PDF with `eda.review attach <Value> <pdf>` (a dragged-in file or a download; `eda.review pdfs <Value>` prints the path and URL); review has no evidence without it. |
| `datasheet FAIL: <pdf>: file missing` from `newpart` | The `--datasheet-pdf` path is wrong, the download failed, or the file is not a PDF. |
| `datasheet FAIL: docs/datasheets/<name> already exists with different content` | A different PDF of that name is already there. Ask the engineer which is right; rename or remove one. |
| `no series in parts/ makes this part number` | Wrong or incomplete number (capacitors need the package letter), or the series is not in the library. |
| a `stale` row | The row changed after review. Review it again; never edit a reviewed row to pass a test. |
| `FAIL: give --who <login>` | Add `--who <login>` or set `AGENTEDA_WHO`. |
| `FAIL: no blocks/X in this library` | Blocks live in the separate Blocks library. |

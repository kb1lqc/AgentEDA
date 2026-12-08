# Using AgentEDA from Claude Code: examples

You never run scripts yourself: you type slash commands or plain sentences in Claude Code, and Claude runs the
scripts. These are illustrative conversations (not recordings); wording varies, but the structure is what Claude is
instructed to do: the script's own verdict line first, then at most five findings, and numbers only from script
output or cited datasheet pages. Numbers in the samples are real output from this library, except `<n>` and `<key>`,
which stand for what Claude reports on a real run. For Claude's script reference see [CLI.md](CLI.md).

Contents: 1 Start, 2 Where things stand, 3 Add a part, 4 Review and stamp, 5 Use a part, 6 Worst-case numbers,
7 Series passives, 8 When something goes wrong.

## 1. Start

In a terminal: `cd AgentEDA`, then `claude`. Start it in this directory; that is where Claude finds its rules and the
commands. The first time:

```
> /setup

Python 3.14 found (3.12 or newer needed): ok.
.venv created, pytest installed. docs/vendor and docs/datasheets created.
pdftotext and pdftoppm: found.
PASS: 34 parts, 0 errors, 19 without datasheet_url (open items). pytest: 80 passed.
Next: /status, /import-part, /review.
```
If `pdftotext` or `pdftoppm` are missing, Claude says so and asks before installing poppler with `brew`; you approve
at the permission prompt.

## 2. Where things stand

```
> /status

PASS: 34 parts, 0 errors, 19 without datasheet_url (open items). pytest: 80 passed.
- 3948 rows unreviewed: 59 pins/footprint rows, 0 used by an analysis, 3889 other.
- 34 of 34 datasheets are missing on this machine, so review shows no page evidence until they are downloaded.
Next: /review <Value> for a part you plan to use.
```
You can also just ask: "which parts have no datasheet URL?", "what is left to review on the INA241?"

## 3. Add a part

You download the vendor symbol, footprint and STEP in your browser (the vendor sites need your login). Then drag the
datasheet PDF into the prompt (in most terminals that pastes its file path; a URL works too, and is optional if you
drop the PDF):

```
> /import-part TexasInstruments INA821IDGK  [PDF dragged here: '/Users/you/Downloads/INA821 datasheet.pdf']

Found INA821IDGK.zip in ~/Downloads; unzipping to docs/vendor/INA821IDGK/. Copying the datasheet into docs/datasheets/.
PASS: eda.check INA821IDGK. The part is unreviewed.
- Pins filled from the Pin Functions table; the script confirmed <n> of <n> against the datasheet.
- <n> parameter rows filled; the cross-check agreed on <n>. <n> disagreed, I checked each against the page image:
  <key>: <result>.
- No STEP model: step = "none" (open item).
- The table prints a pin type that disagrees with the symbol on pins 2 and 3; I kept the symbol's and noted why.
Next: /review INA821IDGK
```
(`<n>` stands for the counts Claude reports on a real import.) If your client attaches the PDF without giving Claude
a file path, Claude says so and asks for the path or a URL, because the scripts read the file from disk. You can say it in words
instead: "import the INA821IDGK, datasheet at <url>, files are in Downloads". If the files are not where Claude
looks, it asks you for the location. If a number is not in the datasheet, the row stays empty and is listed as an
open item; Claude does not estimate.

## 4. Review and stamp

A review mark says you checked a row against the datasheet. Pin and footprint rows come first because layout depends
on them.

```
> /review INA821IDGK

INA821IDGK: datasheet present. The pin table and the footprint first (2 rows), then parameter rows.
pin 1 -IN, input: DS p.4, 6 Pin Functions: the page shows "-IN  1  I  Negative (inverting) input". Agrees.
pin 4 +IN: the table prints type O; the function text and the pin diagram say input; I kept input. Please look.
footprint: 8 pads, pitch and pad size match the datasheet land pattern on DS PDF p.41 (crop attached).
...
Which of these are OK?

> the pin table and the footprint are OK, including pin 4 as an input

Stamping 2 rows as reviewed by <your login>: INA821IDGK:pins, INA821IDGK:footprint.
[permission prompt: run the stamp command?]   <- your approval here is the stamp
MARKED INA821IDGK:pins ...   PASS: 2 marks written
```
Rules that always hold:
- Claude stamps only rows you named as OK in chat, and the permission prompt is your final approval. If you say
  nothing, nothing is stamped.
- A row is `reviewed` only while it is unchanged. If it is edited later it becomes `stale` and Claude says so; review
  it again.
- If a datasheet PDF is missing, Claude tries the recorded URL, and if that fails asks you to drag the PDF into the
  prompt (see below). Without the PDF it says it has no page evidence and does not ask you to review that part from
  memory.

Dropping in a missing datasheet:

```
> /review ERJ-3EKF

ERJ-3EKF: the datasheet PDF is not on this machine, and the recorded URL did not download. Drag the datasheet PDF
into the prompt and I will file it and show the page evidence.

> [PDF dragged here: '/Users/you/Downloads/AOA0000C304 resistors.pdf']

PASS: ERJ-3EKF datasheet at docs/datasheets/AOA0000C304.pdf. Showing the pin table and the footprint first...
```
Where the file came from and what it was called does not matter; Claude files it under the name the part expects. If a
different PDF is already filed under that name, Claude stops and asks which one is right.

Ask in words: "what is stale?", "what is left to review that my block depends on?", "show me the evidence for
ERJ-3EKF:p70". For that last one Claude replies with the row, its state and the cited page:

```
ERJ-3EKF:p70 is reviewed (kb1lqc 2026-11-22). Rated power at 70 degC, max 100 mW.
Cite: DS PDF p.3, Ratings <+/-1 %>, Power rating (70 degC) (W), ERJ3EK row.
The datasheet PDF is not on this machine, so I cannot show the page.
```

## 5. Use a part

```
> what are the limits on the ERJ-3EKF I would put on a divider, and are they reviewed?

Tolerance: -1 % to +1 % (reviewed). Rated power at 70 degC: max 100 mW (reviewed). Pins: reviewed.
```
Claude reads these from the library rows, so each answer traces to a cited datasheet page and a review state. Things
you can ask for: a part's pins, a rating with its conditions and page, the orderable number for a value, whether
anything a design uses is unreviewed.

## 6. Worst-case numbers

```
> worst-case output of a divider: 5 V +/-2 % supply, two 10 kohm +/-1 % resistors

Output: min 2.425 V, typ 2.5 V, max 2.575 V (every min/max corner of every input).
Largest contributor: the supply (0.0999 V of output span), then each resistor (0.0250 V each).
```
Claude writes and runs the analysis; the numbers come from the run, not from its arithmetic. Parts with datasheet
equations (the resistor series, for example) supply them with the cited rows: "rated voltage of a 10 kohm ERJ-3EKF"
returns 31.6 V from the datasheet formula and its limiting voltage of 75 V. Requirements and block analyses belong
to the separate Blocks library; Claude proposes the requirements and waits for your approval before analysing.

## 7. Series passives

```
> add ERJ3EKF1002V and GCM1885C1H101JA16D to the used list

ERJ3EKF1002V: Panasonic/ERJ-3EKF, 10000 ohm. OK.
GCM1885C1H101JA16D: Murata/GCM188, 100pF ±5% 50Vdc C0G. OK.
PASS: 2 part numbers, 0 FAIL. Added to parts/series_used.toml.
```
Capacitor numbers include the package letter on the end (`...16D`). If one number fails to decode, none is added, and
Claude tells you which and why.

## 8. When something goes wrong

Claude reports failures in plain words with what it tried. Common ones:

| Claude says | What it means and what to do |
|---|---|
| "I need the vendor files for <Value>" | Download the symbol, footprint and STEP, then tell Claude where they are. |
| "The part already exists" | Edit it, or pick another name. |
| "More than one symbol or footprint in the vendor folder" | Tell Claude which to use. |
| "No page evidence: datasheet missing" | Claude could not download the PDF. Drag the datasheet PDF into the prompt, or give a working URL. |
| "I got the PDF but no file path" | Your client attached the PDF without a path, and the scripts read files from disk. Give Claude the path (for example `~/Downloads/<file>.pdf`) or a URL. |
| "A different PDF is already filed under that name" | Tell Claude which one is right; it will not overwrite one datasheet with another. |
| "<row> is stale" | The row changed after you reviewed it; review it again. |
| "The cross-check disagrees on <row>" | Claude compares the page image and fixes the row or reports the page to you. |
| "That part number does not decode" | Wrong number, no package letter on a capacitor, or the series is not in the library. |
| "Blocks are not in this library" | Block analysis lives in the separate Blocks library. |

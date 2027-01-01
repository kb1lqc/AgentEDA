# Using AgentEDA from Claude Code: examples

You never run scripts yourself: you type slash commands or plain sentences in Claude Code, and Claude runs the
scripts. These are illustrative conversations (not recordings); wording varies, but the structure is what Claude is
instructed to do: the script's own verdict line first, then at most five findings, and numbers only from script
output or cited datasheet pages. Numbers in the samples are real output from this library, except `<n>` and `<key>`,
which stand for what Claude reports on a real run. For Claude's script reference see [CLI.md](CLI.md).

Contents: 1 Start, 2 Where things stand, 3 Add a part, 4 Review and stamp, 5 Use a part, 6 Worst-case numbers,
7 Series passives, 8 Build the KiCad library and use it, 9 Lifecycle and release, 10 Block analysis, 11 Check a schematic or
board, 12 When something goes wrong.

## 1. Start

In a terminal: `cd AgentEDA`, then `claude`. Start it in this directory; that is where Claude finds its rules and the
commands. The first time:

```
> /setup

Python 3.14 found (3.12 or newer needed): ok.
.venv created, pytest installed. docs/vendor and docs/datasheets created.
pdftotext and pdftoppm: found.
PASS: 38 gates, 0 failed, 15 s (every test and check).
Next: /status, /import-part, /review.
```
If `pdftotext` or `pdftoppm` are missing, Claude says so and asks before installing poppler with `brew`; you approve
at the permission prompt.

## 2. Where things stand

```
> /status

PASS: 38 gates, 0 failed, 15 s (every test and check).
- 137 rows due for release: 34 block requirements, 53 pins/footprint, 50 used by an analysis. 4180 other rows are not
  used by any analysis and not needed for release (2379 of them are the STM32H723ZET6's).
- Lifecycle: PASS, 36 items, 0 frozen revisions changed; every part and block is still Draft.
- 34 of 34 datasheets are missing on this machine, so review shows no page evidence until they are downloaded.
Next: /review <Value> for a part you plan to use.
```
You can also just ask: "which parts have no datasheet URL?", "what is left to review on the INA241?"

## 3. Add a part

Drag the datasheet PDF into the prompt (in most terminals that pastes its file path; a URL works too, and is optional if you
drop the PDF). That is all: the symbol, the footprint and the 3D model are drawn from the datasheet, so there is nothing to download from a
library site.

```
> /import-part TexasInstruments INA821IDGK  [PDF dragged here: '/Users/you/Downloads/INA821 datasheet.pdf']

Copied the datasheet into docs/datasheets/.
PASS: eda.check INA821IDGK. The part is unreviewed.
- <n> parameter rows, <n> pins and the land pattern were written by script; the datasheet's text and the
  picture of the page agree on every number. They are unreviewed like any new row.
- The scripts drew the symbol, the footprint and the 3D model from those rows, 4.90 x 3.00 x 1.10 mm (outline DS PDF p.40).
- The script asked <n> questions; I answered <n> from the page and kept <n> as a rule for Texas Instruments parts.
- One is yours: <question>.
- The table prints a pin type that disagrees with the pin's description on pin 4; I took the description's and noted why.
Next: /review INA821IDGK
```
In a cloud session, give the datasheet URL or upload the PDF. If a datasheet prints no land pattern or package outline, scripts look for
the manufacturer's own drawing of that package and Claude tells you which document was used:

```
- The datasheet has no package drawing. TI's package list puts this part in drawing DSK0010A; the INA223 datasheet prints it.
  Filed as a second sheet, and the footprint and 3D model are drawn from it (DS PDF p.30 (ina223.pdf)).
```
When the drawing is nowhere on the manufacturer's site, or the site refuses the download, Claude asks you for that one document:

```
- I need one file: <manufacturer>'s package drawing of <package>, with the land pattern. The datasheet refers to it on p.<n>,
  and the site refuses automated downloads. Open <link on the manufacturer's site> in your browser and drop the PDF here; the symbol is drawn, the footprint and 3D model wait for it.
``` For a kind of package the scripts have never drawn, Claude teaches them that kind first and shows you a picture.

(`<n>` stands for the counts Claude reports on a real import.) If your client attaches the PDF without giving Claude
a file path, Claude says so and asks for the path or a URL, because the scripts read the file from disk. You can say it in words
instead: "import the INA821IDGK, datasheet at <url>, files are in Downloads". If the files are not where Claude
looks, it asks you for the location. If a number is not in the datasheet, the row stays empty and is listed as an
open item; Claude does not estimate.

You can also ask for a value from a graph, or about the 3D models:

```
> what does the safe operating area of the ISC035 allow at 40 V for 1 ms?
> are any of the 3D models wrong?
```
Claude reads the graph from its drawn lines and says which curve it took. Here the script reads 19.2 A on the 1 ms curve
of Diagram 3 (DS p.7, case at 25 degC); the library's own row says 19.1 A. For the models it lists each one whose height or
position does not match the datasheet:
```
PASS: 67 OK, 0 DIFF, 0 UNCHECKED
```
An `UNCHECKED` part would have no STEP file to measure. Claude can draw a missing model from the datasheet dimensions: ask for it.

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

Stamping 2 rows as reviewed by <your login>, as shown: INA821IDGK:pins@<hash>, INA821IDGK:footprint@<hash>.
[permission prompt: run the stamp command?]   <- your approval here is the stamp
MARKED INA821IDGK:pins ...   PASS: 2 marks written
```
In a cloud session the evidence comes as a picture in the conversation, a batch of up to six rows at a time:

```
> /review TPS48000QDGXQ1

Downloaded the datasheet (tps4800-q1.pdf, fingerprint matches). 5 rows an analysis reads, in one picture:
[picture: each row's label (stored min / typ / max, conditions, cite) over the datasheet table line, outlined in red]
1 TPS48000QDGXQ1:v_bst_src_on  8.24 / 10.3 / 12.46 V at V(EN/UVLO) = 2 V   page agrees
2 TPS48000QDGXQ1:v_g_good      5.32 / 7 / 8.48 V                           page agrees (xcheck AGREE)
3 TPS48000QDGXQ1:v_scp_r10k5   31.1 / 40 / 48.9 mV at R(ISCP) = 10.5 kohm  page agrees; the 28 k and 500 ohm lines are other rows
...
Which of these are OK?

> 1 to 3 are OK

Stamping 3 rows as reviewed by <your login>: TPS48000QDGXQ1:v_bst_src_on, TPS48000QDGXQ1:v_g_good,
TPS48000QDGXQ1:v_scp_r10k5.
[permission prompt]
```
The picture is the datasheet itself, so your OK rests on the page, not on Claude's reading of it. Pins come as the
stored pin list over the datasheet's pin table, a footprint as a drawing of its pads dimensioned like a land drawing
(pad size, pitch, span, gap, overall; measured from the footprint file) with a table of each dimension beside its
datasheet row, over the datasheet land pattern. A block's requirements have no page to compare, so they come as a short table in the
conversation, never as a picture, with what each margin is made of: every contributor, its value and its datasheet page or design value. In a terminal, which cannot draw pictures, Claude gives you the picture's path to open.

Rules that always hold:
- Claude stamps only rows you named as OK in chat, and the permission prompt is your final approval. If you say
  nothing, nothing is stamped.
- A row is `reviewed` only while it is unchanged. If it is edited later it becomes `stale` and Claude says so; review
  it again.
- If a datasheet PDF is missing, Claude downloads it from the recorded URL and checks its fingerprint; only when the
  vendor refuses (or no URL is recorded) does it ask you to drag or upload the PDF (see below). If the vendor's file
  changed since the part was imported, Claude tells you and reviews nothing on it. Without the PDF it says it has no page evidence and does not ask you to review that part from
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

### Big parts: a whole table at once

You don't have to review rows no analysis uses: they are not needed to release the part. If you want them reviewed
anyway (say, the STM32's peripheral currents before you budget power), review a datasheet table at a time:

```
> /review STM32H723ZET6 tables

STM32H723ZET6: 106 tables, 2379 rows; table marks would cover 2353 rows. Largest first:
- Table 29. Peripheral current consumption in Run mode: 568 rows, a table mark covers 568 (the cross-check matched
  564 of them cell by cell; 4 are UNSURE, I read those on the page).
- Table 84. Minimum sampling time vs RAIN (12-bit ADC): 156 rows, covers <n>.
- Table 81. Minimum sampling time vs RAIN (16-bit ADC): 126 rows, covers <n>.
...
Start with Table 29?

> yes

Table 29 (DS p.104-109), 568 rows, hash b88627aeafec. The cross-check agreed on 564 rows. I compared every row with
the six page crops: all 568 match the page (value, unit, VOS column, bus). No row is skipped. Here is p.104: [crop]
Is Table 29 OK?

> table 29 is ok

Stamping table "Table 29. Peripheral current consumption in Run mode" of STM32H723ZET6: 568 rows, hash b88627aeafec,
by <your login>.
[permission prompt: run the stamp command?]   <- your approval here is the stamp
PASS: 568 marks written for table "Table 29. Peripheral current consumption in Run mode"; 0 rows left for row-by-row
review, 0 already reviewed
Next: Table 84 (156 rows)?
```
If Claude's reading of the page differs from a stored row, it reports the row and page and does not offer the table
until the row is fixed. Rows the cross-check disagrees with, rows an analysis uses and rows whose page cannot be found
are left out of a table stamp and listed for row-by-row review. If a row of the table changes between the evidence and
your OK, nothing is stamped and Claude shows the table again. ("<n>" stands for counts Claude reports on a real run.)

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
returns 31.6 V from the datasheet formula and its limiting voltage of 75 V. For a whole circuit block with named
requirements see section 10; Claude proposes new requirements and waits for your approval before analysing.

## 7. Series passives

```
> add ERJ3EKF1002V and GCM1885C1H101JA16D to the used list

ERJ3EKF1002V: Panasonic/ERJ-3EKF, 10000 ohm. OK.
GCM1885C1H101JA16D: Murata/GCM188, 100pF ±5% 50Vdc C0G. OK.
PASS: 2 part numbers, 0 FAIL. Added to parts/series_used.toml.
```
Capacitor numbers include the package letter on the end (`...16D`). If one number fails to decode, none is added, and
Claude tells you which and why.

## 8. Build the KiCad library and use it

```
> /build-library

PASS: out/kicad/ 1088 symbols, 34 footprints, 26 3d models.
KiCad loaded all of it: 1088 symbols (1090 SVGs, one per unit) and 34 footprints (34 SVGs).
964 of the symbols are resistors and 98 are capacitors, one per part number. If a value you need is missing, tell me the
part number, for example "add ERJ6ENF1002V" (an 0805).
Install it into your KiCad? That adds the eight AgentEDA_<Group> symbol libraries and the AgentEDA footprint library and sets the AGENTEDA_KICAD path
variable, after backing up your KiCad config files. Close KiCad first.

> yes

[permission prompt: run the install?]
sym-lib-table | OK | AgentEDA_ICs, AgentEDA_MOSFETs, AgentEDA_Resistors, AgentEDA_Capacitors, AgentEDA_Inductors, AgentEDA_Connectors, AgentEDA_Diodes, AgentEDA_Misc added
fp-lib-table | OK | AgentEDA added
kicad_common.json | OK | AGENTEDA_KICAD = <repo>/out/kicad
PASS: AgentEDA installed in <KiCad config dir>; restart KiCad to load it.
```
In KiCad the `AgentEDA_<Group>` libraries then show up in the symbol chooser and `AgentEDA` in the footprint library list, every symbol
already points at its footprint (`AgentEDA:<Value>`), and each symbol carries the MPN, manufacturer, datasheet link, the
part revision and its lifecycle state as fields. Rebuild after parts change (`/build-library` again; the same parts give
the same output). If a part's symbol, footprint and pin table disagree, nothing is built and Claude tells you which
part and which pin numbers differ. To take the library out again, ask: "remove AgentEDA from KiCad".

## 9. Lifecycle and release

```
> /lifecycle where is INA229AIDGS used?

INA229AIDGS is used by 1 place: the block HighSideSwitchMonitor.

> /lifecycle status

PASS: 37 items, 0 frozen revisions changed, 0 without lifecycle.toml. Every part and block is Draft, revision 1.
```
Moving to the next state is your decision:
```
> release the INA821IDGK

Moving INA821IDGK from Draft to InReview ... the checks block it:
- footprint land check DIFF: <quantity> (<row>): datasheet <min> to <max>, footprint <value>
Fix the footprint or the land row first? I will not promote while it differs.

> fixed it; move INA821IDGK to InReview

Promoting INA821IDGK Draft -> InReview as <your login>.
[permission prompt: run the promotion?]   <- your approval here is the release decision
```
(`<...>` in the blocked example stands for the quantity, row and values the check prints.)
To Released a part needs reviewed pins and footprint, every row a block analysis uses reviewed, and a recorded
datasheet revision; a block needs its tests passing, every requirement reviewed and all its parts Released. A
Released item is frozen: if its content changes, `/lifecycle status` fails until Claude opens a new revision
("revise"), and the new revision starts in Draft.

## 10. Block analysis

```
> /block-report HighSideSwitchMonitor

FAIL: HighSideSwitchMonitor 10 of 11 requirements, 42 of 42 checks and 5 of 6 specifications met.
- CUR-ERR-BOL misses its 0.5 % limit by 0.0005 % at -6 A; PWR-ERR-BOL follows it. Your decision: wider limits, or state them for forward current only.
- TURNON-VMAX has 0.5 V of margin: a start into full load is proven to 39.5 V, and you ask for 39 V.
- ALERT-START has 0.3013 A of margin: a full load plus the inrush current comes close to the slow trip.
- All 11 requirements are unreviewed; the report is at out/report/HighSideSwitchMonitor.md.
- <n> input rows the analysis reads are not reviewed; the biggest movers are listed in the report.
Next: decide the accuracy limits; then /challenge, /review for those rows, and /lifecycle when the block is ready.
```
A new block starts in chat: you describe the circuit, Claude proposes the requirements (id, statement, limit, unit) and
waits for your approval, then writes the analysis and its tests, runs them, and shows the margins. A requirement
changes only when you change it; the engineer's review mark on a requirement goes stale the same way a row's does.

### Grilling a block

Before requirements are written, `/grill-block` interviews you in rounds; each question carries Claude's
recommendation, and "yes" accepts it. Facts (library rows, other blocks) Claude looks up itself, never asking you.
```
> /grill-block SoftStartSwitch 12-48 V load switch with inrush limiting

❓ Q1 - Boundary: ports are VIN, VOUT, EN and GND; the load capacitance is outside the block but sets the inrush.
Reverse polarity and connector ESD are out of scope (owned by the board's input block)?
➡ Yes: they serve a different function; keep this block to switching and inrush.

❓ Q2 - Reuse: load capacitance as a [design] range (10-470 uF) rather than one board's 220 uF?
➡ Yes: the block is then proven for any board in that range.

❓ Q3 - The FET runs in its linear region for the whole ramp. Add a requirement on SOA at the ramp time,
derated from the TC 25 degC curve, at 48 V into 470 uF and into a short?
➡ Yes: without it the soft start is the most likely way to lose the FET.

❓ Q4 - Sourcing: the linear-mode FET is single source with no pin-compatible alternate in the library, and the
SOA requirement reads its own curves. Import one alternate now and prove the block with both?
➡ Yes: a second source found after release means re-running every SOA and Tj requirement anyway.
```
It ends with the boundary, the out-of-scope list, the `[design]` table and the proposed requirements; files are
written only when you approve. `/grill-block-review <Block>` does the same for a block that exists: Claude runs the
report and reads the topology first, then asks about FAILs, near-zero margins, open items, inputs without a range,
hazards with no requirement, and values that tie the block to one board. Neither marks anything reviewed.

After your approval Claude builds the rest without being asked: analysis, schematic, figures, the README as an application note, and two reviews by agents that did
not write the block, one of the design and one of the page. It reports the block as done only when their findings are fixed or listed for you:
```
DONE: SoftStartSwitch, 14 of 14 steps; the engineer's review marks and 3 breaking points (/challenge) come next
```

### Where a block breaks

Before you see any assumed value, Claude asks whether the real one can pass the edge. "Holds" needs your reason; "measure" makes it a test on the first board.
```
> /challenge LM65635Buck3V3

11 assumptions: 4 fail nothing whatever they are, 5 need your judgement. If all were off together in their bad direction, the block passes up to 1.15 times.

❓ Q1 - Loop speed: can the control loop really be slower than 0.0596 of the switching frequency? Then a 1.5 A load step leaves +/-5 % (VOUT-STEP-MAX).
➡ Measure: the datasheet guarantees no loop speed. A load step on the first board shows it.

> measure, the datasheet doesn't say

[permission prompt: eda.breakpoints judge LM65635Buck3V3 fc_frac below measure ...]
Recorded. It is on the first-board list: at least 0.0596, or VOUT-STEP-MAX fails.
```
A later change that moves the edge past what you judged reopens the question, with your old reason beside it. A change that does not leaves your answer alone.

### What a need costs

Ask in plain words what you could have, or what you could leave out. The map is a page in which you drag the design until something gives way.
```
> /trade LM65635Buck3V3 do I need all five output capacitors?

Four meet every requirement. The fifth holds only a check against TI's table of typical parts, and buys room: the largest load step may be 2.5 A with five and 2.0 A with four; you ask for 1.5 A.
With three, 3.3 V dips too far when the processor's load steps.
It rests on an assumption: the control loop may be as slow as 0.060 of the switching frequency with five, 0.075 with four. TI guarantees nothing.
```
Taking the part out is your decision; then Claude changes the block and has it reviewed again.

### A board from blocks

```
> /grill-board Switch-Card-4Channel four switched channels with Ethernet

❓ Q1 - Contents: STM32H723Core, four HighSideSwitchMonitor, DP83826EthernetPort, LM65635Buck3V3?
➡ Yes. The switch channels are one block drawn four times, CH0 to CH3.
❓ Q2 - Supply: feed the 3.3 V supply from the switched bus, or from its own input?
➡ Its own input, so the processor stays on when the bus is off.
...

> yes to all

Drawn, and the netlist check passes: 178 components, 7 block instances, 0 problems.
[picture of the top sheet, the processor pin table, the ports left open]
Yours to do: the bus capacitors at BUS_IN, a part number for R1 (0 ohm).
```
The top sheet is yours: move things, add parts, rename nets; Claude never writes to it again. The block sheets in `locked/` are copies. If one is
edited, the next `/check-board` restores it, keeps your version in `edited/` and says what changed. To change a block, change it in AgentEDA. To have
six channels in place of four, say so: Claude redraws the channel sheet and lists the pins to change on your top sheet.

The board gets its own GitHub repository, set up by script: the schematic PDF follows every change you push, and a weekly check opens an issue when AgentEDA has changes for
the board, with the changelog entries of its blocks:
```
### Block HighSideSwitchMonitor
- **1.11** (<date>): <what changed and why>
```
Say "update the board" to take them over.

## 11. Check a schematic or board

```
> /check-board HighSideSwitchMonitor

PASS: HighSideSwitchMonitor netlist: 23 components, 1 block instances, 0 problems.
```
Claude has KiCad export the sheet's netlist and checks every component's MPN and revision against the library, that
each block instance has exactly its roles and connections, and that repeated instances are identical. On a failure it
lists the problems as printed (for example a part that is not in the library) and does not edit the schematic to make
it pass.

The same check compares part numbers with the numbers the analysis uses. If the shunt in the block were changed to a
50 mohm part and its design value left at 5 mohm, the block would fail even though every margin still looks fine:
```
> I changed the shunt to WSK2512R0500FEA, is the block still good?

FAIL: HighSideSwitchMonitor 58 of 58 requirements met, but the margins are not for the parts of the block (1 problems).
- role SHUNT: MPN WSK2512R0500FEA has value 0.05, [design] rshunt_ohm is 0.005
Which is right, the 50 mohm part or the 5 mohm design value? I will change the other and rerun the margins.
```

Then the stress check: every part against its datasheet ratings at the board's voltages. The first time, Claude
proposes the operating conditions and waits:
```
> /check-board Fixture

Netlist: PASS, 44 components, 2 block instances.
There is no stress.toml for this board yet. From HighSideSwitchMonitor [design] I propose:
- ambient 0 to 70 degC (ta_min_c, ta_max_c)
- bus 10.8 to 37.8 V (vbus_lo_v, vbus_hi_v); the shunt's far side within 34 mV of the near side (6 A x 5.6 mohm)
- output from 0 V (off) to the bus; gate up to 13.86 V above it (TPS48000 gate drive maximum)
- logic 3.3 V +/-3 % (v3v3_nom_v, v3v3_tol); SPI, EN, ALERT and fault lines between GND and that rail
- derating: resistors 50 % power and 80 % voltage, capacitors 80 % voltage (your policy: change any of these)
- assumption: R_MISO's two ends within 0.1 V (it feeds a high-impedance input)
- no rail for the ISCP and TMR nets: their resistors stay OPEN
OK to write it?

> yes, use that

Stress: PASS, 166 checks, 0 FAIL, 8 OPEN, 158 PASS.
- Shunt R110: 233.5 mW of 500 mW allowed (1 W at 70 degC x 0.5) and 34 mV of 56.57 mV allowed, both rows reviewed.
- Tightest capacitors: C103 and C105, 37.8 V of 40 V allowed (50 V x 0.8).
- OPEN: CS and MISO on both INA229s (no datasheet row limits them), and the ISCP and TMR resistors (no rail).
- The board relies on 34 rows; 7 are not reviewed: 3 for the ERA-3AEB resistors, 3 capacitor catalog rows and the
  TPS48000 temperature grade.
Report: out/stress/Fixture.md. Want to review those rows?
```
A FAIL comes with the part, the applied voltage or power, the limit, the margin and the datasheet row with its page.
Claude never changes a rail or a derating factor to make a FAIL pass; those are yours.

## 12. When something goes wrong

Claude reports failures in plain words with what it tried. Common ones:

| Claude says | What it means and what to do |
|---|---|
| "The sheet prints no land pattern (or no package outline) for <Value>" | Claude needs the maker's own drawing of it: drop that PDF, or give its URL. |
| "The part already exists" | Edit it, or pick another name. |
| "No page evidence: datasheet missing" | Claude could not download the PDF. Drag the datasheet PDF into the prompt, or give a working URL. |
| "I got the PDF but no file path" | Your client attached the PDF without a path, and the scripts read files from disk. Give Claude the path (for example `~/Downloads/<file>.pdf`) or a URL. |
| "A different PDF is already filed under that name" | Tell Claude which one is right; it will not overwrite one datasheet with another. |
| "<row> is stale" | The row changed after you reviewed it; review it again. |
| "The cross-check disagrees on <row>" | Claude compares the page image and fixes the row or reports the page to you. |
| "That part number does not decode" | Wrong number, no package letter on a capacitor, or the series is not in the library. |
| "That block or board does not exist" | Check the name; `blocks/` and `boards/` list what is here. |
| "A part's symbol, footprint and pins disagree" | The library is not built until they match. Claude names the part and pin numbers; fix the source file or the pin table. |
| "KiCad is not installed / kicad-cli not found" | The library was built but not loaded in KiCad, and netlist checks cannot run. Install KiCad 10 or tell Claude where `kicad-cli` is. |
| "A frozen revision changed" | A Released item's content changed. Claude opens a new revision (Draft); it never edits the hash. |
| "The margins are not for the parts of the block" | A part number and a design value disagree. Tell Claude which one is right. |
| "The script asked a question I cannot answer from the page" | The datasheet leaves something open, such as the temperature a limit holds at. Decide it, or leave the row out as an open item. |
| "3D model DIFF" | The model is tilted, off the board or the wrong height. Claude proposes a fix. If the footprint file changes, you review that footprint again. |
| "Promotion refused" | The list says what is missing (unreviewed pins, a failing test, a part not Released). Use `/review` or fix it; Claude does not work around it. |

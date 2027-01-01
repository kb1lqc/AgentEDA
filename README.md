# AgentEDA

[![Scripts and library: Apache 2.0](https://img.shields.io/badge/scripts_and_library-Apache_2.0-blue)](LICENSE)
[![Circuit blocks: CERN-OHL-P-2.0](https://img.shields.io/badge/circuit_blocks-CERN--OHL--P--2.0-blue)](blocks/LICENSE)

An AI-maintained KiCad parts library, reusable circuit blocks with worst-case analysis, and board schematics drawn from those
blocks. You use it entirely through Claude Code: you say what you want, Claude imports and checks parts with deterministic scripts
(and writes new scripts, with tests, when a step repeats), builds the KiCad library you design with, runs the analyses and draws
the board. You spend your time on judgement: reviewing the few numbers that move a margin, releasing, and designing.

**It asks the opposite question.** Most analysis asks you for a value and gives you a margin, which is right only if your value was. AgentEDA finds the value at which
the design *fails*, and asks you whether the real world can get there. See [Where it breaks](#where-it-breaks).

- One directory per manufacturer part number: a `component.toml` with every number cited to a datasheet page and its
  conditions, plus the KiCad symbol, footprint and STEP model.
- A KiCad 10 library built from those parts (symbols, footprints, 3D models) that you load in KiCad and design with.
- [Circuit blocks](#blocks) with a schematic, an application note, a version and a changelog, and a worst-case analysis whose every margin
  traces back to a cited row.
- [Boards](#boards) drawn from the blocks as hierarchical KiCad schematics, each normally in its own GitHub repository, which keeps the
  schematic PDF current and tells you when a block or part has changed.
- A review mark per row, bound to the row's content: any edit makes it stale, so a mark never outlives the data you
  approved. A lifecycle per part and block (Draft to Released), with guarded promotion.
- [Free to use, change and sell](#licence), as long as you keep the credit: Apache 2.0, and CERN-OHL-P-2.0 for the circuit blocks.

## How it works

```mermaid
flowchart TD
  A[Datasheet PDF:<br>all you give] --> B[Scripts read tables, pins,<br>land pattern and outline twice]
  B --> D{Package drawing<br>in the datasheet?}
  D -->|yes| F
  D -->|no| M[Scripts look on the<br>manufacturer's own site]
  M -->|found| F[component.toml:<br>cited rows, unreviewed]
  M -->|not found| S[Claude searches<br>that site]
  S -->|found: address kept<br>for the next part| F
  S -->|not found| Y[You are asked for<br>one named PDF]
  Y --> F
  B -->|two readings differ| C[Claude reads<br>the page]
  C --> F
  F --> G[Scripts draw symbol,<br>footprint, 3D model]
  G --> K[KiCad library]
  F --> R[Your review<br>and release]
  K --> N[Blocks: schematic, margins,<br>application note, two reviews]
  N --> O[Boards drawn<br>from blocks]
```

**Scripts do the repeatable work; Claude does the judgement; you decide.** When you import a part:

1. Scripts read the datasheet's tables, pins, land pattern and package outline. Each number is read twice, from the PDF's text
   and from the picture of the page, and is written only when both agree. A new size of a series already in the library
   can instead take a row from its sister parts, when the new sheet prints the same thing.
2. Some datasheets leave out the land pattern or the package outline, or only point to another document. Scripts then look for the
   manufacturer's own drawing of exactly that package: in its package list (Texas Instruments, Infineon, Samtec, Vishay and Panasonic), at addresses learned from
   earlier parts, and behind the datasheet's own links. If they find none, Claude searches the manufacturer's site and saves the address for
   the next part. Only then are you asked, for one named PDF, with a link to it on the manufacturer's site when a search finds one. This works the same for a manufacturer you have not used before.
3. Scripts draw the symbol, the footprint and the 3D model from those rows. Nothing comes from Ultra Librarian, SnapEDA or another library.
   For a kind of part they cannot draw yet, Claude adds it to the scripts once, and the next part of that kind needs only the script.
4. What the scripts cannot settle becomes a short list of questions. Claude answers from the page, and asks you when the
   answer is a design decision. An answer that will come up again is saved as a rule for that manufacturer.
5. The checks below run, and the part is ready to use as `unreviewed`.

A number the datasheet does not give stays an open item. Nobody fills it with a guess.

### How far to trust a number

| You see | It means |
|---|---|
| a `cite` | The datasheet page, table and row the number came from. Every row has one. |
| `origin = "script"` | A script wrote the row by the two-reading rule above, or from a sister part. It counts as reviewed only once you mark it. |
| `unreviewed` | In the library and usable, but you have not approved it. |
| `corroborated` | Two separate blind readings matched the row. This is not a review. |
| `reviewed` | You approved this exact content. |
| `stale` | The row changed after you approved it. It needs another look. |

### What is checked, and when

Claude runs all of these together before every commit. GitHub runs the same set on every pull request, and also loads
the built library in KiCad 10 and checks each block's schematic netlist. A board is checked in its own repository: see [Boards](#boards).

| Check | What it catches |
|---|---|
| Tests | a script that stopped working, a documented example that is no longer true, a block margin that moved |
| Part check | a row with no cite, a wrong unit or range, pins that disagree with the symbol or footprint |
| Part numbers against design numbers | a resistor or capacitor swapped in a block while its analysis still uses the old value |
| Lifecycle | a frozen revision whose content changed, or a block's design change without a changelog entry |
| Block pages | a README, analysis page or figure that no longer matches the design, a block without one |
| Independent reviews | a block that changed after its design or its page was reviewed |
| 3D models | a model that is tilted, off the board or the wrong height |
| Breaking points | an assumption whose edge was worked out for an older design, or a measured value past its edge |
| Contracts | a block that gives more, or less, than the next one was analyzed for |
| Library build | a part whose symbol, footprint and pins do not match |

Two things these cannot tell you. Datasheet PDFs are not in the repository, so GitHub cannot compare stored values with
the datasheet: that happens at import and in your review. And a requirement a block does not meet is a finding in
`/block-report`, not a failed check.

## Where it breaks

Every design rests on numbers that nobody guarantees: a stray capacitance, how fast a control loop reacts, a datasheet value printed only as typical. They are usually chosen once,
written into a calculation, and never looked at again. AgentEDA finds them by script and turns each one round:

| The usual way | Here |
|---|---|
| "I took 0.1 of the switching frequency for the loop. It passes." | "Can the loop be slower than 0.05 of the switching frequency? Then a 1.5 A load step leaves ±5 %." |
| You must know the value | You must know only whether the edge is out of reach |
| Every assumption looks equally important | The ones that fail nothing, even at five times their value, are never brought to you |
| Your reasoning is lost, or repeated at every change | Your answer is kept, and reopened only when the design moves closer to the edge than you judged |

- **`/challenge <Block>`** puts the open questions to you, nearest edge first. You answer *it holds*, with your reason, or *nobody knows*: then it becomes a test on the first board, with its
  pass limit already worked out. Enter the measured value, and every later design change is compared with it.
- **`/trade <Block>`** draws the worst-case safe region of the design. Drag the design until something gives way, or take a part out and watch the region shrink: you see what each need costs, what you get for free, and which part pays for it.
- **All at once.** One number says how far off *all* assumptions may be together before something fails.
- **Between blocks.** Each block says what it gives and needs at its ports. The check compares what one block allows itself with what the next was analyzed for, and with the point at which that one breaks, and adds up the
  current of every copy on a board. Blocks that each pass alone can still fail together.
- **Analyzed twice.** An agent that has never seen the first analysis derives every margin again from the datasheets. A script compares the two, and only the differences need attention.

Each block's `BREAKPOINTS.md` shows all of it. A block cannot be released with a question open, a difference unsettled, or a measurement past its edge.

What it cannot do: it moves the numbers it can find. An assumption hidden in the shape of an equation, or a hazard nobody named, is left to the second analysis, the reviews and you.

## Words used here

| Word | Meaning |
|---|---|
| row | one datasheet number with its unit, conditions and cite |
| series | one directory for a whole range of resistors or capacitors; the full part number gives the value |
| block | a reusable circuit with its requirements, analysis and schematic sheet |
| version | of a block, such as 1.3: revision 1, third design change since its first version |
| board | a schematic drawn from blocks: a top sheet that is yours, and locked copies of the block sheets |
| repeat | one block drawn several times, such as channels `CH0` to `CH3`, like Repeat in Altium |
| role | one part's job in a block, such as `SHUNT` |
| edge, breaking point | the value at which an assumption makes a requirement fail |
| margin | how far a requirement is from its limit in the worst case; below zero it fails |
| mark | your approval of a row, tied to its exact content |

## Start

1. Open a terminal in this directory (the one holding `CLAUDE.md`) and run `claude`. Start it here: Claude Code loads
   the rules and the commands from the directory it starts in.
2. Type `/setup` the first time. Claude creates the Python environment and runs the tests. It asks before installing
   anything on your system (poppler, for reading datasheet PDFs).
3. Use the commands below, or just ask in plain words. You never type a script command yourself.

**Getting updates.** Say "update AgentEDA": Claude gets the newest version from GitHub and runs the checks. Then say `/build-library` so that KiCad has the changed parts. Each block's README ends
with a changelog of what changed and why. A board keeps its copies of the blocks until you say "update the board": see [Boards](#boards).

## Commands

| Command | What happens | Best run |
|---|---|---|
| `/setup` | Python 3.12+ environment, working folders, poppler and KiCad 10 check (installs both in a cloud session), downloads the datasheets, runs every test and check | either |
| `/status` | Test and check results, lifecycle, datasheets missing, rows waiting for review | either |
| `/import-part <Mfr> <Value> [<datasheet-url>]` | Imports a part from its datasheet (a URL, or drag / upload the PDF); it ends `unreviewed` | cloud or local |
| `/review [<Value>]` | Shows a picture of each row's stored values over its datasheet line (and pins over the pin table, footprint pads over the land pattern), and a block's requirements as a short table; stamps the rows you approve | **cloud** (pictures inline) |
| `/review <Value> tables` | Groups a part's rows by datasheet table, so you approve a whole table at once (e.g. 568 STM32 rows of Table 29 in one decision) | **cloud** |
| `/build-library` | Builds the KiCad library, loads it in KiCad's own tools to check it, and (if you say yes) installs it into your KiCad | **local** (your KiCad) |
| `/lifecycle [<request>]` | Lifecycle status, where a part is used, what changed in a block, revising, releasing (promotion only on your word) | either |
| `/block-report <Block>` | Worst-case margin of every requirement of a block, the inputs that move them, and what is unreviewed | either |
| `/challenge <Block>` | Asks you, for each number nobody guarantees, whether the real one can get past the value at which the block fails; records your answers | either |
| `/trade <Block> [what you wonder]` | Shows how far each need can go, what gives way first and which part pays for it, as a map you move in; answers "could it give 5 A?" and "do I need this part?" | either |
| `/grill-block <Block> [what it does]` | Interviews you about a new block, in rounds of numbered questions each with a recommended answer: its boundary and what it will not do, the operating envelope, which numbers are parameters so other boards can reuse it, each part's failure modes (e.g. MOSFET SOA in a soft start), and supply and manufacturing risks (single-source parts, lifecycle, lead time, assembly and test); ends with proposed requirements, written only on your approval | either |
| `/grill-block-review <Block>` | Interviews you about an existing block: requirements that no longer make sense, unbounded inputs, missing failure modes, scope creep, board-specific values and supply or manufacturing risks; ends with an agreed list of changes, made only on your approval | either |
| `/grill-board <Board> [what it does]` | Interviews you about a new board (blocks, repeats, power, connectors, processor pins), then draws its hierarchical KiCad schematic, writes its application note and sets up its GitHub repository. See [Boards](#boards) | either |
| `/check-board [<Block or Board>]` | Exports the schematic netlist with KiCad, checks it against the library and the block definitions, and stress-checks every part against its datasheet ratings at your board's voltages and ambient. For a board from `/grill-board` it also restores an edited block sheet and brings the PDF, README and review up to date | **local** (needs KiCad) |

Worked conversations for each of these: **[docs/EXAMPLES.md](docs/EXAMPLES.md)**.

### Cloud or local

The same commands work in a cloud session (claude.ai/code, the Claude app) and in Claude Code on your computer.
**Review in the cloud**: there Claude shows you each batch of rows as a picture, the stored numbers over the
outlined datasheet line, right in the conversation; a terminal cannot draw pictures, so locally you get the picture's
path instead. **Install the library and check boards locally**: those need your KiCad. Importing works in both. Review
marks and imported parts are plain files in git, so work done in a cloud session reaches your computer when you
merge its branch.

Datasheet PDFs are never stored in the repository: each part records where its PDFs are downloaded from and a
fingerprint of each, and any session downloads them again and checks the fingerprint (a changed datasheet is caught,
not used). A few vendors refuse automated downloads; Claude lists exactly which PDFs those are, and you drop or
upload them. Symbols, footprints and 3D models are never downloaded: they are drawn from the datasheet, or from the manufacturer's own
package drawing where the datasheet has none.

### Drag and drop

Drag a datasheet PDF into the Claude Code prompt (in most terminals this pastes its file path) when you:
- **import a part**: `/import-part TexasInstruments INA821IDGK`, then drop the PDF. The URL is optional. Claude sets the part's `category`, which decides its KiCad library (ICs, MOSFETs, Resistors, Capacitors, Inductors, Connectors, Diodes or Misc), and tells you which one.
- **review a part whose datasheet is missing**: Claude asks for the PDF and files it where the part expects it. You
  can also just say "here is the datasheet for the ERJ-3EKF" and drop it.

Claude copies the PDF into the git-ignored `docs/datasheets/` itself; where the PDF came from does not matter. If your
client attaches the PDF without a file path, Claude tells you and asks for the path or a URL, because the scripts read
the file from disk. Excel files are not supported yet; export a catalog as CSV.

## What you do, what Claude does

| You | Claude |
|---|---|
| Say what part, library or analysis you want | Runs the scripts, reads the datasheet pages, fills the rows, reports a verdict line and at most five findings |
| Drag the datasheet PDF into the prompt, or give its URL | Indexes the datasheet, reads it, draws the symbol, footprint and 3D model from it |
| Decide which rows are OK, in chat | Shows the evidence; stamps only the rows you name, after your approval at the permission prompt |
| Decide when a part or block moves to InReview or Released | Runs the promotion only for the item and state you name, after your approval; lists what blocks it |
| Say yes to installing the library into your KiCad | Backs up your KiCad config, adds the library and the path variable, tells you to restart KiCad |
| Approve requirements for a block | Proposes them first, then builds the whole block: analysis, breaking points, a second analysis, schematic, application note, and two reviews by agents that did not write it |
| Judge whether the real world can get past an edge | Finds the edges, looks for evidence, records your answer and your reason, and asks again only when the design moves closer |
| Decide what is on a board, own its top sheet, and say when to take over a newer block | Draws it, checks it, writes its application note, and tells you when AgentEDA has changes for it |

Claude never stamps or releases on its own, never guesses a number (a missing number is an open item), and never
calls anything verified or final unless the tool's own state says so.

## Blocks

A block is a circuit you use unchanged on many boards. Each has a schematic sheet, approved requirements, a worst-case analysis, and a README that is its application note.

| Block | What it is |
|---|---|
| [HighSideSwitchMonitor](blocks/HighSideSwitchMonitor/README.md) | One 6 A high-side switch channel for a 10.8 to 37.8 V bus: overload and short-circuit protection, and current, voltage and power measured over SPI |
| [LM65635Buck3V3](blocks/LM65635Buck3V3/README.md) | 3.3 V supply, up to 3 A from 10.8 to 37.8 V |
| [STM32H723Core](blocks/STM32H723Core/README.md) | STM32H723 processor on one 3.3 V rail, with clock, reset, debug, SPI, USB and Ethernet pins |
| [DP83826EthernetPort](blocks/DP83826EthernetPort/README.md) | Isolated 10/100 Mbit/s Ethernet port for that processor |

All four are drafts: none is released yet.

- **Making one.** `/grill-block` settles the requirements with you. After your approval Claude builds the rest without being asked, and reports the block as done only when every step is.
- **Independent reviews.** Two agents that did not write the block review its design and its page against the datasheets. Their findings are fixed, or listed for you. This is not your review mark.
- **Version and changelog.** Every design change gets a line saying what changed and why, and the next version number: 1.3, then 1.4. The README shows both. The first number is the
  revision you release and freeze; a change after that starts revision 2.

## Boards

`/grill-board` asks what is on the board, then draws it. A board normally has its own private repository, so AgentEDA stays a library.

| Part of the board | Whose it is |
|---|---|
| Top sheet | **Yours.** Claude draws it once and never writes to it again unless you ask. Move things, add parts, rename nets |
| Block sheets, in `locked/` | Copies of the blocks. Do not edit them: KiCad may let you, and the next check puts the sheet back and keeps your version in `edited/`. Change the block here instead |
| Repeated sheets | One block drawn several times, counted from 0. Say "six channels" to change it; you get the list of pins to change on your top sheet |
| README | The board's application note, with an independent review like a block's: supply order, shared currents, connectors, faults, firmware steps, open risks, first-board tests |
| Schematic PDF | Plotted again on GitHub after every schematic change you push. Pull before your next edit |

- **Updates from AgentEDA.** A weekly check in the board's repository opens one issue when a block or part on the board has changed here: the block's changelog, changed ports, values, datasheet numbers
  and footprints. It never changes the board. Say "update the board" to take the changes over.
- **What the board was drawn from.** It records the AgentEDA commit and the version of each block. Merge branches here with a merge commit, not a squash, so that commit stays in the history.
- **Checks.** `/check-board` compares the netlist with the library and the blocks, and stress-checks every part. It also compares what the blocks give each other with what each was analyzed for. A board as a whole has no worst-case analysis yet; its blocks do.
- **Layout** starts only when you say so. Board dimensions are in mils, copper area in square inches.

## Everything it can do

- **Import parts** from a datasheet alone: pins, rows, a drawn symbol, footprint and 3D model, a table cross-check
  of every row, structural checks (cites, units, ranges, pins against symbol and footprint pads, equation examples).
- **Rows by script**: tables, pin functions and land patterns, by the two-reading rule in [How it works](#how-it-works).
  They read ruled and unruled tables, and land patterns with an exposed pad. Land patterns of power packages with a drain tab, ball grids
  and chip parts are still read by Claude.
- **Missing package drawings**: found on the manufacturer's own site and kept as a second, cited datasheet of the part.
- **New sizes of a series**: a new resistor or capacitor size takes its rows from the sizes already in the library,
  where the new sheet prints the same thing.
- **Graphs**: values read from the drawn lines of a datasheet graph, not estimated by eye (a graph stored as a picture
  cannot be read this way).
- **3D model check**: each STEP model's size, height and position on the board against the datasheet and the pads.
  The KiCad build draws each model again from the same rows, so it always follows the part's data. A size the datasheet does not give is a drawing choice: do not use it for a clearance check.
- **Symbols on a schematic sheet**: when a library symbol is redrawn, a script puts the new drawing on the sheets that use it, and refuses if a pin has moved.
- **Series passives and families**: resistor and capacitor series decode a full part number (`ERJ3EKF1002V`,
  `GCM1885C1H101JA16D`) into values; families (several orderables sharing rows) load by variant.
- **Review**: which rows need your eye (pins and footprints first, then rows an analysis reads, largest sensitivity
  first), the evidence for each row, and the stamp. Rows no analysis reads are not needed for release and are shown
  as one count per part; when you want them reviewed anyway, review a whole datasheet table at a time.
- **KiCad library**: symbols with `MPN`, `Manufacturer`, `Datasheet`, `PartRev`, `Lifecycle` fields and the part's
  key ratings as fields (tolerance, power, voltage, TCR, temperature for a resistor; capacitance, voltage, dielectric
  for a capacitor; VDS, RDS(on), Qg for a MOSFET; supply ranges and Tj for an IC), each from a cited datasheet row (the
  symbol's `Lifecycle` field says how far the part is; a Draft part's rows may be unreviewed), footprints with 3D
  models, one symbol per family variant and per orderable part number (no series symbols; the standard set is every E96 resistor in 0402 and 0603 and E12 C0G/X7R capacitors, added with `eda.newpart std`), checked to load in KiCad 10; installed on request.
- **Footprint land check**: the footprint's pads against the datasheet's land-pattern numbers, where the part maps them.
- **Lifecycle**: Draft, InReview, Released, Deprecated, Obsolete for parts and blocks, a frozen-content check,
  where-used, board roll-up, a datasheet-change check. Blocks also have a version and a changelog.
- **Block and board pages**: README, analysis page, figures cut from the schematic, and a board's schematic PDF. The numbers come from the analysis, so a changed value cannot leave an old one on the page.
- **Blocks and analysis**: requirements, worst-case margin per requirement over every min/max corner, a ranked report
  of what moves each margin.
- **Resistors, new and aged**: for the seven Panasonic ERA and ERJ series, the lowest and highest resistance of a part number over a temperature
  range: as bought, after soldering, and after the datasheet's endurance test (a 1000 h test at rated load, not a lifetime
  limit), with every datasheet row that went in. Ask "what is the worst-case value of ERA3AEB103V from 0 to 70 °C, aged?"
- **Production status**: where the datasheet says a part is not recommended for new designs, the part records it, and Claude warns when a
  block uses it or when you add such a part number. No warning means the datasheet does not say, not that the part is in full production.
- **Part numbers against design numbers**: the analysis reads a shunt's resistance from the block's design values, while
  the board is built from its part number. Claude decodes each resistor and capacitor part number and fails the block
  when the two differ, so a swapped part cannot keep the old margins. You say which of the two is right.
- **Rating coverage**: every absolute maximum, operating and SOA row of a block's parts, and what checks it (a
  requirement, the analysis, the board stress check, or an exclusion you agreed to, with its reason). Rows nothing
  checks are open questions; `/grill-block` and `/grill-block-review` start from them.
- **Netlist check**: a drawn sheet or board against the library (MPN and revision) and the block definitions (roles,
  connections, repeated instances), with a parts lock for a board.
- **Board stress check**: every part on a board against its datasheet ratings at the board's net voltages and ambient:
  each IC and MOSFET pin against its absolute maximum and operating rows, capacitor voltage against its rating,
  resistor power (derated to your ambient) and voltage, operating temperature ranges. Each line cites the datasheet
  row and its review state, so you see which rows the board actually relies on. You state the operating conditions
  once (Claude proposes them from the block design values; you approve), including your derating policy.
- **Datasheet help**: a table index from the PDF, a row-by-row cross-check (it also reads ST's grid tables cell by cell,
  classic and newer template, merged rows and Value columns included), a pin cross-check. These only check rows; they never write one.

## Using the library in KiCad

Say `/build-library`. After a yes, KiCad's symbol libraries include `AgentEDA_ICs`, `AgentEDA_MOSFETs`, `AgentEDA_Resistors`, `AgentEDA_Capacitors`,
`AgentEDA_Inductors`, `AgentEDA_Connectors`, `AgentEDA_Diodes` and `AgentEDA_Misc` (a part goes to its group by its
category), the footprint library is `AgentEDA`, and the path variable
`AGENTEDA_KICAD` points at the built folder. Restart KiCad once. In the symbol chooser you can search by value and
rating (`10k 0603 1%`, `100n X7R 50V`); the ratings show in the symbol's fields, the Symbol Fields Table and any BOM you export with them. Rebuild after parts change; the output is the same
every time for the same parts. The built files live in `out/kicad/` (git-ignored).

## Review marks

A reviewed row carries `reviewed = "<who> <YYYY-MM-DD> <hash12>"` in its own table; the hash covers the row without
the mark (the pin table's mark is under `[pins]`, the footprint's under `[footprint]` and hashes the `.kicad_mod`
file). Three states:

- `reviewed`: the hash matches today's row.
- `stale`: the row was edited after review. Review it again.
- `unreviewed`: no mark.

**What you have to review.** To release a part you review its pin table, its footprint and the rows a block analysis
reads; nothing else. A large part can carry thousands of rows (the STM32H723ZET6 has over 2300) that no analysis uses yet:
they are not needed for release, `/status` counts them separately, and a row joins the list only when an analysis
starts reading it. That is the moment its number matters.

**Corroborated rows.** Many of those unused rows are also corroborated: two blind reads of the page (one from the
image, one from the PDF text) agree with the stored row, checked by a script (`eda.audit`, docs/CLI.md section 16).
A corroborated unused row is accepted for the library without your review; the review list shows it as
`unreviewed (corroborated)`. Corroboration is never a review mark, and it never stands in for your review of the pins,
the footprint or a row an analysis reads.

**Whole-table review.** When you do want such rows reviewed, `/review <Value> tables` lists the part's datasheet tables
and `/review <Value> table <title>` (or "review Table 29 of the STM32") shows one: Claude compares every row with the
page image, reports any row that differs, and shows you the table. Saying the table is OK stamps its rows in one
command: each row still gets its own mark, so a later edit makes only that row stale. Rows the cross-check disagrees
with, rows an analysis uses and rows with no page evidence are left out, for row-by-row review. The stamp is bound to
the table as you saw it: if any row changed since, nothing is stamped and Claude shows it again.

"Reviewed" is the one word for a parameter row, the pin table, the footprint, a part and a component. A part is fully
reviewed when none of its rows is left unreviewed or stale. You can confirm in your own words ("OK", "verified",
"correct"), as long as you name the rows or mean the list Claude just showed; Claude restates the rows before it
stamps. A hook (`.claude/hooks/guard_review.py`) makes Claude ask before any command or edit that writes a mark or
promotes a lifecycle state, so the permission prompt is always your approval.

## What is in the repository

```
parts/<Mfr>/<Value>/     component.toml, <Value>.kicad_sym, .kicad_mod, .step, lifecycle.toml (calc.py, catalog.csv, simsurfing.csv, variants.toml)
parts/series_used.toml   series part numbers used in designs (created when first needed)
blocks/<Block>/          topology.toml, requirements.toml, analysis.py, tests, the schematic sheet, lifecycle.toml (version and changelog), peer.toml (independent reviews), contract.toml (what its ports give and need), breakpoints.json, judgement.toml (your answers), second.toml (the second analysis); README.md explains the design and ANALYSIS.md shows its math, both generated
boards/<Board>/          a board kept here: board.toml, parts.lock, the sheet and its netlist (a board from `/grill-board` has its own repository)
eda/                     the scripts Claude runs (parts, import, review, KiCad library, lifecycle, analysis, blocks, boards, netlist check)
tests/                   pytest, including the documented examples and a check that every command is documented
rules/<Manufacturer>.toml  answers about how a manufacturer prints things (created when first needed)
docs/EXAMPLES.md         conversations showing every feature
docs/IMPROVEMENTS.md     improvements and defects found along the way, waiting for your decision
docs/BLOCK_ANALYSIS.md   the standard worst-case method and its write-up, for every block
docs/CLI.md              script and API reference, for Claude
docs/vendor/, docs/datasheets/, docs/simsurfing/, out/    files you gave, datasheet PDFs, raw Murata curves, generated output: git-ignored
.claude/                 settings, the guard hook, the slash commands above and the skills for design and library data (`skills/`)
CLAUDE.md                the rules Claude follows here
```

`component.toml` holds `[part]`, `[[pin]]`, `[param.<key>]` rows (`min`/`typ`/`max`, `unit`, `conditions`, `cite`)
and optionally `[land]`. Series passives (ERJ, ERA, WSK resistors; GCM capacitors) are one directory per series; a part
with `calc.py` carries its datasheet equations; a Murata series has `simsurfing.csv`, typical X7R capacitance against DC bias from
Murata SimSurfing (typical curves, never limits; ask Claude "what is GCM188R71A225KE02 at 1.2 V?"); a family directory with `variants.toml` holds several orderable
values. `tests/fixtures/` holds a netlist for the tests.

The command-line tools exist for Claude to run, and [docs/CLI.md](docs/CLI.md) documents them for Claude. You do not
need them.

## Licence

Every symbol, footprint and 3D model is drawn here from the manufacturers' datasheets, so no library file from KiCad or a manufacturer is included.

You may use, change and sell this work, also inside a closed product, as long as you keep the credit.

| What | Licence |
|---|---|
| Scripts, documents, skills, part data, symbols, footprints and 3D models | [Apache 2.0](LICENSE) |
| Circuit blocks, all of `blocks/` | [CERN-OHL-P-2.0](blocks/LICENSE) |

Copyright 2026 Bryce Salmi. When you pass the work on, keep [NOTICE](NOTICE), and for a block [blocks/NOTICE](blocks/NOTICE) too. Anyone who receives a product made from a block must have access to its notice.

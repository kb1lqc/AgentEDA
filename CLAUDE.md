# AgentEDA: agent rules

An AI-maintained KiCad parts library with worst-case analysis data, used entirely from Claude Code. You import and
verify parts with deterministic scripts and datasheet reading; build the KiCad library; run block analyses; the
engineer reviews, stamps and releases. Python 3.12 or newer, stdlib plus pytest. README.md is the engineer's guide;
`docs/CLI.md` is your reference for every script and API (with real output); `docs/EXAMPLES.md` shows the
conversations the engineer expects. Keep all three true when you change a script: CLI.md examples marked (tested)
are rerun by `tests/test_examples.py`, and `tests/test_docs.py` fails when a script command or slash command is not
documented.

## Running things
- Work from this directory (the one holding this file). Claude Code loads these rules and `.claude/` from where it
  was started.
- The engineer never types CLI commands: they use slash commands and plain words. The CLI is your reference. Never
  hand them a command to run.
- Shell state does not persist between commands, so never rely on an activated venv: run `.venv/bin/python -m ...`.
- No `.venv`, or tools missing (`pdftotext`, `pdftoppm`)? Run `/setup`.
- The `agenteda` plugin's skills and output style may describe an `agenteda` CLI, separate AgentEDA-Parts and
  AgentEDA-Blocks repos and `tools/stamp.py`. None of that exists here. Use `python -m eda.<name>` and the commands
  below.

## Scripts first
- A deterministic script does every step it can: `eda.newpart`, `eda.vendor`, `eda.fetch`, `eda.pkgdoc`, `eda.extract.*`,
  `eda.intake`, `eda.libdraw`, `eda.sheet_symbols`, `eda.step`, `eda.check`, `eda.review`, `eda.kicad`, `eda.lc`, `eda.report`, `eda.coverage`,
  `eda.netcheck`, `eda.resistor`, `eda.figures`, `eda.readme`, `eda.simsurfing`, `eda.catalog`, `eda.peer`, `eda.block`, `eda.counted`, `eda.board`, `eda.breakpoints`, `eda.contract`, `eda.second`, `eda.trade`, `eda.gates`.
- A repeatable step with no script gets one: write it in `eda/` with a test in `tests/`, stdlib only, then use it.
  Model judgement is for reading datasheet page images and deciding what a row means.
- Before importing data for many parts, or writing a script that fetches, reduces or checks part data, load `library-data`.

## Numbers
- Every number comes from a cited datasheet row in `parts/<Mfr>/<Value>/component.toml`, with its conditions
  (`DS p.<n>, <table>, <row>`). A number lives in one place: analysis code reads it through `eda.part`.
- Board dimensions are in mils (thickness, traces, spacing, holes), copper area in square inches, cable in feet. A datasheet row keeps the unit it is printed in.
- Never compute in prose: run the code and quote its output.
- Never guess a number. A missing row is an open item, not an estimate.
- A script may write a row (`eda.intake`) only when two readers agree on its numbers, the PDF text and the rendered
  page image, or when a sister part's row is proven on the new sheet. Such a row carries `origin = "script"`, no mark,
  and is unreviewed until the engineer marks it. Never add `origin` by hand, and remove it when you rewrite the row.
- X7R and X7S capacitance under DC bias comes from `parts/Murata/<Series>/simsurfing.csv` (`eda.simsurfing show`, `Selection.capacitance_at`, `.temperature_ratio`; docs/CLI.md
  section 19). It is Murata's TYPICAL curve: never a min or max, never "guaranteed"; tolerance and temperature go on top, once
  each, on `Selection.nominal_at` (the curve scaled to a part of nominal value). A part marked not listed has no curve: never fill it in from a similar part. `eda.simsurfing fetch` uses Murata's
  site: run it only when the engineer asks, never read the site's scripts or call its internal addresses, and
  never commit `docs/simsurfing/`.
- What a script could not settle is a question, never a guess. Answer one that will come back as a rule
  (`eda.intake rule`), from the page and not from memory; use `--this-part` when it depends on this datasheet.
- Never edit a reviewed row to make a test pass. If a row looks wrong, report it with the page.
- A datasheet PDF the engineer drags into the prompt arrives as a file path: for an import pass it to
  `eda.newpart --datasheet-pdf`; for an existing part use `eda.review attach <Value> <pdf>` (a second sheet: `--source <file>.pdf`, its URL in
  `[sources]` first). Never copy PDFs by hand.
- Datasheet PDFs and vendor downloads are never committed (`docs/datasheets/` and `docs/vendor/` are git-ignored).
  A part records where each PDF is downloaded from (`datasheet_url`, and `[sources]` for second sheets a cite names)
  and its sha256; `eda.fetch` gets them on any machine. Never work around a vendor that refuses a download: ask the
  engineer for that PDF (`NEEDS UPLOAD`).

## Local and cloud sessions
- The same commands run in both. A cloud session starts with no PDFs (run `eda.fetch`) and can show the engineer
  images inline: send review sheets (`eda.review sheet`) with the file-sending tool. A local terminal cannot draw
  images: give the PNG's path instead.
- Only a local session has the engineer's KiCad (`/build-library` install, `/check-board` netlists through
  `kicad-cli`) and their `~/Downloads`. In a cloud session the engineer uploads files; do not ask them to run
  anything.

## Importing a part (`/import-part <Mfr> <Value> [<datasheet-url>]`)
1. The datasheet is all an import needs. Symbol, footprint and 3D model are drawn by script from its rows (`eda.libdraw`, `eda.step_shapes`), and from
   the maker's own package or land pattern document when the datasheet prints none. In this order, for any maker: `eda.pkgdoc find <Value>`; the
   datasheet pages it names (`READ BY EYE`); a search of the maker's own site, following what the datasheet says (its `named` lines), then
   `eda.pkgdoc file <Value> <URL>` and `eda.pkgdoc learn` so that the maker's next part needs no search; last, ask the engineer for the one PDF
   that is missing, by maker, package code and what it must show, with a link to it on the maker's own site when web search finds one (a site that refuses scripts opens in their browser). Never leave the part without a footprint or model without asking. Never ask for, look for or download a symbol, footprint or
   STEP file from Ultra Librarian, SnapEDA, a maker or another library. When the engineer gives such files unasked, `eda.vendor` files them.
2. The datasheet PDF: the engineer usually drags it into the prompt, which gives you a file path (a quoted or
   backslash-escaped path is still one path). Pass that path as `--datasheet-pdf`; `eda.newpart` copies it into
   `docs/datasheets/` itself. With only a URL, download the PDF first. If a PDF reached you with no usable path
   (an inline attachment), say so and ask for its path or a URL: the scripts need a file on disk. Record the URL the
   PDF came from when there is one, so `eda.fetch` can get it again.
3. `.venv/bin/python -m eda.newpart part <Mfr> <Value> [--datasheet-url <url>] --datasheet-pdf <pdf>` writes the
   template, copies the PDF and indexes it into `out/ds/<Value>/`.
4. Set `category`, `package` and `description`, then run `.venv/bin/python -m eda.intake fill <Value>`: it writes the
   rows, pins, land map, body and lead sizes, draws the symbol, footprint and 3D model that scripts can settle and lists the rest as questions (docs/CLI.md
   section 17). Work through that list only: do not reread rows it wrote. For what is left, read the table crops under
   `out/ds/<Value>/crops/` (rerun `eda.extract.ds_index` for figures; `eda.extract.curves` reads values off a graph) to fill
   `component.toml`: function and cite for every pin, one `[param.<key>]` row per datasheet number. Add a `[land]`
   map when the datasheet prints a land pattern (see `eda.kicad.land_check`). Set `category` to a snake_case kind
   containing a library group word (ICs: amplifier, controller, driver, monitor, regulator...; mosfet; resistor;
   capacitor; inductor; connector; diode; or `misc_<kind>`): it picks the part's `AgentEDA_<Group>` library, and
   `eda.check` fails a category that names none. Say which library the part lands in when you report. Add a
   `[ratings]` table naming the rows the symbol shows as fields (field -> row key, `key.column`, or by dielectric;
   the usual fields per kind are in docs/CLI.md section 11); it names rows only, never numbers. When the datasheet prints
   that the part is not recommended for new designs, set `production_status` and `production_status_cite` in `[part]`; otherwise leave both
   out: no field means "not stated", never "active". For each abs max or
   operating row that limits a pin voltage, list its pins in `check_pins` (with `min_ref` / `max_ref` for a row
   stated against another pin) and set `check_ambient = true` on the operating temperature row: `eda.stress` reads
   them.
   Every part ends with a symbol, a footprint and a 3D model drawn by script from cited rows. Your part is only the questions: read the rows it names
   from the page, then run `fill` again. A kind of part it cannot draw yet needs you once: add the pad layout or symbol body to `eda/libdraw.py`, or the shape
   with its `NEEDS` and `KINDS` lines to `eda/step_shapes.py`, and where a drawing is new also its reader in `eda/extract/`, each with a test, so
   that the next part of that kind needs only the script. Never draw or edit one of these files by hand, never take a size from a vendor's file or a
   similar part. Look at a new kind once (rendered) and show the engineer the picture.
5. `.venv/bin/python -m eda.extract.table_xcheck <pdf> parts/<Mfr>/<Value>/component.toml` cross-checks the rows
   (the PDF is the part's `datasheet_file`). It is a check, never a source; adjudicate every DISAGREE and UNSURE
   against the page image.
6. Series passives: `.venv/bin/python -m eda.newpart pn <PN>` for one orderable, `eda.newpart std <Series>...` for the
   standard set (every E96 resistor value; E12 C0G and X7R capacitors).
7. Finish with the "After every change" gates, then report: rows added, open items, anything UNSURE.

## The KiCad library (`/build-library`)
- `eda.kicad build` writes `out/kicad/`: eight symbol libraries `AgentEDA_<Group>.kicad_sym` (ICs, MOSFETs,
  Resistors, Capacitors, Inductors, Connectors, Diodes, Misc, chosen by a part's `category`; each holds every
  non-series part's symbol, a derived symbol per family variant, and one standalone symbol per orderable part number
  in `parts/series_used.toml`; a series has no symbol of its own), `AgentEDA.pretty/`, `AgentEDA.3dshapes/` and the library
  tables. Every symbol carries its `[ratings]` rows as fields, as printed (no per-field review state: the
  `Lifecycle` field says how far the part is; row states stay in `eda.review`), a ratings line at the head of its Description, and value aliases (`10k`, `100n`) and package
  words in its keywords, so KiCad's chooser finds parts by rating. It fails, writing nothing, when a part's symbol, footprint and `[[pin]]` numbers disagree.
  A part with `[model] draw` gets its 3D model drawn from its rows in the build itself, so the export always follows `component.toml`; the build names every part without a model.
- After a build, when `kicad-cli` exists, load it: `kicad-cli sym export svg` and `fp export svg` on the output (see
  docs/CLI.md). Report the counts.
- `eda.kicad install` changes the engineer's own KiCad config (library tables and the `AGENTEDA_KICAD` path
  variable). Run it only after the engineer says yes in chat, once per request; it backs up each file first. KiCad
  should be closed. Never run `uninstall` or touch KiCad's config any other way unless asked.

## Lifecycle (`/lifecycle`)
- Parts and blocks have revisions with states Draft, InReview, Released, Deprecated, Obsolete (`eda.lc`). Run
  `eda.lc promote` only for the exact item and state the engineer named in chat, as one plain command (no `cd`, `&&`,
  `;` or pipe), with `--who` their login. The guard asks first; the engineer's approval is the release decision.
- A block's version is `<revision>.<change>` (1.3). After a design change of a block record it once, in a line a user of the block understands: what changed and why
  (`eda.lc change <Block> --text "..."`), then rerun `eda.readme <Block>`. The gates fail without it. The README's Changelog comes from it: never write one by hand.
- `status`, `where-used`, `board`, `revise`, `change` and `dscheck` are yours to run. A frozen revision whose content changed
  fails `status`; the way out is `revise`, not editing the hash.

## Analysis (`/block-report`, `/check-board`)
- A block is `blocks/<Block>/`: `topology.toml` (roles, connections, `[design]` values with their basis),
  `requirements.toml` (`[[req]]`: id, statement, limit, unit), `analysis.py` (one function per requirement, named
  `req_<id>`, returning a margin `Param` from `eda.wca`), `test_<Block>.py` and the schematic sheet.
- Propose `requirements.toml` and wait for the engineer's approval before writing an analysis. The best requirement is no requirement: a
  row is a requirement only if, without it, the block's user fails their need. A part held within its own rating or a datasheet's design
  guidance is a check (`kind = "check"`); what the finished design turns out to be is a specification (`kind = "spec"`). Both are
  analyzed and gated the same, but never reviewed row by row (docs/BLOCK_ANALYSIS.md). `/grill-block` (new block) and
  `/grill-block-review` (existing block) are the structured way to reach that approval: interview in rounds, write
  nothing until the engineer agrees. Part equations are
  `calc.py` next to the part (only `import math`; `EXAMPLES` and `INPUTS` per `eda.check`).
- Every block follows the method in `docs/BLOCK_ANALYSIS.md` and shows its math in `ANALYSIS.md`, in the format given there. Never
  invent another format for one block: change the standard, its scripts and every block that has the page together.
- Every fitted part that affects a result is counted, in the minimum as in the maximum; never leave one out because that is on the safe side. Every review checks it and reports
  an analysis that breaks it.
- In new analysis code the worst-case factor of a resistor of the series in `eda.resistor.SERIES` comes from `eda.resistor`
  (`window(part, t_lo, t_hi, stage)`), not from factors written by hand; an existing block changes only when the engineer asks. Its `aged` stage adds the "endurance test limit": use that name, never "end of life". Which stage a
  block is judged at is the engineer's decision.
- `eda.coverage <Block>` lists every limiting row of the block's parts and what checks it; an OPEN row is a question
  for the engineer, and a `[coverage]` exclusion in `topology.toml` is written only on their word.
- Each resistor or capacitor role in `topology.toml` names the `[design]` keys that repeat its MPN (`design = {value =
  "rshunt_ohm", ...}`); `eda.roles` compares them. When they disagree, ask the engineer which is right.
- **Judge the edge, not the value.** `eda.breakpoints <Block>` finds how far each number that nobody guarantees may be off before a requirement fails. In every question and report about an assumption
  give the edge and what fails there; never ask the engineer for a value nobody can know, and never offer the assumed one as if it were known. A `[design]` number you or anyone guessed says ASSUMPTION or ESTIMATE in its `[basis]`.
- An answer to a breaking point is the engineer's decision, like a mark: `/challenge` shows the question, and you run `eda.breakpoints judge` or `measured` only for the answer they gave, as one plain command, with `--who` their
  login and their reason. Never write `judgement.toml` any other way. An open question stops a release, not other work.
- "Could it do more?" and "do I need this part?" are answered by `eda.trade` (`/trade`), never from memory. Its result decides nothing: the engineer does. "Not judged" is not "free".
- `contract.toml` names what a block gives and needs at its ports, by `[design]` key and never a number; `eda.contract` compares blocks, or a board's. NOT STATED is a question for the engineer.
- Every block is analyzed a second time by a fresh agent that has not seen the first analysis (`eda.second brief`; one agent per block, never several at once without asking). The standing order for reviews covers that agent.
  Settle a difference by finding which of the two is wrong, from the page: never by moving one to the other, and never `resolve` one that needs the engineer's judgement.
- `eda.report <Block>` writes the margin report; `eda.netcheck` checks a KiCad netlist against the library and the
  block topologies (netlists come from `kicad-cli sch export netlist --format kicadsexpr`).
- A board is drawn from blocks by `/grill-board` and `eda.board` (docs/CLI.md section 20) in its own folder, normally its own repository. Its top sheet is the
  engineer's once drawn: never write to it unasked. Never edit a sheet in `locked/`: change the block here, then `eda.board draw`. After any change to a board run `eda.board docs`:
  the schematic PDF, figures and README in its repository always match the schematic. The README follows `board-readme` and has a recorded independent review, as a block's does: a board is not
  done, and is not reported as done, until `eda.board check` prints PASS with no note. The standing order for block reviews covers that agent.
  A board's own repository is set up by `eda.board repo` (workflows for the PDF and the weekly AgentEDA check, `CLAUDE.md`, GitHub side), and is done when it prints 0 problems.
- `eda.stress <netlist> <stress.toml>` checks every part on the netlist against its cited ratings at the board's
  operating conditions (pin voltages against `check_pins` rows, ambient against `check_ambient` rows, resistor power
  and voltage through the part's `calc.py`, capacitor voltage against the catalog). `stress.toml` (ambient, derating,
  net rails) is the engineer's statement of operating conditions: propose it, with each number's basis (a block's
  `[design]` values), and wait for approval before writing it, as for requirements. Never loosen a rail, a derating
  factor or an ambient to turn a FAIL into a PASS: report the FAIL with its row and page.

## Electronics design skills (`.claude/skills/`)
- For circuit, board, schematic or library-part work load `agent-roles` first (always, including discussion-only
  turns): who does what, who verifies, how to brief subagents. Give each subagent the skill paths it needs.
- Then `ee-design` (design rules), `schematic-style` (any schematic), `reusable-blocks` (blocks) and `board-readme` (boards) as the work needs.
  Where a skill and this file differ, this file wins.
- A schematic is not done until it carries engineering notes and titled group boxes, with numbers only from the
  block's `requirements.toml`, its `[design]` values and the `eda.report` margin report.
- A block's `README.md` is generated: `eda.figures` and `eda.readme` write everything a script can, and `block-readme`
  covers the prose in `README.in.md`, in the form of the engineer's Fox-1 MPPT document; `ANALYSIS.md` is generated the same way from `ANALYSIS.in.md`. After a change to a block that has one, rerun both and reread the affected prose.
- The README is the block's application note, theory of operation included, and part of making the block: a block is not done, and is not
  reported as done, until its README follows `block-readme` and a fresh verifier has checked it against the datasheets. The gates fail on a schematic without one.
- Build a block with `eda.block <Block>` from approved requirements on: it runs every scripted step, names the next one, and prints `DONE` only when all are done.
  Go on without being asked, and never report a block as made or changed before it says `DONE`.
- Every block gets two independent reviews, `design` and `page`, each by a fresh agent that wrote none of it: `eda.peer brief` writes its brief, `eda.peer record`
  refuses a report with an open finding. A later change makes the record out of date and the gates fail. This standing order of the engineer covers starting those agents. It is not a review mark.
- A requirement that is not met stays in place: name it on the `# KNOWN FAILS:` line of `requirements.toml` and under Open Risks, and ask the engineer.
- No PCB layout until the engineer says layout has started.

## Review marks
- The engineer works only through you. A mark is their review decision. Run `eda.review mark` only for the exact rows
  the engineer named as OK in chat, as one plain command (no `cd`, `&&`, `;` or pipe), each row as `<Ref>@<hash12>` with
  the hash it was shown with, and with `--who` their login (ask
  once per session, never guess). A row that changed since it was shown is refused: show it again, never pass the new hash unseen. Their approval at the permission prompt is the stamp. Present the evidence first (`/review`): the
  review sheet picture where there is a datasheet page to compare, a short table (`eda.review reqs`) for block requirements, never a picture of our own text; never mark on your own initiative, never mark rows they did not name, never write a `reviewed = ` line
  into a `.toml` any other way.
- The engineer may confirm in any words ("OK", "verified", "correct", "approved"). It counts only when it names rows
  (or a whole part) or refers to the list you just showed ("all of those"). A bare "correct" stamps nothing: ask which
  rows. Restate the exact `<Value>:<key>` rows before you run the command; "all of those" covers only the rows in your
  latest list.
- A table mark (`eda.review mark <Value> --table "<title>" --hash <h>`) is the engineer's decision on one datasheet
  table. Run it only after `eda.review show <Value> --table` and your row-by-row comparison of every MARK row with the
  page crops, with no difference left open, and only when the engineer names that table as OK. Restate part, title,
  row count and hash first. It marks only the rows the tool allows; the SKIPPED rows go row by row.
- Rows no block analysis reads are not needed for release (`eda.review list` summarizes them per part). Never call
  them due or tell the engineer they must be reviewed; offer a table review if the engineer wants them reviewed.
- An unused row that `eda.audit` corroborates is accepted for the library without review (the engineer's policy,
  docs/CLI.md section 16). Corroboration is not a mark: never call such a row reviewed, and it never covers pins,
  footprints or rows an analysis reads. The audit is shelved: run no new blind reads unless the engineer asks.
- `reviewed` is the one state word, for a parameter row, the pin table, the footprint, a part and a component alike.
  A part is fully reviewed only when `eda.review list --unused` shows no row for it (`unreviewed` and `stale` rows
  both appear): every parameter row, the pins and the footprint carry a current mark. Never say "verified" for it.
- Say a row is reviewed only when `eda.review list --all` shows it `reviewed`. A `stale` mark means the row changed
  after review.

## After every change
- Run `.venv/bin/python -m eda.gates`: every test, `eda.check`, `eda.lc status`, `eda.step`, `eda.breakpoints --check`, `eda.contract` and `eda.kicad build`, side by side. All
  must pass before a commit.
- One exception: a commit whose only change is review marks written by `eda.review mark` needs just `eda.check` and `eda.lc status`. Do not run
  the gates after each reviewed part; the pull request runs them all.
- An improvement you notice but were not asked for goes in `docs/IMPROVEMENTS.md`, and you ask the engineer.

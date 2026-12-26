---
name: block-readme
description: Use when writing, updating or reviewing the README of a circuit block. Covers which circuits it has, what earns a place in the text and what stays out, and the judgment calls a script cannot make.
---

# Block README

The block's application note: how it works, then what an engineer needs to use, program and trust it. A reader who has never seen the
circuit should understand it from this page and the figures. The model is the engineer's own
[Fox-1 Maximum Power Point Tracker document](https://github.com/FaradayRF/Fox-1-MPPT): specifications, a block diagram, then per circuit its figure, how it works
in prose, the governing equation, the same equation with real numbers, and a table of what the parts set. **Open `blocks/HighSideSwitchMonitor/README.in.md` before
writing: it is the example for every block, whatever kind it is.** No other README is a model. About 2500 words, tables included, is
enough for two circuits. Engineering rules: `ee-design`.

The README is part of making the block, not a later step. `eda.block <Block>` drafts it, says what is left, and prints `DONE` only when it has this
form and an independent reviewer has checked it.

## Scripts first (docs/CLI.md, section 13)
1. Name the circuits in `blocks/<Block>/figures/figures.toml`, then `eda.figures <Block>` draws them.
2. `eda.readme new <Block>` writes the drafts `README.in.md` and `ANALYSIS.in.md`: ports, block diagram, figures and parts are filled in from the sheet. Edit only those; the `.md` pages are generated.
3. `eda.readme <Block>` fills in every number. Never type a result: use a `{{name}}`, computed when needed in the block's
   `readme_values.py` by calling `analysis.py` or a part's `calc.py`.

## Which circuits
Count by function, not by group box. A circuit is something the block's user would ask for by name: a switch, a current
measurement, a regulator. A divider, a bootstrap capacitor, a pull-up or a bus connector belongs to the circuit it serves.
Most blocks have one or two.

## The form
`eda.readme` fails without the items marked (script). The others are expected; leave one out only when the block has nothing to say there.
1. One sentence, `{{status}}` (script), then the `Specification` / `Value` and `Port` / `Function` tables (script).
2. `## Theory of Operation` (script: at least 120 words, and a `mermaid` block diagram): what the block is in one plain sentence, the path of the power or signal from
   input to output, then its life in numbered steps: power-up, normal operation, each kind of fault or change, turn-off or recovery.
3. Per circuit: figure, `### How It Works` (script: at least 80 words, and a `math` block with the governing equation and its real numbers), then a `Set by` / `Function` / `Worst case` table (script), then
   what surprises the user.
4. A fault table: each fault, what trips or protects, and what does not.
5. Firmware: a flowchart when order or branching matters, numbered steps, a table per register to write or check.
6. `## Open Risks` (script), ending in **On the first board:** what to measure and the limit it must meet.

## Theory and How It Works
- Explain cause and effect: what each part does, why it is there, and what would go wrong without it. A list of parts explains nothing.
- Read the functional description in each main part's datasheet first (the chapter after the ratings), and write what it says about
  this circuit's configuration. Modes and features the block does not use stay out.
- Name the reason behind each behavior the tables only state: why it is blind at turn-on, why it latches, why a pin must float.
- Give each circuit the one or two equations that govern it, right where the text explains them: symbols first, then real numbers and the result. Derivations,
  corners and models stay in `ANALYSIS.in.md`.
- Edit the drafted block diagram down to the signal and power path: thick arrows for power, dashed for measurements.
- Plain words and short sentences. Explain a term of the trade the first time, in a few words.
- Theory tells the story once. A number or warning in a table is not repeated in it, and the other way round.

## What earns a place elsewhere
Outside the theory, keep a sentence only if removing it could make someone wire, program, lay out or trust the block wrongly:
- the specifications and ports, with what the board must provide;
- per circuit, one table of which part sets which behavior, and its worst case;
- what protects against each fault, and what does not;
- behavior that surprises: blind times, latches, reads with side effects, reverse current, power-up delays;
- firmware steps, where the order matters;
- open risks that could change a decision, and the unmet requirements.

Leave out:
- derivations and secondary equations: they go in `ANALYSIS.in.md` (`docs/BLOCK_ANALYSIS.md` has the format), linked from the README;
- textbook background that does not explain this block, and the history of a value (the basis is in `topology.toml`);
- parts lists, full margin tables, contents;
- a changelog: the script writes it at the end of the page from `eda.lc change`. Do not refer to earlier versions in the text;
- margins that are comfortable, the same fact twice, and any sentence about the document itself.

## Judgment
- Behavior comes from the datasheet, not from memory or a pin name: what is ignored at start-up, what latches and what
  clears it, what a register read changes, whether a scale changes with a range bit.
- Mark a result that rests on a typical curve or a model with **(E)**. Never say a margin covers an effect nobody has
  quantified, and never call an analysis a test.
- Something no requirement covers goes to the engineer as a question. Do not add a requirement or change the design.
- Board dimensions are in mils, copper area in square inches, cable length in feet.
- Lead each point with its conclusion in bold, then at most two sentences of why.

## Before it is done
- Every result the README states is in the `Claims` table of `ANALYSIS.md`, and each equation there is the one `analysis.py` runs.
- Reread it once only to delete.
- Set beside the example, section by section, nothing of the form is missing.
- No TODO or PORT line is left, and each TYPED number has a source.
- Look at the rendered page and figures.
- An independent reviewer checks the page with the brief of `eda.peer brief <Block> page`. The scripts tie the numbers, not the explanations. Fix what it
  finds, have it look again, and `eda.peer record` the clean report before the engineer sees the page.

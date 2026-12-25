---
name: block-readme
description: Use when writing, updating or reviewing the README of a circuit block. Covers which circuits it has, what earns a place in the text and what stays out, and the judgment calls a script cannot make.
---

# Block README

What an engineer needs to use, program and trust the block, and nothing else. **Open `blocks/HighSideSwitchMonitor/README.in.md` before
writing: it is the example for every block, whatever kind it is.** No other README is a model. About 1500 words, tables included, is
enough for two circuits: cut prose to get there, never a table below. Engineering rules: `ee-design`.

## Scripts first (docs/CLI.md, section 13)
1. Name the circuits in `blocks/<Block>/figures/figures.toml`, then `eda.figures <Block>` draws them.
2. `eda.readme new <Block>` writes the drafts `README.in.md` and `ANALYSIS.in.md`. Edit only those; the `.md` pages are generated.
3. `eda.readme <Block>` fills in every number. Never type a result: use a `{{name}}`, computed when needed in the block's
   `readme_values.py` by calling `analysis.py` or a part's `calc.py`.

## Which circuits
Count by function, not by group box. A circuit is something the block's user would ask for by name: a switch, a current
measurement, a regulator. A divider, a bootstrap capacitor, a pull-up or a bus connector belongs to the circuit it serves.
Most blocks have one or two.

## The form
`eda.readme` fails without the items marked (script). The others are expected; leave one out only when the block has nothing to say there.
1. Draft line, then the `Specification` / `Value` and `Port` / `Function` tables (script).
2. Per circuit: figure, then a `Set by` / `Function` / `Worst case` table (script), then what surprises the user.
3. A fault table: each fault, what trips or protects, and what does not.
4. Firmware: a flowchart when order or branching matters, numbered steps, a table per register to write or check.
5. `## Open Risks` (script), ending in **On the first board:** what to measure and the limit it must meet.

## What earns a place
Keep a sentence only if removing it could make someone wire, program, lay out or trust the block wrongly:
- the specifications and ports, with what the board must provide;
- per circuit, one table of which part sets which behavior, and its worst case;
- what protects against each fault, and what does not;
- behavior that surprises: blind times, latches, reads with side effects, reverse current, power-up delays;
- firmware steps, where the order matters;
- open risks that could change a decision, and the unmet requirements.

Leave out:
- equations and derivations: they go in `ANALYSIS.in.md` (`docs/BLOCK_ANALYSIS.md` has the format), linked from the README;
- how a standard circuit works, and the history of a value (the basis is in `topology.toml`);
- parts lists, full margin tables, block diagrams that repeat the schematic, contents, revision history;
- margins that are comfortable, the same fact twice, and any sentence about the document itself.

## Judgment
- Behavior comes from the datasheet, not from memory or a pin name: what is ignored at start-up, what latches and what
  clears it, what a register read changes, whether a scale changes with a range bit.
- Mark a result that rests on a typical curve or a model with **(E)**. Never say a margin covers an effect nobody has
  quantified, and never call an analysis a test.
- Something no requirement covers goes to the engineer as a question. Do not add a requirement or change the design.
- Lead each point with its conclusion in bold, then at most two sentences of why.

## Before it is done
- Every result the README states is in the `Claims` table of `ANALYSIS.md`, and each equation there is the one `analysis.py` runs.
- Reread it once only to delete.
- Set beside the example, section by section, nothing of the form is missing.
- No TODO or PORT line is left, and each TYPED number has a source.
- Look at the rendered page and figures.
- A fresh verifier checks the prose against the datasheets and the block (`agent-roles`). The scripts tie the numbers.

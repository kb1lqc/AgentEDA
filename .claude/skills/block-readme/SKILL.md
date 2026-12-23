---
name: block-readme
description: Use when writing, updating or reviewing the README of a circuit block. Covers what the scripts write, the voice and flow of the prose, how to explain a sub-circuit, and the judgment calls a script cannot make.
---

# Block README

A design document for one block: another engineer can use, debug and question the circuit without its designer. The model
is the engineer's AMSAT Fox-1 MPPT document (linked in `blocks/HighSideSwitchMonitor/README.md`); that block's
`README.in.md` is the worked example. Engineering rules: `ee-design`. Who verifies: `agent-roles`.

## Scripts first
| Step | Command (docs/CLI.md, section 13) |
|---|---|
| Schematic and sub-circuit figures, cropped from the sheet | `eda.figures <Block>` |
| First draft: sections, a figure per group box, port rows, TODO marks | `eda.readme new <Block>` |
| Numbers, contents, caption numbers, parts list, margin table | `eda.readme <Block>` |
| Is everything current? | `eda.readme --check` (in the gates) |

- Edit `README.in.md` only; `README.md` is generated.
- Never type a result. Use `{{design.<key>}}`, `{{margin.<ID>}}` and the like; anything else is computed in the block's
  `readme_values.py` by calling `analysis.py` or a part's `calc.py`. No equation is written there a second time.
- A poor figure means a poor sheet: fix the group boxes by `schematic-style`, never draw a separate picture.

## Judgment: what to write
**Each sub-circuit**, in signal order, one figure each:
1. What it is for, in one or two sentences, before any component is named.
2. How it works, naming the parts by reference designator as the figure shows them.
3. The equation that sets each value, with its datasheet equation number, then the nominal result.
4. What the parts can actually do: the worst-case range, and the requirement on each side of it.
5. The trade: why not larger, why not smaller, what was tried before (`[basis]` in `topology.toml` often says).
6. What goes wrong without it, or the trap for whoever uses it.

**Interactions** get their own section when two circuits share a node or take turns. Follow one fault from start to
finish. This is where a block most often surprises its user, and no table shows it.

**Behavior comes from the datasheet, not from memory or from the pin name.** Read the functional description of each IC
for: what is ignored during start-up, what latches and what clears it, what a register read changes, reset values, and
whether a scale changes with a range bit. Compare each with the firmware notes in `requirements.toml`.

**Risks:** go through every unmet requirement, ASSUMPTION, `OI-` item and out-of-scope line. State the consequence for
the board, not only the item's name. Say who accepted it when that is recorded.

**Least-margin table:** choose the rows that would change a user's decision, not only the smallest numbers.

## Judgment: honesty
- Mark every result that rests on a typical curve or a model with **(E)**. "Will" is for guaranteed limits only.
- Never say a margin covers an effect nobody has quantified. Say it is not quantified.
- No bench data: say so, and list what the first board must measure. Never describe an analysis as a test.
- Each `TYPED` number the script lists is either a constant with a source you can point to, or becomes a `{{name}}`.
- Something the document reveals that no requirement covers goes to the engineer as a question. Write it as a note in the
  README; do not add a requirement or change the design.

## Voice
- Plain and explanatory, for a reader with basic electronics. Full sentences, short paragraphs, active voice.
- Explain why before how much. One idea per paragraph, and a short physical picture where it helps ("a cable is an inductor").
- Define a term once, then keep using that same word. No internal item codes in the running text.
- A callout (`> [!WARNING]`) only for what can damage hardware or silently remove a protection. A few per document.
- Tables for values, prose for reasons. Every figure and table has a caption and is mentioned or directly follows its text.

## Before it is done
- `eda.readme <Block>` shows no TODO and no PORT line, and every TYPED number has been looked at.
- Look at the rendered page and each figure once: equations, diagrams, readable text.
- A fresh verifier checks the prose against the datasheets, `topology.toml` and `requirements.toml`. The numbers need no
  check: the scripts tie them.

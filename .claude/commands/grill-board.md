---
description: Grill a new board's contents and connections, then draw its hierarchical KiCad schematic from blocks - /grill-board <Board> [what it does]
argument-hint: <Board> [what it does, in words]
---

Grill the engineer about a new board: $ARGUMENTS

The result is a `board.toml` in the board's own folder and the KiCad schematic `eda.board` draws from it. Write nothing until the
engineer agrees.

## How to grill

Work in rounds, as `/grill-block` does: ask every question whose prerequisites are settled, numbered, each with a recommended answer
worded so "yes" accepts it; wait; ask the next round.

```
❓ **Q1** - **<title>**: <question, with the choices and what each costs>

➡ <your recommendation, and why>
```

Facts are yours: read them from the blocks' sheets (ports), `topology.toml [design]` and README before you ask. Trust the engineer: ask what
changes the drawing, name a real hazard once, and do not turn it into a rule. Build only what they say; no extras "for later".

## What to settle

1. **Name and home.** The board's name and its folder: its own repository unless they say otherwise.
2. **Blocks.** Which blocks, how many of each, and which are repeated. Counting starts at 0. A block that does not exist is `/grill-block` first.
3. **Power.** Where each supply input comes from, what stays on when another is off, what shares ground. Check that each block's input range covers it.
4. **Connectors.** For every net that leaves the board: the part (in the library, or `/import-part`), the pins, contacts per current.
5. **What each block leaves to the board** (its README and sheet notes: input capacitors, pull-ups, strap pins): who adds it, and when.
6. **Chassis and mounting.** Holes, connector shells, how chassis meets ground.
7. **Processor pins.** Propose them with `eda.board pins`; show the table. Never an enable or a line that can switch a load on a bootloader or debug pin.
8. **Ports left open.** List them; the engineer confirms.

## Ending

Show the agreed list, then on the engineer's word write `<folder>/board.toml` (docs/CLI.md section 20; decisions as its header comment, the engineer's and
your own choices apart) and:

1. `.venv/bin/python -m eda.kicad build`, then `.venv/bin/python -m eda.board draw <folder>`.
2. Export the netlist and run `eda.netcheck <netlist> --lock <folder>/parts.lock`; run `kicad-cli sch erc --severity-all`. Explain every finding.
3. Render the top and repeat sheets, look at them, fix `board.toml` placement and draw again. Only before the engineer has the top sheet: after that it is theirs.
4. Write `README.in.md` and `readme_values.py` (load `block-readme`; docs/CLI.md section 20) and run `.venv/bin/python -m eda.board docs <folder>`: PDF, figures, README. A fresh
   agent that wrote none of it checks the page against the netlist, the blocks and the part rows before the engineer sees it; fix what it finds.
5. Show the picture, the processor pin table, the ports left open and what is left to the engineer.

Tell the engineer: the top sheet is theirs to edit in KiCad; the sheets in `locked/` are not, and an edit there is undone at the next check (their
version is kept in `edited/`). A change to a block is made in AgentEDA. No layout until they say layout has started.

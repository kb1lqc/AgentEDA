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

1. **Name and home.** The board's name and its folder: its own private GitHub repository unless they say otherwise. Their yes to its name covers setting it up and
   pushing to its default branch.
2. **Blocks.** Which blocks, how many of each, and which are repeated. Counting starts at 0. A block that does not exist is `/grill-block` first.
3. **Power.** Where each supply input comes from, what stays on when another is off, what shares ground. Check that each block's input range covers it, and run `.venv/bin/python -m eda.contract <folder>` once `board.toml` exists:
   it adds up every copy's current and compares what each block gives with what the next was analyzed for. Put each EDGE and NOT STATED line to the engineer.
4. **Connectors.** For every net that leaves the board: the part (in the library, or `/import-part`), the pins, contacts per current.
5. **What each block leaves to the board** (its README and sheet notes: input capacitors, pull-ups, strap pins): who adds it, and when.
6. **Chassis and mounting.** Holes (board dimensions in mils), board thickness the connectors need, connector shells, how chassis meets ground.
7. **Processor pins.** Propose them with `eda.board pins`; show the table. Never an enable or a line that can switch a load on a bootloader or debug pin.
8. **Ports left open.** List them; the engineer confirms.

## Ending

Show the agreed list, then on the engineer's word write `<folder>/board.toml` (docs/CLI.md section 20; decisions as its header comment, the engineer's and
your own choices apart) and:

1. `.venv/bin/python -m eda.kicad build`, then `.venv/bin/python -m eda.board draw <folder>`.
2. Export the netlist and run `eda.netcheck <netlist> --lock <folder>/parts.lock`; run `kicad-cli sch erc --severity-all`. Explain every finding.
3. Render the top and repeat sheets, look at them, fix `board.toml` placement and draw again. Only before the engineer has the top sheet: after that it is theirs.
4. Load `board-readme` and follow it to its end: schematic PDF, figures, README, and the recorded independent review. Go on without being asked, until
   `.venv/bin/python -m eda.board check <folder>` prints PASS with no note. Only then is the board done.
5. The repository, a standard step of every board with its own: `.venv/bin/python -m eda.board repo <folder>` and work through what it prints until it says PASS with 0 problems.
   - No GitHub repository yet: in a cloud session offer the new-repository form (`offer_new_repository`), then add it to the session with push access. In a local session create it with
     `gh repo create <owner>/<name> --private --source <folder>` once the engineer has agreed to the name.
   - Commit the board, push it to the default branch, and run `repo` again. It starts the first weekly check: run it once more for the result.
6. Show the picture, the processor pin table, the ports left open and what is left to the engineer.

Tell the engineer: the top sheet is theirs to edit in KiCad; the sheets in `locked/` are not, and an edit there is undone at the next check (their
version is kept in `edited/`). A change to a block is made in AgentEDA. No layout until they say layout has started.

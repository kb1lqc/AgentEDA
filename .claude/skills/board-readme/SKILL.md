---
name: board-readme
description: Use when making, changing or reviewing a board drawn from blocks (eda.board, /grill-board, /check-board), to write or update its README, figures and schematic PDF. Covers the form, what a board page must say that no block page says, units, and the independent review.
---

# Board README

The board's application note, in the form of a block's: load `block-readme` too, its rules for prose, equations and risks hold here. It is part of making the board:
a board is not done, and not reported as done, until `eda.board check <folder>` prints PASS with no note. Example: `README.in.md` of the
[Switch-Card-4Channel](https://github.com/kb1lqc/AgentEDA_Switch-Card-4Channel) repository.

## Steps
1. Name the figures in `[figures]` of `board.toml`: two to four parts of the top sheet, each a function a user would ask for (power, outputs, network).
2. `eda.board docs <folder>` plots the schematic PDF, draws the figures and, the first time, writes the draft `README.in.md`: block table, reference offsets, sections, pin tables.
3. Replace each TODO. Board sums go in `readme_values.py`, from the blocks' numbers and the rows of the board's own parts. Never type a result.
4. `eda.board docs <folder>` again: it renders `README.md` and stops at a TODO, a part the board does not have or a metric board dimension. Check each LOOK line's source. Look at the figures.
5. `eda.peer brief <folder> board`, a fresh agent that wrote none of it, fix what it finds, have it look again, `eda.peer record <folder> <report>`. The engineer's standing order for
   block reviews covers this agent. It is not a review mark.
6. Commit the page, figures, PDF and `peer.toml` in the board's repository, push, and run `eda.board repo <folder>`: it must print 0 problems.

After the engineer edits the schematic: `docs` again, reread the prose the change touches, then step 5 for the change.

## Units
Board dimensions are in mils: thickness, trace width and length, spacing, holes. Copper area is in square inches, cable length in feet. A `component.toml` row keeps the unit its
datasheet prints, and the inch column when it prints both; `readme_values.py` converts it. When only millimetres are printed, round a minimum up and a maximum down.

## What a board page says that no block page does
Do not explain a block again: link to its page with `{{agenteda}}`. Read every block's ports, "what the board must provide", firmware and Open Risks, and carry over what applies here.
- **Supplies in every order.** Each one arriving, missing, dipping and returning alone: what stays on, what turns on by itself, what firmware can still see.
- **Shared current.** The sum of all copies through each connector, at the design current and just below every trip, against the rating with its conditions.
- **Return and shield paths.** Where grounds meet, and which second path would put load current through a thin wire or the chassis connection.
- **Connectors.** Pin table, orientation, which are alike and can be swapped, live plugging at the input and at each output, reversed polarity, the board thickness they need.
- **What a block assumed** that this board changes: cable, source, cooling, wiring load. Take each block's near edges from its `BREAKPOINTS.md`: does this board stay inside them? Every line of `eda.contract <folder>` that is not OK belongs on the page.
- **Processor pins**, why these, and how firmware is loaded on this board.
- **What the engineer decided against** (fuse, reverse protection) and what then happens in that fault.
- **Firmware steps that only the board needs,** such as limiting the total current.
- **First-board tests that would fail if the thing were broken.** An output at 0 V with no bus proves nothing. The full-load test
  measures every part that heats the board, against its block's limit.

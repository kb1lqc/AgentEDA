---
name: reusable-blocks
description: Use when creating, changing or reviewing a circuit block, or using blocks on a board. Covers ports, naming, revisions, per-instance analysis, equations and sheet reuse.
---

# Reusable circuit blocks

A block is to a board what a library part is to a block: a revisioned, analysed, reviewed unit used unchanged.
Engineering rules: `ee-design`. Drawing rules: `schematic-style`. The files of a block and the approval order are in
`CLAUDE.md` (Analysis); scope a new block with `/grill-block`, an existing one with `/grill-block-review`.

## Rules
- A block has role-named ports, all support parts inside (sense element, decoupling, terminations, DNP-selectable
  pull-ups), and its design intent in `topology.toml` (`[role.*]`, `[[connect]]`, `[design]` with `[basis]`).
- Topology is fixed: `[design]` changes values and DNP only. A different topology is a different block.
- Name the block after its limits (`INA229HighSideMonitor`, not `INA229Monitor`).
- Reuse the port names of the existing blocks before inventing one (`PGOOD_N`, `ALERT_N`: `schematic-style`, Names).
- Each block owns a worst-case analysis that any board runs with its own values
  (`eda.report <Block> --design <key>=<value>`), and a reference sheet arranged once, with notes true for every instance.
- The analysis method and its write-up (`ANALYSIS.md`) are the same for every block: `docs/BLOCK_ANALYSIS.md`.
- What a block gives and needs at a port another block uses stands in `contract.toml`, by `[design]` key. Blocks that each pass alone can still fail together: `eda.contract` compares them.
- Instance numbers go on the parent sheet (DESIGN VALUES box), never in the reference sheet.
- Never re-arrange a block's internals on a board. Fix the reference sheet in `blocks/<Block>/`, revise it
  (`eda.lc revise`), then update the boards that use it (`eda.lc where-used`).
- A block has a version (`eda.lc`, 1.3 is the third change of revision 1) and a changelog in its README; a board's lock file names the versions it uses.
- A board uses a named block revision, and its analysis is of that same revision; change both together.
- Equations come first: a result a block reports is a pure function, never inline math. Part equations are called from
  the part's `calc.py`; a block's own equation is a function in its `analysis.py`. When a second block needs it, move it
  to a shared home instead of copying it.
- A design selection (a value found by search) is a `[design]` value whose `[basis]` says how it was chosen.
- The board's top sheet is a block diagram; see `schematic-style`. Its README is part of the board; see `board-readme`.

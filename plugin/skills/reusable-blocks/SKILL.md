---
name: reusable-blocks
description: Use when creating a circuit block, restructuring the blocks repository, or using blocks on a board: ports, versioning, per-instance analysis, equations, sheet reuse.
---

# Reusable circuit blocks

A block is to a board what a library part is to a block: a versioned, analysed, reviewed unit pulled in by URL and pinned version, used unchanged. Engineering rules: `ee-design`. Drawing rules: `schematic-style`. Package layout, standard ports, versioning, per-instance analysis, stamping and the new-block checklist: `docs/spec/blocks.md` in the AgentEDA-Blocks repository. Mark any toolchain behaviour as "verify first" until a throwaway build confirms it for the current `pcb` version.

## Rules
- A block is a Zener module with role-named ports, all support parts inside (sense element, decoupling, terminations, DNP-selectable pull-ups), and design-intent configs (values, tolerances, DNP, `ambient`, `derate`).
- Topology is fixed: configs change values and DNP only. A different topology is a different block.
- Name the block after its limits (`INA229HighSideMonitor`, not `INA229Monitor`).
- Reuse the standard port names before inventing one; record each new standard name in `blocks.md`.
- Each block owns a worst-case analysis that any board runs with its own instance configs, and a reference schematic sheet arranged once, with notes true for every instance.
- Instance numbers go on the parent sheet (DESIGN VALUES box), never in the reference sheet.
- Never re-arrange a block's internals on a board. Fix the reference sheet in the blocks repository, release, re-stamp.
- Pin each block by tag; pin its analysis to the same tag and bump both together.
- Rename a repository named for one part before any board imports from it: the repository path is part of every import URL and tag.
- Equations come first: a result a block reports or judges is a registered pure function with a record, never inline math. Library equations are called from the library; a block's own equation lives in `blocks/<Block>/equations.py` + `equations.toml` (a second block needing it promotes it to a topic). Per equation: `equations.py find`, write the function, `equations.py new <id>`, fill, `lint`, `check`; procedure `docs/briefs/equations.md` in the library.
- Each reported number is recorded as a case through `analysis/_eq.py` in the blocks repo (`case(<id>, args, result, key)`); a design selection (a value found by search) is declared `[[not_equation]]` with `key` and `reason`. Inline arithmetic that reaches a reported number is the baseline to remove, not to extend.
- The board's top sheet is a block diagram; see `schematic-style`.

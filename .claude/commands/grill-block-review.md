---
description: Grill an existing block's requirements, scope, bounds and reusability - /grill-block-review <Block>
argument-hint: <Block>
---

Grill the engineer about an existing block: $ARGUMENTS

`/review` checks that each stored row matches its source. This checks that the **block** is right: its requirements
still make sense, it is scoped (a clear boundary, nothing creeping in), bounded (every input has a range, every
requirement a stated worst corner), complete (no failure mode of its parts left out), reusable (not tied to one
board) and buildable (parts that can be bought for the product's life, assembled and tested). The output is an agreed list of changes; nothing is edited until the engineer approves it.

## Facts first (yours, not the engineer's)

Finding facts is your job, never the engineer's. Before the first round, dispatch a subagent with a fresh context
window to read and run these and return the findings below (later rounds dispatch a fresh one for each new fact a
frontier question needs):
- `blocks/<Block>/topology.toml`, `requirements.toml`, `analysis.py` and `test_<Block>.py`.
- `.venv/bin/python -m eda.report <Block>` and `out/report/<Block>.md`: margins, the inputs that move them.
- `.venv/bin/python -m eda.review list --block <Block>`: unreviewed requirements and rows.
- `.venv/bin/python -m eda.lc status` and `eda.lc where-used` for the block's parts (what a change would touch).
- `.venv/bin/python -m eda.coverage <Block>`: every rating row of the block's parts and what checks it.
- Supply and manufacturing facts per role: manufacturer, package and temperature grade from `[part]`, `eda.lc
  where-used`, and the manufacturer's lifecycle status with distributor stock and lead time (a dated snapshot with
  its source; quoted, never stored as a row).
- A second board: pick the `[design]` values another user of this block would plausibly have (the other end of each
  range, a higher bus, a hotter ambient, a longer cable) and run `.venv/bin/python -m eda.report <Block> --design
  <key>=<value> ...` for each. It runs on a temporary copy and writes nothing.

From these, build the findings list the rounds work through:
- **Bounds**: `[design]` inputs with a single value where the block's statements claim a range; requirements whose
  statement names no corner (temperature, bus voltage, tolerance) or that the analysis evaluates at fewer corners
  than the statement says.
- **Traceability**: limits that are bare numbers with no basis; `[design]` keys with a weak basis ("placeholder",
  "not known"); requirements that read a typical row as a limit; ESTIMATE and ASSUMPTION tags.
- **Health**: FAIL requirements, margins at or near zero, open items (`OI-*`) and how long they have been open,
  requirements that cannot fail (limit and value from the same row, or margin far beyond anything that moves it).
- **Breaking points**: the open questions of `eda.breakpoints <Block>`, the `All at once` factor in `BREAKPOINTS.md`, and each `[design]` number nobody guarantees
  whose basis does not say ASSUMPTION or ESTIMATE. `eda.contract`: every line that is not OK. `eda.second status <Block>`: each open difference.
- **Coverage**: every OPEN line of `eda.coverage` (a rating nothing checks), and every `read` line that is a rating
  the analysis only uses as an input (confirm it is compared against). Then the part failure walk (each role open,
  shorted, at each tolerance end) and the failure-mode checklist in `/grill-block` (`.claude/commands/grill-block.md`)
  against how each role's part is used in `topology.toml`; list each hazard with no requirement and no exclusion.
- **Scope**: requirements about things outside the block's ports (a connector, the load, a controller), and
  `[design]` values that describe one board (a bench voltage, one board's copper, one cable) rather than the block.
- **Reuse**: the second-board runs. Each requirement that fails there shows where the block is tied to one board:
  either the block's stated envelope should exclude that board (say so in the requirement), or the design should
  change to cover it. Also what the analysis would silently not prove on another board (a constant in `analysis.py`,
  a statement that names one board).

- **Supply and manufacturing**: walk the supply and manufacturing checklist in `/grill-block` for each role:
  single-source parts with no alternate (and which requirements an alternate would need re-proved), NRND or
  last-time-buy parts, long lead times, grade below what the envelope needs, assembly risks (exposed-pad voiding
  against the thermal copper assumption, MLCC flex cracking, residue leakage on high-impedance nodes) and how each
  requirement is tested in production.

## How to grill

Work the findings as a **design tree** in **rounds**. The **frontier** is every decision whose prerequisites are
settled: the questions you can ask now without guessing at answers you have not heard. Ask the whole frontier in one
round, most consequential first (a FAIL, a missing hazard, an unbounded input before wording). Number each and give
your recommended answer, worded so "yes" accepts it. Then wait for the answers before the next round:

```
❓ **Q1** - **<title>**: <the finding, with its evidence: req id, `<Value>:<key>` row and page, margin as printed>

➡ <your recommendation: keep, change (to what), add, drop, move out of scope (to whom), or accept as a risk>
```

Quote margins and numbers only as `eda.report` (or a subagent's `eda.wca` run) printed them; never compute in prose.
Back every recommendation that rests on a number with that output. A question whose answer
depends on another question still open this round belongs to a later round. Each round of answers reshapes the
tree: recompute the frontier and ask the next round.

Questions to ask of every requirement (group them; do not ask one round per requirement). First: without it, does the user fail their need?
If not, it is a check (a part within its own rating or a datasheet's design guidance, `kind = "check"`) or a specification (what the design
turns out to be, `kind = "spec"`, docs/BLOCK_ANALYSIS.md, Method 1): propose moving it, since only requirements take review marks.
- Does it still serve the block's function, or is it a leftover of one board or an old design choice?
- Is its limit the right kind: a part's rating row, a named `design:` key, or a number with a stated basis?
- Is the corner the worst one, and does the analysis check the corner the statement names?
- Is every fitted part that affects the result counted, in the minimum as in the maximum? Leaving one out "on the safe side" is a finding.
- Would it still hold, unchanged, on another board in the block's stated envelope?

## Ending

The session is done when the frontier is empty. Then show the agreed changes as one list:
- requirements to add, change (old and new statement / limit), drop or move out of scope;
- `[design]` values to turn into ranges or parameters, with their basis;
- `[coverage]` exclusions to add (rating row, why, owner);
- supply and manufacturing changes: alternates to import, parts to replace, assembly or test notes;
- accepted risks and open items (`OI-<name>`), each with its owner;
- what each change does to review and lifecycle: an edited requirement or row loses its mark (`stale`), and a
  frozen block needs `eda.lc revise` first.

Ask whether this is the shared understanding. Only on the engineer's approval edit `requirements.toml`,
`topology.toml` and `analysis.py`, then run `eda.report <Block>`, `eda.coverage <Block>` and the "After every change"
gates and quote the new margins and coverage line. The change makes the independent reviews out of date: run `eda.block <Block>` and do what it names until it prints `DONE`. Never loosen a limit, a corner or a derating to turn a FAIL into a PASS without the engineer naming that
change; an answer in a grill is not a review mark, and reviewed requirements are stamped only through `/review`.

---
description: Grill a new block's scope and requirements before anything is written - /grill-block <Block> [what it does]
argument-hint: <Block> [what it does, in words]
---

Grill the engineer about a new block: $ARGUMENTS

The goal is a block that is **scoped** (a stated boundary, and a stated list of what it does not do), **bounded**
(every input has a min and a max, every requirement names its worst corner), **reusable** (board-specific numbers
are parameters, not baked in), **complete** (no failure mode of the parts it uses is left silently out) and
**buildable** (its parts can be bought for the life of the product and assembled and tested without surprises). The
output is a proposal for `requirements.toml` and `topology.toml [design]`; nothing is written until the engineer
approves it (CLAUDE.md, Analysis).

## How to grill

Interview the engineer until you share one understanding. Map it as a **design tree**: each decision branches into
the decisions that hang off it. Work in **rounds**. The **frontier** is every decision whose prerequisites are
settled: the questions you can ask now without guessing at answers you have not heard. Ask the whole frontier in one
round; number each question and give your recommended answer, worded so "yes" accepts it. Then wait for the
answers before the next round:

```
❓ **Q1** - **<title>**: <question, with the choices and what each costs>

➡ <your recommendation, and why>
```

Each round of answers reshapes the tree: settled decisions push the frontier outward and unblock the questions that
hung off them. A question that depends on another question still open this round belongs to a later round, not
this one. Recompute the frontier and ask the next round.

**Facts are yours; decisions are the engineer's.** Never ask the engineer something the repository answers: which
parts are in the library (`parts/`), which rows a part has and with what conditions (`component.toml`), what other
blocks already do (`blocks/*/`), what `eda.review list` or `eda.lc status` says. When a frontier question needs such a fact,
dispatch a subagent with a fresh context window to find it, and give the engineer its answer. Quote rows as `<Value>:<key>` with their page. A number the datasheet does
not give is an open item, never an estimate you make up.

## Let the numbers answer

A circuit can be checked before it is built: every part has cited ratings, and the worst-case code runs on a draft.
Use that instead of opinion. Each of these is a fact a subagent finds and brings back; the decision stays with the
engineer.

- **Rating coverage.** As soon as the parts are known, write a draft `topology.toml` (just the `[role.*]` tables) in
  the scratchpad and run `.venv/bin/python -m eda.coverage <that folder>`. It lists every absolute maximum, operating
  and SOA row of those parts; at the start every one is `OPEN` or left to the board `stress` check. Each OPEN line is
  a question for branch 5: a requirement that reads it, or an exclusion with its reason and owner (it goes in
  `topology.toml [coverage]` once agreed). A row's printed `unchecked` note says what the library already thinks.
- **Numbers behind each recommendation.** When a recommendation rests on a number (a ramp time against SOA, a
  dissipation against Tj, a divider against pin leakage), have the subagent compute it with `eda.wca` and the parts'
  rows and `calc.py`, and quote its printed output under the ➡. Say ESTIMATE when it reads typical curves. Saying
  "yes" then accepts a checked number.
- **Second board.** Once the envelope and parameters are settled, propose a second, different use of the block
  (another bus voltage, load, ambient or cable) and ask whether the block should cover it. What it should cover
  becomes the `[design]` range; once the analysis exists, `eda.report <Block> --design <key>=<value>` runs it there.
- **Part failure walk.** For each role: what happens with the part open, shorted, and at each end of its tolerance?
  Each outcome is a requirement, an accepted risk, or someone else's (a fuse upstream, the board's input block).
  This catches what a ratings list does not: the circuit's own failure paths.

- **Ask for the edge, not the value.** Where nobody can know a number yet (stray capacitance, a loop's speed, a cable, a thermal path), do not ask what it is: people
  answer with a plausible number, and it then looks like a fact. Have the subagent work out the value at which the design would fail, and ask whether the real one can get there:
  "can the clock wiring exceed 9 pF?" The value goes into `[design]` with ASSUMPTION or ESTIMATE in its `[basis]`, so that `eda.breakpoints` keeps asking when the design changes.
- **What the neighbours count on.** For each port another block uses, say what this one gives or needs there (`contract.toml`), and run `eda.contract` once the block exists: what
  this block allows itself has to be what the next one was analyzed for.

## The tree to cover

These are the branches of the tree. The numbering shows what usually hangs off what (the envelope before reuse,
the parts before their failure modes), but the frontier is whatever is unblocked, not this list's order. Skip a
branch only when an answer closes it, and say so.

1. **Function and boundary.** What the block does in one sentence. Its ports: each net that crosses the boundary
   (power in, power out, signals, ground), with direction. What sits outside it: the source, the load, the
   controller. Anything that would need a second sentence is a candidate for another block.
2. **Out of scope.** Propose an explicit list of what the block will not do (reverse polarity, ESD at a connector,
   load-side transients, telemetry ...). Each item is either out (the board or another block owns it, and the
   requirement statement says so) or in (it gets a requirement). Push back on additions that do not serve the
   one-sentence function: that is scope creep; offer it as a separate block.
3. **Operating envelope.** For every port and environment input: min, nominal, max, and the basis of each number
   (`DESIGN CHOICE`, a standard, a system spec). Ambient is the local board temperature at the part. Transients and
   fault conditions the block must survive (not just operate through): which, how long, how often.
4. **Reuse.** For each number in the envelope: is it a property of this block (fixed) or of the board it lands on
   (a `[design]` parameter with a range the block is proven over)? Prefer proving the block over a range
   (`vbus_lo_v`..`vbus_hi_v`, a lead-inductance sweep) to proving it at one board's point. Flag every value that
   would make the block useful to only one board, and every requirement whose limit is a board's number rather than a
   part's rating (`<Value>:<key>.max`) or a named `design:` key.
5. **Parts and their failure modes.** For each part the block will use (in the library or to import): every OPEN
   line of the coverage run, the part failure walk, and the checklist below for the way the circuit uses it. For each
   hit agree: a requirement, an accepted risk (named, with why), or out of scope (with who owns it). This is where
   unexpected limits are caught.
6. **Requirements.** For each: id, statement naming the corner it is checked at, limit (a number, a library row, or
   `design:<key>`), unit, and which rows the analysis will read. Mark every one that needs an ESTIMATE (typical
   curves, an assumed thermal path) or an ASSUMPTION, and every row that is missing (an open item `OI-<name>`).
   One requirement per limit; no requirement that cannot fail. The best requirement is no requirement. Ask of every candidate: without
   it, does the user fail their need? Only then is it a requirement. A part within its own datasheet rating or a datasheet's design guidance
   is a check (`kind = "check"`); what the design turns out to be is a specification (`kind = "spec"`), settled after the design, never
   asked for up front (docs/BLOCK_ANALYSIS.md, Method 1). Propose the three lists apart; only requirements take review marks.
7. **Supply chain and manufacturing.** For each role, walk the supply and manufacturing checklist below. A risk
   that moves a number becomes a `[design]` value a requirement reads (board leakage from flux residue on a divider,
   thermal-pad voiding on RthJA), so it is checked like any other; the rest is a decision (a second source, a
   package change) or an accepted risk with an owner.
8. **What review will need.** Which part rows each requirement reads, which are not yet reviewed (`eda.review list
   --block` once the block exists; until then `eda.review list --all` for the parts), and which parts must be
   imported first (`/import-part`).

### Failure-mode checklist (by how a part is used)

- **MOSFET in its linear region** (soft start, inrush limiting, hot swap, current limit, linear regulation): SOA at
  the real pulse width and case temperature (SOA curves are at TC 25 degC; derate), transient Tj through Zth, the
  worst case of capacitive vs resistive vs constant-current load, the highest bus voltage, and a start into a short.
- **MOSFET as a switch**: Rds(on) at the real VGS and hot Tj, gate drive margin over VGS(th) max, VGS abs max,
  avalanche energy and clamp voltage at turn-off through stray or load inductance, body-diode conduction, pulsed ID
  during a fault before the trip.
- **Any part on a bus pin**: every pin voltage against its abs max and recommended range at the bus max, during
  transients, and during turn-off overshoot; sequencing (a pin powered before its supply).
- **Current sense / shunts**: power and element temperature at the design current and the highest non-tripping
  current, self-heating on R, Kelvin connection, the sense input common-mode range.
- **Dividers and high-impedance nodes**: pin leakage against divider current, resistor tolerance plus TCR plus
  solder-heat and drift, threshold hysteresis.
- **Capacitors**: DC-bias loss (X7R/X5R), temperature, tolerance, aging; rated voltage at bus max; ripple current.
- **Thermal**: each dissipating part's Tj at ambient max, with the copper the thermal resistance assumes; a 25 degC-only
  row used across temperature gets its tempco, or is listed as a risk.
- **Faults and protection**: what trips, the worst-case trip point and time, what the parts see until then, latch or
  retry, and what happens on repeated retries (cumulative heating).
- **Start-up, shut-down and loss of power**: undefined states, back-feed from the load, slew limits.
- **Digital and interface pins**: logic thresholds across supply tolerance, drive strength into the load, rise time.

### Supply and manufacturing checklist (by role)

Facts here come from the library (`[part]` manufacturer, package, temp_grade, datasheet date; `eda.lc where-used`
for parts other blocks already use) and, through a subagent, from the manufacturer's product page and distributors.
Status, stock and lead time are a dated snapshot with their source: quote them in the round, never store them as a
datasheet row.

- **Sourcing**: single source (a unique pinout, a special part such as a linear-mode FET) or commodity (1 % 0603
  resistors, C0G capacitors). For a single-source part: is there a pin-compatible alternate, and which requirements
  would need re-proof with it (those reading part-specific curves: SOA, Zth, thresholds)? An alternate is a part
  import and an analysis run, not a note.
- **Lifecycle**: the manufacturer's status (active, NRND, last-time buy, obsolete), the datasheet's age, and whether
  the part family is new (first-revision errata) or old (EOL risk).
- **Availability**: stock and lead time at the main distributors, reel and minimum order quantity against the
  expected volume.
- **Grade**: automotive (AEC-Q100 / Q200) or industrial grade where the block's envelope or market needs it; the
  part's temperature grade against the block's ambient range.
- **Reuse across the library**: a part already in the library (and Released) or a value another block uses, over a
  new line on the BOM.
- **Package and assembly**: leadless parts with an exposed pad (DFN, QFN, TDSON) need X-ray for voids, and voiding
  raises RthJA (tie it to the thermal requirements' copper assumption); fine pitch; 0201 and smaller; tall or heavy
  parts; anything through-hole.
- **Soldering**: MSL and bake, the reflow peak against the part's soldering rows, solder-heat shift (resistors:
  `perf_soldering_heat`), tombstoning on small passives, stencil design for exposed pads.
- **Mechanical stress**: MLCC flex cracking (1206 and larger, near board edges, connectors or screw holes: soft
  termination or placement), heavy parts and vibration.
- **Cleanliness and coating**: high-impedance nodes (large dividers, sense lines) against flux residue and humidity
  leakage; whether conformal coating is assumed.
- **Test and inspection**: how each requirement is verified in production (test points, ICT or flying probe access,
  a functional test), and orientation marking for polarized parts.

## Ending

The session is done when the frontier is empty: every branch visited, every fact looked up, nothing silently
assumed. Then show, in this order:

1. The one-sentence function, the ports, and the out-of-scope list (each with its owner).
2. The `[design]` table: key, value or range, basis; parameters marked as such.
3. The proposed `requirements.toml` rows (id, statement, limit, unit), with ESTIMATE / ASSUMPTION flags: requirements first, then the
   checks (`kind = "check"`) and specifications (`kind = "spec"`).
4. The `[coverage]` exclusions (each rating row nothing will check, with why and who owns it).
5. Supply and manufacturing: per role, single or multiple source, alternates to import, lifecycle and availability
   snapshot (dated, with source), assembly and test notes.
6. Open items (`OI-<name>`: missing rows, parts to import) and accepted risks.

Ask whether this is the shared understanding. Only on the engineer's approval write `blocks/<Block>/requirements.toml`
(the scope, out-of-scope list and the supply and manufacturing decisions as its header comment) and `topology.toml` (`[role.*]`, `[design]`, `[basis]`,
`[coverage]`; each resistor or capacitor role with its `design = {...}` keys, checked by `eda.roles`); `analysis.py`, its test and the schematic sheet come after. Go straight on, without being asked: run
`eda.block <Block>`, do the step it names, and run it again until it prints `DONE`, then the "After every change" gates. That includes both independent reviews
(`eda.peer`) and the README, the block's application note (load `block-readme`). Stop early only for a question that is the engineer's. Nothing said in a
grill is a review mark: requirements end `unreviewed`, and `/review` stamps them.

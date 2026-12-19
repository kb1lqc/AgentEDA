---
description: Grill a new block's scope and requirements before anything is written - /grill-block <Block> [what it does]
argument-hint: <Block> [what it does, in words]
---

Grill the engineer about a new block: $ARGUMENTS

The goal is a block that is **scoped** (a stated boundary, and a stated list of what it does not do), **bounded**
(every input has a min and a max, every requirement names its worst corner), **reusable** (board-specific numbers
are parameters, not baked in) and **complete** (no failure mode of the parts it uses is left silently out). The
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
5. **Parts and their failure modes.** For each part the block will use (in the library or to import), walk the
   checklist below for the way the circuit uses it, and for each hit agree: a requirement, an accepted risk (named,
   with why), or out of scope (with who owns it). This is where unexpected limits are caught.
6. **Requirements.** For each: id, statement naming the corner it is checked at, limit (a number, a library row, or
   `design:<key>`), unit, and which rows the analysis will read. Mark every one that needs an ESTIMATE (typical
   curves, an assumed thermal path) or an ASSUMPTION, and every row that is missing (an open item `OI-<name>`).
   One requirement per limit; no requirement that cannot fail.
7. **What review will need.** Which part rows each requirement reads, which are not yet reviewed (`eda.review list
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

## Ending

The session is done when the frontier is empty: every branch visited, every fact looked up, nothing silently
assumed. Then show, in this order:

1. The one-sentence function, the ports, and the out-of-scope list (each with its owner).
2. The `[design]` table: key, value or range, basis; parameters marked as such.
3. The proposed `requirements.toml` rows (id, statement, limit, unit), with ESTIMATE / ASSUMPTION flags.
4. Open items (`OI-<name>`: missing rows, parts to import) and accepted risks.

Ask whether this is the shared understanding. Only on the engineer's approval write `blocks/<Block>/requirements.toml`
(the scope and out-of-scope list as its header comment) and `topology.toml` (`[role.*]`, `[design]`, `[basis]`);
`analysis.py`, its test and the schematic sheet come after, then the "After every change" gates. Nothing said in a
grill is a review mark: requirements end `unreviewed`, and `/review` stamps them.

# Worst-case analysis of a block: the standard method

Every block is analyzed this way and written up in this format. `blocks/HighSideSwitchMonitor/` is the example. Commands and APIs are in
[CLI.md](CLI.md), sections 6 and 13.

## Method

1. **Requirements first, and brutal.** The best requirement is no requirement. A row is a requirement only if, without it, the block's
   user fails their need: the processor resets, the board does not start on its lowest bus, the load cannot get its current, the reading
   is too wrong to use. Each has one limit and names the condition it is judged at. Every row of `requirements.toml` is one of three kinds:
   - a **requirement** (no `kind`): a need the user fails without. The engineer reviews each one (`/review`), and a block is released only
     when all are reviewed. Expect a handful per block, not dozens.
   - a **check** (`kind = "check"`): a part held within its own datasheet rating (a peak voltage, a current limit, a junction temperature) or
     a datasheet's design guidance (the capacitance the regulator asks for). The design must hold it, but it is no promise to the user.
   - a **specification** (`kind = "spec"`): what the finished design turns out to be (current drawn, deviation in the largest load step),
     good to know once the design is done, and published for the user. A requirement that another requirement already covers is one.

   Checks and specifications are analyzed, reported and gated exactly like requirements, and a FAIL stops the gates the same way, but they
   take no review mark: the rows they read are reviewed in their parts. The All Requirements table of `ANALYSIS.md` lists every row with its
   kind and marks each that rests on an ESTIMATE or ASSUMPTION **(E)**, so the engineer still sees it. The engineer approves which row is which before any analysis is written.
2. **Inputs have a minimum and a maximum.** Part data comes from cited datasheet rows, through `eda.part`. Everything else is a `[design]` value in
   `topology.toml` with its `[basis]`. Include tolerance, temperature, supply range, soldering shift and pin leakage. A typical value is never
   a bound. Count every fitted part that affects the result, in the minimum as in the maximum: do not leave one out because that is on the safe side.
3. **One function per requirement or check.** `req_<id>()` in `analysis.py` returns the margin to the limit. Zero or more passes.
4. **Every corner.** Pass the inputs to `eda.wca`, which tries every combination of minimum and maximum. If the result can peak between them, add
   interior points with `samples=N`. Never add errors as root-sum-square.
5. **Models only where no equation fits**, such as a short circuit through cables. The function then runs its own cases:
   - sweep every uncertain input, including the low end (no load, no capacitance) and values in between;
   - run every combination, or show that the ones left out are not worse;
   - give each model a closed-form hand check.
6. **Label estimates.** A result that uses a typical curve, an assumed value or a simplified model has `ESTIMATE` in its requirement statement or
   in the function's docstring. The pages show it as **(E)**.
7. **Close the gaps.** `eda.coverage` must show no open rating row, and `eda.report` every requirement met, or named on the `# KNOWN FAILS:` line of `requirements.toml` and in the README.
8. **Find where it breaks.** A margin holds only if the assumptions do. `eda.breakpoints` moves each number that nobody guarantees until a requirement fails, and the engineer judges
   whether the real value can get there (`/challenge`). So every such number says ASSUMPTION or ESTIMATE in its `[basis]`; typical-only datasheet rows are found by script. Never hide one in `analysis.py`.
9. **Say what the ports promise.** `contract.toml` names what the block gives and needs at each port another block uses; `eda.contract` compares them.
10. **Analyze it twice.** (On HighSideSwitchMonitor this found a requirement that failed, after two reviews and 58 passing margins: a cable short had been judged at the highest bus only, and is worst at the lowest.) When fix after fix still leaves a case that fails, ask whether the requirement is needed: there it was not. A fresh agent derives every margin again from the requirements and datasheets without seeing the first analysis (`eda.second`). Where the two differ, one is wrong: find out which.
11. **A failed requirement stays failed** until the design changes or the engineer changes the requirement.

## Documents

| File | Holds | Written by |
|---|---|---|
| `README.md` | The application note: how the block works, and what its user needs, with results only | generated from `README.in.md` |
| `ANALYSIS.md` | The math behind each result | generated from `ANALYSIS.in.md` |
| `BREAKPOINTS.md` | How far off each assumption may be, what fails beyond it, and the engineer's answers (`judgement.toml`) | `eda.breakpoints` |
| `contract.toml` | What the ports give and need, by `[design]` key | hand |
| `second.toml` | The second analysis against the first | `eda.second` |
| `out/report/<Block>.md` | Every margin and the inputs that move it | `eda.report` |

`eda.readme new <Block>` writes both templates in the right format. `eda.readme <Block>` fills in every number. Never type a result.

## Format of ANALYSIS.md

1. **Introduction**: standard text, the same in every block.
2. **`## Claims`**: each result the README quotes, its value, and a link to its math.
3. **One `##` section per topic.** Each has, in this order:
   - `**Requirements:**` and the requirement ids it covers, or `none, <why>`;
   - one sentence on what is asked;
   - the equation in a `math` block, then the same equation with numbers and the result;
   - which corner or case is worst;
   - for a model: its equations, what was swept, and the hand check.
4. **`## All Requirements`**: `{{requirements}}`, which becomes a table of every requirement with its limit, margin, method and math section. A
   simple comparison needs no section: its row links to `analysis.py`. Its Kind column says requirement, check or spec, in that order.

**Hand checks** are listed in the block's `readme_values.py`:

```python
HAND_CHECKS = (("h_i_far", "cab0_i", 0.03),)  # closed form, analysis result, relative tolerance
```

## What the scripts enforce

`eda.readme`, and with it the gates, fails when:

- a block has a schematic but no README, or the README lacks a standard table or section, theory of operation included (docs/CLI.md section 13);
- a block has a README but no `ANALYSIS.md`, or the README does not link to it;
- a section has no `**Requirements:**` line, or names a requirement that does not exist;
- the `Claims` or `All Requirements` section is missing;
- a hand check and its analysis result differ by more than the stated tolerance;
- a page is not what the current analysis gives, or a link goes nowhere.

They cannot tell whether an equation in the text is the one the code runs, or whether every README claim is in the table. Whoever writes the page
checks both, and an independent reviewer checks them again (`eda.peer`). The gates fail without a current record of that review.

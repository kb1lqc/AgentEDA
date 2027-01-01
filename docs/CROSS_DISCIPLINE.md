# Proposal: every discipline sees its own edges

**Status: paused 2027-01-01, not approved, nothing built.** Written down so that it is not lost. Based on commit `03cd902`.

**Goal (the engineer, 2026-12-31).** AgentEDA challenges assumptions across firmware, harness, mechanical and layout, not only electronics. Each discipline sees the
edges it controls, in its own terms. When one side changes something, everyone it affects is told what broke and why. Lean: extend what exists, few requirements, no fluff. It comes before "drag past the wall" in `/trade`.

**Idea.** The analysis already knows where a block breaks. What is missing is who controls each number, and asking them.

## What changes

| Part | How |
|---|---|
| 1. Owners | A table in `topology.toml` names an owner (electronics, firmware, harness, mechanical, layout, system) for each number someone outside the block controls. A gate fails when one is missing |
| 2. Both ends | The same table gives a range by naming existing keys. `eda.breakpoints` runs both ends and lists any number judged at one end only |
| 3. Contracts | `contract.toml` also covers firmware (deadlines, register settings, start order), harness (gauge, length, inductance), mechanical and layout (board temperature, airflow, copper), still without numbers of its own |
| 4. Questions | `/challenge <Block> <owner>` asks only that owner's questions, in their words, with the edge and what fails there. It never asks for a value nobody can know |
| 5. Pages | One generated page per discipline: what we count on, how close the edge is, what breaks past it. Five minutes to read |
| 6. Ripple | A moved edge already reopens its question. It also names the owners affected |
| 7. Skeptical review | A third `eda.peer` scope: what would a reasonable harness, firmware or mechanical engineer do that breaks this? Which requirement, if dropped, removes the most problems? |

## Blind spots to fix first

- **Conditions on datasheet rows.** Q1's 50 degC/W is a printed maximum, so nobody was asked. It only holds with 6 cm2 of copper. An overload fails Q1 near 89 degC/W.
- **One number for many copies.** All channels shared one cable resistance, so a thin cable on one channel was never tried, and the search stopped at five times the value. Each copy moves alone, across real wire sizes.
- **Rules without a number.** "Take `EN` low as soon as `FAULT_N` goes low" gives no deadline. Any "must" without a number is an open question.

## Questions on HighSideSwitchMonitor

- **Firmware:** can you guarantee `EN` low within 129 us of `FAULT_N`, even during a flash write? If not, a shorted channel can turn back on and destroy Q1.
- **Firmware:** can a channel ever be turned on before its trip registers are read back? If so, nothing protects it during turn-on.
- **Harness:** could the supply cable be longer than about 6.7 ft? Past that the bus can exceed the 50 V rating of its capacitors.
- **Harness:** could a load cable be shorter than 6 ft? At 3 ft a short overdrives the monitor chip's input.
- **Harness:** what is the thinnest load wire anyone might fit? Nothing should break, but a short lasts longer and can turn other channels off.
- **Layout:** will Q1 get 6 cm2 of copper, with its neighbors also hot? Past about 89 degC/W an overload takes it over 175 degC.
- **Mechanical:** can the board next to Q1 exceed 70 degC with every channel loaded and no airflow? Edge still to be worked out.
- **System:** can the supply deliver more than 40 A, or be plugged in live? Both can push the bus past 50 V.

## Proof

Run it on `ded1c57`, from before the thin cable, the firmware deadline and the copper were found, with a fresh agent that gets only the general method. Then on
DP83826EthernetPort, where nobody knows the answers. Likely miss: a script can flag that the deadline is missing, but only the skeptical review can see that a shorted channel restarts. If one is missed, say so and fix the method, not the block.

## Waiting for the engineer

1. OK to build?
2. Accuracy limits of HighSideSwitchMonitor: 0.55 % current and 0.85 % power? Today 0.5 % is missed by 0.0005 % at -6 A and 0.75 % by 0.007 %.
3. Bus capacitor: 300 uF as three 100 uF, 63 V parts?

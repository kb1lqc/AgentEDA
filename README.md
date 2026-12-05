# AgentEDA

[![ci](https://github.com/kb1lqc/AgentEDA/actions/workflows/ci.yml/badge.svg)](https://github.com/kb1lqc/AgentEDA/actions/workflows/ci.yml)

Electronics design, run entirely from Claude Code. You are the **mentor**: you set the intent and constraints, review,
stamp, merge and release. The agent is the **mentee**: it does the work, answers in short verdict lines, pushes back
with evidence, and asks you one decision at a time.

This repo is the Claude Code plugin. It drives two repos:

| Repo | What it holds |
|---|---|
| [AgentEDA-Parts](https://github.com/kb1lqc/AgentEDA-Parts) | The component library: datasheet numbers with page cites, datasheet equations, KiCad files |
| [AgentEDA-Blocks](https://github.com/kb1lqc/AgentEDA-Blocks) | Reusable circuit blocks, each with a worst-case analysis, a test bench and a reference schematic |

## Start

**On your computer.** Install [Claude Code](https://code.claude.com), open it in an empty folder, and type:

```
/plugin marketplace add kb1lqc/AgentEDA
/plugin install agenteda@agenteda
```

Restart Claude Code in the same folder and say **"set me up"**. The agent clones both repos, makes a working clone of
the library for your changes, and installs the tools they need. It asks before anything that needs your password, such
as KiCad. When it is done, it tells you which folder to open for which work.

**In the cloud (claude.ai/code).** At [claude.ai/customize/plugins](https://claude.ai/customize/plugins), choose **Add
marketplace**, enter `kb1lqc/AgentEDA` and turn on **agenteda**. In your cloud environment's settings, paste this line
as the setup script (the hosts it needs are in the [reference](docs/reference.md#cloud-environment-in-detail)):

```
curl -fsSL https://raw.githubusercontent.com/kb1lqc/AgentEDA/main/plugin/scripts/setup-env.sh | bash
```

Start a session with AgentEDA-Blocks and AgentEDA-Parts selected, and say "check out the pinned library version".

**Update.** In Claude Code:

```
/plugin marketplace update agenteda
/reload-plugins
```

The first line says how many plugins changed (`0` means you are current); the second applies it to the open session.

## First session (10 minutes)

Open Claude Code in AgentEDA-Blocks. Each step says what you should see.

| # | Say | What you see |
|---|---|---|
| 1 | nothing | The session opens with a short brief: one label line per repo, such as `DRAFT · 2 of 2 reports DRAFT`, and one line per block |
| 2 | "What has to be checked by a person before the TPS48000 block is REVIEWED?" | The unstamped datasheet rows, unstamped formulas and unverified footprints, grouped |
| 3 | "Is INA229AIDGS safe to use?" | Its label (for example `DRAFT · fp UNCHECKED`) and why it is not higher |
| 4 | "Run the gates." | One PASS or FAIL line, the first failures if any |
| 5 | "Show me the INA229 bench." | The schematic sheets in your browser |
| 6 | "Review the INA229HighSideMonitor formulas." | The first formula card: what it calculates, a worked case, a sanity check. Reply `ok` or say what is wrong |

If something is missing, say "doctor": you get each tool the repos need against the version CI pins.

## Examples (all in Claude Code)

Each example is what to say, what you get back, and what you decide.

| # | Example | Open Claude Code in |
|---|---|---|
| 1 | [Every session](#1-every-session) | AgentEDA-Blocks or AgentEDA-Parts-dev |
| 2 | [Add a part](#2-add-a-part) | AgentEDA-Parts-dev |
| 3 | [Verify a part parameter](#3-verify-a-part-parameter-stamp-a-row) | AgentEDA-Parts-dev |
| 4 | [Create a reusable block](#4-create-a-reusable-block-the-ina229-path) | AgentEDA-Blocks |
| 5 | [A larger circuit made of blocks](#5-a-larger-circuit-made-of-blocks-a-board) | AgentEDA-Blocks |
| 6 | [Release the library, then pick it up in Blocks](#6-release-the-library-then-pick-it-up-in-blocks) | both |

**Habits that keep sessions short**
- Ask for the verdict, not the explanation: "status", "run the gates", "what blocks REVIEWED?".
- Name the item: `INA229AIDGS:vs_abs`, `TPS48000HighSideSwitch`. Naming skips the agent's search.
- One row, one card, one verdict per turn when reviewing. Use `/clear` between unrelated jobs.
- Numbers come from a run or a datasheet cite. If the agent states one without either, ask "which run?".

### 1. Every session

| When | Say | What you get |
|---|---|---|
| Start | nothing | The brief: label lines per repo and per block |
| Planning | "what blocks INA229HighSideMonitor, by cause" | Unstamped rows, stale stamps, footprint states and formulas, grouped by cause. Add "which block does each feed" or "what matters for layout" to filter |
| After any change | "run the gates" | One PASS or FAIL line |
| To look | "show me the INA229 bench" | The sheets in your browser, refreshed when they change |
| Before a push | "get it ready to push" | CI's steps in one verdict. `PARITY MISMATCH` means your tools differ from CI's; CI's result on the PR decides |
| After a push | "check CI" | CI's verdict. The work is not done until it is green. You merge |

### 2. Add a part

1. **Give it the datasheet.** Say "new branch for the INA229", then drag the PDF into the prompt, or paste its URL, and
   say "add this part". Drop the maker's KiCad download in too, if you have it.
2. **Confirm the part.** The agent reads the maker and part number off the first page and shows them back with the
   datasheet URL. Reply "yes". A PDF with no link: it asks for the URL once.
3. **Import.** You get the part's label (`DRAFT · fp UNCHECKED`, or `PLACEHOLDER` when a stock KiCad footprint stands
   in). No symbol in the download: it asks you for the maker's CAD files.
4. **Fill.** The agent fills the pins and only the rows your design needs, each from the page image with its cite. It
   never types a number from memory.
5. **PR.** "Run the gates", then "open the PR". The PR holds the part with no stamps; a bot comment counts the rows
   still to check.

Next, a person checks the rows (example 3), and the library is released (example 6) before a block can use the part.

### 3. Verify a part parameter (stamp a row)

1. **Look.** "Show me INA229AIDGS:vs_abs" opens the row's datasheet crop, boxed in red, and prints one short card:
   part and key, datasheet page, value and conditions. For every row a block reads: "show the rows INA229HighSideMonitor
   reads".
2. **Judge.** Compare value and sign, unit, the min, typ and max columns, conditions, footnotes and the cite. Reply `ok`,
   or say what is wrong. A wrong row becomes a fix, never a stamp.
3. **Stamp.** "Stamp the ok rows." The permission prompt shows one stamp command with the rows you confirmed. Approve it
   only if the list is right. Your approval is the stamp: your GitHub login, the day and the row's hash.
4. **PR.** "Open the stamp PR." It holds only stamps. CI fails it if a stamp names anyone but you.

Formulas work the same way, in either repo: "review the WSK2512 formulas", `ok` per card, "stamp the ok formulas".

### 4. Create a reusable block (the INA229 path)
Start in AgentEDA-Blocks, on a branch. Schematic phase only: no layout.

**A clear schematic starts with a clear brief.** The INA229 and TPS48000 blocks were built from many written designer
decisions. Read the "designer" entries in each block's `spec.md`. Every decision you leave out becomes a decision card
mid-build, or a choice the agent makes and you later correct. The TPS48000 spec lists those under "Decisions made
without designer input". Write the brief once, up front.

**Leave out what the plugin already knows.** The `schematic-style` and `ee-design` skills carry these on every block:
left-to-right flow, titled group boxes, power symbols up and ground down, role names (`BUS_IN`, `V3V3`, `_N` for active
low), notes whose numbers come only from the spec and the report, worst-case bounds, the fewest BOM lines, 0603 or
larger, and long-term availability over today's stock. Restate one only to change it.

**Put in what only you can decide.** This is what the INA229 and TPS48000 specs show the designer had to say:

| Topic | What to state | From the TPS48000 / INA229 specs |
|---|---|---|
| Function and topology | What it does; what is fixed; what is out of scope | High-side only; low-side is a separate block. Sense shunt on the block. No reverse-polarity blocking. |
| Operating range | Bus min and max, tolerance, design current, ambient, derating | 12-40 V bus; 6 A; 5-40 degC lab ambient; no derating |
| Limits to bound | Each requirement, phrased so it can pass or fail worst case | UVLO turn-on guaranteed at 12 V -10 % with margin; OV never trips below 12 V +10 % |
| What the load and host do | Behaviour the circuit must survive or serve | Loads just power up and never wait for PGOOD_N; 200 uF reference load at turn-on |
| Faults | Response, and what the system outside the block guarantees | Latch off, not retry; prospective short current capped by the PSU or a fuse |
| Deliberate omissions | Parts left out, and the limit that replaces them | No INA229 input filter or protection: cap the bus at 40 V instead. TVS "not yet". |
| Interface | Ports, logic rail and tolerance, pull-ups, termination | SPI peripheral; open-drain outputs pulled up to V3V3, DNP-able; 3.3 V ±3 % |
| Parts | Ones you name; what any part the agent proposes must pass | TPS48000QDGXQ1 named; the FET must pass SOA for the 200 uF inrush at 40 V (the BSC040 failed it, so the ISC035 was chosen) |
| Sheet | The path's direction, where the IC sits, box titles, the numbers the notes must carry | Power enters left through the shunt and leaves right, controller below; boxes POWER PATH, SOFT START / GATE DRIVE, SHORT-CIRCUIT / LATCH, UVLO / OV, BOOTSTRAP, STATUS / CONTROL; notes carry the bus range, trip window, ramp time |

**The prompt.** One message, in this shape (the TPS48000 brief, as it could have been written up front):

```text
New block TPS48000HighSideSwitch. Spec first; no circuit until I approve the spec.

Function: high-side electronic load switch, one N-FET in the positive rail, TPS48000QDGXQ1 controller.
Slew-controlled inrush, shunt-sensed short-circuit protection, latch-off on a short, PGOOD_N to the host.
Fixed topology; configs change values and DNP only. Out of scope: low-side, reverse-polarity blocking.

Operating range: bus 12-40 V DC (bench instance 12 V). Design current 6 A continuous. Ambient 5-40 degC, no derating.
Limits: UVLO turn-on guaranteed at or below 10.8 V with 0.2 V margin; OV never trips below 13.2 V.
Every current between 6 A and the worst-case trip maximum either trips or is survived continuously.
Loads: they just power up; none waits for PGOOD_N. Inrush reference: 200 uF at 12 V and at 40 V.
Faults: latch off (reset by EN low). Prospective short current <= 100 A, set by the PSU or a fuse outside the block.
Omissions: no input TVS or output diode yet; report the turn-off transient as an open item.
Interface: EN in; FAULT_N, PGOOD_N open drain with 10 k pull-ups to V3V3, DNP-able. V3V3 is 3.3 V ±3 %.
Parts: controller as named. Propose the FET and shunt; the FET must pass SOA for the 200 uF inrush at 40 V,
the shunt the soft-short check. Ask me before choosing.

Sheet: BUS_IN left, BUS_OUT right at the same height, shunt then FET along one straight path, controller below.
Boxes: POWER PATH, SOFT START / GATE DRIVE, SHORT-CIRCUIT / LATCH, UVLO / OV, BOOTSTRAP, STATUS / CONTROL.
Notes: bus range, trip window, ramp time, from the report.
```

**Then build in reviewed stages.** Each stage ends with something you read before the next one starts:

1. **Spec.** The agent writes `blocks/<Block>/spec.md` from the brief, with ports, configs, requirements, and parts
   with a reason each, and returns at most one decision card for whatever the brief did not settle. Read the spec. A
   wrong spec costs one edit here; after the schematic it costs a rebuild.
2. **Parts.** A part not in a released library is example 2, then a release and a bump (example 6).
3. **Circuit, equations, analysis.** "Build it." The `.zen`, bench, registered equations and `analysis.py` follow
   the Blocks repo's new-block checklist.
   Every requirement in your brief is judged with a margin. One below target comes back as a card.
4. **Schematic.** "Draw the sheet", then "show me the sheet". Critique it in one message, with every point at once
   ("move the bootstrap cap next to its pin; the STATUS / CONTROL box cuts the EN wire"). A remark that should hold for
   every block, such as "rails never cross ground", gets "add that to the style notes", so the next block starts with
   it.
5. **Gates and PR.** "Get it ready to push." The PR text names every UNVERIFIED net, waiver and open item, and the
   agent reads CI.
6. **Your part.** "Review the <Block> formulas": one card per turn, you reply `ok`, then "stamp the ok formulas"
   and approve the one stamp command at the permission prompt. Do the same for the datasheet rows the block reads
   (example 3). Merge, then type `/agenteda:release blocks`.

A new block is DRAFT while any part it uses is DRAFT (a quick import, a footprint not verified, a failing library
check). It reaches REVIEWED only when every row and formula it uses carries your stamp.


### 5. A larger circuit made of blocks (a board)
A board connects released blocks, each used unchanged. The worked example is `boards/FourStringSwitchMonitor` in
AgentEDA-Blocks: one 28 V input feeds four strings, each a `TPS48000HighSideSwitch` then an `INA229HighSideMonitor`, with
one host header. Read [PR #38](https://github.com/kb1lqc/AgentEDA-Blocks/pull/38) for how it was built.

1. **Intent.** "New board: one 28 V input feeding four strings, each TPS48000HighSideSwitch then INA229HighSideMonitor;
   one host header with shared SPI." One decision card comes back: hierarchy, string order, connectors, host interface.
2. **Composition.** The agent pulls each block in at its released version and wraps a repeated channel once. Every
   port net declares its voltage range, and the build must be clean.
3. **Block diagram.** "Make a block diagram of the board." It becomes the board's top sheet.
4. **Schematic.** Each block's reference sheet is reused unchanged in every instance; the agent arranges only the
   board and channel sheets. "Show me the board" to look.
5. **Analysis at your operating point.** "Rerun each block's analysis with the board's values." A number reused from a
   bench at a different operating point is an open item until that runs. PR #38 shows why: the TPS overvoltage
   divider was the 12 V bench one, so at 28 V the switch would sit in overvoltage.

### 6. Release the library, then pick it up in Blocks

1. **Release.** Type `/agenteda:release parts v0.14.0` (only you can start it). You see the plan first, the tags it
   would create, then approve the release at the permission prompt.
2. **Bump.** In AgentEDA-Blocks: "bump Parts to v0.14.0". The agent pins the new version, rebuilds, regenerates every
   report and opens the PR with a table of what changed.
3. **Merge.** The agent reports CI's verdict, any reported number that moved, and the new label counts. You merge, then
   say "put the library on v0.14.0".

Blocks release the same way: `/agenteda:release blocks`.

## Labels: how far a result can be trusted

Every part, report and status line carries two labels. They are computed by AgentEDA-Parts `lib.label`, never typed
([labels spec](https://github.com/kb1lqc/AgentEDA-Parts/blob/main/docs/spec/labels.md)).

| Design maturity | Meaning |
|---|---|
| `DRAFT` | A part is a quick import or uses a text-derived number, a footprint is not verified, or a library check fails |
| `CHECKED` | Every machine check passes and every footprint is verified; some datasheet rows or formulas are not stamped yet |
| `REVIEWED` | `CHECKED`, and a person has stamped every row and formula the result uses |

| Footprint state | Meaning |
|---|---|
| `VERIFIED` | The footprint's pads match the datasheet's land-pattern rows |
| `DIFF` | They differ; the differences are listed |
| `PLACEHOLDER` | A KiCad stock footprint matched by package, not yet checked against the datasheet |
| `UNCHECKED` | No land-pattern check yet |

A label below REVIEWED is not a failure. Releases are allowed at any label; the label says what a release is worth.

## Who does what

| Agent alone | Asks you first (one decision card) | Only you |
|---|---|---|
| Work inside the agreed intent; standard-series values; DRAFT imports of parts you named; branches, commits, pushes, PRs | Scope changes, topology, a trade-off the constraints don't settle, a margin below target, parts you didn't name, MCU pin moves | Stamps, merging to `main`, release tags |

The plugin enforces this. A stamp, of a datasheet row or a formula, is written only by the one command you approve
at Claude Code's permission prompt, and the stamp line says it was made that way. A release dispatch also waits for
your approval. The browser review pages and any other stamp route are refused to the agent.

## More

- What runs underneath: the `agenteda` tool, what the plugin contains, troubleshooting, setup by hand, developing
  the plugin: [docs/reference.md](docs/reference.md).
- Plan: [docs/plan.md](docs/plan.md).

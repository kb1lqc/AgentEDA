---
name: show
description: Render an AgentEDA-Blocks bench for viewing - `agenteda show <Bench> [sheets|pdf|report]` prints the PNG sheet paths, exports the bench schematic PDF, or gives the design-analysis PDF path. Use when asked to see, render or share a schematic or report.
---
Run `agenteda show <Bench> sheets` (PNG per sheet, via the library's `tools/schematic/render.sh`), `pdf`
(`tools/schematic/export_pdf.sh`) or `report`. The verdict line carries the bench's computed label; repeat it, not your own wording.
`sheets` starts one local viewer per checkout (127.0.0.1, stdlib), opens it in the browser and prints the link; the
page refreshes by itself when the sheets are re-rendered. Give the user that link first (`--no-open` or
`AGENTEDA_NO_OPEN=1` skips the browser; it also does not open a second tab while a page is live). Read a PNG yourself only to judge it (checklist: `schematic-style`); never
call a sheet reviewed. For `pdf` and `report`, give the path. The link works only where the user's browser can reach
the checkout's machine; in a cloud session say so and give the paths. Needs `kicad-cli` (KiCad 10) for sheets and pdf.

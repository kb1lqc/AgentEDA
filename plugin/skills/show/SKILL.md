---
name: show
description: Render an AgentEDA-Blocks bench for viewing - `agenteda show <Bench> [sheets|pdf|report]` prints the PNG sheet paths, exports the bench schematic PDF, or gives the design-analysis PDF path. Use when asked to see, render or share a schematic or report.
---
Run `agenteda show <Bench> sheets` (PNG per sheet, via the library's `tools/schematic/render.sh`), `pdf`
(`tools/schematic/export_pdf.sh`) or `report`. Give the user the printed path. Open an image yourself only when you
must judge it (schematic review); otherwise pass the path on. Needs `kicad-cli` (KiCad 10) for sheets and pdf.

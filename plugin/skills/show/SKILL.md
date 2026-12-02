---
name: show
description: Render an AgentEDA-Blocks bench for viewing - `agenteda show <Bench> [sheets|pdf|report]` prints the PNG sheet paths, exports the bench schematic PDF, or gives the design-analysis PDF path. Use when asked to see, render or share a schematic or report.
---
Run `agenteda show <Bench> sheets` (PNG per sheet, via the library's `tools/schematic/render.sh`), `pdf`
(`tools/schematic/export_pdf.sh`) or `report`. The verdict line carries the bench's computed label; repeat it, not your own wording.
For `sheets`, Read every PNG (one Read each, in order) so the images show in the session: a list of paths in a hidden
`.git` folder is not a deliverable. Then say in a line or two what a person should check (the checklist is in
`schematic-style`); never call a sheet reviewed. For `pdf` and `report`, give the path. Needs `kicad-cli` (KiCad 10) for sheets and pdf.

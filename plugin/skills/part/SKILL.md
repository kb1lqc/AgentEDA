---
name: part
description: Add or inspect a library part in AgentEDA-Parts - `agenteda part new` (full scaffold), `agenteda part quick` (fast DRAFT import with the pin skeleton from the symbol, optional KiCad stock footprint as PLACEHOLDER), `agenteda part status <Value>`. Use when a design needs a part that is not in the library or asks whether a part is safe to use.
---
- Is it safe to use: `agenteda part status <Value>` (label, release status, footprint findings).
- Fast import of a named or approved part (Autonomy: DRAFT imports are agent-alone): put the vendor symbol (and
  footprint) in `docs/vendor/<Value>/`, then `agenteda part quick <Mfr> <Value> --datasheet-url <url>
  [--stock-footprint <Lib>:<Name>] [--pdf docs/datasheets/<file>.pdf]`. `--pdf` checks the symbol's pin names against
  the datasheet pin table. Then fill `[part]`, each pin's function and cite, and only the rows the design needs, from
  page images (`docs/briefs/extractor.md`). The part stays DRAFT (`quick = true`) until fully extracted.
- Full import: `agenteda part new ...`, then the procedure in `docs/briefs/orchestrator.md`.
- Datasheet for an import or a review: always ask the person for the link or file path (one question; offer the
  vendor URL you found as the suggestion), so they confirm it is the intended part. Put it in `docs/datasheets/` or
  pass it with `--pdf`. Review the new rows with `agenteda review show <Value>` (the default, in Claude Code). Stamps
  stay the person's: one `tools/stamp.py --approved-in-claude-code <Value>:<key>...` command for exactly the rows they
  confirmed, which they approve at the permission prompt (or they stamp in their own terminal).
- A part the mentor did not name: ask first (one batched decision card). Never guess a number.

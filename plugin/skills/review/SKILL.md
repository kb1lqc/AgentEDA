---
name: review
description: List what stands between a design and REVIEWED - library rows and equation records without a current human stamp, and footprints not VERIFIED - with `agenteda review list` (filters --by-cause, --layout-critical, --feeds). Use when asked what needs review, what blocks a release label, or what layout depends on.
---
Run `agenteda review list` with the filter that answers the question: `--by-cause` (no stamp, STALE, PDF_CHANGED,
machine stamp, footprint state, formula), `--layout-critical` (footprints, land rows, pinouts) or `--feeds` (which
block each item feeds). Relay the table. Stamps are the mentor's: never run `tools/stamp.py`, `tools/review.py` or
`tools/equations.py review`; say which items a person should check and point to `tools/review.py` in AgentEDA-Parts.

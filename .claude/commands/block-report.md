---
description: Worst-case requirement margins for a block - /block-report <Block>
argument-hint: <Block>
---

Run the worst-case report for: $ARGUMENTS

1. `.venv/bin/python -m eda.report <Block>` writes `out/report/<Block>.md` and prints one line per requirement, then
   PASS or FAIL. Quote those lines; give the margin of each requirement as printed.
2. Read `out/report/<Block>.md` for the inputs that move each margin most (ranked by sensitivity). Report the top
   contributors for the smallest margins, and which of those input rows are not `reviewed`
   (`.venv/bin/python -m eda.review list --block <Block>` lists the unreviewed rows, largest sensitivity first).
3. Then what the margins rest on: the `All at once` factor and the nearest edges in `BREAKPOINTS.md` (`.venv/bin/python -m eda.breakpoints <Block>`), and
   open differences from the second analysis (`eda.second status <Block>`). A large margin on a near edge is not a safe one: say so.
4. Offer `/challenge <Block>` when a breaking point is open, `/review <Value>` for the unreviewed rows that matter, and `/lifecycle` when the block is ready to move.
Never write or change `analysis.py` or `requirements.toml` here; new requirements are proposed in chat and approved
first (CLAUDE.md, Analysis).

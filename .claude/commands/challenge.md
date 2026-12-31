---
description: Put a block's breaking points to the engineer, one real-world question at a time - /challenge <Block>
argument-hint: <Block>
---

Challenge: $ARGUMENTS

A margin says a design passes if its assumptions are right. This finds what would have to be true for it to fail, and asks the engineer only whether
the real world can get there. They judge the edge; they never have to supply a value.

1. Run `.venv/bin/python -m eda.breakpoints <Block>`. Without a name, take the block next in `docs/review_queue.toml`, or ask which.
2. Open with two lines: how many assumptions there are, how many fail nothing whatever they are (no attention needed), and the `All at once` factor of
   `BREAKPOINTS.md`: how far off everything may be together. Then the open questions, nearest edge first, at most five at a time:

   ```
   ❓ **Q1** - **<the quantity, in plain words>**: can it really be <lower|higher> than <edge>? Then <what the user of the block would see>.

   ➡ <holds | measure>: <the evidence for it, with its page, or that there is none>
   ```
   - Say what fails as the user of the block would notice it, with the requirement id behind it. Never open with the assumed value or its margin: an engineer
     who sees those first tends to agree with them. Give them after the question, or when asked.
   - Look for the evidence yourself first: a datasheet row with a limit, a sister part, an application note, physics that bounds it. Give what you found and what
     you did not. A typical value is no evidence that the edge is out of reach.
   - Questions with one cause (the same bus, the same capacitor) are asked together, with the combined effect.
   - Recommend `measure` when nothing bounds the quantity and a first board can show it. Recommend a design change when the edge is near, no evidence exists and a cheap
     change moves it far away: try it with `eda.report <Block> --design <key>=<value>` and show the result.
3. The answer is the engineer's. When they give one for a question you showed, restate it, then run one plain command per answer (the permission prompt is
   their approval), with their reason in their words:
   `.venv/bin/python -m eda.breakpoints judge <Block> <about> <below|above> <holds|measure> --edge <edge> --why "<reason>" --who <login>`.
   "Holds" without a reason is not an answer: ask what makes them sure. Never answer for them, and never edit `judgement.toml`.
4. A `reopened` question was answered before, and the design has since moved closer to the edge than the engineer judged. Show the old edge, their old reason, and the new edge.
5. A bench result: `.venv/bin/python -m eda.breakpoints measured <Block> <about> <below|above> <value in SI> --how "<how, how many units, at what temperature>" --who <login>`.
   One unit at room temperature is no worst case: say so, and ask whether they want to judge the edge instead. `BROKEN` means that the real value fails the block: report it first, before anything else.
6. End with what is still open, and what goes on the first-board test list.

Never drop ASSUMPTION or ESTIMATE from a `[basis]`, or move a limit, to make a question go away.

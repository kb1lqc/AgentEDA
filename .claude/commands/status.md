---
description: Where the library stands - gates, open items, rows waiting for review
---

Run `.venv/bin/python -m pytest` and `.venv/bin/python -m eda.check`, then
`.venv/bin/python -m eda.review list`. Report, quoting the tools' own lines and numbers only:

- the pytest result and the `eda.check` PASS/FAIL line (it counts parts and parts without a datasheet URL);
- the closing line of `eda.review list` (rows by group: pins/footprint, used by an analysis, other);
- the parts with the most unreviewed pin and footprint rows.

Label rows only with the states `eda.review` prints (`reviewed`, `stale`, `unreviewed`). Do not call anything final or
verified. Suggest `/review <Value>` for the next part.

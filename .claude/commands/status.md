---
description: Where the library stands - gates, open items, rows waiting for review
---

Run `.venv/bin/python -m eda.gates` (every test, `eda.check`, `eda.lc status`, `eda.step` and the library build at once), then
`.venv/bin/python -m eda.review list`. Report, quoting the tools' own lines and numbers only:

- the closing line of `eda.gates`, any gate that failed, and the `eda.check` line (it counts parts and parts without a datasheet URL);
- the closing line of `eda.review list` (rows due for release: pins/footprint and rows an analysis uses; the other
  rows are not used by any analysis and not needed for release: never call them due);
- the parts with the most unreviewed pin and footprint rows.

Also report the `eda.lc status` line and any item that is not Draft or that
holds a block or board down, and `.venv/bin/python -m eda.review pdfs` and report its closing line; datasheets missing on this machine mean
`/review` has no page evidence, and the engineer can drag the PDFs into the prompt.

Label rows only with the states `eda.review` prints (`reviewed`, `stale`, `unreviewed`). Do not call anything final or
verified. Suggest `/review <Value>` for the next part.

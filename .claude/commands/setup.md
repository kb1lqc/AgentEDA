---
description: Set up this workspace (venv, folders, poppler) and run the gates
---

Set up the AgentEDA workspace from this directory. Do each step, report the result of each in one line.

1. Python: use `python3.12` if present, else `python3`; it must be 3.12 or newer. If it is older, stop and say what to
   install.
2. If `.venv` is missing: `<python> -m venv .venv`, then `.venv/bin/pip install pytest`.
3. `mkdir -p docs/vendor docs/datasheets` (git-ignored folders for vendor downloads and datasheet PDFs).
4. Check `pdftotext` and `pdftoppm` exist (`command -v`). If not, ask the engineer in chat whether to run
   `brew install poppler`; run it only after they say yes.
5. Run `.venv/bin/python -m pytest` and `.venv/bin/python -m eda.check`; quote the PASS/FAIL lines.
6. Tell the engineer the next steps: `/status`, `/import-part`, `/review`.

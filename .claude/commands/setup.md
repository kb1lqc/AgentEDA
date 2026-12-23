---
description: Set up this workspace (venv, folders, poppler) and run the gates
---

Set up the AgentEDA workspace from this directory. Do each step, report the result of each in one line.

1. Python: use `python3.12` if present, else `python3`; it must be 3.12 or newer. If it is older, stop and say what to
   install.
2. If `.venv` is missing: `<python> -m venv .venv`, then `.venv/bin/pip install pytest`.
3. `mkdir -p docs/vendor docs/datasheets` (git-ignored folders for vendor downloads and datasheet PDFs).
4. Check `pdftotext` and `pdftoppm` exist (`command -v`). If not: in a cloud session (a Linux container) run
   `apt-get install -y poppler-utils`; on the engineer's computer ask in chat whether to run `brew install poppler`
   and run it only after they say yes.
5. `.venv/bin/python -m eda.fetch` downloads the datasheet PDFs the parts cite (a fresh checkout has none); report its
   closing line and list the `NEEDS UPLOAD` PDFs as the ones the engineer would have to drop or upload.
6. Run `.venv/bin/python -m eda.gates` (every test and check at once); quote its closing line and any FAIL.
7. Tell the engineer the next steps: `/status`, `/import-part`, `/review`.

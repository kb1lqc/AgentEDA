---
description: Set up this workspace (venv, folders, poppler, tesseract, KiCad 10) and run the gates
---

Set up the AgentEDA workspace from this directory. Do each step, report the result of each in one line.

1. Python: use `python3.12` if present, else `python3`; it must be 3.12 or newer. If it is older, stop and say what to
   install.
2. If `.venv` is missing: `<python> -m venv .venv`, then `.venv/bin/pip install pytest`.
3. `mkdir -p docs/vendor docs/datasheets` (git-ignored folders for datasheet PDFs and any files the engineer gives).
4. Run `.venv/bin/python -m eda.setup`: one line per program the scripts start (poppler's pdftotext, pdftoppm, pdftocairo and
   pdfinfo, tesseract, git; kicad-cli, gh and node are optional), `ok`, `MISSING` or `absent`, with how to install it. If a needed one
   is missing: in a cloud session (a Linux container) run `.venv/bin/python -m eda.setup --install`, which apt-installs them and
   checks again; on the engineer's computer ask in chat whether to run the `brew install` lines it prints, and run them only after
   they say yes.
5. Check `kicad-cli version` reports 10 (block figures, netlists and the check of a built library need it; the sheets are in KiCad 10
   format). If not: in a cloud session on Ubuntu run `add-apt-repository -y ppa:kicad/kicad-10.0-releases` and then
   `apt-get install -y --no-install-recommends kicad` (141 MB to download). On the engineer's computer look in
   `/Applications/KiCad/KiCad.app/Contents/MacOS/` too; if it is missing, say so and let them install it: never install KiCad there.
   Without it everything else still works.
6. `.venv/bin/python -m eda.fetch` downloads the datasheet PDFs the parts cite (a fresh checkout has none); report its
   closing line and list the `NEEDS UPLOAD` PDFs as the ones the engineer would have to drop or upload.
7. Run `.venv/bin/python -m eda.gates` (every test and check at once); quote its closing line and any FAIL.
8. Tell the engineer the next steps: `/status`, `/import-part`, `/review`.

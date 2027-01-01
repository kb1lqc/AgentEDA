---
description: Set up this workspace (venv, folders, poppler, KiCad 10) and run the gates
---

Set up the AgentEDA workspace from this directory. Do each step, report the result of each in one line.

1. Python: use `python3.12` if present, else `python3`; it must be 3.12 or newer. If it is older, stop and say what to
   install.
2. If `.venv` is missing: `<python> -m venv .venv`, then `.venv/bin/pip install pytest`.
3. `mkdir -p docs/vendor docs/datasheets` (git-ignored folders for datasheet PDFs and any files the engineer gives).
4. Check `pdftotext` and `pdftoppm` exist (`command -v`). If not: in a cloud session (a Linux container) run
   `apt-get install -y poppler-utils`; on the engineer's computer ask in chat whether to run `brew install poppler`
   and run it only after they say yes.
   Check `tesseract` exists too (the footprint sheet reads a through-hole land drawing that is a picture with it; without it the
   sheet falls back to the stored rows): in a cloud session run `apt-get install -y tesseract-ocr`; on the engineer's computer ask
   whether to run `brew install tesseract`.
5. Check `kicad-cli version` reports 10 (block figures, netlists and the check of a built library need it; the sheets are in KiCad 10
   format). If not: in a cloud session on Ubuntu run `add-apt-repository -y ppa:kicad/kicad-10.0-releases` and then
   `apt-get install -y --no-install-recommends kicad` (141 MB to download). On the engineer's computer look in
   `/Applications/KiCad/KiCad.app/Contents/MacOS/` too; if it is missing, say so and let them install it: never install KiCad there.
   Without it everything else still works.
6. `.venv/bin/python -m eda.fetch` downloads the datasheet PDFs the parts cite (a fresh checkout has none); report its
   closing line and list the `NEEDS UPLOAD` PDFs as the ones the engineer would have to drop or upload.
7. Run `.venv/bin/python -m eda.gates` (every test and check at once); quote its closing line and any FAIL.
8. Tell the engineer the next steps: `/status`, `/import-part`, `/review`.

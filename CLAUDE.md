# AgentEDA: agent rules

A parts library and worst-case analysis repo for one engineer. The engineer reviews every PR, draws schematics by
hand, marks rows reviewed and promotes lifecycle states. Python 3.12, stdlib plus pytest; modules run as
`python -m eda.<name>`. Layout and commands: README.md; details live in docstrings.

## Numbers
- Every number comes from a cited datasheet row in `parts/<Mfr>/<Value>/component.toml`, with its conditions
  (`DS p.<n>, <table>, <row>`). A number lives in one place: analysis code reads it through `eda.part`.
- Never compute in prose: run the code and quote its output.
- Never guess a number. A missing row is an open item, not an estimate.
- Never edit a reviewed row to make a test pass. If a row looks wrong, report it with the page.
- Datasheet PDFs are never committed (`docs/datasheets/` is git-ignored).

## Analysis
- Propose requirements (`requirements.toml`: id, statement, limit, unit) before writing an analysis, and wait for
  approval.
- One function per requirement in `blocks/<Block>/analysis.py`, returning a margin `Param` computed with `eda.wca`.

## The engineer's commands
- Never run `python -m eda.review mark` or `python -m eda.lc promote`. They are the engineer's review and release
  decisions; `.claude/settings.json` makes both ask.

## After every change
- Run `python -m pytest` and `python -m eda.check`. Both must pass before a commit.

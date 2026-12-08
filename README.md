# AgentEDA

Parts by manufacturer part number, one TOML per part, every number cited to a datasheet page with its conditions;
worst-case analysis per block as plain Python and pytest; a review mark per row, so the engineer's judgement goes to
the few numbers that move a margin.

## Quick start

```
git clone https://github.com/kb1lqc/AgentEDA && cd AgentEDA
python3.12 -m venv .venv && . .venv/bin/activate && pip install pytest
python -m pytest            # tests
python -m eda.check         # structural checks of every part
python -m eda.review list   # rows waiting for review, pins and footprints first
```

Needs poppler (`pdftotext`, `pdftoppm`) for the extraction aids and `eda.review show`.

## Commands

- `python -m eda.newpart part <Mfr> <Value> --datasheet-url <url>`: a part template from `docs/vendor/<Value>/`.
- `python -m eda.newpart pn <PN>`: decode a series part number and add it to `parts/series_used.toml`.
- `python -m eda.kicad build`: `out/kicad/` with `AgentEDA.kicad_sym`, `AgentEDA.pretty/`, `AgentEDA.3dshapes/` and
  `sym-lib-table` / `fp-lib-table` snippets. Set `AGENTEDA_KICAD` to that directory in KiCad (Preferences, Paths).
- `python -m eda.review show <Value>:<key>`: the row, the cited page, the text-layer check and a crop.
- `python -m eda.review mark <Value>:<key> --who <login>`: the engineer's review mark (never run by Claude).
- `python -m eda.lc status [<name>]`, `where-used <name>`, `board <Board>`, `dscheck <Value> <pdf>`; the engineer's
  `promote <name> <State> --who <login> [--reason ..]` and `revise <name> --who <login>`.

## Layout

```
eda/                     param units wca part check series kicad review newpart lc
eda/extract/             datasheet aids: ds_index, table_xcheck, pins_from_sym (OK / UNSURE / FAIL per item)
parts/<Mfr>/<Value>/     component.toml, <Value>.kicad_sym, .kicad_mod, .step (catalog.csv, calc.py for series)
parts/series_used.toml   series part numbers used in designs
boards/<Board>/           board.toml ([[block]] name), parts.lock
tests/                   pytest
```

## Parts

- `component.toml` holds `[part]`, `[[pin]]` and `[param.<key>]` rows (`min`/`typ`/`max`, `unit`, `conditions`,
  `cite`). `eda.part.load("ERJ-3EKF")` returns them as `Param`s in SI units.
- Series passives (ERJ, ERA, WSK resistors; GCM capacitors) are one directory per series;
  `eda.series.decode("ERJ3EKF1002V")` finds the series and value of an orderable part number.

## Review marks

A reviewed row carries `reviewed = "<who> <YYYY-MM-DD> <hash12>"` in its own table. The hash is `eda.part.row_hash`
of the row without the mark; the pin table's mark is under `[pins]` (hash of the `[[pin]]` rows) and the
footprint's under `[footprint]` (hash of the `.kicad_mod` bytes). A row is reviewed only while the hashes match:
any edit makes it unreviewed.

## Lifecycle

Every part and block has `lifecycle.toml`: revisions with n, content hash, state and history. States: Draft, InReview,
Released, Deprecated, Obsolete (`eda.lc.TRANSITIONS`). A Released revision is frozen: `eda.lc status` fails when its
content changes (review marks excluded); `revise` opens N+1 in Draft. A block or board is only as far along as its
lowest part.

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
```

## Layout

```
eda/                     the library: param units wca part check series kicad
parts/<Mfr>/<Value>/     component.toml, <Value>.kicad_sym, .kicad_mod, .step (catalog.csv, calc.py for series)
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

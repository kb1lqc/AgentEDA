# AgentEDA

An AI-maintained KiCad parts library with worst-case analysis data. You use it entirely through Claude Code: you say
what you want, Claude imports and checks parts with deterministic scripts (and writes new scripts, with tests, when a
step repeats), and you spend your time on judgement: reviewing the few numbers that move a margin, and designing.

- One directory per manufacturer part number: a `component.toml` with every number cited to a datasheet page and its
  conditions, plus the KiCad symbol, footprint and STEP model.
- Worst-case analysis on those numbers, so results trace back to a cited row.
- A review mark per row, bound to the row's content: any edit makes it stale, so a mark never outlives the data you
  approved.
- Blocks and boards live in a separate Blocks library, not here.

## Start

1. Open a terminal in this directory (the one holding `CLAUDE.md`) and run `claude`. Start it here: Claude Code loads
   the rules and the commands from the directory it starts in.
2. Type `/setup` the first time. Claude creates the Python environment and runs the tests. It asks before installing
   anything on your system (poppler, for reading datasheet PDFs).
3. Use the commands below, or just ask in plain words.

| Command | What happens |
|---|---|
| `/setup` | Python 3.12+ environment, working folders, poppler check, runs the tests |
| `/status` | Test and check results, parts with no datasheet URL, rows waiting for review |
| `/import-part <Mfr> <Value> [<datasheet-url>]` | Imports a part from the vendor files and its datasheet; it ends `unreviewed` |
| `/review [<Value>]` | Shows each row with its cited datasheet page and crop (asks for the PDF if it is missing); stamps the rows you approve |

### Drag and drop

Drag a datasheet PDF into the Claude Code prompt (in most terminals this pastes its file path) when you:
- **import a part**: `/import-part TexasInstruments INA821IDGK`, then drop the PDF. The URL is optional.
- **review a part whose datasheet is missing**: Claude asks for the PDF and files it where the part expects it. You
  can also just say "here is the datasheet for the ERJ-3EKF" and drop it.

Claude copies the PDF into the git-ignored `docs/datasheets/` itself; where the PDF came from does not matter. If your
client attaches the PDF without a file path, Claude tells you and asks for the path or a URL, because the scripts read
the file from disk. Excel files are not supported yet; export a catalog as CSV.

Worked conversations for each of these: **[docs/EXAMPLES.md](docs/EXAMPLES.md)**.

## What you do, what Claude does

| You | Claude |
|---|---|
| Say what part or analysis you want | Runs the scripts, reads the datasheet pages, fills the rows, reports a verdict line and at most five findings |
| Download the vendor symbol, footprint and STEP in your browser (vendor sites need your login) and say where they are; drag the datasheet PDF into the prompt, or give its URL | Copies them into place, indexes the datasheet, checks every pin against it |
| Decide which rows are OK, in chat | Shows the evidence; stamps only the rows you name, after your approval at the permission prompt |
| Decide trade-offs and release | Never stamps on its own, never guesses a number: a missing number is an open item |

## Review marks

A reviewed row carries `reviewed = "<who> <YYYY-MM-DD> <hash12>"` in its own table; the hash covers the row without
the mark (the pin table's mark is under `[pins]`, the footprint's under `[footprint]` and hashes the `.kicad_mod`
file). Three states:

- `reviewed`: the hash matches today's row.
- `stale`: the row was edited after review. Review it again.
- `unreviewed`: no mark.

"Reviewed" is the one word for a parameter row, the pin table, the footprint, a part and a component. A part is fully
reviewed when none of its rows is left unreviewed or stale. You can confirm in your own words ("OK", "verified",
"correct"), as long as you name the rows or mean the list Claude just showed; Claude restates the rows before it
stamps.

A hook (`.claude/hooks/guard_review.py`) makes Claude ask before any command or edit that writes a mark, so the
permission prompt is always your approval.

## What is in the repository

```
parts/<Mfr>/<Value>/     component.toml, <Value>.kicad_sym, .kicad_mod, .step (calc.py, catalog.csv, variants.toml)
parts/series_used.toml   series part numbers used in designs (created when first needed)
eda/                     the scripts Claude runs (units, parts, checks, review, import, datasheet extraction, worst case)
tests/                   pytest, including the documented examples
docs/EXAMPLES.md         conversations showing every feature
docs/CLI.md              script and API reference, for Claude
docs/vendor/, docs/datasheets/, out/    vendor downloads, datasheet PDFs, generated crops: git-ignored
.claude/                 settings, the review guard hook and the slash commands above
CLAUDE.md                the rules Claude follows here
```

`component.toml` holds `[part]`, `[[pin]]` and `[param.<key>]` rows (`min`/`typ`/`max`, `unit`, `conditions`, `cite`).
Series passives (ERJ, ERA, WSK resistors; GCM capacitors) are one directory per series; a part with `calc.py` carries
its datasheet equations; a family directory with `variants.toml` holds several orderable values.

The command-line tools exist for Claude to run, and [docs/CLI.md](docs/CLI.md) documents them for Claude. You do not
need them.

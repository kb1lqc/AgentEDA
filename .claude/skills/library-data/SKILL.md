---
name: library-data
description: Use when bringing data into the library for many parts at once (a vendor tool, website, catalog or CSV export), or when writing or changing a script in eda/ that fetches, reduces or checks part data.
---

# Library data by script

For data that covers a series or the whole library. One part from its datasheet follows `/import-part`. Rules on numbers, cites and
gates are in `CLAUDE.md`. Worked example: `eda/simsurfing.py`, `tests/test_simsurfing.py`.

## Before writing code
- **Is there a gap?** Check which rows the library holds and whether an analysis reads them. The datasheet may already print a limit, which beats a
  typical curve.
- **May we take it, and may we publish it?** Read the source's licence and its site terms. This repository is public, and pushing a
  branch publishes. Quote the terms to the engineer and get a yes before the push, not before the merge.
- **Name what the data is:** limit, typical, or test limit (with its hours and conditions). Never store a typical value as min or max.
- Agree with the engineer on scope, reference values to check against, and what stops the run.

## Shape of the script
Four steps, each a subcommand, so each can be rerun alone:
1. `fetch` saves the source's own files, git-ignored. It is resumable, prints one line per part, and exits 1 on any failure.
2. `reduce` turns them into one sorted file per series. The same input gives the same bytes. State the reduction rule and measure its error.
3. `show` prints one value with its source.
4. `check` is offline and runs from `eda.check`: every part has data or a recorded reason, numbers are finite and plausible, no row is an orphan.

- A browser helper only clicks and saves. Python decides what to ask for and whether a file is good.
- Accept a file only when its own header names the part and conditions requested. Retry once, then report.
- Wait for a visible sign that the data has arrived, never for a fixed time.
- Record why data is missing (not listed, not offered, source holds zeros). Never fill in from a similar part.
- The accessor in `eda.part` carries source and conditions, raises outside the data, and changes no existing result: an analysis opts in.
- A new data file joins the part's content hash (`eda.lc`). If that would change a frozen revision, stop and ask.
- Tests use small made-up files, never the vendor's.

## Running it
- **Trial first.** Take about five parts end to end, one of them known to be awkward, and compare with the reference values. Then run the rest.
- **Processes, not agents.** Repeated work is a script; agents add cost and no accuracy. Run in parallel only as far as the source and
  the engineer allow, with separate part names per process. If the source refuses or slows down, stop them all.
- **A pattern of odd results is a bug until explained.** When many parts fail or come back empty, stop, reproduce one alone by another route
  and find the cause. Look at the results during the run, not only at the end.
- **Verify by a second route:** a reference value, a second curve that must agree at one point, a page image. The same code run
  twice proves nothing but determinism.
- Say in the report what was fetched, missing and failed, and what was not checked.

## Handing work to another session
Write a prompt that stands alone: goal and why, scope and what is out, facts already checked with their date, traps met, reference values
from a command run today, how to finish, and the few cases that need a question. State what is approved (branch, PR, licence) and what is not.

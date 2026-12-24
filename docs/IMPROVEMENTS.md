# Improvements and defects waiting for a decision

Found while other work was done, not acted on. Claude adds an entry with its evidence and asks the engineer; an entry
is deleted when it is done or declined. Numbers come from the script or page named with them.

## Defects

1. **Parts without a 3D model:** BSC040N10NS5, ISC750P10LM, GCM31C, WSK2512, WSK2512-LOW, WSK2512R0250D have none;
   LTC4364MS and INA821IDGK have theirs embedded in the footprint, which `eda.step` does not read.
2. **LTC4364MS datasheet in later cloud sessions:** analog.com refuses the download, so each new cloud session needs the PDF
   uploaded again (Rev. B, sha256 in the part's `lifecycle.toml`) until a URL that serves the same file is recorded.

## Improvements

3. **STM32H723 rows still open.** `eda.intake questions STM32H723ZET6` lists them: most are package drawings of the
   sheet, limits printed as formulas of a clock period, or cells such as `80/66`. They need a decision each.
4. **Faster block analysis.** One full run of the HighSideSwitchMonitor analysis takes several seconds, and tests, README and report each
   repeat it. A shared cache would help, but editing `analysis.py` changes the block's content hash, so it is a revision.
5. **Reread the other graph rows** (WSK) with `eda.extract.curves` where the graph is drawn as lines.
6. **Symbol-font units.** onsemi datasheets give `m` for a printed µ and `W` for Ω in their text. The page image shows the
   difference, and today each such row is a question; the script could take the unit from the image.
7. **Conditions stacked over several lines** (Texas Instruments: one limit per line inside one cell) are questions today and
   could be split by script.
8. **Land patterns still read by hand:** power packages with a drain tab (Infineon, onsemi, ST PowerFLAT), exposed pads,
   ball grids, chip parts. A drawing with one row of pads fits a wrong scale by chance (BSC040N10NS5: the stencil opening
   0.4 x 0.825 mm instead of the copper 0.5 x 0.925 mm), so `eda.extract.landdraw` refuses them.
9. **Current-sense resistors (WSK2512):** the sister reader finds 1 of 39 rows for WSK2512 and 1 of 42 for WSK2512-LOW. Their
    sheet needs its own rule; worth it only if more parts of that kind are coming.
10. **Resistor tolerance is measured at 20 degC, the TCR from 25 degC.** The Panasonic sheets state the resistance test at 20 degC (ERA catalog p.21,
    ERJ p.11) and the T.C.R. test from +25 degC. `eda.resistor` and HighSideSwitchMonitor take both at 25 degC, which leaves out 5 degC x TCR: 0.0125 % for
    ERA, 0.05 % for ERJ. Counting from 20 degC would widen every window by that much and change the block's margins, so it is the engineer's decision.

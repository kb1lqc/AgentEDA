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
10. **Tables the row reader drops without a question.** On the LM656x5-Q1 sheet `eda.extract.rows` returns no row for any of the 13 lines of
    6.3 Recommended Operating Conditions (p.6), the HBM and corner-pin ESD lines (p.6), and four current-limit and hiccup lines (p.8);
    `eda.intake` therefore asks nothing about them. A count of the printed lines against the rows read would turn each gap into a question.
11. **Coilcraft inductance curves.** `eda.extract.curves` cannot read the L vs current graphs of the XAL60xx sheet (p.3: tick labels do not
    stand at grid lines), so the library holds only the 30 % drop point (`isat`).
12. **Abracon ARJM11A1-009-AB-EW2 has no 3D model.** A STEP file from Abracon would let `eda.step` check it and show how far the EMI fingers stand out.
13. **Draw a symbol by script.** KiCad has no DP83826 symbol, so its box symbol was generated from the pin table once. A command in
    `eda/` that does this from the `[[pin]]` rows would serve the next part without a vendor symbol.
14. **TI tables with section headings** (DP83826 supply, timing and crystal tables): the row reader drops the heading that tells two
    equal rows apart, and garbles subscripts such as `I(VDDIO=3V3)`. Those rows were written by hand from the page images.
15. **`eda.readme` passes over a `{{...}}` it cannot parse.** `{{2*name}}` (constant first) was left as raw text in the generated page with
    a PASS. It should stop on any `{{` left over.

# Improvements and defects waiting for a decision

Found while other work was done, not acted on. Claude adds an entry with its evidence and asks the engineer; an entry
is deleted when it is done or declined. Numbers come from the script or page named with them.

## Defects

1. **A block's part values are stored twice and nothing compares them.** `topology.toml` holds each resistor and
   capacitor as an MPN (`[role]`) and again as a number (`[design]`). The analysis reads only the number, `eda.netcheck`
   only the MPN. Tried on a copy of INA229HighSideMonitor: with a 50 mohm shunt (WSK2512R0500DEA) in the topology and on
   the drawn sheet and `rshunt_ohm` left at 0.01, `eda.report` (8 of 8), `eda.netcheck`, `eda.check`, `eda.stress` and all
   19 block tests pass. With `rshunt_ohm` = 0.05 three requirements fail: VSENSE-HEADROOM -140 mV, SHUNT-POWER -812 mW,
   SHUNT-ELEMENT-T -82 degC. The other way round (number changed, MPN not) only the saved-number tests fail, and for
   `r_alert_ohm` no test does. TPS48000HighSideSwitch is built the same way (15 roles). Today all 18 pairs agree. The library part an
   analysis loads (`load("WSK2512")`) is a third copy, of `[role] part`. Fix: a check, run by `eda.check` and
   `eda.report`, that decodes each role's MPN (`eda.series.decode`) and compares value, tolerance, voltage and dielectric with
   the `[design]` keys the role names (`design = {value = "rshunt_ohm", tolerance = "rshunt_tol"}`). `--design` what-ifs
   stay allowed and say that the MPN no longer fits.
2. **Parts without a 3D model:** BSC040N10NS5, ISC750P10LM, GCM31C, WSK2512, WSK2512-LOW, WSK2512R0250D have none;
   LTC4364MS and INA821IDGK have theirs embedded in the footprint, which `eda.step` does not read.
3. **LTC4364MS datasheet:** analog.com did not answer the download; the PDF has to be uploaded.

## Improvements

4. **STM32H723 rows still open.** `eda.intake questions STM32H723ZET6` lists them: most are package drawings of the
   sheet, limits printed as formulas of a clock period, or cells such as `80/66`. They need a decision each.
5. **Faster block tests.** The TPS48000HighSideSwitch tests take 10 of the 14 s of `eda.gates`; most of it is one repeated
   thermal sum (`zth`) in `analysis.py`. Editing that file changes the block's content hash, so it is a revision.
6. **Reread the other graph rows** (LTC4364, WSK) with `eda.extract.curves` where the graph is drawn as lines.
7. **Symbol-font units.** onsemi datasheets give `m` for a printed µ and `W` for Ω in their text. The page image shows the
   difference, and today each such row is a question; the script could take the unit from the image.
8. **Conditions stacked over several lines** (Texas Instruments: one limit per line inside one cell) are questions today and
   could be split by script.
9. **Land patterns still read by hand:** power packages with a drain tab (Infineon, onsemi, ST PowerFLAT), exposed pads,
   ball grids, chip parts. A drawing with one row of pads fits a wrong scale by chance (BSC040N10NS5: the stencil opening
   0.4 x 0.825 mm instead of the copper 0.5 x 0.925 mm), so `eda.extract.landdraw` refuses them.
10. **Current-sense resistors (WSK2512):** the sister reader finds 1 of 39 rows for WSK2512 and 1 of 42 for WSK2512-LOW. Their
    sheet needs its own rule; worth it only if more parts of that kind are coming.

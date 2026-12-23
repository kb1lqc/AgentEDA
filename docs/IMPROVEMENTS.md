# Improvements and defects waiting for a decision

Found while other work was done, not acted on. Claude adds an entry with its evidence and asks the engineer; an entry
is deleted when it is done or declined. Numbers come from the script or page named with them.

## Defects in the library

1. **INA229AIDGS 3D model stands on its edge.** `eda.step INA229AIDGS`: lowest point at z = -2.46 mm; it lies flat with
   the model turned (xyz 90 0 90) and raised 0.41 mm, or (270 0 90) and 0.69 mm (one of the two is upside down: look at
   the pin 1 mark). The fix edits the footprint file, so its review mark becomes stale.
2. **Four resistor models are too tall.** `eda.step`: ERA-2AEB, ERJ-2RKF, ERJ-3EKF and ERA-6AEB models are 0.71 mm high;
   the datasheet bodies are at most 0.4, 0.4, 0.55 and 0.6 mm. Wrong for clearance checks. Needs other vendor models.
3. **One graph value looks misread.** ISC035N10NM5LF2 `soa_tc125_100ms_12v` is stored as 13.7 A; the drawn curve
   (`eda.extract.curves`, DS p.7 Diagram 4) gives 14.2 A. The other 104 graph rows of the part agree within 2 %. The
   stored value is the lower one. An analysis reads it (TPS48000HighSideSwitch), so the change moves a margin.
4. **Parts without a 3D model:** BSC040N10NS5, ISC750P10LM, GCM31C, WSK2512, WSK2512-LOW, WSK2512R0250D have none;
   LTC4364MS and INA821IDGK have theirs embedded in the footprint, which `eda.step` does not read.
5. **LTC4364MS datasheet:** analog.com did not answer the download; the PDF has to be uploaded.

## Improvements

6. **Rows the library does not hold.** The table reader found printed rows no stored row covers, for example the INA229
   timing table (p.7), INA241 gain error drift, and up to about 350 STM32H723 rows. `eda.intake fill` would add them, unreviewed.
7. **Faster block tests.** The TPS48000HighSideSwitch tests take 10 of the 14 s of `eda.gates`; most of it is one repeated
   thermal sum (`zth`) in `analysis.py`. Editing that file changes the block's content hash, so it is a revision.
8. **Reread the other graph rows** (LTC4364, WSK) with `eda.extract.curves` where the graph is drawn as lines.
9. **Symbol-font units.** onsemi datasheets give `m` for a printed µ and `W` for Ω in their text. The page image shows the
   difference, and today each such row is a question; the script could take the unit from the image.
10. **Conditions stacked over several lines** (Texas Instruments: one limit per line inside one cell) are questions today and
    could be split by script.
11. **Land patterns** are read from Texas Instruments drawings only. ST, Infineon and passives use other drawing styles.
12. **Resistor series** gain less from their sister parts than capacitors: all sizes share one catalog and its tables
    merge cells. Leaving one part out at a time, the ERA sizes got 11 to 14 of 27 rows and the ERJ sizes none, against
    28 to 57 rows for the capacitor sizes with the best matches.

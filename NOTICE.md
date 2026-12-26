# Third-party library files

[NOTICE](NOTICE) says which licence covers what in this repository. This page lists the library files that come from someone else.

Everything not listed here was drawn for this library by its scripts from the makers' datasheets.

## From a maker or a library vendor, to be replaced

These files stay under their owners' terms; the licences of this repository do not cover them.

| Part | File | What replaces it |
|---|---|---|
| `AnalogDevices/LTC4364MS` | 3D model | a drawing, once the datasheet with the MS package outline is here (analog.com refuses the download) |
| `TexasInstruments/INA241DGK` | 3D model | a drawing, once the datasheet revision is settled (docs/IMPROVEMENTS.md, 12) |
| `Wurth/150060RS75000` | 3D model | a drawing: a chip LED shape for `eda/step_shapes.py` |
| `NorComp/182-009-113R531`, `-213R531`, `182-015-113R531`, `-213R531`, `182-025-113R531`, `-213R531` | 3D model | a drawing: a D-sub shape |
| `AndersonPower/ASMPR45-1X2-RK` | 3D model | a drawing: a power pole shape |

## From the KiCad libraries

These files come from the [KiCad libraries](https://www.kicad.org/libraries/) (symbols 10.0.0, footprints 9.0.0, 3D models), by the KiCad
library contributors, licensed [CC-BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) with the
[KiCad libraries exception](https://www.kicad.org/libraries/license/): a design that uses them carries no obligation. Sharing the library files
themselves keeps this licence and this notice. Each file was renamed to its part; "edited" means the pads were set to the maker's drawing.

| Part | Symbol | Footprint | 3D model |
|---|---|---|---|
| `CK/PTS810SJK250SMTRLFS` | `SW_Push` | `SW_SPST_PTS810` | `SW_SPST_PTS810` |
| `Wurth/150060RS75000` | `LED` | `LED_0603_1608Metric`, edited | from Wurth |
| `Abracon/ABM8-25.000MHZ-10-D1G-T` | `Crystal_GND24` | `Crystal_SMD_Abracon_ABM8G-4Pin_3.2x2.5mm`, edited | `Crystal_SMD_Abracon_ABM8G-4Pin_3.2x2.5mm` |
| `Samtec/FTSH-105-01-L-DV-K-P` | `Conn_02x05_Odd_Even` | drawn for this library | drawn for this library (`eda.step draw`) |
| `TexasInstruments/TPD4E05U06DQA` | `TPD4E05U06DQA` (body of `TPD4EUSB30`), 10.0.9 | `USON-10_2.5x1.0mm_P0.5mm`, 10.0.9, edited | `USON-10_2.5x1.0mm_P0.5mm`, 10.0.9 |
| `TexasInstruments/DP83826ERHB` | drawn for this library | `Texas_RHB0032M`, 10.0.9, edited | drawn for this library (`eda.step draw`) |
| `GCT/USB4105-GF-A` | `USB_C_Receptacle_USB2.0_16P`, 10.0.9 | `USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal`, 10.0.9 | `USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal`, 10.0.9 |
| `Abracon/ARJM11A1-009-AB-EW2` | `RJ45_Bel_SI-60062-F`, 10.0.9, pins renumbered and named | `RJ45_Bel_SI-60062-F`, 10.0.9, edited | drawn for this library (`eda.step draw`) |
| `Abracon/ABM8-25.000MHZ-20-D1X-T` | `Crystal_GND24` | `Crystal_SMD_Abracon_ABM8G-4Pin_3.2x2.5mm`, edited | `Crystal_SMD_Abracon_ABM8G-4Pin_3.2x2.5mm` |
| `Abracon/ASE-50.000MHZ-LR-T` | `ASE-xxxMHz` | `Oscillator_SMD_Abracon_ASE-4Pin_3.2x2.5mm` | drawn for this library (`eda.step draw`) |
| `Coilcraft/XAL6060` | `L`, 10.0.9, pin 1 dot added | `L_Coilcraft_XAL6060-XXX`, 10.0.9, pin 1 bar added | `L_Coilcraft_XAL6060-XXX`, 10.0.9 |
| `Coilcraft/XAL6030` | `L`, 10.0.9, pin 1 dot added | `L_Coilcraft_XAL6030-XXX`, 10.0.9, pin 1 bar added | `L_Coilcraft_XAL6030-XXX`, 10.0.9 |
| `TexasInstruments/LM5164` | `LM5164DDA`, 10.0.9 | `SOIC-8-1EP_3.9x4.9mm_P1.27mm_EP2.95x4.9mm_Mask2.71x3.4mm`, 10.0.9, edited | `SOIC-8-1EP_3.9x4.9mm_P1.27mm_EP2.41x3.05mm`, 10.0.9 |
| `TexasInstruments/LM5163` | `LM5164DDA`, 10.0.9 | `SOIC-8-1EP_3.9x4.9mm_P1.27mm_EP2.95x4.9mm_Mask2.71x3.4mm`, 10.0.9, edited | `SOIC-8-1EP_3.9x4.9mm_P1.27mm_EP2.41x3.05mm`, 10.0.9 |
| `TexasInstruments/LM5164-Q1` | `LM5164DDA`, 10.0.9 | `SOIC-8-1EP_3.9x4.9mm_P1.27mm_EP2.95x4.9mm_Mask2.71x3.4mm`, 10.0.9, edited | `SOIC-8-1EP_3.9x4.9mm_P1.27mm_EP2.41x3.05mm`, 10.0.9 |
| `TexasInstruments/LM5163-Q1` | `LM5164DDA`, 10.0.9 | `SOIC-8-1EP_3.9x4.9mm_P1.27mm_EP2.95x4.9mm_Mask2.71x3.4mm`, 10.0.9, edited | `SOIC-8-1EP_3.9x4.9mm_P1.27mm_EP2.41x3.05mm`, 10.0.9 |
| `TDK/CKG57NX7R2A106M500JJ` | same body as `Murata/GCM32E` in this library | drawn for this library | drawn for this library (`eda.step draw`) |
| `Honda/HDRA-EC68LFDT2+` | drawn for this library | drawn for this library | drawn for this library (`eda.step draw`) |
| `Honda/HDRA-EC68FDT+` | drawn for this library | drawn for this library | drawn for this library (`eda.step draw`) |
| `TexasInstruments/THVD1452D` | `ADM1491EBR`, 10.0.9, pins renamed | `SOIC-14_3.9x8.7mm_P1.27mm`, 10.0.9, edited | `SOIC-14_3.9x8.7mm_P1.27mm`, 10.0.9 |
| `TexasInstruments/TCAN3404DQ1` | `TCAN334`, 10.0.9 | `SOIC-8_3.9x4.9mm_P1.27mm`, 10.0.9, edited | `SOIC-8_3.9x4.9mm_P1.27mm`, 10.0.9 |
| `TexasInstruments/XTR111AIDGQ` | `XTR111AxDGQ`, 10.0.9 | `MSOP-10-1EP_3x3mm_P0.5mm_EP2.2x3.1mm_Mask1.83x1.89mm`, 10.0.9, edited | `MSOP-10-1EP_3x3mm_P0.5mm_EP1.68x1.88mm`, 10.0.9 |
| `NorComp/182-009-113R531` | `DE9_Pins_MountingHoles`, 10.0.9, pins renamed | drawn for this library | from NorComp |
| `NorComp/182-015-113R531` | `DA15_Pins_MountingHoles`, 10.0.9, pins renamed | drawn for this library | from NorComp |
| `NorComp/182-025-113R531` | `DB25_Pins_MountingHoles`, 10.0.9, pins renamed | drawn for this library | from NorComp |
| `NorComp/182-009-213R531` | `DE9_Socket_MountingHoles`, 10.0.9, pins renamed | drawn for this library | from NorComp |
| `NorComp/182-015-213R531` | `DA15_Socket_MountingHoles`, 10.0.9, pins renamed | drawn for this library | from NorComp |
| `NorComp/182-025-213R531` | `DB25_Socket_MountingHoles`, 10.0.9, pins renamed | drawn for this library | from NorComp |
| `AndersonPower/ASMPR45-1X2-RK` | `Conn_01x02_MountingPin`, 10.0.9, pins renamed | drawn for this library | from Anderson Power (1336G1 in its housing, placed twice and coloured) |
| `Cliff/S16N-PC` | `Conn_01x01_Socket`, 10.0.9 | `Banana_Cliff_FCR7350R_S16N-PC_Horizontal`, 10.0.9, edited (post holes plated) | `Banana_Cliff_FCR7350R_S16N-PC_Horizontal`, 10.0.9 |

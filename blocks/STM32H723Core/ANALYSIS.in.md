# STM32H723Core: Analysis

The math behind the numbers in the [README](README.md). [analysis.py](analysis.py) computes every value on this page.

- Values are worst case. **(E)** marks an estimate: it uses a typical curve, an assumed value or a simplified model.
- Datasheet pages for the part data are in each part's `component.toml`. The reason for each design value is in [topology.toml](topology.toml).
- A **hand check** is a closed-form answer for a result the analysis gets another way. The page cannot be generated if the two drift apart.
- The method and this format are the same for every block: [BLOCK_ANALYSIS.md](../../docs/BLOCK_ANALYSIS.md).

## Claims

| README claim | Value | Math |
|---|---|---|
| Supply current | {{i_total_ma:.0f}} mA | [Supply Current](#supply-current) |
| Junction temperature | {{tj_hi:.0f}} °C | [Junction Temperature](#junction-temperature) |
| Heat with the junction at or below 105 °C | {{p105:.2f}} W | [Board Cooling](#board-cooling) |
| Board to air at 40, 50 and 60 °C air, rounded down | {{theta_at_40:.0f}}, {{theta_at_50:.0f}}, {{theta_at_60:.0f}} °C/W | [Board Cooling](#board-cooling) |
| Capacitance a board may add at `VREF` | {{design.cvref_board_max_f*1e6:g}} µF | [Reference Capacitor](#reference-capacitor) |
| `VREF` capacitance | {{least.VREF-CAP-MIN*1e6:.2f}} to {{most.VREF-CAP-MAX*1e6:.2f}} µF | [Reference Capacitor](#reference-capacitor) |
| Boot pin below its limit | {{margin.BOOT-LOW:.2f}} V | [Boot Level](#boot-level) |
| `SCLK` high time | {{least.SPI-EDGE*1e9:.1f}} ns | [SPI Edges](#spi-edges) |
| Crystal start-up | {{most.XTAL-START*1e3:.2f}} mA/V | [Crystal Start-Up](#crystal-start-up) |
| LED current | {{most.LED-I*1e3:.2f}} mA | [LED Current](#led-current) |
| Reading {{design.n_spi:g}} SPI chips | {{most.SPI-READ*1e6:.0f}} µs | [SPI Time](#spi-time) |

Part numbers such as R3 are in the README's figures: C20 and C24 with the [ports](README.md#ports), the others with the
[clock, reset, boot, debug and SPI circuits](README.md#clock-reset-boot-debug-and-spi).

## Supply Current

**Requirements:** `I-BLOCK`, `IDD-SUM`, `IDD-PIN`

The current the block takes from `V3V3` with everything on. The port term charges the SPI and Ethernet lines **(E)**:

```math
I = I_{run} + I_{USB} + I_{VREF} + I_{ports} + I_{LED}
```
```math
I = {{i_run_ma:g}} + {{i_usb_ma:g}} + {{i_ref_ma:g}} + {{i_ports_ma:.2f}} + {{design.i_led_max_a*1e3:g}} = \mathbf{ {{i_total_ma:.1f}}\ mA}
```

The run current is the datasheet maximum at 125 °C junction, so it is higher than the chip draws at the temperature found below. The {{n_vdd}} VDD
pins carry {{i_vdd_ma:.1f}} mA of the total, {{most.IDD-PIN*1e3:.1f}} mA each if they share equally **(E)**. Highest supply voltage is worst.

## Junction Temperature

**Requirements:** `TJ-MAX`

The chip's heat flows into the board, so the junction is judged from the board temperature at the package:

```math
P = V\,(I_{run} + I_{USB} + I_{ports}) + (V - V_{REF})\,I_{VREF} + V_{pin}\,I_{LED}
```
```math
P = {{v_hi:.3f}} \cdot ({{i_run_ma:g}} + {{i_usb_ma:g}} + {{i_ports_ma:.2f}})\,mA + ({{v_hi:.3f}} - {{v_ref_min:.4g}}) \cdot {{i_ref_ma:g}}\,mA + {{v_drop:g}} \cdot {{design.i_led_max_a*1e3:g}}\,mA = {{p_hi:.3f}}\ W
```
```math
T_J = T_{board} + \theta_{JB}\,P = {{design.ta_max_c:g}} + {{theta_jb:g}} \cdot {{p_hi:.3f}} = \mathbf{ {{h_tj:.1f}}\ °C}
```

Highest supply voltage and board temperature are worst. Loads on the I/O pins add heat that is not counted here.

## Board Cooling

**Requirements:** none, the board has to provide it

How well the board must shed the chip's heat to keep {{design.ta_max_c:g}} °C at the package. The junction stays below 105 °C, so the run current is
the {{i_run105_ma:g}} mA of that datasheet row, which makes the heat {{p105:.3f}} W:

```math
\theta = \frac{T_{board} - T_{air}}{P} = \frac{ {{design.ta_max_c:g}} - 50}{ {{p105:.3f}} } = \mathbf{ {{theta_50:.1f}}\ °C/W}\ at\ 50\ °C\ air
```

## Reference Capacitor

**Requirements:** `VREF-CAP-MIN`, `VREF-CAP-MAX`

The internal reference is stable only with {{limit.VREF-CAP-MIN*1e6:g}} to {{limit.VREF-CAP-MAX*1e6:g}} µF on `VREF`. Tolerance and temperature multiply:

```math
C_{min} = (C_{20} + C_{24})(1 - tol)(1 - tc) = ({{design.cvref_f*1e6:g}} + {{design.cvref_hf_f*1e6:g}}) \cdot {{k_lo:.3f}} = \mathbf{ {{least.VREF-CAP-MIN*1e6:.3f}}\ µF}
```
```math
C_{max} = (C_{20} + C_{24})(1 + tol)(1 + tc) + C_{board} = ({{design.cvref_f*1e6:g}} + {{design.cvref_hf_f*1e6:g}}) \cdot {{k_hi:.3f}} + {{design.cvref_board_max_f*1e6:g}} = \mathbf{ {{most.VREF-CAP-MAX*1e6:.3f}}\ µF}
```

The minimum has nothing added by the board. Capacitance lost to DC voltage and aging is not included.

## Boot Level

**Requirements:** `BOOT-LOW`

With SW1 released, pin leakage through R3 must not lift `BOOT0` above its low threshold:

```math
V_{IL} - I_{leak} R_3 = (0.19 \cdot {{v_lo:.3f}} + 0.1) - {{ilkg_ua:g}}\,µA \cdot {{design.r_boot_ohm*1e-3:g}}\,k\Omega \cdot {{r_k_hi:.4f}} = \mathbf{ {{margin.BOOT-LOW:.3f}}\ V}
```

Lowest supply voltage and highest R3 are worst.

## SPI Time

**Requirements:** `SPI-READ`

Reading {{design.n_spi:g}} chips once, {{design.spi_bits:g}} bits in {{design.spi_frames:g}} frames each, without firmware delays:

```math
t = n\left(\frac{bits}{f} + frames \cdot t_{gap}\right) = {{design.n_spi:g}}\left(\frac{ {{design.spi_bits:g}} }{ {{design.spi_hz*1e-6:g}}\,MHz} + {{design.spi_frames:g}} \cdot {{design.t_spi_gap_s*1e9:g}}\,ns\right) = \mathbf{ {{most.SPI-READ*1e6:.1f}}\ µs}
```

## SPI Edges

**Requirements:** `SPI-EDGE`

`SCLK` must stay high long enough for the chips after its rising edge **(E)**. The edge charges the bus through the pin and R1:

```math
C = {{design.n_spi:g}} \cdot {{design.c_spi_pin_f*1e12:g}} + {{design.c_spi_trace_f*1e12:g}} + {{c_pin_pf:g}} = {{c_bus_pf:g}}\ pF \qquad t_{edge} = \ln 9\,(R_{pin} + R_1)\,C = 2.197 \cdot {{r_edge:.1f}} \cdot {{c_bus_pf:g}}\,pF = {{t_edge_ns:.1f}}\ ns
```
```math
t_{high} = \frac{1}{2f} - t_{edge} = {{t_half_ns:.1f}} - {{t_edge_ns:.1f}} = \mathbf{ {{least.SPI-EDGE*1e9:.1f}}\ ns}
```

The chips need {{limit.SPI-EDGE*1e9:g}} ns. Chip and wiring capacitance are assumed, so measure the edge on the first board.

## Crystal Start-Up

**Requirements:** `XTAL-START`

The oscillator starts reliably when the crystal needs less gain than the chip guarantees **(E)**:

```math
C_L = \frac{C_{22} + C_{stray}}{2} = \frac{ {{cx_hi_pf:.2f}} + {{design.cx_stray_max_f*1e12:g}} }{2} = {{cl_hi_pf:.2f}}\ pF
```
```math
g_m = 4\,ESR\,(2\pi f)^2 (C_0 + C_L)^2 = 4 \cdot {{esr:g}} \cdot (2\pi \cdot {{f_xtal*1e-6:g}}\,MHz)^2 \cdot ({{c0_pf:g}} + {{cl_hi_pf:.2f}})^2\,pF^2 = \mathbf{ {{most.XTAL-START*1e3:.2f}}\ mA/V}
```

The chip starts crystals that need up to {{limit.XTAL-START*1e3:g}} mA/V. C22 and C23 are equal and at their highest value, and
in series with each other. The {{design.cx_stray_max_f*1e12:g}} pF of pin and wiring capacitance on each side is assumed, so check it against the layout.

## LED Current

**Requirements:** `LED-I`

The LED datasheet gives no minimum forward voltage, so D1 is taken as a short:

```math
I = \frac{V}{R_4} = \frac{ {{v_hi:.3f}} }{ {{design.r_led_ohm*1e-3:g}}\,k\Omega \cdot {{r_k_lo:.4f}} } = \mathbf{ {{most.LED-I*1e3:.2f}}\ mA}
```

## All Requirements

Method: *corners of N* tries every combination of the lowest and highest values of N inputs. *Direct* works from worst values, or searches its
own model, inside the function. Statements are in [requirements.toml](requirements.toml).

{{requirements}}

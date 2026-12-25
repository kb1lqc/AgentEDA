# DP83826EthernetPort

One isolated 10/100 Mbit/s Ethernet port, from the RMII pins of an [STM32H723Core](../STM32H723Core/README.md) block to the RJ45 jack. It runs
from 3.3 V and makes the 50 MHz clock for both sides.

Draft: not reviewed, not built. Values are worst case, and **(E)** marks an estimate. {{n_met}} of {{n_req}} [requirements](requirements.toml)
are met by [analysis](analysis.py), and [ANALYSIS.md](ANALYSIS.md) shows the math. The reason for each part value is in
[topology.toml](topology.toml). [Full schematic](figures/sheet.svg).

> **The jack J1 is accepted for now, not for release** (engineer, 2026-12-25). Stock was thin on 2026-12-25 (68 pieces at one distributor) and no second source is chosen. Its transformer
> ratio is ±3 % where TI asks for ±2 %, and its crosstalk is -30 dB where TI recommends -35 dB at 30 MHz. There is no 3D model, and the size of its shield fingers is not printed.
> Settle this before release.

| Specification | Worst case |
|---|---|
| Supply | {{v_lo:.2f}} to {{v_hi:.2f}} V, including ripple and load steps |
| Supply current, 100 Mbit/s traffic, both LEDs on | {{i_total_ma:.1f}} mA |
| PHY junction with the board at {{design.ta_max_c:g}} °C **(E)** | {{tj_hi:.0f}} °C |
| Second case, board at -40 to 85 °C | every requirement still met |

| Port | Function |
|---|---|
| `V3V3`, `GND` | Supply and ground. `V3V3` must rise from below 0.3 V in 0.5 to 50 ms |
| `CHASSIS` | Jack shield and cable terminations. **Bond it to the enclosure at the jack** |
| `RMII_REF_CLK` | 50 MHz clock to the MCU, one pin only |
| `RMII_TX_EN`, `RMII_TXD0`, `RMII_TXD1` | Transmit data from the MCU |
| `RMII_CRS_DV`, `RMII_RXD0`, `RMII_RXD1` | Receive data to the MCU |
| `RMII_MDC`, `RMII_MDIO` | PHY registers, address 0 |
| `PHY_RST_N` | Low resets the PHY, which then reads its modes again, except the one R4 sets |

## PHY and Clock

{{figure phy | PHY with its mode resistors, 50 MHz oscillator and supply capacitors}}

| Part | Sets |
|---|---|
| R2, R3, R4 | Modes read at reset: RMII, clock from the oscillator, yellow LED on pin 31. R4 is read at power-up only. All other modes are the chip's defaults: auto-negotiation and automatic cable crossover on |
| Y1, R9, R10 | One clock for the PHY and the MCU, {{ppm:.0f}} ppm off at most (limit {{limit.CLK-PPM*1e6:g}}) |
| R1 | Level of the signal on the cable. A 0.1 % part, because a 1 % part drifts past TI's 1 % limit |
| R5 | Pull-up TI requires on `RMII_MDIO` |

**Two rules for the board.** Clock and data arrive within {{design.t_skew_s*1e9:g}} ns of each other; the MCU's input hold time then has {{margin.RMII-RX-HOLD*1e9:.1f}} ns left.
All 50 MHz wiring together stays below {{design.c_clk_trace_f*1e12:g}} pF **(E)**.

## Jack and Protection

{{figure jack | Jack with its transformer, ESD protection, LEDs and chassis coupling}}

- **Green LED:** link and traffic. **Yellow LED:** 100 Mbit/s. Each takes at most {{i_led_ma:.1f}} mA, even shorted.
- **Static discharge on the shield** goes to the enclosure through `CHASSIS`. If the bond is missing, C2 takes it: about {{v_ch:.0f}} V after an
  {{design.v_esd_v*1e-3:g}} kV contact discharge **(E)**, on a {{design.c_ch_rated_v:g}} V part. R8 and R11 bleed it off.
- **D1 protects the signal pairs, but is not proven.** It clamps above the 4 V rating of the PHY pins.
- **Indoor cable only.** Nothing here withstands lightning surge.

## Firmware

1. After power-up wait 50 ms, hold `PHY_RST_N` low for 25 µs or more, then wait 2 ms before the first `RMII_MDC` clock.
2. Never turn on the MCU's pull-ups on `RMII_RXD0`, `RMII_RXD1` or `RMII_CRS_DV`. They would change the modes the PHY reads at reset.
3. Keep `RMII_MDC` at 2.5 MHz or slower.

## Open Risks

- **ESD survival at the jack needs a test.**
- **Oscillator phase noise is not printed, and TI sets a limit.** Ask Abracon.
- **RMII timing rests on assumed wiring.** Measure it on the first board.
- **Reading PHY registers has no hold time to spare on paper.** Wiring delay only helps.
- **A supply dip that stays above 0.3 V** may need a full power cycle.

# DP83826EthernetPort

One isolated 10/100 Mbit/s Ethernet port: a DP83826E transceiver (PHY), its 50 MHz oscillator, and an RJ45 jack with a built-in transformer. It
connects to the RMII pins of an [STM32H723Core](../STM32H723Core/README.md) block and clocks both chips.

Draft: not reviewed, not built. Values are worst case unless called nominal, and **(E)** marks an estimate from a typical value, an assumption or a
model. {{n_met}} of {{n_req}} [requirements](requirements.toml) are met by [analysis](analysis.py), and [ANALYSIS.md](ANALYSIS.md) shows the math. The
reason for each part value is in [topology.toml](topology.toml). [Full schematic](figures/sheet.svg).

> **The jack J1 is accepted for now, not for release** (engineer, 2026-12-25). See [Open Risks](#open-risks).

| Specification | Value |
|---|---|
| Link | 10 or 100 Mbit/s, half or full duplex, auto-negotiated, straight or crossover cable |
| Supply | {{v_lo:.2f}} to {{v_hi:.2f}} V, ripple and load steps included |
| Supply current, 100 Mbit/s traffic, both LEDs on | {{i_total_ma:.1f}} mA, limit {{design.i_block_max_a*1e3:g}} mA |
| Clock error, first year | ±{{ppm:.0f}} ppm, limit ±{{limit.CLK-PPM*1e6:g}} ppm |
| Isolation, jack transformer only | {{v_iso:g}} V DC factory test. **Not a rating of the port:** the cable side also reaches `GND` through a 2 kV capacitor in the jack, `CHASSIS`, C2, R8 and R11 |
| PHY junction at the hottest board **(E)** | {{tj_hi:.0f}} °C |
| Local board temperature | {{design.ta_min_c:g}} to {{design.ta_max_c:g}} °C. Every requirement is also met at -40 to 85 °C |
| Cable | Indoor only. Nothing here withstands a lightning surge |

| Port | Function |
|---|---|
| `V3V3`, `GND` | {{design.v3v3_nom_v:g}} V supply and ground. **`V3V3` must start below {{v_pedestal:g}} V and rise in {{t_ramp_lo_ms:g}} to {{t_ramp_hi_ms:g}} ms** |
| `CHASSIS` | Jack shield and cable terminations. **Bond it to the enclosure at the jack** |
| `RMII_REF_CLK` | 50 MHz clock to the MCU. One pin only |
| `RMII_TX_EN`, `RMII_TXD0`, `RMII_TXD1` | Transmit data from the MCU |
| `RMII_CRS_DV`, `RMII_RXD0`, `RMII_RXD1` | Receive data to the MCU. The PHY also reads its modes from these pins at reset: **no pull-ups on them, in the MCU or on the board** |
| `RMII_MDC`, `RMII_MDIO` | PHY registers, address 0, {{mdc_mhz:g}} MHz or slower. Pull-up included |
| `PHY_RST_N` | Low resets the PHY |

## PHY and Clock

{{figure phy | PHY U1 with its mode resistors, 50 MHz oscillator Y1 and supply capacitors}}

| Set by | Function | Worst case |
|---|---|---|
| Y1, R9, R10 | One clock for the PHY and the MCU | {{most.CLK-LOAD*1e12:.0f}} pF load, limit {{limit.CLK-LOAD*1e12:g}} pF **(E)** |
| R2 | RMII interface | {{h_strap:.2f}} V at the pin, read as high above {{limit.STRAP-HIGH:g}} V |
| R3 | PHY takes its clock from Y1 | Same |
| R4 | Yellow LED on pin 31. Without it the pin puts out a 25 MHz clock | Same. Read at power-up only, not at reset |
| No resistor | Auto-negotiation, automatic crossover, address 0 | {{most.STRAP-LOW:.2f}} V at the pin, read as low below {{limit.STRAP-LOW:g}} V |
| R1 | Signal level on the cable | R1 within ±{{rbias_pct:.2f}} %, limit ±{{design.rbias_tol*100:g}} %. **Do not replace it with a 1 % part:** that can be {{erj_pct:.1f}} % off after its endurance test limit |
| R5 | `RMII_MDIO` pull-up, required by the PHY | |

### RMII Timing

Both chips send and read on the same clock edge, so clock and data must arrive together. **The board must keep them within {{design.t_skew_s*1e9:g}} ns of each
other, and all 50 MHz wiring together below {{design.c_clk_trace_f*1e12:g}} pF.** Route the cable
pairs as 100 Ω differential pairs. Time left after that ([math](ANALYSIS.md#rmii-timing)):

| Direction | Setup time left | Hold time left |
|---|---|---|
| MCU to PHY | {{margin.RMII-TX-SETUP*1e9:.1f}} ns | {{margin.RMII-TX-HOLD*1e9:.1f}} ns |
| PHY to MCU | {{margin.RMII-RX-SETUP*1e9:.1f}} ns | **{{margin.RMII-RX-HOLD*1e9:.1f}} ns** |

## Jack and Protection

{{figure jack | Jack J1 with its transformer, ESD protection D1, LEDs and chassis coupling}}

| Set by | Function | Worst case |
|---|---|---|
| J1 | Isolates the cable pairs. Green LED: link and traffic. Yellow LED: 100 Mbit/s | |
| R6, R7 | LED current | At most {{i_led_ma:.1f}} mA each, with the LED shorted |
| D1 | Clamps static discharge on the signal pairs | Clamps above the 4 V rating of the PHY pins |
| C2 | Couples `CHASSIS` to `GND` for high frequencies | {{v_ch:.0f}} V after an {{design.v_esd_v*1e-3:g}} kV contact discharge **(E)**, rated {{design.c_ch_rated_v:g}} V |
| R8, R11 | Drain charge from `CHASSIS` to `GND`, about 1 MΩ | |

**Leave a gap between the `CHASSIS` and `GND` planes, and never overlap them.** Only C2, R8 and R11 may bridge it.

| Fault | What happens |
|---|---|
| Static discharge on the shield, `CHASSIS` bonded | The enclosure carries it |
| Static discharge on the shield, bond missing | C2 takes it, within its rating **(E)** |
| Static discharge on a signal pair | D1 clamps it. Whether the PHY survives needs a test |
| Pull-up left on at `RMII_RXD0` | The PHY can start without auto-negotiation, forced to 100 Mbit/s |
| Pull-up left on at `RMII_RXD1` | The PHY can start without automatic crossover: some cables then give no link |
| `V3V3` dips but stays above {{v_pedestal:g}} V | The PHY may not restart properly. It may need a full power cycle |

## Firmware

```mermaid
flowchart TD
    P["V3V3 up"] -->|"wait {{t_pwr_ms:g}} ms"| R["PHY_RST_N low for {{t_rst_us:g}} µs or more"]
    R -->|"wait {{t_smi_ms:g}} ms"| C["Check the mode registers"]
    C -->|"wrong"| R
    C -->|"right"| L["Poll register 10h"]
    L -->|"link up, auto-negotiation done"| M["Set the MCU to the same speed and duplex"]
    M --> T["Traffic"]
    T -->|"link down"| L
```

*Start-up and link. The PHY needs no register writes: the resistors set every mode.*

1. **Keep the MCU's pull-ups off** on `RMII_RXD0`, `RMII_RXD1` and `RMII_CRS_DV`, always.
2. **Always reset the PHY after power-up.** Y1 can take {{t_osc_ms:g}} ms to start, and the PHY needs a reset when its clock comes late.
3. Check that the PHY read its modes correctly. If it did not, reset it again, and report a fault after a few tries.

   | Register | Expect | Meaning |
   |---|---|---|
   | 02h PHYIDR1 | 2000h | PHY answers at address 0 |
   | 03h PHYIDR2 | A13xh | DP83826 in ENHANCED mode. The last digit is the chip revision |
   | 17h RCSR | Bits 7 and 5 set | 50 MHz clock input, RMII |
   | 00h BMCR | Bit 12 set | Auto-negotiation on |
   | 19h PHYCR | Bit 15 set | Automatic crossover on |

4. Poll PHYSTS, and set the MCU's Ethernet speed and duplex from it at every link-up. **If they differ, traffic fails or drops packets while the link LED stays on.** The PHY starts looking for a partner only
   about {{t_flp_s:g}} s after a reset (nominal), so do not reset it again before a few seconds have passed.

   | PHYSTS, 10h | 0 | 1 |
   |---|---|---|
   | Bit 0 | No link | Link |
   | Bit 1 | **100 Mbit/s** | **10 Mbit/s** |
   | Bit 2 | Half duplex | Full duplex |
   | Bit 4 | Negotiating | Auto-negotiation done |

5. **Do not use BMSR (01h) for the present link state.** Its link bit holds an old value until it is read. Use it only to find a short link drop
   between two polls.

## Open Risks

- **The jack is not settled.** Stock was 68 pieces at one distributor on 2026-12-25, and no second source is chosen. Its transformer ratio is ±3 % where TI asks for
  ±2 %, and its crosstalk is -30 dB where TI recommends -35 dB at 30 MHz. It has no 3D model, and the size of its shield fingers is not printed. Settle all of this
  before release, and do not order boards before a source and an alternate are confirmed.
- **Static discharge on the signal pairs is not proven.** D1 lets through more than the PHY's rating, and only a test can show that the PHY survives.
- **The jack's capacitor to `CHASSIS` is 1 nF** where TI's circuit shows 10 nF. This is accepted; it can affect radiated noise.
- **Oscillator phase noise is unknown.** TI sets a limit and Y1's datasheet gives no figure. Ask Abracon.
- **RMII timing rests on assumed wiring.** The {{design.t_skew_s*1e9:g}} ns and {{design.c_clk_trace_f*1e12:g}} pF above are limits for the layout, not measurements.
- **Register reads have {{margin.MDIO-READ-HOLD*1e9:g}} ns of hold time to spare on paper.** Wiring delay can only help.
- **Supply dips.** The 3.3 V supply may drop out during a short on a switched load channel, so a dip that stays above {{v_pedestal:g}} V is a real case. TI does not say whether a
  reset alone recovers the PHY.

**On the first board:**

- Measure RMII timing at the receiving chip, against its own 50 MHz clock pin. Received data at the MCU must hold for at least {{limit.RMII-RX-HOLD*1e9:g}} ns after
  the clock edge, and transmit data at the PHY for {{limit.RMII-TX-HOLD*1e9:g}} ns.
- Discharge {{design.v_esd_v*1e-3:g}} kV by contact into the jack shield, then test the signal pairs. Record whether the link recovers by itself, after a reset, or not at all.
- Dip `V3V3` to about 1 V and back. Check whether a reset with `PHY_RST_N` brings the link back.
- Run the longest cable you plan to use at 100 Mbit/s and count receive errors. Errors here can point to the
  jack's two missed figures or Y1's phase noise.

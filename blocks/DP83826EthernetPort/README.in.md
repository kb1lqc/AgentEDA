# DP83826EthernetPort

One isolated 10/100 Mbit/s Ethernet port: a DP83826E transceiver (PHY), its 50 MHz oscillator, and an RJ45 jack with a built-in transformer. It
connects to the RMII pins of an [STM32H723Core](../STM32H723Core/README.md) block and clocks both chips.

{{status}}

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

## Theory of Operation

The MCU handles Ethernet frames as digital data. They reach this block over RMII, a standard seven-wire link between
an MCU and an Ethernet chip. This block turns that data into the signal on the cable, and back. The PHY U1 does the conversion, the
transformer in J1 passes the signal to the cable without a direct connection, and Y1 gives U1 and the MCU the same clock.

```mermaid
flowchart LR
    MCU["MCU"] <-->|"RMII: 2 bits per<br/>50 MHz clock, each way"| U1["PHY U1"]
    U1 <-->|"transmit and<br/>receive pairs"| J1["J1<br/>transformer, RJ45"]
    J1 <--> C["Cable"]
    J1 -.->|"discharge"| D1["D1<br/>clamp to GND"]
    Y1["Y1<br/>50 MHz"] --> U1
    Y1 --> MCU
```

*Signal path.*

1. **Power-up.** U1 reads its operating modes from resistors on its own signal pins, then uses those pins for data. 100 Mbit/s then works without any register
   writes. 10 Mbit/s needs one, for the right signal level.
2. **Finding a link.** U1 first works out whether the cable is straight or crossed. It then trades link pulses, short bursts that list what each end can do, and both ends pick the
   fastest mode they share. The green LED comes on with the link.
3. **Sending.** The MCU raises `RMII_TX_EN` and puts two bits on the data lines for each clock cycle. Two bits at 50 MHz are the 100 Mbit/s of the cable. U1 codes them and drives the
   transmit pair.
4. **Receiving.** U1 corrects for the loss in the cable, recovers the data and hands it to the MCU two bits at a time. `RMII_CRS_DV` (carrier sense and data valid) goes high
   with the data.
5. **Losing the link.** U1 drops the link and starts looking again by itself. Firmware only has to notice and match the new speed.

## PHY and Clock

{{figure phy | PHY U1 with its mode resistors, 50 MHz oscillator Y1 and supply capacitors}}

### How It Works

**One clock.** RMII sends no clock with the data, so both chips must run from the same one. Y1 feeds each chip through its own resistor, R9 and R10, which keeps
reflections on one line off the other. TI calls this follower mode: U1 takes the 50 MHz instead of making it.

**Data rate.** Two data lines carry one bit each per clock cycle:

```math
2\ bits \cdot 50\ MHz = 100\ Mbit/s
```

**Mode resistors.** At power-up, and again at every reset, U1 reads some of its pins as high or low. Weak resistors inside U1 pull these pins down, and R2, R3 and R4
pull three of them up. The yellow LED pin is the exception: it is pulled up inside U1 and must read high, or RMII is not possible. That pin and the R4 pin are read
only at power-up. Each pull-up and the pull-down inside U1 form a divider that must land above the level U1 reads as high. At worst, with leakage:

```math
V_{pin} = \frac{V/R - I_{leak}}{1/R + 1/R_{pd}} = \frac{ {{v_lo:.2f}}/{{r_hi:.0f}} - {{i_phy_ua:g}}\,µA}{1/{{r_hi:.0f}} + 1/{{rpd_lo:g}} } = {{h_strap:.2f}}\ V, \qquad needed\ {{limit.STRAP-HIGH:g}}\ V
```

After that the same pins carry signals. Anything else that pulls on them during reset changes the mode, and that is why the MCU's pull-ups must stay off.

**Bias.** R1 is the bias resistor of U1. TI asks for this value within ±{{design.rbias_tol*100:g}} %. U1 makes its internal supplies from 3.3 V by itself.

| Set by | Function | Worst case |
|---|---|---|
| Y1, R9, R10 | One clock for the PHY and the MCU | {{most.CLK-LOAD*1e12:.0f}} pF load, limit {{limit.CLK-LOAD*1e12:g}} pF **(E)** |
| R2 | RMII interface | {{h_strap:.2f}} V at the pin, read as high above {{limit.STRAP-HIGH:g}} V |
| R3 | PHY takes its clock from Y1 | Same |
| R4 | Yellow LED on pin 31. Without it the pin puts out a 25 MHz clock | Same. Read at power-up only, not at reset |
| No resistor | Auto-negotiation, automatic crossover, address 0 | {{most.STRAP-LOW:.2f}} V at the pin, read as low below {{limit.STRAP-LOW:g}} V |
| R1 | Bias of the PHY | R1 within ±{{rbias_pct:.2f}} %, limit ±{{design.rbias_tol*100:g}} %. **Do not replace it with a 1 % part:** that can be {{erj_pct:.1f}} % off after its endurance test limit |
| R5 | `RMII_MDIO` pull-up, required by the PHY | |

### RMII Timing

Both chips send and read on the same clock edge, so clock and data must arrive together. **The board must keep them within {{design.t_skew_s*1e9:g}} ns of each
other, and all 50 MHz wiring together below {{design.c_clk_trace_f*1e12:g}} pF.** That limit covers the wiring from Y1 to both chips, so keep those two traces to a few
centimeters in total. Route the data lines as 50 Ω traces, under 5 cm if possible and never over 15 cm. Route the cable
pairs as 100 Ω differential pairs. Time left after that ([math](ANALYSIS.md#rmii-timing)):

| Direction | Setup time left | Hold time left |
|---|---|---|
| MCU to PHY | {{margin.RMII-TX-SETUP*1e9:.1f}} ns | {{margin.RMII-TX-HOLD*1e9:.1f}} ns |
| PHY to MCU | {{margin.RMII-RX-SETUP*1e9:.1f}} ns | **{{margin.RMII-RX-HOLD*1e9:.1f}} ns** |

## Jack and Protection

{{figure jack | Jack J1 with its transformer, ESD protection D1, LEDs and chassis coupling}}

### How It Works

**Transformer.** Each pair passes through a 1:1 transformer in J1. The signal crosses as a magnetic field, so the cable and the board can sit at different
voltages. The line resistors that match the cable are inside U1. The center taps, the middles of the board-side windings, go to C3 and C4 and not to 3.3 V, because U1 drives the line with a
voltage, not a current.

**Discharge.** D1 sits on the U1 side of the transformer and shunts a spike on the pairs to `GND`. A discharge into the shield takes another way: from `CHASSIS` to the
enclosure. C2 joins `CHASSIS` to `GND` for fast signals only, which holds down radiated noise, and R8 and R11 let slow charge leak away.
If the enclosure bond is missing, C2 takes the whole discharge. The charge of the test generator spreads over both capacitors **(E)**:

```math
V_{C2} = V_{ESD}\,\frac{C_{ESD}}{C_{ESD} + C_{2,avg}} = {{design.v_esd_v*1e-3:g}}\,kV \cdot \frac{ {{design.c_esd_f*1e12:g}}\,pF}{ {{design.c_esd_f*1e12:g}}\,pF + {{c_avg_nf:.2f}}\,nF} = {{h_ch:.0f}}\ V, \qquad rated\ {{design.c_ch_rated_v:g}}\ V
```

C2 loses capacitance as its voltage rises, so the equation uses its average over the charge-up and not its printed value.

**LEDs.** The two LEDs are wired in opposite directions because their pins are also read at start-up: the green one keeps its pin low, the yellow one
keeps its pin high.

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
    C -->|"wrong, first time"| R
    C -->|"wrong again"| F["Report a fault:<br/>power cycle needed"]
    C -->|"right"| V["Write 4A40h to register 030Eh"]
    V --> L["Poll register 10h"]
    L -->|"link up, auto-negotiation done"| M["Set the MCU to the same speed and duplex"]
    M --> T["Traffic"]
    T -->|"link down"| L
```

*Start-up and link. The resistors set every mode. The one register write is for 10 Mbit/s.*

1. **Set up the MCU pins first.** Set all RMII, `RMII_MDC` and `RMII_MDIO` pins to output speed 10 (OSPEEDR) and turn on the I/O compensation cell. The timing above is specified only that way,
   and at the lowest speed setting the MCU cannot drive 50 MHz data. **Keep its pull-ups off** on `RMII_RXD0`, `RMII_RXD1` and `RMII_CRS_DV`, always.
2. **Always reset the PHY after power-up.** Y1 can take {{t_osc_ms:g}} ms to start, and the PHY needs a reset when its clock comes late.
3. Check that the PHY read its modes correctly. If it did not, reset it once more. If that does not help, report a fault:
   two pins are read only at power-up, so the board must be powered down until `V3V3` is below {{v_pedestal:g}} V. This block cannot do that itself.

   | Register | Expect | Meaning |
   |---|---|---|
   | 02h PHYIDR1 | 2000h | PHY answers at address 0 |
   | 03h PHYIDR2 | A13xh | DP83826 in ENHANCED mode. The last digit is the chip revision |
   | 17h RCSR | Bits 7 and 5 set | 50 MHz clock input, RMII |
   | 00h BMCR | Bit 12 set | Auto-negotiation on |
   | 19h PHYCR | Bit 15 set | Automatic crossover on |

4. **Write 4A40h to register 030Eh after every reset.** TI asks for it for 10 Mbit/s, and its signal level is specified only with it. This register is reached
   in four writes: 001Fh to 0Dh, 030Eh to 0Eh, 401Fh to 0Dh, 4A40h to 0Eh.
5. Poll PHYSTS, and set the MCU's Ethernet speed and duplex from it at every link-up. **If they differ, traffic fails or drops packets while the link LED stays on.** The PHY starts looking for a partner only
   about {{t_flp_s:g}} s after a reset (nominal), so do not reset it again before a few seconds have passed.

   | PHYSTS, 10h | 0 | 1 |
   |---|---|---|
   | Bit 0 | No link | Link |
   | Bit 1 | **100 Mbit/s** | **10 Mbit/s** |
   | Bit 2 | Half duplex | Full duplex |
   | Bit 4 | Negotiating | Auto-negotiation done |

6. **Do not use BMSR (01h) for the present link state.** Its link bit holds an old value until it is read. Use it only to find a short link drop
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

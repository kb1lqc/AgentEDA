# STM32H723Core

An STM32H723ZET6 microcontroller that runs from one 3.3 V rail, with SPI, USB, Ethernet, debug, a voltage reference and 92 free I/O pins.

Draft: not reviewed, not built. Values are worst case, and **(E)** marks an estimate. {{n_met}} of {{n_req}} [requirements](requirements.toml)
are met by [analysis](analysis.py), and [ANALYSIS.md](ANALYSIS.md) shows the math. The reason for each part value is in
[topology.toml](topology.toml). [Full schematic](figures/sheet.svg).

```mermaid
flowchart LR
    PSU["3.3 V supply block"] -->|V3V3| MCU["STM32H723Core"]
    PC["USB block"] <-->|USB| MCU
    PHY["Ethernet PHY block"] <-->|RMII| MCU
    MCU <-->|"SPI, shared bus"| SW["Switch channels<br/>or other SPI cards"]
    MCU <-->|"one chip select, enable and<br/>set of status pins per channel"| SW
```

{{caption figure system | What connects to the block. The other blocks are not part of it}}

| Specification | Value |
|---|---|
| Supply | {{v_lo:.2f}} to {{v_hi:.2f}} V, including ripple and load steps |
| Supply current with full `VREF` load, nothing on the I/O pins **(E)** | {{i_total_ma:.0f}} mA |
| Clock | {{design.f_cpu_hz*1e-6:g}} MHz, core voltage setting VOS1 |
| Board temperature at the chip, everything on | {{design.ta_min_c:g}} to {{design.ta_max_c:g}} °C |
| Reading {{design.n_spi:g}} SPI chips at {{design.spi_hz*1e-6:g}} MHz | {{most.SPI-READ*1e6:.0f}} µs of bus time |

## Ports

{{figure io | Chip I/O pins, and the Ethernet, USB and reference ports}}

| Port | Function |
|---|---|
| `V3V3`, `GND` | Supply and ground |
| `SCLK`, `MOSI`, `MISO` | SPI5 bus. Chip selects are free I/O pins |
| `USB_DP`, `USB_DM` | USB data. The USB block adds the connector and ESD protection |
| `USB_VBUS_SENSE` | USB cable detection. **Never above 4.0 V**: divide the 5 V in the USB block |
| `RMII_REF_CLK`, `RMII_CRS_DV`, `RMII_RXD0`, `RMII_RXD1`, `RMII_TX_EN`, `RMII_TXD0`, `RMII_TXD1`, `RMII_MDC`, `RMII_MDIO` | Ethernet PHY. The PHY block supplies the 50 MHz clock on `RMII_REF_CLK` |
| `PHY_RST_N` | Low holds the PHY in reset |
| `VREF` | Output: 2.5 V, at most {{i_ref_ma:g}} mA and {{design.cvref_board_max_f*1e6:g}} µF added. Input: at most `V3V3`, with the internal reference off |
| I/O pins | Named after the chip's pins, listed below |

### I/O Pins

**Put a load enable (`EN`) only on a pin from the first row, with a pull-down on the board.** The bootloader or debug port drives the
other pins, which can turn a load on.

| Use | Pins |
|---|---|
| Any signal, including `EN` | `PA0`, `PB0`, `PB1`, `PB2`, `PB5`, `PB7`, `PB8`, `PB12`, `PB13`, `PB14`, `PB15`, `PC0`, `PC2_C`, `PC3_C`, `PC6`, `PC7`, `PC8`, `PC13`, `PC14`, `PC15`, `PD2`, `PD3`, `PD4`, `PD5`, `PD6`, `PD7`, `PD10`, `PD11`, `PD12`, `PD13`, `PD14`, `PD15`, `PE0`, `PE1`, `PE2`, `PE3`, `PE4`, `PE5`, `PE6`, `PE7`, `PE8`, `PE9`, `PE10`, `PE15`, `PF2`, `PF3`, `PF4`, `PF5`, `PF6`, `PF10`, `PF11`, `PF12`, `PF13`, `PF14`, `PF15`, `PG1`, `PG2`, `PG3`, `PG4`, `PG5`, `PG6`, `PG7`, `PG8`, `PG9`, `PG10`, `PG14` |
| Anything but `EN` | `PA3`, `PA4`, `PA5`, `PA6`, `PA8`, `PA10`, `PA15`, `PB4`, `PB6`, `PB9`, `PB10`, `PB11`, `PC9`, `PC10`, `PC11`, `PC12`, `PD0`, `PD1`, `PD8`, `PD9`, `PE11`, `PE12`, `PE13`, `PE14`, `PF0`, `PF1` |

`PC13`, `PC14` and `PC15` are weaker outputs, specified at 3 mA.

## Power and Cooling

{{figure power | Supply pins, core regulator capacitors C18 and C19, and a capacitor for each supply pin}}

| Set by | Function | Worst case |
|---|---|---|
| C18, C19 | Core supply inside the chip. **Connect nothing else to it** | |
| C20 | Keeps the 2.5 V reference stable (drawn under Ports) | {{least.VREF-CAP-MIN*1e6:.2f}} to {{most.VREF-CAP-MAX*1e6:.2f}} µF with the board's share, allowed {{limit.VREF-CAP-MIN*1e6:g}} to {{limit.VREF-CAP-MAX*1e6:g}} µF. Loss to DC voltage is not counted |
| C1 to C17 | Supply capacitors, one at each supply pin and a bulk capacitor | |

**The board is the heatsink.** The chip has no thermal pad, so its heat leaves through the pins into the ground and 3.3 V planes. Keep the board at
the chip at or below {{design.ta_max_c:g}} °C with every other heat source running; the junction then reaches {{tj_hi:.0f}} °C, limit {{limit.TJ-MAX:g}} °C.
The chip gives off at most {{p105:.2f}} W **(E)**, so the board needs:

| Air around the board | Board to air |
|---|---|
| 40 °C | {{theta_at_40:.0f}} °C/W or less |
| 50 °C | {{theta_at_50:.0f}} °C/W or less |
| 60 °C | {{theta_at_60:.0f}} °C/W or less |

These figures cover the chip alone. Keep power switches away from it.

## Clock, Reset, Boot, Debug and SPI

{{figure support | Circuits around the chip}}

| Set by | Function | Worst case |
|---|---|---|
| Y1, C22, C23 | 25 MHz clock | Needs {{most.XTAL-START*1e3:.2f}} mA/V to start, the chip gives {{limit.XTAL-START*1e3:g}} mA/V **(E)** |
| SW2, C21 | Reset. A debug probe on J1 can also reset the chip | |
| SW1, R3 | Hold SW1 during a reset to load firmware over USB. Otherwise the chip runs from flash | Released, the pin sits {{margin.BOOT-LOW:.2f}} V below its limit |
| J1 | 10-pin Arm debug connector. **The probe must not power the board** | |
| R1, R2 | Damp `SCLK` and `MOSI` | `SCLK` stays high for {{least.SPI-EDGE*1e9:.1f}} ns, the switch channels need {{limit.SPI-EDGE*1e9:g}} ns **(E)** |
| R4 | Current of the red LED D1, on when `PG0` is high | {{most.LED-I*1e3:.2f}} mA, even with D1 shorted |

| Fault | What happens |
|---|---|
| Crystal stops | The chip runs on from its internal oscillator, if firmware has turned on clock security |
| One SPI chip jams the bus | No chip on the bus can be read. Firmware must turn every load off |
| `EN` pin stuck high | Firmware cannot turn that load off. Emergency power removal belongs to the rack |
| Reset with SW1 held | The bootloader starts. Loads stay off only if every `EN` is on a pin from the first row [above](#io-pins) |

## Firmware

1. Use VOS1, {{design.f_cpu_hz*1e-6:g}} MHz at most, brown-out level 3, and the watchdog.
2. Turn on clock security, and fall back to the internal oscillator if the crystal stops.
3. After any reset keep every load off, then turn loads on one at a time.
4. If the SPI bus jams, turn every load off.
5. Use the slowest pin drive on the chip selects, which have no series resistors.

## Open Risks

- **SPI timing at {{design.spi_hz*1e-6:g}} MHz rests on assumed wiring (E).** Do not raise the speed before it is measured.
- **Crystal capacitors C22 and C23 are a first value.** Retrim them after layout.
- **Capacitance lost to DC voltage is not in the analysis yet.** This affects the reference capacitor C20 most.
- **Board temperature is a requirement on the layout, not a result.**
- **ADC accuracy is not guaranteed.** The datasheet gives typical figures only.

**On the first board:**

- Measure `SCLK` at the farthest SPI chip, with every chip fitted. It must stay high for at least {{limit.SPI-EDGE*1e9:g}} ns.
- Measure the crystal drive: at most 100 µW.
- Measure the board temperature at the chip with everything running: at most {{design.ta_max_c:g}} °C.

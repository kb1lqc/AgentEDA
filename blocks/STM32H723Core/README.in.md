# STM32H723Core

An STM32H723ZET6 microcontroller that runs from one 3.3 V rail, with SPI, USB, Ethernet, two I2C buses, debug, a voltage reference and 86 free I/O pins and two analog inputs. 20 more buses (SPI, I2C, UART and CAN) are brought out as banks: a board uses a bank's bus or takes its pins as plain I/O.

{{status}}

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
| Supply current: full `VREF` load, SPI and Ethernet running, no load on the I/O pins **(E)** | {{i_total_ma:.0f}} mA |
| Clock | {{design.f_cpu_hz*1e-6:g}} MHz, core voltage setting VOS1 (the second-fastest of four) |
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
| `VREF` | Output: 2.5 V, at most {{i_ref_ma:g}} mA and {{design.cvref_board_max_f*1e6:g}} µF added. Input, with the internal reference off: at most `V3V3` |
| `I2C1_SCL`, `I2C1_SDA`, `I2C2_SCL`, `I2C2_SDA` | Two I2C buses, always I2C. Pull-ups on the board |
| I/O pins | Named after the chip's pins, listed below; the banks group them |

### I/O Banks

{{figure banks | The port panel: the dedicated I2C buses, the banks and the free I/O pins}}

The block provides at least one SPI, I2C, UART and CAN interface (requirements `IF-SPI`, `IF-I2C`, `IF-UART`, `IF-CAN`). Each bank is a bus that fits on pins no other port uses. **A board uses the bus, or takes its pins as plain I/O pins: never both.**
Transceivers (CAN, RS-422 UART), I2C pull-ups and SPI series resistors (at the source: `SCK` and `MOSI` here, `MISO` at the peripheral) are the board's. The 16-channel HighSideSwitchMonitor card needs 80 of the I/O pins, so it gives
back almost every bank (requirement `IO-16CH`); a board with fewer channels keeps the buses it needs. Each kind is numbered without a gap: I2C1 and I2C2 are the
dedicated buses and SPI5 is the block's own. SPI6 and LPUART1 are not among the banks.

| Bank | Bus | Pins |
|---|---|---|
| SPI1 | SPI | SCK `PA5`, MISO `PA6`, MOSI `PB5` |
| SPI2 | SPI | SCK `PD3`, MISO `PB14`, MOSI `PB15` |
| SPI3 | SPI | SCK `PC10`, MISO `PB4`, MOSI `PB2` |
| SPI4 | SPI | SCK `PE12`, MISO `PE13`, MOSI `PE14` |
| I2C3 | I2C | SCL `PA8`, SDA `PC9` |
| I2C4 | I2C | SCL `PF14`, SDA `PF15` |
| I2C5 | I2C | SCL `PF1`, SDA `PF0` |
| USART1 | UART | TX `PB6`, RX `PA10` |
| USART2 | UART | TX `PD5`, RX `PA3` |
| USART3 | UART | TX `PD8`, RX `PD9` |
| UART4 | UART | TX `PA0`, RX `PC11` |
| UART5 | UART | TX `PC12`, RX `PD2` |
| USART6 | UART | TX `PC6`, RX `PC7` |
| UART7 | UART | TX `PA15`, RX `PE7` |
| UART8 | UART | TX `PE1`, RX `PE0` |
| UART9 | UART | TX `PD15`, RX `PD14` |
| USART10 | UART | TX `PE3`, RX `PE2` |
| FDCAN1 | CAN | TX `PB9`, RX `PD0` |
| FDCAN2 | CAN | TX `PB13`, RX `PB12` |
| FDCAN3 | CAN | TX `PD13`, RX `PD12` |

### I/O Pins

**Put a load enable (`EN`) or a HighSideSwitchMonitor `ALERT_N` only on a pin from the first row, with a pull-down on `EN` on the board.**
The bootloader or debug port pulls up or drives the pins of the second row, which can turn a load on: `ALERT_N` is also the switch's on/off input.

| Use | Pins |
|---|---|
| Any signal, including `EN` and `ALERT_N` | `PA0`, `PB0`, `PB1`, `PB2`, `PB5`, `PB12`, `PB13`, `PB14`, `PB15`, `PC0`, `PC6`, `PC7`, `PC8`, `PC13`, `PC14`, `PC15`, `PD2`, `PD3`, `PD4`, `PD5`, `PD6`, `PD7`, `PD10`, `PD11`, `PD12`, `PD13`, `PD14`, `PD15`, `PE0`, `PE1`, `PE2`, `PE3`, `PE4`, `PE5`, `PE6`, `PE7`, `PE8`, `PE9`, `PE10`, `PE15`, `PF2`, `PF3`, `PF4`, `PF5`, `PF6`, `PF10`, `PF11`, `PF12`, `PF13`, `PF14`, `PF15`, `PG1`, `PG2`, `PG3`, `PG4`, `PG5`, `PG6`, `PG7`, `PG8`, `PG9`, `PG10`, `PG14` |
| Anything but `EN` and `ALERT_N` | `PA3`, `PA4`, `PA5`, `PA6`, `PA8`, `PA10`, `PA15`, `PB4`, `PB6`, `PB9`, `PC9`, `PC10`, `PC11`, `PC12`, `PD0`, `PD1`, `PD8`, `PD9`, `PE11`, `PE12`, `PE13`, `PE14`, `PF0`, `PF1` |
| Analog inputs | `PC2_C`, `PC3_C`. Not for `EN` or `ALERT_N`: at most 1 mA, and digital use needs firmware to close a switch inside the chip |

- **One interrupt per pin number.** `PA3`, `PB3` and `PC3` share one interrupt line. On the 16-channel card put each channel's `FAULT_N` on a pin
  number of its own, as an interrupt; firmware polls `ALERT_N`, which while low holds its switch input low by itself. Every pin number has free pins in the first row.
- **At most 20 mA from one pin and 140 mA from all together.** `PC13`, `PC14` and `PC15` are weaker outputs, specified at 3 mA.
- **`PA4`, `PA5`, `PB0`, `PE7`, `PE8`, `PE9`, `PG1`, `PC2_C` and `PC3_C` must stay below `V3V3` + 0.3 V.** The other I/O pins accept 5 V logic, but only while
  `V3V3` is up, with the chip's own pull resistors off, and not when used as analog inputs. With `V3V3` off, no pin may see more than 4 V.

## Theory of Operation

The block is the processor and what it needs to run: power, a clock, reset and a way to load firmware. It makes no decisions of its own, so how the rack
behaves is up to firmware. What the hardware guarantees is the state before firmware runs.

```mermaid
flowchart LR
    V["V3V3"] ==> P["Supply capacitors"] ==> U1["U1<br/>STM32H723"]
    U1 --- CORE["C18, C19<br/>core supply"]
    U1 --> REF["C20, C24<br/>VREF 2.5 V"]
    Y1["Y1<br/>25 MHz crystal"] --> U1
    SW["SW1 boot<br/>SW2 reset"] --> U1
    J1["J1<br/>debug"] <--> U1
    U1 <-->|"R1, R2"| SPI["SPI bus"]
    U1 <--> IO["I/O pins, USB, RMII"]
```

*Block diagram.*

1. **Power-up.** The chip holds itself in reset until `V3V3` is high enough. An internal regulator makes the lower core voltage from the same rail.
2. **Boot.** When reset ends, the chip looks at the `BOOT0` pin. It runs the firmware in flash, or the built-in loader if SW1 is held.
3. **Before firmware takes over.** The chip runs on its internal oscillator and its I/O pins drive nothing, except the debug pins. This is why a
   load enable needs a pull-down on the board: nothing else holds the load off.
4. **Normal operation.** Firmware starts the crystal and multiplies it up to {{design.f_cpu_hz*1e-6:g}} MHz. It then reads the switch channels over the shared SPI bus, turns loads on
   and off, and talks to the network and USB.
5. **Something fails.** A deep supply dip always resets the chip. A shallow one does so only with the brown-out level set, and a hung program only with
   the watchdog on. On a reset all I/O pins let go and the pull-downs turn the loads off. If the crystal stops, the chip can run on, slower, from its internal
   oscillator.

## Power and Cooling

{{figure power | Supply pins, core regulator capacitors C18 and C19, and a capacitor for each supply pin}}

### How It Works

**Core supply.** The logic inside the chip runs at a lower voltage than the I/O pins. A linear regulator in the chip makes it, and C18 and C19 keep that
regulator stable. A linear regulator passes its whole load current from the 3.3 V rail, so nearly all the supply power, 3.3 V times the supply current, becomes heat in the chip. More clock speed means more
current, and more heat.

**Supply capacitors.** The chip draws current in short bursts on every clock edge. The capacitor at each supply pin delivers them, and C12 refills the small ones.

**Reference.** Once firmware turns it on, the chip makes 2.5 V for its analog converters and for `VREF`. C20 is part of that circuit and C24 handles the fast
part of its load, so capacitance added on the board counts against its limit.

| Set by | Function | Worst case |
|---|---|---|
| C18, C19 | Core supply inside the chip. **Connect nothing else to it** | |
| C20, C24 | Keep the 2.5 V reference stable (drawn under Ports) | {{least.VREF-CAP-MIN*1e6:.2f}} to {{most.VREF-CAP-MAX*1e6:.2f}} µF with the board's share, allowed {{limit.VREF-CAP-MIN*1e6:g}} to {{limit.VREF-CAP-MAX*1e6:g}} µF. Loss to DC voltage is not counted |
| C1 to C17 | Supply capacitors, one at each supply pin and a bulk capacitor | |

**The board is the heatsink.** The chip has no thermal pad, so its heat leaves through the pins into the ground and 3.3 V planes. Its junction sits above the board by the
heat times the thermal resistance:

```math
T_J = T_{board} + \theta_{JB}\,P = {{design.ta_max_c:g}} + {{theta_jb:g}} \cdot {{p_hi:.2f}} = {{h_tj:.0f}}\ °C, \qquad limit\ {{limit.TJ-MAX:g}}\ °C
```

Keep the board at the chip at or below {{design.ta_max_c:g}} °C with every other heat source running.
That uses the chip's highest current, {{p_hi:.2f}} W **(E)**. At or below 105 °C the datasheet's limit is lower, {{p105:.2f}} W **(E)**, and
this is what the board must carry away:

| Air around the board | Highest temperature rise of the board per watt |
|---|---|
| 40 °C | {{theta_at_40:.0f}} °C/W or less |
| 50 °C | {{theta_at_50:.0f}} °C/W or less |
| 60 °C | {{theta_at_60:.0f}} °C/W or less |

These figures cover the chip alone. Keep power switches away from it.

## Clock, Reset, Boot, Debug and SPI

{{figure support | Circuits around the chip}}

### How It Works

**Clock.** An amplifier in the chip keeps the crystal Y1 vibrating, and C22 and C23 give the crystal the load it is tuned for. The amplifier must be clearly stronger than
the crystal's losses, or the clock may not start when cold.

**Reset and boot.** A pull-up inside the chip holds reset high, and C21 filters noise on it. SW2 or the debug probe pulls it low. R3 holds `BOOT0` low, so the chip starts from
flash unless SW1 is pressed.

**SPI.** One clock and two data lines serve every channel, and a separate chip select picks the one that answers. R1 and R2 sit at the chip and soften the edges, which
would otherwise ring along the bus. The edge time is set by the resistance that drives the line and the bus capacitance:

```math
t_{edge} = 2.2\,(R_{pin} + R_1)\,C_{bus} = 2.2 \cdot {{r_edge:.0f}}\,Ω \cdot {{c_bus_pf:.0f}}\,pF = {{t_edge_ns:.1f}}\ ns, \qquad half\ a\ clock\ period\ is\ {{t_half_ns:.0f}}\ ns
```

| Set by | Function | Worst case |
|---|---|---|
| Y1, C22, C23 | 25 MHz clock | Y1 needs an amplifier gain of {{most.XTAL-START*1e3:.2f}} mA/V, the chip is guaranteed to start crystals that need up to {{limit.XTAL-START*1e3:g}} mA/V **(E)** |
| SW2, C21 | Reset. A debug probe on J1 can also reset the chip | |
| SW1, R3 | Hold SW1 during a reset to load firmware, over USB or one of the serial buses. Otherwise the chip runs from flash | Released, the pin sits {{margin.BOOT-LOW:.2f}} V below its limit |
| J1 | 10-pin Arm debug connector. **The probe must not power the board** | |
| R1, R2 | Damp `SCLK` and `MOSI` | With the pin speed of firmware step 5, `SCLK` stays high for {{least.SPI-EDGE*1e9:.1f}} ns, the switch channels need {{limit.SPI-EDGE*1e9:g}} ns **(E)** |
| R4 | Current of the red LED D1, on when `PG0` is high | {{most.LED-I*1e3:.2f}} mA, even with D1 shorted |

| Fault | What happens |
|---|---|
| Crystal stops | The chip runs on from its 64 MHz internal oscillator, if firmware has turned on clock security |
| `V3V3` dips | Reset below the brown-out level. Loads go off and stay off until firmware runs again |
| Firmware hangs | The watchdog resets the chip, if firmware has turned it on |
| One SPI chip jams the bus | No chip on the bus can be read. Firmware must turn every load off |
| `EN` pin stuck high | Firmware cannot turn that load off. Emergency power removal belongs to the rack |
| Reset with SW1 held | The bootloader starts. Loads stay off only if every `EN` and `ALERT_N` is on a pin from the first row [above](#io-pins) |

## Firmware

1. Use VOS1, {{design.f_cpu_hz*1e-6:g}} MHz at most, and the watchdog. Program brown-out level 3 once: it is a stored setting, not set in a new chip.
2. Turn on clock security, and fall back to the internal oscillator if the crystal stops. Set the bus speeds again then: the chip runs slower.
3. After any reset keep every load off, then turn loads on one at a time.
4. If the SPI bus jams, turn every load off.
5. Set `SCLK`, `MOSI` and all Ethernet outputs to output speed 10 (OSPEEDR) and turn on the I/O compensation cell. **At the slowest setting their edges are too slow**, and the SPI and Ethernet
   timing is not met. Use the slowest setting on the chip selects, which have no series resistors.
6. Turn on the internal 2.5 V reference only if nothing outside drives `VREF`. After a reset `VREF` can still hold charge, and the reference then overshoots (erratum 2.12.1).
   So first write ENVR = 0 and HIZ = 0, which discharges `VREF`: HIZ is 1 after a reset, and then nothing discharges it. Wait until `VREF` is at least 1 V below its target, then turn the
   reference on. ST gives no wait time, so measure it on the first board. **If something outside drives `VREF`, leave HIZ at 1:** at 0 the chip pulls `VREF` to ground.

## Open Risks

- **SPI timing at {{design.spi_hz*1e-6:g}} MHz rests on assumed wiring (E).** Do not raise the speed before it is measured.
- **Crystal capacitors C22 and C23 are a first value.** Retrim them after layout.
- **One interrupt line per pin number is from the reference manual, not yet in the library.** The datasheet gives only the line count (DS p.31).
- **Capacitance lost to DC voltage is not in the analysis yet.** This affects the reference capacitor C20 most.
- **Board temperature is a requirement on the layout, not a result.**
- **ADC accuracy is not guaranteed.** The datasheet gives typical figures only.

**On the first board:**

- Measure `SCLK` at the farthest SPI chip, with every chip fitted. It must stay high for at least {{limit.SPI-EDGE*1e9:g}} ns.
- With the full board capacitance on `VREF`, measure how long it takes to fall by 1 V after ENVR = 0 and HIZ = 0. Use a longer wait than that in firmware step 6.
- Measure the crystal drive: at most 100 µW.
- Measure the board temperature at the chip with everything running: at most {{design.ta_max_c:g}} °C.

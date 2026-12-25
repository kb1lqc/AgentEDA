# HighSideSwitchMonitor

One channel of a power distribution board: a high-side switch with overload and short-circuit protection, and a current, voltage and
power measurement over SPI. Both use the same shunt, R10.

Draft: not reviewed, not built. Values are worst case unless called nominal, and **(E)** marks an estimate from a typical
curve or a model. {{n_met}} of {{n_req}} [requirements](requirements.toml) are met by [analysis](analysis.py), and [ANALYSIS.md](ANALYSIS.md) shows
the math. The reason for each part value is in [topology.toml](topology.toml). [Full schematic](figures/sheet.svg).

| Specification | Value |
|---|---|
| Bus voltage | {{design.vbus_lo_v:g}} to {{design.vbus_hi_v:g}} V |
| Load current | {{design.i_design_a:g}} A |
| Load cable assumed for short-circuit results | 12 ft or longer. See [Open Risks](#open-risks) |
| Load capacitance, use limit | 0 to {{design.cload_f*1e6:g}} µF per channel, any ESR |
| Slow trip, overload | {{alert_lo:.1f}} to {{alert_hi:.1f}} A, off within {{t_alert_run_ms:.1f}} ms **(E)** |
| Fast trip, short circuit **(E)** | {{trip_lo:.0f}} to {{trip_hi:.0f}} A, off within {{t_off*1e6:.0f}} µs |
| Current error at {{design.i_design_a:g}} A, calibrated, before noise | ±{{err_i:.2f}} % |
| Load voltage error | ±{{err_v:.2f}} % |
| Local board temperature | {{design.ta_min_c:g}} to {{design.ta_max_c:g}} °C |

| Port | Function |
|---|---|
| `BUS_IN` | Supply. **The board must provide {{design.cbus_f*1e6:g}} µF where the supply enters**: two 100 µF, 63 V hybrid capacitors, at most {{design.cbus_esr_max_ohm*1e3:g}} mΩ as a pair. One pair serves the whole bus, up to {{design.n_ch_bus}} channels |
| `BUS_OUT` | Switched output |
| `V3V3`, `GND` | {{design.v3v3_nom_v:g}} V logic supply and ground |
| `EN` | Turns the channel on when high. Drive it only from {{design.v3v3_nom_v:g}} V logic on the `V3V3` rail. R14 holds it low when nothing drives it |
| `ALERT_N` | Low when the INA229 has tripped, and also whenever `EN` is low |
| `FAULT_N` | Low on a short circuit, undervoltage or overvoltage. Does not report an INA229 trip |
| `PGOOD_N` | Low when the FET is fully on |
| `CS_N`, `SCLK`, `MOSI`, `MISO` | SPI mode 1, {{design.spi_hz*1e-6:g}} MHz. Up to {{design.n_ch_bus}} channels share all but `CS_N` |

## Switch

{{figure switch | High-side switch: TPS48000 controller U1, FET Q1 and shunt R10}}

| Set by | Function | Worst case |
|---|---|---|
| R9, R6, R1 | Bus voltage window | On by {{uv_on_hi:.2f}} V. Off between {{ov_off_lo:.2f}} and {{ov_off_hi:.2f}} V, back on by {{ov_release_lo:.2f}} V |
| R4, C2 | Soft start | {{inrush_slow:.2f}} to {{inrush_fast:.2f}} A into {{design.cload_f*1e6:g}} µF |
| R5 | Fast trip current | {{trip_lo:.0f}} to {{trip_hi:.0f}} A **(E)** |
| R8 | Latch-off after a fast trip, no automatic retry | Cleared by taking `EN` low, then high |
| R14 | Keeps Q1 off while `EN` floats, such as during a processor reset | U1 input at most {{inp_off:.3f}} V, off below {{limit.EN-OFF:g}} V **(E)** |
| D1 | Clamps `BUS_OUT` when load cable inductance pulls it below ground | {{i_far:.0f}} A peak **(E)** |

### Fault Trips

Both trips read R10 and turn off Q1. The slow one catches overloads, the fast one shorts. Math: [slow trip](ANALYSIS.md#slow-trip),
[fast trip](ANALYSIS.md#fast-trip), [cable short](ANALYSIS.md#cable-short), [Q1 temperature](ANALYSIS.md#q1-temperature).

```mermaid
flowchart TD
    I["Current through R10, channel on"]
    I -->|"up to {{design.i_design_a:g}} A"| N["Normal: stays on"]
    I -->|"above {{alert_lo:.1f}} to {{alert_hi:.1f}} A"| S["SLOW TRIP: U2 (INA229)<br/>one conversion averages over the {{design.i_alert_a:g}} A alert"]
    I -->|"above {{trip_lo:.0f}} to {{trip_hi:.0f}} A"| F["FAST TRIP: U1 (TPS48000)<br/>comparator, level set by R5"]
    S -->|"within {{t_alert_run_ms:.1f}} ms"| SO["ALERT_N low<br/>holds the U1 input low"]
    F -->|"within {{t_off*1e6:.0f}} µs"| FO["FAULT_N low<br/>U1 latches"]
    SO --> Q["Q1 off, stays off"]
    FO --> Q
    Q --> R["Firmware: EN low, read the cause, then retry or leave off"]
```

*Trip scheme once `PGOOD_N` is low. Each range is the spread of one trip level over parts and temperature.*

| | Slow trip | Fast trip |
|---|---|---|
| Catches | Overload | Short circuit |
| Set by | SOVL register in U2 | R5 |
| Ignores | Spikes that average below {{alert_lo:.1f}} A over one conversion | Anything below {{trip_lo:.0f}} A |
| During turn-on | Active, and faster: 50 µs conversions | **Blind** until the gate is up |
| Needs firmware | **Yes** | No |
| Reported on | `ALERT_N` | `FAULT_N` |

**Between the two levels only U2 protects the channel.** If its registers are wrong, up to {{trip_hi:.0f}} A can flow until Q1 or R10
overheats. During turn-on U2 is the only protection at any current. Always read its registers back before raising `EN`.

| Fault | Trip | Q1 peak, limit {{limit.FET-TJ:g}} °C |
|---|---|---|
| Turn-on into a short | Slow, turn-on setting | {{most.SHORT-ON-TJ:.0f}} °C **(E)** |
| Lasting overload just below the slow trip | None: carried indefinitely | {{most.SOFT-FET-TJ:.0f}} °C **(E)** |
| Overload between the trips | Slow | {{most.FAULT-TJ:.0f}} °C **(E)** |
| Short at the end of the load cable | Fast | {{most.FAULT-FAR-TJ:.0f}} °C **(E)** |
| Short at the board output | Out of scope | Expect Q1 to fail |

- **A cable short on one channel does not trip the others by overcurrent.** Their capacitors recharge with up to {{i_other:.0f}} A **(E)**
  on top of the load, below the fast trip, and too briefly for the slow one at 1 kHz telemetry or slower.
- **After a trip**, take `EN` low, read the cause, and let Q1 cool before a retry: the temperatures above start from a cool
  board. Give up after a few tries.
- **Reverse current is not blocked.** The body diode of Q1 conducts from `BUS_OUT` to `BUS_IN` even when off.
- **The first turn-on after bus power-up can be delayed** by up to {{t_drv_hi*1e3:.0f}} ms while C1 charges.

## Current Measurement

{{figure current-measurement | INA229 monitor U2, measuring across R10 and at BUS_OUT}}

| Set by | Function | Worst case |
|---|---|---|
| R10 | Current reading | ±{{err_i:.2f}} % at {{design.i_design_a:g}} A, calibrated, before noise |
| R13 | Protects the U2 voltage input when `BUS_OUT` goes below ground | {{i_pin_ma:.2f}} mA into U2, limit {{limit.VBUS-NEG-I*1e3:g}} mA **(E)** |
| R12 | Damps `MISO` at U2 | One bus, up to {{design.n_ch_bus}} channels |

**Each board needs one gain calibration**, at {{design.cal_i_a:g}} A and {{design.cal_ta_c:g}} °C. Soldering can shift R10 by {{solder_pct:g}} % plus {{solder_mohm:g}} mΩ, and
{{solder_mohm:g}} mΩ is {{solder_offset_share:g}} % of its value, so no tighter part avoids this. Without calibration the current error is not met. Calibrate
at the 10 Hz setting below, where noise is lowest.

**Multiply the voltage reading by {{k_vb:.5f}}.** R13 forms a small divider with the U2 voltage input. Voltage needs no calibration.

## Firmware

1. Before every turn-on, write these registers and read them back. Raise `EN` only if they match.

   | Register | Value | Meaning |
   |---|---|---|
   | CONFIG | 0000h | Wide range. Never change it: the finer range cannot hold the {{design.i_alert_a:g}} A alert |
   | ADC_CONFIG | A000h | Shunt only, {{t_conv_us:g}} µs, for the fastest alert |
   | SHUNT_CAL | {{shunt_cal}} | CURRENT register in steps of {{i_lsb_ua:g}} µA |
   | SOVL | {{sovl_hex}} | {{design.i_alert_a:g}} A alert |
   | DIAG_ALRT | 8001h | Alert latched. Compare bits 15 to 12 only; the rest are status |

2. Turn on one channel at a time and wait for `PGOOD_N` to go low.
3. Write ADC_CONFIG for the telemetry rate. The INA229 then converts and averages by itself. ADCRANGE
   stays 0. Every rate works with all {{design.n_ch_bus}} channels running at once. **1 kHz is the fastest at full accuracy.**

   | Rate | ADC_CONFIG | Shunt / bus × averages | Current noise, typical p-p | Current **(E)** | Voltage | Power **(E)** |
   |---|---|---|---|---|---|---|
   | 10 Hz | {{r10_cfg}} | {{r10_sh_us:g}} / {{r10_bus_us:g}} µs × {{r10_avg}} | {{r10_noise_ma:.1f}} mA | ±{{r10_err_i:.2f}} % | ±{{err_v:.2f}} % | ±{{r10_err_p:.2f}} % |
   | 100 Hz | {{r100_cfg}} | {{r100_sh_us:g}} / {{r100_bus_us:g}} µs × {{r100_avg}} | {{r100_noise_ma:.1f}} mA | ±{{r100_err_i:.2f}} % | ±{{err_v:.2f}} % | ±{{r100_err_p:.2f}} % |
   | **1 kHz** | {{r1000_cfg}} | {{r1000_sh_us:g}} / {{r1000_bus_us:g}} µs × {{r1000_avg}} | {{r1000_noise_ma:.1f}} mA | ±{{r1000_err_i:.2f}} % | ±{{err_v:.2f}} % | ±{{r1000_err_p:.2f}} % |
   | 5 kHz | {{r5000_cfg}} | {{r5000_sh_us:g}} / {{r5000_bus_us:g}} µs × {{r5000_avg}} | {{r5000_noise_ma:.1f}} mA | ±{{r5000_err_i:.2f}} % | ±{{err_v:.2f}} % | ±{{r5000_err_p:.2f}} % |

   Errors are worst case at {{design.i_design_a:g}} A after calibration, with half the current noise added. The datasheet gives no voltage noise.
   Above 1 kHz it gives no offset limit either; these errors assume the slower limit still holds.
   The {{design.i_alert_a:g}} A alert is the slow trip: it stays active, and averaging does not delay it. **At 5 kHz a channel above
   {{i_ok_5k:.1f}} A can trip when another channel's cable shorts (E)**, because the shorter conversion averages the recharge less.
4. Read CURRENT and VBUS on a timer at that rate. Multiply CURRENT by the calibration gain and VBUS by {{k_vb:.5f}}. Power is
   the product. Reading {{design.n_ch_bus}} channels takes at least {{spi_us:.0f}} µs of SPI time.
   Leave {{t_cs_gap_ns:.0f}} ns between one `CS_N` going high and the next going low, so two channels never drive `MISO` together.
5. **Never read DIAG_ALRT while `EN` is high**, not even to poll for new data. The read releases a latched alert and Q1
   turns back on into the short. After a trip, take `EN` low first.
6. **Never set CNVR.** It puts "conversion ready" on the alert output, which turns Q1 off.

## Open Risks

- **Load cable length: an assumption, not a hard limit.** The cable-short results assume at least 12 ft of closely spaced heavy
  wire, estimated at {{design.l_load_lo_uh:g}} µH and {{design.r_load_lead_ohm*1e3:g}} mΩ. A shorter cable works normally, but a short at its far end is harsher.
  They still hold at 9 ft. At 6 ft it can trip other channels, and at 3 ft the current into U2 through R13 passes its
  {{limit.VBUS-NEG-I*1e3:g}} mA rating **(E)**.
- **The `BUS_IN` capacitors are not optional.** Without them the supply cable's inductance drives `BUS_IN` past the ratings of U2, Q1 and U1
  when a short is cut off. With one pair on the bus it peaks at {{most.BUS-IN-PEAK:.1f}} V **(E)**, for 1 to {{design.n_ch_bus}} channels and one cable short at a time. Their part number is not chosen yet.
- **A cable short can still trip other channels on overvoltage.** That peak is above the lowest overvoltage threshold, so with the bus near
  {{design.vbus_hi_v:g}} V they can turn off, and stay off until it falls to their release level.
- **Do not plug the supply in live.** The cable and the capacitors can ring to nearly twice the supply voltage. Not analyzed.
- **D1 surge current.** The {{i_far:.0f}} A peak **(E)** is above its {{tvs_surge:g}} A rating, which is for a much longer 8.3 ms pulse. The energy is
  within its rating.
- **R10 pulse energy has no guaranteed limit.** The worst overload puts {{e_over_mj:.0f}} mJ into R10 in {{t_alert_run_ms:.1f}} ms, a cable short {{e_shunt_mj:.2f}} mJ **(E)**.
  Vishay's [online calculator](https://www.vishay.com/en/resistors/power-metal-strip-calculator/) allows {{e_pulse_mj:.0f}} mJ for a single pulse
  into an already hot R10 **(E)**. Its datasheet gives no figure, and repeated pulses are not covered: let R10 cool between retries.
- **Aging.** R10's life-test limit allows the current error to reach ±{{err_i_aged:.0f}} %. Recalibrate if long-term accuracy matters.
- **MISO load.** U2's timing is specified up to 200 pF, and its datasheet gives no pin capacitance. Check the edges with all
  {{design.n_ch_bus}} channels fitted.
- **Layout.** The Q1 temperatures assume 6 cm² of copper. Keep the R9, R6, R1 divider clean: {{leak_ua:.2f}} µA leaking in from `BUS_IN`,
  about {{leak_mohm:.0f}} MΩ, is enough to stop overvoltage recovery at {{design.vbus_nom_v:g}} V.

**On the first board:**

- Turn on into a shorted output, at a low bus voltage first. `ALERT_N` must go low within {{t_alert_max_us:.0f}} µs of the current passing {{design.i_alert_a:g}} A **(E)**. The datasheet's
  planning figure is {{t_alert_plan_us:.0f}} µs, not a maximum.
- Short a load cable. U1 must turn Q1 off within {{t_off*1e6:.0f}} µs of the current passing its trip level: that limit is specified with nothing
  on the TMR pin, and R8 stays fitted there. Check that the other channels stay on.
- Leave a channel on for 10 s. `PGOOD_N` must stay low while U1 tops up C1, about twice a second.

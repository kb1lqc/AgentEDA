# HighSideSwitchMonitor

One channel of a power distribution board: a high-side switch with short-circuit protection, and a current, voltage and
power measurement over SPI. Both use the same shunt, R10.

Draft: not reviewed, not built. Values are worst case unless called nominal, and **(E)** marks an estimate from a typical
curve or a model. {{n_met}} of {{n_req}} [requirements](requirements.toml) are met by [analysis](analysis.py). The reason for each
part value is in [topology.toml](topology.toml). [Full schematic](figures/sheet.svg).

| Specification | Value |
|---|---|
| Bus voltage | {{design.vbus_lo_v:g}} to {{design.vbus_hi_v:g}} V |
| Load current | {{design.i_design_a:g}} A |
| Load cable assumed for short-circuit results | 12 ft or longer. See [Open Risks](#open-risks) |
| Load capacitance at turn-on | up to {{design.cload_f*1e6:g}} µF |
| Short-circuit trip **(E)** | {{trip_lo:.2f}} to {{trip_hi:.2f}} A, off within {{t_off*1e6:.1f}} µs |
| Current error at {{design.i_design_a:g}} A, calibrated, before noise | ±{{err_i:.2f}} % |
| Load voltage error | ±{{err_v:.2f}} % |
| Local board temperature | {{design.ta_min_c:g}} to {{design.ta_max_c:g}} °C |

| Port | Function |
|---|---|
| `BUS_IN` | Supply. The board must provide {{design.cbus_f*1e6:g}} µF here, in addition to any at the loads |
| `BUS_OUT` | Switched output |
| `V3V3`, `GND` | {{design.v3v3_nom_v:g}} V logic supply and ground |
| `EN` | Turns the channel on when high. Drive it only from {{design.v3v3_nom_v:g}} V logic on the `V3V3` rail |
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
| R5 | Short-circuit trip current | {{trip_lo:.2f}} to {{trip_hi:.2f}} A **(E)** |
| C4 | Trip delay | FET off within {{t_off*1e6:.1f}} µs |
| R8 | Latch-off after a trip, no automatic retry | Cleared by taking `EN` low, then high |
| D1 | Clamps `BUS_OUT` when load cable inductance pulls it below ground | {{i_far:.0f}} A peak **(E)** |

**U1 does not see a short during turn-on.** It watches the shunt only once the gate is up. Until then the INA229 is the
only protection: its alert output overrides `EN`, which reaches U1 through R11, and turns Q1 off. This works only if firmware has set up
the INA229 before raising `EN`.

| Fault | Protected by | Q1 peak, limit {{limit.FET-TJ:g}} °C |
|---|---|---|
| Turn-on into a short | INA229 alert at {{design.i_alert_a:g}} A | {{most.SHORT-ON-TJ:.0f}} °C **(E)** |
| Short at the end of the load cable | U1 | {{most.FAULT-FAR-TJ:.0f}} °C **(E)** |
| Overload below the trip current | Firmware only | {{tj_fet_soft:.0f}} °C **(E)** |
| Short at the board output | Nothing: out of scope | Expect Q1 to fail |

- **Reverse current is not blocked.** The body diode of Q1 conducts from `BUS_OUT` to `BUS_IN` even when off.
- **The first turn-on after bus power-up can be delayed** by up to {{t_drv_hi*1e3:.0f}} ms while C1 charges.

## Current Measurement

{{figure current-measurement | INA229 monitor U2, measuring across R10 and at BUS_OUT}}

**Each board needs one gain calibration**, at {{design.cal_i_a:g}} A and {{design.cal_ta_c:g}} °C. Soldering can shift R10 by {{solder_pct:g}} % plus {{solder_mohm:g}} mΩ, and
{{solder_mohm:g}} mΩ is {{solder_offset_share:g}} % of its value, so no tighter part avoids this. Without calibration the current error is not met. Calibrate
at the 10 Hz setting below, where noise is lowest.

**Multiply the voltage reading by {{k_vb:.5f}}.** R13 protects the U2 voltage input when `BUS_OUT` goes below ground, and
forms a small divider with it. Voltage needs no calibration.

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
   The {{design.i_alert_a:g}} A alert stays active and is not slowed by averaging.
4. Read CURRENT and VBUS on a timer at that rate. Multiply CURRENT by the calibration gain and VBUS by {{k_vb:.5f}}. Power is
   the product. Reading {{design.n_ch_bus}} channels takes at least {{spi_us:.0f}} µs of SPI time.
   Leave {{t_cs_gap_ns:.0f}} ns between one `CS_N` going high and the next going low, so two channels never drive `MISO` together.
5. **Never read DIAG_ALRT while `EN` is high**, not even to poll for new data. The read releases a latched alert and Q1
   turns back on into the short. After a trip, take `EN` low first.
6. **Never set CNVR.** It puts "conversion ready" on the alert output, which turns Q1 off.

## Open Risks

- **Load cable length: an assumption, not a hard limit.** The cable-short results assume at least 12 ft of closely spaced heavy
  wire, estimated at {{design.l_load_lo_uh:g}} µH and {{design.r_load_lead_ohm*1e3:g}} mΩ. A shorter cable works normally. Only a short at its far end is harsher: the current
  into U2 through R13 can pass its {{limit.VBUS-NEG-I*1e3:g}} mA rating, and at about 9 ft Q1 can pass 175 °C **(E)**.
- **One cable short can trip other channels.** The other loads' capacitors feed the short, then recharge. That can add up to
  {{i_other:.0f}} A **(E)** to each channel for several microseconds, ignoring capacitor resistance, which reduces it. After any fault, check `FAULT_N` on
  every channel.
- **D1 surge current.** The {{i_far:.0f}} A peak **(E)** is above its {{tvs_surge:g}} A rating, which is for a much longer 8.3 ms pulse. The energy is
  within its rating.
- **R10 pulse rating.** A cable short puts at most {{e_shunt_mj:.1f}} mJ **(E)** into R10. Its datasheet gives no pulse limit: ask Vishay.
- **Aging.** R10's life-test limit allows the current error to reach ±{{err_i_aged:.0f}} %. Recalibrate if long-term accuracy matters.
- **MISO load.** U2's timing is specified up to 200 pF, and its datasheet gives no pin capacitance. Check the edges with all
  {{design.n_ch_bus}} channels fitted.
- **Layout.** The Q1 temperatures assume 6 cm² of copper. Keep the R9, R6, R1 divider clean: {{leak_ua:.2f}} µA leaking in from `BUS_IN`,
  about {{leak_mohm:.0f}} MΩ, is enough to stop overvoltage recovery at {{design.vbus_nom_v:g}} V.

**On the first board:**

- Turn on into a shorted output, at a low bus voltage first. `ALERT_N` must go low within {{t_alert_max_us:.0f}} µs of the current passing {{design.i_alert_a:g}} A **(E)**. The datasheet's
  planning figure is {{t_alert_plan_us:.0f}} µs, not a maximum.
- Leave a channel on for 10 s. `PGOOD_N` must stay low while U1 tops up C1, about twice a second.

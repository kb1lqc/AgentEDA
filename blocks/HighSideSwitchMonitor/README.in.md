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
| Load capacitance at turn-on | up to {{design.cload_f*1e6:g}} µF |
| Short-circuit trip **(E)** | {{trip_lo:.2f}} to {{trip_hi:.2f}} A, off within {{t_off*1e6:.1f}} µs |
| Current error at {{design.i_design_a:g}} A, after calibration | ±{{err_i:.2f}} % |
| Load voltage error | ±{{err_v:.2f}} % |
| Local board temperature | {{design.ta_min_c:g}} to {{design.ta_max_c:g}} °C |

| Port | Function |
|---|---|
| `BUS_IN` | Supply. The board must provide {{design.cbus_f*1e6:g}} µF here |
| `BUS_OUT` | Switched output |
| `V3V3`, `GND` | {{design.v3v3_nom_v:g}} V logic supply and ground |
| `EN` | Turns the channel on when high. Drive it only from {{design.v3v3_nom_v:g}} V logic on the `V3V3` rail |
| `ALERT_N` | Low when the INA229 has tripped, and also whenever `EN` is low |
| `FAULT_N` | Low on a short circuit, undervoltage or overvoltage. Does not report an INA229 trip |
| `PGOOD_N` | Low when the FET is fully on |
| `CS_N`, `SCLK`, `MOSI`, `MISO` | SPI, {{design.spi_hz*1e-6:g}} MHz. Up to {{design.n_ch_bus}} channels share all but `CS_N` |

## Switch

{{figure switch | High-side switch: TPS48000 controller U1, FET Q1 and shunt R10}}

| Set by | Function | Worst case |
|---|---|---|
| R9, R6, R1 | Bus voltage window | On by {{uv_on_hi:.2f}} V. Off between {{ov_off_lo:.2f}} and {{ov_off_hi:.2f}} V |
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
- **An overvoltage trip may not clear on a 36 V bus.** The bus may have to fall to {{ov_release_lo:.2f}} V first. No requirement
  covers this.
- **The first turn-on after bus power-up can be delayed** by up to {{t_drv_hi*1e3:.0f}} ms while C1 charges.

## Current Measurement

{{figure current-measurement | INA229 monitor U2, measuring across R10 and at BUS_OUT}}

**Each board needs one gain calibration**, at {{design.cal_i_a:g}} A and {{design.cal_ta_c:g}} °C. Soldering can shift R10 by {{solder_pct:g}} % plus {{solder_mohm:g}} mΩ, and
{{solder_mohm:g}} mΩ is {{solder_offset_share:g}} % of its value, so no tighter part avoids this. Without calibration the current error is not met.

**Multiply the voltage reading by {{k_vb:.5f}}.** R13 protects the U2 voltage input when `BUS_OUT` goes below ground, and
forms a small divider with it. Voltage needs no calibration.

## Firmware

1. Before every turn-on, write these registers and read them back. Raise `EN` only if they match.

   | Register | Setting | Meaning |
   |---|---|---|
   | CONFIG | ADCRANGE = 0 | ±{{range0_mv:g}} mV range |
   | ADC_CONFIG | MODE = Ah, VSHCT = 0h | Continuous shunt conversion, {{t_conv_us:g}} µs |
   | SOVL | {{sovl}} | {{design.i_alert_a:g}} A alert |
   | DIAG_ALRT | ALATCH = 1 | Alert stays low until read |

2. Turn on one channel at a time.
3. When `PGOOD_N` goes low, U1 has taken over. **Raise SOVL first**, then set ADCRANGE = 1 for full accuracy and a MODE
   that also converts the bus voltage. The same SOVL
   code means {{sovl_range1_a:g}} A on that range and would shut the channel off.
4. After a trip, **take `EN` low before reading DIAG_ALRT**. The read releases the alert, and with `EN` still high Q1 turns
   back on into the short.

## Open Risks

- **Gate drive (the unmet requirement, accepted by the engineer).** U1 may need {{v_good_hi:.2f}} V to call the gate good, while its
  charge pump may sag to {{vbst_lo:.2f}} V. On such a part `PGOOD_N` and short-circuit protection could drop out.
- **D1 surge current.** The {{i_far:.0f}} A peak **(E)** is above its {{tvs_surge:g}} A rating. The energy is within its rating.
- **Load cable.** The short-circuit results assume at least {{design.l_load_lo_uh:g}} µH and {{design.r_load_lead_ohm*1e3:g}} mΩ, estimated for 15 ft. A shorter or heavier
  cable is worse.
- **Alert delay.** The datasheet gives planning advice, not a maximum. Measure it on the first board.
- **R10 pulse rating.** None is cited for the cable-short current.
- **Not analyzed:** SPI timing and MISO leakage with {{design.n_ch_bus}} channels, and accuracy after aging.
- **Layout.** The Q1 temperatures assume 6 cm² of copper.

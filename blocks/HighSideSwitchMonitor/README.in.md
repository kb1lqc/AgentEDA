# HighSideSwitchMonitor

One channel of a power distribution board: a high-side switch with overload and short-circuit protection, and a current, voltage and
power measurement over SPI. Both use the same shunt, R10.

{{status}}

| Specification | Value |
|---|---|
| Bus voltage | {{design.vbus_lo_v:g}} to {{design.vbus_hi_v:g}} V |
| Load current | {{design.i_design_a:g}} A |
| Load cable assumed for short-circuit results | 12 ft or longer. See [Open Risks](#open-risks) |
| Load capacitance, use limit | 0 to {{design.cload_f*1e6:g}} µF per channel, any ESR |
| Slow trip, overload | {{alert_lo:.1f}} to {{alert_hi:.1f}} A, off within {{t_alert_run_ms:.1f}} ms **(E)** |
| Fast trip, short circuit **(E)** | {{trip_lo:.0f}} to {{trip_hi:.0f}} A, off within {{t_off*1e6:.0f}} µs |
| Current error at {{design.i_design_a:g}} A, calibrated, before noise | ±{{err_i:.2f}} % |
| Load voltage error **(E)** | ±{{err_v:.2f}} % |
| Local board temperature | {{design.ta_min_c:g}} to {{design.ta_max_c:g}} °C |

| Port | Function |
|---|---|
| `BUS_IN` | Supply. **The board must provide {{design.cbus_f*1e6:g}} µF where the supply enters**: 63 V hybrid capacitors, at most {{design.cbus_esr_max_ohm*1e3:g}} mΩ as a bank. One bank serves the whole bus, up to {{design.n_ch_bus}} channels. Supply cable at most 5 ft, supply limit at most {{design.i_fault_hi_a:g}} A |
| `BUS_OUT` | Switched output |
| `V3V3`, `GND` | {{design.v3v3_nom_v:g}} V logic supply and ground. Draws at most {{i_v3v3_ma:.1f}} mA **(E)** |
| `EN` | Turns the channel on when high. Drive it only from {{design.v3v3_nom_v:g}} V logic on the `V3V3` rail. R14 holds it low when nothing drives it |
| `ALERT_N` | Low when the INA229 has tripped, and also whenever `EN` is low. **Connect it only to an input, with no pull-up:** it is also the on/off input of U1, so driving it high turns Q1 on |
| `FAULT_N` | Low on a short circuit, undervoltage or overvoltage. **Wire it to an interrupt input of the processor:** firmware must take `EN` low on it (firmware step 6). Does not report an INA229 trip |
| `PGOOD_N` | Low when the FET is fully on |
| `CS_N`, `SCLK`, `MOSI`, `MISO` | SPI mode 1, {{design.spi_hz*1e-6:g}} MHz. Up to {{design.n_ch_bus}} channels share all but `CS_N` |

## Theory of Operation

The block is an electronic fuse with a meter in it. Load current runs from `BUS_IN` through the shunt R10 and the transistor Q1 to `BUS_OUT`. Two chips
watch the voltage across R10: U1 (TPS48000) drives Q1 and cuts it off in a short, and U2 (INA229) measures and cuts it off in an overload. U1 is fast but
coarse. U2 is accurate but needs a conversion to decide.

```mermaid
flowchart LR
    BI["BUS_IN"] ==> R10["R10<br/>shunt"] ==> Q1["Q1<br/>FET"] ==> BO["BUS_OUT"]
    R10 -.->|"voltage across R10"| U1["U1 TPS48000<br/>fast trip, gate drive"]
    R10 -.->|"voltage across R10"| U2["U2 INA229<br/>meter, slow trip"]
    BO -.->|"voltage"| U2
    U1 -->|"R4, C2: slow on<br/>direct: fast off"| Q1
    U2 -->|"ALERT_N holds<br/>U1 input low"| U1
    EN["EN"] --> U1
    U1 --> F["FAULT_N, PGOOD_N"]
    U2 <--> SPI["SPI"]
    BO --- D1["D1<br/>clamp to GND"]
```

*Block diagram. Thick lines carry the load current, dashed lines are measurements.*

1. **Power-up.** Once `BUS_IN` is above its undervoltage level, U1 starts a charge pump that fills C1, even with `EN` low. Q1 is an N-channel FET, so to stay on its gate must sit
   above the bus. C1 is the small floating supply that makes this possible, and Q1 cannot turn on until it is charged.
2. **Turn-on.** When `EN` goes high, U1 raises the gate slowly. `BUS_OUT` follows the gate, so the load capacitors charge with a limited current
   instead of a surge. `PGOOD_N` goes low when the gate is fully up.
3. **Running.** U2 converts the shunt voltage and the load voltage in turn. It compares every shunt result with its alert limit by itself, with no
   help from the processor.
4. **Fault.** U2 stops an overload by pulling the on/off input of U1 low. U1 stops a short by itself. Both latch: Q1 stays off until firmware clears the
   fault and starts again. **At a low bus a short can end in an undervoltage turn-off instead, which does not latch** ([Open Risks](#open-risks)). When the bus voltage leaves its window, U1 turns Q1 off but does not latch. The alert of U2 and firmware keep it off when the voltage returns.
5. **Turn-off.** The current in the load cable cannot stop at once. It pulls `BUS_OUT` below ground until D1 conducts and takes it.

## Switch

{{figure switch | High-side switch: TPS48000 controller U1, FET Q1 and shunt R10}}

### How It Works

**Soft start.** U1 charges the gate through R4, and C2 slows the rise. Q1 then works as a source follower: `BUS_OUT` climbs with the gate at
{{slew_lo*1e-3:.1f}} to {{slew_hi*1e-3:.1f}} V/ms **(E)**, and the load capacitors draw current in proportion:

```math
\frac{dV}{dt} = \frac{V_{BST} - V_{GS}}{R_4 C_2} \qquad I_{inrush} = C_{load}\,\frac{dV}{dt}
```
```math
fastest: \quad \frac{ {{vbst_hi:g}} - {{vgs_lo:.2f}} }{ {{rc_lo_ms:.3f}}\,ms } = {{slew_hi*1e-3:.1f}}\ V/ms, \qquad {{design.cload_f*1e6:g}}\,µF \cdot {{slew_hi*1e-3:.1f}}\,V/ms = {{inrush_fast:.2f}}\ A
```

V<sub>BST</sub> is the voltage on C1 and V<sub>GS</sub> the gate voltage at which Q1 conducts. Q1 carries current with voltage across it during the ramp, so it heats up. A slower ramp draws less
current but heats Q1 for longer, and R4 is chosen between the two. R2 damps the gate circuit.

**Turn-off.** The pull-down pin of U1 goes straight to the gate and bypasses R4, so the slow turn-on does not slow the turn-off.

**Short circuit.** U1 compares the voltage across R10 with a level set by R5, nominally 2 µA × R5 + 19 mV. The trip current is that level over R10:

```math
I_{trip} = \frac{V_{SCP}}{R_{10}} = \frac{ {{vscp_lo_mv:.1f}}\,mV}{ {{r_hi_m:.2f}}\,mΩ}\ to\ \frac{ {{vscp_hi_mv:.1f}}\,mV}{ {{r_lo_m:.2f}}\,mΩ} = {{trip_lo:.0f}}\ to\ {{trip_hi:.0f}}\ A
```

It starts to compare only when the gate is about
7 V above `BUS_OUT`, which shows that Q1 is fully on. Until then it cannot see a short, and U2 covers the gap with its fastest conversion. No
capacitor is fitted on the timer pin, so nothing delays the trip. R8 on that pin stops the retry timer, so U1 latches off.

**Voltage window.** R9, R6 and R1 divide the bus down for two comparators in U1, one for undervoltage and one for overvoltage. Outside the window U1 turns
Q1 off and pulls `FAULT_N` low. By itself U1 would turn Q1 back on when the voltage returns. To prevent that, U2 watches `BUS_OUT` with two limits of its own, set just inside the
U1 window. A bus that drifts out trips U2 first, and the latched alert keeps Q1 off until firmware has read the cause. A bus that jumps out turns Q1 off through U1. Then
U2 latches only if it finds `BUS_OUT` outside its two limits, and that depends on the load. This is why firmware must also act on `FAULT_N`.

| Set by | Function | Worst case |
|---|---|---|
| R9, R6, R1 | Bus voltage window | On by {{uv_on_hi:.2f}} V, off again between {{uv_off_hi:.2f}} and {{uv_off_lo:.2f}} V falling. Overvoltage: off between {{ov_off_lo:.2f}} and {{ov_off_hi:.2f}} V, back on by {{ov_release_lo:.2f}} V |
| R4, C2 | Soft start | {{inrush_slow:.2f}} to {{inrush_fast:.2f}} A into {{design.cload_f*1e6:g}} µF **(E)** |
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
    I -->|"above {{alert_lo:.1f}} to {{alert_hi:.1f}} A"| S["SLOW TRIP: U2 (INA229)<br/>one measurement averages more than the {{design.i_alert_a:g}} A alert"]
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
| Needs firmware | **Yes** | Only at a low bus: step 6 |
| Reported on | `ALERT_N` | `FAULT_N` |

**Between the two levels only U2 protects the channel.** If its registers are wrong, up to {{trip_hi:.0f}} A can flow until Q1 or R10
overheats. During turn-on U2 is the only protection at any current. Always read its registers back before raising `EN`.

| Fault | Trip | Q1 peak, limit {{limit.FET-TJ:g}} °C |
|---|---|---|
| Turn-on into a short | Slow, turn-on setting | {{most.SHORT-ON-TJ:.0f}} °C **(E)** |
| Lasting overload just below the slow trip | None: carried indefinitely | {{most.SOFT-FET-TJ:.0f}} °C **(E)** |
| Overload between the trips | Slow | {{most.FAULT-TJ:.0f}} °C **(E)** |
| Short at the end of the load cable | Fast. At a low bus undervoltage can come first: firmware step 6 | {{most.FAULT-FAR-TJ:.0f}} °C **(E)** |
| Short applied at the board output while on | Out of scope | Expect Q1 to fail |
| Bus voltage outside the window | Voltage window, then U2 bus alert | Q1 off. Stays off after a slow drift. After a jump it can turn **back on by itself** unless firmware acts, see [Open Risks](#open-risks) |

- **A fault on one channel can turn other channels off (E).** Cutting off a cable short or a heavy overload makes `BUS_IN` dip and spring back, which can trip their voltage window or their current trips. They turn off
  safely and need not ride through it. Bring them back one at a time: the faulty channel trips again.
- **After a trip**, take `EN` low, read DIAG_ALRT to see and clear the cause, and let Q1 cool before a retry: the temperatures above start from a cool
  board. Only an overload may be retried automatically, and only a few times (firmware step 6).
- **Reverse current is not blocked.** The body diode of Q1 conducts from `BUS_OUT` to `BUS_IN` even when off.
- **The first turn-on after bus power-up can be delayed** by up to {{t_drv_hi*1e3:.0f}} ms while C1 charges.

## Current Measurement

{{figure current-measurement | INA229 monitor U2, measuring across R10 and at BUS_OUT}}

### How It Works

U2 finds the current from Ohm's law: it measures the voltage across R10, up to {{vfs_mv:.0f}} mV, and scales it by the SHUNT_CAL register. An error in R10 is
therefore an error in the current, and it is much larger than the error of U2 itself. That is why each channel is calibrated once.

```math
I = \frac{V_{shunt}}{R_{10}} \qquad full\ scale: \quad \frac{ {{vfs_mv:.2f}}\,mV}{ {{r_sh_mohm:g}}\,mΩ} = {{i_fs:.0f}}\ A
```

One converter serves both inputs in turn: first the shunt, then `BUS_OUT` through R13. Each conversion averages its input over the conversion time, so a
longer one is quieter but slower. Averaging many conversions lowers the noise further. The overload alert looks at each single conversion, so averaging
the telemetry does not slow the protection.

| Set by | Function | Worst case |
|---|---|---|
| R10 | Current reading | ±{{err_i:.2f}} % at {{design.i_design_a:g}} A, calibrated, before noise |
| R13 | Protects the U2 voltage input when `BUS_OUT` goes below ground | {{i_pin_ma:.2f}} mA into U2, limit {{limit.VBUS-NEG-I*1e3:g}} mA **(E)** |
| R12 | Damps `MISO` at U2 | One bus, up to {{design.n_ch_bus}} channels |

**Each channel needs its own gain calibration**, at {{design.cal_i_a:g}} A and {{design.cal_ta_c:g}} °C. Soldering can shift R10 by {{solder_pct:g}} % plus {{solder_mohm:g}} mΩ, and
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
   | BUVL, BOVL | 0000h, 7FFFh | Bus alert off: `BUS_OUT` starts at 0 V |
   | DIAG_ALRT | 8001h | Alert latched. Compare bits 15 to 12 only; the rest are status |

2. Turn on one channel at a time and wait for `PGOOD_N` to go low, but not forever: if it has not after {{t_on_wait_ms:.0f}} ms, or `ALERT_N` goes low again after `EN` went high, take `EN`
   low and read DIAG_ALRT. An overload during the ramp shows only on `ALERT_N`.
3. Write ADC_CONFIG for the telemetry rate. The INA229 then converts and averages by itself. ADCRANGE
   stays 0. Every rate works with all {{design.n_ch_bus}} channels running at once. **1 kHz is the fastest setting with a guaranteed
   offset.**

   | Rate | ADC_CONFIG | Shunt / bus × averages | Current noise, typical p-p | Current **(E)** | Voltage **(E)** | Power **(E)** |
   |---|---|---|---|---|---|---|
   | 10 Hz | {{r10_cfg}} | {{r10_sh_us:g}} / {{r10_bus_us:g}} µs × {{r10_avg}} | {{r10_noise_ma:.1f}} mA | ±{{r10_err_i:.2f}} % | ±{{err_v:.2f}} % | ±{{r10_err_p:.2f}} % |
   | 100 Hz | {{r100_cfg}} | {{r100_sh_us:g}} / {{r100_bus_us:g}} µs × {{r100_avg}} | {{r100_noise_ma:.1f}} mA | ±{{r100_err_i:.2f}} % | ±{{err_v:.2f}} % | ±{{r100_err_p:.2f}} % |
   | **1 kHz** | {{r1000_cfg}} | {{r1000_sh_us:g}} / {{r1000_bus_us:g}} µs × {{r1000_avg}} | {{r1000_noise_ma:.1f}} mA | ±{{r1000_err_i:.2f}} % | ±{{err_v:.2f}} % | ±{{r1000_err_p:.2f}} % |
   | 5 kHz | {{r5000_cfg}} | {{r5000_sh_us:g}} / {{r5000_bus_us:g}} µs × {{r5000_avg}} | {{r5000_noise_ma:.1f}} mA | ±{{r5000_err_i:.2f}} % | ±{{err_v:.2f}} % | ±{{r5000_err_p:.2f}} % |

   Errors are worst case at {{design.i_design_a:g}} A after calibration, with half the current noise added. The accuracy requirements leave noise out. The datasheet gives no voltage noise.
   Above 1 kHz it gives no offset limit either; these errors assume the slower limit still holds.
   The {{design.i_alert_a:g}} A alert is the slow trip: it stays active, and averaging does not delay it.
4. **After the first full telemetry cycle, write BUVL = {{buvl_hex}} and BOVL = {{bovl_hex}}** and read them back. These are {{design.v_buvl_v:g}} V and {{design.v_bovl_v:g}} V at `BUS_OUT`. From here a bus voltage
   that drifts out latches the channel off. After a jump, step 6 does. Earlier, the slow-rising `BUS_OUT` would trip them.
5. Read CURRENT and VBUS on a timer at that rate. Multiply CURRENT by the calibration gain and VBUS by {{k_vb:.5f}}. Power is
   the product. Reading {{design.n_ch_bus}} channels takes at least {{spi_us:.0f}} µs of SPI time.
   Leave {{t_cs_gap_ns:.0f}} ns between one `CS_N` going high and the next going low, so two channels never drive `MISO` together.
6. **When `FAULT_N` or `ALERT_N` goes low, take `EN` low**: `FAULT_N` from an edge interrupt that remembers which channel it was, within {{t_alert_max_us:.0f}} µs **(E)**. After a voltage fault `FAULT_N` goes high again by itself, so a level read later can miss it. `ALERT_N` may be polled, since U2's latched alert holds Q1 off until DIAG_ALRT is read (step 7). Then read DIAG_ALRT. After a bus voltage jump this is what keeps Q1 off.
   **Retry automatically only after an overload:** DIAG_ALRT shows SHNTOL (bit 6), neither BUSOL (bit 4) nor BUSUL (bit 3), and `FAULT_N` did not go low. In every other case leave the channel off until the
   operator or the system decides, because `FAULT_N` looks the same after a short and after a bus voltage fault. A retry waits until Q1 has cooled, is limited to a few tries, and starts from step 1.
7. **Never read DIAG_ALRT while `EN` is high**, not even to poll for new data. The read releases a latched alert and Q1
   turns back on into the short. After a trip, take `EN` low first. Then read it:
   without that read, U2 holds the channel off.
8. **Never set CNVR.** It puts "conversion ready" on the alert output, which turns Q1 off.

## Open Risks

- **A shorted channel can turn itself back on, and firmware must stop it (E).** At a low bus the short can pull `BUS_IN` below the undervoltage turn-off, up to {{uv_off_hi:.2f}} V, before the fast trip acts. U1 then turns off, and on again once the bus
  is back: into the short, and with U2 at its slower telemetry setting. Q1 can fail unless `EN` goes low in time (step 6). {{t_alert_max_us:.0f}} µs from `FAULT_N` is always early enough. The interrupt is required, not optional.
- **Do not start into full load above {{design.v_start_max_v:g}} V (E).** With a constant {{design.i_design_a:g}} A load and {{design.cload_f*1e6:g}} µF, Q1 leaves its safe operating area just above {{start_v_max:.1f}} V.
  The specified bus ends at {{design.vbus_hi_v:g}} V, but U1 can still turn on up to {{ov_off_hi:.2f}} V. A resistive load passes to {{design.ov_top_v:g}} V.
- **After a bus voltage jump the channel can still turn itself back on.** U2 latches only if one bus conversion finds `BUS_OUT` below {{buvl_lo:.1f}} V or above {{bovl_hi:.1f}} V. If U1 cuts off first and the load
  leaves `BUS_OUT` between the two, it does not latch, however long the fault lasts. When the bus returns, U1 turns Q1 on, cannot see a short during the ramp, and U2 is still at its slower telemetry
  setting. This is accepted: there is no hardware latch, so **firmware step 6 is required, not optional**.
- **The bus alert has {{margin.BUS-UV-RUN:.1f}} V of room at the lowest bus.** A dip caused by another channel can trip it, and then U2 latches the channel off.
- **Load cable length: an assumption, not a hard limit.** The cable-short results assume at least 12 ft of closely spaced heavy
  wire, estimated at {{design.l_load_lo_uh:g}} µH and {{design.r_load_lead_ohm*1e3:g}} mΩ. A shorter cable works normally, but a short at its far end is harsher.
  Everything still holds at 6 ft. At 3 ft the current into U2 through R13 passes its
  {{limit.VBUS-NEG-I*1e3:g}} mA rating **(E)**.
- **The `BUS_IN` capacitors are not optional.** Without them the supply cable's inductance drives `BUS_IN` past the ratings of U2, Q1 and U1
  when a short or an overload is cut off. With them it peaks at {{most.BUS-IN-PEAK:.1f}} V **(E)**, with one fault at a time and every other channel turning off in the same moment, up to {{design.i_fault_hi_a:g}} A in total. That assumes a supply cable of at most 5 ft, {{design.l_supply_hi_uh:g}} µH. The {{limit.BUS-IN-PEAK:g}} V rating is reached at {{l_sup_max_uh:.1f}} µH, about {{ft_sup_max:.1f}} ft of loosely spaced wire. Their part number is not chosen yet.
- **The accuracy limits are missed by a hair (`CUR-ERR-BOL`, `PWR-ERR-BOL`).** The limits are {{limit.CUR-ERR-BOL*100:g}} % current and {{limit.PWR-ERR-BOL*100:g}} % power. At −{{design.i_design_a:g}} A the worst case is {{err_i3:.4f}} % and {{err_p_rev:.3f}} % **(E)**; at +{{design.i_design_a:g}} A the power error is {{err_p3:.3f}} %. U2's nonlinearity has only a typical figure and is not counted for current:
  it could add {{inl_i:.2f}} %.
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
  on the TMR pin, and R8 stays fitted there. Other channels may turn off. Repeat at the lowest bus voltage you will use, and check that every channel whose `FAULT_N` went low stays off.
- Leave a channel on for 10 s. `PGOOD_N` must stay low while U1 tops up C1.

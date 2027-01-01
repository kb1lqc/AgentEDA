# HighSideSwitchMonitor: Analysis

The math behind the numbers in the [README](README.md). [analysis.py](analysis.py) computes every value on this page.

- Values are worst case. **(E)** marks an estimate: it uses a typical curve, an assumed value or a simplified model.
- Datasheet pages for the part data are in each part's `component.toml`. The reason for each design value is in [topology.toml](topology.toml).
- A **hand check** is a closed-form answer for a result the analysis gets another way. The page cannot be generated if the two drift apart.
- The method and this format are the same for every block: [BLOCK_ANALYSIS.md](../../docs/BLOCK_ANALYSIS.md).

## Claims

| README claim | Value | Math |
|---|---|---|
| Slow trip | {{alert_lo:.1f}} to {{alert_hi:.1f}} A, within {{t_alert_run_ms:.1f}} ms | [Slow Trip](#slow-trip) |
| Fast trip | {{trip_lo:.0f}} to {{trip_hi:.0f}} A, within {{t_off*1e6:.0f}} µs | [Fast Trip](#fast-trip) |
| Cable short, peak current | {{i_far:.0f}} A | [Cable Short](#cable-short) |
| Cables shorter than 12 ft | Holds at 6 ft, not at 3 ft | [Cable Short](#cable-short) |
| `BUS_IN` peak | {{most.BUS-IN-PEAK:.1f}} V | [BUS_IN Peak](#bus_in-peak) |
| Q1 peak temperatures | {{most.FAULT-TJ:.0f}} to {{most.SHORT-ON-TJ:.0f}} °C | [Q1 Temperature](#q1-temperature) |
| Longest `ALERT_N` delay in the first-board test, and the firmware deadline after `FAULT_N` | {{t_alert_max_us:.0f}} µs | [Q1 Temperature](#q1-temperature) |
| R10 pulse | {{e_over_mj:.0f}} mJ | [R10 Pulse](#r10-pulse) |
| D1 and the U2 voltage input | {{i_far:.0f}} A, {{i_pin_ma:.2f}} mA | [Output Clamp](#output-clamp) |
| Voltage window | Off between {{ov_off_lo:.2f}} and {{ov_off_hi:.2f}} V | [Voltage Window](#voltage-window) |
| Leakage that stops overvoltage recovery | {{leak_ua:.2f}} µA | [Voltage Window](#voltage-window) |
| First turn-on delay | {{t_drv_hi*1e3:.0f}} ms | [Soft Start](#soft-start) |
| Soft start | {{inrush_slow:.2f}} to {{inrush_fast:.2f}} A | [Soft Start](#soft-start) |
| Load current plus inrush, highest | {{i_start:.2f}} A | [Soft Start](#soft-start) |
| Start with {{design.i_design_a:g}} A of constant-current load | Proven to {{start_v_max:.1f}} V | [Soft Start](#soft-start) |
| Bus voltage alert | Below {{buvl_lo:.2f}} to {{buvl_hi:.2f}} V, above {{bovl_lo:.2f}} to {{bovl_hi:.2f}} V | [Bus Voltage Alert](#bus-voltage-alert) |
| Undervoltage turn-off | {{uv_off_lo:.2f}} to {{uv_off_hi:.2f}} V | [Voltage Window](#voltage-window) |
| U1 input while `EN` floats | {{inp_off:.3f}} V | [Enable Input](#enable-input) |
| Current error | ±{{err_i:.2f}} % | [Current Error](#current-error) |
| Voltage error | ±{{err_v:.2f}} % | [Voltage and Power Error](#voltage-and-power-error) |
| Current noise, 10 Hz to 5 kHz | {{r10_noise_ma:.1f}} to {{r5000_noise_ma:.1f}} mA, typical | [Current Error](#current-error) |
| Power error, 10 Hz to 5 kHz | ±{{r10_err_p:.2f}} to {{r5000_err_p:.2f}} % | [Voltage and Power Error](#voltage-and-power-error) |
| Current error after aging | ±{{err_i_aged:.0f}} % | [Current Error](#current-error) |
| Reading all channels | {{spi_us:.0f}} µs | [SPI Time](#spi-time) |

## Shunt Resistance

**Requirements:** `VSENSE-HEADROOM`, `SHUNT-P`, `SHUNT-ELEM-T`, `SOFT-SHUNT-P`

Every trip and pulse result uses the range of R10, not its nominal {{design.rshunt_ohm*1e3:g}} mΩ:

```math
R_{10} = R_0\,[1 \pm tol \pm TCR\,(T - 25)] \pm (s_{\%} R_0 + s_0)
```

The tolerance is {{sh_tol:g}} %, the TCR {{sh_tcr:g}} ppm/°C, and the soldering shift {{solder_pct:g}} % plus {{solder_mohm:g}} mΩ. The element runs {{theta:g}} °C/W
above the board **(E)**, so at the highest slow trip it reaches {{t_hot:.0f}} °C. The result is **{{r_lo_m:.2f}} to {{r_hi_m:.2f}} mΩ**.

Power and element temperature depend on each other through the resistance, so they are solved together:

```math
T = T_A + \theta\,I^2 R_{10}(T)
```

At {{design.i_design_a:g}} A that is {{t6:.0f}} °C and {{p6:.2f}} W, against the {{limit.SHUNT-P:g}} W rating.

## Slow Trip

**Requirements:** `TRIP-MAX`, `ALERT-RUN`

U2 compares each shunt conversion with a fixed register limit, so the shunt and gain errors move the real trip current:

```math
I_{slow} = I_{set}\left[1 \pm \left(tol + s_{\%} + \frac{s_0}{R_0} + e_{gain}\right)\right] = {{design.i_alert_a:g}}\,(1 \pm {{alert_err*0.01:.4f}}) = \mathbf{ {{alert_lo:.2f}}\ to\ {{alert_hi:.2f}}\ A}
```

The soldering offset alone is {{solder_offset_share:g}} % of R10. The gain error adds {{gain_err:g}} %.

**Time to trip (E).** An overload can start just after a shunt conversion began. U2 then finishes that one, converts the bus voltage, and
needs one more full shunt conversion. At 1 kHz, the slowest case:

```math
t_{slow} = 2\,t_{shunt} + t_{bus} + t_{alert} + t_{U1} = 2 \cdot {{ts_us:.0f}} + {{tb_us:.0f}} + {{design.t_alert_extra_s*1e6:g}} + {{tpd_us:.2f}}\ \mu s = \mathbf{ {{t_alert_run_ms:.2f}}\ ms}
```

The conversion times include the slowest U2 clock. {{design.t_alert_extra_s*1e6:g}} µs for U2 to pull `ALERT_N` low is an assumption.

**Register.** SOVL = {{design.i_alert_a:g}} A × {{design.rshunt_ohm*1e3:g}} mΩ / 5 µV = {{sovl_hex}}.

## Fast Trip

**Requirements:** `SC-TRIP-MIN`

R5 sets the threshold voltage across R10. The datasheet gives limits at 28 kΩ and 140.5 kΩ, and a straight line in between bounds
{{design.riscp_ohm*1e-3:g}} kΩ **(E)**:

```math
V_{SCP} = V_{28k} + (V_{140k5} - V_{28k})\,\frac{R_5 - 28\,k\Omega}{140.5\,k\Omega - 28\,k\Omega}
```

| | At 28 kΩ | At 140.5 kΩ | At R5, with its error |
|---|---|---|---|
| Lowest | {{row28_lo_mv:.1f}} mV | {{row140_lo_mv:.0f}} mV | {{vscp_lo_mv:.1f}} mV |
| Highest | {{row28_hi_mv:.1f}} mV | {{row140_hi_mv:.0f}} mV | {{vscp_hi_mv:.1f}} mV |

```math
I_{fast} = \frac{V_{SCP}}{R_{10}} = \frac{ {{vscp_lo_mv:.1f}} }{ {{r_hi_m:.2f}} }\ to\ \frac{ {{vscp_hi_mv:.1f}} }{ {{r_lo_m:.2f}} } = \mathbf{ {{trip_lo:.1f}}\ to\ {{trip_hi:.1f}}\ A}
```

The {{t_off*1e6:.0f}} µs turn-off is a datasheet limit, specified with nothing on the TMR pin.

## Cable Short

**Requirements:** `FAULT-FAR-I`, `FAULT-CS`

A short at the end of a 12 ft load cable, channel already carrying {{design.i_design_a:g}} A **(E)**.

**Peak current.** It is highest at the highest bus, {{design.vbus_hi_v:g}} V. The cable inductance limits how fast the current climbs. It keeps climbing for the {{t_off*1e6:.0f}} µs U1 needs after the highest
fast trip:

```math
L\,\frac{di}{dt} = V_{BUS} - i\,R \qquad R = R_{cable} + R_{10} + R_{Q1} = {{r_loop_m:.1f}}\ m\Omega \qquad L = {{cab0_l:g}}\ \mu H
```

```math
I_{pk} = \frac{V_{BUS}}{R} - \left(\frac{V_{BUS}}{R} - I_{fast}\right)e^{-t_{off} R/L} = {{i_end:.0f}} - ({{i_end:.0f}} - {{trip_hi:.1f}})\,e^{-{{t_off*1e6:.0f}}/{{tau_us:.1f}}} = {{h_i_far:.0f}}\ A
```

That hand check holds the bus at {{design.vbus_hi_v:g}} V. The model lets the bus sag as it feeds the short, and gives **{{i_far:.0f}} A**.

**The model.** It steps these equations every 20 ns, for the short, the supply and the other channels together:

```math
L_s \frac{di_s}{dt} = v_s - v \qquad C_s \frac{dv_s}{dt} = -i_s
```
```math
L_o \frac{di_o}{dt} = v_o - v - i_o R_o \qquad C_o \frac{dv_o}{dt} = -i_o
```
```math
C_{BUS} \frac{dv_c}{dt} = i_s + n\,i_o - i \qquad v = v_c + ESR\,(i_s + n\,i_o - i)
```

*v* is `BUS_IN`, *s* the supply, and *o* one of *n* other channels with its own cable and load capacitor. While the short lasts, the other
channels feed it (*i*<sub>o</sub> positive).

It runs at {{design.vbus_hi_v:g}} V, the worst for the results in the table, and at {{design.vbus_lo_v:g}} V, where the short lasts longer, over every combination of 0 to {{cab_others:g}} other loads, 20 to {{design.cload_f*1e6:g}} µF each, supply cable {{design.l_supply_lo_uh:g}} to {{design.l_supply_hi_uh:g}} µH, `BUS_IN` capacitance ±{{design.cbus_tol*100:g}} %, ESR 0
to {{design.cbus_esr_max_ohm*1e3:g}} mΩ, and strongest and weakest Q1. The worst result at each load cable inductance (loosely spaced wires have more).

| Cable | Peak current | On-time at {{design.vbus_hi_v:g}} V | Q1 peak | `BUS_IN` peak |
|---|---|---|---|---|
| {{cab0_l:g}} µH | {{cab0_i:.0f}} A | {{cab0_t:.1f}} µs | {{cab0_tj:.0f}} °C | {{cab0_bus:.1f}} V |
| {{cab1_l:g}} µH | {{cab1_i:.0f}} A | {{cab1_t:.1f}} µs | {{cab1_tj:.0f}} °C | {{cab1_bus:.1f}} V |
| {{cab2_l:g}} µH | {{cab2_i:.0f}} A | {{cab2_t:.1f}} µs | {{cab2_tj:.0f}} °C | {{cab2_bus:.1f}} V |
| {{cab3_l:g}} µH | {{cab3_i:.0f}} A | {{cab3_t:.1f}} µs | {{cab3_tj:.0f}} °C | {{cab3_bus:.1f}} V |
| {{cab4_l:g}} µH | {{cab4_i:.0f}} A | {{cab4_t:.1f}} µs | {{cab4_tj:.0f}} °C | {{cab4_bus:.1f}} V |

Q1 is hottest at {{l_hot:g}} µH, the longest on-time for which
a weak Q1 is still held at its saturation current.

**The other channels** may turn off when this happens. That is accepted: the bus dips and springs back, and their load capacitors recharge through them. They are cut off like any other channel, at far less current than the short itself.

**Shorter cables.** Same model, with cable inductance and resistance scaled by length, closely spaced wires:

| Cable | Peak current | Q1 peak | U2 voltage input, limit {{limit.VBUS-NEG-I*1e3:g}} mA |
|---|---|---|---|
| 9 ft | {{ft9_i:.0f}} A | {{ft9_tj:.0f}} °C | {{ft9_pin:.2f}} mA |
| 6 ft | {{ft6_i:.0f}} A | {{ft6_tj:.0f}} °C | {{ft6_pin:.2f}} mA |
| 3 ft | {{ft3_i:.0f}} A | {{ft3_tj:.0f}} °C | **{{ft3_pin:.2f}} mA** |

Bold is over the limit.

## BUS_IN Peak

**Requirements:** `BUS-IN-PEAK`

Two cases **(E)**. The higher one counts, with the other channels on top.

**Overload cut off.** The current in the supply cable cannot stop at once. It rings into the smallest `BUS_IN` capacitance while the supply still pushes at the far end. Without damping, which ESR would add:

```math
V_{pk} = V_{BUS} + I \sqrt{\frac{L_s}{C_{BUS}}} = {{design.vbus_hi_v:g}} + {{trip_hi:.1f}} \sqrt{\frac{ {{design.l_supply_hi_uh:g}} }{ {{cbus_lo_uf:.0f}} }} = \mathbf{ {{h_bus:.1f}}\ V}
```

**Cable short cut off.** The [model above](#cable-short) gives {{bus_short:.1f}} V.

**The other channels turn off too.** Either peak is above their lowest overvoltage trip, {{ov_off_lo:.2f}} V. Their load current then also has nowhere to go but the capacitors. Worst: all of it at the same moment, {{design.i_fault_hi_a:g}} A, the highest supply limit:

```math
\Delta V = {{design.i_fault_hi_a:g}} \sqrt{\frac{ {{design.l_supply_hi_uh:g}} }{ {{cbus_lo_uf:.0f}} }} = {{h_others:.1f}}\ V
```

Together **{{most.BUS-IN-PEAK:.1f}} V**, against a limit of {{limit.BUS-IN-PEAK:g}} V. With 200 µF it would be {{bus_200:.1f}} V: too much.

**Without the capacitors** only the channels' own bypass capacitors are left, {{cbyp_lo_nf:.0f}} nF each at {{design.vbus_hi_v:g}} V ([Bypass Capacitors](#bypass-capacitors)). The same model then gives {{bare_bus:.0f}} V, which destroys parts.

## Q1 Temperature

**Requirements:** `FET-TJ`, `SOFT-FET-TJ`, `FAULT-TJ`, `FAULT-I-LIMIT`, `FAULT-ID-PULSE`, `FAULT-FAR-TJ`, `SHORT-ON-TJ`

All **(E)**. On-resistance is the {{rds10_m:.1f}} mΩ limit at 10 V gate drive, scaled by typical curves to {{vgs_weak:g}} V and to temperature. Limit: {{limit.FET-TJ:g}} °C.

**Steady current.** Solved for the temperature at which heating and on-resistance agree, on 6 cm² of copper:

```math
T_J = T_A + R_{\theta JA}\,I^2\,R_{on}(T_J)
```

- {{design.i_design_a:g}} A: {{tj6:.0f}} °C.
- Just below the highest slow trip: {{design.ta_max_c:g}} + {{rthja:g}} × {{alert_hi:.2f}}² × {{rds_tj0_m:.2f}} mΩ = **{{tj0:.0f}} °C**. The faults below start from here.

**Overload between the trips.** The highest fast-trip current for the longest slow-trip time:

```math
T_J = T_{J0} + I^2\,R_{on}(T_J)\,Z_{\theta JC}(t_{slow}) = {{tj0:.1f}} + {{trip_hi:.1f}}^2 \cdot {{rds_over_m:.2f}}\,m\Omega \cdot {{z_over:.3f}} = \mathbf{ {{most.FAULT-TJ:.0f}}\ ^\circ C}
```

**Cable short.** The worst case is not the highest current. It is a weak Q1 at the end of its on-time, unable to carry more than its
saturation current, with most of the bus voltage across it:

```math
I_{sat} = \frac{g_{fs}^2}{4 \cdot 50\,A}(V_{GS} - V_{th})^2 = \frac{ {{gfs_lo:g}}^2}{200}({{vgs_weak:g}} - {{vth_hi:g}})^2 = {{isat:.0f}}\ A
```
```math
P = I_{sat}\,[V_{BUS} - I_{sat}(R_{cable} + R_{10})] = {{p_sat:.0f}}\ W
```
```math
T_J = T_{J0} + P\,Z_{\theta JC}({{t_hot_us:.1f}}\,\mu s) = {{tj0:.1f}} + {{p_sat:.0f}} \cdot {{z_hot:.4f}} = {{h_tj_far:.0f}}\ ^\circ C
```

This counts the full power for the whole on-time, which is pessimistic. The model gives **{{most.FAULT-FAR-TJ:.0f}} °C**, with the {{l_hot:g}} µH cable.

**Turn-on into a short.** The gate rises slowly, so Q1 is never fully on: current follows the gate, and Q1 takes the whole bus voltage. The fast trip is blind here.

```math
v_{GS}(t) = V_{BST}\,(1 - e^{-t/R_4 C_2}) \qquad i(t) = \frac{g_{fs}^2}{4 \cdot 50\,A}(v_{GS} - V_{th})^2
```
```math
T_J(t) = T_A + \sum_k \Delta P_k\,Z_{\theta JC}(t - t_k) \qquad P = v_{BUS}\,i
```

U2 ends it once the average over one {{t_conv_us:g}} µs conversion passes the slow trip, and never sooner than 1.5 conversions after the current
itself does, as its datasheet advises. The worst gate, Q1 and timing combination gives **{{most.SHORT-ON-TJ:.0f}} °C**. Run backwards to exactly {{limit.SHORT-ON-TJ:g}} °C, the
same model allows U2 at most {{t_alert_max_us:.0f}} µs: the limit for the first-board test.

**Firmware deadline.** A shorted channel that turned off on undervoltage turns on again once the bus is back. The {{t_alert_max_us:.0f}} µs above count from the current passing the slow trip. After a restart even a hot Q1 with the fastest gate does not conduct for the first {{t_gate_us:.0f}} µs, and its current then rises slowly, so the same
{{t_alert_max_us:.0f}} µs counted from `FAULT_N` is on the safe side.

## R10 Pulse

**Requirements:** none, Vishay guarantees no pulse limit

**Overload.** The highest fast-trip current for the longest slow-trip time, with R10 already at {{t_hot:.0f}} °C **(E)**:

```math
E = I^2 R\,t = {{trip_hi:.1f}}^2 \cdot {{r_hot_m:.2f}}\,m\Omega \cdot {{t_alert_run_ms:.2f}}\,ms = \mathbf{ {{e_over_mj:.0f}}\ mJ}
```

**What Vishay's calculator allows (E).** {{design.shunt_pulse_j_per_ohm:g}} J/Ω at 25 °C, falling in a straight line to zero {{design.shunt_pulse_rise_c:g}} °C higher:

```math
E_{max} = {{pulse25_mj:.0f}}\,mJ \cdot \frac{ {{design.shunt_pulse_rise_c:g}} - ({{t_hot:.0f}} - 25)}{ {{design.shunt_pulse_rise_c:g}} } = \mathbf{ {{e_pulse_mj:.0f}}\ mJ}
```

This is a design tool, for one pulse, not a guaranteed limit.

**Cable short.** The same energy, added up over the model's current, at the lowest bus, where the short lasts longest: {{e_shunt_mj:.2f}} mJ.

## Output Clamp

**Requirements:** `TVS-FWD-E`, `TVS-FWD-I2T`, `VBUS-NEG-I`

When Q1 cuts off a cable short, the cable's current continues through D1 and pulls `BUS_OUT` below ground **(E)**.

- **D1 current** starts at the peak, {{i_far:.0f}} A, and falls to zero as D1 absorbs the cable's energy.
- **D1 energy** is ½ L I² = {{e_tvs_mj:.1f}} mJ at worst, over all cables. That leaves {{margin.TVS-FWD-E*100:.0f}} % of its pulse rating at {{design.ta_max_c:g}} °C.
- **D1 heating**, compared as I²t with its {{tvs_surge:g}} A, 8.3 ms surge rating, leaves {{margin.TVS-FWD-I2T*100:.0f}} %.
- **U2 voltage input.** R13 sees the whole D1 forward voltage: {{vf:.1f}} V / {{design.r_vb_ohm*1e-3:g}} kΩ, at its lowest, = **{{i_pin_ma:.2f}} mA**. Limit {{limit.VBUS-NEG-I*1e3:g}} mA.

## Voltage Window

**Requirements:** `UVLO-RISE`, `OV-RISE`, `OV-RELEASE`, `OV-RISE-MAX`

R9, R6 and R1 divide `BUS_IN` for the two U1 inputs. With the pin leakage currents, the bus voltage at each threshold is:

```math
V_{on} = V_{th} + R_9\left(\frac{V_{th} + I_{OV} R_1}{R_6 + R_1} + I_{EN}\right)
```
```math
V_{off} = V_{th}\left(1 + \frac{R_9 + R_6}{R_1}\right) + I_{OV}(R_9 + R_6) + I_{EN} R_9
```

Each resistor varies ±{{rf_pct:.2f}} %: tolerance, TCR from 20 °C, and the datasheet's limits for soldering heat and the 1000 h endurance test. Leakage is up to {{ien_na:.0f}} nA (EN/UVLO) and {{iov_na:.0f}} nA (OV), in either direction.

| Result | Threshold used | Bus voltage |
|---|---|---|
| On by | {{vth_uv:g}} V | {{h_uv_on:.2f}} V |
| Off, lowest | {{vth_ovr_lo:g}} V | {{h_ov_lo:.2f}} V |
| Off, highest | {{vth_ovr_hi:g}} V | {{h_ov_hi:.2f}} V |
| Back on, lowest | {{vth_ovf:g}} V | {{h_ov_rel:.2f}} V |

**Board leakage.** The lowest release level is only {{margin.OV-RELEASE:.2f}} V above {{design.vbus_nom_v:g}} V. Leakage into the divider that uses it up:
{{margin.OV-RELEASE:.3f}} V / (R9 + R6) = **{{leak_ua:.2f}} µA**, which is {{leak_mohm:.0f}} MΩ from `BUS_IN`.

## Bus Voltage Alert

**Requirements:** `BUS-UV-LATCH`, `BUS-UV-RUN`, `BUS-OV-LATCH`, `BUS-OV-RUN`

U2 also compares every `BUS_OUT` reading with two limits. A limit set to V<sub>set</sub> trips within the reading error and half a register step:

```math
V_{trip} = V_{set}\,(1 \pm {{err_v:.2f}}\,\%) \pm 1.6\,mV
```

| Limit | Set to | Trips between | Must lie between |
|---|---|---|---|
| Undervoltage | {{design.v_buvl_v:g}} V | {{buvl_lo:.2f}} and {{buvl_hi:.2f}} V | U1 turn-off at {{uv_off_hi:.2f}} V, and {{design.vbus_lo_v:g}} V less {{v_drop_mv:.0f}} mV of drop in R10 and Q1 **(E)** |
| Overvoltage | {{design.v_bovl_v:g}} V | {{bovl_lo:.2f}} and {{bovl_hi:.2f}} V | {{design.vbus_hi_v:g}} V, and U1 turn-off at {{ov_off_lo:.2f}} V |

The register values in the README include the {{k_vb:.5f}} divider factor of R13, because U2 compares before firmware can correct it.

## Soft Start

**Requirements:** `ALERT-START`, `START-BLANK`, `TURNON-TJ`, `TURNON-SOA`, `TURNON-SOA-25`, `TURNON-VMAX`

While `BUS_OUT` follows the gate, C1 rides up with it. R4 therefore keeps the same voltage across it, the drive V<sub>BST</sub> less the gate-to-source voltage of
Q1, and charges C2 with a constant current. That sets the rise rate, and the rate sets the inrush current:

```math
\frac{dV}{dt} = \frac{V_{BST} - V_{GS}}{R_4 C_2} \qquad I_{inrush} = C_{load}\,\frac{dV}{dt}
```

| | Gate drive | V<sub>GS</sub> of Q1 **(E)** | R4 × C2 | Rise rate | Inrush into {{design.cload_f*1e6:g}} µF |
|---|---|---|---|---|---|
| Slowest | {{vbst_lo:g}} V | {{vgs_hi:.2f}} V | {{rc_hi_ms:.3f}} ms | {{slew_lo*1e-3:.1f}} V/ms | {{inrush_slow:.2f}} A |
| Fastest | {{vbst_hi:g}} V | {{vgs_lo:.2f}} V | {{rc_lo_ms:.3f}} ms | {{slew_hi*1e-3:.1f}} V/ms | {{inrush_fast:.2f}} A |

With a {{design.i_design_a:g}} A load the fastest start draws {{i_start:.2f}} A, below the lowest slow trip, {{alert_lo:.2f}} A.

V<sub>GS</sub> is lowest at the lowest threshold with Q1 hot: the 25 °C minimum, less the fall of the datasheet's typical curve up to 175 °C. It is highest at the highest
threshold, raised the same way to 0 °C, plus what the load and inrush current need. TI's own formula (datasheet equation 3) has 0.63 V<sub>BST</sub> on top. That is the average of a gate that charges from ground,
and gives a ramp up to 1.4 times slower.

**Heat in Q1.** Q1 carries the load and inrush current with the falling difference between `BUS_IN` and `BUS_OUT` across it. The analysis steps through the ramp, adds up the junction
temperature from the transient thermal impedance curve, and compares each step with the safe operating area. With a constant {{design.i_design_a:g}} A load the slowest ramp is worst. It passes at
{{design.vbus_hi_v:g}} V and up to {{start_v_max:.1f}} V. `TURNON-VMAX` asks for {{design.v_start_max_v:g}} V. U1 can still turn on up to {{ov_off_hi:.2f}} V. Only a resistive load is proven there, up to {{design.ov_top_v:g}} V.

**First turn-on delay.** U1 charges C1 first: C1 V / I = {{cbst_hi_nf:.0f}} nF × {{v_uvb:g}} V / {{ibst_ua:.0f}} µA = {{t_drv_hi*1e3:.0f}} ms.

## Enable Input

**Requirements:** `EN-LEVEL`, `EN-OFF`

**While `EN` floats**, R14 holds the U1 input low **(E)**. Leakage from the host pins on `EN` and `ALERT_N` ({{i_host_na:.0f}} nA each, STM32H723) and
from the U2 alert output ({{i_ina_ua:g}} µA, printed at 25 °C only) flows out through it, the last two through R11 as well:

```math
V_{INP} = (I_{EN} + I_{ALERT} + I_{U2})\,R_{14} + (I_{ALERT} + I_{U2})\,R_{11} = {{i_off_ua:.2f}}\ µA \cdot {{r_pd_hi_k:.1f}}\ kΩ + {{i_off2_ua:.2f}}\ µA \cdot {{r_al_hi_k:.2f}}\ kΩ = {{h_inp_off:.3f}}\ V
```

The limit is {{limit.EN-OFF:g}} V. All leakages at their maximum and both resistors at their highest are the worst case.

**While `EN` is driven high**, R14 only loads the host. The U1 input is the `V3V3` minimum less its own leakage through R11, {{margin.EN-LEVEL:.2f}} V above the
{{limit.EN-LEVEL:g}} V it needs.

## Bypass Capacitors

**Requirements:** `CBYP-MIN`

C3 and C5 lose capacitance at DC voltage. Murata's typical curve at low ripple, 0.01 Vrms, gives {{cbyp_typ_nf:.0f}} nF at {{design.vbus_hi_v:g}} V for a part that measures exactly {{design.cbyp_f*1e9:g}} nF without DC voltage at 1 Vrms **(E)**. Lowest
tolerance and temperature factor on top:

```math
C = {{cbyp_typ_nf:.1f}} \cdot (1 - {{cbyp_tol:g}})(1 - {{cbyp_tc:g}}) = {{cbyp_lo_nf:.0f}}\ nF
```

The limit is {{design.cbyp_min_f*1e9:g}} nF, which the U1 datasheet recommends at VS (C5). For SRC (C3) it asks only 22 nF. Aging is not included.

## Current Error

**Requirements:** `CUR-ERR-BOL`

One gain calibration at {{design.cal_i_a:g}} A removes the fixed part of the shunt and gain errors. What is left at −{{design.i_design_a:g}} A, before noise. Reverse current is the worst case: the calibration is at a positive current, so an offset adds instead of partly cancelling.

| Source | Calculation | Error |
|---|---|---|
| Reference meter used to calibrate | assumed | {{ei_ref:.3f}} % |
| R10 warms from {{t_cal_lo:g}} to {{t6:.0f}} °C | {{sh_tcr:g}} ppm/°C × the rise × {{k_r:.3f}} | {{ei_tcr:.3f}} % |
| U2 gain drift, {{t_cal_lo:g}} to {{design.ta_max_c:g}} °C | datasheet drift × the rise | {{ei_gain:.3f}} % |
| U2 offset and its drift | offset / (I × R10), less the part calibrated out | {{ei_vos:.3f}} % |
| U2 offset change with bus voltage and `V3V3` | common-mode and supply rejection, calibrated at one end of the range and used at the other, times the calibration gain | {{ei_cm:.3f}} % |
| Register step | {{i_lsb_ua:g}} µA at {{design.cal_i_a:g}} A and at {{design.i_design_a:g}} A | {{ei_lsb:.3f}} % |
| **Sum, a hand check** | | **{{h_err_i:.3f}} %** |

The {{k_r:.3f}} is there because the soldering shift can lower R10 without lowering its temperature change. The analysis searches every combination directly and gets **±{{err_i:.3f}} %**.

**Not counted:** U2's nonlinearity, for which the datasheet has only a typical figure and does not say what it is a fraction of. Taken as a fraction of full scale it would add {{inl_i:.3f}} % **(E)**.

**Aging** adds a resistance shift after calibration, up to R10's life-test limit. The same search then gives ±{{err_i_aged:.0f}} %.

**Noise** uses the effective bits (ENOB) the datasheet gives for each setting, and the {{vfs_mv:g}} mV range in both directions:

```math
I_{noise,pp} = \frac{2\,V_{FS}}{2^{ENOB}\,R_{10}}
```

The errors in the README's telemetry table add half of this to the current error.

## Voltage and Power Error

**Requirements:** `VBUS-ERR-BOL`, `PWR-ERR-BOL`

No calibration. Worst case at {{design.vbus_lo_v:g}} V, where fixed errors weigh most:

| Source | Error |
|---|---|
| U2 gain | {{ev_gain:.3f}} % |
| Gain drift, 25 to {{design.ta_max_c:g}} °C | {{ev_drift:.3f}} % |
| Offset and its drift | {{ev_vos:.3f}} % |
| R13 against the U2 input resistance, 800 kΩ to 1.2 MΩ | {{ev_zin:.3f}} % |
| Register step | {{ev_lsb:.3f}} % |
| Non-linearity and supply rejection, typical figures **(E)** | {{ev_typ:.3f}} % |
| **Sum, a hand check** | **{{h_err_v:.3f}} %** |

The analysis gives **±{{err_v:.3f}} %**. R13's nominal effect is removed by the reading factor 1 + {{design.r_vb_ohm*1e-3:g}} kΩ / 1 MΩ = {{k_vb:.5f}}.

**Power** is the product of the two readings, at +{{design.i_design_a:g}} A:

```math
e_P = (1 + e_I)(1 + e_V) - 1
```

## Logic Supply Current

**Requirements:** `V3V3-I`

The most the block draws from `V3V3`: U2, the pull-ups R3 and R7 with both outputs low, and U2 charging {{design.c_miso_f*1e12:g}} pF on `MISO` at every second clock. That is the load at which U2's timing
is specified, so a real bus draws less. R11 and R14 are fed by the host through `EN`, not from `V3V3`.

```math
I = {{iq_ma:g}} + 2 \cdot \frac{ {{v33_hi:.3f}} }{ {{r_pu_lo_k:.3f}}\ k\Omega } + {{design.c_miso_f*1e12:g}}\,pF \cdot {{v33_hi:.3f}} \cdot \frac{ {{design.spi_hz*1e-6:g}}\ MHz }{2} = \mathbf{ {{i_v3v3_ma:.1f}}\ mA}
```

The leakage of U2's digital pins is a few microamps and is counted in the result. **(E)**: the supply current of U2 is guaranteed without SPI traffic only; the small extra current its datasheet plots with a running clock is not counted. The first charge of C6 at power-up is not.

## SPI Time

**Requirements:** none, it only sets how often firmware can read

Each channel needs two reads, CURRENT and VBUS, of 8 address and 24 data bits: {{design.n_ch_bus}} × 2 × 32 bits / {{design.spi_hz*1e-6:g}} MHz = {{spi_us:.0f}} µs. Gaps between reads add to it.

## All Requirements

Method: *corners of N* tries every combination of the lowest and highest values of N inputs. *Direct* works from worst values, or searches its
own model, inside the function. Statements are in [requirements.toml](requirements.toml).

{{requirements}}

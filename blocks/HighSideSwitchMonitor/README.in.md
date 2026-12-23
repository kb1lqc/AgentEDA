# HighSideSwitchMonitor

**{{design.vbus_lo_v:g}} V to {{design.vbus_hi_v:g}} V, {{design.i_design_a:g}} A High-Side Switch and SPI Power Monitor**

| | |
|---|---|
| **Date** | December 23, 2026 |
| **Version** | 1.0 |
| **Schematic** | [HighSideSwitchMonitor.kicad_sch](HighSideSwitchMonitor.kicad_sch), revision A |
| **Lifecycle** | Draft. The requirements and this document are not reviewed |
| **Author** | Bryce Salmi, KB1LQC (document drafted with Claude Code) |

## Introduction

HighSideSwitchMonitor is one channel of a multi-channel power distribution board. It switches a variable high-side bus
to a load at the end of a cable, shuts the load off when the cable or the load shorts, and reports load current,
load-side voltage and power over SPI. Up to {{design.n_ch_bus}} of these channels are intended to share one board and one SPI bus.

The block merges two earlier blocks in this library, [TPS48000HighSideSwitch](../TPS48000HighSideSwitch) and
[INA229HighSideMonitor](../INA229HighSideMonitor). The merge is more than two circuits side by side. Both ICs read the
same Kelvin shunt, and the monitor's alert output reaches back into the switch to cover a fault the switch cannot see by
itself.

### Document History

| Date | Version | Summary |
|---|---|---|
| December 23, 2026 | 1.0 | Initial creation of document |

### Document Scope

The purpose of this document is to clearly explain how the block has been designed, how it operates, and how any known
failure modes or risks affect the board that uses it. It assumes a basic level of electrical knowledge. No hardware has
been built, so every result here comes from worst-case analysis and none from a bench.

Numbers are worst case over tolerance, temperature and supply unless they are called nominal. "Ambient" means the local
board temperature at the part, not room air. A result marked **(E)** is an ESTIMATE: it leans on a typical curve or a
model instead of a guaranteed datasheet limit. "DS" is the datasheet of the part being discussed.

### Contents

{{contents}}

## Overview

### Specifications

| Parameter | Value | Units |
|---|---|---|
| Bus voltage range | {{design.vbus_lo_v:g}} to {{design.vbus_hi_v:g}} | Volts |
| Design current, either direction | {{design.i_design_a:g}} | Amperes |
| Load capacitance at turn-on | 0 to {{design.cload_f*1e6:g}} | µF |
| Inrush current into {{design.cload_f*1e6:g}} µF | {{inrush_slow:.2f}} to {{inrush_fast:.2f}} | Amperes |
| Undervoltage turn-on (rising) | {{uv_on_lo:.2f}} to {{uv_on_hi:.2f}} | Volts |
| Overvoltage turn-off (rising) | {{ov_off_lo:.2f}} to {{ov_off_hi:.2f}} | Volts |
| Short-circuit trip **(E)** | {{trip_lo:.2f}} to {{trip_hi:.2f}} | Amperes |
| Short-circuit shut-off time, longest | {{t_off*1e6:.1f}} | µs |
| Current error, calibrated, at {{design.i_design_a:g}} A | ±{{err_i:.3f}} | % of reading |
| Load voltage error | ±{{err_v:.3f}} | % of reading |
| Power error at {{design.i_design_a:g}} A | ±{{err_p:.3f}} | % of reading |
| Logic supply | {{design.v3v3_nom_v:g}} ±{{design.v3v3_tol*100:g}} % | Volts |
| Local board temperature | {{design.ta_min_c:g}} to {{design.ta_max_c:g}} | °C |

{{caption table specifications | Overall specifications. Accuracy is beginning of life, after one gain calibration at {{design.cal_i_a:g}} A.}}

It's important to note that the switch does not block reverse current. Current can flow either way while the FET is on,
and the FET body diode conducts from `BUS_OUT` to `BUS_IN` while it is off.

### Block Diagram

```mermaid
flowchart LR
  BIN([BUS_IN]) --> SH[Kelvin shunt<br/>R10, {{design.rshunt_ohm*1e3:g}} mΩ] --> Q[N-FET<br/>Q1] --> BOUT([BUS_OUT])
  BOUT --- TVS[TVS<br/>D1]
  SH -. sense .-> SW[TPS48000 switch<br/>controller U1]
  SH -. sense .-> MON[INA229 monitor<br/>U2]
  BIN --> DIV[UVLO / OV<br/>divider] --> SW
  SW -- gate --> Q
  EN([EN]) --> RA[R11] --> INP{{INP node}}
  INP --> SW
  MON -- "ALERT pulls low" --> INP
  BOUT -. voltage .-> MON
  MON <--> SPI([SPI])
  SW --> ST([FAULT_N, PGOOD_N])
```

{{caption figure block-diagram | Block diagram. One shunt feeds both ICs, and either one can turn the FET off.}}

Power enters at `BUS_IN`, passes through the shunt and the FET, and leaves at `BUS_OUT`. The TPS48000 drives the FET gate
and compares the shunt voltage with a fixed short-circuit threshold. The INA229 digitizes that same shunt voltage and the
load-side bus voltage. The enable signal and the INA229 alert meet at the INP node, where whichever pulls low wins.

### Ports

| Port | Direction | Function |
|---|---|---|
| `BUS_IN` | In | High-side bus, {{design.vbus_lo_v:g}} V to {{design.vbus_hi_v:g}} V. The analysis assumes {{design.cbus_f*1e6:g}} µF on the bus at the board input |
| `BUS_OUT` | Out | Switched output to the load |
| `V3V3` | In | {{design.v3v3_nom_v:g}} V supply for the INA229 and the pull-ups |
| `GND` | - | Common ground |
| `EN` | In | Channel enable, active high, {{design.v3v3_nom_v:g}} V logic only |
| `ALERT_N` | Out | The INP node: low when the INA229 has tripped **or** when `EN` is low |
| `FAULT_N` | Out | Open drain, low on short circuit, undervoltage or overvoltage |
| `PGOOD_N` | Out | Open drain, low when the FET gate is fully driven |
| `CS_N`, `SCLK`, `MOSI` | In | SPI inputs |
| `MISO` | Out | SPI output, shared between channels |

{{caption table ports | Ports of the block}}

## Circuit Design

### Schematic

{{figure sheet | Complete schematic. Select any figure to open it full size.}}

The schematic is one KiCad sheet arranged into group boxes that follow the block diagram. Each sub-circuit below is shown
as a crop of that same sheet, so the figures and the design cannot disagree. Nets that leave a box on a label continue
at the label of the same name in another box.

### Power Path and Kelvin Shunt

{{figure power-path | Power path from BUS_IN to BUS_OUT}}

The load current flows through R10, a {{design.rshunt_ohm*1e3:g}} mΩ four-terminal shunt, and Q1, a 100 V N-channel MOSFET. The two outer
terminals of R10 carry the current and the two inner ones only sense. This Kelvin connection keeps the resistance of
solder joints and copper out of the measurement, which matters when the whole resistor is {{design.rshunt_ohm*1e3:g}} mΩ.

The shunt value is a compromise. A larger shunt gives more signal but wastes more power, and the INA229 has its
finest resolution on the ±{{range1_mv:g}} mV range. The highest sense voltage at {{design.i_design_a:g}} A is

$$V_{SENSE} = I_{LOAD} \times R_{SHUNT(max)} = {{v_sense_mv:.1f}}\ \mathrm{mV}$$

where R<sub>SHUNT(max)</sub> includes the 1 % tolerance, self-heating and the shift allowed during soldering. That is
under the {{v_sense_allowed_mv:.1f}} mV ({{design.adc_use_max*100:g}} % of the range) allowed for the design.

At {{design.i_design_a:g}} A and {{design.ta_max_c:g}} °C the shunt dissipates at most {{p_shunt:.3f}} W of its {{p_shunt_rated:g}} W rating **(E)**, and Q1 dissipates {{p_fet:.3f}} W and reaches
{{tj_fet:.1f}} °C against its {{limit.FET-TJ:g}} °C limit **(E)**. The FET figure depends on the board: the thermal resistance used is specified
with 6 cm² of copper, which becomes a layout requirement.

### TPS48000 Controller

{{figure controller | TPS48000 high-side switch controller and its bypass capacitors}}

U1 is a TPS48000-Q1 high-side driver. An N-channel FET used as a high-side switch needs its gate above the bus voltage
to stay on, so U1 contains a charge pump that makes a supply floating on top of `BUS_OUT`. It also contains the
short-circuit comparator and the undervoltage and overvoltage comparators.

Three pins are strapped or named in a way that is easy to misread:

- **CS_SEL** is grounded to select high-side sensing. This also makes U1 monitor the FET gate voltage, which matters in
  [Short-Circuit Trip and Latch](#short-circuit-trip-and-latch).
- **EN/UVLO** is *not* the channel enable in this design. It connects to the voltage divider and keeps U1 awake whenever
  the bus is high enough. The `EN` port drives **INP**, which only commands the gate.
- **SCP_TEST** is a self-test of the short-circuit comparator. It is not used and is grounded.

C5 and C3 bypass VS and SRC. The datasheet requires at least {{c_byp_min*1e9:g}} nF on each and {{design.cbyp_f*1e9:g}} nF is fitted. They belong at the pins.

### Undervoltage and Overvoltage Divider

{{figure uvlo-ov | One resistor ladder sets both the undervoltage and overvoltage thresholds}}

R9, R6 and R1 divide the bus down to two comparator pins. The upper tap must rise above its threshold for the channel to
run and the lower tap must stay below its own. From DS equations 12 and 13:

$$V_{UVLO} = V_{UVLOR} \times \frac{R_9 + R_6 + R_1}{R_6 + R_1} = {{uv_on_nom:.2f}}\ \mathrm{V}$$

$$V_{OV} = V_{OVR} \times \frac{R_9 + R_6 + R_1}{R_1} = {{ov_off_nom:.2f}}\ \mathrm{V}$$

Both are nominal and use the typical {{v_uvlor:g}} V thresholds. {{ref table divider}} shows what the parts can actually do.

| Threshold | Lowest | Nominal | Highest | Needed |
|---|---|---|---|---|
| Undervoltage, bus rising (turns on) | {{uv_on_lo:.2f}} V | {{uv_on_nom:.2f}} V | {{uv_on_hi:.2f}} V | Below {{limit.UVLO-RISE:g}} V, so a {{design.vbus_lo_v:g}} V bus always starts |
| Undervoltage, bus falling (turns off) | {{uv_off_lo:.2f}} V | {{uv_off_nom:.2f}} V | {{uv_off_hi:.2f}} V | - |
| Overvoltage, bus rising (turns off) | {{ov_off_lo:.2f}} V | {{ov_off_nom:.2f}} V | {{ov_off_hi:.2f}} V | Above {{design.vbus_hi_v:g}} V and below {{design.ov_top_v:g}} V |
| Overvoltage, bus falling (releases) | {{ov_release_lo:.2f}} V | {{ov_release_nom:.2f}} V | {{ov_release_hi:.2f}} V | See the note below |

{{caption table divider | Bus voltage at each comparator threshold}}

The window between "never trip at {{design.vbus_hi_v:g}} V" and "never pass {{design.ov_top_v:g}} V" is why the resistors are 0.1 %. The comparator threshold
takes up most of it, leaving little for the divider. Total resistance is the other trade: the divider draws at most
{{most.DIV-I-MAX*1e6:.1f}} µA at {{design.vbus_hi_v:g}} V, yet keeps the current large compared with the leakage of the comparator pins.

> [!NOTE]
> **An overvoltage trip may not release by itself on a 36 V bus.** The release threshold can be as low as {{ov_release_lo:.2f}} V, which
> is below the 36 V nominal bus. After a surge trips the overvoltage comparator, a worst-case channel stays off until the
> bus dips under that level. No requirement covers this today.

### Soft Start and Gate Drive

{{figure soft-start-gate-drive | R4 and C2 slow the gate for soft start}}

Connecting a discharged {{design.cload_f*1e6:g}} µF load to a {{design.vbus_hi_v:g}} V bus through a few milliohms would draw an enormous current. Instead, R4
and C2 make the gate rise slowly. Q1 acts as a source follower, so `BUS_OUT` follows the gate and ramps at the same
rate. A capacitor charged at a constant rate draws a constant current. From DS equation 3:

$$I_{INRUSH} = \frac{0.63 \times V_{BST-SRC} \times C_{LOAD}}{R_4 \times C_2}$$

where V<sub>BST-SRC</sub> is the charge pump voltage. It varies from {{vbst_lo:.2f}} V to {{vbst_hi:.2f}} V, which dominates the spread in
{{ref table soft-start}}.

| | Slowest ramp | Fastest ramp |
|---|---|---|
| Output slew rate | {{slew_slow*1e-3:.2f}} V/ms | {{slew_fast*1e-3:.2f}} V/ms |
| Inrush into {{design.cload_f*1e6:g}} µF | {{inrush_slow:.2f}} A | {{inrush_fast:.2f}} A |
| Ramp time, {{design.vbus_lo_v:g}} V bus | {{ramp_lo_slow*1e3:.2f}} ms | {{ramp_lo_fast*1e3:.2f}} ms |
| Ramp time, {{design.vbus_hi_v:g}} V bus | {{ramp_hi_slow*1e3:.2f}} ms | {{ramp_hi_fast*1e3:.2f}} ms |

{{caption table soft-start | Soft start over all corners}}

The price of soft start is heat. During the ramp Q1 carries the load current plus the inrush with a large voltage across
it, which is the hardest thing the FET does in normal use. The worst case peaks at {{most.TURNON-TJ:.1f}} °C and uses {{most.TURNON-SOA*100:.0f}} % of the FET's
safe operating area **(E)**. This is also what limits the bus: the turn-on is proven up to {{design.ov_top_v:g}} V and no further, which is
why the overvoltage comparator must trip below {{design.ov_top_v:g}} V.

Turn-off must not be slow. The pull-down pin PD connects directly to the gate and bypasses R4. R2 is a {{design.r2_ohm:g}} Ω damping
resistor that isolates C2 from the gate.

### Bootstrap Capacitor

{{figure bootstrap | Bootstrap capacitor, the reservoir for the gate drive}}

C1 stores the charge that turns Q1 on. It has to fill both the FET gate and the soft-start capacitor without sagging
more than {{design.dv_bst_v:g}} V. From DS equation 4:

$$C_{BST} \geq \frac{Q_G}{\Delta V_{BST}} + 10 \times C_2 = {{cbst_need*1e9:.1f}}\ \mathrm{nF}$$

The {{design.cbst_f*1e9:g}} nF part is still {{cbst_lo*1e9:.1f}} nF at its tolerance and temperature extremes. DC bias and aging are not included in that
figure, and nobody has quantified them yet.

A larger capacitor also takes longer to charge. When the bus first comes up, the gate driver is not ready until C1 passes
the driver's own undervoltage threshold (DS equation 1): {{t_drv_nom*1e3:.1f}} ms nominal and as long as {{t_drv_hi*1e3:.1f}} ms with the weakest charge
pump. An `EN` pulse inside that window does not turn the FET on right away. Later turn-ons do not see this delay: while
the bus is up the charge pump cycles on and off to keep C1 charged.

### Short-Circuit Trip and Latch

{{figure short-circuit-latch | R5 sets the trip current, C4 the delay, and R8 selects latch-off}}

U1 trips when the shunt voltage exceeds a threshold set by R5. From DS equation 5:

$$V_{SCP} = 2\ \mathrm{\mu A} \times R_5 + 19\ \mathrm{mV} = {{vscp_nom*1e3:.1f}}\ \mathrm{mV} \qquad I_{SC} = \frac{V_{SCP}}{R_{SHUNT}} = {{i_sc_nom:.2f}}\ \mathrm{A}$$

Over all corners the threshold is {{vscp_lo*1e3:.1f}} mV to {{vscp_hi*1e3:.1f}} mV, and with the shunt's own spread the trip lands between {{trip_lo:.2f}} A and
{{trip_hi:.2f}} A **(E)**. The low end must stay above the {{design.i_design_a:g}} A load. The high end must stay below {{design.trip_max_a:g}} A, the lowest current at which
the board's supply might limit by itself, so that the channel trips before the supply folds back and drops every other
channel.

A current just under the trip point can flow forever, so the parts are checked there too. At {{trip_hi:.2f}} A the shunt runs at
{{p_shunt_soft:.3f}} W of its {{p_shunt_rated:g}} W rating and Q1 reaches {{tj_fet_soft:.1f}} °C **(E)**. Both survive, but this is not a place to operate.

C4 sets how long the overcurrent must last. A current source charges it through DS equation 8, giving {{tsc_lo*1e6:.1f}} µs to {{tsc_hi*1e6:.1f}} µs
with {{tsc_nom*1e6:.1f}} µs nominal. Adding the comparator's own delay, the FET is off within {{t_off*1e6:.1f}} µs. This is deliberately short: an
earlier 6.8 nF value let a short at the end of the load cable overheat the FET.

R8 holds C4 below its upper threshold so the timer can never finish an auto-retry cycle. U1 therefore latches off after
one trip. Driving `EN` low and then high clears the latch. Retrying automatically into a shorted cable would reheat the
FET with every attempt.

> [!IMPORTANT]
> **This comparator is blind during turn-on.** U1 only watches it after the gate-to-source voltage passes {{v_good:g}} V nominal.
> That is useful, since inrush cannot cause a false trip, but switching on into an existing short is not protected by U1.
> The next section covers that case.

### Enable and Alert Cut-Off

{{figure en-alert-cut-off | The INA229 alert output overrides the enable signal}}

The host drives `EN`, but it reaches U1 through R11, a {{design.r_alert_ohm*1e-3:g}} kΩ resistor. The INA229 ALERT pin is an open drain output on
the far side of that resistor. When ALERT pulls low it wins against R11 and turns the FET off, no matter what the host is
doing. No extra logic is needed.

This is the protection during turn-on. Firmware sets the INA229 to convert the shunt voltage continuously every {{t_conv_us:g}} µs
(nominal) and to alert at {{design.i_alert_a:g}} A. The alert compares the raw shunt voltage, so the calibration gain does not help it and the real trip lies
between {{i_alert_lo:.1f}} A and {{i_alert_hi:.1f}} A. That is {{margin.ALERT-START:.2f}} A above the most a healthy {{design.i_design_a:g}} A load plus inrush can draw. Switched on into a dead
short at {{design.vbus_hi_v:g}} V, Q1 peaks at {{most.SHORT-ON-TJ:.1f}} °C against its {{limit.FET-TJ:g}} °C limit **(E)**.

> [!WARNING]
> **This protection exists only if firmware has configured the INA229 first.** With the registers at their reset values
> the alert acts only near {{sovl_reset_a:.1f}} A and after much longer conversions. The analysis gives that no credit. See [Firmware Requirements](#firmware-requirements).

R11 also limits what `EN` can do. The ALERT pin may not exceed the INA229 supply by more than {{vio_over:g}} V, so `EN` must be {{design.v3v3_nom_v:g}} V
logic from the same rail. Never drive it from 5 V.

### How the Two Protections Coexist

Neither IC protects the channel alone. {{ref table phases}} follows a fault through each phase of operation.

| Condition | What acts | Result |
|---|---|---|
| Turn-on into a short | INA229 ALERT pulls INP low. U1 is blind | Q1 peaks at {{most.SHORT-ON-TJ:.1f}} °C **(E)** |
| Short at the end of the load cable, FET on | U1 trips and latches within {{t_off*1e6:.1f}} µs | Q1 peaks at {{tj_far:.1f}} °C **(E)** |
| Overload between {{design.i_design_a:g}} A and the U1 trip | Nothing in hardware. Firmware sees it over SPI | Q1 {{tj_fet_soft:.1f}} °C at most **(E)** |
| Bus outside the undervoltage and overvoltage window | U1 comparators | FET off, `FAULT_N` low |
| Dead short directly at the board output, FET on | Outside the scope of the block | FET damage is expected |

{{caption table phases | Which protection acts in each condition}}

The two circuits take turns. While the gate is ramping, U1 ignores the shunt and the INA229 is the only guard. Its
averaging conversion is slow, but a FET with a partly raised gate also limits the current. Once the gate is fully up, a
short can reach hundreds of amperes in microseconds, far too fast for the INA229, and by then U1 is watching and trips.

After a trip there is a trap. The INA229 alert is latched, and *reading its status register releases it*. If `EN` is
still high at that moment, INP rises again. U1 sees a fresh rising edge, clears its own latch and switches Q1 straight
back into the short. Firmware must therefore always drive `EN` low before it reads why the channel tripped.

### Turn-Off and the Output TVS

A cable is an inductor. When Q1 interrupts the current, the load cable tries to keep it flowing and drags `BUS_OUT` below
ground. D1, shown in {{ref figure power-path}}, conducts forward and gives that current a path until it decays. D1 is a unidirectional
{{tvs_standoff:g}} V part, so orientation matters: cathode to `BUS_OUT`.

The same part must never conduct in normal use. Its {{tvs_standoff:g}} V stand-off is above the {{design.vbus_hi_v:g}} V bus, and its lowest breakdown
voltage of {{vbr_cold:.1f}} V at {{design.ta_min_c:g}} °C is above the highest overvoltage trip of {{ov_off_hi:.2f}} V.

The worst case is a short at the far end of a 15 ft load cable. The bus capacitance discharges through the cable and the
current reaches {{i_far:.1f}} A before U1 shuts off **(E)**. D1 then absorbs up to {{e_tvs*1e3:.1f}} mJ **(E)**. On an energy basis it uses
only a small part of its rating, but the peak current is above its {{tvs_surge:g}} A surge rating. This is one of the
[open risks](#known-risks-and-limitations).

On the supply side the same event pushes current from the 5 ft supply cable into the {{design.cbus_f*1e6:g}} µF bus capacitance, which raises
`BUS_IN` to no more than {{most.BUS-IN-PEAK:.1f}} V. That depends on the board providing the {{design.cbus_f*1e6:g}} µF.

### Status Outputs

{{figure status-control | Open drain status outputs and their pull-ups}}

`FAULT_N` goes low on a short circuit, undervoltage or overvoltage. `PGOOD_N` goes low once the gate is fully driven,
which tells firmware that the soft start has finished and U1 has taken over short-circuit protection. R3 and R7 pull them
up to {{design.v3v3_nom_v:g}} V and can be left off if the host provides pull-ups.

Note that `FAULT_N` does not report an INA229 cut-off, since U1 only sees INP go low. Firmware tells the two apart by
`ALERT_N`: if it is low while `EN` is high, the INA229 tripped.

### INA229 Monitor

{{figure ina229-monitor | INA229 power monitor}}

U2 is an INA229, a 20-bit current, voltage and power monitor. It measures current across R10 and voltage at `BUS_OUT`,
the load side of the FET, so the reported power excludes the losses in the switch.

**Current.** A {{design.rshunt_ohm*1e3:g}} mΩ shunt can shift by up to {{solder_pct:g}} % plus {{solder_mohm:g}} mΩ when it is soldered, and {{solder_mohm:g}} mΩ is already {{solder_offset_share:g}} % of this
part. No choice of tolerance fixes that. One gain calibration at {{design.cal_i_a:g}} A and {{design.cal_ta_c:g}} °C on the finished board removes it along
with the shunt tolerance, leaving mostly temperature drift. The calibrated error is ±{{err_i:.3f}} % against a {{limit.CUR-ERR-BOL*100:g}} % requirement.
It is not optional: the block does not meet its accuracy without it.

**Voltage.** R13 protects the VBUS pin when D1 clamps `BUS_OUT` below ground. It limits the pin to {{most.VBUS-NEG-I*1e3:.2f}} mA of the {{limit.VBUS-NEG-I*1e3:g}} mA
allowed **(E)**. It also forms a small divider with the pin's {{zvbus*1e-6:g}} MΩ input resistance, which firmware corrects with a fixed
factor:

$$V_{LOAD} = V_{READ} \times \left(1 + \frac{R_{13}}{Z_{VBUS}}\right) = V_{READ} \times {{k_vb:.5f}}$$

The remaining error is ±{{err_v:.3f}} % without any calibration.

**Power** is the product of the two, with an error of ±{{err_p:.3f}} %.

### SPI Bus

{{figure spi | SPI connections}}

Up to {{design.n_ch_bus}} channels share `SCLK`, `MOSI` and `MISO`, each with its own `CS_N`, at a {{design.spi_hz*1e-6:g}} MHz clock. R12 is a {{design.r_miso_ohm:g}} Ω series
termination at the MISO driver. The terminations for the other three lines belong at the host. Bus timing and the
combined leakage of {{design.n_ch_bus}} MISO outputs have not been checked yet.

## Firmware Requirements

This block depends on its firmware for protection as well as for data. The order of operations matters.

```mermaid
sequenceDiagram
  participant FW as Firmware
  participant MON as INA229
  participant SW as TPS48000
  FW->>MON: Write range, conversion, alert limit and latch
  FW->>MON: Read every register back
  Note over FW: Any difference: do not raise EN
  FW->>SW: EN high
  Note over MON: Guards the ramp, {{design.i_alert_a:g}} A alert
  SW-->>FW: PGOOD_N low, U1 now guards
  FW->>MON: Raise the alert limit, then select the {{range1_mv:g}} mV range
  Note over FW,SW: After any trip
  FW->>SW: EN low first
  FW->>MON: Then read DIAG_ALRT
```

{{caption figure sequence | Turn-on and fault handling sequence}}

1. Before **every** turn-on, write the values in {{ref table registers}} and read them back. Do not raise `EN` if any of them differs. The
   INA229 loses them whenever its supply is cycled.
2. Raise `EN` on one channel at a time.
3. Wait for `PGOOD_N` to go low. Then raise the alert limit and switch to the ±{{range1_mv:g}} mV range for accurate readings.
4. After any `ALERT_N` or `FAULT_N`, drive `EN` low **before** reading DIAG_ALRT.
5. Apply the stored calibration gain to current and the factor {{k_vb:.5f}} to voltage.

| Register | Setting for turn-on | Value |
|---|---|---|
| CONFIG | ADCRANGE = 0 | ±{{range0_mv:g}} mV range |
| ADC_CONFIG | MODE = Ah, VSHCT = 0h | Continuous shunt only, {{t_conv_us:g}} µs |
| SOVL | {{sovl}} ({{sovl_hex}}) | {{design.i_alert_a:g}} A × {{design.rshunt_ohm*1e3:g}} mΩ = {{sovl_mv:g}} mV, at 5 µV per bit |
| DIAG_ALRT | ALATCH = 1 | Alert stays low until read |

{{caption table registers | INA229 settings required before EN goes high}}

> [!WARNING]
> **Changing the range also changes the alert limit.** SOVL counts 5 µV per bit on the wide range but 1.25 µV on the
> narrow one. If SOVL still holds {{sovl}} when ADCRANGE is set to 1, the limit silently becomes {{sovl_range1_a:g}} A and the next conversion
> above it shuts the channel off. Raise SOVL first. {{design.i_alert_a:g}} A cannot be represented on the narrow range, which ends at {{range1_a:.2f}} A.

## Analysis Results

The block has {{n_req}} requirements in [requirements.toml](requirements.toml), each evaluated over every combination of its
input limits by [analysis.py](analysis.py). {{n_met}} are met. {{ref table least-margin}} lists the ones with the least room, and the
[appendix](#all-requirement-margins) lists all of them.

| Requirement | Limit | Worst case | What it means |
|---|---|---|---|
| GATE-OVERLAP | {{vbst_lo:.2f}} V | {{v_good_hi:.2f}} V | **Not met.** See the first item under Known Risks |
| TURNON-VMAX | {{limit.TURNON-VMAX:g}} V | {{least.TURNON-VMAX:g}} V | Turn-on is proven to exactly the required bus voltage, in 0.5 V steps |
| CUR-ERR-BOL | {{limit.CUR-ERR-BOL*100:g}} % | {{err_i:.3f}} % | Calibrated current error |
| VBUS-ERR-BOL | {{limit.VBUS-ERR-BOL*100:g}} % | {{err_v:.3f}} % | Load voltage error |
| VBUS-NEG-I | {{limit.VBUS-NEG-I*1e3:g}} mA | {{most.VBUS-NEG-I*1e3:.2f}} mA | INA229 pin current during a cable short **(E)** |
| SHORT-ON-TJ | {{limit.SHORT-ON-TJ:g}} °C | {{most.SHORT-ON-TJ:.1f}} °C | FET, turn-on into a short **(E)** |
| FAULT-FAR-TJ | {{limit.FAULT-FAR-TJ:g}} °C | {{most.FAULT-FAR-TJ:.1f}} °C | FET, short at the end of the load cable **(E)** |
| SC-TRIP-MIN | {{design.i_design_a:g}} A | {{trip_lo:.2f}} A | Lowest short-circuit trip **(E)** |
| OV-RISE | {{design.vbus_hi_v:g}} V | {{ov_off_lo:.2f}} V | Lowest overvoltage trip |

{{caption table least-margin | Requirements with the least margin}}

### Test Results

There are none yet, as no board has been built. The first board should measure what the analysis had to assume:

- the delay from the short to ALERT going low, which has no guaranteed datasheet maximum;
- the inductance and resistance of the real supply and load cables;
- the peak current and D1 voltage during a short at the end of the load cable;
- the INP node, gate and `BUS_OUT` during a turn-on into a short.

## Known Risks and Limitations

1. **Gate drive overlap (accepted).** The level at which U1 calls the gate good can be as high as {{v_good_hi:.2f}} V, while its charge
   pump may let the supply fall to {{vbst_lo:.2f}} V before recharging. In such a part the gate might not always read as good, which
   puts `PGOOD_N` and the start of short-circuit monitoring in doubt. The two limits are opposite extremes of one IC. The engineer accepted this risk.
2. **TVS surge current.** The estimated {{i_far:.1f}} A cable-short peak is above D1's {{tvs_surge:g}} A surge rating and beyond the end of its
   published forward voltage curve. The energy is well inside the rating, but the checks extrapolate past the datasheet.
3. **Cable values are estimates.** The {{design.l_load_lo_uh:g}} µH and {{design.r_load_lead_ohm*1e3:g}} mΩ load cable figures are the low end of an estimate for 15 ft of wire. The
   short-circuit results depend on them directly, and a shorter or heavier cable makes the fault worse.
4. **A dead short at the board output is not survivable.** The bus capacitance overheats the FET before U1 can act. The
   engineer placed this case outside the scope of the block.
5. **The alert delay has no guaranteed maximum.** The turn-on short result assumes ALERT falls
   {{design.t_alert_extra_s*1e6:g}} µs after a conversion ends, or 1.5 conversions after the current crosses the limit, whichever is later. The
   second figure is the INA229 datasheet's planning advice (DS section 8.2), not a limit.
6. **Shunt pulse rating.** The shunt datasheet has no cited pulse rating for the cable-short current.
7. **Overvoltage release** can fall below a 36 V bus, as noted under
   [Undervoltage and Overvoltage Divider](#undervoltage-and-overvoltage-divider).
8. **Not analyzed:** SPI timing and MISO leakage with {{design.n_ch_bus}} channels, board leakage at the high-impedance divider, and accuracy
   at end of life. Shunt aging would exceed the current requirement without recalibration.
9. **Left to the board:** reverse polarity, bus surges from other sources, ESD and EMI, copper area and Kelvin routing.

## Appendix

### Bill of Materials

{{bom}}

{{caption table bom | Bill of materials, {{n_parts}} parts on {{n_lines}} line items. "Role" is the name used in topology.toml and the analysis.}}

### All Requirement Margins

Margin is the distance to the limit in the worst case, so zero or more passes. The full statement of each requirement is in
[requirements.toml](requirements.toml).

{{margins}}

{{caption table margins | Worst-case margin of every requirement}}

### References

- Texas Instruments, [TPS4800-Q1 datasheet](https://www.ti.com/lit/ds/symlink/tps4800-q1.pdf), SLUSEZ1B
- Texas Instruments, [INA229 datasheet](https://www.ti.com/lit/ds/symlink/ina229.pdf), SLYS023A
- [topology.toml](topology.toml): every design value with the reason it was chosen
- [requirements.toml](requirements.toml) and [analysis.py](analysis.py): limits and equations
- [AMSAT Fox-1 Maximum Power Point Tracker](https://github.com/FaradayRF/Fox-1-MPPT/blob/master/Documents/Fox-1_MaximumPowerPointTracker.pdf): the model for the style of this document

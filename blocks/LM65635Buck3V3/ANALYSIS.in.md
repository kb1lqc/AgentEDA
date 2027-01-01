# LM65635Buck3V3: Analysis

The math behind the numbers in the [README](README.md). [analysis.py](analysis.py) computes every value on this page.

- Values are worst case. **(E)** marks an estimate: it uses a typical curve, an assumed value or a simplified model.
- Datasheet pages for the part data are in each part's `component.toml`. The reason for each design value is in [topology.toml](topology.toml).
- A **hand check** is a closed-form answer for a result the analysis gets another way. The page cannot be generated if the two drift apart.
- The method and this format are the same for every block: [BLOCK_ANALYSIS.md](../../docs/BLOCK_ANALYSIS.md).

## Claims

| README claim | Value | Math |
|---|---|---|
| Output voltage, constant load | ±{{steady_pct:.1f}} % | [Output Voltage](#output-voltage) |
| Output voltage, {{design.istep_core_a:g}} A and {{design.istep_max_a:g}} A steps | ±{{core_pct:.1f}} %, ±{{max_pct:.1f}} % | [Output Voltage](#output-voltage) |
| Output capacitance left, and TI's design value | {{c_lo_uf:.0f}} µF, {{limit.COUT-EFF*1e6:g}} µF | [Output Capacitance](#output-capacitance) |
| Lowest loop crossover that meets ±{{v_dev_max_pct:g}} %, and the assumed one | {{fc_min_khz:.0f}} kHz, {{fc_khz:.0f}} kHz | [Output Voltage](#output-voltage) |
| Time below the `PGOOD` threshold | {{t_dip_us:.1f}} µs | [Power Good During a Load Step](#power-good-during-a-load-step) |
| Start and stop voltage | {{rise_lo:.2f}} to {{rise_hi:.2f}} V, {{fall_lo:.2f}} to {{fall_hi:.2f}} V | [Supply Voltage Lockout](#supply-voltage-lockout) |
| `EN` voltage | {{en_hi:.1f}} V, {{en_pk:.1f}} V | [Supply Voltage Lockout](#supply-voltage-lockout) |
| Input ripple | {{ci_worst*2:.2f}} V | [Input Capacitors](#input-capacitors) |
| Input capacitance left at {{design.vin_hi_v:g}} V, each | {{ci_min_uf:.1f}} µF | [Input Capacitors](#input-capacitors) |
| Inductor current triangle | {{di_hi:.2f}} A | [Inductor Current](#inductor-current) |
| Peak inductor current | {{i_pk:.2f}} A | [Inductor Current](#inductor-current) |
| Input current | {{i_in:.2f}} A | [Heat](#heat) |
| Heat, and junction temperature | {{p_loss:.2f}} W, {{tj_hi:.0f}} °C | [Heat](#heat) |
| Highest junction-to-board resistance that passes | {{theta_jb_max:.0f}} °C/W | [Heat](#heat) |
| Board to air at 40, 50 and 60 °C air, rounded down | {{theta_at_40:.0f}}, {{theta_at_50:.0f}}, {{theta_at_60:.0f}} °C/W | [Heat](#heat) |

Part numbers such as C5 are in the README's [regulator figure](README.md#regulator).

## Output Capacitance

**Requirements:** `COUT-EFF`

A ceramic capacitor loses capacitance with DC voltage. Murata's typical curve at low ripple, 0.01 Vrms, gives {{c_raw_uf:.2f}} µF for one capacitor at the highest output voltage. That typical part reads {{c_start_uf:.1f}} µF without DC voltage at the 0.5 Vrms Murata measures at, so a part of exactly {{design.cout_f*1e6:g}} µF keeps {{design.cout_f*1e6:g}} / {{c_start_uf:.1f}} of it, {{c_one_uf:.2f}} µF
**(E)**. Tolerance and temperature come on top:

```math
C_{min} = n\,C(V_{OUT})\,(1 - tol)(1 - |tc|) = {{design.n_cout:g}} \cdot {{c_one_uf:.2f}} \cdot {{k_lo:.3f}} = {{c_typ_uf:.1f}} \cdot {{k_lo:.3f}} = \mathbf{ {{c_lo_uf:.1f}}\ µF}
```

TI's design value for this output is {{limit.COUT-EFF*1e6:g}} µF, counted after the same losses.

## Output Voltage

**Requirements:** `VOUT-STEADY`, `VOUT-STEP-CORE`, `VOUT-STEP-MAX`

How far `V3V3` moves from 3.3 V: the regulator's own accuracy, half the ripple, and the larger effect of a load step **(E)**. The numbers are for
the {{design.istep_max_a:g}} A step. Ripple current and voltage:

```math
\Delta I = \frac{V_{OUT}(1 - V_{OUT}/V_{IN})}{L f} = \frac{ {{s_vout:.3f}}\,(1 - {{s_vout:.3f}}/{{s_vin:g}})}{ {{s_l_uh:.2f}}\,µH \cdot {{s_f_khz:.1f}}\,kHz} = {{s_di:.3f}}\ A
\qquad \Delta V = \frac{\Delta I}{8 f C} = {{s_rip_mv:.2f}}\ mV
```

The frequency corners include the spread spectrum, ±{{spread_pct:.2f}} % on top of the tolerance **(E)**.

After a step in either direction, the capacitors carry the difference until the loop reacts. The loop is assumed to cross over at
{{design.fc_frac:g}} of the switching frequency:

```math
V_{step} = \frac{I_{step}}{2\pi f_c C} = \frac{ {{design.istep_max_a:g}} }{2\pi \cdot {{design.fc_frac:g}} \cdot {{s_f_khz:.1f}}\,kHz \cdot {{c_lo_uf:.1f}}\,µF} = {{s_dip_mv:.1f}}\ mV
```

When the load drops, the inductor's extra current flows into the output capacitors whatever the loop does. The analysis uses this overshoot when it is
the larger one. Here it is not, even at its own worst corner, highest inductance and lowest output voltage:

```math
V_{up} = \frac{L\,(I_{step} + \Delta I/2)^2}{2\,V_{OUT}\,C} = \frac{ {{rel_l_uh:.2f}}\,µH \cdot ({{design.istep_max_a:g}} + {{rel_di:.3f}}/2)^2}{2 \cdot {{rel_vout:.3f}} \cdot {{c_lo_uf:.1f}}\,µF} = {{rel_mv:.1f}}\ mV
```

```math
V_{dev} = (V_{OUT} - 3.3) + \Delta V/2 + V_{step} = ({{s_vout:.3f}} - 3.3) + {{s_rip_mv:.2f}}/2\,mV + {{s_dip_mv:.1f}}\,mV = \mathbf{ {{s_dev_mv:.1f}}\ mV} = {{max_pct:.2f}}\ \%
```

Lowest output capacitance and frequency are worst. Solved for the crossover, the ±{{v_dev_max_pct:g}} % limit needs:

```math
f_c \ge \frac{I_{step}}{2\pi C\,(V_{lim} - (V_{OUT} - 3.3) - \Delta V/2)} = \mathbf{ {{fc_min_khz:.1f}}\ kHz} \qquad assumed: {{fc_khz:.1f}}\ kHz
```

Ripple from the capacitors' series resistance is not included.

## Power Good During a Load Step

**Requirements:** `PG-STEP`

`PGOOD` may pull low, and reset a processor, only if the output stays below its threshold longer than the filter ignores. The highest
falling threshold is {{v_pg:.3f}} V. The room before a dip reaches it is:

```math
V_{room} = V_{OUT} - \Delta V/2 - V_{PG} = {{g_vout:.4f}} - {{g_rip_mv:.2f}}\,mV - {{v_pg:.3f}} = {{room_mv:.1f}}\ mV
```

The dip is modeled **(E)** as a pulse that peaks at V<sub>step</sub> after one loop time constant, τ = 1/(2πf<sub>c</sub>) = {{tau_us:.2f}} µs:

```math
v(t) = V_{step}\,\frac{t}{\tau}\,e^{1 - t/\tau}
```

The analysis solves for the two crossings of V<sub>room</sub> at every corner and finds **{{t_dip_us:.2f}} µs** at worst, limit {{limit.PG-STEP*1e6:g}} µs. Lowest
frequency, output voltage and capacitance are worst. Hand check, treating the logarithm of the pulse as a parabola around its peak:

```math
t = 2\tau\sqrt{2\ln(V_{step}/V_{room})} = {{h_dip_us:.2f}}\ µs
```

## Supply Voltage Lockout

**Requirements:** `UVLO-RISE`, `UVLO-FALL`

The supply voltage at which the `EN` pin crosses its threshold, through R1 and R2. The leakage of the pin adds a drop across R1:

```math
V_{IN} = V_{EN}\left(1 + \frac{R_1}{R_2}\right) + I_{EN} R_1
```
```math
V_{start} = {{ven_r_hi:g}}\left(1 + \frac{ {{design.r_ent_ohm*1e-3:g}} \cdot {{r_k_hi:.5f}} }{ {{design.r_enb_ohm*1e-3:g}} \cdot {{r_k_lo:.5f}} }\right) + {{i_en_na:g}}\,nA \cdot {{design.r_ent_ohm*1e-3:g}}\,k\Omega \cdot {{r_k_hi:.5f}} = \mathbf{ {{rise_hi:.2f}}\ V}
```

The resistors include temperature, soldering and the endurance test limit. The same equation with the falling threshold gives the stop voltage. In use,
the divider puts {{en_hi:.2f}} V on `EN` at {{design.vin_hi_v:g}} V in, and {{en_pk:.2f}} V at {{design.vin_pk_v:g}} V, with nominal resistors.

## Input Capacitors

**Requirements:** `CIN-EFF`, `CIN-RIPPLE`, `CIN-RMS`, `VIN-PK`

The regulator asks for {{limit.CIN-EFF*1e6:g}} µF on each side after the loss to DC voltage. TDK's typical curve leaves {{ci_hi_uf:.2f}} µF of 10 µF at {{design.vin_hi_v:g}} V, with tolerance and
temperature on top **(E)**. The 0.1 µF capacitor beside it adds {{chf_hi_nf:.0f}} nF, from Murata's typical curve with tolerance and temperature on top **(E)**:

```math
C_{side} = C({{design.vin_hi_v:g}}\,V)\,(1 - tol)(1 - |tc|) + C_{HF} = {{ci_hi_uf:.2f}} \cdot {{ci_k:.3f}} + {{chf_hi_nf*1e-3:.3f}} = \mathbf{ {{ci_side_uf:.2f}}\ µF}
```

Aging is not included, because TDK prints no rate.

The input ripple must not carry the lowest supply voltage down to the turn-off point, so half of it must fit in the 0.2 V that
the [lockout](#supply-voltage-lockout) keeps clear. At the lowest input voltage the capacitance is:

```math
C_{IN} = n\,C(V_{IN})\,(1 - tol)(1 - |tc|) + n_{HF}\,C_{HF} = {{design.n_cin:g}} \cdot {{ci_one_uf:.3f}} \cdot {{ci_k:.3f}} + {{design.n_cinhf:g}} \cdot {{chf_lo_nf*1e-3:.3f}} = {{ci_lo_uf:.2f}}\ µF
```
```math
\frac{\Delta V_{IN}}{2} = \frac{I_{OUT} D (1 - D)}{2 f C_{IN}} = \frac{ {{design.iout_max_a:g}} \cdot {{ci_d:.4f}}\,(1 - {{ci_d:.4f}})}{2 \cdot {{ci_f_khz:.1f}}\,kHz \cdot {{ci_lo_uf:.2f}}\,µF} = \mathbf{ {{ci_half:.3f}}\ V}
```

D is the output voltage over the input voltage. The analysis sweeps the input voltage, because D and the capacitance both fall as it rises. The lowest input voltage is worst. The capacitors are taken to supply all the ripple current, and their
series resistance and inductance are neglected.

The regulator's datasheet puts the ripple current at half the load current. As if one side carried all of it, shared between its 10 µF
and 0.1 µF capacitors in proportion to capacitance, the largest 10 µF beside the smallest 0.1 µF:

```math
I_{RMS} = \frac{I_{OUT}}{2} \cdot \frac{C_{IN,max}}{C_{IN,max} + C_{HF,min}} = {{ci_rms:g}} \cdot {{ci_share:.4f}} = {{ci_rms_one:.3f}}\ A \qquad T_{rise} = \mathbf{ {{ci_rise:.1f}}\ °C},\ limit\ {{limit.CIN-RMS:g}}\ °C
```

The rise is read from TDK's typical curve at 1 MHz **(E)**, which is above its curves for 100 and 500 kHz. The limit comes from TDK's 2017 commercial-grade specification
of the same series. The one for the automotive part is not on hand.

## Inductor Current

**Requirements:** `IL-PEAK`, `L-SAT`, `L-TEMP`

The peak must stay below the lowest current limit, or full load is not available:

```math
I_{pk} = I_{OUT} + \Delta I/2 = {{design.iout_max_a:g}} + {{di_hi:.3f}}/2 = \mathbf{ {{h_peak:.3f}}\ A}
```

Highest input voltage, and lowest inductance and frequency, are worst. In an overload the current reaches the limit's maximum, {{ilim_hi:g}} A, still below the
typical saturation current of {{limit.L-SAT:g}} A **(E)**. L1 reaches {{most.L-TEMP:.1f}} °C, from the datasheet's temperature rise scaled with the current
squared **(E)**. Its core loss is not included.

## Heat

**Requirements:** `TJ-MAX`

All converter loss is counted as heat in U1, from an assumed lowest efficiency of {{design.eff_min*100:g}} % **(E)**:

```math
P = V_{OUT} I_{OUT}\left(\frac{1}{\eta} - 1\right) = {{vout_hi:.3f}} \cdot {{design.iout_max_a:g}}\left(\frac{1}{ {{design.eff_min:g}} } - 1\right) = {{p_loss:.3f}}\ W
```
```math
T_J = T_{board} + \theta_{JB} P = {{design.ta_max_c:g}} + {{theta_jb:g}} \cdot {{p_loss:.3f}} = \mathbf{ {{tj_hi:.1f}}\ °C}
```

The datasheet warns that its thermal resistances come from a test board. The limit holds for a junction-to-board resistance up to
({{limit.TJ-MAX:g}} - {{design.ta_max_c:g}})/{{p_loss:.3f}} = {{theta_jb_max:.1f}} °C/W.

The input current at {{design.vin_lo_v:g}} V is the output power divided by the efficiency and the input voltage, {{i_in:.2f}} A. The board must shed the heat:

```math
\theta = \frac{T_{board} - T_{air}}{P} = \frac{ {{design.ta_max_c:g}} - 50}{ {{p_loss:.3f}} } = \mathbf{ {{theta_50:.1f}}\ °C/W}\ at\ 50\ °C\ air
```

## All Requirements

Method: *corners of N* tries every combination of the lowest and highest values of N inputs. *Direct* works from worst values, or searches its
own model, inside the function. Statements are in [requirements.toml](requirements.toml).

{{requirements}}

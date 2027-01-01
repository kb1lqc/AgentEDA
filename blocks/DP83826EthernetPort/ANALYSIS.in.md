# DP83826EthernetPort: Analysis

The math behind the numbers in the [README](README.md). [analysis.py](analysis.py) computes every value on this page.

- Values are worst case. **(E)** marks an estimate: it uses a typical curve, an assumed value or a simplified model.
- Datasheet pages for the part data are in each part's `component.toml`. The reason for each design value is in [topology.toml](topology.toml).
- A **hand check** is a closed-form answer for a result the analysis gets another way. The page cannot be generated if the two drift apart.
- The method and this format are the same for every block: [BLOCK_ANALYSIS.md](../../docs/BLOCK_ANALYSIS.md).

## Claims

| README claim | Value | Math |
|---|---|---|
| Supply current | {{i_total_ma:.1f}} mA | [Supply Current and Heat](#supply-current-and-heat) |
| PHY junction temperature | {{tj_hi:.0f}} °C | [Supply Current and Heat](#supply-current-and-heat) |
| Hold time left at the MCU | {{margin.RMII-RX-HOLD*1e9:.1f}} ns | [RMII Timing](#rmii-timing) |
| Setup and hold time left, MCU to PHY | {{margin.RMII-TX-SETUP*1e9:.1f}} and {{margin.RMII-TX-HOLD*1e9:.1f}} ns | [RMII Timing](#rmii-timing) |
| Setup time left, PHY to MCU | {{margin.RMII-RX-SETUP*1e9:.1f}} ns | [RMII Timing](#rmii-timing) |
| Hold time left on register reads | {{margin.MDIO-READ-HOLD*1e9:g}} ns | [Register Bus](#register-bus) |
| Clock load | {{most.CLK-LOAD*1e12:.0f}} pF | [Clock](#clock) |
| Mode pin read high, read low | {{h_strap:.2f}} V, {{most.STRAP-LOW:.2f}} V | [Mode Levels at Reset](#mode-levels-at-reset) |
| Bias resistor error | {{rbias_pct:.2f}} % | [Bias Resistor](#bias-resistor) |
| Clock frequency error | {{ppm:.0f}} ppm | [Clock](#clock) |
| LED current | {{i_led_ma:.1f}} mA | [LEDs](#leds) |
| Chassis voltage after a discharge | {{v_ch:.0f}} V | [Chassis Discharge](#chassis-discharge) |
| A 1 % bias resistor would drift past 1 % | {{erj_pct:.1f}} % | [Bias Resistor](#bias-resistor) |

## RMII Timing

**Requirements:** `RMII-TX-SETUP`, `RMII-TX-HOLD`, `RMII-RX-SETUP`, `RMII-RX-HOLD`

Both chips clock data on the same oscillator edge, so data sent on one edge is read on the next. Wiring may shift clock against data by
{{design.t_skew_s*1e9:g}} ns either way (assumed). With the shortest clock period {{t_clk_ns:.4f}} ns:

```math
setup = T - t_{out,max} - t_{skew} - t_{su}, \qquad hold = t_{out,min} - t_{skew} - t_h
```
```math
to\ the\ PHY: \quad {{t_clk_ns:.4f}} - {{tx_max:g}} - {{design.t_skew_s*1e9:g}} - {{limit.RMII-TX-SETUP*1e9:g}} = \mathbf{ {{margin.RMII-TX-SETUP*1e9:.2f}}\ ns}, \qquad {{tx_min:g}} - {{design.t_skew_s*1e9:g}} - {{limit.RMII-TX-HOLD*1e9:g}} = \mathbf{ {{margin.RMII-TX-HOLD*1e9:.2f}}\ ns}
```
```math
to\ the\ MCU: \quad {{t_clk_ns:.4f}} - {{rx_max:g}} - {{design.t_skew_s*1e9:g}} - {{limit.RMII-RX-SETUP*1e9:g}} = \mathbf{ {{margin.RMII-RX-SETUP*1e9:.2f}}\ ns}, \qquad {{rx_min:g}} - {{design.t_skew_s*1e9:g}} - {{limit.RMII-RX-HOLD*1e9:g}} = \mathbf{ {{margin.RMII-RX-HOLD*1e9:.2f}}\ ns}
```

Hold time at the MCU is the tightest. The MCU's output times hold only with 20 pF on the pin, output speed setting 10,
the I/O compensation cell on and core voltage setting VOS1 (STM32H723 datasheet page 211). The register bus has the same conditions.

## Register Bus

**Requirements:** `MDIO-WRITE-SETUP`, `MDIO-WRITE-HOLD`, `MDIO-READ-SETUP`, `MDIO-READ-HOLD`

The MCU changes `RMII_MDIO` on the falling edge of `RMII_MDC` and the PHY reads it on the rising edge. The MCU datasheet prints no duty cycle, so
the shorter half is assumed to be {{design.mdc_duty_min*100:g}} % of the {{design.t_mdc_s*1e9:g}} ns period:

```math
setup = {{mdc_half:g}} - {{mdio_max:g}} - {{limit.MDIO-WRITE-SETUP*1e9:g}} = \mathbf{ {{margin.MDIO-WRITE-SETUP*1e9:.1f}}\ ns}, \qquad hold = {{mdc_half:g}} + {{mdio_min:g}} - {{limit.MDIO-WRITE-HOLD*1e9:g}} = \mathbf{ {{margin.MDIO-WRITE-HOLD*1e9:.1f}}\ ns}
```

On a read the PHY changes the line {{rd_min:g}} to {{rd_max:g}} ns after the rising edge, and the MCU needs {{limit.MDIO-READ-HOLD*1e9:g}} ns of hold. That leaves
{{margin.MDIO-READ-HOLD*1e9:g}} ns: it passes with nothing to spare, and wiring delay adds to it.

## Clock

**Requirements:** `CLK-PPM`, `CLK-DUTY`, `CLK-EDGE`, `CLK-JITTER`, `CLK-LOAD`

The oscillator must meet the PHY's input clock limits. Frequency error is stability plus first-year ageing; later ageing is not printed:

```math
{{stab:g}} + {{aging:g}} = \mathbf{ {{ppm:.0f}}\ ppm}, \qquad limit\ {{limit.CLK-PPM*1e6:g}}\ ppm
```

The load is both chips' pins, typical values **(E)**, and all the clock wiring:

```math
{{cin_phy:g}} + {{cin_mcu:g}} + {{design.c_clk_trace_f*1e12:g}} = \mathbf{ {{most.CLK-LOAD*1e12:.0f}}\ pF}, \qquad limit\ {{limit.CLK-LOAD*1e12:g}}\ pF
```

Duty cycle, edge time and jitter are compared row against row.

## Mode Levels at Reset

**Requirements:** `STRAP-HIGH`, `STRAP-LOW`

The PHY reads its mode pins at reset. A pin with a pull-up must sit above {{limit.STRAP-HIGH:g}} V against the PHY's own pull-down and pin leakage:

```math
V_{high} = \frac{V/R - I_{leak}}{1/R + 1/R_{pd}} = \frac{ {{v_lo:.3f}}/{{r_hi:.0f}} - {{i_phy_ua:g}}\,µA}{1/{{r_hi:.0f}} + 1/{{rpd_lo:g}} } = \mathbf{ {{h_strap:.3f}}\ V}
```

A pin without one must stay below {{limit.STRAP-LOW:g}} V with the leakage of both chips through the highest pull-down:

```math
V_{low} = ({{i_phy_ua:g}} + {{i_mcu_ua:g}})\,µA \cdot {{rpd_hi:g}}\ \Omega = \mathbf{ {{most.STRAP-LOW:.3f}}\ V}
```

This holds only with the MCU's pull-ups off.

## Supply Current and Heat

**Requirements:** `I-BLOCK`, `TJ-MAX`

Current from `V3V3` at its highest voltage, with traffic, both LEDs on and shorted, and every pulled-up pin (`RMII_MDIO` and the three mode pins) held low:

```math
I = I_{PHY} + I_{osc} + 2 I_{LED} + I_{pull} = {{i_phy_ma:g}} + {{i_osc_ma:g}} + 2 \cdot {{i_led_ma:.2f}} + {{i_pull_ma:.2f}} = \mathbf{ {{i_total_ma:.1f}}\ mA}
```

All of the PHY and LED current is counted as heat in the PHY:

```math
T_J = T_{board} + \theta_{JB}\,V\,(I_{PHY} + 2 I_{LED}) = {{design.ta_max_c:g}} + {{theta:g}} \cdot {{p_w:.3f}} = \mathbf{ {{h_tj:.1f}}\ °C}
```

**(E)**: the thermal resistance is a typical value. TI prints no junction limit, so the {{limit.TJ-MAX:g}} °C ambient rating is used, which is stricter.

## LEDs

**Requirements:** `LED-I`

The jack prints only a typical LED voltage, so the LED is treated as a short:

```math
I = \frac{V}{R} = \frac{ {{v_hi:.3f}} }{ {{r_led_lo:.1f}} } = \mathbf{ {{i_led_ma:.2f}}\ mA}
```

## Bias Resistor

**Requirements:** `RBIAS-TOL`

TI asks for 1 %. Over tolerance, temperature, soldering and the endurance test limit the 0.1 % part stays within
**{{rbias_pct:.2f}} %**; the 1 % series used elsewhere would reach {{erj_pct:.1f}} %.

## Chassis Discharge

**Requirements:** `CHASSIS-ESD`

A tester charged to {{design.v_esd_v*1e-3:g}} kV on {{design.c_esd_f*1e12:g}} pF discharges into C2, with no bond to the enclosure **(E)**. C2 loses capacitance as its voltage rises, so
the charge is summed along Murata's typical curve for a part of nominal value, less tolerance and temperature, until it equals what the tester gave up:

```math
\int_0^{V} C(v)\,dv = C_{ESD}\,(V_{ESD} - V) \quad\Rightarrow\quad V = \mathbf{ {{v_ch:.0f}}\ V}
```

Hand check: with the average capacitance over that range, {{c_avg_nf:.2f}} nF, plain charge sharing gives {{h_ch:.0f}} V.

## All Requirements

Method: *corners of N* tries every combination of the lowest and highest values of N inputs. *Direct* works from worst values, or searches its
own model, inside the function. Statements are in [requirements.toml](requirements.toml).

{{requirements}}

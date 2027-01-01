# LM65635Buck3V3

A buck converter that makes 3.3 V at up to {{design.iout_max_a:g}} A from the switched channels' bus or from a separate 12 V or 24 V rail.

{{status}}

| Specification | Value |
|---|---|
| Input voltage | {{design.vin_lo_v:g}} to {{design.vin_hi_v:g}} V, at or below {{design.vin_pk_v:g}} V for under 100 ms |
| Input current at {{design.vin_lo_v:g}} V and full load **(E)** | {{i_in:.2f}} A |
| Output current | 0 to {{design.iout_max_a:g}} A |
| Output voltage, constant load **(E)** | 3.3 V ±{{steady_pct:.1f}} %, ripple included |
| Output voltage, {{design.istep_core_a:g}} A load step **(E)** | 3.3 V ±{{core_pct:.1f}} %, limit ±{{v_dev_pct:g}} % |
| Output voltage, {{design.istep_max_a:g}} A load step **(E)** | 3.3 V ±{{max_pct:.1f}} %, limit ±{{v_dev_max_pct:g}} % |
| Switching frequency | 400 kHz ±10 %, plus about ±{{spread_pct:.0f}} % spread spectrum, always on |
| Board temperature at the regulator and inductor | {{design.ta_min_c:g}} to {{design.ta_max_c:g}} °C |

| Port | Function |
|---|---|
| `VIN`, `GND` | Supply. On a HighSideSwitchMonitor board, connect `VIN` to `BUS_IN`, ahead of the switches |
| `V3V3` | Output. Do not feed it from another supply |
| `EN` | Leave open to run: R1 and R2 hold it on. Pull low to turn off. **Not a logic pin:** see below |
| `PGOOD` | Open drain with a pull-up to `V3V3`. High when the output is in range |

## Theory of Operation

A buck converter lowers a voltage by switching, not by burning the difference as heat. U1 connects L1 to the input, then to ground, 400,000 times a
second. L1 and the output capacitors smooth these pulses into their average, so the output is the input voltage times the share of time the input
switch is on, the duty cycle. U1 adjusts that share all the time to hold 3.3 V.

```mermaid
flowchart LR
    VIN["VIN"] ==> CIN["C1 to C4<br/>input capacitors"] ==> U1["U1<br/>two switches<br/>and control"]
    U1 ==>|"SW: pulses"| L1["L1"] ==> COUT["C5 to C9<br/>output capacitors"] ==> V["V3V3"]
    V -.->|"measured output"| U1
    EN["EN<br/>R1, R2"] --> U1
    U1 --> PG["PGOOD"]
```

*Block diagram. Thick lines carry the load current, the dashed line is the measurement.*

1. **Start-up.** U1 stays off until R1 and R2 say the input is high enough. Switching starts about {{ten_ms:g}} ms later. The output then rises in
   {{tss_lo_ms:g}} to {{tss_hi_ms:g}} ms, slowly on purpose, so the output capacitors do not draw a surge. `PGOOD` goes high {{tpg_lo_ms:g}} to {{tpg_hi_ms:g}} ms after
   the output reaches its good range.
2. **Running.** Once started, the switching frequency stays the same at every load, down to none.
3. **Load step.** The current in L1 cannot jump, so C5 to C9 supply the difference until U1 catches up. The output dips a little and recovers.
4. **Overload.** U1 limits the current in every switching cycle. If the output collapses, it stops, waits and tries again from the start, so a lasting
   short heats it much less.
5. **Shutdown.** When the input falls too low or `EN` is pulled low, switching stops and `PGOOD` goes low. The load then drains the output.

## Regulator

{{figure regulator | Buck converter: regulator U1, inductor L1, input and output capacitors}}

### How It Works

**Control.** U1 controls the peak current in L1. Each cycle its upper switch turns on and the current ramps up to the level the voltage loop asks for.
The lower switch then carries the current until the next cycle. The duty cycle D and the ripple current in L1 follow from the two voltages:

```math
D = \frac{V_{OUT}}{V_{IN}} = \frac{ {{design.vout_nom_v:g}} }{ {{design.vin_hi_v:g}} }\ to\ \frac{ {{design.vout_nom_v:g}} }{ {{design.vin_lo_v:g}} } = {{duty_lo_pct:.0f}}\ to\ {{duty_hi_pct:.0f}}\ \%
```
```math
\Delta I = \frac{V_{OUT}\,(1 - D)}{L\,f} = {{di_hi:.2f}}\ A\ at\ most, \qquad I_{peak} = {{design.iout_max_a:g}} + \frac{ {{di_hi:.2f}} }{2} = {{i_pk:.2f}}\ A
```

The current in L1 is a triangle on top of the load current, highest at the highest input voltage. The
`BIAS` pin senses the output and also powers U1 from it. Grounding `FB` selects the built-in 3.3 V setting.

**Capacitors.** U1 draws its input current in pulses. C1 and C2 supply them, and C3 and C4 take the fast edges. Ceramic capacitors lose capacitance as their DC voltage rises. C1 and C2 are therefore
each a 100 V part made of two capacitors stacked in a metal frame. The frame also protects them from board flex. C5 to C9 absorb the ripple of L1 and carry load steps.
C11 lifts the driver of the upper switch above the input voltage, and C12 holds the internal supply `VCC`.

**Fixed frequency.** With `MODE/SYNC` high, U1 does not skip pulses at light load. The current in L1 may briefly run backwards instead. This wastes some power at
light load and keeps the ripple frequency where a filter can remove it. Spread spectrum moves the frequency around a little to lower radio noise.

**Spread spectrum.** U1 moves its switching frequency around to spread radio noise over a wider band. It cannot be turned off with a pin: every
`MODE/SYNC` setting has it, and only an external clock on that pin stops it (LM656x5-Q1 DS p.15, Table 7-2). This block has no clock to give it, so it uses one of the
two narrower (±5 %) settings, `MODE/SYNC` high: a slow triangular sweep spanning {{sweep_pct:g}} % and a fast random hop spanning {{hop_pct:g}} % (DS p.9, both typical).
TI prints the sweep for `MODE/SYNC` at ground and the hop only for the 149.9 kΩ setting; both are taken to hold with it high **(E)**.
Half of each, ±{{spread_pct:.2f}} %, is added to both ends of the frequency tolerance in every result that depends on frequency **(E)**.

| Set by | Function | Worst case |
|---|---|---|
| U1 `FB` to ground | Fixed 3.3 V output, no divider | See [Open Risks](#open-risks) |
| U1 `RT` and `MODE/SYNC` to `VCC` | 400 kHz at any load, so light-load ripple stays above the ADC band | |
| R1, R2 | Supply voltage lockout | Starts at {{rise_lo:.2f}} to {{rise_hi:.2f}} V rising, stops at {{fall_lo:.2f}} to {{fall_hi:.2f}} V falling |
| C1, C2 | Input ripple | {{ci_worst*2:.2f}} V peak to peak at full load **(E)**. Each keeps {{ci_min_uf:.1f}} µF at {{design.vin_hi_v:g}} V **(E)**, U1 needs {{limit.CIN-EFF*1e6:g}} µF |
| L1 | Inductor current | {{i_pk:.2f}} A peak at full load. U1 limits it at {{limit.IL-PEAK:g}} to {{ilim_hi:g}} A |
| C5 to C9 | Load-step response | {{c_lo_uf:.0f}} µF left at 3.3 V **(E)**, TI design value {{limit.COUT-EFF*1e6:g}} µF |

- **Give ADC inputs a low-pass filter that removes everything above 5 kHz.** The spread spectrum sweeps the switching frequency at {{fm_lo_khz:g}} to {{fm_hi_khz:g}} kHz, which can leave ripple at
  that rate on `V3V3`. Without a filter it can alias into a 5 kHz band.
- **Drive `EN` only with an open-drain transistor.** R1 and R2 hold the pin at {{en_hi:.1f}} V nominal with {{design.vin_hi_v:g}} V in, and {{en_pk:.1f}} V at the
  {{design.vin_pk_v:g}} V peak. That is above what a 3.3 V logic pin is made for.
- **A load increase should not trip `PGOOD` (E).** The {{design.istep_max_a:g}} A step passes below its threshold for {{t_dip_us:.1f}} µs, and `PGOOD` ignores
  the first {{limit.PG-STEP*1e6:g}} µs.

| Fault | What happens |
|---|---|
| Shorted output | The output falls below about 40 %. U1 turns off, waits about {{thic_ms:g}} ms and starts again |
| Overload that leaves the output above about 40 % | U1 keeps running at its current limit, with the output low. Only its overheating shutdown stops it |
| Overheating | U1 turns off at about 165 °C and restarts by itself |
| Cable short on a switch channel | The bus may sag enough to stop the converter and reset the processor. This is accepted |
| Short at `VIN` | U1 may be damaged, see [Open Risks](#open-risks) |
| Shorted transistor inside U1 | Up to the full input voltage on `V3V3`. This is accepted |

## What the Board Must Provide

- **A fuse and reverse-polarity protection.** The block has neither.
- **At most {{design.vin_pk_v:g}} V at `VIN`, including surges.** L1 is rated for {{limit.L-VOLT:g}} V, with no margin left.
- **No live connection to a supply above about 30 V** unless the board has bulk capacitance. The cable and the ceramic input capacitors ring to
  about twice the supply voltage **(E)**.
- **A heatsink in copper.** Keep the board at U1 at or below {{design.ta_max_c:g}} °C, and the junction reaches {{tj_hi:.0f}} °C **(E)**, limit
  {{limit.TJ-MAX:g}} °C. That uses the datasheet's {{theta_jb:g}} °C/W from junction to board, measured on a test board. Up to {{theta_jb_max:.0f}} °C/W would still pass. The converter gives off up to {{p_loss:.2f}} W **(E)** at full load:

| Air around the board | Board to air |
|---|---|
| 40 °C | {{theta_at_40:.0f}} °C/W or less |
| 50 °C | {{theta_at_50:.0f}} °C/W or less |
| 60 °C | {{theta_at_60:.0f}} °C/W or less |

These figures cover the converter alone.

- **Short input loops.** C3 and C4 sit right at the two `VIN` and ground pin pairs of U1, then C1 and C2, one on each side. C1 and C2 are up to {{ci_h_mm:g}} mm tall.
- **Reflow soldering at 250 °C or less at C1 and C2.** Above that, the solder that holds their metal frame may melt.
- **Capacitors C5 to C9 away from board edges, connectors and screw holes.** They have no soft terminations, and a cracked one can short the output.

## Open Risks

- **A shorted or collapsing `VIN` may damage U1.** If `VIN` falls below `V3V3`, the output capacitors discharge back through U1 with no current limit (page 49). TI suggests a Schottky diode from
  `V3V3` to `VIN` where this is likely. This is accepted, and the block has none.
- **Output accuracy is taken as ±{{acc_pct:g}} %.** TI prints it over input voltage and load, but only for its own typical circuit with nominal parts, and not production tested (page 48). Past ±{{acc_edge:.1f}} % the output leaves ±{{v_dev_pct:g}} % when the
  processor's load steps. The guaranteed ±{{acc_row_pct:g}} % is headed 13.5 V in and gives no load range (page 8).
- **`PGOOD` may drop for a moment when load is removed (E).** The overshoot can pass the lowest upper limit of `PGOOD`, {{pg_ov_lo:.2f}} V. Only the dip after a
  load increase has been checked against the time `PGOOD` ignores.
- **Load-step results assume the control loop's speed (E).** The datasheet does not state it. The ±{{v_dev_max_pct:g}} % limit needs a
  crossover above {{fc_min_khz:.0f}} kHz, and {{fc_khz:.0f}} kHz is assumed at worst. Measure the step itself on the first board: TI
  says a loop plot (Bode plot) is not reliable with the fixed output used here.
- **An open `FB` connection has an unknown result.** The datasheet does not say what the output does.
- **Self-heating of C3 and C4 by pulse current is not checked.** Their datasheet gives no limit for a 100 V part. This is accepted.
- **U1 and L1 each have one source.** No distributor stock of LM65635SRZTRQ1 was found.
- **The footprints of U1, C1 and C2 were drawn from the makers' drawings.** Review them before ordering a board.
- **Aging of C1 and C2 is not counted.** They keep {{ci_min_uf:.2f}} µF at {{design.vin_hi_v:g}} V when new **(E)**, and U1 needs {{limit.CIN-EFF*1e6:g}} µF. TDK says they age but gives no rate. Ask TDK for it, and for the
  specification of the automotive part: the land pattern, soldering limit and self-heating limit used here come from the 2017 commercial-grade one for the same series.

**On the first board:**

- Step the load between {{i_step_lo:g}} and {{design.iout_max_a:g}} A in both directions, at {{design.vin_lo_v:g}} and {{design.vin_hi_v:g}} V in. The output must stay within ±{{v_dev_max_pct:g}} %, ripple included. Watch
  `PGOOD`: it must stay high. With a {{design.istep_core_a:g}} A step the output must stay within ±{{v_dev_pct:g}} %.
- Measure `VIN` at U1 with the board's real supply connection. It must never pass {{design.vin_pk_v:g}} V at power-up, and ripple at full load must stay
  below {{limit.CIN-RIPPLE*2:g}} V peak to peak.
- Measure the `SW` pin of U1 with a short probe ground. It must not go below {{sw_neg:g}} V even for less than 10 ns, nor above `VIN`.
- Raise and lower the input slowly. The output must start by {{rise_hi:.2f}} V and stop between {{fall_hi:.2f}} and {{fall_lo:.2f}} V.
- Measure the board at U1 and L1 at full load: at most {{design.ta_max_c:g}} °C.

# LM65635Buck3V3

A buck converter that makes 3.3 V at up to {{design.iout_max_a:g}} A from the switched channels' bus or from a separate 12 V or 24 V rail.

**Draft:** not reviewed, not built. Values are worst case, and **(E)** marks an estimate. {{n_met}} of {{n_req}} [requirements](requirements.toml) are met by [analysis](analysis.py), and
[ANALYSIS.md](ANALYSIS.md) shows the math. The reason for each part value is in [topology.toml](topology.toml). [Full schematic](figures/sheet.svg).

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

## Regulator

{{figure regulator | Buck converter: regulator U1, inductor L1, input and output capacitors}}

| Set by | Function | Worst case |
|---|---|---|
| U1 `FB` to ground | Fixed 3.3 V output, no divider | See [Open Risks](#open-risks) |
| U1 `RT` and `MODE/SYNC` to `VCC` | 400 kHz at any load, so light-load ripple stays above the ADC band | |
| R1, R2 | Supply voltage lockout | Starts at {{rise_lo:.2f}} to {{rise_hi:.2f}} V rising, stops at {{fall_lo:.2f}} to {{fall_hi:.2f}} V falling |
| C1, C2 | Input ripple | {{ci_worst*2:.2f}} V peak to peak at full load **(E)** |
| L1 | Inductor current | {{i_pk:.2f}} A peak at full load. U1 limits it at {{limit.IL-PEAK:g}} to {{ilim_hi:g}} A |
| C5 to C10 | Load-step response | {{c_lo_uf:.0f}} µF left at 3.3 V **(E)** |

- **Filter ADC inputs above 5 kHz.** The spread spectrum sweeps the switching frequency at {{fm_lo_khz:g}} to {{fm_hi_khz:g}} kHz, which can leave ripple at
  that rate on `V3V3`. Without a filter it can alias into a 5 kHz band.
- **Drive `EN` only with an open-drain transistor.** R1 and R2 hold the pin at {{en_hi:.1f}} V nominal with {{design.vin_hi_v:g}} V in, and {{en_pk:.1f}} V at the
  {{design.vin_pk_v:g}} V peak. That destroys a 3.3 V logic output.
- **Start-up takes time.** Switching starts about {{ten_ms:g}} ms after `EN` goes high, the output then rises in {{tss_lo_ms:g}} to {{tss_hi_ms:g}} ms, and `PGOOD` follows
  {{tpg_lo_ms:g}} to {{tpg_hi_ms:g}} ms later.
- **A load step should not trip `PGOOD` (E).** The {{design.istep_max_a:g}} A step passes below its threshold for {{t_dip_us:.1f}} µs, and `PGOOD` ignores
  the first {{limit.PG-STEP*1e6:g}} µs.

| Fault | What happens |
|---|---|
| Overload or shorted output | U1 limits the current. If the output falls below about 40 %, it turns off, waits about {{thic_ms:g}} ms and starts again |
| Overheating | U1 turns off at about 165 °C and restarts by itself |
| Cable short on a switch channel | The bus may sag enough to stop the converter and reset the processor. This is accepted |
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

- **Short input loops.** C3 and C4 sit right at the two `VIN` and ground pin pairs of U1, then C1 and C2, one on each side.
- **Capacitors C5 to C10 away from board edges, connectors and screw holes.** They have no soft terminations, and a cracked one can short the output.

## Open Risks

- **C1 and C2 lose more than half their capacitance at the highest input voltage (E).** Two of 4.7 µF are the least U1's datasheet allows, and it does
  not say at what voltage. Input ripple passes with what is left. If the first board shows input noise or instability, fit two more.
- **Load-step results assume the control loop's speed (E).** The datasheet does not state it. The ±{{v_dev_max_pct:g}} % limit needs a
  crossover above {{fc_min_khz:.0f}} kHz, and {{fc_khz:.0f}} kHz is assumed at worst. Measure a {{design.istep_max_a:g}} A step and the loop on the
  first board.
- **An open `FB` connection has an unknown result.** The datasheet does not say what the output does.
- **Self-heating of C3 and C4 by pulse current is not checked.** Their datasheet gives no limit for a 100 V part. This is accepted.
- **U1 and L1 each have one source.** No distributor stock of LM65635SRZTRQ1 was found.
- **The footprint of U1 was drawn from the datasheet.** Review it before ordering a board.

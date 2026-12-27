"""Footprints of connectors whose holes and pads follow no row pattern, for `eda.libdraw footprint` (docs/CLI.md section 17).

One function per kind, chosen by the part's category in KINDS. Each reads its places from the part's rows, dim(key), and returns
(pads, body) or (pads, body, [(number, x, y) of a pin's name on the silkscreen]): pads [(number or "", "smd" | "thru" | "hole", x, y, w, h, drill w, drill h)] with y down and the drill 0 for a surface pad, and the
body's outline (x0, y0, x1, y1) on the board. The copper ring round a hole is a DRAWING CHOICE where the maker prints the hole alone.
"""

import re


def rj45(dim, names):
    """Tab-down jack with magnetics and LEDs, pins 1 to 8 in two staggered rows, 9 to 12 for the LEDs; pin 1 at the origin."""
    ring, pitch, mid = 1.0, dim("land_pitch"), 3.5 * dim("land_pitch")
    peg = dim("land_row1")                                 # the pegs' line below pin 1's row
    out = [(str(i + 1), "thru", i * pitch, 0 if i % 2 == 0 else -(dim("land_row2") - peg), *[dim("land_hole") + ring] * 2, *[dim("land_hole")] * 2) for i in range(8)]
    for num, s, key in (("9", -1, "land_led_outer"), ("10", -1, "land_led_inner"), ("11", 1, "land_led_inner"), ("12", 1, "land_led_outer")):
        out.append((num, "thru", mid + s * dim(key) / 2, peg + dim("land_led_row"), *[dim("land_hole") + ring] * 2, *[dim("land_hole")] * 2))
    for s in (-1, 1):
        out.append(("SH", "thru", mid + s * dim("land_tab_span") / 2, peg - dim("land_tab_row"), *[dim("land_tab_hole") + 0.9] * 2, *[dim("land_tab_hole")] * 2))
        out.append(("", "hole", mid + s * dim("peg_span") / 2, peg, *[dim("land_peg_hole")] * 4))
    front = peg + dim("peg_to_front")
    return out, (mid - dim("width") / 2, front - dim("length"), mid + dim("width") / 2, front)


def usb_c(dim, names):
    """USB 2.0 Type-C receptacle: twelve pads for sixteen contacts, four slotted shell stakes, two pegs; the origin in the body's middle."""
    front = dim("shell_depth") / 2 - dim("edge_offset")    # the front stakes; the board's edge is the shell's front
    rear, half = front - dim("land_slot_pitch"), dim("land_slot_span") / 2
    y, length = rear - dim("land_pad_l") / 2, dim("land_pad_l")  # the pads end level with the rear stakes' centres
    at = {}
    for i, name in enumerate(("B8", "A5", "B7", "A6", "A7", "B6", "A8", "B5")):
        at[name] = -dim("land_signal_span") / 2 + i * dim("land_signal_pitch"), dim("land_pad_narrow")
    for left, right, key in ((("A1", "B12"), ("A12", "B1"), "land_gnd_span"), (("A4", "B9"), ("A9", "B4"), "land_vbus_span")):
        at.update({name: (s * dim(key) / 2, dim("land_pad_wide")) for s, both in ((-1, left), (1, right)) for name in both})
    out = [(name, "smd", at[name][0], y, at[name][1], length, 0, 0) for name in names if name in at]
    for s in (-1, 1):
        out.append(("", "hole", s * dim("land_peg_span") / 2, front - dim("land_peg_row"), *[dim("land_peg_hole")] * 4))
        for place, end in ((rear, "rear"), (front, "front")):
            out.append(("SH", "thru", s * half, place, dim("land_slot_w"), dim(f"land_slot_{end}_l"), dim("land_slot_drill_w"), dim(f"land_slot_{end}_drill")))
    x, y = dim("shell_width") / 2, dim("shell_depth") / 2
    return out, (-x, -y, x, y)


def banana(dim, names):
    """A 4 mm socket lying on the board, its pin at the origin, opening towards -x, with four posts in plated holes."""
    out = [("1", "thru", 0, 0, *[dim("pcb_hole") + 1.3] * 2, *[dim("pcb_hole")] * 2)]
    back, pitch = dim("pcb_pin_to_post"), dim("pcb_post_pitch")
    out += [("", "thru", x, s * pitch / 2, *[dim("pcb_post_hole") + 1.0] * 2, *[dim("pcb_post_hole")] * 2) for x in (back - pitch, back) for s in (-1, 1)]
    panel, half = -dim("pcb_pin_to_panel"), dim("body_width") / 2
    return out, (panel - dim("nose_length"), -half, panel + dim("body_length"), half)


def powerpole(dim, names):
    """Two power housings side by side, red (pin 1, at the origin) to the right of black, opening towards +y, with the two plated holes of their
    mounting staple. The third value names the two contacts on the silkscreen: a swapped pair would reverse the supply."""
    pitch, ring = dim("pole_pitch"), 1.35                  # copper beyond the slot, both sides together
    slot = (dim("slot_l"), dim("slot_w"))
    out = [(num, "thru", x, 0, *(round(v + ring, 1) for v in slot), *slot) for num, x in (("1", 0), ("2", -pitch))]
    out += [("MP", "thru", -pitch / 2 + s * dim("staple_spacing") / 2, dim("staple_to_slot"), *[dim("staple_hole") + 1.0] * 2, *[dim("staple_hole")] * 2) for s in (-1, 1)]
    front = dim("staple_to_slot") + dim("staple_to_front")
    half = dim("housing_w") / 2
    return out, (-pitch - half, front - dim("housing_l"), half, front), [("1", 0, -2.4), ("2", -pitch, -2.4)]


KINDS = ((r"connector_power$", powerpole), (r"connector_rj45", rj45), (r"connector_usb_c", usb_c), (r"connector_banana", banana))


def pick(category):
    return next((f for pattern, f in KINDS if re.search(pattern, category or "")), None)

"""Board stress check: every part on a KiCad netlist against its cited ratings, at the board's net voltages.

    python -m eda.stress <netlist> <stress.toml> [--md <report.md>]

The netlist comes from `kicad-cli sch export netlist --format kicadsexpr`. stress.toml is the engineer's statement of
the board's operating conditions (the netlist has none):

    ambient = [0, 70]                 # degC, board ambient range
    [derating]                        # fraction of a rating the board may use (default 1.0 each)
    resistor_power = 0.5
    resistor_voltage = 0.8
    capacitor_voltage = 0.8
    [rails]                           # net name or glob -> volts to board ground: n, [lo, hi], or {min, max}
    "*/GND" = 0
    "*/V3V3" = [3.2, 3.4]
    "*/BUS_OUT" = { min = "BUS_IN - 0.061", max = "BUS_IN" }   # a bound may name another net, plus/minus volts
    "*/SPI.*" = { min = 0, max = "V3V3" }

A net named in a bound is looked up on the same sheet first ("/INA1/" + "BUS_IN"), then as written. Bounds that
name nets let correlated nets stay correlated: the voltage between two nets is the tightest of the direct interval
difference and the chains of named bounds.

Checks, each against one cited row (its review state is printed with it):
  - pins: every [param] row with check_pins: each listed pin's voltage, to board ground or to the row's min_ref /
    max_ref pins, within the row's min / max (abs_max and rec_op rows alike; no derating);
  - ambient: every row with check_ambient holds the board ambient range;
  - resistors (calc.rated_power and calc.rated_voltage or calc.max_working_voltage, across series_pins or the two
    pins): V^2/Rmin against the rated power at the ambient maximum x resistor_power, and the voltage against the rated
    voltage x resistor_voltage;
  - capacitors: the voltage across against the rated voltage (catalog row, or the rated_v row of a stand-alone part) x
    capacitor_voltage.
A pin on a net with no rail, or a checkable pin no row covers, is OPEN (listed, not a failure). Exit 1 on any FAIL.
"""

import fnmatch
import math
import re
import sys
from pathlib import Path

from . import netcheck, series
from .lc import mpn_index, part_for_mpn
from .part import ROOT, load, read_toml, review_rows, to_param, variants_of
from .units import eng

UNCHECKED_TYPES = ("passive", "no_connect", "unspecified", "free")
DEPTH = 6


class Rails:
    """Net voltages from [rails]: each net has a lower and an upper bound, a number or (net, offset)."""

    def __init__(self, spec, nets):
        self.spec, self.nets, self.problems = spec, set(nets), []
        self.bounds = {n: self._bounds(n) for n in sorted(self.nets)}

    def _entry(self, net):
        if net in self.spec:
            return self.spec[net]
        hits = {k: v for k, v in self.spec.items() if fnmatch.fnmatchcase(net, k)}
        if hits:  # the most specific pattern wins: the most literal characters
            best = max(len(re.sub(r"[*?\[\]]", "", k)) for k in hits)
            hits = {k: v for k, v in hits.items() if len(re.sub(r"[*?\[\]]", "", k)) == best}
        if len({repr(v) for v in hits.values()}) > 1:
            self.problems.append(f"net {net}: rails {', '.join(sorted(hits))} disagree")
            return None
        return next(iter(hits.values()), None)

    def _side(self, net, text):
        if isinstance(text, (int, float)):
            return float(text)
        m = re.fullmatch(r"\s*(.+?)(?:\s+([+-])\s+([0-9.eE+-]+))?\s*", str(text))
        name, sign, off = m[1], m[2], float(m[3]) if m[3] else 0.0
        off = -off if sign == "-" else off
        sheet = net.rsplit("/", 1)[0] + "/" if "/" in net else ""
        for cand in (sheet + name, "/" + name, name):
            if cand in self.nets:
                return (cand, off)
        self.problems.append(f"net {net}: rail bound '{text}' names no net on this board")
        return None

    def _bounds(self, net):
        e = self._entry(net)
        if e is None:
            return None
        if isinstance(e, (int, float)):
            return float(e), float(e)
        if isinstance(e, list) and len(e) == 2:
            return float(e[0]), float(e[1])
        if isinstance(e, dict) and set(e) == {"min", "max"}:
            lo, hi = self._side(net, e["min"]), self._side(net, e["max"])
            return None if lo is None or hi is None else (lo, hi)
        self.problems.append(f"net {net}: rail must be a number, [lo, hi] or {{min, max}}")
        return None

    def known(self, net):
        return self.bounds.get(net) is not None and self.absolute(net) is not None

    def absolute(self, net, depth=DEPTH):
        """(lo, hi) volts to board ground, or None."""
        b = self.bounds.get(net)
        if b is None or depth == 0:
            return None
        out = []
        for i, side in enumerate(b):
            if isinstance(side, float):
                out.append(side)
            else:
                other = self.absolute(side[0], depth - 1)
                if other is None:
                    return None
                out.append(other[i] + side[1])
        return tuple(out)

    def _dmax(self, a, b, depth):
        """Upper bound of V(a) - V(b), or None."""
        if a == b:
            return 0.0
        if depth == 0:
            return None
        cands = []
        aa, bb = self.absolute(a), self.absolute(b)
        if aa and bb:
            cands.append(aa[1] - bb[0])
        ba, bbb = self.bounds.get(a), self.bounds.get(b)
        if ba and not isinstance(ba[1], float):  # V(a) <= V(c) + o
            c, o = ba[1]
            rest = self._dmax(c, b, depth - 1)
            if rest is not None:
                cands.append(o + rest)
        if bbb and not isinstance(bbb[0], float):  # V(b) >= V(c) + o
            c, o = bbb[0]
            rest = self._dmax(a, c, depth - 1)
            if rest is not None:
                cands.append(rest - o)
        return min(cands) if cands else None

    def diff(self, a, b):
        """(lo, hi) of V(a) - V(b), or None when either net has no rail."""
        hi, lo = self._dmax(a, b, DEPTH), self._dmax(b, a, DEPTH)
        return None if hi is None or lo is None else (-lo, hi)


def _fmt(lo, hi, unit="V"):
    lo, hi = lo + 0.0, hi + 0.0  # no "-0"
    return eng(hi, unit) if math.isclose(lo, hi, abs_tol=1e-12) else f"{eng(lo, unit)} to {eng(hi, unit)}"


def resolve_part(mpn, root, index):
    """(folder, variant, decoded) of an MPN in the library, or None."""
    folder = part_for_mpn(mpn, root, index)
    if folder is None:
        return None
    for name, v in variants_of(folder).items():
        if mpn == v.get("mpn") or mpn in v.get("alternates", []):
            return folder, name, None
    info = read_toml(folder / "component.toml").get("part", {})
    if info.get("series"):
        return folder, None, series.decode(mpn, root)
    return folder, None, None


class Report:
    def __init__(self):
        self.lines, self.rows = [], {}

    def add(self, status, where, what, applied, limit, margin="", row=None, state="", cite=""):
        self.lines.append({"status": status, "where": where, "what": what, "applied": applied, "limit": limit,
                           "margin": margin, "state": state, "cite": cite})
        if row:
            self.rows[row] = state

    def count(self, status):
        return sum(x["status"] == status for x in self.lines)


def _row_state(folder, key, variant):
    states = review_rows(folder)
    return states.get(f"variant.{variant}.{key}", states.get(key, {})).get("state", "unreviewed")


def check(netlist, stress, root=ROOT):
    """(Report, problems) of a netlist under a stress.toml dict."""
    root = Path(root)
    comps, nets = netcheck.read_netlist(netlist)
    rails = Rails(stress.get("rails", {}), nets)
    amb = stress.get("ambient")
    der = {"resistor_power": 1.0, "resistor_voltage": 1.0, "capacitor_voltage": 1.0, **stress.get("derating", {})}
    pin_nets = {}
    for net, nodes in nets.items():
        for ref, pin, _ in nodes:
            pin_nets.setdefault(ref, {}).setdefault(pin, set()).add(net)
    rep, problems, index = Report(), list(rails.problems), mpn_index(root)
    for ref in sorted(comps, key=lambda r: (comps[r]["sheet"], r)):
        c = comps[ref]
        mpn = c["fields"].get("MPN", "")
        found = resolve_part(mpn, root, index) if mpn else None
        where = f"{c['sheet']}{ref} {mpn}"
        if found is None:
            problems.append(f"{where}: MPN not in the library")
            continue
        folder, variant, decoded = found
        part = load(folder, root, variant=variant)
        nets_of = {}  # pin name -> set of nets
        for p in part.pins:
            for n in pin_nets.get(ref, {}).get(str(p["number"]), ()):
                nets_of.setdefault(p["name"], set()).add(n)

        def one_net(name):
            got = nets_of.get(name, set())
            return next(iter(got)) if len(got) == 1 else None

        raw = part.raw.get("param", {})
        covered = set()
        for key, t in raw.items():
            if "check_pins" not in t or (variant and t.get("parts") and variant not in t["parts"]):
                continue
            prm = part.params.get(key) or to_param(t)
            state, cite = _row_state(folder, key, variant), t.get("cite", "")
            row = f"{folder.name}:{key}"
            refs = {"min": t.get("min_ref"), "max": t.get("max_ref")}
            covered |= {r for r in refs.values() if r}
            for pin in t["check_pins"]:
                covered.add(pin)
                net = one_net(pin)
                what = f"{key} {pin}"
                if net is None:
                    rep.add("OPEN", where, what, f"pin {pin} is on {len(nets_of.get(pin, ()))} nets", "", row=row,
                            state=state, cite=cite)
                    continue
                spans, limits, margins, bad = [], [], [], False
                for side, lim in (("min", prm.min), ("max", prm.max)):
                    if lim is None:
                        continue
                    rnet = one_net(refs[side]) if refs[side] else None
                    if refs[side] and rnet is None:
                        spans.append(None)
                        continue
                    d = rails.diff(net, rnet) if rnet else rails.absolute(net) if rails.known(net) else None
                    spans.append(d)
                    if d is None:
                        continue
                    to = f" to {refs[side]}" if refs[side] else ""
                    limits.append(f"{side} {eng(lim, 'V')}{to}")
                    m = d[0] - lim if side == "min" else lim - d[1]
                    margins.append(m)
                    bad |= m < -1e-12
                if any(s is None for s in spans):
                    missing = sorted(n for n in [net, *(one_net(r) for r in refs.values() if r)] if n and not rails.known(n))
                    rep.add("OPEN", where, what, f"no rail for {', '.join(missing) or 'a reference pin'}",
                            f"{t.get('kind', '')} row", row=row, state=state, cite=cite)
                    continue
                shown = sorted({_fmt(*s) + (f" to {refs[k]}" if refs[k] else "")
                                for s, k in zip(spans, [k for k, v in (("min", prm.min), ("max", prm.max))
                                                        if v is not None])})
                rep.add("FAIL" if bad else "PASS", where, what, "; ".join(shown),
                        f"{t.get('kind', '')} {', '.join(limits)}", eng(min(margins), "V") if margins else "",
                        row=row, state=state, cite=cite)
        if amb:
            for key, t in raw.items():
                if not t.get("check_ambient") or (variant and t.get("parts") and variant not in t["parts"]):
                    continue
                if t.get("dielectric") and (decoded is None or decoded.row is None or decoded.row.dielectric
                                            != t["dielectric"]):
                    continue
                lo, hi = t.get("min"), t.get("max")
                m = min(x for x in ((amb[0] - lo) if lo is not None else None, (hi - amb[1]) if hi is not None
                                    else None) if x is not None)
                rep.add("FAIL" if m < 0 else "PASS", where, f"{key} ambient", f"{amb[0]:g} to {amb[1]:g} degC",
                        f"{lo:g} to {hi:g} degC", f"{m:g} degC", row=f"{folder.name}:{key}",
                        state=_row_state(folder, key, variant), cite=t.get("cite", ""))
        _passive(rep, where, part, folder, decoded, nets_of, rails, amb, der, stress.get("across", {}), ref, c)
        if part.info.get("category", "").startswith(("resistor", "capacitor", "current_sense_resistor")):
            continue
        for p in part.pins:
            if p.get("type") in UNCHECKED_TYPES or p["name"] in covered or p["name"] not in nets_of:
                continue
            covered.add(p["name"])
            notes = [t["unchecked"] for t in raw.values() if p["name"] in str(t.get("unchecked", ""))]
            rep.add("OPEN", where, f"pin {p['name']}", "no row checks this pin", "", "",
                    cite=(f"note: {notes[0][:120]}" if notes else ""))
    return rep, problems


def _passive(rep, where, part, folder, decoded, nets_of, rails, amb, der, across, ref, comp):
    info, calc = part.info, part.calc
    term = info.get("series_pins") or ([p["name"] for p in part.pins] if len(part.pins) == 2 else None)
    is_res = calc is not None and hasattr(calc, "rated_power") and "resistor" in info.get("category", "")
    series_cap = decoded is not None and decoded.row is not None
    is_cap = series_cap or "capacitor" in info.get("category", "")  # a stand-alone one states rated_v in its own row
    if not term or not (is_res or is_cap) or len(term) != 2:
        return
    a, b = (next(iter(nets_of.get(t, set())), None) for t in term)
    over = next((v for k, v in across.items() if fnmatch.fnmatchcase(f"{comp['sheet']}{ref}", k)
                 or fnmatch.fnmatchcase(ref, k)), None)
    d = rails.diff(a, b) if a and b else None
    if d is None and not over:
        rep.add("OPEN", where, f"voltage across {term[0]}-{term[1]}", f"no rail for {a} or {b}", "")
        return
    if is_cap:
        v = max(abs(d[0]), abs(d[1])) if d else float(over.get("volts"))
        if not series_cap:
            key = "rated_v"
            if key not in part.params:
                rep.add("OPEN", where, "capacitor voltage", f"{folder.name} has no {key} row", "")
                return
            lim = part.param(key).max * der["capacitor_voltage"]
            rep.add("FAIL" if v > lim else "PASS", where, "capacitor voltage", eng(v, "V"),
                    f"{part.param(key).max:g} V x {der['capacitor_voltage']:g}", eng(lim - v, "V"), row=f"{folder.name}:{key}",
                    state=_row_state(folder, key, None), cite=part.raw["param"][key].get("cite", ""))
            return
        r = decoded.row
        lim = r.v * der["capacitor_voltage"]
        rep.add("FAIL" if v > lim else "PASS", where, "capacitor voltage", eng(v, "V"),
                f"{r.rated_voltage} x {der['capacitor_voltage']:g}", eng(lim - v, "V"), row=f"{folder.name}[{r.value}]",
                state="unreviewed", cite=f"catalog.csv {r.value}")
        return
    if decoded is not None:
        nominal = part.series_value(decoded.value, decoded.code)
    else:
        nominal = part.param(next(k for k in ("r_nom",) if k in part.params))
        tol = part.param(info.get("series_tol") or "tol")
        nominal = type(nominal)(min=nominal.typ * (1 + tol.min), typ=nominal.typ, max=nominal.typ * (1 + tol.max),
                                unit="ohm")
    if over and "current" in over:
        i = float(over["current"])
        v, p, how = i * nominal.max, i * i * nominal.max, f"{eng(i, 'A')} x Rmax"
    else:
        v = float(over["volts"]) if over else max(abs(d[0]), abs(d[1]))
        p, how = v * v / nominal.min, "V^2 / Rmin"
    ta = amb[1] if amb else 25.0
    p_rated = calc.rated_power(ta, **part.inputs("rated_power"))
    power_key = info.get("series_power") or "p70"
    lim = p_rated * der["resistor_power"]
    rep.add("FAIL" if p > lim else "PASS", where, "resistor power", f"{eng(p, 'W')} ({eng(v, 'V')}, {how})",
            f"{eng(p_rated, 'W')} at {ta:g} degC x {der['resistor_power']:g}", eng(lim - p, "W"),
            row=f"{folder.name}:{power_key}", state=_row_state(folder, power_key, None),
            cite=part.raw.get("param", {}).get(power_key, {}).get("cite", ""))
    if hasattr(calc, "rated_voltage"):
        v_rated = calc.rated_voltage(r=nominal.typ, **part.inputs("rated_voltage"))
        vkey = info.get("series_vlimit") or "v_limit"
    elif hasattr(calc, "max_working_voltage"):
        v_rated = calc.max_working_voltage(p_w=part.param(power_key).max, r=nominal.typ)
        vkey = "max_working_voltage"
    else:
        return
    lim = v_rated * der["resistor_voltage"]
    rep.add("FAIL" if v > lim else "PASS", where, "resistor voltage", eng(v, "V"),
            f"{eng(v_rated, 'V')} x {der['resistor_voltage']:g}", eng(lim - v, "V"), row=f"{folder.name}:{vkey}",
            state=_row_state(folder, vkey, None), cite=part.raw.get("param", {}).get(vkey, {}).get("cite", ""))


def render(rep, problems, title, md=False):
    out = []
    order = {"FAIL": 0, "OPEN": 1, "PASS": 2}
    lines = sorted(rep.lines, key=lambda x: order[x["status"]])
    if md:
        out += [f"# Stress: {title}", "", f"{rep.count('FAIL')} FAIL, {rep.count('OPEN')} OPEN, "
                f"{rep.count('PASS')} PASS", "", "| status | part | check | applied | limit | margin | row state | cite |",
                "|---|---|---|---|---|---|---|---|"]
        out += [f"| {x['status']} | {x['where']} | {x['what']} | {x['applied']} | {x['limit']} | {x['margin']} | "
                f"{x['state']} | {x['cite']} |".replace("\n", " ") for x in lines]
    else:
        for x in lines:
            tail = f" | {x['state']} | {x['cite']}" if x["state"] or x["cite"] else ""
            out.append(f"{x['status']} | {x['where']} | {x['what']} | {x['applied']} | {x['limit']} | "
                       f"margin {x['margin'] or '-'}{tail}")
    rows = rep.rows
    weak = sorted(r for r, s in rows.items() if s != "reviewed")
    out.append("" if md else "")
    out.append(f"rows the board relies on: {len(rows)}, reviewed {len(rows) - len(weak)}, not reviewed {len(weak)}")
    if weak:
        out.append("not reviewed: " + ", ".join(weak))
    for p in problems:
        out.append(f"PROBLEM: {p}")
    out.append(f"{'FAIL' if rep.count('FAIL') or problems else 'PASS'}: {title}: {len(rep.lines)} checks, "
               f"{rep.count('FAIL')} FAIL, {rep.count('OPEN')} OPEN, {rep.count('PASS')} PASS")
    return "\n".join(out)


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    md = None
    if "--md" in args:
        i = args.index("--md")
        md = args[i + 1]
        del args[i:i + 2]
    if len(args) != 2:
        print(__doc__.strip().splitlines()[2].strip())
        return 2
    rep, problems = check(args[0], read_toml(args[1]))
    print(render(rep, problems, args[0]))
    if md:
        Path(md).parent.mkdir(parents=True, exist_ok=True)
        Path(md).write_text(render(rep, problems, args[0], md=True) + "\n", encoding="utf-8")
    return 1 if rep.count("FAIL") or problems else 0


if __name__ == "__main__":
    sys.exit(main())

"""Murata's typical capacitance curves (SimSurfing) for the X7R and X7S rows of the capacitor series.

The GCM datasheets print only an example DC bias curve, so this is the one source for the loss under DC bias. The
curves are TYPICAL, never limits: tolerance and temperature are applied on top by an analysis, once each.

    python -m eda.simsurfing fetch [<Series or value> ...] [--curves dc,temp,rise] [--dc <V>,...]
        Exports the page's own CSV files into docs/simsurfing/<Series>/ (git-ignored) through eda/simsurfing_browser.js
        (Node and Playwright): one browser, one part at a time, PAUSE seconds between parts. --curves: dc (default) is
        capacitance against DC bias at 25 degC, at the preset and at the lowest AC level; temp is capacitance against
        temperature at 0 V DC, lowest AC level; rise is temperature rise against ripple current. --dc: take
        the temp curve at these DC voltages instead (a block's working voltages). Each curve is taken
        for every part before the next one starts. A file is kept only when its header names the part, the curve and
        the conditions asked for; otherwise it is asked for once more, then reported. Files that already pass are
        skipped, so a stopped run carries on. A part the search does not list is recorded as NOT LISTED. It stops when the
        site refuses a request, takes longer than SLOW seconds for a part, or fails MAX_FAILS parts running.
        Prints `<part> | OK|SKIP|NOT LISTED|FAIL | <reason>` lines, then PASS or FAIL; exit 1 on any FAIL.
    python -m eda.simsurfing reduce [<Series> ...] [--keep]
        docs/simsurfing/<Series>/ -> parts/Murata/<Series>/simsurfing.csv, sorted, the same bytes for the same input. It writes
        nothing when a part has no export; --keep leaves the rows such a part already has, to add parts to a series.
    python -m eda.simsurfing show <PN> <volts> [<degC>]
        Typical capacitance at that DC voltage for each AC level, and the change against nominal; with a temperature, also
        the typical change against 25 degC.
    python -m eda.simsurfing check [<Series> ...]
        Offline, also run by eda.check: every X7R or X7S catalog row has a curve or a recorded reason (not_listed, or no_data when
        Murata's export holds zeros only), the numbers are finite
        and plausible, no row belongs to a part outside the catalog.

C0G rows are skipped: Murata states no DC bias loss for them.

Points kept by reduce: exported points only, none computed. dc_bias at 0, 5, 10, 20 ... 100 % of rated voltage; temp at
TEMPS; temp_rise at every tenth of the current range. Where linear interpolation between the kept points would miss an
exported point by more than 1 % (of nominal capacitance, or of the largest temperature rise), the worst point is added
until none does. Numbers are written to 5 significant digits and the error is measured on the written numbers.
"""

import csv
import datetime
import functools
import io
import json
import math
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from .param import Param
from .part import ROOT, part_dirs, read_toml
from .series import read_catalog

FILE = "simsurfing.csv"
COLUMNS = ["value", "characteristic", "temperature_c", "ac_vrms", "x", "y", "production_status", "source_date"]
NOT_LISTED = "NOT LISTED"
DIELECTRICS = ("X7R", "X7S")  # class 2: they lose capacitance under DC bias
PAUSE = 2.0  # seconds between parts
SLOW = 90.0  # seconds for one part before the run stops
MAX_FAILS = 3
MAX_ERROR = 0.01
TEMPS = (-55, -40, -25, 0, 25, 50, 85, 105, 125)
CURVES = {"dc": ("dc_bias_default", "dc_bias_lowest"), "temp": ("temp_lowest",), "rise": ("temp_rise",)}
HEADS = {"dc_bias": "c_dcbias_capacitance", "temp": "c_temp_capacitance", "temp_rise": "temp_rise"}
AXES = {"dc_bias": ("DC Bias[V]", "Capacitance[F]"), "temp": ("Temperature[degC]", "Capacitance[F]"),
        "temp_rise": ("Current[Arms]", "Temperature[degC]")}


# ---------------------------------------------------------------- the library's X7R and X7S rows

def series_dirs(root=ROOT):
    """Part directories of the Murata capacitor series that have X7R or X7S rows."""
    out = []
    for d in part_dirs(root):
        info = read_toml(d / "component.toml").get("part", {})
        if applies(info) and class2(d, info):
            out.append(d)
    return out


def applies(info):
    return info.get("series") == "capacitor" and info.get("manufacturer") == "Murata"


def class2(folder, info=None):
    """{catalog value: CatalogRow} of a series' X7R and X7S rows."""
    info = info or read_toml(Path(folder) / "component.toml")["part"]
    return {r.value: r for r in read_catalog(Path(folder) / info["catalog"]) if r.dielectric in DIELECTRICS}


def choose(names, root=ROOT):
    """[(series directory, CatalogRow)] for series names and catalog values (all without names), in catalog order."""
    every = [(d, r) for d in series_dirs(root) for r in class2(d).values()]
    known = {d.name for d, _ in every} | {r.value for _, r in every}
    unknown = [n for n in names if n not in known]
    if unknown:
        raise ValueError(f"no Murata series with X7R or X7S rows and no such catalog value: {', '.join(unknown)}")
    return [(d, r) for d, r in every if not names or d.name in names or r.value in names]


# ---------------------------------------------------------------- the exported CSV files

@dataclass
class Curve:
    """One exported curve: its header, as printed, and its points."""

    pn: str
    status: str
    date: str
    kind: str  # dc_bias | temp | temp_rise
    temperature: float = None  # degC, dc_bias
    dc: float = None  # V, temp
    ac: float = None  # Vrms, dc_bias and temp
    freq: str = None  # temp_rise
    points: tuple = ()

    @property
    def characteristic(self):
        if self.kind == "temp_rise":
            return f"temp_rise_{self.freq}"
        return f"temp_dc{self.dc:g}V" if self.kind == "temp" and self.dc else self.kind


def kind_of(name):
    """The kind of curve a raw file name stands for: dc_bias_*, temp_rise, temp_lowest (0 V DC) or temp_dc<V>."""
    return "dc_bias" if name.startswith("dc_bias") else name if name == "temp_rise" else "temp"


def dc_of(name):
    """DC voltage of a temperature curve's raw file name."""
    return float(name[7:]) if name.startswith("temp_dc") else 0.0


def parse(text):
    """[Curve] of one export: one curve per file, or several side by side (temp_rise has one per frequency).
    ValueError when anything is not in the expected form."""
    rows = [r for r in csv.reader(io.StringIO(text)) if any(c.strip() for c in r)]
    if len(rows) < 8:
        raise ValueError(f"only {len(rows)} lines")
    starts = [i for i, c in enumerate(rows[0]) if c.startswith("#")]
    if not starts or any(not rows[n][i:i + 1] or not rows[n][i].startswith("#") for n in range(5) for i in starts):
        raise ValueError("the first five lines are not # header lines")
    out = []
    for i in starts:
        pn, status, date, name, cond = (rows[n][i][1:].strip() for n in range(5))
        kind = next((k for k, v in HEADS.items() if v == name), None)
        if kind is None:
            raise ValueError(f"characteristic '{name}' is not one of {', '.join(HEADS.values())}")
        if not re.fullmatch(r"\d{4}/\d{2}/\d{2}", date):
            raise ValueError(f"date '{date}'")
        c = Curve(pn, status, date.replace("/", "-"), kind)
        num = r"(-?[0-9.]+)"
        if kind == "temp_rise":
            m = re.fullmatch(r"[0-9.]+[kM]?Hz", cond)
            c.freq = cond if m else None
        elif kind == "dc_bias":
            m = re.fullmatch(rf"capacitance\s+{num}degC\s+AC{num}Vrms", cond)
            c.temperature, c.ac = (float(m[1]), float(m[2])) if m else (None, None)
        else:
            m = re.fullmatch(rf"capacitance\s+DC{num}V\s+AC{num}Vrms", cond)
            c.dc, c.ac = (float(m[1]), float(m[2])) if m else (None, None)
        if not m:
            raise ValueError(f"conditions '{cond}'")
        if tuple(rows[5][i:i + 2]) != AXES[kind]:
            raise ValueError(f"columns {rows[5][i:i + 2]}, expected {list(AXES[kind])}")
        pts = [(float(r[i]), float(r[i + 1])) for r in rows[6:] if len(r) > i + 1 and r[i].strip()]
        if not pts and kind == "temp_rise":  # Murata leaves a frequency's column blank when it has no data for it
            continue
        if len(pts) < 2 or not all(math.isfinite(v) for p in pts for v in p):
            raise ValueError(f"{len(pts)} points, or a number that is not finite")
        if any(a[0] >= b[0] for a, b in zip(pts, pts[1:])):
            raise ValueError("x does not increase from row to row")
        c.points = tuple(pts)
        out.append(c)
    if not out:
        raise ValueError("no curve has points")
    return out


def verify(text, pn, name, ac=None):
    """The curves of an export asked for as `name` (CURVES) for `pn`, at `ac` Vrms where given. ValueError says what
    in the header differs from the request."""
    curves = parse(text)
    kind = kind_of(name)
    for c in curves:
        if c.pn != pn:
            raise ValueError(f"the file is for {c.pn}")
        if c.kind != kind:
            raise ValueError(f"the file holds {c.kind}, not {kind}")
        if c.kind == "dc_bias" and c.temperature != 25:
            raise ValueError(f"the file is at {c.temperature:g} degC, not 25")
        if c.kind == "temp" and c.dc != dc_of(name):
            raise ValueError(f"the file is at {c.dc:g} V DC, not {dc_of(name):g}")
        if ac is not None and c.ac != ac:
            raise ValueError(f"the file is at {c.ac:g} Vrms, not {ac:g}")
    if kind != "temp_rise" and len(curves) != 1:
        raise ValueError(f"{len(curves)} curves in one file")
    return curves


# ---------------------------------------------------------------- fetch

class Browser:
    """eda/simsurfing_browser.js as a child process: ask({"cmd": ...}) -> its answer."""

    def __init__(self):
        self.p = subprocess.Popen(["node", str(Path(__file__).with_name("simsurfing_browser.js"))], text=True,
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def ask(self, command):
        self.p.stdin.write(json.dumps(command) + "\n")
        self.p.stdin.flush()
        line = self.p.stdout.readline()
        return json.loads(line) if line else {"error": "the browser script ended", "refused": "browser gone"}

    def close(self):
        self.p.stdin.close()
        self.p.wait(30)


class Stop(Exception):
    """The site refused: end the run."""


def raw_dir(folder, root=ROOT):
    return Path(root) / "docs" / "simsurfing" / Path(folder).name


def _info(d, pn):
    f = d / f"{pn}.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def _expected_ac(name, info):
    levels = info.get("levels", {}).get(kind_of(name))
    if name.endswith("_lowest") or name.startswith("temp_dc"):
        return min(map(float, levels)) if levels else None
    return float(info["default"]) if name.endswith("_default") and "default" in info else None


def state(d, pn, name):
    """'ok', 'none' (recorded as not offered) or '' (to fetch) of one curve in a raw directory."""
    info, f = _info(d, pn), d / f"{pn}.{name}.csv"
    if name in info.get("not_offered", {}):
        return "none"
    if name != "temp_rise" and _expected_ac(name, info) is None:
        return ""
    try:
        verify(f.read_text(encoding="utf-8-sig"), pn, name, _expected_ac(name, info))
        return "ok"
    except (OSError, ValueError):
        return ""


def _ask(browser, command):
    a = browser.ask(command)
    if a.get("refused"):
        raise Stop(f"the site refused a request ({a['refused']})")
    return a


def fetch_part(browser, d, row, names):
    """('OK'|'SKIP'|'NOT LISTED'|'FAIL', reason) for one part's curves; files and <PN>.json go into d."""
    pn, info = row.value, _info(d, row.value)
    if info.get("listed") is False:
        return NOT_LISTED, f"recorded {info['date']}"
    todo = [n for n in names if not state(d, pn, n)]
    if not todo:
        return "SKIP", "already on disk"

    def save():
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{pn}.json").write_text(json.dumps(info, indent=1, sort_keys=True) + "\n", encoding="utf-8")

    tmp, done, why, wait = d / f"{pn}.part", [], "", 0.0
    d.mkdir(parents=True, exist_ok=True)
    selected = False
    for name in todo:
        for attempt in (1, 2):
            tmp.unlink(missing_ok=True)
            if not selected or attempt == 2:
                a = _ask(browser, {"cmd": "select", "pn": pn})
                if a.get("listed") is False:
                    a = _ask(browser, {"cmd": "select", "pn": pn})  # an empty search is believed the second time
                if a.get("listed") is False:
                    info.update(listed=False, date=datetime.datetime.now(datetime.timezone.utc).date().isoformat())
                    save()
                    return NOT_LISTED, "the part search finds no such part"
                if "error" in a:
                    why = a["error"]
                    continue
                selected = True
            kind = kind_of(name)
            a = _ask(browser, {"cmd": "export", "graph": kind, "ac": None if name.endswith("_default") else "lowest",
                               "dc": dc_of(name), "out": str(tmp)})
            if "error" in a or "none" in a:
                why = a.get("error") or a["none"]
                if "none" in a and name == "temp_rise" and attempt == 2:
                    info.setdefault("not_offered", {})[name] = a["none"]
                    save()
                    done.append("no temp_rise")
                    why = ""
                    break
                continue
            try:
                new = dict(info, listed=True)
                if kind != "temp_rise":
                    new["levels"] = {**info.get("levels", {}), kind: a["levels"]}
                if name == "dc_bias_default":
                    new["default"] = a["shown"]
                got = verify(tmp.read_text(encoding="utf-8-sig"), pn, name, _expected_ac(name, new))
            except (OSError, ValueError) as e:
                why = str(e)
                continue
            info, wait = new, max(wait, a.get("wait", 0.0))
            tmp.replace(d / f"{pn}.{name}.csv")
            save()
            done.append(name + (f" {got[0].ac:g} Vrms" if got[0].ac is not None else ""))
            why = ""
            break
        if why:
            tmp.unlink(missing_ok=True)
            return "FAIL", f"{name}: {why}"
    return "OK", ", ".join(done) + f", {got_status(d, pn)}, graph in {wait:.1f} s"


def got_status(d, pn):
    for f in sorted(d.glob(f"{pn}.*.csv")):
        return parse(f.read_text(encoding="utf-8-sig"))[0].status
    return ""


def fetch(names=(), curves=("dc",), root=ROOT, browser=Browser, pause=PAUSE, out=print, dc=()):
    """Exit code. browser: a class with ask() and close() (tests pass a made-up one).
    dc: voltages for the temp curve in place of 0 V."""
    parts = choose(names, root)
    over = [r.value for _, r in parts if any(not 0 < v <= r.v for v in dc)]
    if over:
        raise ValueError(f"--dc is outside the rated voltage of {', '.join(over)}")
    count, bad, b, stop = {}, 0, None, ""
    for curve in curves:
        wanted = tuple(f"temp_dc{v:g}" for v in dc) if dc and curve == "temp" else CURVES[curve]
        for d, row in parts:
            raw, t = raw_dir(d, root), time.monotonic()
            idle = all(state(raw, row.value, n) for n in wanted) or _info(raw, row.value).get("listed") is False
            try:
                if not idle and b is None:
                    b = browser()
                    a = _ask(b, {"cmd": "open"})
                    if "error" in a:
                        raise Stop(f"the page did not open: {a['error']}")
                status, why = fetch_part(b, raw, row, wanted)
            except Stop as e:
                stop = str(e)
                break
            took = time.monotonic() - t
            out(f"{row.value} | {status} | {why}" + ("" if idle else f" | {took:.0f} s"))
            count[status] = count.get(status, 0) + 1
            bad = bad + 1 if status == "FAIL" else 0
            if bad >= MAX_FAILS:
                stop = f"{bad} parts failed in a row"
            elif took > SLOW:
                stop = f"{row.value} took {took:.0f} s"
            if stop:
                break
            if not idle:
                time.sleep(pause)
        if stop:
            break
    if b is not None:
        b.close()
    if stop:
        out(f"STOPPED: {stop}")
    failed = bool(stop or count.get("FAIL"))
    out(f"{'FAIL' if failed else 'PASS'}: {len(parts)} parts, curves {','.join(curves)}: "
        + (", ".join(f"{n} {k}" for k, n in sorted(count.items())) or "nothing done"))
    return int(failed)


# ---------------------------------------------------------------- reduce

def interpolate(points, x):
    """Linear interpolation in [(x, y)] sorted by x; ValueError outside the data (never extrapolated)."""
    if not points[0][0] <= x <= points[-1][0]:
        raise ValueError(f"{x:g} is outside the data ({points[0][0]:g} to {points[-1][0]:g})")
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return points[-1][1]


def _written(p):
    return float(f"{p[0]:.6g}"), float(f"{p[1]:.5g}")


def worst(kept, raw):
    """(largest interpolation error, index in raw) of the kept points against every raw point."""
    lo, hi = kept[0][0], kept[-1][0]
    return max((abs(interpolate(kept, min(max(x, lo), hi)) - y), i) for i, (x, y) in enumerate(raw))


def thin(raw, targets, limit):
    """The raw points nearest to `targets` plus the ends, then the worst raw point again and again until linear
    interpolation is within `limit` of every raw point. As written (_written)."""
    keep = {0, len(raw) - 1} | {min(range(len(raw)), key=lambda i: (abs(raw[i][0] - t), i)) for t in targets}
    while True:
        kept = [_written(raw[i]) for i in sorted(keep)]
        err, i = worst(kept, raw)
        if err <= limit or i in keep:
            return kept, err
        keep.add(i)


def reduce_curve(c, row):
    """(kept points, error as a fraction of the reference: nominal C, or the largest temperature rise)."""
    lo, hi = c.points[0][0], c.points[-1][0]
    if c.kind == "dc_bias":
        targets, ref = [row.v * k for k in (0, 0.05, *(n / 10 for n in range(1, 11)))], row.c
    elif c.kind == "temp":
        targets, ref = TEMPS, row.c
    else:
        targets, ref = [lo + (hi - lo) * n / 10 for n in range(11)], max(y for _, y in c.points)
    targets = [t for t in targets if lo <= t <= hi]
    kept, err = thin(c.points, targets, MAX_ERROR * ref)
    return kept, err / ref


def reduce(folder, root=ROOT, keep=False):
    """(CSV text, [report lines], [problems]) of one series from its raw directory. keep: a part without any raw file here keeps
    the rows simsurfing.csv already has."""
    raw, rows, lines, problems = raw_dir(folder, root), [], [], []
    top, held, kept_parts = {}, {}, 0
    for r in read(folder) if keep else []:
        held.setdefault(r["value"], []).append(tuple(r[c] for c in COLUMNS))
    for pn, row in sorted(class2(folder).items()):
        if pn in held and not list(raw.glob(f"{pn}.*")):
            rows += held[pn]
            kept_parts += 1
            continue
        info = _info(raw, pn)
        if info.get("listed") is False:
            rows.append((pn, "not_listed", "", "", "", "", NOT_LISTED, info["date"]))
            continue
        found = 0
        biased = sorted((f.name[len(pn) + 1:-4] for f in raw.glob(f"{pn}.temp_dc*.csv")), key=dc_of)
        for name in [n for names in CURVES.values() for n in names] + biased:
            if state(raw, pn, name) != "ok" or (name == "dc_bias_default" and _expected_ac(name, info) == _expected_ac("dc_bias_lowest", info)
                                                and state(raw, pn, "dc_bias_lowest") == "ok"):
                continue
            for c in verify((raw / f"{pn}.{name}.csv").read_text(encoding="utf-8-sig"), pn, name):
                if all(y == 0 for _, y in c.points):  # Murata's export holds zeros only: a gap in their data, not 0 F
                    if name == "dc_bias_lowest":
                        rows.append((pn, "no_data", "", "", "", "", c.status, c.date))
                        found = 1
                    continue
                kept, err = reduce_curve(c, row)
                found += c.kind == "dc_bias"
                if err > top.get(c.kind, (-1,))[0]:
                    top[c.kind] = (err, pn, len(kept))
                if err > MAX_ERROR:
                    problems.append(f"{pn} {name}: interpolation misses the export by {err:.2%}")
                rows += [(pn, c.characteristic, "" if c.temperature is None else f"{c.temperature:g}",
                          "" if c.ac is None else f"{c.ac:g}", f"{x:.6g}", f"{y:.5g}", c.status, c.date) for x, y in kept]
        if not found:
            problems.append(f"{pn}: no DC bias export (run fetch)")
    rows.sort(key=lambda r: (r[0], r[1], float(r[3] or 0), float(r[4] or 0)))
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(COLUMNS)
    w.writerows(rows)
    lines += [f"{Path(folder).name} | {k} | worst interpolation error {e:.2%} ({pn}, {n} points)" for k, (e, pn, n) in sorted(top.items())]
    lines += [f"{Path(folder).name} | {kept_parts} parts keep the rows they had: no export here"] if kept_parts else []
    return buf.getvalue(), lines, problems


# ---------------------------------------------------------------- read, show, check

def read(folder):
    """The rows of a series' simsurfing.csv as dicts ([] when it has none)."""
    return [dict(r) for rows in _rows(folder).values() for r in rows]


def _rows(folder):
    """{part number: its rows, in file order}; read from disk again only when the file changed. Callers do not change the rows."""
    f = Path(folder) / FILE
    if not f.exists():
        return {}
    st = f.stat()
    return _parse(str(f), st.st_mtime_ns, st.st_size)


@functools.lru_cache(maxsize=32)
def _parse(path, mtime, size):
    with open(path, newline="", encoding="utf-8") as h:
        r, out = csv.DictReader(h), {}
        if r.fieldnames != COLUMNS:
            raise ValueError(f"{FILE}: columns must be exactly {COLUMNS}, found {r.fieldnames}")
        for row in r:
            out.setdefault(row["value"], []).append(row)
    return out


def dc_curves(folder, pn):
    """{AC level Vrms: ([(V, F)], status, date)} of one catalog value. ValueError when there is no curve."""
    rows = _rows(folder).get(pn, [])
    if any(r["characteristic"] == "not_listed" for r in rows):
        raise ValueError(f"{pn}: SimSurfing does not list this part ({rows[0]['source_date']}); no typical curve")
    if any(r["characteristic"] == "no_data" for r in rows):
        raise ValueError(f"{pn}: SimSurfing lists this part but exports zeros only ({rows[0]['source_date']}); no typical curve")
    out = {}
    for r in rows:
        if r["characteristic"] == "dc_bias":
            out.setdefault(float(r["ac_vrms"]), ([], r["production_status"], r["source_date"]))[0].append((float(r["x"]), float(r["y"])))
    if not out:
        raise ValueError(f"{pn}: no DC bias curve in {Path(folder).name}/{FILE} (only Murata X7R and X7S parts have one)")
    return dict(sorted(out.items()))


def capacitance_at(folder, pn, volts, ac=None):
    """TYPICAL capacitance (F) of catalog value `pn` at `volts` DC, 25 degC, as a Param with typ only: no tolerance, no
    temperature. ac: Vrms, one of the levels held (default the lowest). ValueError outside the curve."""
    curves = dc_curves(folder, pn)
    level = min(curves) if ac is None else ac
    if level not in curves:
        raise ValueError(f"{pn}: no curve at {level:g} Vrms (has {', '.join(f'{a:g}' for a in curves)})")
    points, status, date = curves[level]
    try:
        c = interpolate(points, volts)
    except ValueError as e:
        raise ValueError(f"{pn} at {volts:g} V DC: {e}") from None
    return Param(typ=c, unit="F", name="Capacitance under DC bias, TYPICAL", symbol="C", kind="electrical", scope="25C",
                 conditions=f"{volts:g} V DC, {level:g} Vrms, 25 degC",
                 cite=f"Murata SimSurfing export {date}, {pn}, c_dcbias_capacitance, 25 degC, {level:g} Vrms",
                 note="Typical curve, not a limit. Tolerance and temperature are not included.",
                 ref=f"{Path(folder).name}[{pn}]:c_dc_bias", review="unreviewed")


def temperature_ratio(folder, pn, temp_c, volts=0.0):
    """TYPICAL capacitance at `temp_c` degC over that at 25 degC (1 = no change), both at `volts` DC and the lowest AC level,
    as a Param with typ only. volts: 0 (every part), or a voltage a curve was fetched at (nothing between them). A ratio, because the curve's farads already hold the low-ripple loss that capacitance_at holds too.
    ValueError outside the curve."""
    dc_curves(folder, pn)  # names the reason when the part has no curves
    held = {}
    for r in _rows(folder).get(pn, []):
        m = re.fullmatch(r"temp(?:_dc([0-9.]+)V)?", r["characteristic"])
        if m:
            held.setdefault(float(m[1] or 0), []).append(r)
    if volts not in held:
        raise ValueError(f"{pn}: no temperature curve at {volts:g} V DC in {Path(folder).name}/{FILE} "
                         f"(has {', '.join(f'{v:g} V' for v in sorted(held)) or 'none'})")
    rows = held[volts]
    points = [(float(r["x"]), float(r["y"])) for r in rows]
    ac, date = rows[0]["ac_vrms"], rows[0]["source_date"]
    try:
        ratio = interpolate(points, temp_c) / interpolate(points, 25.0)
    except ValueError as e:
        raise ValueError(f"{pn} at {temp_c:g} degC: {e}") from None
    return Param(typ=ratio, unit="1", name="Capacitance over that at 25 degC, TYPICAL", kind="electrical", scope="full",
                 conditions=f"{temp_c:g} degC, {volts:g} V DC, {ac} Vrms",
                 cite=f"Murata SimSurfing export {date}, {pn}, c_temp_capacitance, {volts:g} V DC, {ac} Vrms",
                 note="Typical curve, not a limit. It goes with capacitance_at the same DC voltage; at another one the product is an approximation.",
                 ref=f"{Path(folder).name}[{pn}]:c_temp", review="unreviewed")


def temperature_rise(folder, pn, amps, hz):
    """TYPICAL self-heating (degC) of catalog value `pn` at `amps` rms, as a Param with typ only. hz: a frequency a curve was
    exported at, nothing between them. The curve starts near 1 degC; below that a straight line to 0 A, 0 degC, which reads high because the
    rise follows the current squared. ValueError above the curve."""
    held = {}
    for r in read(folder):
        m = re.fullmatch(r"temp_rise_([0-9.]+)(k|M)Hz", r["characteristic"])
        if m and r["value"] == pn:
            held.setdefault(float(m[1]) * {"k": 1e3, "M": 1e6}[m[2]], []).append(r)
    if hz not in held:
        raise ValueError(f"{pn}: no temperature rise curve at {hz:g} Hz in {Path(folder).name}/{FILE} "
                         f"(has {', '.join(f'{v:g} Hz' for v in sorted(held)) or 'none'})")
    points, date = [(0.0, 0.0)] + [(float(r["x"]), float(r["y"])) for r in held[hz]], held[hz][0]["source_date"]
    try:
        rise = interpolate(points, amps)
    except ValueError as e:
        raise ValueError(f"{pn} at {amps:g} Arms: {e}") from None
    return Param(typ=rise, unit="degC", name="Self-heating by ripple current, TYPICAL", kind="electrical", scope="25C",
                 conditions=f"{amps:g} Arms, {hz:g} Hz", cite=f"Murata SimSurfing export {date}, {pn}, temp_rise, {hz:g} Hz",
                 note="Typical curve, not a limit.", ref=f"{Path(folder).name}[{pn}]:temp_rise", review="unreviewed")


def show(pn, volts, temp_c=None, root=ROOT):
    """Lines of the `show` command. pn with or without its package letter."""
    for d in series_dirs(root):
        info = read_toml(d / "component.toml")["part"]
        for value, row in class2(d, info).items():
            if pn.upper() in [value + x for x in ("", info["package_default"], *info["package_alternates"])]:
                out = [f"{value} | {row.capacitance} {row.tolerance} {row.rated_voltage} {row.dielectric}"]
                for ac, (_, status, date) in dc_curves(d, value).items():
                    c = capacitance_at(d, value, volts, ac).typ
                    out.append(f"{volts:g} V DC, {ac:g} Vrms, 25 degC | TYPICAL {c * 1e6:.4g} uF | {c / row.c - 1:+.1%} against nominal")
                if temp_c is not None:
                    try:
                        p, how = temperature_ratio(d, value, temp_c, volts), "curve at this voltage"
                    except ValueError:
                        p, how = temperature_ratio(d, value, temp_c), "approximate: curve taken at 0 V"
                    out.append(f"{p.conditions} | TYPICAL {p.typ - 1:+.1%} against 25 degC, on top of the lowest AC line ({how})")
                return out + [f"source | Murata SimSurfing, exported {date}, {status}; tolerance {'and temperature ' if temp_c is None else ''}not included"]
    raise ValueError(f"{pn}: not an X7R or X7S part of a Murata series in parts/")


def check_folder(folder, info=None):
    """Problems of one series' simsurfing.csv, offline."""
    parts = class2(folder, info)
    if not (Path(folder) / FILE).exists():
        return [f"{FILE}: missing, and the catalog has {len(parts)} X7R or X7S rows"] if parts else []
    try:
        rows = read(folder)
    except ValueError as e:
        return [str(e)]
    out, curves, where = [], {}, {}
    for n, r in enumerate(rows, start=2):
        pn, kind = r["value"], r["characteristic"]
        if pn not in parts:
            out.append(f"{FILE} line {n}: {pn} is not an X7R or X7S row of the catalog")
            continue
        if not r["production_status"] or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", r["source_date"] or ""):
            out.append(f"{FILE} line {n}: {pn} has no production status or no date")
        if kind in ("not_listed", "no_data"):
            where.setdefault(pn, set()).add(kind)
            continue
        if not re.fullmatch(r"dc_bias|temp|temp_dc[0-9.]+V|temp_rise_[0-9.]+[kM]?Hz", kind):
            out.append(f"{FILE} line {n}: characteristic '{kind}'")
            continue
        try:
            x, y = float(r["x"]), float(r["y"])
            ac = None if kind.startswith("temp_rise") else float(r["ac_vrms"])
            if not (math.isfinite(x) and math.isfinite(y)):
                raise ValueError
        except ValueError:
            out.append(f"{FILE} line {n}: {pn} {kind}: not a finite number")
            continue
        where.setdefault(pn, set()).add(kind)
        curves.setdefault((pn, kind, ac), []).append((x, y))
        if kind == "dc_bias" and r["temperature_c"] != "25":
            out.append(f"{FILE} line {n}: {pn}: DC bias curve at '{r['temperature_c']}' degC, not 25")
    for (pn, kind, ac), pts in curves.items():
        label, row = f"{FILE}: {pn} {kind}" + ("" if ac is None else f" {ac:g} Vrms"), parts[pn]
        if len(pts) < 2 or any(a[0] >= b[0] for a, b in zip(pts, pts[1:])):
            out.append(f"{label}: needs two or more points with x increasing")
        if kind == "dc_bias" and (pts[0][0] != 0 or not math.isclose(pts[-1][0], row.v, rel_tol=1e-6)):
            out.append(f"{label}: covers {pts[0][0]:g} to {pts[-1][0]:g} V, rated {row.v:g} V")
        if re.match(r"temp(_dc|$)", kind) and not (pts[0][0] <= -55 and pts[-1][0] >= 125):
            out.append(f"{label}: covers {pts[0][0]:g} to {pts[-1][0]:g} degC, not -55 to 125")
        if kind.startswith("temp_rise"):
            if any(x < 0 or not 0 <= y <= 200 for x, y in pts):
                out.append(f"{label}: a point is outside 0 to 200 degC, or at a negative current")
        elif any(not 0.01 <= y / row.c <= 1.5 for _, y in pts):
            out.append(f"{label}: a point is outside 1 % to 150 % of nominal")
    for pn in parts:
        has = where.get(pn, set())
        if "not_listed" in has and len(has) > 1 or {"no_data", "dc_bias"} <= has:
            out.append(f"{FILE}: {pn} has curves and a row that says it has none")
        elif not has & {"not_listed", "no_data", "dc_bias"}:
            out.append(f"{FILE}: {pn} has neither a DC bias curve nor a recorded reason")
    return out


def _folders(names, root):
    dirs = series_dirs(root)
    unknown = [n for n in names if n not in {d.name for d in dirs}]
    if unknown:
        raise ValueError(f"not a Murata series with X7R or X7S rows: {', '.join(unknown)}")
    return [d for d in dirs if not names or d.name in names]


def main(argv=None, root=ROOT):
    args = list(sys.argv[1:] if argv is None else argv)
    cmd, args = (args[0], args[1:]) if args else ("", [])
    try:
        if cmd == "fetch":
            curves = ["dc"]
            if "--curves" in args:
                i = args.index("--curves")
                curves = args[i + 1].split(",") if i + 1 < len(args) else []
                del args[i:i + 2]
            dc = []
            if "--dc" in args:
                i = args.index("--dc")
                dc = [float(v) for v in args[i + 1].split(",")] if i + 1 < len(args) else []
                del args[i:i + 2]
                curves = curves if "temp" in curves else ["temp"]
            if curves and set(curves) <= set(CURVES) and not any(a.startswith("-") for a in args):
                return fetch(args, curves, root, out=lambda s: print(s, flush=True), dc=dc)
        elif cmd == "reduce":
            bad, keep = 0, "--keep" in args
            for d in _folders([a for a in args if a != "--keep"], root):
                text, lines, problems = reduce(d, root, keep)
                bad += len(problems)
                print("\n".join(lines + [f"{d.name} | FAIL | {p}" for p in problems]))
                if not problems:
                    (d / FILE).write_text(text, encoding="utf-8")
                    print(f"{d.name} | OK | {len(text.splitlines()) - 1} rows, {len(text.encode()) / 1024:.0f} kB")
            print(f"{'FAIL' if bad else 'PASS'}: reduce, {bad} problems")
            return int(bool(bad))
        elif cmd == "show" and len(args) in (2, 3):
            print("\n".join(show(args[0], *map(float, args[1:]), root=root)))
            return 0
        elif cmd == "check":
            dirs, bad = _folders(args, root), 0
            for d in dirs:
                for p in check_folder(d):
                    print(f"{d.name}: {p}")
                    bad += 1
            print(f"{'FAIL' if bad else 'PASS'}: {len(dirs)} series, {sum(len(class2(d)) for d in dirs)} X7R and X7S parts, {bad} problems (C0G rows skipped: no DC bias loss stated)")
            return int(bool(bad))
    except ValueError as e:
        print(f"FAIL: {e}")
        return 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())

"""What changed in AgentEDA for a board since the commit its block sheets were taken from (python -m eda.board updates <folder>).

Compares the committed state of this repository with the commit in the board's locked/blocks.lock, for the board's blocks and for every
part in its parts.lock. Reports only what can matter to the board: ports, sheets, requirements, `[design]` values, analysis code, sections
of a block's README, datasheet rows, footprints, symbols, lifecycle. Review marks, notes, 3D models and formatting do not count.
Changes nothing. eda/board_updates.yml runs it once a week in the board's repository and keeps one GitHub issue.
"""

import json
import re
import subprocess
import tomllib
from pathlib import Path

from . import board, lc
from .part import ROOT, block_parts, find, read_toml


class Old:
    """This repository as it was at a commit, next to HEAD."""

    def __init__(self, sha, root):
        self.sha, self.root = sha, Path(root)
        if not sha or self.git("cat-file", "-e", f"{sha}^{{commit}}") is None:
            raise ValueError(f"commit {sha or '(none)'} of locked/blocks.lock is not in this AgentEDA clone: fetch it, or draw the board again")
        self.changed = set((self.git("diff", "--name-only", "--no-renames", sha, "HEAD") or "").splitlines())

    def git(self, *args):
        r = subprocess.run(["git", *args], cwd=self.root, capture_output=True, text=True, encoding="utf-8")
        return r.stdout if r.returncode == 0 else None

    def pair(self, path):
        """(text then, text now) of a file that changed, else None. A missing file is ''."""
        path = Path(path).relative_to(self.root).as_posix()
        return tuple(self.git("show", f"{c}:{path}") or "" for c in (self.sha, "HEAD")) if path in self.changed else None

    def toml(self, path):
        texts = self.pair(path)
        return tuple(lc._no_marks(tomllib.loads(t)) for t in texts) if texts else ({}, {})


def show(x):
    return json.dumps(x, ensure_ascii=False) if isinstance(x, (dict, list)) else str(x)


def moved(old, new, what, text=show):
    """Lines for the keys of two tables that differ."""
    return [f"{what} `{k}` " + ("added: " + text(new[k]) if k not in old else "removed" if k not in new else f"changed: {text(old[k])} → {text(new[k])}")
            for k in sorted(old.keys() | new.keys()) if old.get(k) != new.get(k)]


def sections(text):
    """{heading: body} of a page."""
    parts = re.split(r"(?m)^## +(.+)$", text)
    return {"Specification and ports": parts[0], **dict(zip(parts[1::2], parts[2::2]))}


def row(r):
    """A datasheet row's numbers and conditions, as printed."""
    nums = ", ".join(f"{k} {show(r[k])}" for k in ("min", "typ", "max", "value") if k in r)
    return " ".join(x for x in (nums, r.get("unit", ""), f"({r['conditions']})" if r.get("conditions") else "") if x) or show(r)


def block_changes(old, d):
    out, name = [], d.name
    if sheets := old.pair(d / f"{name}.kicad_sch"):
        if not all(sheets):
            return ["the block was " + ("removed or renamed" if sheets[0] else "added")]
        then, now = (board.ports(t) for t in sheets)
        out += [f"**port `{p}` {'added' if p in now else 'removed'}: the top sheet has to follow**" for p in sorted(then.keys() ^ now.keys())]
        out += [f"schematic: {x}" for x in board.differences(*sheets)]
    then, now = old.toml(d / "requirements.toml")
    then, now = ({r["id"]: {k: r.get(k) for k in ("statement", "limit", "unit")} for r in t.get("req", [])} for t in (then, now))
    out += [f"requirement `{k}` " + ("added: " + now[k]["statement"] if k not in then else "removed" if k not in now else
            f"changed: {show(then[k]['limit'])} → {show(now[k]['limit'])} {now[k]['unit'] or ''}".rstrip() if then[k]["limit"] != now[k]["limit"] else "reworded")
            for k in sorted(then.keys() | now.keys()) if then.get(k) != now.get(k)]
    then, now = old.toml(d / "topology.toml")
    out += moved(then.get("design", {}), now.get("design", {}), "design value")
    out += moved({k: v.get("mpn") for k, v in then.get("role", {}).items()}, {k: v.get("mpn") for k, v in now.get("role", {}).items()}, "part of role")
    if old.pair(d / "analysis.py"):
        out.append("the analysis code changed: margins can differ")
    if pages := old.pair(d / "README.in.md"):
        then, now = map(sections, pages)
        out += ["its README changed in: " + ", ".join(k for k in {**now, **then} if then.get(k) != now.get(k))]
    return out


def part_changes(old, d):
    then, now = old.toml(d / "component.toml")
    if now and not then or then and not now:
        return ["the part was " + ("added" if now else "removed or renamed")]
    keep = lambda t: {k: {a: v for a, v in r.items() if a not in ("note", "cite", "origin", "name")} for k, r in t.get("param", {}).items()}  # noqa: E731
    out = moved(keep(then), keep(now), "row", row)
    status = lambda t: {k: v for k, v in t.get("part", {}).items() if k in ("mpn", "package", "production_status")}  # noqa: E731
    out += moved(status(then), status(now), "part field")
    pins = lambda t: {str(p.get("number")): {k: v for k, v in p.items() if k in ("name", "type")} for p in t.get("pin", [])}  # noqa: E731
    out += moved(pins(then), pins(now), "pin")
    for f, what in ((f"{d.name}.kicad_mod", "**footprint changed**"), (f"{d.name}.kicad_sym", "symbol changed"), ("calc.py", "part equations changed"),
                    ("catalog.csv", "catalog changed"), ("simsurfing.csv", "capacitance curves changed")):
        if old.pair(d / f):
            out.append(what)
    return out


def lifecycle(old, d):
    """The changelog entries the board does not have yet, and a new revision or state."""
    texts = old.toml(d / "lifecycle.toml")
    last = [(t.get("rev") or [{}])[-1] for t in texts]
    seen = {v for v, *_ in lc.changelog(texts[0].get("rev", []))}
    new = [f"**{v}** ({date}): {text}" for v, date, text in lc.changelog(texts[1].get("rev", [])) if v not in seen]
    then, now = ((f"revision {r['n']}, {r['state']}" if r else "none") for r in last)
    return new + ([f"lifecycle: {then} → {now}"] if then != now else [])


def updates(folder, root=ROOT):
    """(board name, commit then, commit now, {block or part: [lines]})."""
    folder, root = Path(folder).resolve(), Path(root)
    cfg = read_toml(folder / "board.toml")
    old = Old(json.loads((folder / "locked" / "blocks.lock").read_text(encoding="utf-8"))["agenteda"], root)
    found, parts, index = {}, set(), lc.mpn_index(root)
    for name in sorted({b["name"] for b in cfg["block"]}):
        d = root / "blocks" / name
        found[f"Block {name}"] = lifecycle(old, d) + block_changes(old, d)
        if (d / "topology.toml").is_file():
            parts |= {find(p, root)[0] for p in block_parts(read_toml(d / "topology.toml"))}
    for mpn in sorted({e[0] for e in lc.read_lock(folder / "parts.lock")}):
        if d := lc.part_for_mpn(mpn, root, index):
            parts.add(d)
        else:
            found[f"Part {mpn}"] = ["no longer in the library"]
    for d in sorted(parts):
        found[f"Part {d.name}"] = part_changes(old, d) + lifecycle(old, d)
    return cfg.get("name", folder.name), old.sha, (old.git("rev-parse", "HEAD") or "").strip(), {k: v for k, v in found.items() if v}


def report(name, then, now, found):
    """The issue's text."""
    repo = "https://github.com/kb1lqc/AgentEDA"
    out = [f"AgentEDA has changed since the block sheets of {name} were taken from it ([`{then[:7]}`]({repo}/commit/{then}) to "
           f"[`{now[:7]}`]({repo}/commit/{now}), [all changes]({repo}/compare/{then}...{now})). Nothing on the board has been changed.", ""]
    for k, lines in found.items():
        out += [f"### {k}", *(f"- {ln}" for ln in lines[:25]), *([f"- and {len(lines) - 25} more"] if len(lines) > 25 else []), ""]
    return "\n".join([*out, "To take these over, ask Claude in AgentEDA to update this board. It draws the block sheets again and brings the PDF, README and review up to date. "
                      "Your top sheet is not touched; a changed port is listed for you to connect.", ""])


def run(folder, root=ROOT):
    """Write out/board/<name>-updates.md, or remove it when there is nothing to report. Returns the count and the text."""
    name, then, now, found = updates(folder, root)
    out = Path(root) / "out" / "board" / f"{name}-updates.md"
    out.unlink(missing_ok=True)
    text = report(name, then, now, found) if found else ""
    if found:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
    return name, len(found), text

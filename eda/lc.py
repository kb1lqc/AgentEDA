"""Lifecycle of parts and blocks, in the style of Altium Concord Pro: revisions, states, guarded transitions.

An item is a part (parts/<Mfr>/<Dir>, a family included) or a block (blocks/<Block>). Its lifecycle.toml lists
revisions; each has `n`, `hash` (content_hash when it entered its current state), `state` and a history of
{from, to, who, date, reason}. A part revision may also record `datasheet_sha256` (eda.lc dscheck).

States: Draft -> InReview -> Released -> Deprecated -> Obsolete (TRANSITIONS). A Released, Deprecated or Obsolete
revision is frozen: when its hash no longer matches the content, `status` fails (CI runs it). The way out is
`revise`, which opens revision N+1 in Draft. Review marks and lifecycle.toml are not content, so marking rows
never breaks a release.

A block also has a version, <revision>.<change>, such as 2.3: the third design change within revision 2. Every change of a block's content
gets one line of changelog (`change`), and `status` fails while one is missing. The block's README shows the version and the changelog; a board
records the versions it uses. A frozen revision takes no change: `revise` first, which starts N.0.

Rollup: an item's effective state is no higher than the lowest state of the parts it uses (RANK; Deprecated and
Obsolete rank below Draft). A block uses the parts its topology.toml names; a board the parts in its parts.lock and
the blocks in its board.toml.

    python -m eda.lc status [<item> ...]              states, effective states, frozen-hash check (exit 1 on a break)
    python -m eda.lc promote <item> <State> [--who <login>] [--reason <text>]    the engineer only
    python -m eda.lc revise <item> [--who <login>] [--reason <text>]
    python -m eda.lc change <Block> --text "<what changed and why>"    the next version of a Draft or InReview block
    python -m eda.lc change <Block> --amend [--text "<text>"]           same version: more of the change just recorded, or a note reworded
    python -m eda.lc where-used <item>
    python -m eda.lc board <Board>                    effective state and the items holding it down
    python -m eda.lc dscheck <item> <pdf>             a changed datasheet opens a new Draft revision

An item is a part's directory name (or Mfr/Dir, or a variant Value) or a block name. who: --who, else $AGENTEDA_WHO.
"""

import datetime
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

from .part import ROOT, block_parts, file_hash, find, part_dirs, read_toml

STATES = ("Draft", "InReview", "Released", "Deprecated", "Obsolete")
RANK = {"Obsolete": 0, "Deprecated": 1, "Draft": 2, "InReview": 3, "Released": 4}
FROZEN = ("Released", "Deprecated", "Obsolete")
# (from, to): needs a reason. InReview -> Draft sends a revision back (dscheck uses it when the datasheet changes).
TRANSITIONS = {("Draft", "InReview"): False, ("InReview", "Draft"): True, ("InReview", "Released"): False,
               ("Released", "Deprecated"): True, ("Deprecated", "Obsolete"): True}


# ---------------------------------------------------------------- items and content

class Item:
    """A part or block directory and its lifecycle.toml."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self.kind = "block" if self.folder.parent.name == "blocks" else "part"
        self.name = self.folder.name
        self.file = self.folder / "lifecycle.toml"

    def revs(self):
        return read_toml(self.file).get("rev", []) if self.file.exists() else []

    def latest(self):
        revs = self.revs()
        return revs[-1] if revs else None

    def state(self):
        return self.latest()["state"] if self.latest() else "Draft"


def item(name, root=ROOT):
    """Item for a block name, a part name (eda.part.find) or a directory."""
    if (Path(root) / "blocks" / name).is_dir():
        return Item(Path(root) / "blocks" / name)
    return Item(find(name, root)[0])


def _no_marks(x):
    """A parsed TOML value without `reviewed` keys, and without the [pins] / [footprint] tables that hold only a mark."""
    if isinstance(x, dict):
        return {k: _no_marks(v) for k, v in x.items()
                if k != "reviewed" and not (k in ("pins", "footprint") and isinstance(v, dict) and set(v) <= {"reviewed"})}
    if isinstance(x, list):
        return [_no_marks(v) for v in x]
    return x


def content_hash(it):
    """SHA-256 over an item's canonical content. Part: component.toml and variants.toml without marks, plus the
    bytes of its symbol, footprint, STEP, catalog.csv, simsurfing.csv and calc.py. Block: requirements.toml without marks, plus the
    bytes of topology.toml, equations.py, analysis.py and <Block>.kicad_sch."""
    d = it.folder
    if it.kind == "part":
        info = read_toml(d / "component.toml").get("part", {})
        tomls = {n: _no_marks(read_toml(d / n)) for n in ("component.toml", "variants.toml") if (d / n).exists()}
        names = [info.get("kicad_symbol"), info.get("kicad_footprint"), info.get("step"), info.get("catalog"), "calc.py",
                 "simsurfing.csv"]
    else:
        tomls = {"requirements.toml": _no_marks(read_toml(d / "requirements.toml"))} \
            if (d / "requirements.toml").exists() else {}
        names = ["topology.toml", "equations.py", "analysis.py", f"{it.name}.kicad_sch"]
    files = {n: file_hash(d / n) for n in names if n and (d / n).is_file()}
    blob = json.dumps({"toml": tomls, "files": files}, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(blob.encode()).hexdigest()


def _q(s):
    return json.dumps(str(s), ensure_ascii=False)


def write(it, revs):
    """Write lifecycle.toml from a list of revision dicts."""
    out = [f"# Lifecycle of {it.name} (python -m eda.lc). Edited only by eda.lc; promote is the engineer's.", ""]
    for r in revs:
        out += ["[[rev]]", f"n = {r['n']}", f"hash = {_q(r['hash'])}", f"state = {_q(r['state'])}"]
        if r.get("datasheet_sha256"):
            out.append(f"datasheet_sha256 = {_q(r['datasheet_sha256'])}")
        out.append("")
        for h in r.get("history", []):
            out += ["[[rev.history]]"] + [f"{k} = {_q(h[k])}" for k in ("from", "to", "who", "date", "reason")] + [""]
        for c in r.get("change", []):
            out += ["[[rev.change]]", f"n = {c['n']}", *(f"{k} = {_q(c[k])}" for k in ("date", "text", "hash") if c.get(k)), ""]
    it.file.write_text("\n".join(out), encoding="utf-8")


def _entry(frm, to, who, reason):
    return {"from": frm, "to": to, "who": who, "date": datetime.date.today().isoformat(), "reason": reason}


def start(it, who="eda.lc", reason="new item"):
    """Create lifecycle.toml with revision 1 in Draft (no-op when it exists)."""
    if not it.file.exists():
        write(it, [{"n": 1, "hash": content_hash(it), "state": "Draft", "history": [_entry("", "Draft", who, reason)]}])


def changelog(revs):
    """[(version, date, text)] of a block's revisions, newest first."""
    return [(f"{r['n']}.{c['n']}", c["date"], c["text"]) for r in reversed(revs) for c in reversed(r.get("change", []))]


def version(it):
    """'2.3' for a block with a changelog, else its revision number."""
    log = changelog(it.revs())
    return log[0][0] if log else str(it.latest()["n"]) if it.latest() else "-"


def unlogged(it):
    """Why a block's changelog is behind its design ([] when it is not, or while the block has no sheet yet)."""
    if it.kind != "block" or not (it.folder / f"{it.name}.kicad_sch").is_file() or not it.latest() or it.state() in FROZEN:
        return []
    log = it.latest().get("change", [])
    return [] if log and log[-1].get("hash") == content_hash(it) else \
        [f"{it.name} {version(it)}: the design changed and its changelog does not say how: python -m eda.lc change {it.name}"]


def change(it, text, amend=False):
    """Record a design change of a block; returns problems."""
    if it.kind != "block" or not it.latest():
        return [f"{it.name} is not a block with a lifecycle.toml"]
    if it.state() in FROZEN:
        return [f"{it.name} rev {it.latest()['n']} is {it.state()}: python -m eda.lc revise {it.name} first"]
    revs, sha = it.revs(), content_hash(it)
    log = revs[-1].setdefault("change", [])
    if amend and not log:
        return [f"{it.name} has no change to amend"]
    if not amend and len(text.split()) < 3:
        return ["give --text: what changed and why, in a line a user of the block understands"]
    if not amend and log and log[-1].get("hash") == sha:
        return [f"{it.name} {version(it)}: nothing has changed since; --amend rewords its text"]
    if amend:
        log[-1] |= {"hash": sha} | ({"text": text} if text else {})
    else:
        log.append({"n": log[-1]["n"] + 1 if log else 0, "date": datetime.date.today().isoformat(), "text": text, "hash": sha})
    write(it, revs)
    return []


# ---------------------------------------------------------------- uses and rollup

def mpn_index(root=ROOT):
    """{MPN: part directory} for every plain part, variant and alternate (series PNs go through eda.series.decode)."""
    from .part import variants_of
    out = {}
    for d in part_dirs(root):
        info = read_toml(d / "component.toml").get("part", {})
        for v in [info, *variants_of(d).values()]:
            for mpn in [v.get("mpn"), *v.get("alternates", [])]:
                if mpn:
                    out[mpn] = d
    return out


def part_for_mpn(mpn, root=ROOT, index=None):
    """The part directory an MPN belongs to, or None."""
    from . import series
    index = mpn_index(root) if index is None else index
    if mpn in index:
        return index[mpn]
    try:
        return series.decode(mpn, root).folder
    except ValueError:
        return None


def lock_entries(board, root=ROOT):
    """[(mpn, rev, sheet path, reference)] of boards/<Board>/parts.lock (lines '<MPN>@<rev> <sheet> <ref>')."""
    return read_lock(Path(root) / "boards" / board / "parts.lock")


def read_lock(f):
    """[(mpn, rev, sheet path, reference)] of a parts.lock. An MPN can hold a space (PTS810SJK250SMTR LFS)."""
    out = []
    for line in f.read_text(encoding="utf-8").splitlines() if f.exists() else []:
        if line.strip() and not line.startswith("#"):
            pin, sheet, ref = line.rsplit(maxsplit=2)
            mpn, _, rev = pin.rpartition("@")
            out.append((mpn, rev, sheet, ref))
    return out


def uses(it, root=ROOT):
    """Items an item uses: a block's parts, and the [external] parts its analysis reads. (Parts use nothing.)"""
    if it.kind != "block" or not (it.folder / "topology.toml").exists():
        return []
    return sorted({find(n, root)[0] for n in block_parts(read_toml(it.folder / "topology.toml"))})


def effective(it, root=ROOT):
    """(effective state, [items holding it down]) of a part or block."""
    used = [Item(d) for d in uses(it, root)]
    low = min([it.state()] + [u.state() for u in used], key=RANK.get)
    return low, [u.name for u in used if u.state() == low and low != it.state()]


def board_state(board, root=ROOT):
    """(effective state, [(item, state)] holding it down, problems) of boards/<Board>."""
    index, items, problems = mpn_index(root), {}, []
    for mpn, rev, sheet, ref in lock_entries(board, root):
        d = part_for_mpn(mpn, root, index)
        if d is None:
            problems.append(f"{ref} ({sheet}): {mpn} is not in the library")
        else:
            items[d] = Item(d)
    cfg = Path(root) / "boards" / board / "board.toml"
    for b in read_toml(cfg).get("block", []) if cfg.exists() else []:
        it = Item(Path(root) / "blocks" / b["name"])
        items[it.folder] = it
        items.update({d: Item(d) for d in uses(it, root)})
    if not items:
        return None, [], problems + [f"boards/{board}: no parts.lock entries or blocks"]
    low = min((i.state() for i in items.values()), key=RANK.get)
    return low, sorted((i.name, i.state()) for i in items.values() if i.state() == low), problems


def where_used(it, root=ROOT):
    """['block <B>' | 'board <X> <sheet> <ref> (<MPN>@<rev>)'] for a part; ['board <X>'] for a block."""
    out, index = [], mpn_index(root)
    for b in sorted((Path(root) / "blocks").glob("*/topology.toml")):
        if it.kind == "part" and it.folder in uses(Item(b.parent), root):
            out.append(f"block {b.parent.name}")
    for board in sorted(p.name for p in (Path(root) / "boards").glob("*") if p.is_dir()):
        if it.kind == "part":
            out += [f"board {board} {sheet} {ref} ({mpn}@{rev})" for mpn, rev, sheet, ref in lock_entries(board, root)
                    if part_for_mpn(mpn, root, index) == it.folder]
        else:
            cfg = Path(root) / "boards" / board / "board.toml"
            if any(b["name"] == it.name for b in (read_toml(cfg).get("block", []) if cfg.exists() else [])):
                out.append(f"board {board}")
    return out


# ---------------------------------------------------------------- guards

def _used_refs(root=ROOT):
    """Refs of every row a block analysis reads (eda.report.evaluate over every block)."""
    blocks = sorted(p.parent for p in (Path(root) / "blocks").glob("*/analysis.py"))
    if not blocks:
        return set()
    from . import report
    return {ref for b in blocks for r in report.evaluate(b, root) for ref in r["reads"]}


def _block_tests(it):
    tests = sorted(it.folder.glob("test_*.py"))
    if not tests:
        return [f"{it.name}: no test_*.py"]
    p = subprocess.run([sys.executable, "-m", "pytest", "-q", *map(str, tests)], cwd=ROOT, capture_output=True,
                       text=True)
    return [] if p.returncode == 0 else [f"{it.name}: block tests fail: {p.stdout.strip().splitlines()[-1]}"]


def guard(it, to, root=ROOT):
    """Problems that block the move of an item's latest revision to state `to` ([] = allowed)."""
    from .check import check_folder
    from .kicad import DIFF, land_check, pin_problems
    from .part import review_rows
    frm = it.state()
    if (frm, to) not in TRANSITIONS:
        return [f"{frm} -> {to} is not a transition ({', '.join(f'{a}->{b}' for a, b in TRANSITIONS)})"]
    out = []
    if it.kind == "part":
        data = read_toml(it.folder / "component.toml")
        if to == "InReview":
            out += [f"eda.check: {p}" for p in check_folder(it.folder)]
            out += pin_problems(it.folder, data["part"], data.get("pin", []))
            state, why = land_check(it.folder, data)
            out += [f"footprint land check DIFF: {w}" for w in why] if state == DIFF else []
        elif to == "Released":
            rows = review_rows(it.folder)
            out += [f"{k} not reviewed ({rows[k]['state']})" for k in ("pins", "footprint") if rows[k]["state"] != "reviewed"]
            mine = {r for r in _used_refs(root) if r.split(":")[0].split("[")[0] == it.name}
            for ref in sorted(mine):
                key = ref.split(":", 1)[1]
                state = rows[key]["state"] if key in rows else "unreviewed (catalog.csv row: no mark covers it)"
                if state != "reviewed":
                    out.append(f"{ref} is used by a block analysis and is {state}")
            if not data["part"].get("datasheet_rev"):
                out.append("[part] datasheet_rev is not recorded")
    else:
        if to in ("InReview", "Released"):
            from . import roles
            out += [f"eda.roles: {p}" for p in roles.check(it.folder, root)[1]] + _block_tests(it)
        if to == "Released":
            from .part import mark_state, row_hash
            from .report import is_check
            for r in read_toml(it.folder / "requirements.toml").get("req", []):
                if not is_check(r) and mark_state(r.get("reviewed"), row_hash(r)) != "reviewed":
                    out.append(f"requirement {r.get('id')} not reviewed")
            from . import breakpoints, second
            out += breakpoints.release_problems(it.folder, root)
            out += [f"second analysis: {p}" for p in second.problems(it.name, root)]
            out += [f"part {u.name} is {u.state()}, not Released" for u in map(Item, uses(it, root))
                    if u.state() != "Released"]
    return out


# ---------------------------------------------------------------- commands

def frozen_breaks(items):
    """['<item> rev N (<state>): content changed since its hash'] for every frozen revision that no longer matches."""
    return [f"{it.name} rev {it.latest()['n']} ({it.state()}): content changed since it was {it.state()}; "
            f"run python -m eda.lc revise {it.name}" for it in items
            if it.latest() and it.state() in FROZEN and it.latest()["hash"] != content_hash(it)]


def all_items(root=ROOT):
    return [Item(d) for d in part_dirs(root)] + [Item(p.parent) for p in sorted((Path(root) / "blocks").glob("*/topology.toml"))]


def cmd_status(names, root=ROOT):
    items = [item(n, root) for n in names] if names else all_items(root)
    missing = [it.name for it in items if not it.file.exists()]
    for it in items:
        eff, down = effective(it, root)
        rev = it.latest()["n"] if it.latest() else "-"
        held = f" (held by {', '.join(down)})" if eff != it.state() else ""
        print(f"{it.kind} {it.name} | rev {rev} | {it.state()} | effective {eff}{held}")
    breaks = frozen_breaks(items)
    for m in missing:
        print(f"FAIL: {m} has no lifecycle.toml")
    behind = [p for it in items for p in unlogged(it)]
    for b in breaks + behind:
        print(f"FAIL: {b}")
    bad = len(breaks) + len(missing) + len(behind)
    print(f"{'FAIL' if bad else 'PASS'}: {len(items)} items, {len(breaks)} frozen revisions changed, "
          f"{len(missing)} without lifecycle.toml" + (f", {len(behind)} changelogs behind" if behind else ""))
    return 1 if bad else 0


def _who_reason(args):
    get = lambda flag: args[args.index(flag) + 1] if flag in args and args.index(flag) + 1 < len(args) else ""
    return get("--who") or os.environ.get("AGENTEDA_WHO", ""), get("--reason")


def move(it, to, who, reason, root=ROOT):
    """Apply a transition after its guard; returns problems ([] = done)."""
    needs_reason = TRANSITIONS.get((it.state(), to))
    problems = guard(it, to, root)
    if not who or " " in who:
        problems.append("give --who <login> (or set AGENTEDA_WHO)")
    if needs_reason and not reason.strip():
        problems.append(f"{it.state()} -> {to} needs --reason")
    if problems:
        return problems
    revs = it.revs()
    revs[-1]["history"] = revs[-1].get("history", []) + [_entry(revs[-1]["state"], to, who, reason)]
    revs[-1]["state"], revs[-1]["hash"] = to, content_hash(it)
    write(it, revs)
    return []


def revise(it, who, reason):
    """Open revision N+1 in Draft after a frozen one; returns problems."""
    if it.state() not in FROZEN:
        return [f"{it.name} rev {it.latest()['n'] if it.latest() else '-'} is {it.state()}; only a "
                f"{'/'.join(FROZEN)} revision is revised (edit a Draft in place)"]
    if not who or " " in who:
        return ["give --who <login> (or set AGENTEDA_WHO)"]
    revs = it.revs()
    first = [{"n": 0, "date": datetime.date.today().isoformat(), "text": reason or f"Revision after {version(it)}.", "hash": content_hash(it)}]
    revs.append({"n": revs[-1]["n"] + 1, "hash": content_hash(it), "state": "Draft", "change": first if it.kind == "block" else [],
                 "datasheet_sha256": revs[-1].get("datasheet_sha256", ""),
                 "history": [_entry("", "Draft", who, reason or f"revision after rev {revs[-1]['n']}")]})
    write(it, revs)
    return []


def dscheck(it, pdf, who="eda.lc"):
    """Compare a datasheet PDF with the one recorded in the latest revision. First sight: record it. Changed: a Draft
    records the new file, an InReview revision goes back to Draft, a frozen one gets a new Draft revision.
    Returns the message."""
    sha = file_hash(pdf)
    if not sha:
        return f"FAIL: {pdf} not found"
    start(it)
    revs = it.revs()
    rev = revs[-1]
    old = rev.get("datasheet_sha256", "")
    if old == sha:
        return f"PASS: {it.name} rev {rev['n']}: datasheet unchanged ({sha[:12]})"
    if not old:
        rev["datasheet_sha256"] = sha
        write(it, revs)
        return f"PASS: {it.name} rev {rev['n']}: datasheet recorded ({sha[:12]})"
    why = f"datasheet changed: {old[:12]} -> {sha[:12]}"
    if rev["state"] in FROZEN:
        problems = revise(it, who, why)
        if problems:
            return "FAIL: " + problems[0]
        revs = it.revs()
    elif rev["state"] == "InReview":
        rev["history"].append(_entry("InReview", "Draft", who, why))
        rev["state"] = "Draft"
    else:
        rev["history"].append(_entry("Draft", "Draft", who, why))
    revs[-1]["datasheet_sha256"] = sha
    write(it, revs)
    return f"CHANGED: {it.name} now rev {revs[-1]['n']} Draft ({why}); review the cited rows again"


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    cmd, rest = (args[0], args[1:]) if args else ("", [])
    who, reason = _who_reason(rest)
    names = [a for i, a in enumerate(rest) if not a.startswith("--") and (i == 0 or rest[i - 1] not in ("--who", "--reason", "--text"))]
    if cmd == "status":
        return cmd_status(names)
    if cmd == "promote" and len(names) == 2 and names[1] in STATES:
        problems = move(item(names[0]), names[1], who, reason)
        print("\n".join(f"  {p}" for p in problems))
        print(f"FAIL: {names[0]} not moved to {names[1]}" if problems else f"PASS: {names[0]} is {names[1]}")
        return 1 if problems else 0
    if cmd == "revise" and len(names) == 1:
        problems = revise(item(names[0]), who, reason)
        print("\n".join(problems) or f"PASS: {names[0]} rev {item(names[0]).latest()['n']} opened in Draft")
        return 1 if problems else 0
    if cmd == "change" and len(names) == 1:
        text = rest[rest.index("--text") + 1] if "--text" in rest[:-1] else ""
        problems = change(item(names[0]), text, "--amend" in rest)
        print("\n".join(problems) or f"PASS: {names[0]} is version {version(item(names[0]))}")
        return 1 if problems else 0
    if cmd == "where-used" and len(names) == 1:
        found = where_used(item(names[0]))
        print("\n".join(found + [f"{len(found)} uses of {names[0]}"]))
        return 0
    if cmd == "board" and len(names) == 1:
        state, down, problems = board_state(names[0])
        print("\n".join([f"  {p}" for p in problems] + [f"  {n}: {s}" for n, s in down]))
        print(f"{'FAIL' if problems or state is None else 'PASS'}: board {names[0]} effective state {state}")
        return 1 if problems or state is None else 0
    if cmd == "dscheck" and len(names) == 2:
        msg = dscheck(item(names[0]), names[1])
        print(msg)
        return 1 if msg.startswith("FAIL") else 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())

"""Build a block: run every step a script can do, in order, and name the first one that is left to a person or an agent.

    python -m eda.block <Block>     one line per step; stops at the first that is not done. DONE only when all are

Steps: requirements, topology (eda.roles), analysis (eda.report), coverage (eda.coverage), every fitted part counted (eda.counted), breaking points (eda.breakpoints), the second analysis (eda.second), schematic (eda.netcheck on its netlist, when
kicad-cli is here), figures, the README and ANALYSIS drafts, the independent design review (eda.peer), the changelog (eda.lc change), the pages with what is left to write
in them, and the independent page review. An unmet requirement stops the run unless the engineer has it on the `# KNOWN FAILS:` line of requirements.toml. Breaking points, figures, drafts, pages and briefs are written by the run itself; nothing else is. Run it again after each step: a
block is not finished, and not reported as finished, before it prints DONE. The engineer's review marks, and their answers to the breaking points, are a separate step after that.
"""

import re
import subprocess
import sys
import tempfile
from pathlib import Path
from shutil import which

from . import breakpoints, coverage, figures, lc, netcheck, peer, readme, report, roles, second
from .part import ROOT


def requirements(d, root):
    f = d / "requirements.toml"
    return [] if f.is_file() and report.requirements(d, root) else ["agree requirements.toml with the engineer: /grill-block"]


def topology(d, root):
    return roles.check(d, root)[1] if (d / "topology.toml").is_file() else ["write topology.toml: roles, [[connect]], [design], [basis]"]


def known_fails(d):
    """The ids on the `# KNOWN FAILS:` line of requirements.toml, up to the first full stop or bracket."""
    m = re.search(r"^# KNOWN FAILS:([^.(]*)", (Path(d) / "requirements.toml").read_text(encoding="utf-8"), re.M)
    return set(re.findall(r"[A-Z0-9-]+", m[1])) if m else set()


def analysis(d, root):
    if not (d / "analysis.py").is_file():
        return ["write analysis.py, one req_<id> per requirement (docs/BLOCK_ANALYSIS.md)"]
    known = known_fails(d)
    bad = [f"{r['id']} is not met: change the design, or ask the engineer" for r in report.evaluate(d, root) if r["margin"].min < 0 and r["id"] not in known]
    return bad + ([] if (d / f"test_{d.name}.py").is_file() else [f"write test_{d.name}.py"])


def rows(d, root):
    lines, unknown = coverage.coverage(d, root)
    return [f"OPEN {r['value']}:{r['key']}: a question for the engineer" for r in lines if r["status"] == "OPEN"] + \
        [f"[coverage] {k} names no limiting row" for k in unknown]


def counted_step(d, root):
    """Every fitted R and C that affects a result is counted (eda.counted); an exception only by the engineer's word in [counted]."""
    from . import counted
    findings = counted.check(d, root)[1]
    return [f"{f}: count it, or ask the engineer (docs/BLOCK_ANALYSIS.md)" for f in findings]


def breaking(d, root):
    """The edges of every assumption, and what the ports promise and need. The open questions are the engineer's, after DONE."""
    if not (d / "contract.toml").is_file():
        return ["write contract.toml: what each port gives and needs, by [design] key (eda.contract)"]
    breakpoints.update(d, root)
    return breakpoints.problems(d, root)


def second_analysis(d, root):
    bad = second.problems(d.name, root)
    if bad and not (d / "second.toml").is_file():
        second.brief(d.name, root)
        bad.append(f"give out/second/{d.name}/TASK.md to a fresh agent and nothing else, then eda.second compare")
    return bad


def schematic(d, root):
    sheet = d / f"{d.name}.kicad_sch"
    if not sheet.is_file():
        return ["draw the schematic (schematic-style): group boxes and engineering notes included"]
    if not which("kicad-cli"):
        return []
    with tempfile.TemporaryDirectory() as tmp:
        net = Path(tmp) / f"{d.name}.net"
        subprocess.run(["kicad-cli", "sch", "export", "netlist", "--format", "kicadsexpr", str(sheet), "-o", str(net)], check=True, capture_output=True)
        return netcheck.check(net, root)[0]


def pictures(d, root):
    if not (d / "figures" / "figures.toml").is_file():
        return ["name the circuits in figures/figures.toml, by function (block-readme). Group boxes: "
                + ", ".join(figures.boxes((d / f"{d.name}.kicad_sch").read_text(encoding="utf-8")))]
    if any(p.startswith(f"{d.name}") for p in figures.stale(root)[1]):
        return ["eda.figures failed"] if figures.main([d.name]) else []
    return []


def drafts(d, root):
    if not all((d / f).is_file() for f in ("README.in.md", "ANALYSIS.in.md")):
        readme.main(["new", d.name], root)
    return []


def pages(d, root):
    left = [f"{k} | {t}" for k, t in readme.todo(d) if k != "TYPED"]
    if left:
        return left
    try:
        for out, text in readme.render(d, root).items():
            out.write_text(text, encoding="utf-8")
    except ValueError as e:
        return str(e).splitlines()
    return []


def changelog(d, root):
    return lc.unlogged(lc.Item(d))


def review(scope):
    def step(d, root):
        bad = [p for p in peer.problems(d) if f"independent {scope} review" in p]
        if bad:
            peer.main(["brief", d.name, scope], root)
            bad.append(f"give out/peer/{d.name}-{scope}.md to a fresh agent, fix what it finds, then eda.peer record")
        return bad
    return step


STEPS = (("requirements", requirements), ("topology", topology), ("analysis", analysis), ("coverage", rows), ("counted", counted_step), ("breaking points", breaking), ("second analysis", second_analysis),
         ("schematic", schematic),
         ("figures", pictures), ("drafts", drafts), ("design review", review("design")), ("changelog", changelog), ("pages", pages), ("page review", review("page")))


def run(d, root=ROOT):
    """(steps passed, name of the first step left or None, what it needs)."""
    for n, (name, step) in enumerate(STEPS):
        if left := step(d, root):
            return n, name, left
    return len(STEPS), None, []


def main(argv=None, root=ROOT):
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1 or args[0].startswith("-"):
        print(__doc__)
        return 2
    d = Path(root) / "blocks" / args[0]
    n, name, left = run(d, root)
    print("\n".join([*(f"ok | {s}" for s, _ in STEPS[:n]), *(f"{name} | {t}" for t in left)]))
    print(f"NEXT: {d.name}: {name}, {n} of {len(STEPS)} steps done" if name else f"DONE: {d.name}, {n} of {n} steps; the engineer's review marks and {sum(st in breakpoints.OPEN for *_, st in breakpoints.states(d))} breaking points (/challenge) come next")
    return int(bool(name))


if __name__ == "__main__":
    sys.exit(main())

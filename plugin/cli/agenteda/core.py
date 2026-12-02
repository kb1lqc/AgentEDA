"""Shared plumbing for the agenteda CLI: workspace discovery, the output contract, logs, running repo tools.

Output contract (docs/plan.md C2; tested in tests/test_contract.py), for every command:
- one verdict line: `agenteda <cmd>: OK|BROKEN · <label line> · <counts>`;
- at most 5 findings (`  - ...`), then `  (+N more: --json)` when there are more;
- a log path (`log: <path>`), the full tool output;
- `--json`: one object with `schema = "agenteda.<cmd>/<n>"`, verdict, broken, label, counts, findings, log;
- exit code: 0 not broken, 1 broken, 2 usage error. A label below REVIEWED is not broken.
Stdlib only.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

SCHEMA_VERSION = 1
MAX_FINDINGS = 5
EXIT_OK, EXIT_BROKEN, EXIT_USAGE = 0, 1, 2


class Usage(Exception):
    """A usage error: exit 2 with the message and the next command to run."""


# ---------------------------------------------------------------- workspace

def git(root, *args):
    r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True,
                       env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")})
    return r.stdout.strip() if r.returncode == 0 else ""


def repo_root(start=None):
    """The git top level of start (default cwd), or None."""
    top = git(Path(start or os.getcwd()), "rev-parse", "--show-toplevel")
    return Path(top) if top else None


def kind_of(root):
    """'parts', 'blocks' or None, from the repo's files (not its name)."""
    if root is None:
        return None
    if (root / "lib" / "check.py").is_file() and (root / "components").is_dir():
        return "parts"
    if (root / "analysis" / "_zl.py").is_file() and (root / "blocks").is_dir():
        return "blocks"
    return None


def parts_for_blocks(blocks_root):
    """The library checkout a Blocks repo reads: $AGENTEDA_PARTS, else ../AgentEDA-Parts (analysis/_zl.py)."""
    env = os.environ.get("AGENTEDA_PARTS")
    return Path(env).resolve() if env else (Path(blocks_root).resolve().parent / "AgentEDA-Parts")


def parts_version(blocks_root):
    m = re.search(r'^PARTS_VERSION = "([^"]+)"', (Path(blocks_root) / "analysis/_zl.py").read_text(), re.M)
    return m[1] if m else None


class Workspace:
    """The repo the command runs in (cwd or --repo), its kind, and the library it reads."""

    def __init__(self, repo=None):
        self.root = repo_root(repo)
        self.kind = kind_of(self.root)
        if self.kind is None:
            raise Usage("not inside an AgentEDA-Parts or AgentEDA-Blocks checkout; cd into one or pass --repo <path>")
        self.parts = self.root if self.kind == "parts" else parts_for_blocks(self.root)
        self.state = Path(git(self.root, "rev-parse", "--path-format=absolute", "--git-common-dir")) / "agenteda"
        self.state.mkdir(parents=True, exist_ok=True)

    @property
    def name(self):
        return {"parts": "AgentEDA-Parts", "blocks": "AgentEDA-Blocks"}[self.kind]


def python():
    """The interpreter for repo tools: $AGENTEDA_PYTHON, else python3.12 (CI's), else this one."""
    return os.environ.get("AGENTEDA_PYTHON") or shutil.which("python3.12") or sys.executable


# ---------------------------------------------------------------- logs and tools

def log_path(ws, cmd):
    d = ws.state / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{cmd.replace(' ', '-')}-{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}.log"


def run_tool(ws, argv, log, cwd=None, env=None, timeout=None):
    """Run argv (a repo tool) with output to log (appended). Returns (exit code, output text)."""
    e = {**os.environ, **(env or {})}
    try:
        r = subprocess.run(argv, cwd=str(cwd or ws.root), capture_output=True, text=True, env=e, timeout=timeout)
        out, rc = r.stdout + r.stderr, r.returncode
    except subprocess.TimeoutExpired as x:
        out, rc = f"{(x.stdout or b'')!s}\nTIMEOUT after {timeout} s", 124
    except FileNotFoundError as x:
        out, rc = f"cannot run {argv[0]}: {x}", 127
    with open(log, "a", encoding="utf-8") as f:
        f.write(f"$ {' '.join(map(str, argv))}  (cwd {cwd or ws.root}, exit {rc})\n{out}\n")
    return rc, out


def py_json(ws, root, code, log, *args):
    """Run python code with root on sys.path (cwd root); it prints one JSON document. Returns (rc, obj or None)."""
    rc, out = run_tool(ws, [python(), "-c", code, *map(str, args)], log, cwd=root)
    try:
        return rc, json.loads(out[out.index("\n@@JSON@@\n") + 10:] if "\n@@JSON@@\n" in out else out)
    except ValueError:
        return rc, None


# ---------------------------------------------------------------- the contract

class Result:
    """What a command reports. broken decides the exit code; label is the label line (or None)."""

    def __init__(self, cmd, schema_name=None):
        self.cmd, self.schema = cmd, f"agenteda.{schema_name or cmd.replace(' ', '.')}/{SCHEMA_VERSION}"
        self.broken, self.label, self.counts, self.findings, self.log, self.data = False, None, {}, [], None, {}
        self.next = None  # the next command to run, printed after the findings (scripts fail closed with a next step)

    def verdict(self):
        parts = [f"agenteda {self.cmd}: {'BROKEN' if self.broken else 'OK'}"]
        if self.label:
            parts.append(self.label)
        parts += [f"{v} {k}" for k, v in self.counts.items() if v not in (None, "", 0)]
        return " · ".join(str(p) for p in parts)

    def to_json(self):
        return {"schema": self.schema, "verdict": self.verdict(), "broken": self.broken, "label": self.label,
                "counts": self.counts, "findings": self.findings, "log": str(self.log) if self.log else None,
                "next": self.next, **({"data": self.data} if self.data else {})}

    def text(self, limit=MAX_FINDINGS):
        out = [self.verdict()]
        out += [f"  - {f}" for f in self.findings[:limit]]
        if len(self.findings) > limit:
            out.append(f"  (+{len(self.findings) - limit} more: --json)")
        if self.next:
            out.append(f"next: {self.next}")
        if self.log:
            out.append(f"log: {self.log}")
        return "\n".join(out)

    def emit(self, as_json):
        print(json.dumps(self.to_json(), indent=1, sort_keys=True) if as_json else self.text())
        return EXIT_BROKEN if self.broken else EXIT_OK


def first_line(text, starts=("PASS", "FAIL", "OK", "ERROR")):
    """The tool's own verdict line: the first line starting with one of starts, else the last non-empty line."""
    lines = [x for x in text.splitlines() if x.strip()]
    for x in lines:
        if x.startswith(starts):
            return x
    return lines[-1] if lines else ""

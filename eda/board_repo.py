"""A board's own repository, set up to use AgentEDA (python -m eda.board repo <folder>). Safe to run again at any time.

    .github/workflows/schematic-pdf.yml       plots the schematic PDF after a push of a changed sheet
    .github/workflows/agenteda-updates.yml    the weekly check for AgentEDA changes that concern the board
    CLAUDE.md                                 how a Claude session works on this board; the engineer's own rules go below the marked part
    .gitignore                                KiCad's local files

`repo` writes what is missing or older than the templates here (eda/board_*.yml, eda/board_claude.md), starts git when the folder has none, and
checks the GitHub side: remote, everything pushed, issues on, both workflows active and their last run good. It starts the weekly check once
when it has never run. It never creates a repository, commits or pushes. A board kept inside AgentEDA (boards/<Board>) has none of this.
"""

import json
import re
import subprocess
from pathlib import Path

from .part import ROOT

HERE = Path(__file__).parent
WORKFLOWS = {"schematic-pdf.yml": "board_pdf.yml", "agenteda-updates.yml": "board_updates.yml"}
IGNORE = ["edited/", "_autosave*", "*-backups/", "*.kicad_prl", "fp-info-cache", "~*.lck"]
MARKED = re.compile(r"<!-- agenteda: .*?<!-- /agenteda -->\n?", re.S)


def wanted(folder):
    """{path: text} of the repository files as they should be, the engineer's own lines kept."""
    read = lambda f: (folder / f).read_text(encoding="utf-8") if (folder / f).is_file() else ""  # noqa: E731
    out = {f".github/workflows/{f}": (HERE / src).read_text(encoding="utf-8") for f, src in WORKFLOWS.items()}
    ours, have = (HERE / "board_claude.md").read_text(encoding="utf-8"), read("CLAUDE.md")
    out["CLAUDE.md"] = MARKED.sub(lambda _: ours, have, count=1) if MARKED.search(have) else ours + ("\n" + have if have else "")
    have = read(".gitignore")
    missing = [ln for ln in IGNORE if ln not in have.splitlines()]
    out[".gitignore"] = have + ("\n" if have and not have.endswith("\n") else "") + "".join(ln + "\n" for ln in missing)
    return out


def own(folder, root=ROOT):
    """False for a board kept inside AgentEDA."""
    return not Path(folder).resolve().is_relative_to(Path(root).resolve())


def outdated(folder, root=ROOT):
    folder = Path(folder)
    return [f for f, text in wanted(folder).items() if not (folder / f).is_file() or (folder / f).read_text(encoding="utf-8") != text] if own(folder, root) else []


def write(folder, root=ROOT):
    done = outdated(folder, root)
    for f, text in wanted(Path(folder)).items():
        if f in done:
            (Path(folder) / f).parent.mkdir(parents=True, exist_ok=True)
            (Path(folder) / f).write_text(text, encoding="utf-8")
    return done


def _run(*cmd, cwd=None):
    """stdout, or None when the command fails or does not exist."""
    try:
        r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", timeout=60)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def slug(url):
    m = re.search(r"github\.com[:/]([^/\s]+/[^/\s]+?)(?:\.git)?/?$", url or "")
    return m[1] if m else None


def github(repo, branch, run=_run):
    """(problems, notes) of the repository's settings and workflows on GitHub."""
    get = lambda path: json.loads(run("gh", "api", f"repos/{repo}{path}") or "null")  # noqa: E731
    info = get("")
    if info is None:
        return [f"{repo}: cannot be read with `gh api`: no access, no gh, or no such repository"], []
    problems, notes = [], []
    if not info.get("has_issues"):
        problems.append("issues are off: the weekly check cannot report (repository Settings, General, Features)")
    if info.get("default_branch") != branch:
        problems.append(f"the default branch is {info.get('default_branch')}, the board is on {branch}: scheduled workflows run only from the default branch")
        return problems, notes
    flows = {Path(w["path"]).name: w["state"] for w in (get("/actions/workflows?per_page=100") or {}).get("workflows", [])}
    for f in WORKFLOWS:
        if flows.get(f) != "active":
            problems.append(f"workflow {f} is {flows.get(f, 'not on GitHub: is it pushed, and are Actions allowed?')}")
            continue
        last = ((get(f"/actions/workflows/{f}/runs?per_page=1") or {}).get("workflow_runs") or [None])[0]
        if last is None and f == "agenteda-updates.yml":
            ok = run("gh", "api", "-X", "POST", f"repos/{repo}/actions/workflows/{f}/dispatches", "-f", f"ref={branch}") is not None
            (notes if ok else problems).append("weekly check: " + ("first run started: run `repo` again in a minute for its result" if ok else "never ran, and could not be started"))
        elif last is None:
            notes.append(f"{f} has not run yet")
        elif last["status"] != "completed":
            notes.append(f"{f} is running: run `repo` again in a minute")
        elif last["conclusion"] != "success":
            problems.append(f"{f}: the last run ended with {last['conclusion']}: {last['html_url']}")
    return problems, notes


def repo(folder, root=ROOT, run=_run):
    """(problems, notes); writes the files and starts git."""
    folder, root = Path(folder).resolve(), Path(root)
    if not own(folder, root):
        return [], ["the board is inside AgentEDA: it needs no repository files"]
    for f in write(folder, root):
        print(f"wrote {f}")
    git = lambda *a: run("git", *a, cwd=folder)  # noqa: E731
    if Path(git("rev-parse", "--show-toplevel") or "/").resolve() != folder:
        if git("init", "-b", "main") is None:
            return ["git init failed"], []
        print("started git, branch main")
    problems, notes, branch = [], [], git("symbolic-ref", "--short", "HEAD")
    if dirty := git("status", "--porcelain"):
        problems.append(f"{len(dirty.splitlines())} files are not committed")
    url = git("remote", "get-url", "origin")
    if not url:
        return [*problems, "no remote `origin`: the engineer creates an empty private GitHub repository, then add it and push"], notes
    if git("fetch", "-q", "origin") is None or git("rev-parse", f"origin/{branch}") is None:
        problems.append(f"branch {branch} is not on GitHub yet: push it")
    elif git("rev-list", "--count", f"HEAD..origin/{branch}") != "0":
        problems.append("GitHub has newer commits (the PDF workflow makes them): pull")
    elif git("rev-list", "--count", f"origin/{branch}..HEAD") != "0":
        problems.append("there are commits that are not pushed")
    lock = folder / "locked" / "blocks.lock"
    sha = json.loads(lock.read_text(encoding="utf-8")).get("agenteda") if lock.is_file() else None
    if sha:
        run("git", "fetch", "-q", "origin", "main", cwd=root)
        if run("git", "merge-base", "--is-ancestor", sha, "origin/main", cwd=root) is None:
            notes.append(f"AgentEDA commit {sha[:7]}, which the block sheets are from, is not on AgentEDA's main yet: merge its branch with a merge commit, not a squash")
    if not slug(url):
        return problems, [*notes, f"{url} is not on GitHub: workflows not checked"]
    if not problems:
        problems, more = github(slug(url), branch, run)
        notes += more
    return problems, notes

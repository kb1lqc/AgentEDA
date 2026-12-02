"""Background checks as jobs (docs/plan.md C3, "Background checking is a job, not a hope").

A job is a JSON file `<git dir>/agenteda/jobs/<id>.json` (never tracked): id, kind, argv, cwd, state (queued, running,
done, failed, stalled), pid, created, started, ended, rc, log, verdict. `start` writes it queued and launches a
detached runner (`python -m agenteda jobs _run <id>`); the runner sets running, runs argv at low priority (nice 10, so
the foreground turn comes first), then done or failed with the tool's verdict line. A running job whose pid is gone is
stalled; `resume` (run by SessionStart through `status --brief`) relaunches stalled and queued jobs, so a check that a
session ended can finish in the next one. v1 job kinds are read-only checks; they write no repo file, so they need no
branch of their own.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

from .core import first_line, python

STATES = ("queued", "running", "done", "failed", "stalled")
CLI_ROOT = Path(__file__).resolve().parent.parent


def job_dir(ws):
    d = ws.state / "jobs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _alive(pid):
    try:
        os.kill(int(pid), 0)
    except (OSError, TypeError, ValueError):
        return False
    try:  # a zombie child of this process still answers kill(0)
        with open(f"/proc/{int(pid)}/stat") as f:
            return f.read().split()[2] != "Z"
    except OSError:
        return True


def load(ws):
    """Every job, oldest first; a running job whose process is gone is reported (and saved) as stalled."""
    out = []
    for f in sorted(job_dir(ws).glob("*.json")):
        try:
            j = json.loads(f.read_text())
        except ValueError:
            continue
        if j.get("state") == "running" and not _alive(j.get("pid")):
            j["state"] = "stalled"
            save(ws, j)
        out.append(j)
    return sorted(out, key=lambda j: j.get("created", 0))


def save(ws, j):
    p = job_dir(ws) / f"{j['id']}.json"
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(j, indent=1, sort_keys=True))
    tmp.replace(p)


def get(ws, jid):
    p = job_dir(ws) / f"{jid}.json"
    return json.loads(p.read_text()) if p.is_file() else None


def launch(ws, j):
    """Start the detached runner for job j."""
    env = {**os.environ, "PYTHONPATH": str(CLI_ROOT) + os.pathsep + os.environ.get("PYTHONPATH", "")}
    subprocess.Popen([sys.executable, "-m", "agenteda", "--repo", str(ws.root), "jobs", "_run", j["id"]],
                     cwd=str(ws.root), env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)


def start(ws, kind, argv, cwd=None):
    jid = f"{time.strftime('%Y%m%d-%H%M%S')}-{kind}-{os.getpid() % 10000}"
    log = ws.state / "logs" / f"job-{jid}.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    j = {"id": jid, "kind": kind, "argv": [str(a) for a in argv], "cwd": str(cwd or ws.root), "state": "queued",
         "pid": None, "created": time.time(), "started": None, "ended": None, "rc": None, "log": str(log),
         "verdict": None, "attempts": 0}
    save(ws, j)
    launch(ws, j)
    return j


def run(ws, jid):
    """The runner: execute one job's argv and record the result."""
    j = get(ws, jid)
    if j is None:
        return 2
    j.update(state="running", pid=os.getpid(), started=time.time(), attempts=j.get("attempts", 0) + 1)
    save(ws, j)
    try:
        os.nice(10)
    except OSError:
        pass
    with open(j["log"], "a", encoding="utf-8") as f:
        f.write(f"$ {' '.join(j['argv'])}  (attempt {j['attempts']})\n")
        f.flush()
        r = subprocess.run(j["argv"], cwd=j["cwd"], stdout=f, stderr=subprocess.STDOUT, text=True)
    text = Path(j["log"]).read_text(encoding="utf-8", errors="replace")
    j.update(state="done" if r.returncode == 0 else "failed", rc=r.returncode, ended=time.time(),
             verdict=first_line(text.split(f"(attempt {j['attempts']})\n", 1)[-1])[:300])
    save(ws, j)
    return 0


def resume(ws):
    """Relaunch stalled and queued jobs whose runner is not alive. Returns the relaunched ids."""
    out = []
    for j in load(ws):
        if j["state"] in ("stalled", "queued") and not _alive(j.get("pid")):
            j["state"] = "queued"
            save(ws, j)
            launch(ws, j)
            out.append(j["id"])
    return out


def counts(jobs):
    return {s: sum(j["state"] == s for j in jobs) for s in STATES}


def part_check_argv(ws, value):
    """The P3 part-check job: lib.check, then the label, for one part (read-only)."""
    d = next((p.parent for p in ws.parts.glob(f"components/*/{value}/component.toml")), None)
    if d is None:
        return None
    rel = d.relative_to(ws.parts)
    code = ("import subprocess,sys;"
            f"a=subprocess.run([sys.executable,'-m','lib.check','{rel}']).returncode;"
            f"b=subprocess.run([sys.executable,'-m','lib.label','{value}']).returncode;"
            "sys.exit(a or b)")
    return [python(), "-c", code]

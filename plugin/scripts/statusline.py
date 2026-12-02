#!/usr/bin/env python3
"""AgentEDA status line (docs/plan.md C3): session tokens and cost, the repo label, running check jobs.

Claude Code pipes its status JSON on stdin (statusLine docs). Fields used: transcript_path, cost.total_cost_usd,
workspace.project_dir / current_dir, model.display_name. There is no session-total token field, so tokens are summed
from the transcript: each assistant message's usage counted once by message.id; subagent transcripts
(<transcript stem>/subagents/*.jsonl) are added as "sub". The label is the line `agenteda status` last cached in
<git dir>/agenteda/label.txt (display only, never a source of truth); running jobs from <git dir>/agenteda/jobs.
Prints one line; never fails (a missing field shows as "?"). Wired in each repo's .claude/settings.json "statusLine".
"""

import glob
import json
import os
import subprocess
import sys
from pathlib import Path


def tally(path, seen, tot):
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                if '"usage"' not in line:
                    continue
                try:
                    o = json.loads(line)
                except ValueError:
                    continue
                m = o.get("message")
                if o.get("type") != "assistant" or not isinstance(m, dict) or not isinstance(m.get("usage"), dict):
                    continue
                if m.get("id") in seen:
                    continue
                seen.add(m.get("id"))
                u = m["usage"]
                tot[0] += sum(u.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
                tot[1] += u.get("output_tokens") or 0
    except OSError:
        pass


def tokens(transcript):
    """((in, out) main, (in, out) subagents) for the session."""
    seen, main, sub = set(), [0, 0], [0, 0]
    if transcript:
        tally(transcript, seen, main)
        for p in glob.glob(os.path.join(transcript[:-len(".jsonl")], "subagents", "*.jsonl")):
            tally(p, seen, sub)
    return main, sub


def k(n):
    return f"{n / 1e6:.1f}M" if n >= 1e6 else f"{n / 1e3:.0f}k"


def git_state(d):
    r = subprocess.run(["git", "-C", str(d), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                       capture_output=True, text=True, timeout=5)
    return Path(r.stdout.strip()) / "agenteda" if r.returncode == 0 and r.stdout.strip() else None


def alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, TypeError, ValueError):
        return False


def repo_bits(d):
    """(label, running jobs) for the repo at d, or (None, 0)."""
    st = git_state(d) if d else None
    if not st or not st.is_dir():
        return None, 0
    label = (st / "label.txt").read_text().strip() if (st / "label.txt").is_file() else None
    running = 0
    for f in (st / "jobs").glob("*.json") if (st / "jobs").is_dir() else []:
        try:
            j = json.loads(f.read_text())
        except ValueError:
            continue
        running += j.get("state") == "running" and alive(j.get("pid"))
    return label, running


def main():
    try:
        d = json.load(sys.stdin)
    except ValueError:
        d = {}
    ws = d.get("workspace") or {}
    (mi, mo), (si, so) = tokens(d.get("transcript_path"))
    cost = (d.get("cost") or {}).get("total_cost_usd")
    parts = [f"{(d.get('model') or {}).get('display_name', '?')}",
             f"tok {k(mi)} in/{k(mo)} out" + (f" +sub {k(si)}/{k(so)}" if si or so else ""),
             f"${cost:.2f}" if isinstance(cost, (int, float)) else "$?"]
    label, running = repo_bits(ws.get("current_dir") or d.get("cwd") or ws.get("project_dir"))
    parts.append(label.split(" · ")[0] + (" · " + label.split(" · ")[1] if " · " in label else "") if label else "label ?")
    parts.append(f"jobs {running} running")
    print(" | ".join(parts))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("agenteda status line: ?")

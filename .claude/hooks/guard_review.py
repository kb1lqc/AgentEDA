#!/usr/bin/env python3
"""PreToolUse hook: a review mark and a lifecycle promotion are the engineer's decisions, so any way of writing
one asks first.

Reads the hook JSON on stdin. Prints an `ask` decision (the permission prompt is the engineer's approval) when

  - a Bash command runs `eda.review mark` or `eda.lc promote` (any interpreter path, `cd ... &&`, env prefix, quoting), or
  - a Bash command writes a `reviewed = ` line into a component.toml or variants.toml, or a `state = ` line into a
    lifecycle.toml, by other means (sed, tee, ...), or
  - Edit / Write / MultiEdit puts a `reviewed` key into a component.toml or variants.toml, or a `state` key into a
    lifecycle.toml.

Anything else prints nothing (no opinion). Standard library only.
"""

import json
import re
import sys

MARK_CMD = re.compile(r"eda\.review\s+mark\b|eda/review\.py\s+mark\b|eda\.lc\s+promote\b|eda/lc\.py\s+promote\b")
HAND_MARK = re.compile(r"reviewed\s*=")
TOML = re.compile(r"(component|variants)\.toml\b")
HAND_STATE = re.compile(r"\bstate\s*=")
LIFECYCLE = re.compile(r"lifecycle\.toml\b")
REASON = ("Review mark or lifecycle promotion: this records the engineer's decision. Approve only for the rows or "
          "items the engineer named in this chat.")


def needs_ask(tool, args):
    """True when the tool call would write a review mark."""
    if tool == "Bash":
        cmd = args.get("command", "")
        return bool(MARK_CMD.search(cmd) or (HAND_MARK.search(cmd) and TOML.search(cmd))
                    or (HAND_STATE.search(cmd) and LIFECYCLE.search(cmd)))
    if tool in ("Edit", "Write", "MultiEdit"):
        path = args.get("file_path", "")
        texts = [args.get("new_string", ""), args.get("content", "")]
        texts += [e.get("new_string", "") for e in args.get("edits", []) if isinstance(e, dict)]
        if TOML.search(path):
            return any(HAND_MARK.search(t) for t in texts)
        return bool(LIFECYCLE.search(path)) and any(HAND_STATE.search(t) for t in texts)
    return False


def main():
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return 0
    if needs_ask(event.get("tool_name", ""), event.get("tool_input") or {}):
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask",
                                                 "permissionDecisionReason": REASON}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

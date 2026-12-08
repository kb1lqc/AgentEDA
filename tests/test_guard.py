"""The PreToolUse hook that makes every way of writing a review mark ask the engineer first."""

import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "guard_review", Path(__file__).parents[1] / ".claude" / "hooks" / "guard_review.py")
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)


def bash(cmd):
    return guard.needs_ask("Bash", {"command": cmd})


def test_mark_commands_ask_however_they_are_spelled():
    for cmd in ("python -m eda.review mark ERJ-3EKF:pins",
                ".venv/bin/python -m eda.review mark ERJ-3EKF:pins --who a",
                "cd /x && python3 -m eda.review   mark A:b",
                "AGENTEDA_WHO=a python -m eda.review mark A:b"):
        assert bash(cmd), cmd


def test_hand_written_marks_ask():
    assert bash("sed -i 's/x/reviewed = \"a 2026-01-01 abc\"/' parts/M/V/component.toml")
    assert guard.needs_ask("Edit", {"file_path": "/r/parts/M/V/component.toml",
                                    "new_string": 'reviewed = "a 2026-01-01 abcdef123456"'})
    assert guard.needs_ask("Write", {"file_path": "/r/parts/M/V/variants.toml", "content": '[pins]\nreviewed = "x"'})
    assert guard.needs_ask("MultiEdit", {"file_path": "component.toml", "edits": [{"new_string": 'reviewed = "x"'}]})


def test_ordinary_work_does_not_ask():
    assert not bash(".venv/bin/python -m eda.review list")
    assert not bash(".venv/bin/python -m eda.review show ERJ-3EKF:pins")
    assert not bash(".venv/bin/python -m pytest")
    assert not guard.needs_ask("Edit", {"file_path": "/r/parts/M/V/component.toml", "new_string": "min = 1.0"})
    assert not guard.needs_ask("Edit", {"file_path": "/r/eda/review.py", "new_string": 'reviewed = "x"'})
    assert not guard.needs_ask("Read", {"file_path": "component.toml"})

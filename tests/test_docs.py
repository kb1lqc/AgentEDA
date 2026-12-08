"""The documentation covers every script command and every slash command (so a new feature cannot ship undocumented)."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLI = (ROOT / "docs" / "CLI.md").read_text()
README = (ROOT / "README.md").read_text()
EXAMPLES = (ROOT / "docs" / "EXAMPLES.md").read_text()
USAGE = re.compile(r"python -m (eda(?:\.\w+)+)(?: ([a-z][a-z-]*)\b)?")


def commands():
    """{'eda.review mark', 'eda.check', ...}: every `python -m eda.<module> [subcommand]` in a module docstring."""
    found = set()
    for f in sorted((ROOT / "eda").rglob("*.py")):
        doc = re.match(r'\s*(?:#!.*\n)?\s*"""(.*?)"""', f.read_text(), re.S)
        for m in USAGE.finditer(doc.group(1) if doc else ""):
            module, sub = m.groups()
            # a word after the module is a subcommand only when the docstring lists it as one (lower-case, no flag)
            found.add(f"{module} {sub}" if sub and sub not in ("a", "the", "to", "from", "or", "and") else module)
    return found


def test_every_script_command_is_in_the_cli_reference():
    missing = sorted(c for c in commands() if c not in CLI and c.split(" ")[0] not in CLI)
    assert not missing, missing
    subs = sorted(c for c in commands() if " " in c and c not in CLI)
    assert not subs, f"subcommands not in docs/CLI.md: {subs}"


def test_every_slash_command_is_in_readme_and_examples():
    for f in sorted((ROOT / ".claude" / "commands").glob("*.md")):
        name = "/" + f.stem
        assert name in README, f"{name} not in README.md"
        assert name in EXAMPLES, f"{name} not in docs/EXAMPLES.md"


def test_no_human_cli_instructions():
    for text in (README, EXAMPLES):
        assert "! .venv" not in text and "type this" not in text.lower()

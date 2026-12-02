"""Tests for the agenteda CLI output contract, jobs, hooks and status line (docs/plan.md C2, C3).

Hermetic: fixture repos are built in a temp dir (a minimal AgentEDA-Parts with a stub lib.label and a minimal
AgentEDA-Blocks with one report), so CI needs no sibling checkout.
"""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "plugin"
CLI = ROOT / "cli" / "path" / "agenteda"
HOOK = ROOT / "hooks" / "agenteda_hook.py"
STATUSLINE = ROOT / "scripts" / "statusline.py"
sys.path.insert(0, str(ROOT / "cli"))
from agenteda import core  # noqa: E402

VERDICT = r"^agenteda [a-z ]+: (OK|BROKEN)( · .+)?$"

LABEL_STUB = '''import json, sys
labs = [{"schema": "agenteda.label/1", "value": "P1", "dir": "components/Acme/P1", "maturity": "DRAFT",
         "footprint": "UNCHECKED", "footprint_findings": ["no [land] map"],
         "counts": {"unstamped_rows": 3, "rows_matter": 5, "rows_checked": 2, "text_rows": 0, "check_errors": 0,
                    "quick": False}, "reasons": ["footprint UNCHECKED"]},
        {"schema": "agenteda.label/1", "value": "P2", "dir": "components/Acme/P2", "maturity": "CHECKED",
         "footprint": "VERIFIED", "footprint_findings": [],
         "counts": {"unstamped_rows": 1, "rows_matter": 4, "rows_checked": 3, "text_rows": 0, "check_errors": 0,
                    "quick": False}, "reasons": ["1 unstamped rows that matter"]}]
if __name__ == "__main__":
    print(json.dumps(labs) if "--json" in sys.argv else "P1: DRAFT")
'''

REPORT = "# B\n\n- Library: x.\n- Results date: 2026-12-02.\n- Label: **{label}** (section Label).\n\n| k | PASS |\n"


def sh(*a, cwd=None):
    subprocess.run(a, cwd=cwd, check=True, capture_output=True)


def git_init(d):
    sh("git", "init", "-q", "-b", "main", str(d))
    sh("git", "-C", str(d), "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
    sh("git", "-C", str(d), "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "init")


def make_parts(root):
    p = root / "AgentEDA-Parts"
    (p / "lib").mkdir(parents=True)
    (p / "lib" / "__init__.py").write_text("")
    (p / "lib" / "check.py").write_text("")
    (p / "lib" / "label.py").write_text(LABEL_STUB)
    (p / "components" / "Acme" / "P1").mkdir(parents=True)
    (p / "components" / "Acme" / "P1" / "component.toml").write_text('[part]\nvalue = "P1"\n')
    git_init(p)
    return p


def make_blocks(root, label="DRAFT · fp 1 UNCHECKED · 1 draft parts"):
    b = root / "AgentEDA-Blocks"
    (b / "analysis").mkdir(parents=True)
    (b / "analysis" / "_zl.py").write_text('PARTS_VERSION = "v9.9.9"\n')
    (b / "blocks" / "B1").mkdir(parents=True)
    (b / "benches" / "B1" / "docs").mkdir(parents=True)
    (b / "benches" / "B1" / "docs" / "design-analysis.md").write_text(REPORT.format(label=label))
    git_init(b)
    return b


def run(cwd, *args, env=None):
    e = {**os.environ, "AGENTEDA_PYTHON": sys.executable, **(env or {})}
    r = subprocess.run([str(CLI), *args], cwd=str(cwd), capture_output=True, text=True, env=e, timeout=120)
    return r.returncode, r.stdout, r.stderr


class Contract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        cls.parts = make_parts(cls.root)
        cls.blocks = make_blocks(cls.root)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def check_text(self, out, rc):
        lines = out.rstrip("\n").splitlines()
        self.assertRegex(lines[0], VERDICT)
        self.assertEqual(rc, 1 if ": BROKEN" in lines[0] else 0)
        findings = [x for x in lines if x.startswith("  - ")]
        self.assertLessEqual(len(findings), core.MAX_FINDINGS)
        self.assertTrue(any(x.startswith("log: ") for x in lines), out)

    def check_json(self, out, cmd):
        d = json.loads(out)
        self.assertEqual(d["schema"], f"agenteda.{cmd}/1")
        for k in ("verdict", "broken", "label", "counts", "findings", "log", "next"):
            self.assertIn(k, d)
        self.assertRegex(d["verdict"], VERDICT)
        self.assertTrue(Path(d["log"]).is_file())
        return d

    def test_status_parts(self):
        rc, out, _ = run(self.parts, "status")
        self.check_text(out, rc)
        self.assertTrue(out.startswith("agenteda status: OK · DRAFT · fp 1 UNCHECKED · 1 draft parts · 4 unstamped rows"))
        d = self.check_json(run(self.parts, "--json", "status")[1], "status")
        self.assertEqual(d["data"]["parts"]["P2"]["maturity"], "CHECKED")

    def test_status_caches_label_for_statusline(self):
        run(self.parts, "status")
        self.assertTrue((self.parts / ".git" / "agenteda" / "label.txt").read_text().startswith("DRAFT · fp"))

    def test_status_blocks_and_live_vs_released(self):
        sh("git", "-C", str(self.blocks), "tag", "v0.1.0")
        md = self.blocks / "benches" / "B1" / "docs" / "design-analysis.md"
        md.write_text(REPORT.format(label="CHECKED · fp VERIFIED · 2 unstamped rows"))
        try:
            rc, out, _ = run(self.blocks, "status")
            self.check_text(out, rc)
            self.assertIn("CHECKED · 1 of 1 reports CHECKED", out.splitlines()[0])
            self.assertIn("B1: released as v0.1.0: DRAFT · fp 1 UNCHECKED · 1 draft parts; now CHECKED", out)
        finally:
            sh("git", "-C", str(self.blocks), "checkout", "-q", "--", ".")
            sh("git", "-C", str(self.blocks), "tag", "-d", "v0.1.0")

    def test_library_before_labels_is_not_broken(self):
        with tempfile.TemporaryDirectory() as t:
            p = make_parts(Path(t))
            (p / "lib" / "label.py").unlink()
            rc, out, _ = run(p, "status")
            self.assertEqual(rc, 0)
            self.assertTrue(out.startswith("agenteda status: OK · no label (this library release predates lib.label)"))

    def test_brief_is_ten_lines_or_fewer(self):
        rc, out, _ = run(self.parts, "status", "--brief")
        self.assertEqual(rc, 0)
        self.assertLessEqual(len(out.strip().splitlines()), 10)

    def test_usage_errors_exit_2(self):
        with tempfile.TemporaryDirectory() as t:
            rc, _, err = run(t, "status")
        self.assertEqual(rc, 2)
        self.assertIn("not inside an AgentEDA-Parts or AgentEDA-Blocks checkout", err)
        rc, _, err = run(self.blocks, "part", "new", "A", "B", "--datasheet-url", "https://x/y.pdf")
        self.assertEqual(rc, 2)
        self.assertIn("AgentEDA-Parts checkout", err)

    def test_broken_verify_exit_1(self):
        (self.parts / "tools").mkdir(exist_ok=True)
        (self.parts / "tools" / "verify.py").write_text("print('FAIL: 1 failure line(s)')\nprint('unittest: boom')\n"
                                                        "raise SystemExit(1)\n")
        try:
            rc, out, _ = run(self.parts, "verify")
            self.check_text(out, rc)
            self.assertEqual(rc, 1)
            self.assertIn("  - FAIL: 1 failure line(s)", out)
            self.assertIn("next: ", out)
            d = self.check_json(run(self.parts, "--json", "verify")[1], "verify")
            self.assertTrue(d["broken"])
        finally:
            (self.parts / "tools" / "verify.py").unlink()

    def test_findings_capped(self):
        r = core.Result("x")
        r.findings = [str(i) for i in range(9)]
        r.log = "/tmp/l"
        text = r.text()
        self.assertEqual(sum(x.startswith("  - ") for x in text.splitlines()), 5)
        self.assertIn("(+4 more: --json)", text)


class Jobs(unittest.TestCase):
    def test_job_runs_and_stall_is_detected(self):
        with tempfile.TemporaryDirectory() as t:
            parts = make_parts(Path(t))
            (parts / "tools").mkdir()
            (parts / "tools" / "verify.py").write_text("print('PASS: all good')\n")
            rc, out, _ = run(parts, "jobs", "start", "verify")
            self.assertEqual(rc, 0, out)
            jd = parts / ".git" / "agenteda" / "jobs"
            for _ in range(100):
                js = [json.loads(f.read_text()) for f in jd.glob("*.json")]
                if js and js[0]["state"] in ("done", "failed"):
                    break
                time.sleep(0.1)
            self.assertEqual(js[0]["state"], "done")
            self.assertEqual(js[0]["verdict"], "PASS: all good")
            js[0].update(state="running", pid=999999)  # a runner that died: stalled
            (jd / f"{js[0]['id']}.json").write_text(json.dumps(js[0]))
            rc, out, _ = run(parts, "jobs")
            self.assertIn("stalled", out.splitlines()[0])


def hook(event, payload, env=None):
    r = subprocess.run([sys.executable, str(HOOK), event], input=json.dumps(payload), capture_output=True, text=True,
                       env={**os.environ, **(env or {})}, timeout=120)
    return r.returncode, r.stdout, r.stderr


class Hooks(unittest.TestCase):
    def decision(self, cmd):
        rc, out, _ = hook("pre-bash", {"tool_input": {"command": cmd}})
        self.assertEqual(rc, 0)
        return json.loads(out)["hookSpecificOutput"].get("permissionDecision", "warn") if out.strip() else None

    def test_stamp_tools_denied(self):
        for c in ("python3 tools/stamp.py INA229AIDGS:vs_abs", "python3.12 ../AgentEDA-Parts/tools/review.py X",
                  "./tools/stamp.py", "cd a && tools/eq_review.py B", "python3 tools/equations.py review B",
                  "env -u CLAUDECODE python3 x.py", "CLAUDECODE= python3 tools/x.py"):
            self.assertEqual(self.decision(c), "deny", c)

    def test_reading_and_other_tools_allowed(self):
        for c in ("git diff tools/stamp.py", "cat tools/review.py", "python3 tools/review_packet.py --out-dir d",
                  "agenteda review list", "python3 tools/status.py X"):
            self.assertIsNone(self.decision(c), c)

    def test_layout_warns(self):
        self.assertEqual(self.decision("kicad-cli pcb export gerbers board.kicad_pcb"), "warn")
        rc, out, _ = hook("pre-edit", {"tool_input": {"file_path": "/x/board.kicad_pcb"}})
        self.assertIn("No PCB layout", json.loads(out)["systemMessage"])

    def test_generated_file_warns(self):
        with tempfile.TemporaryDirectory() as t:
            parts = make_parts(Path(t))
            f = parts / "components" / "Acme" / "P1" / "README.md"
            f.write_text("x")
            rc, out, _ = hook("pre-edit", {"tool_input": {"file_path": str(f)}})
            d = json.loads(out)
            self.assertIn("generated", d["systemMessage"])
            self.assertNotIn("permissionDecision", d["hookSpecificOutput"])  # a warning never decides
            rc, out, _ = hook("pre-edit", {"tool_input": {"file_path": str(parts / "components/Acme/P1/component.toml")}})
            self.assertEqual(out.strip(), "")

    def test_post_edit_dispatches_to_the_repo_hook(self):
        with tempfile.TemporaryDirectory() as t:
            parts = make_parts(Path(t))
            (parts / "tools").mkdir()
            (parts / "tools" / "hook_post_edit.py").write_text(
                "import sys, json\nd = json.load(sys.stdin)\nprint('fmt ' + d['tool_input']['file_path'], file=sys.stderr)\n"
                "sys.exit(2)\n")
            f = parts / "x.zen"
            f.write_text("")
            rc, _, err = hook("post-edit", {"tool_input": {"file_path": str(f)}})
            self.assertEqual((rc, err.strip()), (2, f"fmt {f}"))
            rc, _, _ = hook("post-edit", {"tool_input": {"file_path": "/nonexistent/a.zen"}})
            self.assertEqual(rc, 0)

    def test_session_start_puts_cli_on_path(self):
        with tempfile.TemporaryDirectory() as t:
            env_file = Path(t) / "env.sh"
            for _ in range(2):  # idempotent
                hook("session-start", {}, env={"CLAUDE_PROJECT_DIR": t, "CLAUDE_ENV_FILE": str(env_file)})
            self.assertEqual(env_file.read_text(), f'export PATH="{CLI.parent}:$PATH"\n')
            r = subprocess.run(["bash", "-c", f". {env_file}; command -v agenteda"], capture_output=True, text=True)
            self.assertEqual(r.stdout.strip(), str(CLI))

    def test_plugin_has_no_bin_dir(self):
        """claude.ai refuses a plugin with bin/ executables (claude.com/docs/plugins/platform-support)."""
        self.assertFalse((ROOT / "bin").exists())

    def test_session_start_brief(self):
        with tempfile.TemporaryDirectory() as t:
            make_parts(Path(t))
            make_blocks(Path(t))
            rc, out, _ = hook("session-start", {}, env={"CLAUDE_PROJECT_DIR": t, "AGENTEDA_PYTHON": sys.executable})
            lines = out.strip().splitlines()
            self.assertLessEqual(len(lines), 10)
            self.assertTrue(lines[0].startswith("[AgentEDA-Blocks] agenteda status: OK"), out)
            self.assertTrue(any(x.startswith("[AgentEDA-Parts] agenteda status: OK · DRAFT") for x in lines), out)


class StatusLine(unittest.TestCase):
    def test_tokens_cost_label_jobs(self):
        with tempfile.TemporaryDirectory() as t:
            tr = Path(t) / "s.jsonl"
            msg = lambda i, n: json.dumps({"type": "assistant", "message": {"id": i, "usage": {
                "input_tokens": n, "cache_read_input_tokens": 1000, "output_tokens": 10}}})
            tr.write_text("\n".join([msg("a", 1), msg("a", 1), msg("b", 2)]) + "\n")
            (Path(t) / "s" / "subagents").mkdir(parents=True)
            (Path(t) / "s" / "subagents" / "x.jsonl").write_text(msg("c", 5000) + "\n")
            parts = make_parts(Path(t))
            run(parts, "status")
            d = {"transcript_path": str(tr), "cost": {"total_cost_usd": 1.5}, "model": {"display_name": "Opus"},
                 "workspace": {"current_dir": str(parts)}}
            r = subprocess.run([sys.executable, str(STATUSLINE)], input=json.dumps(d), capture_output=True, text=True)
            self.assertEqual(r.stdout.strip(), "Opus | tok 2k in/0k out +sub 6k/0k | $1.50 | DRAFT · fp 1 UNCHECKED | "
                                               "jobs 0 running")

    def test_never_fails(self):
        r = subprocess.run([sys.executable, str(STATUSLINE)], input="not json", capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)
        self.assertTrue(r.stdout.strip())


if __name__ == "__main__":
    unittest.main()

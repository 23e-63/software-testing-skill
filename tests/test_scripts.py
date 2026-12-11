"""scripts/detect_project.py 与 scripts/gate_check.py 自测套件。"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import detect_project  # noqa: E402
import gate_check  # noqa: E402


class TestDetectProject(unittest.TestCase):
    def test_detects_all_four_profiles_and_anchors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "requirements.txt").write_text("flask\npytest\nortools\nopenai\n", encoding="utf-8")
            (repo / "package.json").write_text('{"dependencies":{"react":"18.0.0"},"devDependencies":{"playwright":"1.40.0"}}', encoding="utf-8")
            (repo / "AGENTS.md").write_text("# rules\n", encoding="utf-8")
            (repo / ".testing-rules.json").write_text('{"rules":[]}', encoding="utf-8")
            (repo / "src").mkdir()
            (repo / "src" / "app.py").write_text("x = 1\n", encoding="utf-8")
            (repo / "src" / "App.tsx").write_text("export const App = () => null;\n", encoding="utf-8")

            profile = detect_project.detect(repo)
            self.assertEqual(
                set(profile["detected_profiles"]),
                {"python-web-api", "ai-rag-agent", "frontend-ui", "algorithm-opt"},
            )
            self.assertIn("pytest", profile["test_runners"])
            self.assertIn("playwright", profile["test_runners"])
            self.assertIn("AGENTS.md", profile["context_anchors"]["contract_and_rule_docs"])
            self.assertIn(".testing-rules.json", profile["context_anchors"]["contract_and_rule_docs"])

    def test_suggest_risk_tier(self) -> None:
        self.assertEqual(detect_project.suggest_risk_tier(["docs/readme.md", "web/style.css"])[0], "L1")
        self.assertEqual(detect_project.suggest_risk_tier(["src/utils/format.py"])[0], "L2")
        self.assertEqual(detect_project.suggest_risk_tier(["src/routes/auth.py"])[0], "L3")
        self.assertEqual(detect_project.suggest_risk_tier(["algo/vrp_solver.py"])[0], "L3")


class TestGateCheck(unittest.TestCase):
    def test_builtin_and_project_rules_with_excludes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "app").mkdir()
            (repo / "tests").mkdir()

            bad_code = "def f(x):\n    return " + "ev" + "al(x)\n"
            (repo / "app" / "service.py").write_text(bad_code + "print('leak')\n", encoding="utf-8")
            (repo / "tests" / "test_demo.py").write_text("print('allowed in tests')\n", encoding="utf-8")
            (repo / ".testing-rules.json").write_text(
                (ROOT / "examples" / "testing-rules.example.json").read_text(encoding="utf-8"),
                encoding="utf-8",
            )

            rules = gate_check.BUILTIN_RULES + gate_check.load_project_rules(repo, None)
            findings = gate_check.scan_rules(repo, repo, rules)
            hit_rules = {(f["file"], f["rule"]) for f in findings}

            self.assertIn(("app/service.py", "dangerous_eval"), hit_rules)
            self.assertIn(("app/service.py", "no_raw_print_in_prod"), hit_rules)
            self.assertNotIn(("tests/test_demo.py", "no_raw_print_in_prod"), hit_rules)

    def test_deleted_guard_line_detection_in_git_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True)
            subprocess.run(["git", "config", "user.name", "Test User"], cwd=repo, check=True)

            target = repo / "auth.py"
            target.write_text(
                "def delete_doc(user, doc):\n"
                "    if doc.user_id != user.id:\n"
                "        raise PermissionError('forbidden')\n"
                "    return True\n",
                encoding="utf-8",
            )
            subprocess.run(["git", "add", "auth.py"], cwd=repo, check=True)
            subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)

            # 模拟重构误删权限检查行
            target.write_text("def delete_doc(user, doc):\n    return True\n", encoding="utf-8")

            deleted = gate_check.scan_deleted_guard_lines(repo, None, include_details=True)
            snippets = [d["snippet"] for d in deleted]
            self.assertTrue(any("user_id" in s for s in snippets), f"未检出被删权限行: {deleted}")
            self.assertTrue(any("PermissionError" in s for s in snippets), f"未检出被删异常行: {deleted}")

    def test_gate_cli_strict_blocks_on_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "bad.py").write_text("try:\n    x = 1\n" + "exc" + "ept:\n    x = 2\n", encoding="utf-8")
            res = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "gate_check.py"), "--repo", str(repo), "--strict-scan"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 1)
            payload = json.loads(res.stdout)
            self.assertFalse(payload["gate_passed"])
            self.assertGreaterEqual(payload["rule_errors"], 1)


if __name__ == "__main__":
    unittest.main()

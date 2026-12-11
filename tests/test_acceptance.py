"""通过真实 CLI 与临时 Git 历史验证验收契约。"""
import json
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import detect_project
import gate_check


class AcceptanceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        self.git("init", "-q")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.com")
        self.git("commit", "--allow-empty", "-qm", "initial")
        self.command = shlex.quote(sys.executable) + ' -c "print(123)"'

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.repo, text=True).strip()

    def cli(self, *args):
        return subprocess.run([sys.executable, str(SCRIPTS / "gate_check.py"),
                               "--repo", str(self.repo), *args], capture_output=True, text=True)

    def gate(self, expected_exit, *args):
        result = self.cli(*args)
        self.assertEqual(result.returncode, expected_exit, result.stdout + result.stderr)
        return json.loads(result.stdout)

    def ci_base(self, event, sha):
        return subprocess.run(["bash", str(ROOT / ".github/ci-base.sh"), event, sha],
                              cwd=self.repo, capture_output=True, text=True)

    def test_ci_compares_diverging_pr_and_multi_commit_push(self):
        initial = self.git("rev-parse", "HEAD")
        self.git("checkout", "-qb", "target")
        self.git("commit", "--allow-empty", "-qm", "target advances")
        target = self.git("rev-parse", "HEAD")
        self.git("checkout", "-qb", "feature", initial)
        for name in ["first", "second"]:
            self.git("commit", "--allow-empty", "-qm", name)
        for event, base, expected in [("pull_request", target, initial), ("push", initial, initial)]:
            with self.subTest(event=event):
                result = self.ci_base(event, base)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.strip(), expected)

    def test_ci_initial_push_compares_to_empty_tree(self):
        result = self.ci_base("push", "0" * 40)
        self.assertEqual(result.returncode, 0, result.stderr)
        tree = result.stdout.strip()
        self.assertEqual(self.git("cat-file", "-t", tree), "tree")
        self.assertEqual(self.git("ls-tree", tree), "")
        self.assertTrue(self.gate(0, "--base", tree, "--cmd", self.command)["gate_passed"])

    def test_explicit_missing_baseline_fails_both_clis(self):
        for base in ("missing-ref", ""):
            with self.subTest(base=base):
                report = self.gate(1, "--base", base, "--cmd", self.command)
                self.assertEqual(report["diff_status"], "failed")
                self.assertFalse(report["gate_passed"])
                detect = subprocess.run([sys.executable, str(SCRIPTS / "detect_project.py"),
                                         str(self.repo), "--base", base], capture_output=True)
                self.assertNotEqual(detect.returncode, 0)

    def test_acceptance_needs_a_command_and_scan_only_is_distinct(self):
        for args in [(), ("--cmd", "  ")]:
            with self.subTest(args=args):
                report = self.gate(1, *args)
                self.assertFalse(report["gate_passed"])
                self.assertEqual(report["command_status"], "not_run")
        scan = self.gate(0, "--scan-only")
        self.assertEqual(scan["mode"], "scan_only")
        self.assertIsNone(scan["gate_passed"])
        self.assertEqual(scan["command_status"], "not_run")

    def test_acceptance_reports_command_outcome_and_optional_rules(self):
        report = self.gate(0, "--cmd", self.command)
        self.assertTrue(report["gate_passed"])
        self.assertEqual(report.get("rules_status"), "not_configured")
        self.assertEqual(report["command_status"], "passed")
        fail = self.gate(1, "--cmd", self.command, "--cmd", shlex.join([sys.executable, "-c", "raise SystemExit(7)"]))
        self.assertEqual(fail["command_status"], "failed")
        self.assertEqual([c["exit_code"] for c in fail["commands"]], [0, 7])

    def test_unittest_empty_discovery_blocks_acceptance(self):
        for stream in ("stdout", "stderr"):
            with self.subTest(stream=stream):
                code = ("import sys, unittest; "
                        f"unittest.TextTestRunner(stream=sys.{stream}).run(unittest.TestSuite())")
                args = [sys.executable, "-c", code]
                report = self.gate(1, "--cmd", shlex.join(args))
                self.assertEqual(report["command_status"], "failed")
                self.assertEqual(report["commands"][0]["exit_code"], 0)
                self.assertIn("evidence_error", report["commands"][0])

    def test_command_arguments_stay_literal(self):
        code = "import sys; print(repr(sys.argv[1:]))"
        args = [sys.executable, "-c", code, "suite name", "a;b", ">"]
        report = self.gate(0, "--include-details", "--cmd", shlex.join(args) + " $SUITE_LABEL")
        self.assertEqual(report["commands"][0]["output_tail"], repr(args[3:] + ["$SUITE_LABEL"]))

    def test_compound_commands_require_separate_entries(self):
        report = self.gate(1, "--cmd", self.command, "--cmd", self.command + " && " + self.command)
        self.assertFalse(report["gate_passed"])
        self.assertEqual(report["commands"], [])

    def test_default_report_keeps_locations_counts_and_status_only(self):
        marker = "fixture-private-note"
        source = self.repo / "service.py"
        source.write_text("def active():\n    return True  # " + marker + "\n")
        self.git("add", "service.py")
        self.git("commit", "-qm", "baseline")
        source.write_text("assert " + "True  # " + marker + "\n")
        (self.repo / "test_sample.py").write_text(
            "import unittest\nclass Sample(unittest.TestCase):\n    def test_ok(self):\n"
            "        print('" + marker + "')\n")
        cmd = shlex.join([sys.executable, "-m", "unittest", "discover"])
        report = self.gate(1, "--cmd", cmd, "--cmd", "echo " + marker)
        self.assertNotIn(marker, json.dumps(report))
        self.assertEqual(report["evidence_trust"], "untrusted_project_data")
        self.assertEqual(report["findings"][0]["line"], 1)
        self.assertEqual(report["deleted_guard_lines"][0]["old_line"], 2)
        self.assertEqual(report["commands"][0]["unittest_counts"], [1])
        self.assertEqual([c["exit_code"] for c in report["commands"]], [0, 0])

    def test_detailed_mode_masks_common_assignments_without_project_rules(self):
        marker = "fixture-value-for-qa"
        old_line = f"API_KEY = '{marker}'  # return\n"
        source = self.repo / "service.py"
        source.write_text(old_line)
        self.git("add", "service.py")
        self.git("commit", "-qm", "baseline")
        source.write_text(f"assert True  # SECRET_KEY='{marker}'\n")
        report = self.gate(1, "--include-details", "--cmd", 'echo "API_KEY=' + marker + '"')
        self.assertNotIn(marker, json.dumps(report))
        self.assertEqual(report["findings"][0]["snippet"], "[REDACTED]")
        self.assertEqual(report["deleted_guard_lines"][0]["snippet"], "[REDACTED]")
        self.assertEqual(report["commands"][0]["output_tail"], "[REDACTED]")

    def test_internal_file_link_preserves_project_detection(self):
        source = self.repo / "suite"
        source.write_text("import unittest\n")
        (self.repo / "test_project.py").symlink_to(source)
        report = detect_project.detect(self.repo)
        self.assertEqual(report["test_runners"], ["unittest"])

    def test_unavailable_program_records_failure_without_echoing_arguments(self):
        result = self.gate(1, "--cmd", "missing-program-for-qa fixture-private-note")
        self.assertEqual(result["command_status"], "failed")
        self.assertIsNone(result["commands"][0]["exit_code"])
        self.assertNotIn("fixture-private-note", json.dumps(result))

    def test_default_scan_and_detection_stay_within_repo(self):
        with tempfile.TemporaryDirectory() as other:
            sample = Path(other) / "sample.py"
            sample.write_text("import unittest\nassert " + "True\n")
            (self.repo / "test_sample.py").symlink_to(sample)
            self.assertEqual(self.gate(0, "--scan-only")["findings"], [])
            self.assertEqual(detect_project.detect(self.repo)["test_runners"], [])
            config = Path(other) / "qa.json"
            config.write_text('{"rules":[]}')
            (self.repo / ".testing-rules.json").symlink_to(config)
            self.assertEqual(self.gate(1, "--scan-only")["rules_status"], "failed")

    def test_invalid_rules_fail_with_structured_status(self):
        config = self.repo / ".testing-rules.json"
        for content in ["{", "[]", "{}", '{"rules":{}}',
                        '{"rules":[{"id":"x","pattern":"["}]}',
                        '{"rules":[{"id":"x","pattern":"x","severity":"eror"}]}',
                        '{"rules":[{"id":"x","pattern":"x","extensions":".py"}]}']:
            with self.subTest(content=content):
                config.write_text(content, encoding="utf-8")
                report = self.gate(1, "--cmd", self.command)
                self.assertEqual(report["rules_status"], "failed")
                self.assertFalse(report["gate_passed"])
        config.unlink()
        self.assertEqual(self.gate(1, "--rules", str(config), "--cmd", self.command)["rules_status"], "failed")

    def test_acceptance_blocks_rule_errors_without_extra_flags(self):
        (self.repo / "app.py").write_text("assert " + "True\n", encoding="utf-8")
        report = self.gate(1, "--cmd", self.command)
        self.assertFalse(report["gate_passed"])
        self.assertEqual(report["rule_errors"], 1)

    def test_full_deletion_checklist_includes_all_lines_of_committed_change(self):
        app = self.repo / "校验.py"
        app.write_text("".join(f"assert {i} >= 0\n" for i in range(36)), encoding="utf-8")
        self.git("add", ".")
        self.git("commit", "-qm", "baseline")
        app.unlink()
        self.git("add", "-u")
        self.git("commit", "-qm", "delete checks")
        report = self.gate(0, "--base", "HEAD~1", "--cmd", self.command)
        self.assertEqual(report["deleted_guard_lines_count"], 36)
        self.assertEqual([(g["file"], g["old_line"]) for g in report["deleted_guard_lines"]],
                         [("校验.py", i) for i in range(1, 37)])

    def test_sensitive_matches_are_private_across_report_sections(self):
        # 模拟既有仓库复制的旧版规则，以及同一行同时命中另一条规则。
        rules = json.loads((ROOT / "examples/testing-rules.example.json").read_text())
        for rule in rules["rules"]:
            rule.pop("sensitive", None)
        rules["rules"].append({"id": "custom_private", "pattern": "PRIVATE *=.*", "sensitive": True})
        (self.repo / ".testing-rules.json").write_text(json.dumps(rules))
        old, new = "fixture-old-value", "fixture-new-value"
        app = self.repo / "app.py"
        app.write_text(f"API_KEY = '{old}'  # return\n")
        self.git("add", ".")
        self.git("commit", "-qm", "synthetic input")
        app.write_text(f"API_KEY = '{new}'; print(1)\nPRIVATE = '{new}'\n")
        result = self.cli("--include-details", "--cmd", f'echo "PRIVATE = {new}"')
        self.assertEqual(result.returncode, 1)
        report = json.loads(result.stdout)
        self.assertEqual({f["rule"] for f in report["findings"]},
                         {"custom_private", "no_hardcoded_secret_assignment", "no_raw_print_in_prod"})
        self.assertEqual(report["deleted_guard_lines_count"], 1)
        for value in (old, new):
            self.assertNotIn(value, result.stdout + result.stderr)


class DetectionAndRuleTests(unittest.TestCase):
    def test_static_site_and_unittest_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            for name in ["AGENTS.md", "index.html", "main.css", "storage.py"]:
                (repo / name).touch()
            (repo / "test_page.py").write_text("import unittest\n")
            result = detect_project.detect(repo)
            self.assertEqual(result["detected_profiles"], ["frontend-ui"])
            self.assertEqual(result["test_runners"], ["unittest"])
            self.assertIn("index.html", str(result["profile_evidence"]["frontend-ui"]))
            self.assertIn("test_page.py", str(result["runner_evidence"]["unittest"]))

    def test_runner_config_and_application_path_have_traceable_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "prompts").mkdir()
            (repo / "prompts" / "system.md").touch()
            (repo / "pytest.ini").touch()
            (repo / "package.json").write_text('{"description":"compare react and openai"}')
            result = detect_project.detect(repo)
            self.assertEqual(result["detected_profiles"], ["ai-rag-agent"])
            self.assertIn("prompts/system.md", str(result["profile_evidence"]["ai-rag-agent"]))
            self.assertEqual(result["test_runners"], ["pytest"])
            self.assertIn("pytest.ini", str(result["runner_evidence"]["pytest"]))

    def test_project_example_rules_have_positive_and_negative_examples(self):
        rules = gate_check.load_project_rules(ROOT, str(ROOT / "examples/testing-rules.example.json"))
        cases = [
            ("no_raw_print_in_prod", "print(value)", "logger.info(value)"),
            ("no_raw_sql_format", 'query = f"SELECT * FROM t WHERE n={n}"',
             'cursor.execute("SELECT * FROM t WHERE n=?", (n,))'),
            ("no_hardcoded_secret_assignment", 'SECRET_KEY = "synthetic-fixture"', 'SECRET_KEY = config.key'),
            ("no_disable_tls_verify", "fetch(verify=False)", "fetch(verify=True)"),
            ("no_flask_debug_true", "app.run(debug=True)", "app.run(debug=False)"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            for rule, bad, good in cases:
                for source, expected in [(bad, [rule]), (good, [])]:
                    with self.subTest(rule=rule, source=source):
                        (repo / "service.py").write_text(source + "\n")
                        hits = gate_check.scan_rules(repo, repo, rules)
                        self.assertEqual([f["rule"] for f in hits], expected)

    def test_malformed_package_fields_do_not_hide_other_signals(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "package.json").write_text('{"dependencies":null}')
            (repo / "package-lock.json").write_text('{"packages":[]}')
            (repo / "index.html").touch()
            self.assertEqual(detect_project.detect(repo)["detected_profiles"], ["frontend-ui"])

    def test_manifest_evidence_uses_dependency_declarations(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "pyproject.toml").write_text(
                '[project]\nname = "react"\ndescription = "openai adapter"\n'
                'dependencies = [\n  "flask>=2",\n]\n[project.optional-dependencies]\n'
                'test = ["pytest>=7"]\n')
            (repo / "CMakeLists.txt").write_text("find_package(ortools REQUIRED)\n")
            result = detect_project.detect(repo)
            self.assertEqual(set(result["detected_profiles"]), {"python-web-api", "algorithm-opt"})
            self.assertEqual(result["test_runners"], ["pytest"])

    def test_scanning_only_project_rules_keeps_python_builtins_opt_in(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "sample.py").write_text("assert " + "True\n")
            self.assertEqual(gate_check.scan_rules(repo, repo, []), [])

    def test_policy_and_ci_changes_are_not_classified_as_copy(self):
        for path in [".github/workflows/ci.yml", ".testing-rules.json"]:
            with self.subTest(path=path):
                self.assertNotEqual(detect_project.suggest_risk_tier([path])[0], "L1")

    def test_each_builtin_rule_has_positive_and_negative_examples(self):
        cases = [
            ("bare_except", "py", "try:\n    f()\nexcept:\n    raise", "try:\n    f()\nexcept ValueError:\n    raise"),
            ("silent_except_pass", "py", "try:\n    f()\nexcept Exception as err:\n    pass",
             "try:\n    f()\nexcept Exception:\n    log()\n    raise"),
            ("placeholder_assert_true", "py", "assert " + "True", "assert value"),
            ("dangerous_eval", "py", "ev" + "al(expr)", "parse(expr)"),
            ("dangerous_eval", "py", "builtins.ev" + "al(expr)", "model.ev" + "al()"),
            ("flaky_wait_timeout", "ts", "page.waitForTimeout(500)", "await page.waitForURL(url)"),
            ("unconditional_skip", "ts", "test.skip('case', fn)", "test('case', fn)"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            for rule, ext, bad, good in cases:
                path = repo / ("code." + ext)
                for source, expected in [(bad, [rule]), (good, [])]:
                    with self.subTest(rule=rule, source=source):
                        path.write_text(source + "\n")
                        hits = gate_check.scan_rules(repo, repo, gate_check.BUILTIN_RULES)
                        self.assertEqual([f["rule"] for f in hits], expected)
                path.unlink()

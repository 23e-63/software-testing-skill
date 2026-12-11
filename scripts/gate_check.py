#!/usr/bin/env python3
"""自动验收、规则扫描、Git 删行清单与真实测试命令证据。"""
from __future__ import annotations

import argparse
import ast
import json
import re
import subprocess
import time
import tokenize
from collections.abc import Iterator, Sequence
from pathlib import Path

if __package__:
    from .git_baseline import baseline_diff
else:
    from git_baseline import baseline_diff

IGNORE_DIRS = {
    ".git", "node_modules", ".venv", "venv", "__pycache__",
    "dist", "build", ".pytest_cache", ".ruff_cache", ".mypy_cache",
}

# Python 结构用 AST 检查；项目自定义规则和前端信号按行匹配。
PYTHON_RULES = {"bare_except", "silent_except_pass", "placeholder_assert_true", "dangerous_eval"}
BUILTIN_RULES = [{"id": rule, "severity": "error", "extensions": [".py"]} for rule in sorted(PYTHON_RULES)] + [
    {"id": "flaky_wait_timeout", "severity": "warn", "extensions": [".ts", ".tsx", ".js", ".jsx"], "pattern": r"waitForTimeout\s*\("},
    {"id": "unconditional_skip", "severity": "warn", "extensions": [".ts", ".tsx", ".js", ".jsx"], "pattern": r"\b(?:test|it|describe)\.skip\s*\("},
]

GUARD_LINE_PATTERN = re.compile(
    r"\b(if|elif|raise|assert|return|except|break|auth|login_required|admin_required|"
    r"permission|assess_risk|encrypt|user_id|timeout|max_iter|limit)\b"
)


def load_project_rules(repo: Path, rules_path: str | None) -> list[dict]:
    candidate = Path(rules_path) if rules_path is not None else repo / ".testing-rules.json"
    try:
        data = json.loads(candidate.read_text(encoding="utf-8"))
    except FileNotFoundError:
        if rules_path is None and not candidate.is_symlink():
            return []
        raise ValueError(f"找不到指定规则文件 {candidate}")
    if not isinstance(data, dict) or not isinstance(data.get("rules"), list):
        raise ValueError("项目规则必须是含 rules 数组的 JSON 对象")
    ids = {r["id"] for r in BUILTIN_RULES} | {"python_syntax_error"}
    for index, rule in enumerate(data["rules"], start=1):
        label = f"rules 数组第 {index} 项"
        if not isinstance(rule, dict) or not all(
            isinstance(rule.get(k), str) and rule[k].strip() for k in ("id", "pattern")
        ):
            raise ValueError(f"{label} 缺少有效的 id 或 pattern")
        if rule["id"] in ids:
            raise ValueError(f"{label} 的 id 重复")
        ids.add(rule["id"])
        if rule.get("severity", "error") not in ("error", "warn"):
            raise ValueError(f"{label} 的 severity 应为 error 或 warn")
        if not isinstance(rule.get("sensitive", False), bool):
            raise ValueError(f"{label} 的 sensitive 应为布尔值")
        for key in ("extensions", "exclude_paths"):
            values = rule.get(key, [])
            if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
                raise ValueError(f"{label} 的 {key} 应为字符串数组")
        try:
            for pattern in [rule["pattern"], *rule.get("exclude_paths", [])]:
                re.compile(pattern)
        except re.error as exc:
            raise ValueError(f"{label} 包含无效正则表达式") from exc
    return data["rules"]


def sensitive_patterns(rules: list[dict]) -> list[re.Pattern]:
    # 兼容已经复制旧版示例的业务仓库。
    return [re.compile(r["pattern"]) for r in rules
            if r.get("sensitive") or r["id"] == "no_hardcoded_secret_assignment"]


def redact_line(line: str, sensitive: Sequence[re.Pattern]) -> str:
    return "[REDACTED]" if any(p.search(line) for p in sensitive) else line


def python_findings(source: str) -> Iterator[tuple[int, str]]:
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        yield exc.lineno or 1, "python_syntax_error"
        return
    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler):
            if node.type is None:
                yield node.lineno, "bare_except"
            elif (isinstance(node.type, ast.Name) and node.type.id == "Exception"
                  and all(isinstance(stmt, ast.Pass) for stmt in node.body)):
                yield node.lineno, "silent_except_pass"
        elif isinstance(node, ast.Assert) and isinstance(node.test, ast.Constant) and node.test.value is True:
            yield node.lineno, "placeholder_assert_true"
        elif isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name) and func.id == "eval":
                yield node.lineno, "dangerous_eval"
            elif (isinstance(func, ast.Attribute) and func.attr == "eval"
                  and isinstance(func.value, ast.Name) and func.value.id == "builtins"):
                yield node.lineno, "dangerous_eval"


def scan_rules(scan_root: Path, repo_root: Path, rules: list[dict]) -> list[dict]:
    if not scan_root.is_dir() or not scan_root.is_relative_to(repo_root):
        raise ValueError("扫描目录必须为仓库内的现有目录")
    ast_rules = PYTHON_RULES.intersection(r["id"] for r in rules)
    compiled = [
        (r, re.compile(r["pattern"]), {ext.lower() for ext in r.get("extensions", [])},
         [re.compile(p) for p in r.get("exclude_paths", [])])
        for r in rules if r["id"] not in PYTHON_RULES
    ]
    sensitive = sensitive_patterns(rules)
    findings = []
    for path in sorted(scan_root.rglob("*")):
        relative = path.relative_to(repo_root)
        if any(part in IGNORE_DIRS for part in relative.parts) or not path.is_file():
            continue
        ext = path.suffix.lower()
        rel = relative.as_posix()
        active = [(r, regex) for r, regex, extensions, excludes in compiled
                  if (not extensions or ext in extensions) and not any(p.search(rel) for p in excludes)]
        check_ast = ext == ".py" and bool(ast_rules)
        if not check_ast and not active:
            continue
        if ext == ".py":
            with tokenize.open(path) as source:
                content = source.read()
        else:
            content = path.read_text(encoding="utf-8", errors="replace")
        lines = content.splitlines()
        hits = []
        if check_ast:
            hits.extend((line, rule, "error") for line, rule in python_findings(content)
                        if rule in ast_rules or rule == "python_syntax_error")
        for lineno, line in enumerate(lines, 1):
            hits.extend((lineno, r["id"], r.get("severity", "error"))
                        for r, pattern in active if pattern.search(line))
        for lineno, rule, severity in sorted(hits):
            snippet = lines[lineno - 1] if 0 < lineno <= len(lines) else ""
            findings.append({"file": rel, "line": lineno, "rule": rule, "severity": severity,
                             "snippet": redact_line(snippet, sensitive).strip()[:120]})
    return findings


def scan_deleted_guard_lines(repo: Path, base_ref: str | None, sensitive=()) -> list[dict]:
    diff = baseline_diff(repo, "HEAD" if base_ref is None else base_ref, "-U0", "--src-prefix=a/", "--dst-prefix=b/")
    deleted_guards = []
    cur_file = ""
    old_line = None
    for raw in diff.split("\n"):
        if raw.startswith("diff --git "):
            cur_file = ""
            old_line = None
        elif old_line is None and raw.startswith("--- "):
            filename = raw[4:].rstrip("\t")
            if filename.startswith('"'):
                filename = ast.literal_eval(filename)
            cur_file = filename.removeprefix("a/")
        elif raw.startswith("@@ "):
            old_line = int(raw.split()[1][1:].split(",")[0])
        elif old_line is not None and raw.startswith("-"):
            code = raw[1:]
            if GUARD_LINE_PATTERN.search(code):
                deleted_guards.append({"file": cur_file, "old_line": old_line,
                                       "snippet": redact_line(code, sensitive).strip()[:120]})
            old_line += 1
        elif old_line is not None and raw.startswith(" "):
            old_line += 1
    return deleted_guards


def run_commands(commands: list[str], cwd: Path, sensitive=()) -> list[dict]:
    results = []
    for cmd in commands:
        t0 = time.monotonic()
        proc = subprocess.run(cmd, shell=True, cwd=cwd, capture_output=True, text=True, errors="replace")
        combined = proc.stdout + "\n" + proc.stderr
        output = combined.strip().splitlines()
        result = {
            "cmd": "\n".join(redact_line(line, sensitive) for line in cmd.splitlines()),
            "exit_code": proc.returncode,
            "duration_sec": round(time.monotonic() - t0, 2),
            "output_tail": "\n".join(redact_line(line, sensitive) for line in output[-25:]),
        }
        if re.search(r"^Ran 0 tests in [\d.]+s\s*$", combined, re.MULTILINE):
            result["evidence_error"] = "unittest 报告运行了 0 项测试"
        results.append(result)
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="AI 自动化测试硬闸门检查")
    parser.add_argument("--repo", default=".", help="项目根目录")
    parser.add_argument("--scan-dir", default=".", help="相对 repo 的扫描目录")
    parser.add_argument("--rules", help="项目规则 JSON 路径（默认读取 <repo>/.testing-rules.json）")
    parser.add_argument("--base", help="Git 比较基线（验收默认 HEAD）")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--scan-only", action="store_true", help="仅扫描规则，不出具验收通过结论")
    mode.add_argument("--cmd", action="append", default=[], help="验收测试命令，可重复传入")
    parser.add_argument("--strict-scan", action="store_true", help="兼容原有参数，两种模式均阻断 error")
    args = parser.parse_args()

    repo = Path(args.repo).resolve()
    base = args.base
    if base is None and not args.scan_only:
        base = "HEAD"
    issues = []
    findings, deleted, commands = [], [], []
    rules_status, scan_status, diff_status, command_status = "failed", "not_run", "not_run", "not_run"
    try:
        rules = BUILTIN_RULES + load_project_rules(repo, args.rules)
        rules_status = "loaded" if args.rules is not None or (repo / ".testing-rules.json").exists() else "not_configured"
        sensitive = sensitive_patterns(rules)
        scan_status = "failed"
        findings = scan_rules((repo / args.scan_dir).resolve(), repo, rules)
        scan_status = "completed"
        if base is not None:
            diff_status = "failed"
            deleted = scan_deleted_guard_lines(repo, base, sensitive)
            diff_status = "completed"
        if not args.scan_only:
            if not args.cmd or not all(cmd.strip() for cmd in args.cmd):
                issues.append("验收至少需要一条非空 --cmd")
            else:
                command_status = "failed"
                commands = run_commands(args.cmd, repo, sensitive)
                if all(c["exit_code"] == 0 and "evidence_error" not in c for c in commands):
                    command_status = "passed"
                else:
                    issues.append("测试命令失败或未产生测试证据")
    except (ValueError, OSError, SyntaxError) as exc:
        issues.append(str(exc))

    errors = sum(f["severity"] == "error" for f in findings)
    passed = not issues and errors == 0
    report = {
        "mode": "scan_only" if args.scan_only else "acceptance",
        "gate_passed": None if args.scan_only else passed,
        "rules_status": rules_status, "scan_status": scan_status, "base": base,
        "diff_status": diff_status, "command_status": command_status, "errors": issues,
        "rule_errors": errors, "rule_warnings": len(findings) - errors,
        "findings": findings,
        "deleted_guard_lines_count": len(deleted) if diff_status == "completed" else None,
        "deleted_guard_lines": deleted, "commands": commands,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())

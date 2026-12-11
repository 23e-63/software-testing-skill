#!/usr/bin/env python3
"""硬闸门校验脚本：通用反作弊扫描 + 项目自定义高危规则 + Diff删行保护检测 + 真实命令执行。"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

IGNORE_DIRS = {
    ".git", "node_modules", ".venv", "venv", "__pycache__",
    "dist", "build", ".pytest_cache", ".ruff_cache", ".mypy_cache",
}

BUILTIN_RULES: list[dict] = [
    {"id": "bare_except", "severity": "error", "extensions": [".py"], "pattern": r"^\s*except\s*:\s*(#.*)?$"},
    {"id": "silent_except_pass", "severity": "error", "extensions": [".py"], "pattern": r"except\s+Exception.*:\s*pass\b"},
    {"id": "placeholder_assert_true", "severity": "error", "extensions": [".py"], "pattern": r"^\s*assert\s+True\s*$"},
    {"id": "dangerous_eval", "severity": "error", "extensions": [".py"], "pattern": r"\beval\s*\("},
    {"id": "flaky_wait_timeout", "severity": "warn", "extensions": [".ts", ".tsx", ".js", ".jsx"], "pattern": r"waitForTimeout\s*\("},
    {"id": "unconditional_skip", "severity": "warn", "extensions": [".ts", ".tsx", ".js", ".jsx"], "pattern": r"\b(?:test|it|describe)\.skip\s*\("},
]

# 人机协作断点：被删除行命中保护性关键字时，强制列入删行复核清单
GUARD_LINE_PATTERN = re.compile(
    r"\b(if|elif|raise|assert|return|except|break|auth|login_required|admin_required|"
    r"permission|assess_risk|encrypt|user_id|timeout|max_iter|limit)\b"
)


def load_project_rules(repo: Path, rules_path: str | None) -> list[dict]:
    candidate = Path(rules_path) if rules_path else (repo / ".testing-rules.json")
    if not candidate.exists():
        return []
    try:
        data = json.loads(candidate.read_text(encoding="utf-8"))
        return data.get("rules", []) if isinstance(data, dict) else []
    except (OSError, json.JSONDecodeError) as exc:
        print(f"[WARN] 读取项目规则文件失败 ({candidate}): {exc}", file=sys.stderr)
        return []


def scan_rules(scan_root: Path, repo_root: Path, rules: list[dict]) -> list[dict]:
    compiled = []
    for r in rules:
        compiled.append(
            {
                "id": r["id"],
                "severity": r.get("severity", "error"),
                "description": r.get("description", r["id"]),
                "extensions": {e.lower() for e in r.get("extensions", [])},
                "pattern": re.compile(r["pattern"]),
                "exclude_paths": [re.compile(ep) for ep in r.get("exclude_paths", [])],
            }
        )

    findings: list[dict] = []
    for path in sorted(scan_root.rglob("*")):
        if any(part in IGNORE_DIRS for part in path.parts) or not path.is_file():
            continue
        ext = path.suffix.lower()
        rel = path.relative_to(repo_root).as_posix() if path.is_relative_to(repo_root) else path.as_posix()
        active = [
            c for c in compiled
            if (not c["extensions"] or ext in c["extensions"])
            and not any(ep.search(rel) for ep in c["exclude_paths"])
        ]
        if not active:
            continue
        try:
            lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError:
            continue
        for lineno, line in enumerate(lines, start=1):
            for rule in active:
                if rule["pattern"].search(line):
                    findings.append(
                        {
                            "file": rel,
                            "line": lineno,
                            "rule": rule["id"],
                            "severity": rule["severity"],
                            "snippet": line.strip()[:120],
                        }
                    )
    return findings


def scan_deleted_guard_lines(repo: Path, base_ref: str | None) -> list[dict]:
    """扫描 git diff 中被删除的保护性语句，辅助人机协作删行复核。"""
    cmd = ["git", "diff", "-U0"] + ([base_ref] if base_ref else ["HEAD"])
    try:
        res = subprocess.run(cmd, cwd=repo, capture_output=True, text=True, timeout=10, check=False)
        if res.returncode != 0:
            return []
    except (OSError, subprocess.SubprocessError):
        return []

    deleted_guards: list[dict] = []
    cur_file = ""
    old_line = 0
    hunk_re = re.compile(r"^@@ -(\d+)")

    for raw in res.stdout.splitlines():
        if raw.startswith("--- a/"):
            cur_file = raw[6:].strip()
        elif raw.startswith("@@ "):
            m = hunk_re.match(raw)
            old_line = int(m.group(1)) if m else 0
        elif raw.startswith("-") and not raw.startswith("---"):
            code = raw[1:]
            if GUARD_LINE_PATTERN.search(code):
                deleted_guards.append(
                    {
                        "file": cur_file,
                        "old_line": old_line,
                        "snippet": code.strip()[:120],
                    }
                )
            old_line += 1
    return deleted_guards


def run_commands(commands: list[str], cwd: Path) -> list[dict]:
    results: list[dict] = []
    for cmd in commands:
        t0 = time.monotonic()
        proc = subprocess.run(cmd, shell=True, cwd=cwd, capture_output=True, text=True, check=False)
        elapsed = round(time.monotonic() - t0, 2)
        combined = (proc.stdout + "\n" + proc.stderr).strip()
        tail = "\n".join(combined.splitlines()[-25:])
        results.append(
            {
                "cmd": cmd,
                "exit_code": proc.returncode,
                "duration_sec": elapsed,
                "output_tail": tail,
            }
        )
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="AI 自动化测试硬闸门检查")
    parser.add_argument("--repo", default=".", help="项目根目录")
    parser.add_argument("--scan-dir", default=".", help="相对 repo 的扫描目录")
    parser.add_argument("--rules", default=None, help="项目自定义规则 JSON 路径（默认读取 <repo>/.testing-rules.json）")
    parser.add_argument("--base", default=None, help="git diff 对比基线（用于删行保护扫描，默认 HEAD）")
    parser.add_argument("--cmd", action="append", default=[], help="要执行的真实测试命令（可多次传入）")
    parser.add_argument("--strict-scan", action="store_true", help="命中任意 error 级扫描规则即阻断失败")
    args = parser.parse_args()

    repo = Path(args.repo).resolve()
    scan_root = (repo / args.scan_dir).resolve()

    all_rules = BUILTIN_RULES + load_project_rules(repo, args.rules)
    findings = scan_rules(scan_root, repo, all_rules)
    error_findings = [f for f in findings if f["severity"] == "error"]
    deleted_guards = scan_deleted_guard_lines(repo, args.base)
    cmd_results = run_commands(args.cmd, cwd=repo)

    failed_cmds = [r for r in cmd_results if r["exit_code"] != 0]
    gate_passed = (len(failed_cmds) == 0) and (not args.strict_scan or len(error_findings) == 0)

    report = {
        "gate_passed": gate_passed,
        "rule_errors": len(error_findings),
        "rule_warnings": len(findings) - len(error_findings),
        "findings": findings[:30],
        "deleted_guard_lines_count": len(deleted_guards),
        "deleted_guard_lines": deleted_guards[:30],
        "commands": cmd_results,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if gate_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())

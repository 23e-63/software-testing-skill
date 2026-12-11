#!/usr/bin/env python3
"""确定性项目画像探测：识别技术栈、项目契约文档、变更范围、Profile 及建议风险等级(L1/L2/L3)。"""
from __future__ import annotations

import argparse
import ast
import json
import re
import subprocess
from pathlib import Path

if __package__:
    from .git_baseline import baseline_diff
else:
    from git_baseline import baseline_diff

IGNORE_DIRS = {
    ".git", "node_modules", ".venv", "venv", "__pycache__",
    "dist", "build", ".pytest_cache", ".ruff_cache", ".mypy_cache",
}

L3_PATH_KEYWORDS = (
    "auth", "login", "admin", "permission", "security", "safety", "encrypt",
    "pay", "billing", "order", "wallet", "money", "migration", "models",
    "db_init", "routes", "solver", "prompt", "llm", "audit",
)
L1_ONLY_EXTENSIONS = {".md", ".txt", ".css", ".scss", ".svg", ".json", ".yml", ".yaml"}


def _read_text_safe(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="ignore").lower()
    except OSError:
        return ""


def _git_changed_files(root: Path, base_ref: str | None) -> list[str]:
    if base_ref is not None:
        diff = baseline_diff(root, base_ref, "--name-only", "--no-renames", "-z")
        cmd = ["git", "ls-files", "--others", "--exclude-standard", "-z"]
    else:
        diff = ""
        cmd = ["git", "status", "--porcelain=v1", "-z", "--no-renames", "--untracked-files=all"]
    try:
        output = subprocess.run(cmd, cwd=root, capture_output=True, text=True, errors="surrogateescape",
                                timeout=10, check=True).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        if base_ref is not None:
            raise ValueError("无法读取 Git 工作区变更") from exc
        return []
    entries = [entry for entry in output.split("\0") if entry]
    if base_ref is None:
        return sorted(entry[3:] for entry in entries)
    return sorted(set(entries).union(p for p in diff.split("\0") if p))


def suggest_risk_tier(changed_files: list[str]) -> tuple[str, list[str]]:
    if not changed_files:
        return "L2", ["未检测到未提交或基线差异文件，默认按 L2 标准验证"]
    l3_hits = [f for f in changed_files if any(k in f.lower() for k in L3_PATH_KEYWORDS)]
    if l3_hits:
        return "L3", [f"命中高风险路径: {', '.join(l3_hits[:5])}"]
    if any(f.startswith(".github/workflows/") or Path(f).name == ".testing-rules.json"
           for f in changed_files):
        return "L2", ["涉及 CI 或验收规则"]
    if all(Path(f).suffix.lower() in L1_ONLY_EXTENSIONS for f in changed_files):
        return "L1", ["仅涉及文档/样式/静态配置类文件"]
    return "L2", ["常规业务代码变更"]


PROFILE_DEPENDENCIES = {
    "python-web-api": {"flask", "fastapi", "django", "starlette"},
    "ai-rag-agent": {"openai", "anthropic", "langchain", "llama-index", "sentence-transformers",
                     "flagembedding", "ragas", "promptfoo"},
    "frontend-ui": {"react", "vue", "svelte", "next", "vite", "playwright", "@playwright/test", "cypress"},
    "algorithm-opt": {"ortools", "pulp", "scipy", "gurobi", "gurobipy", "networkx", "cvxpy", "numba"},
}
RUNNER_PACKAGES = {"pytest": {"pytest"}, "playwright": {"playwright", "@playwright/test"},
                   "vitest": {"vitest"}, "jest": {"jest"}}


def manifest_packages(path: Path) -> set[str]:
    content = _read_text_safe(path)
    if path.name.lower() in {"package.json", "package-lock.json"}:
        try:
            data = json.loads(content)
        except ValueError:
            return set()
        if not isinstance(data, dict):
            return set()
        if path.name.lower() == "package-lock.json" and isinstance(data.get("packages"), dict):
            data = data["packages"].get("", data)
        if not isinstance(data, dict):
            return set()
        packages = set()
        for field in ("dependencies", "devdependencies", "peerdependencies", "optionaldependencies"):
            if isinstance(data.get(field), dict):
                packages.update(data[field])
        return packages
    if path.name.lower() == "requirements.txt":
        return set(re.findall(r"^\s*([a-z0-9][a-z0-9_.-]*)", content, re.MULTILINE))
    if path.name.lower() == "cmakelists.txt":
        return set(re.findall(r"(?im)^\s*find_package\s*\(\s*([a-z0-9_.-]+)", content))
    if path.name.lower() == "poetry.lock":
        return set(re.findall(r'(?m)^name\s*=\s*"([^"]+)"', content))

    # 只读 pyproject 的依赖声明和 pytest 配置，兼容无 tomllib 的 Python 3.9。
    packages = set()
    section = ""
    in_array = False
    for raw in content.splitlines():
        line = raw.partition("#")[0].strip()
        if line.startswith("["):
            section = line.strip("[] ")
            in_array = False
            if section.startswith("tool.pytest."):
                packages.add("pytest")
            continue
        key, _, value = line.partition("=")
        if re.fullmatch(r"tool\.poetry(?:\.group\.[^.]+)?\.(?:dev-)?dependencies", section):
            packages.add(key.strip(" '\""))
        elif in_array or ((section == "project" and key.strip() == "dependencies")
                          or section in ("project.optional-dependencies", "dependency-groups")):
            declaration = line if in_array else value
            packages.update(re.findall(r"""['"]([a-z0-9_.-]+)(?=['"\[<>=!~; @])""", declaration))
            in_array = not declaration.rstrip().endswith("]") and (in_array or "[" in declaration)
    return packages


def testing_imports(path: Path) -> set[str]:
    try:
        tree = ast.parse(path.read_bytes())
    except (OSError, SyntaxError, ValueError):
        return set()
    imports = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.add(node.module.split(".")[0])
    return imports & {"unittest", "pytest"}


def detect_tools(root: Path, paths: list[str], manifests: list[str]) -> tuple[dict, dict]:
    profiles = {}
    runners = {}

    def record(mapping, key, evidence):
        examples = mapping.setdefault(key, [])
        if len(examples) < 5 and evidence not in examples:
            examples.append(evidence)

    for rel in manifests:
        packages = manifest_packages(root / rel)
        for mapping, catalog in [(profiles, PROFILE_DEPENDENCIES), (runners, RUNNER_PACKAGES)]:
            for key, candidates in catalog.items():
                matches = sorted(packages & candidates)
                if matches:
                    record(mapping, key, f"{rel} ({', '.join(matches)})")

    for rel in paths:
        path = Path(rel.lower())
        if path.suffix in {".html", ".css", ".tsx", ".jsx", ".vue", ".svelte"}:
            record(profiles, "frontend-ui", rel)
        tokens = set(re.findall(r"[a-z0-9]+", str(path.with_suffix(""))))
        source = path.suffix in {".py", ".ts", ".tsx", ".js", ".cpp", ".cc", ".hpp", ".h"}
        if path.suffix == ".py" and tokens & {"routes", "api"}:
            record(profiles, "python-web-api", rel)
        if ((source and tokens & {"rag", "agent", "agents", "prompt", "prompts"})
                or "prompts" in path.parts[:-1] or "eval/cases/" in rel.lower()):
            record(profiles, "ai-rag-agent", rel)
        if source and tokens & {"solver", "vrp", "tsp", "optim", "optimizer", "optimization",
                                "heuristic", "scheduler"}:
            record(profiles, "algorithm-opt", rel)
        if path.suffix == ".py" and ("tests" in path.parts or path.name.startswith("test")
                                     or path.name.endswith("_test.py") or path.name == "conftest.py"):
            for runner in sorted(testing_imports(root / rel)):
                record(runners, runner, rel)
        if path.name in {"pytest.ini", ".pytest.ini", "conftest.py"}:
            record(runners, "pytest", rel)
        for runner in ("playwright", "vitest", "jest"):
            if path.name.startswith(runner + ".config."):
                record(runners, runner, rel)
        if path.name == "cmakelists.txt" and re.search(
            r"\b(?:enable_testing\s*\(|include\s*\(\s*ctest\b|add_test\s*\()", _read_text_safe(root / rel)
        ):
            record(runners, "ctest", rel)
    return profiles, runners


def detect(root: Path, base_ref: str | None = None) -> dict:
    root = root.resolve()
    if not root.is_dir():
        raise ValueError("目标仓库目录不存在")
    files: list[Path] = []
    for p in root.rglob("*"):
        if any(part in IGNORE_DIRS for part in p.relative_to(root).parts):
            continue
        if p.is_file():
            files.append(p)

    suffixes = {p.suffix.lower() for p in files}
    rel_paths = sorted(p.relative_to(root).as_posix() for p in files)

    manifest_candidates = {
        "pyproject.toml", "requirements.txt", "package.json",
        "cmakelists.txt", "poetry.lock", "package-lock.json",
    }
    found_manifests = sorted(rp for rp in rel_paths if Path(rp).name.lower() in manifest_candidates)

    context_docs = sorted(
        rp for rp in rel_paths
        if Path(rp).name.lower() in {
            "agents.md", "claude.md", "contributing.md", ".testing-rules.json",
            "openapi.yaml", "openapi.json",
        }
        or "接口清单" in rp
    )

    languages: list[str] = []
    if ".py" in suffixes:
        languages.append("python")
    if suffixes & {".ts", ".tsx", ".js", ".jsx", ".vue"}:
        languages.append("javascript/typescript")
    if suffixes & {".cpp", ".cc", ".hpp", ".h"}:
        languages.append("c++")

    profiles, runners = detect_tools(root, rel_paths, found_manifests)

    changed = _git_changed_files(root, base_ref)
    risk_tier, risk_reasons = suggest_risk_tier(changed)

    return {
        "repo_root": str(root),
        "languages": languages,
        "detected_profiles": sorted(profiles),
        "profile_evidence": profiles,
        "recommended_profile_files": [f"profiles/{p}.md" for p in sorted(profiles)],
        "test_runners": sorted(runners),
        "runner_evidence": runners,
        "context_anchors": {
            "contract_and_rule_docs": context_docs[:20],
            "dependency_manifests": found_manifests[:10],
        },
        "suggested_risk_tier": risk_tier,
        "risk_reasons": risk_reasons,
        "changed_files": changed[:50],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="探测项目画像与建议风险等级")
    parser.add_argument("repo", nargs="?", default=".", help="目标仓库根目录")
    parser.add_argument("--base", default=None, help="可选 git 对比基线（如 main 或 HEAD~1）")
    args = parser.parse_args()
    try:
        result = detect(Path(args.repo), args.base)
    except ValueError as exc:
        parser.exit(1, f"{exc}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

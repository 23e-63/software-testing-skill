#!/usr/bin/env python3
"""确定性项目画像探测：识别技术栈、项目契约文档、变更范围、Profile 及建议风险等级(L1/L2/L3)。"""
from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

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
    try:
        if base_ref:
            cmd = ["git", "diff", "--name-only", base_ref]
            res = subprocess.run(cmd, cwd=root, capture_output=True, text=True, timeout=5, check=False)
            if res.returncode == 0:
                return [line.strip() for line in res.stdout.splitlines() if line.strip()]
        res = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if res.returncode != 0:
            return []
        files: list[str] = []
        for line in res.stdout.splitlines():
            if len(line) > 3:
                path_part = line[3:].strip()
                if " -> " in path_part:
                    path_part = path_part.split(" -> ")[-1].strip()
                files.append(path_part)
        return files
    except OSError:
        return []
    except subprocess.SubprocessError:
        return []


def suggest_risk_tier(changed_files: list[str]) -> tuple[str, list[str]]:
    if not changed_files:
        return "L2", ["未检测到未提交或基线差异文件，默认按 L2 标准验证"]
    l3_hits = [f for f in changed_files if any(k in f.lower() for k in L3_PATH_KEYWORDS)]
    if l3_hits:
        return "L3", [f"命中高风险路径: {', '.join(l3_hits[:5])}"]
    if all(Path(f).suffix.lower() in L1_ONLY_EXTENSIONS for f in changed_files):
        return "L1", ["仅涉及文档/样式/静态配置类文件"]
    return "L2", ["常规业务代码变更"]


def detect(root: Path, base_ref: str | None = None) -> dict:
    root = root.resolve()
    files: list[Path] = []
    for p in root.rglob("*"):
        if any(part in IGNORE_DIRS for part in p.parts):
            continue
        if p.is_file():
            files.append(p)

    suffixes = {p.suffix.lower() for p in files}
    names = {p.name.lower() for p in files}
    rel_paths = [p.relative_to(root).as_posix() for p in files]
    rel_lower = [rp.lower() for rp in rel_paths]

    manifest_candidates = {
        "pyproject.toml", "requirements.txt", "package.json",
        "cmakelists.txt", "poetry.lock", "package-lock.json",
    }
    found_manifests = sorted(rp for rp in rel_paths if Path(rp).name.lower() in manifest_candidates)
    manifest_blob = "\n".join(_read_text_safe(root / rp) for rp in found_manifests[:10])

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

    profiles: list[str] = []
    runners: list[str] = []

    if any(k in manifest_blob for k in ("flask", "fastapi", "django", "starlette")) or any(
        ("routes" in rp or "api" in rp) and rp.endswith(".py") for rp in rel_lower
    ):
        profiles.append("python-web-api")

    if any(
        k in manifest_blob
        for k in (
            "openai", "anthropic", "langchain", "llama-index",
            "sentence-transformers", "flagembedding", "ragas", "promptfoo",
        )
    ) or any(k in rp for rp in rel_lower for k in ("prompt", "rag", "agent", "eval/cases")):
        profiles.append("ai-rag-agent")

    if (
        "package.json" in names
        and any(k in manifest_blob for k in ("react", "vue", "svelte", "next", "vite", "playwright", "cypress"))
    ) or bool(suffixes & {".tsx", ".jsx", ".vue"}):
        profiles.append("frontend-ui")

    if any(
        k in manifest_blob for k in ("ortools", "pulp", "scipy", "gurobi", "networkx", "cvxpy", "numba")
    ) or any(k in rp for rp in rel_lower for k in ("solver", "vrp", "tsp", "optim", "heuristic", "scheduler")):
        profiles.append("algorithm-opt")

    if "pytest" in manifest_blob or any(n.startswith("test_") for n in names):
        runners.append("pytest")
    if "playwright" in manifest_blob or any("playwright.config" in n for n in names):
        runners.append("playwright")
    if "vitest" in manifest_blob:
        runners.append("vitest")
    elif "jest" in manifest_blob:
        runners.append("jest")
    if "cmakelists.txt" in names:
        runners.append("ctest")

    changed = _git_changed_files(root, base_ref)
    risk_tier, risk_reasons = suggest_risk_tier(changed)

    return {
        "repo_root": str(root),
        "languages": languages,
        "detected_profiles": profiles,
        "recommended_profile_files": [f"profiles/{p}.md" for p in profiles],
        "test_runners": runners,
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
    print(json.dumps(detect(Path(args.repo), args.base), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

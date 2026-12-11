"""两条 CLI 共用的 Git 基线比较，支持提交和首次推送的空树。"""
from __future__ import annotations

import subprocess
from pathlib import Path


def baseline_diff(repo: Path, base: str, *options: str) -> str:
    if not base.strip():
        raise ValueError("Git 比较基线不能为空")

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "-c", "core.quotePath=false", *args], cwd=repo,
            capture_output=True, text=True, encoding="utf-8", errors="surrogateescape",
            check=True, timeout=30,
        ).stdout

    try:
        tree = git("rev-parse", "--verify", "--end-of-options", base + "^{tree}").strip()
        return git("diff", "--no-ext-diff", "--no-textconv", "--no-color", *options, tree, "--")
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError(f"无法比较 Git 基线 {base!r}，请检查仓库、历史和引用。") from exc

"""Enumerate regular files within the selected repository."""
from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

IGNORE_DIRS = {
    ".git", "node_modules", ".venv", "venv", "__pycache__",
    "dist", "build", ".pytest_cache", ".ruff_cache", ".mypy_cache",
}


def in_repo_file(path: Path, root: Path) -> bool:
    if not path.is_file():
        return False
    if not path.is_symlink():
        return True
    target = path.resolve()
    return target.is_relative_to(root) and not IGNORE_DIRS.intersection(target.relative_to(root).parts)


def repo_files(root: Path, start: Path) -> Iterator[Path]:
    if not start.is_dir() or not start.is_relative_to(root):
        raise ValueError("扫描目录必须为仓库内的现有目录")
    if any(part in IGNORE_DIRS for part in start.relative_to(root).parts):
        return
    for parent, dirs, names in os.walk(start, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in IGNORE_DIRS)
        for name in sorted(names):
            path = Path(parent) / name
            # Limit discovery to the files in this checkout, including for manifests.
            if in_repo_file(path, root):
                yield path

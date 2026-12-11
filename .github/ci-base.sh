#!/usr/bin/env bash
# 在待测提交的 checkout 中输出本次事件唯一的比较基线。
set -euo pipefail
event=$1
revision=$2

if [[ "$event" == push && "$revision" =~ ^0{40}$ ]]; then
  git hash-object -w -t tree /dev/null
  exit
fi

if [[ ! "$revision" =~ ^[0-9a-fA-F]{40}$ ]]; then
  echo "Missing or invalid CI event SHA" >&2
  exit 1
fi

# 强推可能使 before 不再被分支引用。无法取回时保留失败状态。
if ! git cat-file -e "${revision}^{commit}" 2>/dev/null; then
  git fetch --no-tags origin "$revision" >&2
fi

case "$event" in
  pull_request) git merge-base "$revision" HEAD ;;
  push) git rev-parse --verify "${revision}^{commit}" ;;
  *) echo "Unsupported CI event" >&2; exit 1 ;;
esac

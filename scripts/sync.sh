#!/usr/bin/env bash
# 让本地 main 保持最新，并把当前功能分支变基到最新 main 上。
set -euo pipefail
branch=$(git rev-parse --abbrev-ref HEAD)
git fetch origin
git checkout main
git pull --ff-only origin main
if [ "$branch" != "main" ]; then
  git checkout "$branch"
  git rebase main
fi
echo "已同步：main 为最新，当前分支 $branch"

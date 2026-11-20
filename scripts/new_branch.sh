#!/usr/bin/env bash
# 用法: scripts/new_branch.sh feat/xxx   —— 从最新 main 拉出新分支
set -euo pipefail
[ $# -eq 1 ] || { echo "用法: $0 <branch-name>"; exit 1; }
git fetch origin
git checkout main
git pull --ff-only origin main
git checkout -b "$1"
echo "已从最新 main 创建分支 $1"

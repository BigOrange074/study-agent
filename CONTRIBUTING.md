# 协作流程

**规则：不直接往 `main` 推代码。每次改动：拉最新 main → 新建分支 → 本地修改并测试 → 推分支 → 发 PR → review 后合并。**

## 1. 开始新任务（从最新 main 拉分支）

```bash
git checkout main
git pull --ff-only origin main
git checkout -b feat/你的功能名        # macOS/Linux 也可用: scripts/new_branch.sh feat/xxx
```

分支命名：`feat/` 新功能，`fix/` 修 bug，`docs/` 文档，`refactor/` 重构。

## 2. 本地修改、测试、提交

```bash
uv sync --project backend
uv run --directory backend python -m unittest discover -s tests -v
git add -A
git commit -m "feat: 简要描述"
```

提交前用 `git status` 确认**没有** `backend/.env`、数据库或任何密钥。

## 3. 推送前同步最新 main

```bash
git fetch origin
git rebase origin/main                 # 或 scripts/sync.sh
git push -u origin HEAD                # rebase 后再次推送用 --force-with-lease
```

## 4. 发 PR 并合并

在 GitHub 上对 `main` 发 Pull Request，至少一名组员 review 后合并（推荐 Squash and merge）。之后：

```bash
git checkout main && git pull --ff-only origin main && git branch -d feat/你的功能名
```

## 密钥规范

- 真实密钥只放在 `backend/.env`（已被 .gitignore 忽略）或服务器环境变量里。
- 组员之间用私下渠道传递密钥，不要贴进 issue、PR、聊天群截图或代码。
- 一旦误提交了密钥：立刻到服务商控制台**作废并重新生成**，删掉提交记录并不够。

# CLAUDE.md

Learning Planning Assistant：FastAPI + SQLite 后端 + 原生前端；后端里有一个多 Agent Planning 循环（Planner → Executor → Critic + Blackboard）。
**完整背景、当前进度和待办见 [docs/HANDOFF.md](docs/HANDOFF.md)，开工前先读它；每完成一个阶段要更新它的「当前状态」和「开发日志」。**
架构以 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) 为准：保持仓库里现有的目录结构，新代码放进对应的层（api / services / agents / schemas）。

## 协作规则
- 不直接修改或推送 `main`：先拉最新 main，再建分支，在本地改完并测试通过后推分支，最后在 GitHub 上发 PR 合并（本机没有 gh CLI，PR 要在网页上创建）。
- commit、push、操作服务器前先征得用户同意。用中文和用户交流。
- 密钥只存放在 `backend/.env`（git-ignored）里。不要把密钥写进任何会被跟踪的文件，包括文档。

## 环境与命令（macOS）
- **uv、uv 管理的 Python 3.12、uv 缓存都放在项目内的 `.toolchain/`，不碰系统自带的 3.9。** 每个新 shell / 新会话先执行：
  ```bash
  source .toolchain/env.sh
  ```
  这会把 `PATH`、`UV_PYTHON_INSTALL_DIR`、`UV_CACHE_DIR` 都指到 `.toolchain/` 下。`.toolchain/` 整个被 `.gitignore` 忽略。
- 安装依赖：`uv sync --project backend`
- 测试：`uv run --directory backend python -m unittest discover -s tests -v`（测试只用 Mock，不会调用真实 API）
- 启动：`uv run --project backend python -m uvicorn app.main:app --app-dir backend --reload --host 127.0.0.1 --port 8000`

## 约定
- LLM core 在 `backend/app/agents/llm.py`，通过 `LLM_PROVIDER` 选择 mock 或 deepseek（OpenAI 兼容，`openai>=3.57,<4`）。
- 新增 Agent 时继承 `agents/base.py` 的 `Agent`，设置 `role_tag`，同时在 `MockLLM` 里为这个角色加上分支。
- Agent 输出要先用 `schemas/` 里的 pydantic 模型校验，再交给 services 使用。
- 团队其他成员用 Windows + PowerShell，文档里的命令要兼顾两种系统。

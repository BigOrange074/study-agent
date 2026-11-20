# 开发交接文档（HANDOFF）

> 用途：对话上下文满了，开新对话时把这份文档交给 Claude，或者直接说“先读 CLAUDE.md 和 docs/HANDOFF.md”，就能接着做。
> **每完成一个阶段，要更新本文件的「当前状态」和「开发日志」两节。本文件会提交到 git，不要写入任何密钥。**

最后更新：2026-11-20

---

## 1. 项目概况

| 项 | 内容 |
|---|---|
| 项目 | Learning Planning Assistant：学习规划助手，多 Agent 协作，用来学习 Planning |
| 远程仓库 | `git@github.com:msk10032/agent-project.git`（私有、小组协作，默认分支 `main`） |
| 本地路径 | `/Users/bigorange/Documents/Agent/project`（macOS）；组员多用 Windows + PowerShell |
| 技术栈 | 原生 HTML/CSS/JS 前端；FastAPI + Uvicorn；SQLite（内置 sqlite3）；uv 管理依赖；Python 3.12+ |
| LLM | 暂用 **DeepSeek**（OpenAI 兼容接口，`openai` SDK 3.x），模型 `deepseek-chat`；可以通过 `LLM_PROVIDER` 切换 |
| 架构文档 | `docs/ARCHITECTURE.md`（组员写的，以它为准） |
| 后期计划 | 部署到服务器，让 Claude 直接操作服务器（见 `docs/server-setup.md`） |

## 2. 协作规则（必须遵守）

1. 不直接改或推 `main`：先拉最新 main，再新建分支，本地修改并测试，然后推分支、在 GitHub 网页上发 PR，合并。
2. 保持本地是最新的：开工前、推送前都要同步 `origin/main`。
3. **保持仓库现有的架构**，新代码放进对应的层，不要另起一套结构。
4. 密钥只放在 `backend/.env` 或服务器环境变量里，绝不提交。
5. commit、push 等对外操作前，先征得用户同意。

## 3. 架构与文件职责

```
POST /api/planning/run {goal, max_rounds}
  → api/planning.py → services/planning.py (PlanningService)
      PlannerAgent → topo_sort → ExecutorAgent(按序, Blackboard) → CriticAgent
      Critic 不通过 → feedback 交回 Planner 重新规划（最多 max_rounds 轮）
  → agents/llm.py (LLMClient: MockLLM | DeepSeekLLM) → DeepSeek API
```

| 文件 | 作用 |
|---|---|
| `backend/app/config.py` | 路径配置；**启动时读取 `backend/.env`**（不覆盖已有环境变量）；`get_llm_provider()`、`get_deepseek_settings()` |
| `backend/app/agents/llm.py` | **LLM core**：`LLMClient` 抽象、`MockLLM`（按 `[ROLE:xxx]` 返回假数据）、`DeepSeekLLM`（`chat.completions.create`，`json_mode` 时用 `response_format=json_object`）、`make_llm()`、`LLMError` |
| `backend/app/agents/base.py` | `Agent` 基类：`role_tag`、`system_prompt`、`ask()`、`ask_json()`（容错解析 JSON） |
| `backend/app/agents/planner.py / executor.py / critic.py` | 三个角色；Planner/Critic 的输出经 pydantic 校验 |
| `backend/app/schemas/planning.py` | `Step`、`Review`、`PlanningRequest`、`PlanningEvent`、`PlanningResponse` |
| `backend/app/services/blackboard.py` | 共享黑板：results + events |
| `backend/app/services/planning.py` | `topo_sort`（检查循环、缺失、重复依赖，出错抛 `PlanError`）、`PlanningService.run()` |
| `backend/app/api/planning.py` | 路由：PlanError → 422，LLMError → 502 |
| `backend/app/main.py` | 注册 health 和 planning 两个路由 |
| `backend/tests/test_planning.py` | 拓扑排序、Mock 端到端、Critic 不通过后重规划、make_llm、.env 加载、API（mock / 缺 key 返回 502） |
| `backend/.env.example` | 配置模板：DATABASE_PATH、LLM_PROVIDER、DEEPSEEK_API_KEY/BASE_URL/MODEL |
| `scripts/new_branch.sh`、`scripts/sync.sh` | Git 协作脚本（bash） |
| `CONTRIBUTING.md`、`CLAUDE.md`、`docs/server-setup.md` | 协作流程、给 Claude 的项目说明、服务器连接说明 |

## 4. 常用命令（macOS 本机）

```bash
source .toolchain/env.sh     # uv / Python 3.12 / 缓存都在项目内，不碰系统 3.9
uv sync --project backend
uv run --directory backend python -m unittest discover -s tests -v
uv run --project backend python -m uvicorn app.main:app --app-dir backend --reload --host 127.0.0.1 --port 8000
# 浏览器打开 http://127.0.0.1:8000/docs → POST /api/planning/run
```

## 5. 环境与凭证状态

| 项 | 状态 |
|---|---|
| SSH 密钥 | ✅ `~/.ssh/id_ed25519`，已加到 GitHub，账号 BigOrange074 |
| git 身份 | ✅ 已设置全局 user.name / user.email |
| uv / Python | ✅ uv 可执行文件、uv 安装的 Python 3.12.16、uv 缓存，全部搬进了项目内 `.toolchain/`（`.gitignore` 忽略）。系统自带的 3.9（`/usr/bin/python3`、`~/Library/Python/3.9`）保持原样未改动。每个新 shell 先 `source .toolchain/env.sh` |
| DeepSeek key | ✅ 存在本地 `backend/.env`（chmod 600，git-ignored），已用真实调用验证 |
| gh CLI | ❌ 没有安装，PR 要在 GitHub 网页上创建 |
| 服务器 | ❌ 用户还没提供；配置方法见 `docs/server-setup.md` |

## 6. 当前状态（新对话从这里接手）

- 当前分支：`feat/planning-agents-deepseek`，基于 `origin/main@9296165`
- 测试：11/11 通过（原有 3 个 + 新增 8 个）
- 真实 DeepSeek 调用：一轮就通过了，Planner 产出 7 个带依赖的步骤
- 提交和推送状态：以 `git status`、`git log origin/main..HEAD` 为准

### 下一步待办

1. 推送 `feat/planning-agents-deepseek`，在 GitHub 上发 PR 合并到 main，请组员 review。
2. 建议：DeepSeek key 在对话里以明文出现过，可以考虑到 DeepSeek 控制台重新生成一个，再更新 `backend/.env`。
3. 前端接入：在 `frontend/js/api.js` 封装 `POST /api/planning/run`，在页面上展示步骤、结果和审查意见。
4. 规划结果入库：在 `models/` 和 `db.py` 定义表，保存 goal、plan 和 results。
5. 体验优化：真实模型的一次请求要几十秒甚至几分钟，可以改成异步任务或流式输出（SSE）。
6. 学习方向：给 Executor 接工具（tool use）、让没有依赖关系的步骤并行执行、增加更多角色、做层级规划、统计 token 和耗时。
7. 服务器：用户提供 IP 和用户名后，按 `docs/server-setup.md` 部署，用 Claude 桌面应用的 SSH 会话直接操作服务器。

## 7. 开发日志

| 日期 | 内容 |
|---|---|
| 2026-11-20 | 第一版：在本地独立搭了 `src/agent_planning` 框架（Planner/Executor/Critic + Blackboard + Mock/Claude）。生成 SSH 密钥并配好 GitHub。 |
| 2026-11-20 | 发现远程已有组员的 FastAPI + SQLite + 前端架构。**放弃本地那套结构**，把代码按层迁入 `backend/app/{agents,services,schemas,api}`；LLM core 换成 DeepSeek（去掉了 Claude 实现，以后可在 `llm.py` 里加回来）；config 改为自动加载 `backend/.env`；新增 `POST /api/planning/run` 和 8 个测试；更新 README、ARCHITECTURE；新增 CONTRIBUTING、CLAUDE.md、server-setup 和本文档。 |
| 2026-11-20 | 把 uv 可执行文件、uv 管理的 Python 3.12.16、uv 缓存，从用户级目录（`~/Library/Python/3.9/bin`、`~/.local/share/uv`、`~/.cache/uv`）搬进项目内的 `.toolchain/`（整个被 `.gitignore` 忽略），卸载了之前 `pip --user` 装进系统 3.9 用户环境的 uv 包，系统自带的 3.9 恢复原状。新增 `.toolchain/env.sh`，每个新 shell 用 `source .toolchain/env.sh` 代替原来的 PATH 导出。重新 `uv sync` 并跑了 11 个测试，全部通过。 |

## 8. 新对话开场提示词（可以直接复制）

```
这是小组协作的学习规划助手项目（多 agent planning），本地路径 /Users/bigorange/Documents/Agent/project。
请先阅读 CLAUDE.md 和 docs/HANDOFF.md，了解背景、协作规则和当前进度，
然后从「6. 当前状态 / 下一步待办」继续。完成后记得更新 HANDOFF.md。
```

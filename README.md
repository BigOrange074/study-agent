# Learning Planning Assistant

原生 HTML/CSS/JavaScript 前端，FastAPI 后端，SQLite 本地数据库。

架构设计见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

材料练习：启动后访问 `/learning`，上传 PDF、DOCX、PPTX、XLSX、CSV、HTML、TXT/Markdown，通过 LangChain 结构化链提取知识点，由练习和评估两个 Agent 出题、判分及生成报告；按表现调整权重，并将错误原因假设交给后续出题。
运行、Agent prompt/tool 边界、实验结果见 [材料练习实现](docs/LEARNING_AGENTS.md)。旧固定题库 Demo 已移除。

整体业务、架构、文件解析、数据库、Agent、API 和验证说明见 [材料练习整体实现文档](docs/LEARNING_FEATURE_IMPLEMENTATION.md)。

## 目录

- `frontend/`：页面、样式、JavaScript 与静态资源。
- `backend/app/api/`：HTTP 路由。
- `backend/app/services/`：业务流程和编排。
- `backend/app/agents/`：Agent 定义、提示词及 LLM core（`llm.py`，当前接 DeepSeek）。
- `backend/app/schemas/`：输入输出结构。
- `backend/app/models/`：后续业务数据模型。
- `backend/tests/`：数据库与 API 测试。
- `docs/`：项目文档（架构、交接文档 HANDOFF、服务器连接）。
- `scripts/`：Git 协作辅助脚本（macOS/Linux）。

## 安装和启动

需要 Python 3.12+ 和 uv。在仓库根目录执行：

```powershell
uv sync --project backend
uv run --project backend python -m uvicorn app.main:app --app-dir backend --reload --host 127.0.0.1 --port 8000
```

访问 http://127.0.0.1:8000；API 文档位于 http://127.0.0.1:8000/docs。
健康检查：`GET /api/health`。

## 数据库

首次启动自动建立 `backend/data/app.db`，使用 Python 内置 sqlite3。
启动时自动创建 resources 表；数据库连接按次创建，正常提交、异常回滚，使用后关闭。
数据库路径不受启动工作目录影响。本地数据库和虚拟环境不会提交 Git。

可通过环境变量 `DATABASE_PATH` 覆盖路径，相对路径以 `backend/` 为基准。
也可以写在 `backend/.env` 中（见下节），已存在的环境变量优先。

## 模型配置（DeepSeek）与密钥

Agent 通过 `backend/app/agents/llm.py` 调用模型，`LLM_PROVIDER` 选择实现：
`mock`（离线，默认，测试使用）或 `deepseek`（OpenAI 兼容接口）。

```powershell
copy backend\.env.example backend\.env   # macOS/Linux: cp backend/.env.example backend/.env
# 编辑 backend/.env：LLM_PROVIDER=deepseek，并填写 DEEPSEEK_API_KEY
```

启动时会自动读取 `backend/.env`，不会覆盖已有的环境变量。
**`backend/.env` 已被 `.gitignore` 忽略，任何真实密钥都不能提交到仓库。**
组员各自在本地创建 `.env`，密钥通过私下渠道传递；服务器上用环境变量或服务器本地的 `.env`。

已有两条相关接口，实现都在 `backend/app/agents/` + `backend/app/services/` + `backend/app/api/` 里：

- `POST /api/planning/run`：`{"goal": "...", "max_rounds": 2}`，执行 Planner → Executor →
  Critic 循环（Critic 不通过时重新规划），返回步骤、各步结果、审查意见和事件流。
- **`POST /api/onboarding/start|clarify|select`**：最小链路 Demo，用 **LangChain** 实现。
  接收目标 → 信息不够时追问（最多一轮）→ 综合检索用户上下文和外部资源后推荐课程/视频/
  书籍（附链接、来源、关键信息）→ 用户选择 → 产出学习计划。检索目前是模拟实现
  （见 `backend/app/agents/onboarding/retrieval.py`），预留了真实爬虫/用户数据接入点。
  三步调用示例：
  ```powershell
  curl -X POST http://127.0.0.1:8000/api/onboarding/start -H "Content-Type: application/json" -d '{"goal": "我想学 Python"}'
  curl -X POST http://127.0.0.1:8000/api/onboarding/clarify -H "Content-Type: application/json" -d '{"session_id": "<上一步返回的 id>", "answers": ["零基础", "每周5小时"]}'
  curl -X POST http://127.0.0.1:8000/api/onboarding/select -H "Content-Type: application/json" -d '{"session_id": "<同上>", "option_ids": ["<推荐结果里的 option_id>"]}'
  ```

可在 http://127.0.0.1:8000/docs 直接试用以上接口，也可以打开 http://127.0.0.1:8000/onboarding
（或从首页侧边栏点"学习规划"）用页面点击体验完整流程。

## 测试

在仓库根目录执行，测试使用临时数据库：

```powershell
uv run --directory backend python -m unittest discover -s tests -v
```

## 前端原型

首页来自原 ai-study-workbench.html，现位于 frontend/index.html，保留内嵌样式和脚本。
对话、学习进度等目前为前端模拟数据，尚未接入真实模型或数据库业务接口。
frontend/js/ 中的文件保留供后续接口接入使用，当前首页不引用这些文件。

## 协作与交接

- 分支和 PR 流程见 [CONTRIBUTING.md](CONTRIBUTING.md)。
- 开发进度与交接见 [docs/HANDOFF.md](docs/HANDOFF.md)。
- 连接服务器见 [docs/server-setup.md](docs/server-setup.md)。

## 网络资源模块

本地资源表及基础 CRUD、五个备用 LangChain tools 已实现（见 [资源模块说明](docs/RESOURCES.md)）。
已接入三个真实检索渠道（本机 Chrome 小红书、Apify 小红书、YouTube Data API），默认关闭，
走离线模拟数据；不希望使用付费接口时启用 `local_xhs`，首次使用需手动登录一次独立 Chrome profile；
怎么开启、各自的已知限制，见 [外部资源检索说明](docs/EXTERNAL_RESOURCES.md)。

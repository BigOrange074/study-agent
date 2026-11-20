# Learning Planning Assistant 架构设计

状态：基础框架已实现；Planning 多 Agent 循环（Planner / Executor / Critic）已接入，LLM 暂用 DeepSeek；具体业务功能待确认。

## 1. 技术与部署

- 前端：原生 HTML、CSS、JavaScript，使用浏览器 ES Modules，不使用前端框架和构建工具。
- 后端：Python 3.12+、FastAPI、Uvicorn。
- 数据库：SQLite，通过 Python 内置 sqlite3 访问，暂不引入 ORM。
- 部署：一个 FastAPI 服务同时提供静态页面和业务 API。页面与接口同源，当前无需跨域配置。
- 依赖：使用 uv 管理 Python 依赖，backend/uv.lock 用于复现依赖版本。

## 2. 目录与职责

```text
agent-project/
├── frontend/
│   ├── index.html           # 页面入口
│   ├── css/style.css        # 页面样式
│   ├── js/main.js           # 初始化、交互和渲染
│   ├── js/api.js            # fetch 请求封装
│   └── assets/              # 图片和图标
├── backend/
│   ├── app/
│   │   ├── api/             # HTTP 路由、接收请求和返回结果
│   │   ├── services/        # 业务规则、工作流及 Agent 协作编排
│   │   │   ├── planning.py  # PlanningService 主循环 + topo_sort
│   │   │   └── blackboard.py# 共享黑板
│   │   ├── agents/          # Agent 定义、提示词及模型调用
│   │   │   ├── llm.py       # LLM core：LLMClient / MockLLM / DeepSeekLLM / make_llm
│   │   │   ├── base.py      # Agent 基类（role_tag + system_prompt + JSON 解析）
│   │   │   └── planner.py / executor.py / critic.py
│   │   ├── schemas/         # API 和 Agent 的输入输出结构（planning.py）
│   │   ├── models/          # 后续业务数据模型，当前为空
│   │   ├── config.py        # 路径和环境变量配置
│   │   ├── db.py            # SQLite 连接与事务管理
│   │   └── main.py          # 应用入口、启动初始化和静态文件挂载
│   ├── tests/               # 数据库、接口和静态资源测试
│   ├── data/app.db          # 运行时自动创建，不提交 Git
│   ├── pyproject.toml       # 依赖和项目配置
│   ├── uv.lock              # 依赖锁文件
│   ├── .env.example         # 环境变量配置示例
│   └── .env                 # 本地配置与密钥，不提交 Git
├── docs/                    # 架构、交接(HANDOFF)、服务器连接文档
├── scripts/                 # Git 协作脚本
├── CLAUDE.md / CONTRIBUTING.md
├── .gitignore
└── README.md                # 安装、启动和测试说明
```

## 3. 请求流程与模块边界

```text
浏览器加载 HTML / CSS / JS
            ↓
main.js 处理交互 → api.js 发起 /api/... 请求
                              ↓
                         api/ 路由
                              ↓
                       services/ 业务流程
                         ↙          ↘
                  agents/ 模型任务   db.py → SQLite
                         ↓
                    外部模型服务
```

- main.py 提供 `/` 页面和 `/static/` 静态资源，业务 API 统一使用 `/api` 前缀。
- api/ 保持简洁，后续通过 schemas/ 定义请求和响应，通过 services/ 执行业务。
- services/ 决定执行顺序、分支、校验、保存和结束条件；agents/ 负责需要模型理解与决策的子任务。
- agents/ 的结果需要经过结构和业务校验（pydantic schemas），才能用于后续操作。
- 所有 Agent 只依赖 `LLMClient` 接口，由 `LLM_PROVIDER` 选择实现（mock / deepseek），更换模型只改 `llm.py`。
- 前端通过 API 访问数据，不直接访问数据库；模型密钥仅保存在后端环境中。
- models/ 是后续数据结构的预留位置，不代表已接入 ORM。业务表与建表方式在字段确定后补充。

## 4. SQLite 与数据共享

默认数据库为 backend/data/app.db。启动时自动创建目录和数据库文件，当前没有业务表或示例数据。

每次使用创建独立连接，启用外键检查；正常退出提交事务，出现异常回滚，最后关闭连接。
默认路径以源文件位置计算，不依赖启动目录。DATABASE_PATH 可以覆盖路径，相对值以 backend/ 为基准。

本地 backend/.env 不提交 Git；config.py 启动时自动读取它（不覆盖已有环境变量），.env.example 为模板。模型密钥只存在于 .env 或服务器环境变量中。

共享代码时忽略 backend/data/，组员启动后会得到自己的数据库。若后续需要共享示例数据，可以增加受 Git 管理的 backend/seed.db，并在首次启动时复制为运行数据库；该机制目前尚未实现。

## 5. Planning 多 Agent 流程

```text
POST /api/planning/run {goal}
        ↓
PlanningService ─► PlannerAgent 拆解为带依赖的步骤 ─► topo_sort 校验/排序
        ↓
ExecutorAgent 按顺序执行每步（读取依赖步骤的结果，写入 Blackboard）
        ↓
CriticAgent 审查 ─ 通过 → 返回结果
        └─ 不通过 → 反馈交给 Planner 重新规划（最多 max_rounds 轮）
```

Planner/Critic 使用 JSON 模式输出并经 pydantic 校验；结构不合法返回 502，计划存在循环/缺失/重复依赖返回 422。
当前步骤串行执行、结果不落库；接口为同步调用，真实模型下一次请求可能需要数十秒到数分钟。

## 6. 当前实现与后续范围

已实现：

- 首页采用学习工作台 HTML 原型，保留其内嵌样式、脚本和模拟数据。
- frontend/js/api.js 和 main.js 保留为后续接入位置，目前首页未引用它们，也未接入真实模型或数据库业务接口。
- GET /api/health 检查数据库连接；成功返回状态，数据库不可用时返回 503。
- /docs 提供 FastAPI 交互式接口文档。
- 数据库持久化、中文读写、异常回滚、路径定位、接口和静态资源测试。

待确认后实现：

- 学习助手的具体业务场景、页面与业务 API。
- 更多 Agent 角色、工具调用（tool use）、无依赖步骤并行执行。
- 规划结果入库、前端接入 /api/planning/run、长任务异步化/流式输出。
- 业务表、数据初始化及后续表结构变更方式。

当前采用单服务结构，暂不引入 Redis、任务队列、微服务或专门的 Agent 框架。出现明确需求后再扩展。

## 7. 启动与验证

在仓库根目录执行：

```powershell
uv sync --project backend
uv run --project backend python -m uvicorn app.main:app --app-dir backend --reload --host 127.0.0.1 --port 8000
```

页面：http://127.0.0.1:8000

接口文档：http://127.0.0.1:8000/docs

运行测试（使用临时数据库）：

```powershell
uv run --directory backend python -m unittest discover -s tests -v
```

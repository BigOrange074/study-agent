# Learning Planning Assistant 架构设计

工作台计划管理（2026-11-23，多计划并行版）：学习工作台支持多条计划同时生效（`study_plans.status='active'` 不设数量上限），不是"同一时间只有一条"。侧栏通过 `GET /api/study-plan/plans` 列出所有生效计划，先按置顶时间、再按创建 ID 倒序排列；`GET /api/study-plan/today` 跨这些计划合并"今日安排"。`POST /api/study-plan/plans/{id}/pin` 只改 `pinned_at`，只影响排序；`DELETE /api/study-plan/plans/{id}` 通过外键级联清理该计划步骤、笔记、消息，真正永久删除——没有"切换唯一 active 计划"这个概念，所以没有 `/activate` 端点，删除一条计划也不需要"挑一条顶上"，其余计划不受影响。旧数据库启动时补充 `pinned_at` 列，不清空数据。前端删除需用户确认；辅导对话按 `plan_id` 隔离，每条计划各自一份聊天记录。

当前保留原 Planning 与 Onboarding 模块，新增独立材料练习模块 `/learning`。材料提取链、练习 Agent 和评估 Agent 通过知识点、题目、评分及建议记录串联；工具顺序固定，不宣称自主规划。完整业务架构见 [材料练习整体实现](LEARNING_FEATURE_IMPLEMENTATION.md)。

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
│   ├── index.html           # 学习工作台（/，真实数据，见第 6 节）
│   ├── onboarding.html      # 学习规划（/onboarding，见第 5 节）
│   ├── learning.html        # 材料练习（/learning）
│   ├── js/agent-stream.js   # index.html 和 onboarding.html 共用：NDJSON 流式调用 +
│   │                        # 工具调用动画卡片（ES module）
│   ├── js/main.js / api.js  # 早期占位，目前未被三个真实页面引用
│   └── assets/              # 图片和图标
├── backend/
│   ├── app/
│   │   ├── api/             # HTTP 路由、接收请求和返回结果
│   │   │   └── streaming.py # make_stream_endpoint()：NDJSON 流式接口的共享样板，
│   │   │                    # onboarding.py / study_plan.py 的 */stream 都复用
│   │   ├── services/        # 业务规则、工作流及 Agent 协作编排
│   │   │   ├── planning.py  # PlanningService 主循环 + topo_sort
│   │   │   ├── blackboard.py# 共享黑板
│   │   │   ├── onboarding.py# OnboardingService：澄清→检索推荐→选择→学习计划，会话持久化在
│   │   │   │                # onboarding_sessions 表（见第 5 节）；产出计划后自动调用 study_plan.adopt_plan()
│   │   │   ├── study_plan.py# 把计划存成"当前生效计划"并随时间追踪，工作台读写这一层（见第 6 节）
│   │   │   ├── mastery.py   # 跨来源统一的掌握度服务（concepts/concept_mastery，见第 6.1 节）
│   │   │   └── step_check.py# study_plan 节点检测：双轨出题、评分、自动插入补救步骤（见第 6.2 节）
│   │   ├── agents/          # Agent 定义、提示词及模型调用
│   │   │   ├── llm.py       # 旧 LLM core：LLMClient / MockLLM / DeepSeekLLM（给 planning.py 用）
│   │   │   ├── llm_factory.py # LangChain + DeepSeek 工厂（ChatOpenAI + structured()），
│   │   │   │                  # onboarding/workbench 共用，不是 onboarding 专属
│   │   │   ├── progress.py  # tool_call() 工具调用事件广播，onboarding/workbench 共用
│   │   │   ├── base.py      # Agent 基类（role_tag + system_prompt + JSON 解析）
│   │   │   ├── planner.py / executor.py / critic.py
│   │   │   ├── onboarding/  # LangChain 实现：clarifier / recommender / goal_planner /
│   │   │   │                # retrieval(多渠道分发) / apify_xhs / youtube(两个真实检索渠道客户端) /
│   │   │   │                # resource_cache(通用本地缓存) / external_errors(错误基类)
│   │   │   └── workbench/   # tutor.py：TutorAgent，工作台辅导（见第 6 节）
│   │   ├── schemas/         # API 和 Agent 的输入输出结构（planning.py、onboarding.py、
│   │   │                    # study_plan.py、resource.py）
│   │   ├── models/          # resource.py（resources 表）、learning.py、study_plan.py 的建表 SQL
│   │   ├── tools/           # resources.py：5 个 LangChain 工具（CRUD），见 docs/RESOURCES.md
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

## 5. Onboarding 最小链路（LangChain）

接收用户目标 → 视情况追问 → 规划检索（用户上下文 + 外部资源）→ 推荐资源供用户选择 → 产出学习计划：

```text
POST /api/onboarding/start {goal}
        ↓
ClarifierAgent 判断信息是否足够 ─ 不够 → 返回追问问题（最多 1 轮）
        │ 够                              │
        ↓                    POST /api/onboarding/clarify {session_id, answers}
RecommenderAgent：
  1) 规划检索（SearchPlan）：user_context_query + external_queries
  2) search_user_context / search_external_resources（当前为模拟实现，见下）
  3) 综合两类检索结果，为候选资源写 key_points / reason
        ↓
返回 options 列表（含 title/type/source/url/key_points/reason）供用户选择
        ↓
POST /api/onboarding/select {session_id, option_ids}
        ↓
GoalPlannerAgent：结合目标、用户上下文、选中的资源，产出 LearningPlan（带依赖的步骤）
```

- 真实实现（`LLM_PROVIDER=deepseek`）用 **LangChain**：`ChatOpenAI`（指向 DeepSeek）+
  `with_structured_output(schema, method="function_calling")`（DeepSeek 不支持 OpenAI 的严格
  `json_schema` 模式，只能走 function-calling）。工厂函数在 `backend/app/agents/llm_factory.py`
  （不是 onboarding 专属，`agents/workbench/tutor.py` 等其他模块也复用它）。
- 工具调用过程中的"开始/完成/失败"事件通过 `backend/app/agents/progress.py` 的
  `tool_call()` 上下文管理器广播；没有订阅者（同步接口、单元测试）时零开销。
  `api/streaming.py` 的 `make_stream_endpoint()` 把"开子线程跑业务逻辑 + 用队列把事件转成
  NDJSON HTTP 流"这一段抽成了公共逻辑，`api/onboarding.py` 和 `api/study_plan.py` 的
  `*/stream` 接口都复用它，前端对话里"正在调用哪个工具"的动画就是消费这些事件。
- `LLM_PROVIDER=mock` 时三个 agent 各自用确定性的 Python 逻辑返回结果，不经过 LangChain，
  保证测试离线、快速、稳定。
- **链接/来源/标题等事实字段永远来自检索结果本身**，大模型只负责在候选资源之上写
  `key_points`/`reason`，不允许它改写或编造这些字段（`RecommenderAgent._merge`）。
- `search_user_context` 仍是模拟实现，预留了真实接入点。`search_external_resources` 默认也
  是模拟实现，但已经接入三个真实渠道：`EXTERNAL_RETRIEVAL_PROVIDER` 可设为 `local_xhs`、
  `apify_xhs`、`youtube` 或逗号分隔同时启用；`local_xhs` 使用本机 Chrome 和独立登录 profile
  抓取小红书笔记正文，不调用付费接口，另外两个渠道分别调用 Apify 小红书爬虫和
  YouTube Data API，**先查本地缓存（resources 表）再决定要不要真的调用外部接口**（省钱/省
  配额），详见 `docs/EXTERNAL_RESOURCES.md`。返回结构（`UserContextSnippet`/`ExternalResource`）
  始终不变，增加新渠道或替换实现时上层代码不用改。
  外部资源的本地缓存通过通用层 `resource_cache.py`（`CacheableItem` + `search_with_cache()`）
  复用 `backend/app/services/resources.py` 的 5 个 CRUD（建表、增删改查、LangChain 工具封装，
  见 `docs/RESOURCES.md`），是另一位组员实现的通用资源表，不是 onboarding 专属——这两个渠道
  和另一位组员的"材料上传"功能（`source="upload"`）共用同一张表，用 `source` 字段区分。
- 会话状态（追问/推荐阶段的中间过程）**已持久化**在 `onboarding_sessions` 表（`models/onboarding.py`）：
  `services/onboarding.py` 的 `_Session` dataclass 只是内存里的工作对象，每次读写都走
  `_load_session()`/`_save_session()`，不再是进程内存字典，服务重启不会丢失正在进行的会话。
  这也是未来做"节点检测没过、回头重新 onboarding 一次"这类跨流程联动的前提——没有持久化，
  这类联动无从谈起。`select()` 产出 `LearningPlan` 之后，还会自动持久化成工作台的「当前生效
  计划」（见第 6 节），是另一层、另一张表，不要混淆。

## 6. 学习工作台（study_plan：把 onboarding 的产出变成可追踪的计划）

onboarding 只负责"产出一份 `LearningPlan`"；`backend/app/services/study_plan.py` 是另一层，
把它存成数据库里"当前生效的计划"并随时间追踪完成情况，首页 `/` 的工作台读写的就是这一层：

```text
OnboardingService.select() 生成 LearningPlan 成功
        ↓
study_plan.adopt_plan()：旧的 active 计划归档（不删除）→ 新计划写入 study_plans
        │  schedule_steps()：按 depends_on 的拓扑层级，把步骤顺次排到今天起的连续日期上
        │  （纯函数，不解析"每周 3 小时"这类自然语言时间预算；缺失/循环依赖兜底为无依赖）
        ↓
GET /api/study-plan/active → ActivePlanView（今日安排 / 总体进度 / 近 7 天专注分钟数 / 笔记，
                               聚合逻辑都在 service 层算好，前端直接渲染）
POST /api/study-plan/steps/{id}/complete {actual_minutes?}  → 标记完成（没传分钟数就用估算值）
POST /api/study-plan/steps/{id}/reopen                       → 取消完成
POST /api/study-plan/tutor/messages(/stream)  {message}      → TutorAgent 问答，见下
```

- 同一时间只有一条 `status='active'` 的计划；`/onboarding` 生成新计划会自动顶替旧的（归档、
  不删除），这是和用户确认过的范围：同一时间只追踪一个"当前计划"，不支持多计划并行。
- 「专注时长」不是真实计时器：步骤由 `GoalPlannerAgent` 估算 `estimated_minutes`，用户完成时
  可以确认或修改实际用了多少分钟，统计都基于这个值。
- `agents/workbench/tutor.py` 的 `TutorAgent` 陪用户执行计划：拿到目标/摘要/进度/当前步骤和
  最近几轮对话，纯问答 + 在体现出明显掌握或误区时顺手记一笔笔记（`study_plan_notes`）。
  和 `agents/onboarding/` 的三个 agent 是同一种写法（plain class + provider + mock 分支 +
  `llm_factory.structured()`），不是 `agents/base.py` 的原生 Agent 基类——这是 onboarding 一脉
  已经建立、偏离基类约定的子约定。**不触发** `agents/learning.py` 的出题逻辑（那套依赖已上传
  材料提取的知识点，和"任意话题辅导"的场景不匹配）。
- `models/study_plan.py` 新增三张表：`study_plans`、`study_plan_steps`（资源标题/链接/类型/
  简介/要点是从 `ResourceOption` 冗余快照进来的，`option_id` 格式和 `resources` 表主键对不上，
  不强行建外键；`resource_id` 则是尽力解析出的 `resources` 表主键，解析得到才有值，节点检测
  靠它判断轨道，见 6.2 节）、`study_plan_notes`，以及一张 `study_plan_messages` 存辅导对话历史。

### 6.1 跨来源统一的知识点/掌握度模型（concepts / concept_mastery）

材料练习的 `knowledge_points` 表以前自己存 `attempts/errors/streak/weight`，如果 study_plan
的节点检测再自己维护一套，同一个概念（比如"Dijkstra 不能处理负权边"）既在上传材料里学过、
又在视频步骤里学过，就会出现两份互不知道的掌握度记录。`models/concept.py` 新增 `concepts` +
`concept_mastery` 两张表，把掌握度状态从 `knowledge_points` 里移走（`knowledge_points` 现在
只留 `concept_id` 外键），`services/mastery.py` 是唯一的读写入口：

- `resolve_concept(name)`：按归一化名称（trim + 合并内部空白）大小写不敏感精确匹配去重，
  找到或创建一个 `concepts` 行。**明确的简化**：只做精确匹配，不做语义/向量相似度匹配——
  "Dijkstra 不能处理负权边"和"Dijkstra 算法的负权边局限"不会被识别成同一个概念。简单、
  确定性、可审计，匹配这个项目一直坚持的"AI 不决定流程"的风格；后续如果需要更智能的合并，
  再单独升级，不是本轮的疏漏。
- `record_attempt(concept_id, correct)`：原来内联在 `services/learning.py` 的 `submit()` 里
  的权重公式（答对且连对两次才降权重，答错直接 +2，`weight` 夹在 `[1, 10]`）原样搬到这里，
  是全局唯一一处实现。两个函数都接受可选的 `connection` 参数：调用方已经在自己的写事务里时
  传入复用，不开嵌套事务（sqlite 对同一个文件只允许一个写事务，两个 `get_connection()` 各自
  `BEGIN IMMEDIATE` 会互相等锁）。
- `services/learning.py` 和 `services/step_check.py`（见 6.2 节）都调用这里，材料练习和
  study_plan 节点检测因此共享同一份掌握度，不是两份。

### 6.2 节点掌握度检测（双轨出题 + 自动插入补救步骤）

完成一个 study_plan 步骤后，`services/step_check.py` 按确定性规则自动判断走哪条轨道——
AI 不参与"选哪条轨道"这个决策，只在被选中的轨道里生成内容：

```text
POST /api/study-plan/steps/{id}/check(/stream)
        ↓
这一步关联的资源已入库、是上传材料、且已提取完知识点？
  是 → 轨道 A（material）：完全复用材料练习流水线
       learning.create_quiz() / get_quiz() / submit()，不重新实现一遍；
       study_plan_checks.quiz_ref 只是指向 learning_quizzes.id 的指针
  否，但步骤描述或资源简介/要点有内容可用 → 轨道 B（concept）：
       新 Agent step_quiz/step_assessment（agents/learning.py 的 PROMPTS，
       复用 run_agent() 引擎），依据简介/要点出 1-2 道题，不冒充轨道 A
       的"原文依据"承诺——StepCheckQuestion 没有 evidence 字段
  都没有 → 返回 null，前端不展示检测入口，不是报错
        ↓
POST /api/study-plan/checks/{id}/submit(/stream) {answers}
        ↓
逐题判分（轨道 A 走 learning.submit()，轨道 B 走新评估 Agent）
→ mastery.record_attempt() 写回 concept_mastery（统一掌握度，见 6.1 节）
        ↓
本轮错题数 ≥ 2 且答对比例 < 50%？
  是 → insert_remedial_step()：在紧邻的下一天插入一条新步骤，description 直接用评分
       Agent 给出的 next_check/question_suggestion，inserted_reason 写清楚是哪道题
       暴露了什么问题——不重排计划其余部分，不触碰其它步骤的日期和依赖关系
  否 → 不调整（单次失手不触发，避免抖动）
```

- 触发插入的阈值是写死在 `step_check._maybe_insert_remedial_step()` 里的确定性规则，不是
  prompt 里央求模型"悠着点"——这是"科学、可解释、不要太跳跃"的硬约束：AI 负责生成题目和
  判分内容，不负责要不要调整、调整多激进这个决策本身。
- 前端（`frontend/index.html`）参考多邻国：完成步骤后出现"要不要做个小检测"的提示，可以
  跳过，不强制；跳过只是"数据缺失"，不等于"判定已掌握"。检测过程复用
  `frontend/js/agent-stream.js` 的工具调用动画，和 onboarding/辅导的 `*/stream` 接口一致。

## 7. Planning 多 Agent 流程（更完整的 Plan-Execute-Critic 循环）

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

## 8. 当前实现与后续范围

已实现：

- 首页 `/` 是真实的学习工作台：读写 `/api/study-plan/*`，不再是模拟数据（见第 6 节）；
  `/onboarding` 生成计划后自动在这里生效。`frontend/js/agent-stream.js` 是两个页面共用的
  "NDJSON 流式调用 + 工具调用动画卡片"前端逻辑（ES module，`<script type="module">` 引入）。
- onboarding 会话持久化（`onboarding_sessions` 表，见第 5 节），重启服务不会丢失正在进行的会话。
- 跨来源统一的知识点/掌握度模型（`concepts`/`concept_mastery`，见 6.1 节），材料练习和
  study_plan 节点检测共享同一份掌握度。
- study_plan 节点掌握度检测（`/api/study-plan/steps/{id}/check`、`/checks/{id}/submit`，
  见 6.2 节）：完成步骤后双轨自动出题，评分后按确定性阈值自动插入补救步骤。
- GET /api/health 检查数据库连接；成功返回状态，数据库不可用时返回 503。
- /docs 提供 FastAPI 交互式接口文档。
- 数据库持久化、中文读写、异常回滚、路径定位、接口和静态资源测试。

待确认后实现：

- 真实计时器（目前专注时长靠手动确认/修改）、可拖拽调整日期的日程 UI、多计划并行追踪。
- 轨道 B 的概念去重只按名称精确匹配，不做语义/向量相似度匹配（见 6.1 节的明确说明，不是疏漏）。
- 更多 Agent 角色、工具调用（tool use）、无依赖步骤并行执行。
- 规划结果入库、前端接入 /api/planning/run、长任务异步化/流式输出（Planning 循环本身，和
  onboarding/study_plan 已经做的流式不是一回事）。
- 业务表、数据初始化及后续表结构变更方式——**项目目前没有迁移框架**，改表结构（比如这次
  `knowledge_points` 移除 `attempts/errors/streak/weight` 列）只对全新数据库生效，`CREATE
  TABLE IF NOT EXISTS` 不会改旧表；拉到改了表结构的分支后需要删掉本地 `backend/data/app.db`
  重新启动服务，让它重建。这个文件本来就是 git-ignored 的本地开发数据，不是什么共享状态。

当前采用单服务结构，暂不引入 Redis、任务队列、微服务或专门的 Agent 框架。出现明确需求后再扩展。

## 9. 启动与验证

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

## 资源模块补充

resources 表由启动初始化创建，含15个字段。models/resource.py 定义 SQL，schemas/resource.py 校验输入，services/resources.py 提供 CRUD，tools/resources.py 封装五个 LangChain 工具。
资源模块已被 Onboarding 的 Apify/YouTube 真实检索渠道复用作本地缓存（见第 5 节），
但仍未新增 HTTP CRUD 接口。见 [RESOURCES.md](RESOURCES.md)。

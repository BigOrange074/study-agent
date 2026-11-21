# 开发交接文档（HANDOFF）

最后更新：2026-11-21（本会话新增 Apify/YouTube 外部检索渠道 + onboarding 前端页面）

## 当前状态与开发日志

前端重构：使用 ui-ux-pro-max 指导材料库/练习工作区布局，新增材料搜索、统计概览、草稿恢复、答题进度、错题筛选与答案对照。独立 learning.css，无新前端依赖；浏览器实测出题、草稿刷新恢复、提交与筛选，51 项回归测试通过。

材料练习已完成：材料提取链 + 两个 LangChain Agent，支持多格式上传、现场出题、全部 AI 判分、权重更新及评估到练习的建议交接。业务工具只读且顺序固定，角色自主性限于内容判断，无自动重试或复核循环。

实现说明统一见 [整体文档](LEARNING_FEATURE_IMPLEMENTATION.md)。新增四张表，复用 resources；原 planning、onboarding、资源 CRUD 实现不变。51 项测试覆盖新功能及原功能回归。真实验证使用临时数据库，日常记录不受影响。原固定题库实验已删除。

分支：demo/material-study-loop。已同步 origin/main。提交前核对测试、真实调用和 diff；不提交 .env、运行数据库或上传文件。

外部资源检索新增两个真实渠道（分支 `feat/apify-vulnv-youtube-sources`，已从最新 main 同步）：
**换了一个 Apify actor**（`vulnv/xiaohongshu-scraper`，官方 `apify-client` SDK），之前那个
`memo23/...` 对免费计划固定返回空结果，换的这个**免费账号真的能用**，但有"每天 10 条结果"的
全局配额，跨 run 共享，实测当天第三次调用就配额用尽（返回 0 条，不报错）。新增 **YouTube
Data API**（`search.list`，免费配额按单位计费）作为第二个真实渠道。两个渠道都走统一的本地
缓存层（`resource_cache.py` 通用化，支持任意渠道，不是 Apify 专属），命中缓存不花钱/不耗配
额。`EXTERNAL_RETRIEVAL_PROVIDER` 改成逗号分隔，可以同时启用多个（如
`apify_xhs,youtube`）。新增 12 个测试（共 63/63 通过，全部 mock，不花钱不耗配额）。做过一次
两个渠道一起的真实调用验证（Apify 花费 `$0.045` 累计、YouTube 消耗配额但免费）。详见
`docs/EXTERNAL_RESOURCES.md`。

**Onboarding 前端页面已补上**：用户收到一份别人转发的本地文件 `ai-study-agent.html`（从未
进过 git，只是本地孤立文件），里面是一份跟 Onboarding 流程几乎一样但完全用假数据写死的
聊天式 UI 原型（`detectTopic`/`buildPlan` 全是硬编码，没有一行调真实接口）。沿用了它的
界面外壳（聊天记录 + 右侧工作台抽屉），把假逻辑换成真的调用
`POST /api/onboarding/{start,clarify,select}`：新增 `frontend/onboarding.html`，
`backend/app/main.py` 加了 `GET /onboarding` 路由，`frontend/index.html` 侧边栏加了一行
入口链接（和"材料练习"并排）。原型里的"日程"/"进度"两个标签页去掉了（后端没有对应数据，
不展示假的），只留"资料"（推荐资源，可勾选）和"计划"（学习步骤）。原始原型文件存档在
`docs/design-reference/ai-study-agent.html`，根目录下的重复文件已删除。用
`LLM_PROVIDER=mock EXTERNAL_RETRIEVAL_PROVIDER=mock` 在终端里手动跑了一遍完整点击流程
（追问 → 勾选资源 → 生成计划），确认可用；63 个测试没有因为这次改动受影响（前端 HTML 不
在 unittest 覆盖范围内，这步靠手动验证）。

以下为原有模块交接资料。

## 1. 项目概况

| 项 | 内容 |
|---|---|
| 项目 | Learning Planning Assistant：学习规划助手，多 Agent 协作，用来学习 Planning |
| 远程仓库 | `git@github.com:msk10032/agent-project.git`（私有、小组协作，默认分支 `main`） |
| 本地路径 | `/Users/bigorange/Documents/Agent/project`（macOS）；组员多用 Windows + PowerShell |
| 技术栈 | 原生 HTML/CSS/JS 前端；FastAPI + Uvicorn；SQLite（内置 sqlite3）；uv 管理依赖；Python 3.12+ |
| LLM | 暂用 **DeepSeek**（OpenAI 兼容接口），模型 `deepseek-chat`；可以通过 `LLM_PROVIDER` 切换 |
| Onboarding 链路架构 | **LangChain**（`langchain` / `langchain-openai` 1.x + `ChatOpenAI` 指向 DeepSeek） |
| 外部资源检索 | 默认 mock；可选 **Apify**（`vulnv/xiaohongshu-scraper`，按量计费，免费账号每天 10 条结果配额）+ **YouTube Data API**（免费配额），逗号分隔可同时启用，见 `docs/EXTERNAL_RESOURCES.md` |
| 资源本地缓存 | SQLite `resources` 表 + 5 个 CRUD（另一位组员实现，见 `docs/RESOURCES.md`） |
| 架构文档 | `docs/ARCHITECTURE.md`（组员写的，以它为准） |
| 后期计划 | 部署到服务器，让 Claude 直接操作服务器（见 `docs/server-setup.md`） |

## 2. 协作规则（必须遵守）

1. 不直接改或推 `main`：先拉最新 main，再新建分支，本地修改并测试，然后推分支、在 GitHub 网页上发 PR，合并。
2. 保持本地是最新的：开工前、推送前都要同步 `origin/main`。
3. **保持仓库现有的架构**，新代码放进对应的层，不要另起一套结构。
4. 密钥只放在 `backend/.env` 或服务器环境变量里，绝不提交。
5. commit、push 等对外操作前，先征得用户同意。

## 3. 架构与文件职责

两条并行的流程，共用同一个 DeepSeek 账号，但实现方式不同：

```
# 1) Onboarding 最小链路（本次新增，LangChain 实现）
POST /api/onboarding/start {goal}
  → api/onboarding.py → services/onboarding.py (OnboardingService, 会话存内存字典)
      ClarifierAgent 判断是否需要追问（最多 1 轮）
        │ 够 → RecommenderAgent：
        │        1. _plan_search 规划检索 query
        │        2. retrieval.py: search_user_context + search_external_resources（当前模拟）
        │        3. _annotate 让模型点评候选，_merge 把事实字段(链接/来源)和点评字段合并
        │ 返回 options 给用户选 → select{option_ids}
        └→ GoalPlannerAgent 结合目标+用户上下文+选中资源 → LearningPlan
  → agents/onboarding/llm_factory.py: ChatOpenAI(DeepSeek) + with_structured_output(method="function_calling")

  # search_external_resources 的真实分支（EXTERNAL_RETRIEVAL_PROVIDER 逗号分隔，可同时启用）：
  retrieval.py → 按渠道分发到 resource_cache.search_with_cache(source, query, fetch)
    1. 先查 resources 表（按 source 过滤，"xiaohongshu" 或 "youtube"），
       命中 search_queries 就直接返回，不花钱/不耗配额
    2. 没命中才调 apify_xhs.fetch(query) 或 youtube.fetch(query)（真实请求）
    3. 写回 resources 表（复用组员的 create_resource/update_resource），
       同一条数据被不同关键词命中时合并 search_queries 标签，不重复存行
  两个渠道共用同一套缓存逻辑（CacheableItem），互相独立、互不感知
  详见 docs/EXTERNAL_RESOURCES.md

# 2) Planning 循环（更早实现，原生 openai SDK，非 LangChain）
POST /api/planning/run {goal, max_rounds}
  → api/planning.py → services/planning.py (PlanningService)
      PlannerAgent → topo_sort → ExecutorAgent(按序, Blackboard) → CriticAgent
      Critic 不通过 → feedback 交回 Planner 重新规划（最多 max_rounds 轮）
  → agents/llm.py (LLMClient: MockLLM | DeepSeekLLM) → DeepSeek API
```

**重要坑**：DeepSeek 不支持 OpenAI 新版严格 `json_schema` 结构化输出（会报 `response_format
type is unavailable`），`with_structured_output` 必须传 `method="function_calling"`。所有
onboarding 的 agent 都通过 `llm_factory.structured()` 这一个函数拿 runnable，不要绕开它直接调
`get_chat_model().with_structured_output(...)`。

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
| `backend/app/agents/onboarding/` | `llm_factory.py`（ChatOpenAI 工厂 + `structured()` 辅助函数）、`retrieval.py`（按 `EXTERNAL_RETRIEVAL_PROVIDER` 分发，逗号分隔可多渠道聚合）、`clarifier.py`、`recommender.py`、`goal_planner.py`、`apify_xhs.py`（Apify 小红书，官方 `apify-client` SDK）、`youtube.py`（YouTube Data API，`requests` 直接调 REST）、`resource_cache.py`（通用缓存层：`CacheableItem` + `search_with_cache()`，对任意渠道都一样，复用 `services/resources.py`）、`external_errors.py`（`ExternalRetrievalError` 基类） |
| `backend/app/schemas/onboarding.py` | `ClarificationCheck`、`SearchPlan`、`UserContextSnippet`/`ExternalResource`（检索结果）、`ResourceOption`/`CandidateAnnotation`/`RecommendationResult`、`PlanStep`/`LearningPlan`，以及 API 的请求/响应模型 |
| `backend/app/services/onboarding.py` | `OnboardingService`：`start/clarify/select`；会话状态在进程内字典 `_SESSIONS` 里，**重启即丢失**，后续要持久化只需替换这里的读写 |
| `backend/app/api/onboarding.py` | 路由：`POST /api/onboarding/{start,clarify,select}`；`OnboardingError` → 404，`LLMError` → 502 |
| `backend/tests/test_onboarding.py` | 模拟检索结果结构、Clarifier 追问/放行规则、Recommender 事实字段来自检索结果、GoalPlanner 关联选中资源、Service 全链路（含追问轮）、API 全链路 |
| `backend/tests/test_apify_xhs.py`、`test_youtube.py` | 各渠道客户端的测试，**全部 mock HTTP/SDK，不花真钱不耗配额**：缺 token/key 报错、异常包装、字段映射、适配成 `CacheableItem` |
| `backend/tests/test_resource_cache.py` | 通用缓存逻辑测试（与具体渠道无关）：二次查询命中缓存不再调 fetch、同一条数据被两个关键词命中时合并标签不重复建行、不同 source 互不干扰 |
| `backend/tests/test_retrieval_dispatch.py` | `search_external_resources` 按 `EXTERNAL_RETRIEVAL_PROVIDER` 正确分发：单渠道、多渠道聚合、未知渠道报错、默认 mock |
| `backend/app/models/resource.py`、`schemas/resource.py`、`services/resources.py`、`tools/resources.py` | **另一位组员实现**：`resources` 表建表 SQL、`ResourceCreate`/`ResourceUpdate`、5 个 CRUD 函数（create/get/list/update/delete_resource）、对应的 5 个 LangChain `@tool` 封装（`RESOURCE_TOOLS`）。Apify/YouTube 集成直接复用，没有改动这部分代码本身；另一位组员的"材料上传"功能也复用同一张表（`source="upload"`），三者用 `source` 字段区分，互不冲突。详见 `docs/RESOURCES.md` |
| `docs/EXTERNAL_RESOURCES.md` | Apify 小红书 + YouTube 集成说明：怎么开启、两个渠道各自的已知限制、架构、测试 |
| `backend/.env.example` | 配置模板：DATABASE_PATH、LLM_PROVIDER、DEEPSEEK_API_KEY/BASE_URL/MODEL、EXTERNAL_RETRIEVAL_PROVIDER、APIFY_* |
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
| Apify API token | ✅ 存在本地 `backend/.env`（chmod 600，git-ignored）。actor 已换成 `vulnv/xiaohongshu-scraper`，免费账号真的能用，但每天 10 条结果全局配额，已实测用尽过一次 |
| YouTube API key | ✅ 存在本地 `backend/.env`（chmod 600，git-ignored），已用真实调用验证，免费每日配额 |
| `EXTERNAL_RETRIEVAL_PROVIDER` 本地默认 | 仍是 `mock`，没有改成真实渠道——避免日常开发/测试意外消耗 Apify 配额或 YouTube 配额 |
| gh CLI | ❌ 没有安装，PR 要在 GitHub 网页上创建 |
| 服务器 | ❌ 用户还没提供；配置方法见 `docs/server-setup.md` |

## 6. 当前状态（新对话从这里接手）

- `main` 上依次合并了：`feat/planning-agents-deepseek`（PR #1，DeepSeek 接入 + Onboarding 链路）
  → 另一位组员的资源表/CRUD（`c69865d`）→ `feat/apify-xhs-external-resources`（PR #2，第一版
  Apify 集成）→ 另一位组员的材料练习功能（`3a1f571`，新增 `/learning` 页面和四张表）。
- 当前分支：`feat/apify-vulnv-youtube-sources`，从最新 `main@3a1f571` 切出，**尚未推送/发 PR**
  （以 `git status`、`git log origin/main..HEAD` 为准）。
- 测试：63/63 通过（51 个既有 + 新增 12 个渠道/缓存/分发测试），全部走 mock/打桩，不花钱、不耗配额。
- 依赖：新增 `apify-client`（官方 SDK，替换了第一版手写的 `requests` 调用）。
- **换了一个 Apify actor**（`memo23/...` → `vulnv/xiaohongshu-scraper`）：免费账号真的能用，但
  有"每天 10 条结果"的全局配额，当天第三次真实调用就已用尽（返回 0 条，不报错）。
- **新增 YouTube Data API 渠道**：真实调用验证过，免费配额（不是金钱）。
- `resource_cache.py` 从"小红书专属"重构成通用缓存层（`CacheableItem` + `search_with_cache`），
  两个渠道共用同一套逻辑，加新渠道不需要重复实现缓存。
- `EXTERNAL_RETRIEVAL_PROVIDER` 改成逗号分隔，可以同时启用多个渠道（如 `apify_xhs,youtube`），
  结果会合并返回；本地 `backend/.env` 仍保持 `mock`，避免日常开发意外消耗配额。
- 详见 `docs/EXTERNAL_RESOURCES.md`。

### 下一步待办

1. 推送 `feat/apify-vulnv-youtube-sources`，在 GitHub 上发 PR 合并到 main，请组员 review。
2. 建议：DeepSeek key、Apify token、YouTube key 都在对话里以明文出现过，方便的话去对应控制台
   重新生成，再更新 `backend/.env`。
3. ~~前端还没有 onboarding 页面~~ **已完成**：`frontend/onboarding.html`，路由 `/onboarding`，
   详见上方"当前状态"一节和 `docs/design-reference/`。后续可以再打磨细节（比如追问环节改成
   逐条输入而不是整段换行回答、推荐卡片的视觉样式）。
4. Onboarding 持久化：会话目前在内存字典里，重启丢失。
5. `search_user_context` 仍是模拟实现，待接入真实的用户画像/学习记录。
6. 体验优化：真实模型的一次请求要几十秒甚至几分钟，可以改成异步任务或流式输出（SSE），
   `frontend/onboarding.html` 目前是同步等待，没有任何加载态以外的反馈。
7. 学习方向：无依赖步骤并行执行、给 Executor/Recommender 接更多工具、层级规划、统计 token 和
   耗时、追问轮数做成可配置、`resources` 表接入更多来源。
8. 服务器：用户提供 IP 和用户名后，按 `docs/server-setup.md` 部署，用 Claude 桌面应用的 SSH 会话直接操作服务器。

## 7. 开发日志

| 日期 | 内容 |
|---|---|
| 2026-11-20 | 第一版：在本地独立搭了 `src/agent_planning` 框架（Planner/Executor/Critic + Blackboard + Mock/Claude）。生成 SSH 密钥并配好 GitHub。 |
| 2026-11-20 | 发现远程已有组员的 FastAPI + SQLite + 前端架构。**放弃本地那套结构**，把代码按层迁入 `backend/app/{agents,services,schemas,api}`；LLM core 换成 DeepSeek（去掉了 Claude 实现，以后可在 `llm.py` 里加回来）；config 改为自动加载 `backend/.env`；新增 `POST /api/planning/run` 和 8 个测试；更新 README、ARCHITECTURE；新增 CONTRIBUTING、CLAUDE.md、server-setup 和本文档。 |
| 2026-11-20 | 把 uv 可执行文件、uv 管理的 Python 3.12.16、uv 缓存，从用户级目录（`~/Library/Python/3.9/bin`、`~/.local/share/uv`、`~/.cache/uv`）搬进项目内的 `.toolchain/`（整个被 `.gitignore` 忽略），卸载了之前 `pip --user` 装进系统 3.9 用户环境的 uv 包，系统自带的 3.9 恢复原状。新增 `.toolchain/env.sh`，每个新 shell 用 `source .toolchain/env.sh` 代替原来的 PATH 导出。重新 `uv sync` 并跑了 11 个测试，全部通过。 |
| 2026-11-20 | 新增 Onboarding 最小链路：ClarifierAgent（判断是否需要追问）→ RecommenderAgent（规划检索 + 模拟的用户上下文/外部资源检索 + 综合推荐，事实字段来自检索结果、点评来自模型）→ 用户选择 → GoalPlannerAgent（产出学习计划）。架构按要求用 LangChain（`ChatOpenAI` 指向 DeepSeek + `with_structured_output(method="function_calling")`，因为 DeepSeek 不支持严格 json_schema 模式）。新增 `POST /api/onboarding/{start,clarify,select}` 和 12 个测试（共 23/23 通过），真实 DeepSeek 调用验证过整条链路。继续在 `feat/planning-agents-deepseek` 分支上开发，没有再开新分支。 |
| 2026-11-20 | 另一位组员在独立会话里完成了资源模块：`feat/resource-tools` 分支新增 `resources` 表、`ResourceCreate`/`ResourceUpdate`、5 个 CRUD 函数和对应的 5 个 LangChain `@tool`，通过 PR 合并进了 `main`（连同更早的 `feat/planning-agents-deepseek` PR）。详见 `docs/RESOURCES.md`。 |
| 2026-11-20 | 从最新 `main`（含上述资源模块）切出新分支 `feat/apify-xhs-external-resources`，接入 Apify 的小红书 (rednote) 爬虫 `memo23/xiaohongshu-all-in-one-scraper` 作为 `search_external_resources` 的一个真实渠道（`EXTERNAL_RETRIEVAL_PROVIDER=apify_xhs`）：新增 `apify_xhs.py`（HTTP 客户端，成本控制走 `maxTotalChargeUsd` 硬上限 + 最小 `maxResultsPerKeyword=5`）和 `resource_cache.py`（先查 `resources` 表缓存，未命中才真正调用 Apify，并把结果写回去、同一笔记被多个关键词命中时合并标签）。Apify token 存入本地 `backend/.env`（git-ignored）。新增 7 个测试（共 35/35 通过，全部 mock HTTP，不花钱）。做了一次真实调用验证（花费 `$0.005`），发现该账号是 Apify 免费计划，**这个 actor 对免费计划固定返回空结果**（`statusMessage`: "on the free plan the paid-lookup allowance could not be checked"），已记录在当时的 `docs/APIFY_XHS.md`（后续重命名为 `docs/EXTERNAL_RESOURCES.md`），本地默认仍用 `EXTERNAL_RETRIEVAL_PROVIDER=mock`。PR #2 已合并进 main。 |
| 2026-11-20 | 另一位组员在 `main` 上新增了独立的材料练习功能（`3a1f571`）：材料提取链 + 两个 LangChain Agent，支持上传、现场出题、AI 判分，新增 `/learning` 页面和四张表，复用 `resources` 表（`source="upload"`）。详见 `docs/LEARNING_FEATURE_IMPLEMENTATION.md`。本会话没有参与这部分开发，只是同步到了最新 main。 |
| 2026-11-21 | 从最新 `main`（含材料练习功能）切出新分支 `feat/apify-vulnv-youtube-sources`。**换了一个 Apify actor**：用户提供了 `vulnv/xiaohongshu-scraper`，改用官方 `apify-client` SDK（替换第一版手写的 `requests` 调用）。实测该账号免费计划下**真的能拿到数据**（第一次调用返回 10 条真实笔记，花费 `$0.04`），但有"每天 10 条结果"的全局配额，第三次调用（含和 YouTube 一起的组合调用）就已用尽，返回 0 条但不报错。新增 **YouTube Data API** 渠道（`youtube.py`，`requests` 直接调 `search.list`），真实调用验证过，返回 5 个真实视频，消耗免费配额（非金钱）。把 `resource_cache.py` 从"小红书专属"重构成通用缓存层（`CacheableItem` + `search_with_cache()`），`retrieval.py` 的 `EXTERNAL_RETRIEVAL_PROVIDER` 改成逗号分隔、支持多渠道聚合；新增 `external_errors.py` 统一错误基类，`api/onboarding.py` 一并捕获为 502。新增 12 个测试（共 63/63 通过，全部 mock，不花钱不耗配额）。把 `docs/APIFY_XHS.md` 重命名/重写为 `docs/EXTERNAL_RESOURCES.md`（两个渠道一起写）。确认前端目前没有 onboarding 页面可以接这两个渠道。Apify token 和 YouTube key 都只存在本地 `backend/.env`，未提交。|
| 2026-11-21 | 补上 Onboarding 前端页面。用户转发了一份本地孤立文件 `ai-study-agent.html`（从未进过 git），是一份和 Onboarding 流程几乎一样但完全写死假数据的聊天式 UI 原型。沿用其界面外壳（聊天记录 + 右侧工作台抽屉），把假逻辑换成真实调用，新增 `frontend/onboarding.html` + `GET /onboarding` 路由 + 侧边栏入口链接；去掉了原型里没有对应后端数据的"日程"/"进度"标签页，只留"资料"（可勾选的推荐资源）和"计划"。原型存档到 `docs/design-reference/ai-study-agent.html`，根目录重复文件已删除。用 `LLM_PROVIDER=mock EXTERNAL_RETRIEVAL_PROVIDER=mock` 在本机起了开发服务器，手动点击验证了完整流程（追问→勾选资源→生成计划），确认可用后停止了服务。|

## 8. 新对话开场提示词（可以直接复制）

```
这是小组协作的学习规划助手项目（多 agent planning），本地路径 /Users/bigorange/Documents/Agent/project。
请先阅读 CLAUDE.md 和 docs/HANDOFF.md，了解背景、协作规则和当前进度，
然后从「6. 当前状态 / 下一步待办」继续。完成后记得更新 HANDOFF.md。
```

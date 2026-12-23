# 开发交接文档（HANDOFF）

2026-12-23：新增不依赖付费接口的本机小红书抓取渠道 `local_xhs`。使用 Playwright 控制本机
Chrome，独立 `backend/data/xhs-browser-profile` 保存登录态；网页自身的搜索/详情 JSON 响应
为主、DOM 为兜底，抓取少量公开笔记的标题、作者、正文、标签和互动数。接入既有
`EXTERNAL_RETRIEVAL_PROVIDER` 分发和 `resources` 缓存，正文会进入 RecommenderAgent 推荐摘要，
相同关键词二次规划不重复访问平台。新增手动登录/独立搜索 CLI、配置模板、使用文档和 6 项测试；
不处理验证码、不做安全验证绕过。当前受执行环境限制，本轮完成了 Chrome 依赖安装、解析/分发
测试和浏览器启动错误处理，真实小红书登录及线上抓取需要用户在普通本机终端执行登录命令验证。

2026-11-23：工作台侧栏增加历史计划列表，卡片右上角悬停/键盘聚焦显示置顶和删除图标；触屏常显。新增 GET `/api/study-plan/plans`、POST `/plans/{id}/pin`、DELETE `/plans/{id}`。删除经前端确认，外键级联删除本计划步骤、笔记及聊天。启动时兼容升级旧数据库，新增 `study_plans.pinned_at`，保留已有记录。**本分支（`feat/apify-vulnv-youtube-sources`）合并这条改动时做了调整**：原实现是"同一时间只有一条 active 计划 + 可切换/历史浏览"，带 `POST /plans/{id}/activate`；本分支已经把工作台改成多计划并行（所有生效计划同时展示，见下方"多计划并行"一条），和"切换唯一 active 计划"的设计冲突，所以合并时去掉了 `activate_plan()`/`/activate` 端点，置顶只改变列表排序，不再有"当前计划"这个单数概念——详见下方合并记录一条。

2026-11-23：分支 `codex/enable-deepseek-youtube` 按用户要求开启本地真实调用：git-ignored 的 `backend/.env` 设置 `LLM_PROVIDER=deepseek`、`EXTERNAL_RETRIEVAL_PROVIDER=youtube`，保留已有密钥。材料练习及共享 LangChain 模型工厂显式关闭 thinking，以兼容强制 tool_choice，修复此前 DeepSeek 400。自编 Python 短文本验证两个 DeepSeek 结构化入口成功；临时数据库验证 YouTube 实时返回 5 条视频，未发送用户材料。YouTube 5 项测试通过；无提交或推送。

2026-11-23：新增独立学习画像 Agent，分支 feat/learning-profile-agent（已合并进 main）。POST /api/learning-profile 支持整体、字符串或列表领域查询；五个只读工具自主检索真实材料、练习及计划活动，响应带短证据编号及原始来源。默认模拟画像与既有规划调用保持原状。全量92项测试通过，真实领域画像成功；详见 LEARNING_PROFILE.md。scenario.html 仍是此前未提交的独立试玩文件。

2026-11-22：分支 feat/learning-history-tools 增加 get_learning_history，只读当前知识点最近五次已评分记录，两个 Agent 共享；轮次保存历史快照及 graded_at，旧记录明确使用创建时间近似。材料练习12项通过，真实两轮30.95秒；全量89项有5项原工作台日期断言失败（本地日期与UTC差异）。未提交推送。详见整体实现文档“知识点历史记忆工具”。

最后更新：2026-12-23（新增本机 Chrome 小红书抓取渠道，详见上方最新一条）

## 当前状态与开发日志

**2026-11-23（再续）：合并队友的「工作台计划历史/置顶/删除」PR，调和两套不同的多计划设计**。
推送上一条改动发 PR 后，GitHub 提示和刚合并进 main 的 `feat/workbench-plan-management`
（PR #5）冲突——队友独立做了同一个"维持多个计划"的需求，但方向不同：队友的实现是**同一
时间仍只有一条 active 计划**，新增历史计划列表 + 置顶 + 删除 + "切换哪条为 active"
（`activate_plan()`、`study_plans.pinned_at` 列、`POST /plans/{id}/{pin,activate}`、
`DELETE /plans/{id}`）；本分支是**多条计划同时生效**（上一条记录）。两者在
`services/study_plan.py`/`api/study_plan.py`/`schemas/study_plan.py`/`frontend/index.html`
等文件上有真实冲突，不是简单的文字冲突。和用户确认后的调和方案：**保留多计划并行作为
主干，把队友做的置顶/删除功能换装进来**——`pin_plan()`/`delete_plan()` 和
`study_plans.pinned_at` 列原样保留（含队友写的旧库迁移测试 `test_plan_migration.py`），
`list_active_plans()` 按"置顶优先、再按创建时间"排序（SQL 改成队友那版更高效的单条
`LEFT JOIN + GROUP BY`）；去掉了 `activate_plan()` 和 `/plans/{id}/activate` 端点——多计划
并行下没有"切换唯一 active 计划"这回事，删除计划也不用"挑一条顶上"（其余计划本来就各自
独立生效）。前端 `index.html` 的计划列表从单纯的"点击切换对话"升级成队友设计的卡片
（悬停/聚焦显示置顶⟨pin⟩和删除⟨delete⟩图标，`planBusy`/`stepBusy` 忙碌态互斥，删除前
`confirm()` 二次确认），点击卡片本身的语义从"切换到这条计划"改成"切换正在对话的计划"
（因为不再有单一"当前计划"）。队友 PR 里顺手修的 DeepSeek `thinking` 模式和强制 tool_choice
不兼容的问题（`agents/learning.py`/`agents/llm_factory.py` 加 `extra_body={"thinking":
{"type": "disabled"}}`）和本次改动无关，直接保留。补了几个测试替换队友被删掉的
`activate_plan` 相关用例，全量 **126/126 通过**。另起一个临时数据库 + 8001 端口跑了一遍
真实端到端：生成两条计划 → 置顶一条（排到列表最前）→ 删除另一条（`/today` 确认只剩置顶
那条）→ 确认 `/activate` 端点已经 404（路由已删除）。前端的卡片交互（悬停显示置顶/删除
图标、删除二次确认）没有可用的浏览器预览环境验证，建议用户下次打开页面时测一下。

**2026-11-23（续）：多计划并行 + 融合学习画像 Agent + 三页侧栏 UI 统一**（仍在分支
`feat/apify-vulnv-youtube-sources`，未提交）。先把本地未提交的改动和最新 `origin/main`
合并（`git merge origin/main` fast-forward 到 `36b07d1`，再 `git stash pop` 处理冲突——
`agents/learning.py`/`services/learning.py` 里远程新增的"历史记忆出题"和本地的"统一掌握度
模型"改的是同一个函数里相邻但不同的代码块，两边都保留，合并后 119/119 测试通过，确认基线
正常）。然后做了三件事（都已和用户确认范围）：

1. **学习工作台支持多计划并行**：`services/study_plan.py` 的 `adopt_plan()` 不再归档已有
   的 active 计划（之前"新计划自动归档旧计划"的那行 `UPDATE` 删掉了），数量不设上限，用户
   自己决定要不要再去「学习规划」生成一份。新增 `list_active_plans()`（侧栏计划列表摘要）、
   `get_plan_view(plan_id)`（替代原来隐式取"唯一 active 计划"的内部实现，按 id 查询）、
   `get_today_overview()`（跨所有生效计划合并"今日安排"——产品决策：默认合并展示，不是
   只看某一条，每条步骤标注来源计划）；`list_tutor_messages`/`send_tutor_message` 改成必传
   `plan_id`，辅导对话按计划隔离，不再共享一条。新增 API：`GET /study-plan/plans`、
   `GET /study-plan/plans/{id}`、`GET /study-plan/today`；`complete_step`/`reopen_step`
   顺手修了一个真实 bug——之前统一 `return get_active_plan_view()`，多计划后如果操作的不是
   "最近创建的那条"，会返回错的计划视图，现在改成返回这个 step 自己所属 plan 的视图。
   `get_active_plan_view()`/`GET /study-plan/active` 保留作兼容包装（不传 plan_id 时取
   "最近创建的一条"），服务旧测试和过渡期代码。新增 11 个测试（多计划摘要/合并今日安排/
   聊天隔离/未知 plan_id 报错/`complete_step` 返回正确计划视图的回归），全量 121/121 通过。
2. **融合 GitHub 上新增的 learning_profile 画像 Agent**：origin/main 带来的 `learning_profile`
   是个独立只读模块（5 个工具读 materials/knowledge_points/plans/practice history，
   `POST /api/learning-profile` 早就存在），但合并进来时没有任何地方真正调用它。接了两处：
   ① `agents/onboarding/retrieval.py` 的 `search_user_context()`——新增 `USER_CONTEXT_PROVIDER`
   开关（仿 `EXTERNAL_RETRIEVAL_PROVIDER` 的模式，默认 `mock`，本地 `.env` 不自动改，保持
   离线默认），`profile` 分支调用 `learning_profile.build_profile()`，取 `summary` 拼成
   `UserContextSnippet`，`LLMError` 时降级回 mock 文案，不会让 onboarding 报 502；
   ② 工作台 `index.html` 左侧新增"我的学习画像"入口按钮，点击真实调用
   `POST /api/learning-profile`，结果渲染进对话区（按需触发，不做成常驻请求）。新增 4 个
   测试（profile 分支命中真实摘要 / LLMError 降级），并用真实本地 DB（`LLM_PROVIDER=mock`
   起服务）端到端验证过 `search_user_context` 的 profile 分支，输出确实基于真实的 4 条计划/
   31 条活动数据生成了连贯画像（而不是 mock 占位文本）。
3. **三页侧栏 UI 统一**：材料练习页（`learning.html`）原来完全没有导航，找不到跳转去另外
   两页的入口，和另两页的宽度/配色/字体也不是一套。新增 `frontend/css/sidebar.css`，把
   `.brand`/`.logo`/`.nav`/`.side-foot`/`.dot` 这些品牌头+导航样式抽成三页共用（颜色写死，
   不依赖各页面自己的 `--accent` 等变量，保证不随页面主题色漂移），`index.html`/
   `onboarding.html` 删掉重复的这段内联 CSS 改成 `<link>`，宽度统一成 236px（onboarding
   原来是 232px）。`learning.html` 在原有 `#material-library` 侧栏里直接插入品牌头+三链接
   导航（不改动原有材料库的 DOM 结构，只是新增两个前置兄弟元素，避免破坏原有窄屏媒体查询
   里对 `.library > *` 的直接子选择器），移除了原来单独的 `<header class="topbar">`（功能上
   是纯粹的品牌区重复，去掉不影响 `learning.js` 的任何 DOM 查询，因为它从不引用 topbar）。
   未改动 `learning.css` 的练习区域配色/间距，风险和改动量都控制在侧栏范围内。
4. **`index.html` 配合多计划做了相应改造**：左侧"当前计划"单卡片换成可点击切换的计划列表
   （`#planList`，点击切换正在对话的计划 `selectedPlanId`），右侧工作台"今日安排"改读
   `GET /study-plan/today`（合并展示，步骤多计划时标小标签），"总体进度"改成跨所有计划汇总
   （`sum(completed)/sum(total)`），"专注时长"近 7 天图表按日期对齐把各计划的 `week_focus`
   分钟数加起来（不引入新的后端统计端点，前端按 `plan_id` 并行拉每条计划的完整视图后客户端
   求和），"笔记"同理跨计划合并、多计划时标注来源。

用 `LLM_PROVIDER=mock EXTERNAL_RETRIEVAL_PROVIDER=mock USER_CONTEXT_PROVIDER=mock` 在终端
标签页起了开发服务器，用 curl 做了端到端验证：两次 onboarding 生成两条新计划后，和用户之前
真实数据里已有的一条计划一起出现在 `/api/study-plan/plans`（三条都在，没有互相覆盖）；
`/api/study-plan/today` 正确合并三条计划的今日步骤并各自标注 `plan_goal`；两条计划分别发
辅导消息后 `tutor/messages?plan_id=X` 确认互不串台；完成某条计划的步骤后返回的视图 `id`
正确对应那条计划本身（验证了 bug 修复）；`POST /api/learning-profile` 正常返回基于真实数据
的画像。**没有可用的浏览器预览环境**（这次的沙箱同样连不上项目目录），UI 的视觉效果（侧栏
样式是否真的对齐、计划列表点击切换是否顺滑）只做了 DOM/CSS 层面的审查，没有做真实渲染截图，
建议用户下次打开 http://127.0.0.1:8000 时留意一下这几块。另外这次 curl 测试在用户本地真实
开发数据库（`backend/data/app.db`）里新建了两条 mock 测试计划（id 3「Python」、id 4「Rust」），
和用户自己的真实计划混在一起了，还没清理，需要的话告诉我删掉。

**2026-11-23：节点掌握度检测闭环**（仍在分支 `feat/apify-vulnv-youtube-sources`，未提交）。
用户要求把"完成节点后自动出题衡量掌握度、动态调整后续计划"（参考多邻国）落地，同时解决
之前讨论中定位的两个问题：材料练习和 study_plan 节点的掌握度是两套互不知道的记录；
onboarding 的会话状态还在内存字典里。做了四件事：

1. **onboarding 会话持久化**：新表 `onboarding_sessions`（`models/onboarding.py`），
   `services/onboarding.py` 的 `_SESSIONS` 内存字典换成基于 `get_connection()` 的
   `_load_session`/`_save_session`，`OnboardingService` 的方法签名和返回值完全不变。
   服务重启不会再丢失正在进行的追问/推荐会话。
2. **统一知识点/掌握度模型**：新表 `concepts`/`concept_mastery`（`models/concept.py`），
   `knowledge_points` 表移除了 `attempts/errors/streak/weight/last_practiced` 五列，改为
   `concept_id` 外键。新 `services/mastery.py` 是唯一的读写入口（`resolve_concept()`/
   `record_attempt()`），材料练习（`services/learning.py`）和 study_plan 节点检测都调用它，
   同一个概念不管从哪条路径练习，掌握度状态都是同一份。**明确限制**：概念去重只按归一化
   名称精确/大小写不敏感匹配，不做语义/向量相似度匹配——"Dijkstra 不能处理负权边"和
   "Dijkstra 算法的负权边局限"不会被识别成同一个概念，这是简化不是疏漏。
3. **study_plan 节点检测**（`services/step_check.py` + `api/study_plan.py` 新路由）：完成
   一个步骤后，按确定性规则自动判断走轨道 A（关联资源是已就绪的上传材料，完全复用材料练习
   的 `create_quiz`/`get_quiz`/`submit`）还是轨道 B（没有原文可用时，新 Agent `step_quiz`/
   `step_assessment` 依据 `study_plan_steps` 新增的 `resource_summary`/`resource_key_points`
   快照出 1-2 道轻量检测题，`StepCheckQuestion` 不要求原文依据，诚实降级，不冒充轨道 A 的
   "原文依据"承诺）；评分后统一走同一个阈值判断（本轮错题 ≥ 2 且答对比例 < 50%），触发时
   自动在紧邻的下一天插入一条补救步骤，`inserted_reason` 写清楚是哪道题暴露了什么问题——
   阈值和插入动作都是写死的规则，不是 AI 自己决定"要不要调整、调多猛"。
4. **前端**（`frontend/index.html`）：完成步骤后出现"要不要做个小检测"的提示卡片（参考
   多邻国，可跳过，跳过不等于判定已掌握），检测在对话区进行，复用 `agent-stream.js` 的工具
   调用动画；触发补救步骤插入时会刷新右侧工作台，新步骤立刻出现在今日安排里。

新增 25 个测试（`test_mastery.py` 9 个、`test_step_check.py` 8 个、`test_onboarding.py`/
`test_study_plan.py` 各加若干），共 107/107 通过，全部 mock。用 headless Chrome 跑了一遍
真实端到端（真实 DeepSeek + YouTube）：onboarding 生成计划 → 完成第一步确认用时 → 工作台
弹出检测提示 → 真实 Agent 依据视频简介出了 2 道题（走的是轨道 B，这一步关联的是 YouTube
视频）→ 刻意答对 1 题、答错 1 题 → 评分准确，且按设计**没有**触发补救步骤插入（只错 1 题，
低于阈值）——真实场景验证了"不要太跳跃"这条约束确实生效，不是只在单元测试里成立。

**本地数据库需要重建**：这次改了 `knowledge_points` 的表结构（移除旧列、加外键），项目没有
迁移框架，`CREATE TABLE IF NOT EXISTS` 不会改旧表结构。本机已经删掉本地 `backend/data/app.db`
并确认重启后能正常重建；组员拉到这个分支后也需要做同样的事，否则材料练习/节点检测会报错。
之前测试用的本地数据（计划进度、辅导记录）会丢失，这是 git-ignored 的本地开发数据，不影响
代码或他人的数据。

**2026-11-22（续）：学习工作台从演示稿改成真实仪表盘**（仍在分支 `feat/apify-vulnv-youtube-sources`，
未提交）。用户反馈"学习工作台"和"学习规划"是两张皮：工作台（`/`）的今日安排/进度/专注时长/
笔记全是写死的 JS 演示数据，`onboarding` 生成的 `LearningPlan` 只在内存会话里展示一次，没有
任何地方持久化追踪。做了三件事（都已和用户确认范围）：

1. **新增持久化层** `study_plan`（`backend/app/{models,schemas,services,api}/study_plan.py` +
   `agents/workbench/tutor.py`）：`onboarding` 的 `select()` 生成计划后自动调用
   `study_plan.adopt_plan()`，把计划存成数据库里"当前生效的计划"（同一时间只有一条，新计划
   自动归档旧的，不支持多计划并行——这是和用户确认过的范围，不是遗漏）。`schedule_steps()`
   按 `depends_on` 的拓扑层级（Kahn 算法）把步骤排到今天起的连续日期上；`GoalPlannerAgent` 的
   `PlanStep` 加了 `estimated_minutes`（模型估算，mock 分支固定给 45）。「专注时长」**不是真实
   计时器**：用户完成步骤时确认/修改实际用了多少分钟，统计都基于这个值——也是确认过的范围。
2. **`index.html` 从演示稿改成真实仪表盘**：读写 `/api/study-plan/*`，今日安排（点击可勾选/
   取消，勾选时弹出"实际用了几分钟"的内联确认）、总体进度（单条完成率，不再是演示数据里"按
   科目分类"的多条进度条——单计划场景下科目分类没有意义）、近 7 天专注时长图表、从对话里记下
   的笔记，全部是真实数据；没有生效计划时显示空态引导去 `/onboarding`。左侧栏的多线程演示
   对话列表、`mockReply()` 正则拼回复、虚构的"刘同学"身份全部删除，换成"当前计划"卡片 +
   和 `onboarding.html` 一致的侧栏导航风格。
3. **左侧对话接入真实 AI 辅导**：新增 `TutorAgent`（和 `ClarifierAgent` 等同一种写法：plain
   class + provider + mock 分支 + `llm_factory.structured()`），知道当前计划/进度/正在做的
   步骤，纯问答 + 在体现出明显掌握或误区时顺手记一笔笔记；**不触发**材料练习那套出题逻辑
   （依赖已上传材料提取的知识点，和"任意话题辅导"场景不匹配，是明确排除的范围，不是遗漏）。
   对话用 `POST /api/study-plan/tutor/messages/stream`（NDJSON），和 onboarding 一样有实时的
   工具调用动画。

顺手做的重构（为了让两个页面能共用东西，不是本次任务新增范围，但影响了文件位置）：
`llm_factory.py`、`progress.py` 从 `agents/onboarding/` 挪到 `agents/`（本来就是通用的，不是
onboarding 专属）；`api/onboarding.py` 里的 NDJSON 流式样板代码抽成 `api/streaming.py` 的
`make_stream_endpoint()`，两个路由文件共用；`onboarding.html` 里的 `streamApi()`/
`addToolsCard()`/`esc()` 等前端逻辑抽成 `frontend/js/agent-stream.js`（ES module），两个页面
都 `<script type="module">` 引入，不再各自维护一份。

测试：87/87 通过（69 + 新增 18，覆盖调度算法、落库聚合、步骤完成/取消、TutorAgent mock 分支、
API 404 处理，以及 onboarding→study_plan 的打通点回归），全部 mock、不花钱不耗配额。用 headless
Chrome 跑了真实端到端（真实 DeepSeek + YouTube）：onboarding 生成计划 → 自动出现在工作台 →
点击完成一步、确认用时 → 进度条/专注时长图表实时更新 → 工作台对话框里提问，收到真实 DeepSeek
回复 + 工具调用动画，响应里结合了当前步骤和刚确认的用时。也验证了 1280/1100/820px 三种宽度
（≤1240 工作台变抽屉，≤900 隐藏侧栏，和 onboarding.html 的断点保持一致）。

开发服务器这次在 Claude 桌面应用的终端标签页里运行（预览沙箱无法访问项目目录，走不了
`preview_start`），用户可以直接去 http://127.0.0.1:8000 测试。


**2026-11-22：Onboarding 切到真实接口 + 前端交互重做**（仍在分支 `feat/apify-vulnv-youtube-sources`，未提交）。
本地 `backend/.env` 现在是 `LLM_PROVIDER=deepseek`、`EXTERNAL_RETRIEVAL_PROVIDER=youtube`（Apify 小红书没开，
免费配额每天只有 10 条）。新增 `POST /api/onboarding/{start,clarify,select}/stream`：NDJSON 流，执行过程中
实时推送工具调用事件（`agents/onboarding/progress.py` 的 `tool_call()` 上下文管理器，没有订阅者时零开销，
原同步接口不变）。前端 `onboarding.html` 重写：对话里实时显示每个 Agent/工具（Clarifier、检索规划、用户画像、
YouTube 搜索、点评、GoalPlanner）的调用中/完成/失败状态和耗时；追问问题带模型给出的候选答案（新字段
`question_options`），可以点选或自己填写；推荐资源在对话里以卡片网格展示（YouTube 缩略图、相关度标签、
类型筛选、全选、低相关结果折叠），和右侧工作台勾选状态同步；学习计划以时间线展示。点评新增
`relevance`（1-5，越界会被夹住）并按相关度排序、前端预选最多 3 个高相关资源；检索规划的 prompt 改成
「2-5 个关键词」（之前生成长句，YouTube 搜出大量无关视频）；点评时用户的追问回答优先于（模拟的）
用户画像。YouTube 标题/简介做了 HTML 反转义。所有动态文本都做了转义。桌面端核查：1440/1280 三栏，
≤1240 工作台变抽屉（修了原来宽屏也会显示遮罩的 bug），≤900 隐藏侧栏；首页 `index.html` 的功能入口
改成样式化导航，≤1180 时工作台改为可打开的抽屉（原来直接消失）。测试 69/69（新增 6 个；
`test_onboarding.py` 显式钉死 mock，因为 `.env` 已经默认走真实渠道）。用 headless Chrome 跑过真实
端到端流程（1440 和 1100 两种宽度），每次约 3 次 YouTube search.list（300 配额单位）+ 4 次 DeepSeek 调用。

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
POST /api/onboarding/start {goal}      # 另有 /start/stream、/clarify/stream、/select/stream：NDJSON 流，实时推送工具调用事件（前端用的是流式版）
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
| `EXTERNAL_RETRIEVAL_PROVIDER` 本地默认 | 2026-11-22 起改为 `youtube`（真实，每次规划约 300 配额单位，命中本地缓存不耗配额）；测试里显式设成 mock，不受影响。想离线开发就临时改回 `mock` |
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
4. ~~Onboarding 追问/推荐阶段的会话仍在内存字典里~~ **已完成**：`onboarding_sessions` 表，
   见上方"当前状态"。
5. ~~`search_user_context` 仍是模拟实现，待接入真实的用户画像/学习记录~~ **已完成**：接入了
   origin/main 合并进来的 `learning_profile` Agent（`USER_CONTEXT_PROVIDER=profile` 开关，
   见上方最新一条）。`TutorAgent` 仍然只读 `study_plan` 里的目标/进度，没有接这份画像，
   暂未做，后续可以考虑。
6. ~~体验优化：流式输出~~ **已完成（工具调用级别）**：`*/stream` 接口实时推送每个工具的调用状态；
   还没做的是模型 token 级的流式输出（点评那一步真实耗时约 7-10s）。
7. ~~学习工作台还是演示数据，没有接入真实计划~~ **已完成**：见上方"当前状态"一节。
8. ~~完成节点后自动出题衡量掌握度、动态调整计划~~ **已完成（本轮）**：见上方"当前状态"一节的
   节点掌握度检测闭环。后续可以再打磨：真实计时器（目前靠手动确认用时）、可拖拽调整日期的
   日程 UI、辅导中途触发材料出题、轨道 B 概念去重升级为语义匹配（目前明确只做精确匹配）、
   给 YouTube 视频接字幕/转写（让更多视频资源能走轨道 A 的"原文依据"）。
9. 学习方向：无依赖步骤并行执行、给 Executor/Recommender 接更多工具、层级规划、统计 token 和
   耗时、追问轮数做成可配置、`resources` 表接入更多来源。
10. 服务器：用户提供 IP 和用户名后，按 `docs/server-setup.md` 部署，用 Claude 桌面应用的 SSH 会话直接操作服务器。
11. **（本轮新增待办）** 清理测试时在用户本地真实开发数据库里建的两条 mock 计划（id 3「Python」、
    id 4「Rust」），和用户确认后删掉，避免和真实数据混在一起。
12. **（本轮新增待办）** 多计划并行的 UI 没有做过真实浏览器渲染验证（这次同样没有可用的浏览器
    预览环境），下次打开 http://127.0.0.1:8000 建议重点看：左侧计划列表点击切换是否顺畅、
    "今日安排"多计划标签是否清晰、材料练习页新导航在窄屏抽屉模式下是否正常展开。
13. **（本轮新增待办）** 多计划目前不支持手动归档（只能靠新建计划自然堆积），如果计划越积越多
    影响体验，后续可以加一个"归档"按钮；专注时长的"近 7 天"合并目前是前端按 plan_id 并行拉
    每条计划视图后求和，计划数量很多时这里的并行请求量会线性增长，还没遇到性能问题，先不优化。

## 7. 开发日志

| 日期 | 内容 |
|---|---|
| 2026-12-23 | 新增 `local_xhs` 免费本地抓取渠道：Playwright + 独立 Chrome profile，捕获网页搜索/详情响应并以 DOM 兜底，抓取笔记正文接入现有资源缓存和规划推荐；新增首次登录与搜索 CLI、环境配置、文档、解析/分发测试。未修改本地真实密钥，未提交或推送。 |
| 2026-11-20 | 第一版：在本地独立搭了 `src/agent_planning` 框架（Planner/Executor/Critic + Blackboard + Mock/Claude）。生成 SSH 密钥并配好 GitHub。 |
| 2026-11-20 | 发现远程已有组员的 FastAPI + SQLite + 前端架构。**放弃本地那套结构**，把代码按层迁入 `backend/app/{agents,services,schemas,api}`；LLM core 换成 DeepSeek（去掉了 Claude 实现，以后可在 `llm.py` 里加回来）；config 改为自动加载 `backend/.env`；新增 `POST /api/planning/run` 和 8 个测试；更新 README、ARCHITECTURE；新增 CONTRIBUTING、CLAUDE.md、server-setup 和本文档。 |
| 2026-11-20 | 把 uv 可执行文件、uv 管理的 Python 3.12.16、uv 缓存，从用户级目录（`~/Library/Python/3.9/bin`、`~/.local/share/uv`、`~/.cache/uv`）搬进项目内的 `.toolchain/`（整个被 `.gitignore` 忽略），卸载了之前 `pip --user` 装进系统 3.9 用户环境的 uv 包，系统自带的 3.9 恢复原状。新增 `.toolchain/env.sh`，每个新 shell 用 `source .toolchain/env.sh` 代替原来的 PATH 导出。重新 `uv sync` 并跑了 11 个测试，全部通过。 |
| 2026-11-20 | 新增 Onboarding 最小链路：ClarifierAgent（判断是否需要追问）→ RecommenderAgent（规划检索 + 模拟的用户上下文/外部资源检索 + 综合推荐，事实字段来自检索结果、点评来自模型）→ 用户选择 → GoalPlannerAgent（产出学习计划）。架构按要求用 LangChain（`ChatOpenAI` 指向 DeepSeek + `with_structured_output(method="function_calling")`，因为 DeepSeek 不支持严格 json_schema 模式）。新增 `POST /api/onboarding/{start,clarify,select}` 和 12 个测试（共 23/23 通过），真实 DeepSeek 调用验证过整条链路。继续在 `feat/planning-agents-deepseek` 分支上开发，没有再开新分支。 |
| 2026-11-20 | 另一位组员在独立会话里完成了资源模块：`feat/resource-tools` 分支新增 `resources` 表、`ResourceCreate`/`ResourceUpdate`、5 个 CRUD 函数和对应的 5 个 LangChain `@tool`，通过 PR 合并进了 `main`（连同更早的 `feat/planning-agents-deepseek` PR）。详见 `docs/RESOURCES.md`。 |
| 2026-11-20 | 从最新 `main`（含上述资源模块）切出新分支 `feat/apify-xhs-external-resources`，接入 Apify 的小红书 (rednote) 爬虫 `memo23/xiaohongshu-all-in-one-scraper` 作为 `search_external_resources` 的一个真实渠道（`EXTERNAL_RETRIEVAL_PROVIDER=apify_xhs`）：新增 `apify_xhs.py`（HTTP 客户端，成本控制走 `maxTotalChargeUsd` 硬上限 + 最小 `maxResultsPerKeyword=5`）和 `resource_cache.py`（先查 `resources` 表缓存，未命中才真正调用 Apify，并把结果写回去、同一笔记被多个关键词命中时合并标签）。Apify token 存入本地 `backend/.env`（git-ignored）。新增 7 个测试（共 35/35 通过，全部 mock HTTP，不花钱）。做了一次真实调用验证（花费 `$0.005`），发现该账号是 Apify 免费计划，**这个 actor 对免费计划固定返回空结果**（`statusMessage`: "on the free plan the paid-lookup allowance could not be checked"），已记录在当时的 `docs/APIFY_XHS.md`（后续重命名为 `docs/EXTERNAL_RESOURCES.md`），本地默认仍用 `EXTERNAL_RETRIEVAL_PROVIDER=mock`。PR #2 已合并进 main。 |
| 2026-11-20 | 另一位组员在 `main` 上新增了独立的材料练习功能（`3a1f571`）：材料提取链 + 两个 LangChain Agent，支持上传、现场出题、AI 判分，新增 `/learning` 页面和四张表，复用 `resources` 表（`source="upload"`）。详见 `docs/LEARNING_FEATURE_IMPLEMENTATION.md`。本会话没有参与这部分开发，只是同步到了最新 main。 |
| 2026-11-21 | 从最新 `main`（含材料练习功能）切出新分支 `feat/apify-vulnv-youtube-sources`。**换了一个 Apify actor**：用户提供了 `vulnv/xiaohongshu-scraper`，改用官方 `apify-client` SDK（替换第一版手写的 `requests` 调用）。实测该账号免费计划下**真的能拿到数据**（第一次调用返回 10 条真实笔记，花费 `$0.04`），但有"每天 10 条结果"的全局配额，第三次调用（含和 YouTube 一起的组合调用）就已用尽，返回 0 条但不报错。新增 **YouTube Data API** 渠道（`youtube.py`，`requests` 直接调 `search.list`），真实调用验证过，返回 5 个真实视频，消耗免费配额（非金钱）。把 `resource_cache.py` 从"小红书专属"重构成通用缓存层（`CacheableItem` + `search_with_cache()`），`retrieval.py` 的 `EXTERNAL_RETRIEVAL_PROVIDER` 改成逗号分隔、支持多渠道聚合；新增 `external_errors.py` 统一错误基类，`api/onboarding.py` 一并捕获为 502。新增 12 个测试（共 63/63 通过，全部 mock，不花钱不耗配额）。把 `docs/APIFY_XHS.md` 重命名/重写为 `docs/EXTERNAL_RESOURCES.md`（两个渠道一起写）。确认前端目前没有 onboarding 页面可以接这两个渠道。Apify token 和 YouTube key 都只存在本地 `backend/.env`，未提交。|
| 2026-11-21 | 补上 Onboarding 前端页面。用户转发了一份本地孤立文件 `ai-study-agent.html`（从未进过 git），是一份和 Onboarding 流程几乎一样但完全写死假数据的聊天式 UI 原型。沿用其界面外壳（聊天记录 + 右侧工作台抽屉），把假逻辑换成真实调用，新增 `frontend/onboarding.html` + `GET /onboarding` 路由 + 侧边栏入口链接；去掉了原型里没有对应后端数据的"日程"/"进度"标签页，只留"资料"（可勾选的推荐资源）和"计划"。原型存档到 `docs/design-reference/ai-study-agent.html`，根目录重复文件已删除。用 `LLM_PROVIDER=mock EXTERNAL_RETRIEVAL_PROVIDER=mock` 在本机起了开发服务器，手动点击验证了完整流程（追问→勾选资源→生成计划），确认可用后停止了服务。|

| 2026-11-22 | Onboarding 改走真实 DeepSeek + YouTube（`.env` 的 `EXTERNAL_RETRIEVAL_PROVIDER=youtube`）。新增 `progress.py`（`tool_call()` 工具调用事件）和 3 个 NDJSON 流式接口；Clarifier 输出 `question_options`；点评输出 `relevance` 并排序；检索规划 prompt 改为短关键词；YouTube 文本 HTML 反转义；推荐时同一视频跨 query 去重。前端 `onboarding.html` 重写（工具调用动画、可点选追问、资源卡片网格、计划时间线、抽屉遮罩 bug 修复），`index.html` 导航入口美化 + 窄屏抽屉。新增 `tests/test_onboarding_stream.py`，`test_onboarding.py` 钉死 mock，69/69 通过。headless Chrome 跑通真实端到端流程。开发服务器在 Claude 桌面应用的终端标签页里运行。|
| 2026-11-22 | 把学习规划接入学习工作台：新增 `study_plan` 持久化层（`models/schemas/services/api/study_plan.py` + `agents/workbench/tutor.py`），`onboarding.select()` 生成计划后自动 `adopt_plan()`；`schedule_steps()` 用 Kahn 拓扑排期；`GoalPlannerAgent.PlanStep` 加 `estimated_minutes`。`index.html` 从演示稿改成真实仪表盘（今日安排可勾选/确认用时、总体进度单条真实完成率、近 7 天专注时长图表、真实笔记），左侧对话接入真实 `TutorAgent`（mock 分支 + `llm_factory.structured()`，和 onboarding 三个 agent 同一种写法），用 `/api/study-plan/tutor/messages/stream` 复用工具调用动画。顺手把 `llm_factory.py`/`progress.py` 挪出 `agents/onboarding/`（本来就是通用的），抽出 `api/streaming.py`（NDJSON 流式样板）和 `frontend/js/agent-stream.js`（前端流式+动画逻辑），两个页面共用，不再各自维护一份。新增 18 个测试（共 87/87 通过，mock，覆盖调度算法/落库聚合/步骤完成取消/TutorAgent mock/API 404/打通点回归）。headless Chrome 验证了真实 DeepSeek 端到端（含一次真实踩坑并修复：计划存在但还没聊过天时，误复用了"没有生效计划"的空态文案，已改成专门的"计划已就绪，开始学习吧"提示）。开发服务器在终端标签页运行，用户可直接访问 http://127.0.0.1:8000 测试。|
| 2026-11-23 | 节点掌握度检测闭环。onboarding 会话持久化（`onboarding_sessions` 表，取代 `_SESSIONS` 内存字典，`OnboardingService` 签名不变）。统一掌握度模型：新表 `concepts`/`concept_mastery`，`knowledge_points` 移除 `attempts/errors/streak/weight` 五列改为 `concept_id` 外键，新 `services/mastery.py` 是唯一读写入口（`resolve_concept`/`record_attempt`，接受可选 `connection` 避免嵌套事务），材料练习和 study_plan 节点检测共享同一份掌握度；概念去重只按归一化名称精确/大小写不敏感匹配，明确不做语义匹配。新 `services/step_check.py` + `api/study_plan.py` 新路由：完成步骤后按确定性规则自动判断轨道（已就绪上传材料 → 轨道 A，完全复用 `learning.create_quiz/get_quiz/submit`；否则有描述/简介可用 → 轨道 B，新 Agent `step_quiz`/`step_assessment`，`StepCheckQuestion` 不要求原文依据，诚实降级；都没有 → 不提供检测），评分后统一走写死的阈值判断（错题 ≥2 且正确率 <50% 才触发）自动插入带 `inserted_reason` 的补救步骤，只影响紧邻下一步，不重排计划其余部分。`models/study_plan.py` 的 `study_plan_steps` 补了 `resource_id`/`resource_summary`/`resource_key_points`/`inserted_reason` 四列（原先 `adopt_plan()` 落库时丢弃的 `ResourceOption.reason`/`key_points` 现在存起来供轨道 B 使用），`services/resources.py` 新增 `get_resource_by_url()`。前端 `index.html` 新增"要不要做个小检测"提示卡片（参考多邻国，可跳过）+ 对话内答题/评分 UI，复用 `agent-stream.js` 的工具调用动画，插入补救步骤后自动刷新右侧工作台。新增 25 个测试（`test_mastery.py`、`test_step_check.py` 等），共 107/107 通过，mock。headless Chrome 真实端到端验证：轨道 B 对 YouTube 视频步骤真实出题，故意答对 1/错 1，评分准确且按设计未触发插入（低于阈值）——真实场景验证了阈值约束确实生效。**本地数据库需要重建**：`knowledge_points` 表结构变了，项目无迁移框架，已删除本地 `backend/data/app.db` 并确认重启重建成功，组员拉到这个分支后需要做同样的事。|
| 2026-11-23 | 先 `git merge origin/main`（fast-forward 到 `36b07d1`，带来独立的 `learning_profile` 画像模块和历史记忆出题）再 `git stash pop` 合并本地未提交改动，`agents/learning.py`/`services/learning.py` 里两边相邻但不重叠的改动都保留，119/119 通过确认基线。然后：①多计划并行——`study_plan.adopt_plan()` 不再归档旧计划，新增 `list_active_plans()`/`get_plan_view(plan_id)`/`get_today_overview()`（跨计划合并今日安排），`list_tutor_messages`/`send_tutor_message` 必传 `plan_id`（辅导对话按计划隔离），新增 `GET /study-plan/{plans,plans/{id},today}`，顺手修了 `complete_step`/`reopen_step` 多计划后返回错计划视图的 bug；②接入 `learning_profile`——新增 `USER_CONTEXT_PROVIDER` 开关（默认 mock），`search_user_context` 的 `profile` 分支调用 `build_profile()` 取摘要拼 snippet，`LLMError` 降级回 mock，工作台新增"我的学习画像"按需入口；③三页侧栏统一——新增 `frontend/css/sidebar.css`（颜色写死不依赖各页 `--accent`），`index.html`/`onboarding.html` 删重复内联样式改 `<link>`，`learning.html` 原来完全没有跳转另两页的导航，在 `#material-library` 里插入品牌头+三链接导航（不破坏原有窄屏媒体查询的直接子选择器），移除纯重复的 `<header class="topbar">`；④`index.html` 左侧"当前计划"单卡片换成可点击切换的计划列表，右侧"今日安排"/"总体进度"/"专注时长"/"笔记"都改成跨计划聚合（专注时长按日期对齐客户端求和各计划 `week_focus`，没加新的后端统计端点）。新增 15 个测试，共 121/121 通过，mock。用 `LLM_PROVIDER=mock` 起服务 + curl 端到端验证了多计划摘要/合并今日安排/聊天隔离/`complete_step` 返回正确计划的 bug 修复，并用真实本地数据库直接验证了 `search_user_context` 的 `profile` 分支确实读到了真实的 4 条计划/31 条活动生成连贯画像。**没有可用的浏览器预览环境**，UI 视觉效果没做真实渲染验证，只做了 DOM/CSS 审查；curl 测试在用户本地数据库里留下了两条 mock 测试计划（id 3/4），待确认是否清理。|

## 8. 新对话开场提示词（可以直接复制）

```
这是小组协作的学习规划助手项目（多 agent planning），本地路径 /Users/bigorange/Documents/Agent/project。
请先阅读 CLAUDE.md 和 docs/HANDOFF.md，了解背景、协作规则和当前进度，
然后从「6. 当前状态 / 下一步待办」继续。完成后记得更新 HANDOFF.md。
```

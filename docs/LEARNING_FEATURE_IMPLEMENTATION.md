# 材料驱动自适应练习：整体实现说明

更新日期：2026-11-21。本文描述当前已实现的功能，供组员开发、演示与交接使用。

提交前验证：51 项全量测试通过，包含原 Planning、Onboarding、资源 CRUD、缓存和健康检查；新增文件通过 Ruff 静态检查与格式化，前端通过 Prettier 格式化和 Node 语法检查。真实模型在临时数据库中完成两轮各五题（0/5、5/5），第二轮使用全部第一轮建议，用时 23.61 秒。新增运行依赖仅 pypdf，原有依赖版本未更换。测试覆盖内未发现其他功能回归，不等同于生产环境无风险保证。

## 1. 功能目标与范围

### 知识点历史记忆工具（2026-11-22）

复用 learning_quizzes 中的已评分记录，不新增表。两个 Agent 均挂载 get_learning_history(knowledge_id)，只允许查询当前轮次涉及的知识点，返回最近五次已评分作答（新到旧）：题干、选项、参考答案、用户答案、判分反馈、误解假设以及当时测试的建议来源。未提交轮次和当前待评分轮次不进入历史。

新评分保存 graded_at，在最终事务中记录实际保存时间；旧轮次缺失该字段时明确标为 created_at_approximation，仅按创建时间近似排序，不回填伪造评分时间。
出题前和评分前各保存历史快照 history_used / assessment_history_used，内含来源 quiz_id、question_id；答题前隐藏历史快照，评分后可在轮次与工具轨迹中核对。

练习 Agent 有三个业务工具：sample_knowledge、read_question_history、get_learning_history。评估 Agent 有两个：read_submission、get_learning_history。历史工具逐知识点读取；运行上限调整为 24 以容纳最多五个历史查询，无额外 Agent 或重试循环。
Prompt 区分历史事实与当时的误解假设：相同知识点再次错误不等于同类错误；正确仅表示本题表现。练习根据历史选择基础区分、换情境核实或迁移应用，在 adaptation 说明依据；评估可修正过去假设。

验证：材料练习 12 项测试通过，覆盖历史作用域、未评分排除、来源快照、评分时间和旧记录兼容。真实临时数据库两轮运行 30.95 秒，第二轮两角色各查询五个知识点历史。全量 89 项测试中 84 项通过；5 项原 study_plan 测试因 date.today() 与实现 UTC 日期不一致失败，本次未改动该模块。

用户上传自己的学习材料，系统提取知识点并保存；每次练习按知识点权重现场生成题目，用户提交后由 AI 对整轮答案判分并生成报告。程序根据判分更新知识点统计，使后续练习更容易覆盖薄弱内容。

当前实现一个材料提取链和两个 Agent。没有 Supervisor、Agent 相互调用、争议复核或反向修订循环。两个 Agent 通过知识点对应的练习建议进行异步协作。用户显式点击“生成新一轮”开始下一次练习。

## 2. 业务流程

```mermaid
flowchart TD
    A[用户上传材料] --> B[本地格式解析与文件保存]
    B --> C[材料提取链：知识点、解释、引用]
    C --> D[(知识点数据库)]
    D --> E[程序按权重无放回抽样]
    E --> F[练习 Agent：读取知识点与历史题目并出题]
    F --> G[(保存本轮题目与参考答案)]
    G --> H[用户作答并提交整轮]
    H --> I[评估 Agent：AI 判分并生成报告]
    I --> J[事务保存报告并更新统计和权重]
    J --> D
```

### 2.1 上传与材料登记

浏览器将原文件字节发送到上传接口，文件名通过 query 参数传递，不使用 multipart。
后端先提取文本，通过校验后把原文件保存在运行数据库同级的 `uploads/` 目录，使用随机文件名。
复用 `resources` 表保存标题、正文、下载 URL 和文件元信息；`learning_materials` 保存文件关联及提取状态。

上传与知识点提取是两个 API。页面连续执行这两步：如果文件上传成功而模型调用失败，材料保留为 `pending`，用户可在材料列表重新提取，无须再次上传。

### 2.2 知识点提取

服务层读取材料正文，调用 LangChain 结构化链，得到知识点名称、解释和原文引用，一次性入库并将材料设为 `ready`。
已就绪材料再次请求提取时直接返回已有知识点，不重复插入。最终入库使用事务，避免并发请求重复创建知识点。

### 2.3 现场出题与缓存

用户选择材料与题数（API 支持 1～5，默认 5）。程序按当前权重抽取不同知识点，不足题数时减少题数。
读取该材料最近十轮练习，从中筛选本轮知识点的历史题干，最多二十道，交给练习 Agent 参考。
Agent 为每个抽中的知识点生成一道选择题或简单填空题，题型由 Agent 决定。

服务层校验生成题目数量及知识点 ID，分配题目 ID、练习 ID，再把完整结果保存为 `answering`。
对前端返回时移除参考答案、解释和可能包含答案的调用轨迹。刷新通过已保存的练习 ID 恢复同一轮题目，不重新生成。

### 2.4 AI 判分与报告

整轮提交后，评估 Agent 读取完整题目、参考答案、用户答案和关联知识点依据，负责所有题型的判分。
报告包含逐题 `correct`、`feedback`，以及整轮 `summary`、`advice`。服务层检查报告准确覆盖全部题目，再计算正确题数。

报告、答案和知识点统计在同一个写事务中保存，轮次状态改为 `graded`。重复提交已评分轮次直接返回现有结果，不再次计数；并发提交最终保存时也会重新检查状态。

### 评估到练习的交接

评估 Agent 对每道错题输出 guidance：possible_misunderstanding（可能误解）、next_check（下次检测目标）、question_suggestion（具体出题建议）。证据不足或只答“不知道”时明确表示原因不明，不强行诊断。
模型实际输出在每道 Grade 上平铺这三个字符串字段，服务层整理为 guidance 对象，避免嵌套可空结构的模型兼容问题。51 项测试通过；真实两轮验证用时 15.03 秒，第一轮产生两条建议，第二轮使用一条并记录 adaptation。未对已有历史错题自动补充建议。
新增 learning_guidance 表，以 knowledge_id 为主键保存最新建议、source_quiz_id、source_question_id 和更新时间；随评分事务统一保存。旧轮次不回填建议。
sample_knowledge 工具将 practice_guidance 一起返回给练习 Agent。该知识点再次抽中时，Agent 按建议出一道新题，并输出 adaptation 说明如何回应；缺少说明则拒绝保存。
轮次中 guidance_used 保存所用建议快照及来源。作答前隐藏快照与 adaptation 防止提示答案，评分后可核对；报告显示可能误解与下一题建议，知识点详情显示当前检测目标。
该知识点答对后删除当前建议，答错则覆盖为最新建议，历史报告及快照保留。权重规则保持不变。没有额外模型调用或复核循环。

入口为 `/learning`，原首页提供跳转链接。此前固定题库 Demo 已移除；更早的 onboarding 和通用 planning 模块仍独立保留，不参与此流程。


## 3. 架构与代码职责

| 文件 | 职责 |
|---|---|
| `frontend/learning.html` | 上传、材料列表、知识点统计、答题和报告页面 |
| `frontend/js/learning.js` | API 调用、界面渲染、练习 ID 本地保存与恢复 |
| `backend/app/api/learning.py` | HTTP 路由、文件流大小限制与错误映射 |
| `backend/app/services/document_text.py` | 各文件格式的本地文本提取 |
| `backend/app/services/learning.py` | 上传、提取、抽样、生成、提交、事务及统计更新 |
| `backend/app/agents/learning.py` | 模型工厂、材料提取链、两个 Agent 及实际 prompt |
| `backend/app/tools/learning.py` | 请求作用域内的只读 LangChain tools |
| `backend/app/schemas/learning.py` | 请求及模型输出的 Pydantic 结构 |
| `backend/app/models/learning.py` | 四张业务表的建表 SQL |
| `backend/app/db.py` | 初始化表及 SQLite 连接、提交与回滚 |

## 4. 材料提取链与 Agent

### 4.1 材料提取链

实现：`ChatPromptTemplate | ChatOpenAI.with_structured_output(Extraction, method="function_calling")`。
它是固定输入输出的单次结构化模型调用，没有 Agent 工具调用循环。

Prompt 要求：仅依据原文提取可独立练习的知识点，按实际内容覆盖各章节、合并重复概念，不预设数量。Schema 要求至少一个知识点，不设数量上限；实际输出仍受模型上下文、输出长度和请求超时影响。每点包含名称、解释和原语言引用，不翻译或改写引用。
引用只差排版空白时会映射回原文片段；其余差异目前不阻止入库，界面显示模型引用供核对，因此不能将所有引用视为已严格验证的原文。

### 4.2 练习 Agent（内部角色名 `quiz`）

通过 LangChain `create_agent` 创建，输出 `QuizDraft`。

| Tool | 参数 | 能力与边界 |
|---|---|---|
| `sample_knowledge()` | 无 | 读取程序已抽好的本轮知识点、解释、依据及统计；重复调用不重新抽样 |
| `read_question_history()` | 无 | 读取所选知识点的历史题干，最多二十道 |

Prompt 要求必须读取两个工具，为每个知识点恰好出一道题，尽量变换历史题目的情境或问法；选择题四个选项，参考答案为 A/B/C/D；填空一个明确空位，附简短参考答案。只使用材料内容，不评分或更新统计。

题目结构：`knowledge_id`、`kind`、`prompt`、`options`、`answer`、`explanation`；保存时追加唯一 `id`。

### 4.3 评估 Agent（内部角色名 `assessment`）

通过 LangChain `create_agent` 创建，输出 `Report`。

| Tool | 参数 | 能力与边界 |
|---|---|---|
| `read_submission()` | 无 | 读取当前轮全部题目、参考答案、用户答案和关联知识点依据 |

Prompt 要求所有题型由 AI 判分，填空接受语义等价表达，以材料与题意为准，不盲从参考答案；完整逐题反馈并给出短小建议，不由单题推断全面能力。发现题目问题可在反馈中说明，但不会触发出题者复核，也没有单独的无效题状态。

### 4.4 共同边界与运行方式

三个业务工具均无参数、只读，绑定当前请求上下文，不能读取任意资源、执行 SQL 或改写统计。
两个 Agent 使用 `ToolStrategy(schema, handle_errors=False)` 返回结构化结果；中间件固定按顺序调用读取工具，随后强制结构化提交；接受结果前再次检查工具调用记录。工具路由没有自主决策，自主判断仅体现在题型/情境/干扰项设计、误解假设及评分。
`QuizDraft`、`Report` 是 LangChain 结构化输出工具，不是额外业务 Agent。

模型为现有 DeepSeek 的 OpenAI 兼容接口，`temperature=0.2`、`timeout=90` 秒、`max_retries=0`，Agent 图递归上限 10。一次 Agent 执行可能包含多次模型请求。
没有 mock 降级、自动重试或自修复循环。完整生效 prompt 以 `backend/app/agents/learning.py` 中的 `MATERIAL_PROMPT` 和 `PROMPTS` 为准。

## 5. 文件支持

| 格式 | 提取方式 |
|---|---|
| PDF | pypdf 提取文本，附页码，忽略无文本页 |
| DOCX | 标准库读取 Office ZIP/XML，提取正文与表格段落 |
| PPTX | 按幻灯片编号读取文字，附幻灯片序号 |
| XLSX | 读取工作表、单元格、共享字符串及已缓存数值；不执行公式 |
| CSV | 按行解析，用分隔符拼接单元格 |
| HTML/HTM | 提取文本，忽略 script/style |
| TXT/MD | 解码正文，支持 UTF-8、带 BOM 的 UTF-16、GB18030 |

单文件最多 20 MB，提取正文最多 100000 字符。无可提取文字、加密/损坏文件或超限会明确报错。
图片与扫描件暂不支持 OCR，旧版 DOC/PPT/XLS 需先另存为新版格式。图表、图片中的知识不会自动识别。

## 6. 数据结构

| 表 | 主要字段与用途 |
|---|---|
| `resources`（复用） | `source=upload`、标题、正文、原文件 URL、元信息 |
| `learning_materials` | `resource_id`、存储文件名、`status`（pending/ready）、提取 trace |
| `knowledge_points` | 所属资源、名称、解释、引用、作答次数、错误次数、连对次数、权重、最近练习时间 |
| `learning_guidance` | 每知识点最近建议、来源轮次/题目和更新时间，正确后清除 |
| `learning_quizzes` | 轮次 ID、资源 ID、创建时间、JSON 状态 `state` |

轮次 JSON 保存题目、抽样时的知识点权重快照、状态、工具调用轨迹；评分后追加用户答案、报告和正确题数。
题目缓存使用 SQLite，无独立缓存服务。浏览器 localStorage 保存最近练习 ID 及按轮次区分的答案草稿，刷新可恢复，评分成功后清除该轮草稿。

### 前端交互

材料库支持名称搜索、选中状态和失败后的重新提取。桌面端材料库与工作区分栏，窄屏纵向排列。
工作区提供知识点数、待针对性复习数和累计作答数。答题时收起出题设置，显示已答进度；切换材料前提示未提交练习。
报告集中展示成绩、原题选项、答案对照和反馈，支持只看错题，并展示误解线索与题目适配说明。知识点详情和工具轨迹默认折叠。
加载、上传提取、出题和评分使用不同等待提示；新增独立 learning.css、焦点样式、触摸尺寸和 reduced-motion 支持。后端 API 与 Agent 流程未更改。

## 7. 抽样与权重

每个知识点初始 `attempts=0, errors=0, streak=0, weight=3`。

| 判分结果 | 更新规则 |
|---|---|
| 每次有效提交 | attempts 加一，更新最近练习时间 |
| 错误 | errors 加一，streak 归零，weight 加二，上限 10 |
| 正确 | streak 加一；达到连续两次正确后，每次 weight 减一，下限 1 |

连续是指同一知识点的连续作答，不要求连续两轮都出现该知识点。权重不会随时间自动变化。
每轮使用 `random.choices` 按权重抽一个，移出候选池后继续抽，直到达到题数或池为空。高权重提高被抽中机会，不保证下轮一定出现；最低权重仍保留抽中机会。

## 8. API 清单

| 方法 | 路径 | 请求与返回 |
|---|---|---|
| GET | `/api/learning/materials` | 材料列表、状态、知识点数量 |
| POST | `/api/learning/materials?filename=文件名` | 原始文件字节；返回资源 ID、标题、pending 状态 |
| POST | `/api/learning/materials/{resource_id}/extract` | 提取并返回 points、trace；已就绪时返回已有结果 |
| GET | `/api/learning/materials/{resource_id}/knowledge` | 知识点内容及学习统计 |
| GET | `/api/learning/files/{file_id}` | 下载原始文件 |
| POST | `/api/learning/quizzes` | `{"resource_id":5,"count":5}`；返回本轮题目 |
| GET | `/api/learning/quizzes/{quiz_id}` | 未提交题目或已评分报告 |
| POST | `/api/learning/quizzes/{quiz_id}/submit` | `{"answers":{"题目ID":"答案"}}`；返回评分后完整轮次 |

缺失记录通常返回 404，输入或业务校验失败返回 422，文件字节超限返回 413，模型连接/执行/认证失败返回 502，模型超时返回 504。材料上传成功后，后续模型失败不会删除材料。
所有接口均为同步业务处理，长调用期间页面显示等待状态；当前没有后台任务或进度流。

## 9. 运行与验证

沿用现有 `backend/.env` 中的 DeepSeek 配置，密钥不写入源代码或文档。在仓库根目录运行：

```powershell
uv sync --project backend
uv run --project backend python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8013
```

访问 `http://127.0.0.1:8013/learning`，接口文档为 `/docs`。后端须能够连接模型服务。

测试在 backend 目录执行：

```powershell
.venv/Scripts/python.exe -m unittest discover -s tests
```

目前 51 项测试通过，覆盖格式解析、上传下载、知识提取幂等、答案隐藏、评分保存、不重复计数、异常输出及连对降权等。
真实两轮调用脚本为 `backend/run_learning_check.py`，会发送测试材料给已配置模型，使用临时数据库和上传目录，退出后清理，不写入日常数据；最近记录位于 `docs/experiments/learning-live.json`，每次运行记录具体耗时和完整建议交接快照，提交前重新验证。

2026-11-21 对用户《5. Planning in LLM Agents.pdf》三轮已保存结果进行独立重算：共 15 次作答、9 次错误，逐知识点 attempts/errors/streak/weight 与数据库全部一致。例：“计划的工作定义”和“计划作为安全边界”分别两次错误，均为 3→5→7。本次仅核验计数和更新，不代表重新验证 AI 判分的准确性。

## 10. 当前限制

- AI 可能出错或重复出题，报告没有自动复核，错判会影响权重。
- 知识点提取一次处理全文，不支持超长材料分块和增量合并。
- 原文引用不保证逐字验证，Office/PDF 的复杂排版可能丢失结构。
- 单用户本地使用，无登录、用户数据隔离、跨设备同步或完整练习历史列表。
- 未验证长期学习效果，也未证明双 Agent 优于单 Agent；当前交付目标是材料到练习反馈的可运行闭环。

# 学习画像 Agent

接口 `POST /api/learning-profile` 只读现有学习数据，返回可供规划模块消费的结构化画像。
不传请求体、传 `{}` 或 `{"query": null}` 时生成整体画像。传 `{"query":"重规划"}` 或 `{"query":["重规划","工具调用"]}` 时生成相关领域画像。空白查询按整体处理。

## 工具与自主查询

使用 LangChain `create_agent` 和 `ToolStrategy(ProfileInference)`。Agent 自己选择工具、扩展关键词、翻页及进一步读取的来源，没有固定工具调用顺序。模型复用 learning.get_model，max_retries=0，图递归上限40。

| 工具 | 查询内容 |
|---|---|
| get_user_overview | 对现有表聚合材料、知识点、计划、已评分轮次数及当前计划，不新增总览表 |
| search_learning_content | 按任一关键词匹配上传材料和知识点，空关键词浏览全部 |
| read_learning_content | 材料正文按字符分页，或读取知识点解释、引用及统计 |
| get_practice_history | 实际题目、用户与参考答案、判分、误解假设和建议来源，支持知识点或关键词过滤 |
| get_plan_and_activity_history | 计划、步骤状态/用时、辅导消息和笔记 |

工具分页返回 total、offset、has_more。关键词匹配是本地不区分大小写的子串搜索，语义扩展由 Agent 生成关键词。画像会说明数据不足及未覆盖范围。当前是单用户数据库，查询范围为该数据库真实保存的学习数据。

## 输出

默认响应提供 summary 综合摘要及少量重点发现，隐藏 evidence 和 tool_calls。请求传入 include_details=true 时返回证据明细和工具轨迹。服务函数 build_profile(query=None, include_details=False) 支持同样行为。
工具精确统计已评分轮数 graded_quizzes 和题目作答数 graded_questions，练习检索也返回单位 question_attempt 与匹配轮数 matching_quiz_count。模型自然语言中的细分数量仍可能误述，调用方使用计数时应读取工具统计。

- mode、original_query、expanded_keywords 描述整体或领域范围。
- summary 提供可直接用于规划上下文的综合学习画像。
- material_summary、learning_context 总结材料主题、已保存目标和活动。
- findings 包含 topic、assessment、reasoning_summary、uncertainty、evidence_refs。
- planning_considerations 提供供规划者权衡的建议，每项附来源。
- missing_information 明确未知、采样及匹配局限。
- evidence 保存实际工具返回的数据；每个来源分配本次请求内的 E1/E2 短编号，同时 source_ref 保留 material/knowledge/attempt/plan 等原标识。
- tool_calls、sources_consulted 和 generated_at 供调用方核对覆盖范围。

服务层校验所有 findings 和 planning_considerations 的引用都来自实际查询。引用合法性不代表语义已由程序验证。
Prompt 明确区分实际作答与历史 AI 判断，材料存在只代表接触，权重不是能力分数。无练习时标为证据不足。既有模拟用户画像未修改，新工具只读真实保存的表。

## 集成边界和验证

新增 agents/tools/services/schemas/api 下的 learning_profile.py，main.py 仅注册新路由。当前接口按请求生成，不写表或修改计划；规划调用方可消费响应，已有规划流程未自动调用该接口。
接口和只读工具测试覆盖空数据、查询类型、分页、关键词匹配及非法证据引用。全量92项测试通过。
真实领域调用已验证自主扩展查询、读取材料/练习/计划并生成13项推断，证据引用校验通过。默认空库整体模式实际调用了总览、材料、练习和计划四个工具，返回空推断及缺少证据说明。

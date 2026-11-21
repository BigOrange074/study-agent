# 材料练习 Agent 说明

完整实现已统一到 [材料练习整体实现文档](LEARNING_FEATURE_IMPLEMENTATION.md)，包括业务流程、文件支持、数据表、API、模型配置、测试与边界。

当前架构为材料提取链 + 练习 Agent + 评估 Agent。工具如下：

| 角色 | 业务工具 | 输出 |
|---|---|---|
| 材料提取链 | 无 | Extraction：知识点、解释、引用 |
| 练习 Agent | sample_knowledge、read_question_history | QuizDraft：题目、答案、解释和 adaptation |
| 评估 Agent | read_submission | Report：逐题判分、误解假设、下次检测目标和建议 |

工具读取顺序由中间件固定，模型不自主选择工具。模型决定题目内容、评分及错误原因假设；程序决定抽样、保存和计数。评估建议通过 learning_guidance 交给后续练习，轮次保存来源快照；没有直接相互调用或复核循环。

实际 prompt 位于 backend/app/agents/learning.py；业务 tools 位于 backend/app/tools/learning.py。结构化输出由 ToolStrategy 执行，材料提取使用 function_calling 链。

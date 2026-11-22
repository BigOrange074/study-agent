"""第一步：接收用户输入，判断信息是否足够，不够就生成追问问题。"""
from app.agents.progress import tool_call
from app.config import get_llm_provider
from app.schemas.onboarding import ClarificationCheck

_SYSTEM_PROMPT = (
    "你是学习规划助手的意图澄清员。你会拿到用户的学习目标，以及可能已有的追问问答。\n"
    "判断信息是否足以帮用户规划搜索和学习路径：通常需要知道大致基础水平、可投入的时间、"
    "偏好的学习方式（如看书/视频/项目实践）、具体想学的子方向。\n"
    "如果已有问答里已经覆盖了关键信息，就不要再追问。最多追问 3 个具体、简短的问题。\n"
    "每个问题都要在 question_options 里给出 2-4 个简短的候选答案（按顺序与 questions 对应），"
    "覆盖常见情况，方便用户直接点选。\n"
    "normalized_goal 字段要把目标和已有问答整理成一句完整、具体的学习目标描述。"
)


def _format_qa_history(qa_history: list[dict]) -> str:
    if not qa_history:
        return "（暂无追问记录）"
    return "\n".join(f"- 问：{qa['question']}\n  答：{qa['answer']}" for qa in qa_history)


class ClarifierAgent:
    def __init__(self, provider: str | None = None):
        self.provider = (provider or get_llm_provider()).lower()

    def check(self, raw_goal: str, qa_history: list[dict]) -> ClarificationCheck:
        with tool_call("clarifier", "ClarifierAgent · 分析学习目标", detail=raw_goal[:80]) as call:
            if self.provider == "mock":
                check = self._check_mock(raw_goal, qa_history)
            else:
                check = self._check_llm(raw_goal, qa_history)
            call.result = (
                f"还有 {len(check.questions)} 个可补充的点" if check.needs_clarification and check.questions
                else "信息足够，进入检索"
            )
            return check

    def _check_mock(self, raw_goal: str, qa_history: list[dict]) -> ClarificationCheck:
        # 确定性规则：第一轮如果用户没提到时间/基础，就追问一次；追问过一轮后直接放行，
        # 保证最小链路里不会无限循环。
        if not qa_history:
            missing_keywords = ("小时", "时间", "基础", "零基础", "入门", "周")
            if not any(k in raw_goal for k in missing_keywords):
                return ClarificationCheck(
                    normalized_goal=raw_goal,
                    needs_clarification=True,
                    questions=["你目前在这方面的基础怎么样？", "每周大概能投入多少时间学习？"],
                    question_options=[["零基础", "学过一点", "有项目经验"], ["3 小时以内", "3-6 小时", "6 小时以上"]],
                )
        normalized = raw_goal
        if qa_history:
            answers = "；".join(qa["answer"] for qa in qa_history)
            normalized = f"{raw_goal}（补充信息：{answers}）"
        return ClarificationCheck(normalized_goal=normalized, needs_clarification=False, questions=[])

    def _check_llm(self, raw_goal: str, qa_history: list[dict]) -> ClarificationCheck:
        from langchain_core.prompts import ChatPromptTemplate

        from app.agents.llm_factory import structured

        prompt = ChatPromptTemplate.from_messages([
            ("system", _SYSTEM_PROMPT),
            ("human", "原始学习目标：{goal}\n已有追问问答：\n{qa_history}"),
        ])
        chain = prompt | structured(ClarificationCheck)
        return chain.invoke({"goal": raw_goal, "qa_history": _format_qa_history(qa_history)})

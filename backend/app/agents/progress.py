"""工具调用进度事件：让前端在对话里实时展示"正在调用哪个工具 / Agent"。

agent 和检索函数里用 `with tool_call("youtube_search", "YouTube 搜索", detail=query) as call:`
包住一次工具调用；没有订阅者（普通同步接口、单元测试）时什么都不做，零开销。
流式接口（api/onboarding.py 的 */stream）在工作线程里调用 `subscribe(callback)` 注册回调，
回调收到的事件形如：

    {"event": "tool", "id": "t3", "tool": "youtube_search", "label": "YouTube 搜索",
     "status": "start" | "done" | "error", "detail": "...", "result": "...", "elapsed_ms": 812}
"""
import itertools
import time
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Callable, Iterator

ProgressCallback = Callable[[dict], None]

_callback: ContextVar[ProgressCallback | None] = ContextVar("onboarding_progress_callback", default=None)
_ids = itertools.count(1)


def subscribe(callback: ProgressCallback | None) -> None:
    """在当前上下文（通常是流式接口的工作线程）里注册进度回调。"""
    _callback.set(callback)


def emit(event: dict) -> None:
    callback = _callback.get()
    if callback is not None:
        callback(event)


class _ToolCall:
    def __init__(self) -> None:
        self.result: str = ""


@contextmanager
def tool_call(tool: str, label: str, detail: str = "") -> Iterator[_ToolCall]:
    """包住一次工具 / Agent 调用，开始、结束、失败各发一条事件。调用方可设置 call.result 作为完成摘要。"""
    if _callback.get() is None:
        yield _ToolCall()
        return
    call_id = f"t{next(_ids)}"
    started = time.monotonic()
    base = {"event": "tool", "id": call_id, "tool": tool, "label": label, "detail": detail}
    emit({**base, "status": "start"})
    call = _ToolCall()
    try:
        yield call
    except Exception as error:
        emit({**base, "status": "error", "result": str(error)[:300], "elapsed_ms": _elapsed(started)})
        raise
    emit({**base, "status": "done", "result": call.result, "elapsed_ms": _elapsed(started)})


def _elapsed(started: float) -> int:
    return int((time.monotonic() - started) * 1000)

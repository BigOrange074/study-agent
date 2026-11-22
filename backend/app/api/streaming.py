"""NDJSON 流式接口的共享样板：一行一个 JSON，边执行边推送 agents/progress.py 的工具调用事件。

api/onboarding.py 和 api/study_plan.py 的 */stream 接口都用这里的 make_stream_endpoint，
不重复实现"开子线程跑业务逻辑 + 用队列把事件转成 HTTP 流"这一段。事件类型：
  {"event": "tool", ...}                       见 agents/progress.py 的 tool_call()
  {"event": "result", "data": <和对应同步接口的返回体完全一致>}
  {"event": "error", "status": <某个 error_map 命中的状态码> | 500, "detail": "..."}
"""
import json
import queue
import threading
from typing import Callable, Iterator

from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.agents import progress

_STREAM_END = object()


def _ndjson(event: dict) -> str:
    return json.dumps(event, ensure_ascii=False) + "\n"


ErrorMap = dict[type[Exception] | tuple[type[Exception], ...], int]


def make_stream_endpoint(work: Callable[[], BaseModel], error_map: ErrorMap) -> StreamingResponse:
    """work() 跑真正的业务逻辑（同步、可能耗时），error_map 把特定异常类型映射成 HTTP 状态码
    （未命中的异常一律按 500 处理）；两者都在子线程里执行，边跑边把 progress.tool_call() 产生的
    事件、以及最终结果/错误，通过队列喂给 NDJSON 响应流。

    流已经开始发送后不能再改 HTTP 状态码，所以错误也是以 {"event": "error", "status": ...} 的
    形式写进流里，由前端自己判断，而不是真的返回对应的 HTTP 状态码。
    """
    events: queue.Queue = queue.Queue()

    def run() -> None:
        progress.subscribe(events.put)  # 新线程有独立的 context，只影响这一次请求
        try:
            result = work()
            events.put({"event": "result", "data": result.model_dump()})
        except Exception as error:  # noqa: BLE001 —— 按 error_map 分类，未命中的归为服务器内部错误
            for exc_types, status in error_map.items():
                if isinstance(error, exc_types):
                    events.put({"event": "error", "status": status, "detail": str(error)})
                    break
            else:
                events.put({"event": "error", "status": 500, "detail": f"服务器内部错误：{error}"})
        finally:
            events.put(_STREAM_END)

    def body() -> Iterator[str]:
        threading.Thread(target=run, daemon=True).start()
        while True:
            event = events.get()
            if event is _STREAM_END:
                return
            yield _ndjson(event)

    return StreamingResponse(
        body(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )

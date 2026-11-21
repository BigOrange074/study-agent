"""Real LangChain HTTP smoke test; calls the configured model, no synthetic fallback."""

import json
import os
import tempfile
import time
from pathlib import Path

from app.main import app
from app.services.learning import get_quiz
from fastapi.testclient import TestClient

MATERIAL = """Python 函数学习笔记
函数使用 def 定义。参数接收调用者传入的数据，例如 def add(a, b): return a + b。
print(x) 将 x 显示到屏幕，不会把 x 返回给调用者。
return x 将 x 交给调用者并立即结束当前函数，return 后的语句不会执行。
没有执行带值 return 的函数默认返回 None。
def greet(name="同学"): return "你好，" + name，其中 name 有默认值；不传入参数时使用默认值。
"""


def checked(response):
    if response.status_code != 200:
        raise RuntimeError(f"{response.status_code}: {response.text}")
    return response.json()


def run_check():
    started = time.monotonic()
    result = {}
    with TestClient(app) as client:
        material = checked(
            client.post(
                "/api/learning/materials?filename=python-live-check.md",
                content=MATERIAL.encode("utf-8"),
            )
        )
        print("uploaded", material["id"], flush=True)
        extraction = checked(
            client.post(f"/api/learning/materials/{material['id']}/extract")
        )
        result["material"] = material
        result["extraction"] = extraction
        print("extracted", len(extraction["points"]), flush=True)
        rounds = []
        for index in range(2):
            quiz = checked(
                client.post(
                    "/api/learning/quizzes",
                    json={"resource_id": material["id"], "count": 5},
                )
            )
            private = get_quiz(quiz["id"], public=False)
            answers = {
                q["id"]: ("不知道" if index == 0 else q["answer"])
                for q in private["questions"]
            }
            graded = checked(
                client.post(
                    f"/api/learning/quizzes/{quiz['id']}/submit",
                    json={"answers": answers},
                )
            )
            rounds.append(graded)
            print("graded round", index + 1, graded["correct_count"], flush=True)
        result["rounds"] = rounds
        result["knowledge_after"] = checked(
            client.get(f"/api/learning/materials/{material['id']}/knowledge")
        )
    result["seconds"] = round(time.monotonic() - started, 2)
    assert result["rounds"][1]["guidance_used"], "第二轮必须实际读取第一轮建议"
    target = Path(__file__).resolve().parents[1] / "docs/experiments/learning-live.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("saved", target, result["seconds"], flush=True)


def main():
    previous = os.environ.get("DATABASE_PATH")
    try:
        with tempfile.TemporaryDirectory(prefix="learning-check-") as directory:
            os.environ["DATABASE_PATH"] = str(Path(directory) / "check.db")
            run_check()
    finally:
        if previous is None:
            os.environ.pop("DATABASE_PATH", None)
        else:
            os.environ["DATABASE_PATH"] = previous


if __name__ == "__main__":
    main()

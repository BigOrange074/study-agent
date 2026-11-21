import logging

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from openai import APIConnectionError, APITimeoutError, AuthenticationError

from app.config import get_database_path
from app.db import get_connection
from app.schemas.learning import QuizRequest, Submission
from app.services import learning
from app.services.document_text import MAX_FILE_BYTES

router = APIRouter(prefix="/learning", tags=["learning"])
logger = logging.getLogger(__name__)


def call(fn, *args):
    try:
        return fn(*args)
    except KeyError as exc:
        raise HTTPException(404, "记录不存在") from exc
    except learning.LearningError as exc:
        raise HTTPException(422, str(exc)) from exc
    except APITimeoutError as exc:
        raise HTTPException(
            504, "模型响应超时。已上传的文件仍保留，请稍后重试当前步骤。"
        ) from exc
    except APIConnectionError as exc:
        raise HTTPException(
            502,
            "无法连接模型服务。已上传的文件仍保留，请检查后端网络后重试提取或评分。",
        ) from exc
    except AuthenticationError as exc:
        raise HTTPException(502, "模型服务认证失败，请检查后端 API 配置。") from exc
    except Exception as exc:
        logger.error("Learning operation failed: %s", type(exc).__name__)
        raise HTTPException(502, "Agent 执行失败，本次结果未保存。请重试。") from exc


@router.get("/materials")
def materials():
    return learning.materials()


@router.post("/materials")
async def upload(request: Request, filename: str):
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > MAX_FILE_BYTES:
            raise HTTPException(413, "文件大小不能超过 20 MB")
    return call(learning.upload, filename, bytes(raw))


@router.post("/materials/{resource_id}/extract")
def extract(resource_id: int):
    return call(learning.extract, resource_id)


@router.get("/materials/{resource_id}/knowledge")
def knowledge(resource_id: int):
    return learning.points(resource_id)


@router.get("/files/{file_id}")
def file(file_id: str):
    with get_connection() as db:
        row = db.execute(
            "SELECT m.filename,r.title FROM learning_materials m JOIN resources r ON r.id=m.resource_id WHERE r.source=? AND r.source_id=?",
            ("upload", file_id),
        ).fetchone()
    if row is None:
        raise HTTPException(404, "文件不存在")
    return FileResponse(
        get_database_path().parent / "uploads" / row["filename"], filename=row["title"]
    )


@router.post("/quizzes")
def create(body: QuizRequest):
    return call(learning.create_quiz, body.resource_id, body.count)


@router.get("/quizzes/{quiz_id}")
def get(quiz_id: str):
    return call(learning.get_quiz, quiz_id)


@router.post("/quizzes/{quiz_id}/submit")
def submit(quiz_id: str, body: Submission):
    return call(learning.submit, quiz_id, body.answers)

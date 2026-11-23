from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.health import router as health_router
from app.api.onboarding import router as onboarding_router
from app.api.planning import router as planning_router
from app.api.learning import router as learning_router
from app.api.learning_profile import router as learning_profile_router
from app.api.study_plan import router as study_plan_router
from app.config import FRONTEND_DIR
from app.db import init_database


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_database()
    yield


app = FastAPI(title="Learning Planning Assistant", lifespan=lifespan)
app.include_router(health_router, prefix="/api")
app.include_router(planning_router, prefix="/api")
app.include_router(onboarding_router, prefix="/api")
app.include_router(learning_router, prefix="/api")
app.include_router(learning_profile_router, prefix="/api")
app.include_router(study_plan_router, prefix="/api")
app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(FRONTEND_DIR / "index.html")


@app.get('/learning', include_in_schema=False)
def learning_page():
    return FileResponse(FRONTEND_DIR / 'learning.html')


@app.get('/onboarding', include_in_schema=False)
def onboarding_page():
    return FileResponse(FRONTEND_DIR / 'onboarding.html')

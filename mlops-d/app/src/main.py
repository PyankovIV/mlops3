from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Depends
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .routes.proposals import router as proposals_router
from .routes.conversations import router as conversations_router
from .routes.messages import router as messages_router
from .config import settings
from .database import check_database, engine
from .auth import get_current_user
from .observability.tracing import setup_tracing

from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor


STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    await engine.dispose()


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    description="AI Building Support Assistant",
    lifespan=lifespan
)

setup_tracing()

FastAPIInstrumentor.instrument_app(app)
SQLAlchemyInstrumentor().instrument(engine=engine.sync_engine)
HTTPXClientInstrumentor().instrument()

# Подключение статических файлов
app.mount(
    "/static",
    StaticFiles(directory=STATIC_DIR),
    name="static"
)

# Подключение API-маршрутов (без дублирования)
app.include_router(conversations_router)
app.include_router(messages_router)
app.include_router(proposals_router)


async def check_http_service(url: str):
    async with httpx.AsyncClient(timeout=3.0) as client:
        response = await client.get(url)
        response.raise_for_status()

    return True


@app.get("/")
async def root():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health/live")
async def liveness():
    return {"status": "alive"}


@app.get("/health/ready")
async def readiness():
    checks = {}

    try:
        await check_database()
        checks["postgres"] = "ok"
    except Exception:
        checks["postgres"] = "unavailable"

    try:
        await check_http_service(f"{settings.qdrant_url}/readyz")
        checks["qdrant"] = "ok"
    except Exception:
        checks["qdrant"] = "unavailable"

    try:
        await check_http_service(f"{settings.domain_api_url}/ready")
        checks["building_api"] = "ok"
    except Exception:
        checks["building_api"] = "unavailable"

    required_ok = all(value == "ok" for value in checks.values())

    result = {
        "status": "ready" if required_ok else "not_ready",
        "dependencies": checks
    }

    if not required_ok:
        raise HTTPException(status_code=503, detail=result)

    return result


@app.get("/health")
async def health():
    return {
        "application": settings.app_name,
        "status": "running",
        "llm": {
            "provider": "deepseek",
            "configured": bool(settings.deepseek_api_key)
        }
    }


@app.get("/me")
async def me(user: dict = Depends(get_current_user)):
    return {
        "user_id": user["user_id"],
        "tenant_id": user["tenant_id"],
        "role": user["role"],
    }

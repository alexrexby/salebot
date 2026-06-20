from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from starlette.middleware.sessions import SessionMiddleware

from app.admin.routes import router as admin_router
from app.bot.runtime import runtime
from app.config import settings
from app.db.base import Base
from app.db.models import DEFAULT_TENANT_ID, Tenant  # noqa: F401 — регистрация моделей
from app.db.session import async_session_maker, engine
from app.webhooks.prodamus import router as prodamus_router
from app.webhooks.telegram import router as telegram_router

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def _ensure_schema_and_tenant() -> None:
    # MVP: создаём таблицы при старте (для прод-эволюции схемы — Alembic).
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with async_session_maker() as session:
        tenant = await session.scalar(select(Tenant).where(Tenant.id == DEFAULT_TENANT_ID))
        if tenant is None:
            session.add(Tenant(id=DEFAULT_TENANT_ID, name="default"))
            await session.commit()


@asynccontextmanager
async def lifespan(app: FastAPI):
    await _ensure_schema_and_tenant()
    if await runtime.init():
        if settings.webhook_base_url:
            try:
                await runtime.set_webhook()
            except Exception:  # noqa: BLE001
                logger.exception("Не удалось установить webhook Telegram")
    yield
    await runtime.shutdown()
    await engine.dispose()


app = FastAPI(title="SaleBot", lifespan=lifespan)
app.add_middleware(SessionMiddleware, secret_key=settings.session_secret)

app.include_router(telegram_router)
app.include_router(prodamus_router)
app.include_router(admin_router)


@app.get("/")
async def root():
    return RedirectResponse(url="/admin")


@app.get("/healthz")
async def healthz():
    return {"status": "ok", "bot_ready": runtime.is_ready}

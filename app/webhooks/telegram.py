from __future__ import annotations

import logging

from fastapi import APIRouter, Request, Response

from app.bot.runtime import runtime

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post("/webhook/telegram")
async def telegram_webhook(request: Request) -> Response:
    data = await request.json()
    try:
        await runtime.feed(data)
    except Exception:  # noqa: BLE001 — не отдаём 500, иначе Telegram ретраит
        logger.exception("Ошибка обработки апдейта Telegram")
    return Response(status_code=200)

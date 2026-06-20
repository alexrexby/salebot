from __future__ import annotations

import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.credentials import get_credential

logger = logging.getLogger(__name__)


async def notify_manager(session: AsyncSession, text: str) -> bool:
    """Шлёт сообщение менеджеру/в группу через бот. Возвращает успех."""
    from app.bot.runtime import runtime  # локальный импорт против циклов

    chat_id = await get_credential(session, "MANAGER_CHAT_ID")
    if not chat_id or not runtime.bot:
        logger.warning("notify_manager: нет MANAGER_CHAT_ID или бот не готов.")
        return False
    try:
        await runtime.bot.send_message(chat_id=int(chat_id), text=text)
        return True
    except Exception:  # noqa: BLE001 — уведомление не должно ронять диалог
        logger.exception("Не удалось отправить уведомление менеджеру.")
        return False

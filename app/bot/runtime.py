from __future__ import annotations

import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import Update

from app.bot.handlers import router
from app.config import settings
from app.db.session import async_session_maker
from app.services.credentials import get_credential

logger = logging.getLogger(__name__)


class BotRuntime:
    """Держит текущий инстанс Bot + Dispatcher. Бот может быть не настроен,
    пока в админке не задан BOT_TOKEN."""

    def __init__(self) -> None:
        self.bot: Bot | None = None
        self.dp: Dispatcher | None = None

    @property
    def is_ready(self) -> bool:
        return self.bot is not None

    async def init(self) -> bool:
        """Создаёт Bot из токена в БД/env. Возвращает True, если бот готов."""
        async with async_session_maker() as session:
            token = await get_credential(session, "BOT_TOKEN")
        if not token:
            logger.warning("BOT_TOKEN не задан — бот не инициализирован.")
            return False

        if self.bot is not None:
            await self.bot.session.close()

        self.bot = Bot(
            token=token,
            default=DefaultBotProperties(parse_mode=ParseMode.HTML),
        )
        self.dp = Dispatcher()
        self.dp.include_router(router)
        logger.info("Бот инициализирован.")
        return True

    async def set_webhook(self) -> None:
        if not self.bot:
            return
        await self.bot.set_webhook(
            url=settings.telegram_webhook_url,
            allowed_updates=[
                "message",
                "callback_query",
                "business_connection",
                "business_message",
                "edited_business_message",
                "deleted_business_messages",
            ],
            drop_pending_updates=True,
        )
        logger.info("Webhook установлен: %s", settings.telegram_webhook_url)

    async def feed(self, data: dict) -> None:
        if not self.bot or not self.dp:
            logger.warning("Получен апдейт, но бот не инициализирован.")
            return
        update = Update.model_validate(data, context={"bot": self.bot})
        await self.dp.feed_update(self.bot, update)

    async def shutdown(self) -> None:
        if self.bot:
            await self.bot.session.close()


runtime = BotRuntime()

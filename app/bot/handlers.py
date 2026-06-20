from __future__ import annotations

import logging

from aiogram import Router
from aiogram.filters import CommandStart
from aiogram.types import (
    BusinessConnection,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from app.ai.engine import generate_reply
from app.db.session import async_session_maker
from app.services.business import get_connection, upsert_connection
from app.services.conversations import (
    add_message,
    get_or_create_conversation,
    get_or_create_lead,
)

logger = logging.getLogger(__name__)

router = Router()

GREETING = (
    "Здравствуйте! 👋 Я помогу подобрать решение и отвечу на вопросы. "
    "Расскажите, что вас интересует?"
)


def _keyboard(buttons: list[tuple[str, str]]) -> InlineKeyboardMarkup | None:
    if not buttons:
        return None
    rows = [[InlineKeyboardButton(text=text, url=url)] for text, url in buttons]
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _process(message: Message, business_connection_id: str | None) -> None:
    """Единый конвейер ответа продажника для обычного и business-режима."""
    if not message.text:
        await message.answer(
            "Пока я понимаю только текст. Напишите сообщением, пожалуйста.",
            business_connection_id=business_connection_id,
        )
        return

    async with async_session_maker() as session:
        conversation = await get_or_create_conversation(
            session,
            message.from_user.id,
            business_connection_id=business_connection_id,
        )
        lead = await get_or_create_lead(session, message.from_user.id)

        # Диалог передан человеку — бот молчит, чтобы не мешать менеджеру/владельцу.
        if conversation.status == "escalated":
            await session.commit()
            return

        await add_message(session, conversation.id, "user", message.text)

        try:
            reply = await generate_reply(session, conversation, lead, message.text)
        except Exception:  # noqa: BLE001
            logger.exception("Ошибка генерации ответа")
            await session.rollback()
            await message.answer(
                "Извините, произошёл сбой. Я уже зову менеджера — он скоро ответит.",
                business_connection_id=business_connection_id,
            )
            return

        await add_message(session, conversation.id, "assistant", reply.text)
        await session.commit()

    await message.answer(
        reply.text,
        reply_markup=_keyboard(reply.buttons),
        business_connection_id=business_connection_id,
    )


# ---------------- Обычный режим (клиент пишет напрямую боту) ----------------
@router.message(CommandStart())
async def on_start(message: Message) -> None:
    async with async_session_maker() as session:
        await get_or_create_conversation(session, message.from_user.id)
        await get_or_create_lead(session, message.from_user.id)
        await session.commit()
    await message.answer(GREETING)


@router.message()
async def on_message(message: Message) -> None:
    await _process(message, business_connection_id=None)


# ---------------- Telegram Business ----------------
@router.business_connection()
async def on_business_connection(event: BusinessConnection) -> None:
    """Бот подключён/отключён/изменён в настройках бизнес-аккаунта владельца."""
    # can_reply: в новых версиях Bot API заменён на rights — берём best-effort.
    can_reply = getattr(event, "can_reply", None)
    if can_reply is None:
        rights = getattr(event, "rights", None)
        can_reply = bool(getattr(rights, "can_reply", True)) if rights else True

    async with async_session_maker() as session:
        await upsert_connection(
            session,
            connection_id=event.id,
            owner_user_id=event.user.id,
            is_enabled=bool(event.is_enabled),
            can_reply=bool(can_reply),
        )
        await session.commit()
    logger.info(
        "Business-подключение %s (owner=%s, enabled=%s)",
        event.id,
        event.user.id,
        event.is_enabled,
    )


@router.business_message()
async def on_business_message(message: Message) -> None:
    bcid = message.business_connection_id

    async with async_session_maker() as session:
        conn = await get_connection(session, bcid) if bcid else None
        owner_id = conn.owner_user_id if conn else None

        # Владелец сам написал в чат — человек перехватил диалог, бот замолкает.
        if owner_id and message.from_user and message.from_user.id == owner_id:
            conversation = await get_or_create_conversation(
                session, message.chat.id, business_connection_id=bcid
            )
            conversation.status = "escalated"
            await session.commit()
            return

        # Подключение не разрешает боту отвечать — ничего не делаем.
        if conn is not None and (not conn.is_enabled or not conn.can_reply):
            return

    await _process(message, business_connection_id=bcid)

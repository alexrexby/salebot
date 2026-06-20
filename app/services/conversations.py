from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import DEFAULT_TENANT_ID, Conversation, Lead, Message

# Сколько последних сообщений отдавать модели как контекст диалога.
HISTORY_LIMIT = 30


async def get_or_create_conversation(
    session: AsyncSession,
    tg_user_id: int,
    tenant_id: int = DEFAULT_TENANT_ID,
    business_connection_id: str | None = None,
) -> Conversation:
    conv = await session.scalar(
        select(Conversation).where(
            Conversation.tenant_id == tenant_id,
            Conversation.tg_user_id == tg_user_id,
        )
    )
    if conv is None:
        conv = Conversation(
            tenant_id=tenant_id,
            tg_user_id=tg_user_id,
            status="active",
            business_connection_id=business_connection_id,
        )
        session.add(conv)
        await session.flush()
    elif business_connection_id and conv.business_connection_id != business_connection_id:
        conv.business_connection_id = business_connection_id
        await session.flush()
    return conv


async def get_or_create_lead(
    session: AsyncSession, tg_user_id: int, tenant_id: int = DEFAULT_TENANT_ID
) -> Lead:
    lead = await session.scalar(
        select(Lead).where(
            Lead.tenant_id == tenant_id, Lead.tg_user_id == tg_user_id
        )
    )
    if lead is None:
        lead = Lead(tenant_id=tenant_id, tg_user_id=tg_user_id, status="new")
        session.add(lead)
        await session.flush()
    return lead


async def add_message(
    session: AsyncSession, conversation_id: int, role: str, content: str
) -> Message:
    msg = Message(
        conversation_id=conversation_id,
        role=role,
        content=content,
        created_at=datetime.now(timezone.utc),
    )
    session.add(msg)
    await session.flush()
    return msg


async def load_history(
    session: AsyncSession, conversation_id: int, limit: int = HISTORY_LIMIT
) -> list[dict]:
    """Последние сообщения в формате для Anthropic Messages API."""
    rows = (
        await session.scalars(
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.id.desc())
            .limit(limit)
        )
    ).all()
    rows = list(reversed(rows))
    return [{"role": m.role, "content": m.content} for m in rows]

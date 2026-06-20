from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import DEFAULT_TENANT_ID, BusinessConnection, Conversation


async def upsert_connection(
    session: AsyncSession,
    *,
    connection_id: str,
    owner_user_id: int,
    is_enabled: bool,
    can_reply: bool,
    tenant_id: int = DEFAULT_TENANT_ID,
) -> BusinessConnection:
    conn = await session.get(BusinessConnection, connection_id)
    if conn is None:
        conn = BusinessConnection(
            id=connection_id,
            tenant_id=tenant_id,
            owner_user_id=owner_user_id,
            is_enabled=is_enabled,
            can_reply=can_reply,
        )
        session.add(conn)
    else:
        conn.owner_user_id = owner_user_id
        conn.is_enabled = is_enabled
        conn.can_reply = can_reply
    await session.flush()
    return conn


async def get_connection(
    session: AsyncSession, connection_id: str
) -> BusinessConnection | None:
    return await session.get(BusinessConnection, connection_id)


async def get_business_connection_id_for_user(
    session: AsyncSession, tg_user_id: int, tenant_id: int = DEFAULT_TENANT_ID
) -> str | None:
    """По tg_user_id клиента возвращает business_connection_id его диалога (если есть)."""
    return await session.scalar(
        select(Conversation.business_connection_id).where(
            Conversation.tenant_id == tenant_id,
            Conversation.tg_user_id == tg_user_id,
        )
    )

from __future__ import annotations

import os

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.crypto import decrypt, encrypt
from app.db.models import DEFAULT_TENANT_ID, Credential

# Ключи кредов, которые ожидает приложение.
KNOWN_KEYS: list[str] = [
    "BOT_TOKEN",
    "POLZA_API_KEY",  # ключ polza.ai (провайдер ответов по умолчанию)
    "ANTHROPIC_API_KEY",
    "PRODAMUS_SHOP",  # поддомен платёжной страницы, напр. "myshop"
    "PRODAMUS_SECRET",
    "GCAL_SERVICE_ACCOUNT_JSON",  # JSON service account целиком
    "GCAL_CALENDAR_ID",  # id календаря, напр. "primary" или адрес
    "SHEETS_SERVICE_ACCOUNT_JSON",
    "SHEETS_SPREADSHEET_ID",
    "MANAGER_CHAT_ID",  # chat_id менеджера/группы для уведомлений
]

# Какие ключи имеют env-фолбэк (для бутстрапа без админки).
_ENV_FALLBACK = {
    "BOT_TOKEN": "BOT_TOKEN",
    "ANTHROPIC_API_KEY": "ANTHROPIC_API_KEY",
    "POLZA_API_KEY": "POLZA_API_KEY",
}


async def get_credential(
    session: AsyncSession, key: str, tenant_id: int = DEFAULT_TENANT_ID
) -> str | None:
    """Возвращает кред из БД (расшифрованный), иначе из env-фолбэка, иначе None."""
    row = await session.scalar(
        select(Credential).where(
            Credential.tenant_id == tenant_id, Credential.key == key
        )
    )
    if row is not None:
        value = decrypt(row.value)
        if value:
            return value

    env_name = _ENV_FALLBACK.get(key)
    if env_name:
        env_val = os.getenv(env_name)
        if env_val:
            return env_val
    return None


async def set_credential(
    session: AsyncSession, key: str, value: str, tenant_id: int = DEFAULT_TENANT_ID
) -> None:
    """Создаёт/обновляет кред (шифруя значение). Пустое значение удаляет запись."""
    row = await session.scalar(
        select(Credential).where(
            Credential.tenant_id == tenant_id, Credential.key == key
        )
    )
    if not value:
        if row is not None:
            await session.delete(row)
        return

    ciphertext = encrypt(value)
    if row is None:
        session.add(Credential(tenant_id=tenant_id, key=key, value=ciphertext))
    else:
        row.value = ciphertext


async def get_all_credentials_masked(
    session: AsyncSession, tenant_id: int = DEFAULT_TENANT_ID
) -> dict[str, bool]:
    """Для админки: какие ключи заданы (True) — без раскрытия значений."""
    rows = await session.scalars(
        select(Credential).where(Credential.tenant_id == tenant_id)
    )
    present = {c.key for c in rows}
    return {key: (key in present) for key in KNOWN_KEYS}

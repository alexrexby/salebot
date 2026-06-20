from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

import gspread
from google.oauth2.service_account import Credentials
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.credentials import get_credential

logger = logging.getLogger(__name__)

_SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
HEADER = ["Дата", "tg_user_id", "Имя", "Телефон", "Email", "Статус", "Продукт", "Комментарий"]


def _append_sync(sa_json: str, spreadsheet_id: str, row: list[str]) -> None:
    creds = Credentials.from_service_account_info(json.loads(sa_json), scopes=_SCOPES)
    client = gspread.authorize(creds)
    ws = client.open_by_key(spreadsheet_id).sheet1
    # проставляем заголовок один раз
    if not ws.get_all_values():
        ws.append_row(HEADER, value_input_option="USER_ENTERED")
    ws.append_row(row, value_input_option="USER_ENTERED")


async def append_lead_row(
    session: AsyncSession,
    *,
    tg_user_id: int,
    name: str | None,
    phone: str | None,
    email: str | None,
    status: str,
    product: str | None,
    comment: str = "",
) -> bool:
    """Добавляет строку лида в Google Sheets. Не роняет диалог при ошибке."""
    import asyncio

    sa_json = await get_credential(session, "SHEETS_SERVICE_ACCOUNT_JSON")
    spreadsheet_id = await get_credential(session, "SHEETS_SPREADSHEET_ID")
    if not sa_json or not spreadsheet_id:
        logger.warning("append_lead_row: креды Google Sheets не заданы.")
        return False

    row = [
        datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"),
        str(tg_user_id),
        name or "",
        phone or "",
        email or "",
        status,
        product or "",
        comment,
    ]
    try:
        await asyncio.to_thread(_append_sync, sa_json, spreadsheet_id, row)
        return True
    except Exception:  # noqa: BLE001
        logger.exception("Не удалось записать лид в Google Sheets.")
        return False

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.services.credentials import get_credential

logger = logging.getLogger(__name__)

_SCOPES = ["https://www.googleapis.com/auth/calendar"]

# Рабочие часы для слотов созвона.
WORK_START_HOUR = 10
WORK_END_HOUR = 18
SLOT_MINUTES = 60
SLOT_FMT = "%Y-%m-%d %H:%M"


def _service(sa_json: str):
    creds = Credentials.from_service_account_info(json.loads(sa_json), scopes=_SCOPES)
    return build("calendar", "v3", credentials=creds, cache_discovery=False)


def _candidate_slots(tz: ZoneInfo, days: int) -> list[datetime]:
    now = datetime.now(tz)
    slots: list[datetime] = []
    for day_offset in range(days):
        day = (now + timedelta(days=day_offset)).date()
        if day.weekday() >= 5:  # выходные
            continue
        for hour in range(WORK_START_HOUR, WORK_END_HOUR):
            start = datetime.combine(day, time(hour, 0), tzinfo=tz)
            if start <= now + timedelta(hours=1):
                continue
            slots.append(start)
    return slots


def _free_slots_sync(
    sa_json: str, calendar_id: str, tz: ZoneInfo, days: int, limit: int
) -> list[str]:
    svc = _service(sa_json)
    candidates = _candidate_slots(tz, days)
    if not candidates:
        return []

    time_min = candidates[0].isoformat()
    time_max = (candidates[-1] + timedelta(minutes=SLOT_MINUTES)).isoformat()
    body = {
        "timeMin": time_min,
        "timeMax": time_max,
        "items": [{"id": calendar_id}],
    }
    fb = svc.freebusy().query(body=body).execute()
    busy = fb["calendars"][calendar_id].get("busy", [])
    busy_ranges = [
        (datetime.fromisoformat(b["start"]), datetime.fromisoformat(b["end"]))
        for b in busy
    ]

    free: list[str] = []
    for start in candidates:
        end = start + timedelta(minutes=SLOT_MINUTES)
        if any(start < b_end and end > b_start for b_start, b_end in busy_ranges):
            continue
        free.append(start.strftime(SLOT_FMT))
        if len(free) >= limit:
            break
    return free


def _create_event_sync(
    sa_json: str,
    calendar_id: str,
    tz: ZoneInfo,
    slot_start: datetime,
    summary: str,
    description: str,
) -> dict:
    svc = _service(sa_json)
    end = slot_start + timedelta(minutes=SLOT_MINUTES)
    event = {
        "summary": summary,
        "description": description,
        "start": {"dateTime": slot_start.isoformat(), "timeZone": str(tz)},
        "end": {"dateTime": end.isoformat(), "timeZone": str(tz)},
        "conferenceData": {
            "createRequest": {
                "requestId": f"salebot-{int(slot_start.timestamp())}",
                "conferenceSolutionKey": {"type": "hangoutsMeet"},
            }
        },
    }
    created = (
        svc.events()
        .insert(calendarId=calendar_id, body=event, conferenceDataVersion=1)
        .execute()
    )
    return {
        "event_id": created.get("id"),
        "meet_link": created.get("hangoutLink"),
        "html_link": created.get("htmlLink"),
    }


async def list_free_slots(
    session: AsyncSession, days: int = 7, limit: int = 8
) -> list[str]:
    sa_json = await get_credential(session, "GCAL_SERVICE_ACCOUNT_JSON")
    calendar_id = await get_credential(session, "GCAL_CALENDAR_ID") or "primary"
    if not sa_json:
        logger.warning("list_free_slots: креды Google Calendar не заданы.")
        return []
    tz = ZoneInfo(settings.timezone)
    try:
        return await asyncio.to_thread(
            _free_slots_sync, sa_json, calendar_id, tz, days, limit
        )
    except Exception:  # noqa: BLE001
        logger.exception("Не удалось получить слоты из Google Calendar.")
        return []


async def create_event(
    session: AsyncSession,
    slot_start: datetime,
    summary: str,
    description: str = "",
) -> dict | None:
    sa_json = await get_credential(session, "GCAL_SERVICE_ACCOUNT_JSON")
    calendar_id = await get_credential(session, "GCAL_CALENDAR_ID") or "primary"
    if not sa_json:
        return None
    tz = ZoneInfo(settings.timezone)
    if slot_start.tzinfo is None:
        slot_start = slot_start.replace(tzinfo=tz)
    try:
        return await asyncio.to_thread(
            _create_event_sync,
            sa_json,
            calendar_id,
            tz,
            slot_start,
            summary,
            description,
        )
    except Exception:  # noqa: BLE001
        logger.exception("Не удалось создать событие в Google Calendar.")
        return None


def parse_slot(slot_str: str) -> datetime:
    """Парсит слот '%Y-%m-%d %H:%M' в datetime с таймзоной из настроек."""
    tz = ZoneInfo(settings.timezone)
    return datetime.strptime(slot_str.strip(), SLOT_FMT).replace(tzinfo=tz)

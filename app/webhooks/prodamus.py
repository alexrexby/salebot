from __future__ import annotations

import logging
from urllib.parse import parse_qs

from fastapi import APIRouter, Request, Response

from app.db.session import async_session_maker
from app.integrations.prodamus import verify_webhook
from app.services.credentials import get_credential
from app.services.payments import mark_order_paid

logger = logging.getLogger(__name__)

router = APIRouter()


def _parse_form(raw: bytes) -> dict:
    """Разбирает x-www-form-urlencoded, восстанавливая products[i][k] во вложенность."""
    flat = {k: v[-1] for k, v in parse_qs(raw.decode("utf-8")).items()}
    data: dict = {}
    products: dict[int, dict] = {}
    for key, value in flat.items():
        if key.startswith("products[") and "][" in key:
            # products[0][name]
            idx = int(key[len("products["):key.index("]")])
            sub = key[key.index("][") + 2 : -1]
            products.setdefault(idx, {})[sub] = value
        else:
            data[key] = value
    if products:
        data["products"] = [products[i] for i in sorted(products)]
    return data


@router.post("/webhook/prodamus")
async def prodamus_webhook(request: Request) -> Response:
    raw = await request.body()
    body = _parse_form(raw)
    sign_header = request.headers.get("Sign") or request.headers.get("sign")

    async with async_session_maker() as session:
        secret = await get_credential(session, "PRODAMUS_SECRET")
        if not secret:
            logger.error("Webhook Prodamus: PRODAMUS_SECRET не задан")
            return Response(status_code=200)

        if not verify_webhook(secret, body, sign_header):
            logger.warning("Webhook Prodamus: неверная подпись")
            return Response(status_code=200)

        order_id = body.get("order_id")
        status = (body.get("payment_status") or "").lower()
        if order_id and status == "success":
            await mark_order_paid(session, order_id)
            await session.commit()
        else:
            logger.info(
                "Webhook Prodamus: статус '%s' для заказа %s — пропуск", status, order_id
            )

    # Prodamus ретраит при не-200, поэтому всегда отвечаем 200.
    return Response(status_code=200)

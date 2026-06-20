from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Lead, Order, Product
from app.integrations.sheets import append_lead_row

logger = logging.getLogger(__name__)


async def mark_order_paid(session: AsyncSession, prodamus_order_id: str) -> bool:
    """Помечает заказ оплаченным, выдаёт доступ клиенту, логирует лид.
    Идемпотентна: повторный webhook по уже оплаченному заказу ничего не делает."""
    from app.bot.runtime import runtime  # против циклов

    order = await session.scalar(
        select(Order).where(Order.prodamus_order_id == prodamus_order_id)
    )
    if order is None:
        logger.warning("Webhook оплаты: заказ %s не найден", prodamus_order_id)
        return False
    if order.status == "paid":
        return True  # уже обработан

    order.status = "paid"
    product = await session.get(Product, order.product_id)
    lead = await session.get(Lead, order.lead_id) if order.lead_id else None
    if lead is not None:
        lead.status = "paid"
    await session.flush()

    # выдать доступ клиенту
    if lead is not None and runtime.bot is not None:
        from app.services.business import get_business_connection_id_for_user

        delivery = (product.delivery_text if product else "") or (
            "Оплата получена! Спасибо за покупку 🙌 Менеджер пришлёт детали."
        )
        bcid = await get_business_connection_id_for_user(session, lead.tg_user_id)
        try:
            await runtime.bot.send_message(
                chat_id=lead.tg_user_id,
                text=f"✅ Оплата получена!\n\n{delivery}",
                business_connection_id=bcid,
            )
        except Exception:  # noqa: BLE001
            logger.exception("Не удалось отправить подтверждение оплаты клиенту")

    await append_lead_row(
        session,
        tg_user_id=lead.tg_user_id if lead else 0,
        name=lead.name if lead else None,
        phone=lead.phone if lead else None,
        email=lead.email if lead else None,
        status="paid",
        product=product.name if product else None,
        comment=f"Оплачен заказ {prodamus_order_id} на {order.amount} ₽",
    )
    return True

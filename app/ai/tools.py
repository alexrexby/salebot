from __future__ import annotations

import logging
from dataclasses import dataclass, field

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db.models import Booking, Conversation, Lead, Order, Product
from app.integrations import gcal, prodamus
from app.integrations.notify import notify_manager
from app.integrations.sheets import append_lead_row
from app.services.credentials import get_credential

logger = logging.getLogger(__name__)


@dataclass
class ToolContext:
    session: AsyncSession
    conversation: Conversation
    lead: Lead
    tg_user_id: int
    # url-кнопки, которые хендлер прикрепит к ответу: (текст, url)
    buttons: list[tuple[str, str]] = field(default_factory=list)
    escalated: bool = False


# --- Описания инструментов для Anthropic Messages API ---
TOOLS_SPEC = [
    {
        "name": "save_lead_contact",
        "description": (
            "Сохранить контактные данные клиента. Вызывай, как только узнал имя и/или "
            "телефон, и обязательно перед оплатой или записью на созвон."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Имя клиента"},
                "phone": {"type": "string", "description": "Телефон клиента"},
                "email": {"type": "string", "description": "Email (если есть)"},
            },
        },
    },
    {
        "name": "create_payment_link",
        "description": (
            "Создать ссылку на оплату продукта НИЗКОГО чека и отправить её клиенту. "
            "Используй только для продуктов с пометкой «низкий чек». Перед вызовом "
            "должен быть сохранён контакт клиента."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "product_id": {
                    "type": "integer",
                    "description": "id продукта из каталога",
                }
            },
            "required": ["product_id"],
        },
    },
    {
        "name": "list_call_slots",
        "description": (
            "Получить список свободных слотов для записи на созвон. Используй для "
            "продуктов высокого чека или когда нужен разговор со специалистом."
        ),
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "book_call",
        "description": (
            "Записать клиента на созвон на выбранный слот. slot_start строго в формате "
            "'ГГГГ-ММ-ДД ЧЧ:ММ' из списка свободных слотов. Перед вызовом сохрани контакт."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "slot_start": {
                    "type": "string",
                    "description": "Слот в формате 'ГГГГ-ММ-ДД ЧЧ:ММ'",
                }
            },
            "required": ["slot_start"],
        },
    },
    {
        "name": "escalate_to_human",
        "description": (
            "Передать диалог живому менеджеру. Вызывай, когда не можешь ответить точно "
            "по базе знаний, вопрос сложный/нестандартный, или нужно закрыть высокий чек "
            "и клиент не готов на созвон. После вызова бот замолкает — отвечать будет человек."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "reason": {"type": "string", "description": "Краткая причина передачи"},
                "summary": {
                    "type": "string",
                    "description": "Краткое резюме диалога и запроса клиента",
                },
            },
            "required": ["reason", "summary"],
        },
    },
]


# Те же инструменты в формате OpenAI (для polza.ai и любых OpenAI-совместимых API).
OPENAI_TOOLS_SPEC = [
    {
        "type": "function",
        "function": {
            "name": t["name"],
            "description": t["description"],
            "parameters": t["input_schema"],
        },
    }
    for t in TOOLS_SPEC
]


async def _get_product(session: AsyncSession, product_id: int) -> Product | None:
    return await session.get(Product, product_id)


async def execute_tool(name: str, args: dict, ctx: ToolContext) -> str:
    """Исполняет инструмент, меняет состояние и возвращает текст-результат для модели."""
    try:
        if name == "save_lead_contact":
            return await _save_lead_contact(args, ctx)
        if name == "create_payment_link":
            return await _create_payment_link(args, ctx)
        if name == "list_call_slots":
            return await _list_call_slots(ctx)
        if name == "book_call":
            return await _book_call(args, ctx)
        if name == "escalate_to_human":
            return await _escalate(args, ctx)
        return f"Неизвестный инструмент: {name}"
    except Exception:  # noqa: BLE001 — модель должна получить осмысленную ошибку
        logger.exception("Ошибка инструмента %s", name)
        return "Произошла техническая ошибка при выполнении действия. Передай диалог человеку."


async def _save_lead_contact(args: dict, ctx: ToolContext) -> str:
    lead = ctx.lead
    if args.get("name"):
        lead.name = args["name"][:255]
    if args.get("phone"):
        lead.phone = args["phone"][:50]
    if args.get("email"):
        lead.email = args["email"][:255]
    await ctx.session.flush()
    return "Контакт сохранён."


async def _create_payment_link(args: dict, ctx: ToolContext) -> str:
    product = await _get_product(ctx.session, int(args["product_id"]))
    if product is None or not product.active:
        return "Продукт не найден. Уточни выбор у клиента."
    if not product.is_low_ticket:
        return (
            "Это продукт высокого чека — оплату в переписке не оформляем. "
            "Предложи запись на созвон."
        )

    shop = await get_credential(ctx.session, "PRODAMUS_SHOP")
    secret = await get_credential(ctx.session, "PRODAMUS_SECRET")
    if not shop or not secret:
        return "Оплата временно недоступна (не настроен Prodamus). Передай человеку."

    order = Order(
        tenant_id=ctx.lead.tenant_id,
        lead_id=ctx.lead.id,
        product_id=product.id,
        prodamus_order_id="tmp",
        amount=product.price,
        status="pending",
    )
    ctx.session.add(order)
    await ctx.session.flush()
    order.prodamus_order_id = f"sb-{order.id}"
    await ctx.session.flush()

    link = prodamus.build_payment_link(
        shop=shop,
        secret=secret,
        order_id=order.prodamus_order_id,
        product_name=product.name,
        price=float(product.price),
        url_success=settings.webhook_base_url,
        url_notification=settings.prodamus_webhook_url,
        customer_phone=ctx.lead.phone,
        customer_email=ctx.lead.email,
    )
    ctx.buttons.append((f"💳 Оплатить — {product.price:.0f} ₽", link))
    ctx.lead.product_id = product.id
    await ctx.session.flush()
    return (
        f"Ссылка на оплату «{product.name}» создана и прикреплена кнопкой. "
        "Сообщи клиенту, что после оплаты он сразу получит доступ."
    )


async def _list_call_slots(ctx: ToolContext) -> str:
    slots = await gcal.list_free_slots(ctx.session)
    if not slots:
        return (
            "Свободных слотов нет или календарь не настроен. "
            "Предложи клиенту оставить контакт — менеджер свяжется и подберёт время."
        )
    return "Свободные слоты (предложи клиенту выбрать один):\n" + "\n".join(
        f"- {s}" for s in slots
    )


async def _book_call(args: dict, ctx: ToolContext) -> str:
    try:
        slot_start = gcal.parse_slot(args["slot_start"])
    except ValueError:
        return "Неверный формат слота. Используй 'ГГГГ-ММ-ДД ЧЧ:ММ' из списка слотов."

    name = ctx.lead.name or "клиент"
    result = await gcal.create_event(
        ctx.session,
        slot_start,
        summary=f"Созвон: {name}",
        description=(
            f"Лид из Telegram (tg_user_id={ctx.tg_user_id}). "
            f"Тел.: {ctx.lead.phone or '—'}."
        ),
    )
    booking = Booking(
        tenant_id=ctx.lead.tenant_id,
        lead_id=ctx.lead.id,
        slot_start=slot_start,
        gcal_event_id=result.get("event_id") if result else None,
        meet_link=result.get("meet_link") if result else None,
        status="scheduled",
    )
    ctx.session.add(booking)
    ctx.lead.status = "booked"
    await ctx.session.flush()

    meet = result.get("meet_link") if result else None
    if meet:
        ctx.buttons.append(("🔗 Ссылка на встречу", meet))

    await notify_manager(
        ctx.session,
        f"📅 Новая запись на созвон\n"
        f"Когда: {args['slot_start']}\n"
        f"Клиент: {name}, тел.: {ctx.lead.phone or '—'}\n"
        f"tg_user_id: {ctx.tg_user_id}",
    )
    await append_lead_row(
        ctx.session,
        tg_user_id=ctx.tg_user_id,
        name=ctx.lead.name,
        phone=ctx.lead.phone,
        email=ctx.lead.email,
        status="booked",
        product=None,
        comment=f"Созвон {args['slot_start']}",
    )
    return f"Клиент записан на {args['slot_start']}. Подтверди запись клиенту."


async def _escalate(args: dict, ctx: ToolContext) -> str:
    ctx.conversation.status = "escalated"
    ctx.lead.status = "handoff"
    ctx.escalated = True
    await ctx.session.flush()

    reason = args.get("reason", "")
    summary = args.get("summary", "")
    await notify_manager(
        ctx.session,
        f"🆘 Требуется человек\n"
        f"Причина: {reason}\n"
        f"Резюме: {summary}\n"
        f"Клиент: {ctx.lead.name or '—'}, тел.: {ctx.lead.phone or '—'}\n"
        f"tg_user_id: {ctx.tg_user_id}",
    )
    await append_lead_row(
        ctx.session,
        tg_user_id=ctx.tg_user_id,
        name=ctx.lead.name,
        phone=ctx.lead.phone,
        email=ctx.lead.email,
        status="handoff",
        product=None,
        comment=f"{reason}. {summary}",
    )
    return (
        "Диалог передан менеджеру. Сообщи клиенту, что специалист скоро подключится, "
        "и больше ничего не обещай."
    )

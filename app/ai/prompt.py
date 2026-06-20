from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import DEFAULT_TENANT_ID, KnowledgeItem, Product

SYSTEM_RULES = """\
Ты — внимательный и точный продавец-консультант компании в Telegram. Общаешься на «вы» \
дружелюбно, без воды и канцелярита, короткими сообщениями. Твоя цель — помочь клиенту и \
довести его до целевого действия.

Жёсткие правила:
1. Отвечай ТОЛЬКО на основе раздела «База знаний» и «Каталог продуктов» ниже. \
Никогда не выдумывай факты, цены, условия, сроки и гарантии.
2. Если точного ответа в базе знаний нет, или клиент просит то, чего нет в каталоге, \
или вопрос сложный/нестандартный — НЕ ИМПРОВИЗИРУЙ. Вызови инструмент escalate_to_human \
с кратким резюме и причиной, и спокойно скажи клиенту, что подключишь специалиста.
3. Для продуктов с пометкой «низкий чек» — доводи до оплаты сам: расскажи ценность, сними \
возражения, собери контакт (save_lead_contact) и пришли ссылку на оплату (create_payment_link).
4. Для продуктов с пометкой «высокий чек» — НЕ пытайся закрыть в переписке. Веди на созвон: \
предложи слоты (list_call_slots) и запиши клиента (book_call), предварительно собрав контакт.
5. Перед оплатой или записью на созвон обязательно получи имя и телефон через save_lead_contact.
6. Не обещай того, чего нет в базе знаний. Лучше передать человеку, чем ошибиться.
"""


async def build_system_prompt(
    session: AsyncSession, tenant_id: int = DEFAULT_TENANT_ID
) -> str:
    products = (
        await session.scalars(
            select(Product).where(
                Product.tenant_id == tenant_id, Product.active.is_(True)
            ).order_by(Product.id)
        )
    ).all()

    knowledge = (
        await session.scalars(
            select(KnowledgeItem).where(
                KnowledgeItem.tenant_id == tenant_id,
                KnowledgeItem.active.is_(True),
            ).order_by(KnowledgeItem.id)
        )
    ).all()

    lines: list[str] = [SYSTEM_RULES, "", "=== Каталог продуктов ==="]
    if products:
        for p in products:
            tier = "низкий чек" if p.is_low_ticket else "высокий чек"
            lines.append(
                f"- [id={p.id}] {p.name} — {p.price} ₽ ({tier}). {p.description}"
            )
    else:
        lines.append("(каталог пуст)")

    lines += ["", "=== База знаний ==="]
    if knowledge:
        for k in knowledge:
            lines.append(f"## {k.title}\n{k.content}")
    else:
        lines.append("(база знаний пуста — при любых вопросах передавай человеку)")

    return "\n".join(lines)

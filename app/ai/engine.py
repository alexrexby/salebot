from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field

from anthropic import AsyncAnthropic
from openai import AsyncOpenAI
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.prompt import build_system_prompt
from app.ai.tools import (
    OPENAI_TOOLS_SPEC,
    TOOLS_SPEC,
    ToolContext,
    execute_tool,
)
from app.config import settings
from app.db.models import Conversation, Lead
from app.services.conversations import load_history
from app.services.credentials import get_credential

logger = logging.getLogger(__name__)

MAX_TOOL_ITERATIONS = 6
MAX_TOKENS = 1024

UNAVAILABLE = "Извините, ассистент временно недоступен. Менеджер скоро ответит."
FALLBACK_TEXT = "Секунду, уточню детали и вернусь к вам."


@dataclass
class AssistantReply:
    text: str
    buttons: list[tuple[str, str]] = field(default_factory=list)
    escalated: bool = False


async def generate_reply(
    session: AsyncSession,
    conversation: Conversation,
    lead: Lead,
    user_text: str,
) -> AssistantReply:
    """Диспетчер провайдеров. По умолчанию polza.ai, фолбэк — Anthropic."""
    polza_key = await get_credential(session, "POLZA_API_KEY")
    anthropic_key = await get_credential(session, "ANTHROPIC_API_KEY")

    prefer = settings.llm_provider
    use_polza = (prefer == "polza" and polza_key) or (
        prefer != "polza" and not anthropic_key and polza_key
    )
    use_anthropic = (prefer == "anthropic" and anthropic_key) or (
        prefer != "anthropic" and not polza_key and anthropic_key
    )

    ctx = ToolContext(
        session=session,
        conversation=conversation,
        lead=lead,
        tg_user_id=conversation.tg_user_id,
    )
    system_text = await build_system_prompt(session)
    history = await load_history(session, conversation.id)

    if use_polza:
        return await _generate_openai(
            ctx,
            system_text,
            history,
            user_text,
            api_key=polza_key,
            base_url=settings.polza_base_url,
            model=settings.polza_model,
        )
    if use_anthropic:
        return await _generate_anthropic(
            ctx, system_text, history, user_text, api_key=anthropic_key
        )
    return AssistantReply(text=UNAVAILABLE)


async def _generate_openai(
    ctx: ToolContext,
    system_text: str,
    history: list[dict],
    user_text: str,
    *,
    api_key: str,
    base_url: str,
    model: str,
) -> AssistantReply:
    """Ответ через OpenAI-совместимый API (polza.ai)."""
    client = AsyncOpenAI(api_key=api_key, base_url=base_url)
    messages: list[dict] = [
        {"role": "system", "content": system_text},
        *history,
        {"role": "user", "content": user_text},
    ]

    final_text = ""
    for _ in range(MAX_TOOL_ITERATIONS):
        resp = await client.chat.completions.create(
            model=model,
            messages=messages,
            tools=OPENAI_TOOLS_SPEC,
            tool_choice="auto",
            max_tokens=MAX_TOKENS,
        )
        msg = resp.choices[0].message
        if msg.content:
            final_text = msg.content

        if not msg.tool_calls:
            break

        messages.append(
            {
                "role": "assistant",
                "content": msg.content or "",
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments,
                        },
                    }
                    for tc in msg.tool_calls
                ],
            }
        )
        for tc in msg.tool_calls:
            try:
                args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError:
                args = {}
            result = await execute_tool(tc.function.name, args, ctx)
            messages.append(
                {"role": "tool", "tool_call_id": tc.id, "content": result}
            )

    return AssistantReply(
        text=final_text or FALLBACK_TEXT, buttons=ctx.buttons, escalated=ctx.escalated
    )


async def _generate_anthropic(
    ctx: ToolContext,
    system_text: str,
    history: list[dict],
    user_text: str,
    *,
    api_key: str,
) -> AssistantReply:
    """Ответ через Anthropic Messages API."""
    client = AsyncAnthropic(api_key=api_key)
    system = [
        {"type": "text", "text": system_text, "cache_control": {"type": "ephemeral"}}
    ]
    messages: list[dict] = [*history, {"role": "user", "content": user_text}]

    final_text = ""
    for _ in range(MAX_TOOL_ITERATIONS):
        resp = await client.messages.create(
            model=settings.anthropic_model,
            max_tokens=MAX_TOKENS,
            system=system,
            tools=TOOLS_SPEC,
            messages=messages,
        )

        text_parts = [b.text for b in resp.content if b.type == "text"]
        if text_parts:
            final_text = "\n".join(t for t in text_parts if t.strip())

        tool_uses = [b for b in resp.content if b.type == "tool_use"]
        if resp.stop_reason != "tool_use" or not tool_uses:
            break

        messages.append({"role": "assistant", "content": resp.content})
        tool_results = []
        for tu in tool_uses:
            result_text = await execute_tool(tu.name, tu.input or {}, ctx)
            tool_results.append(
                {
                    "type": "tool_result",
                    "tool_use_id": tu.id,
                    "content": result_text,
                }
            )
        messages.append({"role": "user", "content": tool_results})

    return AssistantReply(
        text=final_text or FALLBACK_TEXT, buttons=ctx.buttons, escalated=ctx.escalated
    )

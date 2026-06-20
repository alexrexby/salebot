from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.admin import auth
from app.db.models import Conversation, KnowledgeItem, Lead, Message, Product
from app.db.session import get_session
from app.services.credentials import (
    KNOWN_KEYS,
    get_all_credentials_masked,
    set_credential,
)

router = APIRouter(prefix="/admin")
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))


def _guard(request: Request) -> RedirectResponse | None:
    if not auth.is_authed(request):
        return auth.redirect_login()
    return None


# ---------- Auth ----------
@router.get("/login", response_class=HTMLResponse)
async def login_form(request: Request):
    return templates.TemplateResponse(request, "login.html", {"error": None})


@router.post("/login")
async def login_submit(
    request: Request, username: str = Form(...), password: str = Form(...)
):
    if auth.login(request, username, password):
        return RedirectResponse(url="/admin/products", status_code=303)
    return templates.TemplateResponse(
        request, "login.html", {"error": "Неверный логин или пароль"}
    )


@router.get("/logout")
async def logout(request: Request):
    auth.logout(request)
    return auth.redirect_login()


@router.get("")
async def index(request: Request):
    if not auth.is_authed(request):
        return auth.redirect_login()
    return RedirectResponse(url="/admin/products", status_code=303)


# ---------- Products ----------
@router.get("/products", response_class=HTMLResponse)
async def products_list(request: Request, session: AsyncSession = Depends(get_session)):
    if r := _guard(request):
        return r
    items = (await session.scalars(select(Product).order_by(Product.id))).all()
    return templates.TemplateResponse(
        request, "products.html", {"items": items, "active": "products"}
    )


@router.post("/products")
async def products_create(
    request: Request,
    name: str = Form(...),
    description: str = Form(""),
    price: float = Form(0),
    is_low_ticket: str = Form("on"),
    delivery_text: str = Form(""),
    session: AsyncSession = Depends(get_session),
):
    if r := _guard(request):
        return r
    session.add(
        Product(
            name=name,
            description=description,
            price=price,
            is_low_ticket=(is_low_ticket == "on"),
            delivery_text=delivery_text,
            active=True,
        )
    )
    await session.commit()
    return RedirectResponse(url="/admin/products", status_code=303)


@router.post("/products/{product_id}/edit")
async def products_edit(
    product_id: int,
    request: Request,
    name: str = Form(...),
    description: str = Form(""),
    price: float = Form(0),
    is_low_ticket: str = Form("off"),
    delivery_text: str = Form(""),
    active: str = Form("off"),
    session: AsyncSession = Depends(get_session),
):
    if r := _guard(request):
        return r
    p = await session.get(Product, product_id)
    if p:
        p.name = name
        p.description = description
        p.price = price
        p.is_low_ticket = is_low_ticket == "on"
        p.delivery_text = delivery_text
        p.active = active == "on"
        await session.commit()
    return RedirectResponse(url="/admin/products", status_code=303)


@router.post("/products/{product_id}/delete")
async def products_delete(
    product_id: int, request: Request, session: AsyncSession = Depends(get_session)
):
    if r := _guard(request):
        return r
    p = await session.get(Product, product_id)
    if p:
        await session.delete(p)
        await session.commit()
    return RedirectResponse(url="/admin/products", status_code=303)


# ---------- Knowledge ----------
@router.get("/knowledge", response_class=HTMLResponse)
async def knowledge_list(request: Request, session: AsyncSession = Depends(get_session)):
    if r := _guard(request):
        return r
    items = (await session.scalars(select(KnowledgeItem).order_by(KnowledgeItem.id))).all()
    return templates.TemplateResponse(
        request, "knowledge.html", {"items": items, "active": "knowledge"}
    )


@router.post("/knowledge")
async def knowledge_create(
    request: Request,
    title: str = Form(...),
    content: str = Form(...),
    session: AsyncSession = Depends(get_session),
):
    if r := _guard(request):
        return r
    session.add(KnowledgeItem(title=title, content=content, active=True))
    await session.commit()
    return RedirectResponse(url="/admin/knowledge", status_code=303)


@router.post("/knowledge/{item_id}/delete")
async def knowledge_delete(
    item_id: int, request: Request, session: AsyncSession = Depends(get_session)
):
    if r := _guard(request):
        return r
    k = await session.get(KnowledgeItem, item_id)
    if k:
        await session.delete(k)
        await session.commit()
    return RedirectResponse(url="/admin/knowledge", status_code=303)


# ---------- Credentials ----------
@router.get("/credentials", response_class=HTMLResponse)
async def credentials_view(
    request: Request, session: AsyncSession = Depends(get_session)
):
    if r := _guard(request):
        return r
    present = await get_all_credentials_masked(session)
    return templates.TemplateResponse(
        request,
        "credentials.html",
        {"keys": KNOWN_KEYS, "present": present, "active": "credentials"},
    )


@router.post("/credentials")
async def credentials_save(
    request: Request, session: AsyncSession = Depends(get_session)
):
    if r := _guard(request):
        return r
    form = await request.form()
    for key in KNOWN_KEYS:
        value = (form.get(key) or "").strip()
        if value:  # пустые поля не затирают существующие креды
            await set_credential(session, key, value)
    await session.commit()
    return RedirectResponse(url="/admin/credentials", status_code=303)


# ---------- Conversations ----------
@router.get("/conversations", response_class=HTMLResponse)
async def conversations_list(
    request: Request, session: AsyncSession = Depends(get_session)
):
    if r := _guard(request):
        return r
    items = (
        await session.scalars(select(Conversation).order_by(Conversation.updated_at.desc()))
    ).all()
    return templates.TemplateResponse(
        request, "conversations.html", {"items": items, "active": "conversations"}
    )


@router.get("/conversations/{conv_id}", response_class=HTMLResponse)
async def conversation_detail(
    conv_id: int, request: Request, session: AsyncSession = Depends(get_session)
):
    if r := _guard(request):
        return r
    conv = await session.get(Conversation, conv_id)
    msgs = (
        await session.scalars(
            select(Message).where(Message.conversation_id == conv_id).order_by(Message.id)
        )
    ).all()
    return templates.TemplateResponse(
        request,
        "conversation_detail.html",
        {"conv": conv, "msgs": msgs, "active": "conversations"},
    )


@router.post("/conversations/{conv_id}/resume")
async def conversation_resume(
    conv_id: int, request: Request, session: AsyncSession = Depends(get_session)
):
    if r := _guard(request):
        return r
    conv = await session.get(Conversation, conv_id)
    if conv:
        conv.status = "active"
        await session.commit()
    return RedirectResponse(url=f"/admin/conversations/{conv_id}", status_code=303)


# ---------- Leads ----------
@router.get("/leads", response_class=HTMLResponse)
async def leads_list(request: Request, session: AsyncSession = Depends(get_session)):
    if r := _guard(request):
        return r
    items = (await session.scalars(select(Lead).order_by(Lead.created_at.desc()))).all()
    return templates.TemplateResponse(
        request, "leads.html", {"items": items, "active": "leads"}
    )

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

# Идентификатор тенанта по умолчанию (single-tenant сейчас; задел под SaaS).
DEFAULT_TENANT_ID = 1


class Tenant(Base, TimestampMixin):
    __tablename__ = "tenants"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255), default="default")


class Credential(Base, TimestampMixin):
    """Шифрованное хранилище токенов/ключей. value хранится зашифрованным Fernet."""

    __tablename__ = "credentials"
    __table_args__ = (UniqueConstraint("tenant_id", "key", name="uq_cred_tenant_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(default=DEFAULT_TENANT_ID, index=True)
    key: Mapped[str] = mapped_column(String(100))
    value: Mapped[str] = mapped_column(Text)  # ciphertext


class Product(Base, TimestampMixin):
    __tablename__ = "products"

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(default=DEFAULT_TENANT_ID, index=True)
    name: Mapped[str] = mapped_column(String(255))
    description: Mapped[str] = mapped_column(Text, default="")
    price: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    is_low_ticket: Mapped[bool] = mapped_column(Boolean, default=True)
    # текст/ссылка, выдаваемые клиенту после успешной оплаты
    delivery_text: Mapped[str] = mapped_column(Text, default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class KnowledgeItem(Base, TimestampMixin):
    __tablename__ = "knowledge_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(default=DEFAULT_TENANT_ID, index=True)
    title: Mapped[str] = mapped_column(String(255))
    content: Mapped[str] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Conversation(Base, TimestampMixin):
    __tablename__ = "conversations"
    __table_args__ = (
        UniqueConstraint("tenant_id", "tg_user_id", name="uq_conv_tenant_user"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(default=DEFAULT_TENANT_ID, index=True)
    tg_user_id: Mapped[int] = mapped_column(BigInteger, index=True)
    # active | escalated | closed
    status: Mapped[str] = mapped_column(String(20), default="active")
    # id подключения Telegram Business (None — обычный диалог с ботом).
    # Нужен, чтобы отвечать в личный чат владельца от его имени.
    business_connection_id: Mapped[str | None] = mapped_column(
        String(64), nullable=True
    )

    messages: Mapped[list[Message]] = relationship(
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="Message.id",
    )


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[int] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    # user | assistant
    role: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

    conversation: Mapped[Conversation] = relationship(back_populates="messages")


class Lead(Base, TimestampMixin):
    __tablename__ = "leads"
    __table_args__ = (
        UniqueConstraint("tenant_id", "tg_user_id", name="uq_lead_tenant_user"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(default=DEFAULT_TENANT_ID, index=True)
    tg_user_id: Mapped[int] = mapped_column(BigInteger, index=True)
    name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # new | booked | paid | handoff
    status: Mapped[str] = mapped_column(String(20), default="new")
    product_id: Mapped[int | None] = mapped_column(
        ForeignKey("products.id"), nullable=True
    )


class BusinessConnection(Base, TimestampMixin):
    """Подключение бота к личному аккаунту через Telegram Business."""

    __tablename__ = "business_connections"

    # connection_id из Telegram
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[int] = mapped_column(default=DEFAULT_TENANT_ID, index=True)
    # id владельца аккаунта (его сообщения бот игнорирует / отдаёт человеку)
    owner_user_id: Mapped[int] = mapped_column(BigInteger, index=True)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    can_reply: Mapped[bool] = mapped_column(Boolean, default=True)


class Order(Base, TimestampMixin):
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(default=DEFAULT_TENANT_ID, index=True)
    lead_id: Mapped[int | None] = mapped_column(ForeignKey("leads.id"), nullable=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    # наш order_id, передаётся Prodamus и приходит обратно в webhook
    prodamus_order_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    amount: Mapped[float] = mapped_column(Numeric(12, 2))
    # pending | paid
    status: Mapped[str] = mapped_column(String(20), default="pending")


class Booking(Base, TimestampMixin):
    __tablename__ = "bookings"

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(default=DEFAULT_TENANT_ID, index=True)
    lead_id: Mapped[int | None] = mapped_column(ForeignKey("leads.id"), nullable=True)
    slot_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    gcal_event_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    meet_link: Mapped[str | None] = mapped_column(String(512), nullable=True)
    # scheduled | cancelled
    status: Mapped[str] = mapped_column(String(20), default="scheduled")

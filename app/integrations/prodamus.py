from __future__ import annotations

import hashlib
import hmac
import json
import logging
from urllib.parse import urlencode

logger = logging.getLogger(__name__)


def _stringify(obj):
    """Рекурсивно приводит все значения к строкам (как PHP-версия Prodamus)."""
    if isinstance(obj, dict):
        return {k: _stringify(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_stringify(v) for v in obj]
    if isinstance(obj, bool):
        return "1" if obj else "0"
    return str(obj)


def sign(data: dict, secret: str) -> str:
    """HMAC-SHA256 по алгоритму Prodamus: stringify -> json(sort_keys, без пробелов,
    unicode без экранирования) -> hmac-sha256 hex."""
    payload = _stringify(data)
    raw = json.dumps(
        payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True
    )
    return hmac.new(
        secret.encode("utf-8"), raw.encode("utf-8"), hashlib.sha256
    ).hexdigest()


def build_payment_link(
    *,
    shop: str,
    secret: str,
    order_id: str,
    product_name: str,
    price: float,
    url_success: str,
    url_notification: str,
    customer_phone: str | None = None,
    customer_email: str | None = None,
    quantity: int = 1,
    currency: str = "rub",
) -> str:
    """Строит прямую ссылку на платёжную страницу Prodamus с подписью."""
    data: dict = {
        "order_id": order_id,
        "products": [
            {
                "name": product_name,
                "price": f"{price:.2f}",
                "quantity": str(quantity),
            }
        ],
        "currency": currency,
        "urlSuccess": url_success,
        "urlNotification": url_notification,
    }
    if customer_phone:
        data["customer_phone"] = customer_phone
    if customer_email:
        data["customer_email"] = customer_email

    data["signature"] = sign(data, secret)

    # Плоский вид для query: products[0][name] и т.д.
    flat: dict[str, str] = {}
    for key, value in data.items():
        if key == "products":
            for i, prod in enumerate(value):
                for pk, pv in prod.items():
                    flat[f"products[{i}][{pk}]"] = pv
        else:
            flat[key] = value

    base = f"https://{shop}.payform.ru/"
    return f"{base}?{urlencode(flat)}"


def verify_webhook(secret: str, body: dict, sign_header: str | None) -> bool:
    """Проверяет подпись webhook. Подпись приходит в заголовке `Sign`.
    Сравнение регистронезависимое и константное по времени."""
    if not sign_header:
        return False
    data = {k: v for k, v in body.items() if k.lower() not in ("signature", "sign")}
    expected = sign(data, secret)
    return hmac.compare_digest(expected.lower(), sign_header.strip().lower())

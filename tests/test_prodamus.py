from __future__ import annotations

from app.integrations import prodamus


def test_sign_is_deterministic_and_order_independent():
    secret = "test-secret"
    a = {"order_id": "sb-1", "sum": "1000", "products": [{"name": "X", "price": "1000"}]}
    b = {"products": [{"price": "1000", "name": "X"}], "sum": "1000", "order_id": "sb-1"}
    assert prodamus.sign(a, secret) == prodamus.sign(b, secret)


def test_verify_webhook_accepts_valid_signature():
    secret = "test-secret"
    body = {"order_id": "sb-1", "sum": "1000", "payment_status": "success"}
    sig = prodamus.sign(body, secret)
    assert prodamus.verify_webhook(secret, body, sig) is True


def test_verify_webhook_rejects_tampered_body():
    secret = "test-secret"
    body = {"order_id": "sb-1", "sum": "1000", "payment_status": "success"}
    sig = prodamus.sign(body, secret)
    tampered = {**body, "sum": "1"}
    assert prodamus.verify_webhook(secret, tampered, sig) is False


def test_verify_webhook_rejects_missing_header():
    assert prodamus.verify_webhook("s", {"order_id": "1"}, None) is False


def test_build_payment_link_contains_core_params():
    link = prodamus.build_payment_link(
        shop="myshop",
        secret="s",
        order_id="sb-1",
        product_name="Курс",
        price=1000.0,
        url_success="https://x/ok",
        url_notification="https://x/webhook/prodamus",
    )
    assert link.startswith("https://myshop.payform.ru/?")
    assert "order_id=sb-1" in link
    assert "products%5B0%5D%5Bname%5D" in link  # products[0][name] url-encoded
    assert "signature=" in link

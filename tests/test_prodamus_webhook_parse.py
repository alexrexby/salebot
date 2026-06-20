from __future__ import annotations

from app.webhooks.prodamus import _parse_form


def test_parse_form_restores_products_nesting():
    raw = (
        b"order_id=sb-7&sum=1500&payment_status=success"
        b"&products[0][name]=Course&products[0][price]=1500&products[0][quantity]=1"
    )
    data = _parse_form(raw)
    assert data["order_id"] == "sb-7"
    assert data["payment_status"] == "success"
    assert data["products"] == [
        {"name": "Course", "price": "1500", "quantity": "1"}
    ]

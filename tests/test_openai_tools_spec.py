from __future__ import annotations

from app.ai.tools import OPENAI_TOOLS_SPEC, TOOLS_SPEC


def test_openai_spec_matches_anthropic_tools():
    assert len(OPENAI_TOOLS_SPEC) == len(TOOLS_SPEC)
    names_a = {t["name"] for t in TOOLS_SPEC}
    names_o = {t["function"]["name"] for t in OPENAI_TOOLS_SPEC}
    assert names_a == names_o


def test_openai_spec_shape():
    for t in OPENAI_TOOLS_SPEC:
        assert t["type"] == "function"
        fn = t["function"]
        assert {"name", "description", "parameters"} <= set(fn)
        assert fn["parameters"]["type"] == "object"


def test_core_tools_present():
    names = {t["function"]["name"] for t in OPENAI_TOOLS_SPEC}
    assert {
        "save_lead_contact",
        "create_payment_link",
        "list_call_slots",
        "book_call",
        "escalate_to_human",
    } <= names

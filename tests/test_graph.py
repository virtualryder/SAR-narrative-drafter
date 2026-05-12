"""
End-to-end graph smoke tests.

Multiple nodes call Anthropic. Skipped automatically without ANTHROPIC_API_KEY.
"""

from __future__ import annotations

import os

import pytest

from src.agent.graph import build_graph
from src.models.alert import AMLAlert


pytestmark = pytest.mark.skipif(
    not os.getenv("ANTHROPIC_API_KEY"),
    reason="Live LLM tests require ANTHROPIC_API_KEY",
)


def _cfg(thread: str = "test"):
    return {"configurable": {"thread_id": thread}}


def test_structuring_path_reaches_final_approval() -> None:
    g = build_graph(use_checkpointer=True)
    cfg = _cfg("t1")
    g.invoke(
        {
            "alert": AMLAlert(
                alert_id="ALERT-2026-04812",
                customer_id="CIF-700001",
                rule_ids=["STRUCT-CASH-001"],
                description=(
                    "9 cash deposits between $9,500 and $9,950 across 3 branches "
                    "over 7 business days. Activity inconsistent with W-2 expected."
                ),
                window_start="2026-04-01",
                window_end="2026-04-30",
                priority="high",
            ),
        },
        config=cfg,
    )
    snap = g.get_state(cfg)
    # Either pre_draft_review (if confidence is borderline) or final_approval (clean draft)
    assert snap.next and (
        "pre_draft_review" in snap.next or "final_approval" in snap.next
    )


def test_unknown_customer_records_error() -> None:
    g = build_graph(use_checkpointer=True)
    cfg = _cfg("t_unknown")
    g.invoke(
        {
            "alert": AMLAlert(
                alert_id="ALERT-NA", customer_id="CIF-NOPE",
                description="bogus", window_start="2026-04-01", window_end="2026-04-30",
            ),
        },
        config=cfg,
    )
    final = g.get_state(cfg).values
    assert final.get("errors")
    assert any("kyc_not_found" in e for e in final["errors"])

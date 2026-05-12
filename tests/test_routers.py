"""
Deterministic tests for the routing logic.

Covers the parts that DON'T require an LLM:
  - route_react_next  (ReAct loop edge)
  - _decide_route     (deterministic decision gate after investigation)
  - route_post_pre_review (after HITL pre-draft decision)

No API key required.
"""

from __future__ import annotations

import pytest

from src.agent.nodes import (
    _decide_route,
    route_post_pre_review,
    route_react_next,
)
from src.models.evidence import EvidenceBundle, TypologyMatch


# ── ReAct loop router ──────────────────────────────────────────────────────

@pytest.mark.parametrize("tool", [
    "query_kyc",
    "query_transactions",
    "query_counterparty",
    "query_prior_sars",
    "search_typologies",
])
def test_react_router_sends_known_tools_to_execute(tool: str):
    state = {"react_next_action": {"action": tool}}
    assert route_react_next(state) == "react_execute"


def test_react_router_routes_submit_to_synthesize():
    state = {"react_next_action": {"action": "submit"}}
    assert route_react_next(state) == "react_synthesize"


def test_react_router_defensively_handles_unknown():
    assert route_react_next({}) == "react_synthesize"
    assert route_react_next({"react_next_action": {"action": "nope"}}) == "react_synthesize"


# ── Decision gate ──────────────────────────────────────────────────────────

def _typ(id_: str, conf: float) -> TypologyMatch:
    return TypologyMatch(
        typology_id=id_, typology_name=id_, confidence=conf, rationale="t",
        matched_indicators=[], supporting_txn_ids=[],
    )


def test_decision_route_no_typology_routes_to_no_match():
    assert _decide_route(EvidenceBundle()) == "no_typology_match"


def test_decision_route_high_confidence_routes_to_draft():
    bundle = EvidenceBundle(matched_typologies=[_typ("STRUCTURING", 0.92)])
    assert _decide_route(bundle) == "draft"


def test_decision_route_low_confidence_routes_to_review():
    bundle = EvidenceBundle(matched_typologies=[_typ("STRUCTURING", 0.55)])
    assert _decide_route(bundle) == "review_first"


def test_decision_route_heightened_typology_always_review():
    """Even at high confidence, heightened-review typologies bypass auto-draft."""
    bundle = EvidenceBundle(
        matched_typologies=[_typ("ELDER_FINANCIAL_EXPLOITATION", 0.98)]
    )
    assert _decide_route(bundle) == "review_first"


# ── Post-pre-review router ─────────────────────────────────────────────────

def test_post_pre_review_approved_continues_to_drafters():
    state = {"pre_review": {"decision": "approved"}}
    assert route_post_pre_review(state) == "dispatch_drafters"


def test_post_pre_review_rejected_routes_to_finalize():
    state = {"pre_review": {"decision": "rejected"}}
    assert route_post_pre_review(state) == "finalize"


def test_post_pre_review_edit_continues_to_drafters():
    state = {"pre_review": {"decision": "edit"}}
    assert route_post_pre_review(state) == "dispatch_drafters"

"""
LangGraph state for the SAR Narrative Drafter.

Combines patterns from the incident-response agent (ReAct loop fields) and
the prior-authorization agent (Send fan-out + verifier loop fields).
"""

from __future__ import annotations

import operator
from typing import Annotated, Any, Literal, Optional, TypedDict

from ..models.alert import AMLAlert
from ..models.customer import Customer
from ..models.evidence import EvidenceBundle
from ..models.narrative import NarrativeSection, SARNarrative


# ── Sub-schemas (graph-control only) ─────────────────────────────────────────

class HumanReview(TypedDict, total=False):
    required: bool
    reason: str
    decision: Optional[Literal["approved", "edit", "rejected"]]
    reviewer_notes: Optional[str]


class VerifierResult(TypedDict, total=False):
    passed: bool
    unsupported_citations: list[dict]
    cycle: int


class AuditEntry(TypedDict, total=False):
    case_id: str
    ts: str
    actor: str
    event: str
    details: dict[str, Any]


# ── Main state ──────────────────────────────────────────────────────────────

class AgentState(TypedDict, total=False):
    """Central state for the SAR Narrative Drafter graph."""

    # ── Identity ─────────────────────────────────────────────────────────────
    case_id: str                            # Internal SAR case ID

    # ── Input ────────────────────────────────────────────────────────────────
    alert: AMLAlert

    # ── KYC + investigation phase ────────────────────────────────────────────
    customer: Customer
    react_step: int
    react_budget: int
    react_next_action: dict
    # ReAct trail is append-only (each parallel-eligible writer adds one entry)
    react_actions: Annotated[list[dict], operator.add]

    # ── Evidence assembled by the investigation phase ────────────────────────
    evidence_bundle: EvidenceBundle

    # ── Decision after investigation ────────────────────────────────────────
    decision_route: Literal["draft", "review_first", "no_typology_match"]
    decision_rationale: str

    # ── Pre-draft HITL ──────────────────────────────────────────────────────
    pre_review: HumanReview

    # ── Map-reduce drafter ───────────────────────────────────────────────────
    pending_sections: list[str]             # Section IDs to draft in parallel
    drafted_sections: Annotated[list[NarrativeSection], operator.add]
    narrative_draft: SARNarrative

    # ── Verifier loop ────────────────────────────────────────────────────────
    verifier: VerifierResult
    verifier_cycle: int

    # ── Output artifacts ────────────────────────────────────────────────────
    fincen_narrative_text: str              # plain-text BSA E-File narrative
    case_file_docx: bytes                   # .docx case file

    # ── Final HITL ───────────────────────────────────────────────────────────
    final_review: HumanReview

    # ── User-facing summary ─────────────────────────────────────────────────
    final_message: str

    # ── Graph control & observability ───────────────────────────────────────
    current_node: str
    errors: Annotated[list[str], operator.add]
    audit_trail: Annotated[list[AuditEntry], operator.add]
    messages: Annotated[list[Any], operator.add]

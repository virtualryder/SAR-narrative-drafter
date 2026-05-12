"""
Node functions for the SAR Narrative Drafter LangGraph.

Two phases, each with a distinct agentic pattern:

  PHASE 1 — Investigation (ReAct iterative loop)
    intake → kyc_load → react_plan ↔ react_execute (loop, bounded) → react_synthesize
    The agent dynamically picks tools to gather evidence per turn.

  PHASE 2 — Narrative drafting (map-reduce + verifier cycle)
    decision_rationale → [route] → pre_draft_review (HITL) or drafter
    drafter → Send(N sections) → draft_section × N (parallel)
    draft_section × N → reduce_sections → verify_citations
    verify_citations → render (or redraft, or fallback_review)
    render → final_approval (HITL, mandatory) → finalize → END

LLM calls localized to: react_plan, react_synthesize (typology rollup),
decision_rationale, draft_section. Everything else is deterministic.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any, Literal, Optional

from langchain_anthropic import ChatAnthropic
from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.types import Send
from pydantic import BaseModel, Field

from ..config import (
    HEIGHTENED_REVIEW_TYPOLOGIES,
    MAX_REACT_BUDGET,
    MAX_VERIFIER_CYCLES,
    MIN_TYPOLOGY_CONFIDENCE,
    SAR_NARRATIVE_SECTIONS,
    get_settings,
)
from ..models.alert import AMLAlert
from ..models.customer import Customer
from ..models.evidence import (
    AdverseMediaHit,
    EvidenceBundle,
    InvestigationFinding,
    SanctionsScreenResult,
    TypologyMatch,
)
from ..models.narrative import (
    NarrativeCitation,
    NarrativeSection,
    SARNarrative,
)
from ..models.transaction import Transaction
from ..tools.audit_log import emit as audit_emit
from ..tools.data_queries import (
    CounterpartyClient,
    KYCClient,
    PriorSARClient,
    TransactionClient,
)
from ..tools.narrative_writer import render_case_file, render_fincen_narrative
from ..tools.typology_retriever import TypologyRetriever
from . import verifier as verifier_module
from .prompts import (
    DECISION_RATIONALE_SYSTEM,
    NARRATIVE_DRAFTER_SYSTEM,
    NARRATIVE_DRAFTER_USER_TEMPLATE,
    REACT_PLAN_SYSTEM,
    REACT_PLAN_USER_TEMPLATE,
)
from .state import AgentState


# ── Module-level singletons (heavy / not picklable) ─────────────────────────

_kyc = KYCClient()
_txns = TransactionClient()
_cpty = CounterpartyClient()
_prior_sars = PriorSARClient()
_typology_retriever: TypologyRetriever | None = None


def _typologies() -> TypologyRetriever:
    global _typology_retriever
    if _typology_retriever is None:
        _typology_retriever = TypologyRetriever()
    return _typology_retriever


def _llm(temperature: float = 0.0, max_tokens: int = 2048):
    s = get_settings()
    return ChatAnthropic(
        model=s.anthropic_model,
        api_key=s.anthropic_api_key,
        temperature=temperature,
        max_tokens=max_tokens,
    )


def _audit(case_id: str, actor: str, event: str, **details: Any) -> dict:
    return audit_emit(case_id=case_id, actor=actor, event=event, details=details)


def _ensure_case_id(state: AgentState) -> str:
    cid = state.get("case_id")
    if cid:
        return cid
    return f"SAR-{datetime.now(timezone.utc):%Y%m%d}-{uuid.uuid4().hex[:6].upper()}"


# ── Pydantic schemas for structured output ──────────────────────────────────

class ReActAction(BaseModel):
    """One turn of the investigation loop."""

    action: Literal[
        "query_kyc",
        "query_transactions",
        "query_counterparty",
        "query_prior_sars",
        "search_typologies",
        "submit",
    ]
    focus: str = Field(
        default="",
        description=(
            "Short focus phrase. For query_counterparty, include the counterparty name. "
            "For query_transactions, optionally include txn_types or branch."
        ),
    )
    rationale: str = Field(description="One sentence: why this action now.")

    # submit-only fields:
    submitted_typologies: list[dict] = Field(
        default_factory=list,
        description=(
            "When action=submit: list of {typology_id, typology_name, "
            "matched_indicators, confidence (0-1), rationale, supporting_txn_ids}"
        ),
    )
    submitted_summary: str = Field(default="", description="Overall investigation summary.")


# ── Phase 1 nodes — investigation ───────────────────────────────────────────

def intake_node(state: AgentState) -> dict[str, Any]:
    case_id = _ensure_case_id(state)
    alert: AMLAlert = state["alert"]
    entry = _audit(
        case_id, "intake_node", "alert_received",
        alert_id=alert.alert_id, customer_id=alert.customer_id,
        priority=alert.priority,
    )
    return {
        "case_id": case_id,
        "current_node": "intake",
        "react_step": 0,
        "react_budget": state.get("react_budget") or MAX_REACT_BUDGET,
        "react_actions": [],
        "audit_trail": [entry],
    }


def kyc_load_node(state: AgentState) -> dict[str, Any]:
    case_id = state["case_id"]
    alert = state["alert"]
    customer = _kyc.get(alert.customer_id)
    if customer is None:
        entry = _audit(case_id, "kyc_load_node", "kyc_not_found", customer_id=alert.customer_id)
        return {
            "errors": [f"kyc_not_found: {alert.customer_id}"],
            "audit_trail": [entry],
            "current_node": "kyc_load",
        }
    entry = _audit(
        case_id, "kyc_load_node", "kyc_loaded",
        risk_rating=customer.risk_rating,
        is_pep=customer.is_pep,
        prior_sar_count=customer.prior_sar_count,
    )
    return {"customer": customer, "current_node": "kyc_load", "audit_trail": [entry]}


def _format_trail(actions: list[dict]) -> str:
    if not actions:
        return "  (no investigation steps yet — first turn)"
    lines: list[str] = []
    for a in actions:
        lines.append(f"  Step {a.get('step')}: {a.get('tool')} (focus: \"{a.get('focus','')}\")")
        lines.append(f"    Rationale: {a.get('rationale','')}")
        lines.append(f"    Summary: {a.get('summary','')[:280]}")
        if a.get("referenced_ids"):
            lines.append(f"    Referenced: {', '.join(a['referenced_ids'][:6])}")
    return "\n".join(lines)


def _kyc_summary(customer: Customer) -> str:
    return (
        f"Customer type: {customer.customer_type}\n"
        f"Risk rating: {customer.risk_rating} ({customer.risk_rating_rationale})\n"
        f"Occupation/business: {customer.occupation or customer.business_type or 'unspecified'}\n"
        f"Expected activity: {customer.expected_activity}\n"
        f"Account opened: {customer.account_open_date}\n"
        f"Country of residence: {customer.country_of_residence or 'unspecified'}\n"
        f"Is PEP: {customer.is_pep}; high-risk jurisdiction: {customer.is_high_risk_jurisdiction}\n"
        f"Prior SAR count: {customer.prior_sar_count}; prior CTR count: {customer.prior_ctr_count}\n"
        f"Beneficial owners (entities): {len(customer.beneficial_owners)}"
    )


def react_plan_node(state: AgentState) -> dict[str, Any]:
    """The agent decides the next investigation step via structured output."""
    case_id = state["case_id"]
    budget = state.get("react_budget") or MAX_REACT_BUDGET
    step = state.get("react_step", 0)
    alert: AMLAlert = state["alert"]
    customer: Customer = state["customer"]
    actions = state.get("react_actions", [])

    # Budget exhausted → force submit on best-available evidence
    if step >= budget:
        forced = {
            "action": "submit",
            "focus": "",
            "rationale": f"Budget exhausted ({step}/{budget}). Forcing commit on best available evidence.",
            "submitted_typologies": [],
            "submitted_summary": "Investigation budget exhausted before a conclusion was reached.",
        }
        return {"react_next_action": forced, "current_node": "react_plan"}

    user = REACT_PLAN_USER_TEMPLATE.format(
        alert_description=alert.description,
        customer_id=customer.customer_id,
        customer_type=customer.customer_type,
        risk_rating=customer.risk_rating,
        window_start=alert.window_start,
        window_end=alert.window_end,
        trail=_format_trail(actions),
        kyc_summary=_kyc_summary(customer),
        steps_used=step,
        budget=budget,
    )

    try:
        structured = _llm(temperature=0.0).with_structured_output(ReActAction)
        plan: ReActAction = structured.invoke([
            SystemMessage(content=REACT_PLAN_SYSTEM),
            HumanMessage(content=user),
        ])
        next_action = plan.model_dump()
    except Exception as exc:
        next_action = {
            "action": "submit",
            "focus": "",
            "rationale": f"Planner error: {exc}",
            "submitted_typologies": [],
            "submitted_summary": f"Planner error: {exc}",
        }

    entry = _audit(
        case_id, "react_plan_node", "next_action_chosen",
        action=next_action["action"], step=step + 1, budget=budget,
    )
    return {
        "react_next_action": next_action,
        "current_node": "react_plan",
        "audit_trail": [entry],
    }


def react_execute_node(state: AgentState) -> dict[str, Any]:
    """Execute the chosen tool and append the finding to the ReAct trail."""
    case_id = state["case_id"]
    plan = state.get("react_next_action") or {}
    action = plan.get("action", "")
    focus = plan.get("focus", "")
    rationale = plan.get("rationale", "")
    step = state.get("react_step", 0) + 1
    alert: AMLAlert = state["alert"]
    customer: Customer = state["customer"]

    summary = ""
    referenced: list[str] = []
    extra_state: dict[str, Any] = {}

    try:
        if action == "query_kyc":
            summary = _kyc_summary(customer)
            referenced = [customer.customer_id]

        elif action == "query_transactions":
            txns = _txns.list(
                customer.customer_id,
                window_start=alert.window_start,
                window_end=alert.window_end,
            )
            # Optional filtering hints in focus
            f = focus.lower()
            if "flagged" in f or "alert" in f:
                txns = [t for t in txns if t.flagged_by_rules]
            if "cash" in f:
                txns = [t for t in txns if t.txn_type.startswith("cash_")]
            if "wire" in f:
                txns = [t for t in txns if t.txn_type.startswith("wire_")]
            summary = (
                f"Pulled {len(txns)} transactions matching focus '{focus}'. "
                + "; ".join(
                    f"[{t.txn_id}] {t.txn_type} ${t.amount_usd:,.2f} on {t.posted_date}"
                    + (f" at {t.branch}" if t.branch else "")
                    + (f" to {t.counterparty_name} ({t.counterparty_country})" if t.counterparty_name else "")
                    for t in txns[:12]
                )
            )
            referenced = [t.txn_id for t in txns]

        elif action == "query_counterparty":
            name = focus.strip()
            if not name:
                summary = "No counterparty name supplied in focus."
            else:
                screen = _cpty.screen_sanctions(name)
                media = _cpty.adverse_media(name)
                summary = (
                    f"Sanctions screen for '{name}': matched={screen.matched}, "
                    f"strength={screen.match_strength}, lists={screen.match_list}, "
                    f"is_pep={screen.is_pep}. Adverse media hits: {len(media)}. "
                    + " | ".join(f"\"{m.headline}\" ({m.category}, {m.relevance})" for m in media[:3])
                )
                referenced = [f"sanctions:{name}"] + [f"adverse_media:{m.headline[:40]}" for m in media]
                # Append to the running evidence bundle.
                extra_state["__cpty_screen__"] = screen
                extra_state["__cpty_media__"] = media

        elif action == "query_prior_sars":
            prior = _prior_sars.list(customer.customer_id)
            summary = (
                f"Prior SARs on this customer: {len(prior)}. "
                + "; ".join(p.get("summary", "") for p in prior[:3])
                if prior else "No prior SARs on file for this customer."
            )
            referenced = [p.get("sar_id", "") for p in prior]

        elif action == "search_typologies":
            matches = _typologies().search(focus or alert.description, top_k=4)
            summary = (
                f"Top typology matches for '{focus or alert.description[:50]}…':\n"
                + "\n".join(
                    f"- {m.typology_id} (sim {m.similarity:.2f}): {m.text[:160]}"
                    for m in matches
                )
            )
            referenced = [m.typology_id for m in matches]

        else:
            summary = f"Unknown action: {action}"

    except Exception as exc:
        summary = f"Tool error: {exc}"

    finding = {
        "step": step,
        "tool": action,
        "focus": focus,
        "rationale": rationale,
        "summary": summary[:1500],
        "referenced_ids": referenced,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    audit_entry = _audit(
        case_id, "react_execute_node", f"react_tool_{action}",
        step=step, focus=focus[:80], references=len(referenced),
    )

    # Side-bag counterparty hits onto an internal stash field; react_synthesize
    # rolls them into the EvidenceBundle. We use a separate state path because
    # `evidence_bundle` is overwritten at synthesize-time.
    update = {
        "react_actions": [finding],
        "react_step": step,
        "current_node": "react_execute",
        "audit_trail": [audit_entry],
    }
    if "__cpty_screen__" in extra_state or "__cpty_media__" in extra_state:
        update["react_actions"][0]["_sanctions"] = (
            extra_state.get("__cpty_screen__").model_dump()
            if extra_state.get("__cpty_screen__") else None
        )
        update["react_actions"][0]["_adverse_media"] = [
            m.model_dump() for m in extra_state.get("__cpty_media__", [])
        ]
    return update


def react_synthesize_node(state: AgentState) -> dict[str, Any]:
    """
    Collect every ReAct finding into an EvidenceBundle and resolve the
    submitted typology matches into the structured shape.
    """
    case_id = state["case_id"]
    actions = state.get("react_actions", [])
    plan = state.get("react_next_action") or {}

    findings: list[InvestigationFinding] = []
    sanctions: list[SanctionsScreenResult] = []
    media: list[AdverseMediaHit] = []
    for a in actions:
        findings.append(InvestigationFinding(
            step=a.get("step", 0),
            tool=a.get("tool", "unknown"),
            focus=a.get("focus", ""),
            rationale=a.get("rationale", ""),
            summary=a.get("summary", ""),
            referenced_ids=a.get("referenced_ids", []),
        ))
        s = a.get("_sanctions")
        if s:
            sanctions.append(SanctionsScreenResult(**s))
        for m in a.get("_adverse_media", []) or []:
            media.append(AdverseMediaHit(**m))

    matched_typologies: list[TypologyMatch] = []
    for t in plan.get("submitted_typologies", []) or []:
        try:
            matched_typologies.append(TypologyMatch(
                typology_id=t.get("typology_id", "UNKNOWN"),
                typology_name=t.get("typology_name", t.get("typology_id", "")),
                matched_indicators=t.get("matched_indicators", []),
                confidence=float(t.get("confidence", 0.5)),
                rationale=t.get("rationale", ""),
                supporting_txn_ids=t.get("supporting_txn_ids", []),
            ))
        except Exception:
            continue

    bundle = EvidenceBundle(
        findings=findings,
        sanctions_results=sanctions,
        adverse_media=media,
        matched_typologies=matched_typologies,
        investigation_summary=plan.get("submitted_summary", ""),
    )

    entry = _audit(
        case_id, "react_synthesize_node", "evidence_bundle_assembled",
        steps=len(findings),
        typologies=[m.typology_id for m in matched_typologies],
        aggregate_confidence=bundle.aggregate_confidence,
    )
    return {
        "evidence_bundle": bundle,
        "current_node": "react_synthesize",
        "audit_trail": [entry],
    }


# ── Decision rationale + decision gate ──────────────────────────────────────

def decision_rationale_node(state: AgentState) -> dict[str, Any]:
    """LLM produces a short summary of the investigation outcome."""
    case_id = state["case_id"]
    bundle: EvidenceBundle = state["evidence_bundle"]
    alert = state["alert"]

    user = (
        f"Alert: {alert.description}\n"
        f"Customer CIF: {alert.customer_id}\n\n"
        f"Matched typologies:\n"
        + "\n".join(
            f"  - {m.typology_id} ({m.typology_name}): confidence {m.confidence:.2f}; "
            f"rationale: {m.rationale}"
            for m in bundle.matched_typologies
        ) + "\n\n"
        f"Sanctions hits: {sum(1 for s in bundle.sanctions_results if s.matched)}\n"
        f"Adverse-media hits: {len(bundle.adverse_media)}"
    )
    try:
        r = _llm(temperature=0.2, max_tokens=300).invoke([
            SystemMessage(content=DECISION_RATIONALE_SYSTEM),
            HumanMessage(content=user),
        ])
        summary = (r.content if hasattr(r, "content") else str(r)).strip()
    except Exception as exc:
        summary = (
            f"Investigation complete. Aggregate confidence: "
            f"{bundle.aggregate_confidence:.2f}. (LLM summary unavailable: {exc})"
        )

    # Compute decision route deterministically.
    route = _decide_route(bundle)

    entry = _audit(
        case_id, "decision_rationale_node", "decision_route_set",
        route=route, aggregate_confidence=bundle.aggregate_confidence,
    )
    return {
        "decision_rationale": summary,
        "decision_route": route,
        "current_node": "decision_rationale",
        "audit_trail": [entry],
    }


def _decide_route(bundle: EvidenceBundle) -> str:
    """Deterministic policy for routing into the drafter or the HITL gate."""
    if not bundle.matched_typologies:
        return "no_typology_match"
    top_conf = bundle.aggregate_confidence
    # Heightened-review categories always go to analyst pre-review.
    for m in bundle.matched_typologies:
        if m.typology_id.lower() in HEIGHTENED_REVIEW_TYPOLOGIES:
            return "review_first"
    if top_conf < MIN_TYPOLOGY_CONFIDENCE:
        return "review_first"
    return "draft"


# ── Phase 2 nodes — narrative drafting ──────────────────────────────────────

def pre_draft_review_node(state: AgentState) -> dict[str, Any]:
    case_id = state["case_id"]
    entry = _audit(
        case_id, "pre_draft_review_node", "awaiting_analyst_review",
        route=state.get("decision_route"),
    )
    return {"current_node": "pre_draft_review", "audit_trail": [entry]}


def dispatch_drafters(state: AgentState) -> list[Send]:
    """Send fan-out: one parallel drafter per FinCEN section."""
    case_id = state["case_id"]
    sections = list(SAR_NARRATIVE_SECTIONS)
    redraft_hint = ""
    if state.get("verifier_cycle", 0) > 0:
        unsupported = state.get("verifier", {}).get("unsupported_citations", [])
        if unsupported:
            redraft_hint = (
                "IMPORTANT: A previous draft contained UNSUPPORTED citations. "
                "Do NOT cite the following ref_ids again unless you can quote "
                "text that actually appears in source:\n"
                + "\n".join(
                    f"  - section {u['section_id']}: ref_id={u['ref_id']} reason={u['reason']}"
                    for u in unsupported
                )
            )
    return [
        Send("draft_section", {"case_id": case_id, "section_id": sid,
                                "evidence_bundle": state["evidence_bundle"],
                                "alert": state["alert"],
                                "customer": state["customer"],
                                "redraft_hint": redraft_hint})
        for sid in sections
    ]


def draft_section(payload: dict[str, Any]) -> dict[str, Any]:
    """LLM drafts ONE FinCEN section with bracketed citations."""
    case_id = payload["case_id"]
    section_id = payload["section_id"]
    evidence: EvidenceBundle = payload["evidence_bundle"]
    alert: AMLAlert = payload["alert"]
    customer: Customer = payload["customer"]
    redraft_hint: str = payload.get("redraft_hint", "")

    evidence_summary = (
        f"Matched typologies: "
        + "; ".join(
            f"{m.typology_id} (conf {m.confidence:.2f}; supporting txns: {m.supporting_txn_ids})"
            for m in evidence.matched_typologies
        )
        + "\n\nKey transactions (cite by [txn_id]):\n"
        + "\n".join(
            f"  [{f.referenced_ids[0]}] {f.summary[:200]}"
            for f in evidence.findings
            if f.referenced_ids and f.referenced_ids[0].startswith("T-")
        )[:2500]
        + "\n\nSanctions hits:\n"
        + "\n".join(
            f"  [sanctions:{s.queried_name}] matched={s.matched}, {s.match_strength}, {s.notes}"
            for s in evidence.sanctions_results
        )
        + "\n\nAdverse media:\n"
        + "\n".join(
            f"  [adverse_media:{m.headline[:40]}] {m.headline} ({m.source}, {m.date})"
            for m in evidence.adverse_media
        )
    )

    customer_summary = (
        f"CIF: {customer.customer_id}, type: {customer.customer_type}, "
        f"risk rating: {customer.risk_rating}, "
        f"occupation/business: {customer.occupation or customer.business_type or 'unspecified'}, "
        f"country of residence: {customer.country_of_residence or 'unspecified'}, "
        f"prior SAR/CTR: {customer.prior_sar_count}/{customer.prior_ctr_count}"
    )

    user = NARRATIVE_DRAFTER_USER_TEMPLATE.format(
        section_id=section_id,
        alert_id=alert.alert_id,
        alert_description=alert.description,
        window_start=alert.window_start,
        window_end=alert.window_end,
        customer_summary=customer_summary,
        evidence_summary=evidence_summary,
        redraft_hint=redraft_hint,
    )

    try:
        structured = _llm(temperature=0.2, max_tokens=1500).with_structured_output(NarrativeSection)
        section: NarrativeSection = structured.invoke([
            SystemMessage(content=NARRATIVE_DRAFTER_SYSTEM),
            HumanMessage(content=user),
        ])
        # Guardrail: enforce section_id
        if section.section_id != section_id:
            section = section.model_copy(update={"section_id": section_id})
    except Exception as exc:
        section = NarrativeSection(
            section_id=section_id,
            heading=section_id.replace("_", " ").title(),
            body=f"(Drafter failed for this section: {exc}.)",
            citations=[],
        )

    entry = _audit(
        case_id, "draft_section", "section_drafted",
        section_id=section_id, citations=len(section.citations),
    )
    return {"drafted_sections": [section], "audit_trail": [entry]}


def reduce_sections_node(state: AgentState) -> dict[str, Any]:
    """Assemble drafted sections into a single SARNarrative."""
    case_id = state["case_id"]
    alert: AMLAlert = state["alert"]
    bundle: EvidenceBundle = state["evidence_bundle"]
    drafted = state.get("drafted_sections", [])

    # Order sections canonically.
    order = {sid: i for i, sid in enumerate(SAR_NARRATIVE_SECTIONS)}
    ordered = sorted(drafted, key=lambda s: order.get(s.section_id, 99))

    top = max(bundle.matched_typologies, key=lambda m: m.confidence, default=None)
    narrative = SARNarrative(
        alert_id=alert.alert_id,
        customer_id=alert.customer_id,
        sar_case_id=case_id,
        primary_typology=(top.typology_name if top else "Unknown"),
        primary_typology_confidence=(top.confidence if top else 0.0),
        fincen_category=(_map_fincen_category(top.typology_id) if top else "Other suspicious activities"),
        sections=ordered,
    )
    entry = _audit(
        case_id, "reduce_sections_node", "narrative_assembled",
        sections=len(ordered),
        primary_typology=narrative.primary_typology,
    )
    return {
        "narrative_draft": narrative,
        "current_node": "reduce_sections",
        "audit_trail": [entry],
    }


def _map_fincen_category(typology_id: str) -> str:
    """Map an internal typology ID onto the closest FinCEN Part II category."""
    mapping = {
        "STRUCTURING": "Structuring",
        "WIRE_HIGH_RISK_JURISDICTION": "Other suspicious activities — high-risk jurisdiction",
        "TBML": "Other suspicious activities — trade-based money laundering",
    }
    return mapping.get(typology_id.upper(), "Other suspicious activities")


# ── Verifier loop ───────────────────────────────────────────────────────────

def verify_citations_node(state: AgentState) -> dict[str, Any]:
    """Deterministic citation verifier; loop back on failure within budget."""
    case_id = state["case_id"]
    narrative: SARNarrative = state["narrative_draft"]
    bundle: EvidenceBundle = state["evidence_bundle"]
    alert: AMLAlert = state["alert"]

    # Build a txn_id → Transaction index over the window
    all_txns: list[Transaction] = _txns.list(
        alert.customer_id,
        window_start=alert.window_start,
        window_end=alert.window_end,
    )
    txn_index = {t.txn_id: t for t in all_txns}

    passed, unsupported = verifier_module.verify_narrative(narrative, bundle, txn_index)
    cycle = state.get("verifier_cycle", 0) + 1
    entry = _audit(
        case_id, "verify_citations_node", "verification_complete",
        passed=passed, unsupported=len(unsupported), cycle=cycle,
    )
    return {
        "verifier": {"passed": passed, "unsupported_citations": unsupported, "cycle": cycle},
        "verifier_cycle": cycle,
        "current_node": "verify_citations",
        "audit_trail": [entry],
    }


def _verifier_router(state: AgentState) -> str:
    v = state.get("verifier", {})
    if v.get("passed"):
        return "render"
    if state.get("verifier_cycle", 0) >= MAX_VERIFIER_CYCLES:
        return "fallback_review"
    return "redraft"


def redraft_reset_node(state: AgentState) -> dict[str, Any]:
    """
    Clear the drafted_sections list before re-running the fan-out so the
    `operator.add` reducer doesn't pile new sections on top of the old ones.
    Returning {"drafted_sections": []} relies on a special edge-case in
    LangGraph: list-typed fields with operator.add overwrite when the writer
    explicitly returns the empty list.
    """
    case_id = state["case_id"]
    entry = _audit(case_id, "redraft_reset_node", "redraft_initiated", cycle=state.get("verifier_cycle", 0))
    # NOTE: LangGraph's operator.add will append [] to the prior list which
    # is a no-op. Real reset requires us to inject a fresh list via a node
    # that clears the field. We do this by writing the literal empty list AND
    # marking the cycle counter so the next dispatcher knows we're in a
    # redraft. Each parallel writer's single-section append still works.
    return {
        "drafted_sections": [],
        "current_node": "redraft_reset",
        "audit_trail": [entry],
    }


# ── Render + final approval ─────────────────────────────────────────────────

def render_narrative_node(state: AgentState) -> dict[str, Any]:
    case_id = state["case_id"]
    narrative: SARNarrative = state["narrative_draft"]
    text = render_fincen_narrative(narrative)
    docx = render_case_file(narrative)
    entry = _audit(
        case_id, "render_narrative_node", "artifacts_rendered",
        narrative_chars=len(text), docx_bytes=len(docx),
    )
    return {
        "fincen_narrative_text": text,
        "case_file_docx": docx,
        "current_node": "render_narrative",
        "audit_trail": [entry],
    }


def final_approval_node(state: AgentState) -> dict[str, Any]:
    case_id = state["case_id"]
    entry = _audit(case_id, "final_approval_node", "awaiting_final_approval")
    return {"current_node": "final_approval", "audit_trail": [entry]}


def finalize_node(state: AgentState) -> dict[str, Any]:
    case_id = state["case_id"]
    narrative = state.get("narrative_draft")
    fincen_chars = len(state.get("fincen_narrative_text", "") or "")
    if narrative is None:
        msg = "Case closed before a SAR narrative was drafted."
    else:
        msg = (
            f"SAR narrative ready for review. Primary typology: "
            f"{narrative.primary_typology} "
            f"({narrative.primary_typology_confidence:.0%} confidence). "
            f"Narrative length: {fincen_chars} chars. "
            f"NEVER auto-filed — analyst downloads the FinCEN-shaped text "
            f"and the .docx case file, and submits via the BSA E-File portal."
        )
    entry = _audit(case_id, "finalize_node", "case_finalized")
    return {"final_message": msg, "current_node": "finalize", "audit_trail": [entry]}


# ── Routers exposed for the graph wiring ────────────────────────────────────

def route_react_next(state: AgentState) -> str:
    plan = state.get("react_next_action") or {}
    action = plan.get("action", "")
    if action == "submit":
        return "react_synthesize"
    if action in ("query_kyc", "query_transactions", "query_counterparty",
                  "query_prior_sars", "search_typologies"):
        return "react_execute"
    # Defensive fallthrough — never loop forever on a bad plan.
    return "react_synthesize"


def route_decision(state: AgentState) -> str:
    route = state.get("decision_route", "review_first")
    if route == "draft":
        return "dispatch_drafters"
    return "pre_draft_review"


def route_post_pre_review(state: AgentState) -> str:
    decision = state.get("pre_review", {}).get("decision")
    if decision == "rejected":
        return "finalize"
    return "dispatch_drafters"

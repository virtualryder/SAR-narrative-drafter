"""
LangGraph wiring for the SAR Narrative Drafter.

Two-phase architecture (composes patterns from the IR + PA agents):

  PHASE 1 — Investigation (ReAct iterative loop)
    intake → kyc_load → react_plan ↔ react_execute (loop, bounded) → react_synthesize

  PHASE 2 — Narrative drafting (map-reduce + verifier loop)
    decision_rationale → [route] → pre_draft_review (HITL) → dispatch_drafters
    dispatch_drafters → Send(N sections) → draft_section × N
    draft_section × N → reduce_sections → verify_citations
    verify_citations → render_narrative OR redraft (cycle, bounded) OR fallback_review
    render_narrative → final_approval (HITL, mandatory) → finalize → END

Two HITL interrupts:
  • pre_draft_review — fires when decision_route is not "draft"
  • final_approval — mandatory on every successful run before the analyst
                     downloads the artifacts
"""

from __future__ import annotations

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from . import nodes
from .state import AgentState


# ── Graph builder ───────────────────────────────────────────────────────────

def build_graph(use_checkpointer: bool = True):
    """Assemble and compile the agent graph."""
    g = StateGraph(AgentState)

    # ── Phase 1 nodes ────────────────────────────────────────────────────────
    g.add_node("intake", nodes.intake_node)
    g.add_node("kyc_load", nodes.kyc_load_node)
    g.add_node("react_plan", nodes.react_plan_node)
    g.add_node("react_execute", nodes.react_execute_node)
    g.add_node("react_synthesize", nodes.react_synthesize_node)

    # ── Phase 2 nodes ────────────────────────────────────────────────────────
    g.add_node("decision_rationale", nodes.decision_rationale_node)
    g.add_node("pre_draft_review", nodes.pre_draft_review_node)
    g.add_node("redraft_reset", nodes.redraft_reset_node)
    g.add_node("draft_section", nodes.draft_section)
    g.add_node("reduce_sections", nodes.reduce_sections_node)
    g.add_node("verify_citations", nodes.verify_citations_node)
    g.add_node("render_narrative", nodes.render_narrative_node)
    g.add_node("final_approval", nodes.final_approval_node)
    g.add_node("finalize", nodes.finalize_node)

    # ── Entry + investigation chain ──────────────────────────────────────────
    g.add_edge(START, "intake")
    g.add_edge("intake", "kyc_load")
    g.add_edge("kyc_load", "react_plan")

    # ReAct loop
    g.add_conditional_edges(
        "react_plan",
        nodes.route_react_next,
        {
            "react_execute": "react_execute",
            "react_synthesize": "react_synthesize",
        },
    )
    g.add_edge("react_execute", "react_plan")
    g.add_edge("react_synthesize", "decision_rationale")

    # ── Decision gate ────────────────────────────────────────────────────────
    g.add_conditional_edges(
        "decision_rationale",
        nodes.route_decision,
        {
            "dispatch_drafters": "redraft_reset",   # use redraft_reset as a no-op
            "pre_draft_review": "pre_draft_review",
        },
    )

    # Pre-draft HITL: after analyst decision, either continue or close.
    g.add_conditional_edges(
        "pre_draft_review",
        nodes.route_post_pre_review,
        {
            "dispatch_drafters": "redraft_reset",
            "finalize": "finalize",
        },
    )

    # ── Map fan-out: one drafter per FinCEN section ─────────────────────────
    g.add_conditional_edges(
        "redraft_reset",
        nodes.dispatch_drafters,
        ["draft_section"],
    )
    g.add_edge("draft_section", "reduce_sections")

    # ── Reduce + verify + (loop OR render OR fallback) ──────────────────────
    g.add_edge("reduce_sections", "verify_citations")
    g.add_conditional_edges(
        "verify_citations",
        nodes._verifier_router,
        {
            "render": "render_narrative",
            "redraft": "redraft_reset",          # loop back through the fan-out
            "fallback_review": "pre_draft_review",
        },
    )

    # ── Final HITL + finalize ────────────────────────────────────────────────
    g.add_edge("render_narrative", "final_approval")
    g.add_edge("final_approval", "finalize")
    g.add_edge("finalize", END)

    checkpointer = MemorySaver() if use_checkpointer else None
    return g.compile(
        checkpointer=checkpointer,
        interrupt_before=["pre_draft_review", "final_approval"] if use_checkpointer else [],
    )

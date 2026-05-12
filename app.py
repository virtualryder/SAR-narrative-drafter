"""
Streamlit demo for the SAR Narrative Drafter.

Two columns:
  • Left  — Analyst intake: alert form, sample picker, decision summary,
            FinCEN narrative + .docx downloads
  • Right — Investigation pane: ReAct trail, evidence bundle, matched typologies,
            section drafts, verifier results, dual HITL panels, audit trail

Two mandatory HITL interrupts are wired:
  1. pre_draft_review — fires when decision_route is not "draft"
  2. final_approval — mandatory on every successful run

The graph never auto-files to FinCEN. The analyst downloads the artifacts and
submits via the BSA E-File portal themselves.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path

import pandas as pd
import streamlit as st

from src.agent.graph import build_graph
from src.config import SAMPLE_ALERTS_DIR
from src.models.alert import AMLAlert


# ── Page setup ──────────────────────────────────────────────────────────────

st.set_page_config(
    page_title="SAR Narrative Drafter",
    layout="wide",
    page_icon=":lock:",
)
st.title("SAR Narrative Drafter — AML Investigation + FinCEN-Shaped Drafting")
st.caption(
    "ReAct iterative investigation + map-reduce narrative drafter + deterministic citation verifier. "
    "Anthropic Claude · LangGraph · Chroma · python-docx · two mandatory HITL gates · zero auto-filing."
)


# ── Session state ───────────────────────────────────────────────────────────

if "graph" not in st.session_state:
    st.session_state.graph = build_graph(use_checkpointer=True)
if "thread_id" not in st.session_state:
    st.session_state.thread_id = f"thread-{uuid.uuid4().hex[:8]}"
if "state" not in st.session_state:
    st.session_state.state = None
if "phase" not in st.session_state:
    st.session_state.phase = "idle"   # idle | running | pre_review | final_review | done


def _reset() -> None:
    st.session_state.thread_id = f"thread-{uuid.uuid4().hex[:8]}"
    st.session_state.state = None
    st.session_state.phase = "idle"


def _cfg() -> dict:
    return {"configurable": {"thread_id": st.session_state.thread_id}}


def _refresh_state() -> None:
    snap = st.session_state.graph.get_state(_cfg())
    st.session_state.state = snap.values
    next_nodes = snap.next or ()
    if "pre_draft_review" in next_nodes:
        st.session_state.phase = "pre_review"
    elif "final_approval" in next_nodes:
        st.session_state.phase = "final_review"
    elif not next_nodes:
        st.session_state.phase = "done"


def _run(initial: dict) -> None:
    st.session_state.graph.invoke(initial, config=_cfg())
    _refresh_state()


def _resume(update: dict | None = None) -> None:
    if update:
        st.session_state.graph.update_state(_cfg(), update)
    st.session_state.graph.invoke(None, config=_cfg())
    _refresh_state()


# ── Sample loader ───────────────────────────────────────────────────────────

@st.cache_data
def _load_samples() -> list[dict]:
    path: Path = SAMPLE_ALERTS_DIR / "sample_alerts.json"
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)["samples"]


# ── Layout ──────────────────────────────────────────────────────────────────

left, right = st.columns([5, 7], gap="large")


# ─────────── ANALYST PANE ────────────────────────────────────────────────

with left:
    st.subheader("AML alert intake")

    samples = _load_samples()
    sample_labels = ["— Pick a sample alert —"] + [s["label"] for s in samples]
    picked = st.selectbox("Try a sample alert", sample_labels, index=0)
    chosen = next((s for s in samples if s["label"] == picked), None)

    if chosen:
        st.info(f"**Expected outcome:** {chosen['expected_outcome']}")

    with st.form("intake", clear_on_submit=False):
        a = chosen["alert"] if chosen else {}
        alert_id = st.text_input("Alert ID", value=a.get("alert_id", ""))
        customer_id = st.text_input("Customer CIF", value=a.get("customer_id", ""))
        c1, c2 = st.columns(2)
        with c1:
            window_start = st.text_input("Window start (ISO date)",
                                         value=a.get("window_start", "2026-04-01"))
            priority = st.selectbox("Priority", ["low", "medium", "high"],
                                    index=["low", "medium", "high"].index(a.get("priority", "medium")))
        with c2:
            window_end = st.text_input("Window end (ISO date)",
                                       value=a.get("window_end", "2026-04-30"))
            analyst = st.text_input("Analyst", value=a.get("analyst_assigned", "L. Park, AML Investigations"))
        rules = st.text_input("Triggered rule IDs (comma-separated)",
                              value=", ".join(a.get("rule_ids", [])))
        description = st.text_area("Alert description", value=a.get("description", ""), height=140)

        submitted = st.form_submit_button("Launch investigation", use_container_width=True)

    if submitted:
        _reset()
        st.session_state.phase = "running"
        alert = AMLAlert(
            alert_id=alert_id,
            customer_id=customer_id,
            rule_ids=[r.strip() for r in rules.split(",") if r.strip()],
            description=description,
            window_start=window_start,
            window_end=window_end,
            analyst_assigned=analyst,
            priority=priority,
        )
        with st.spinner("Agent investigating (ReAct loop) and drafting (map-reduce)…"):
            _run({"alert": alert})
        st.rerun()

    # ── Decision summary + artifact downloads ──────────────────────────────
    state = st.session_state.state or {}
    if state:
        st.divider()
        st.markdown("**Decision summary**")
        if state.get("decision_rationale"):
            st.info(state["decision_rationale"])
        if state.get("final_message"):
            st.success(state["final_message"])

        if st.session_state.phase == "done":
            if state.get("fincen_narrative_text"):
                st.download_button(
                    "Download FinCEN-shaped narrative (.txt)",
                    data=state["fincen_narrative_text"],
                    file_name=f"SAR_{state.get('case_id','case')}_narrative.txt",
                    mime="text/plain",
                    use_container_width=True,
                )
            if state.get("case_file_docx"):
                st.download_button(
                    "Download internal case file (.docx)",
                    data=state["case_file_docx"],
                    file_name=f"SAR_{state.get('case_id','case')}_case_file.docx",
                    mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    use_container_width=True,
                )


# ─────────── INVESTIGATION / REASONING PANE ──────────────────────────────

with right:
    st.subheader("Investigation trace")

    state = st.session_state.state
    if not state:
        st.info("Submit an AML alert on the left to see the agent's investigation trace.")
    else:
        case_id = state.get("case_id", "—")
        st.caption(
            f"Case: `{case_id}`   ·   Thread: `{st.session_state.thread_id}`   ·   "
            f"Phase: `{st.session_state.phase}`"
        )

        # ── Pre-draft HITL ─────────────────────────────────────────────────
        if st.session_state.phase == "pre_review":
            route = state.get("decision_route", "review_first")
            st.warning(
                f"**Pre-draft analyst review required** — route: `{route}`. "
                f"Review the evidence bundle below and decide whether to "
                f"proceed with the narrative draft, edit, or close the case."
            )
            with st.expander("Pre-draft reviewer controls", expanded=True):
                decision = st.radio("Decision", ["approved", "edit", "rejected"],
                                    horizontal=True, key="pre_decision")
                notes = st.text_area("Reviewer notes (optional)", key="pre_notes")
                if st.button("Submit pre-draft decision", type="primary"):
                    with st.spinner("Resuming agent…"):
                        _resume({"pre_review": {"required": True, "decision": decision,
                                                "reviewer_notes": notes}})
                    st.rerun()

        # ── Final-approval HITL ────────────────────────────────────────────
        elif st.session_state.phase == "final_review":
            st.warning(
                "**Final analyst approval required** — citations verified, "
                "narrative + case file rendered. Review and approve before "
                "downloading. Submission to FinCEN is the analyst's manual step."
            )
            v = state.get("verifier", {})
            if v.get("passed"):
                st.success("✓ All narrative citations resolved against source records.")
            with st.expander("Final reviewer controls", expanded=True):
                decision = st.radio("Decision", ["approved", "edit", "rejected"],
                                    horizontal=True, key="final_decision")
                notes = st.text_area("Reviewer notes (optional)", key="final_notes")
                if st.button("Submit final decision", type="primary"):
                    with st.spinner("Finalizing…"):
                        _resume({"final_review": {"required": True, "decision": decision,
                                                  "reviewer_notes": notes}})
                    st.rerun()

        # ── Decision metrics ───────────────────────────────────────────────
        bundle = state.get("evidence_bundle")
        if bundle is not None:
            c1, c2, c3, c4 = st.columns(4)
            steps = len(state.get("react_actions", []))
            budget = state.get("react_budget", 6)
            top = None
            try:
                top = max(bundle.matched_typologies, key=lambda m: m.confidence, default=None)
            except Exception:
                pass
            c1.metric("Investigation steps", f"{steps} / {budget}")
            c2.metric("Top typology", top.typology_id if top else "—")
            c3.metric("Aggregate confidence",
                      f"{bundle.aggregate_confidence:.0%}" if bundle.matched_typologies else "—")
            c4.metric("Sanctions hits",
                      sum(1 for s in bundle.sanctions_results if s.matched))

        # ── ReAct trail ────────────────────────────────────────────────────
        actions = state.get("react_actions", [])
        if actions:
            st.markdown("#### ReAct investigation trail")
            for a in actions:
                with st.expander(
                    f"Step {a.get('step')}: `{a.get('tool')}` — \"{a.get('focus','')}\""
                ):
                    if a.get("rationale"):
                        st.caption(f"**Rationale:** {a['rationale']}")
                    st.markdown(f"**Finding:** {a.get('summary','')}")
                    if a.get("referenced_ids"):
                        st.caption(
                            "Referenced: " + ", ".join(f"`{r}`" for r in a["referenced_ids"][:10])
                        )

        # ── Matched typologies + evidence ──────────────────────────────────
        if bundle and bundle.matched_typologies:
            st.markdown("#### Matched typologies")
            rows = []
            for m in bundle.matched_typologies:
                rows.append({
                    "Typology": m.typology_id,
                    "Name": m.typology_name,
                    "Confidence": f"{m.confidence:.2f}",
                    "Matched indicators": ", ".join(m.matched_indicators) or "—",
                    "Supporting txns": ", ".join(m.supporting_txn_ids) or "—",
                })
            st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)

        # ── Drafted sections ───────────────────────────────────────────────
        narrative = state.get("narrative_draft")
        if narrative is not None:
            st.markdown("#### Drafted narrative sections")
            try:
                sections = narrative.sections
            except Exception:
                sections = []
            for s in sections:
                with st.expander(f"**{s.heading}** ({len(s.citations)} citations)"):
                    st.markdown(s.body)
                    if s.citations:
                        st.caption("**Citations**")
                        for c in s.citations:
                            st.markdown(
                                f"- `[{c.ref_id}]` ({c.kind}) — \"{c.quote[:120]}\" — *{c.relevance}*"
                            )

        # ── Verifier ───────────────────────────────────────────────────────
        v = state.get("verifier")
        if v:
            with st.expander(f"Citation verifier (cycle {v.get('cycle')})"):
                if v.get("passed"):
                    st.success("All citations resolved against source records.")
                else:
                    st.error(
                        f"{len(v.get('unsupported_citations', []))} unsupported citations"
                    )
                    for u in v.get("unsupported_citations", []):
                        st.write(
                            f"  • `{u.get('section_id')}` / `{u.get('ref_id')}` — "
                            f"{u.get('reason')}"
                        )

        # ── Audit trail ────────────────────────────────────────────────────
        with st.expander(f"Audit trail ({len(state.get('audit_trail', []))} events)"):
            for e in state.get("audit_trail", []):
                st.write(
                    f"`{e.get('ts','')[:19]}`  **{e.get('actor')}** → `{e.get('event')}`"
                )
                if e.get("details"):
                    st.json(e["details"], expanded=False)

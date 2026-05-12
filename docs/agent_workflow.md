# Agent Workflow — Node-by-Node Reference

Each section describes one node: what it reads, what it writes, what tools it calls, and what determines where the graph goes next.

## `intake_node`

**Reads:** `alert`

**Writes:** `case_id`, `react_step=0`, `react_budget`, audit entry

**Tools:** none — **LLM:** none

Generates a case ID (`SAR-YYYYMMDD-XXXXXX`), bootstraps the ReAct state fields. **Next:** `kyc_load`.

---

## `kyc_load_node`

**Reads:** `alert.customer_id`

**Writes:** `customer`, audit entry

**Tools:** `KYCClient.get` — **LLM:** none

Loads the customer's KYC profile. On not-found, records `kyc_not_found` error and the graph terminates without drafting. **Next:** `react_plan`.

---

## `react_plan_node`

**Reads:** `alert`, `customer`, `react_actions`, `react_step`, `react_budget`

**Writes:** `react_next_action`, audit entry

**Tools:** none — **LLM:** Claude with `ReActAction` Pydantic structured output

Decides the next action: one of `query_kyc`, `query_transactions`, `query_counterparty`, `query_prior_sars`, `search_typologies`, or `submit`. On budget exhaustion, forces a `submit` with empty typologies. On API failure, fails to a forced `submit`. **Next:** conditional via `route_react_next`.

---

## `react_execute_node`

**Reads:** `react_next_action`, `alert`, `customer`

**Writes:** appends a finding to `react_actions`, increments `react_step`, audit entry

**Tools:** dispatches to `KYCClient`, `TransactionClient`, `CounterpartyClient`, `PriorSARClient`, or `TypologyRetriever` based on the chosen action — **LLM:** none

Counterparty queries side-bag the sanctions result and adverse-media hits onto the finding so `react_synthesize` can roll them up later. **Next:** `react_plan` (loop).

---

## `react_synthesize_node`

**Reads:** `react_actions`, `react_next_action.submitted_*`

**Writes:** `evidence_bundle`, audit entry

**Tools:** none — **LLM:** none

Walks the trail, collects every sanctions hit and adverse-media hit, and validates the submitted typology matches into structured `TypologyMatch` objects. Produces the `EvidenceBundle` that drives the rest of the graph. **Next:** `decision_rationale`.

---

## `decision_rationale_node`

**Reads:** `evidence_bundle`, `alert`

**Writes:** `decision_rationale` (free text), `decision_route`, audit entry

**Tools:** none — **LLM:** Claude (free text, max_tokens 300) for the rationale summary; the route itself is `_decide_route(...)` Python

`_decide_route` is the deterministic policy:
- No matched typologies → `no_typology_match`
- Top typology in `HEIGHTENED_REVIEW_TYPOLOGIES` → `review_first`
- Top typology below `MIN_TYPOLOGY_CONFIDENCE` → `review_first`
- Otherwise → `draft`

**Next:** conditional via `route_decision`.

---

## `pre_draft_review_node`

**Reads:** `decision_route`

**Writes:** audit entry (node body doesn't execute until resumed — `interrupt_before` pauses upstream)

**Tools:** none — **LLM:** none

LangGraph's `interrupt_before=["pre_draft_review"]` pauses execution before this node. UI surfaces the EvidenceBundle and matched typologies; analyst submits a decision (`approved` / `edit` / `rejected`); graph resumes. **Next:** conditional via `route_post_pre_review`.

---

## `redraft_reset_node`

**Reads:** `verifier_cycle`

**Writes:** clears `drafted_sections`, audit entry

**Tools:** none — **LLM:** none

Defensive no-op node used as the entry point to the fan-out, both on first draft and on each redraft cycle. Centralizes the "before we dispatch drafters, reset relevant state" responsibility. **Next:** fans out to `draft_section × N` via `dispatch_drafters`.

---

## `dispatch_drafters` (conditional edge)

**Reads:** `evidence_bundle`, `alert`, `customer`, `verifier.unsupported_citations` (if any), `verifier_cycle`

**Writes:** Returns N `Send("draft_section", ...)` payloads for parallel execution

On a redraft cycle, the redraft hint listing previously-unsupported citations is included in each Send payload so every drafter sees the corrective guidance.

---

## `draft_section` (×N parallel)

**Reads:** `Send` payload: `{section_id, evidence_bundle, alert, customer, redraft_hint}`

**Writes:** appends one `NarrativeSection` to `drafted_sections` via `operator.add`, audit entry

**Tools:** none — **LLM:** Claude with `NarrativeSection` Pydantic structured output

Drafts one of the five FinCEN sections. Prompt enforces bracketed citations. On API failure, emits a placeholder section that the verifier will reject and trigger a redraft. **Next:** all converge on `reduce_sections`.

---

## `reduce_sections_node`

**Reads:** `drafted_sections`, `alert`, `evidence_bundle`

**Writes:** `narrative_draft` (full `SARNarrative`), audit entry

**Tools:** none — **LLM:** none

Orders the parallel sections into FinCEN canonical order. Picks the top-confidence typology for the narrative's `primary_typology` and `fincen_category` fields. **Next:** `verify_citations`.

---

## `verify_citations_node`

**Reads:** `narrative_draft`, `evidence_bundle`, `alert` (for the txn window)

**Writes:** `verifier: {passed, unsupported_citations, cycle}`, increments `verifier_cycle`, audit entry

**Tools:** `TransactionClient.list` to rebuild the txn index — **LLM:** none

Calls `verifier.verify_narrative` which walks every citation in every section and routes by `kind` to the appropriate check. **Next:** conditional via `_verifier_router`:
- `passed=True` → `render_narrative`
- `verifier_cycle >= MAX_VERIFIER_CYCLES` → `pre_draft_review` (fallback)
- Otherwise → `redraft_reset` (loop)

---

## `render_narrative_node`

**Reads:** `narrative_draft`

**Writes:** `fincen_narrative_text` (plain text), `case_file_docx` (bytes), audit entry

**Tools:** `narrative_writer.render_fincen_narrative`, `narrative_writer.render_case_file` — **LLM:** none

Produces both output formats from the verified `SARNarrative`. **Next:** `final_approval`.

---

## `final_approval_node`

**Reads:** all state

**Writes:** audit entry (node body doesn't execute until resumed)

**Tools:** none — **LLM:** none

Mandatory `interrupt_before` HITL gate. Surfaces the rendered artifacts in the UI; analyst decides; graph resumes. **Next:** `finalize`.

---

## `finalize_node`

**Reads:** `narrative_draft`, `fincen_narrative_text`, `case_id`

**Writes:** `final_message`, audit entry

**Tools:** none — **LLM:** none

Composes the user-facing summary. Reminds the analyst that the agent does NOT auto-file — submission is their manual step. **Next:** `END`.

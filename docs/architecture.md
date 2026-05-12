# Architecture

This doc expands on the architectural choices summarized in the README and is intended for engineers evaluating the project for adaptation, audit, or extension.

## Design Goals

1. **The agent never auto-files to FinCEN.** The deliverable is a downloadable plain-text narrative + `.docx` for the analyst to submit themselves via the BSA E-File portal. Non-negotiable in a regulated domain.
2. **Fabricated citations are structurally hard.** Every bracketed reference in the narrative must resolve back to a real source record. A prompt regression cannot bypass this.
3. **Policy decisions are deterministic.** The route between "ready to draft" and "BSA-officer review first" is a few lines of Python, not an LLM judgment call.
4. **GLBA NPI is reduced to its minimum-necessary form everywhere it crosses a trust boundary.** Logs, UI traces, and LLM prompts all flow through the financial-PII redactor.
5. **The mocked services have realistic interfaces.** Each tool client maps onto the shape of the real backend it stands in for (Hogan / Fiserv DNA / Refinitiv / etc.).

## Layered View

```
┌──────────────────────────────────────────────────────────────────┐
│  Presentation                                                    │
│  ─ Streamlit (alert intake + reasoning trace + dual HITL panels) │
├──────────────────────────────────────────────────────────────────┤
│  Orchestration                                                   │
│  ─ LangGraph: typed state, ReAct loop, Send fan-out, conditional │
│    edges, cyclical verifier, two HITL interrupts                 │
├──────────────────────────────────────────────────────────────────┤
│  Reasoning                                                       │
│  ─ ReAct planner (LLM, Pydantic ReActAction)                     │
│  ─ Decision-rationale writer (LLM, free text)                    │
│  ─ Section drafter × N (LLM, Pydantic NarrativeSection)          │
├──────────────────────────────────────────────────────────────────┤
│  Policy & Verification (deterministic)                           │
│  ─ Decision gate (_decide_route)                                 │
│  ─ Citation verifier (substring + 80% word overlap)              │
│  ─ Heightened-review typology list                               │
│  ─ GLBA NPI redactor                                             │
├──────────────────────────────────────────────────────────────────┤
│  Integration façades                                             │
│  ─ KYCClient → customer master (Hogan / Fiserv DNA / etc.)       │
│  ─ TransactionClient → txn warehouse / monitoring system         │
│  ─ CounterpartyClient → Refinitiv WC / Dow Jones / Bridger       │
│  ─ PriorSARClient → BSA case management                          │
│  ─ TypologyRetriever → Chroma RAG over typology library          │
│  ─ NarrativeWriter → plain-text BSA E-File + python-docx         │
│  ─ AuditLog → JSONL → SIEM / WORM storage                        │
└──────────────────────────────────────────────────────────────────┘
```

## Two-Phase Architecture

The graph has two logically distinct phases. They use different agentic patterns deliberately.

### Phase 1 — Investigation (ReAct iterative)

The agent doesn't know in advance what evidence it will need. Some alerts demand a sanctions screen first; others need a transaction pull; others trigger a typology lookup. A ReAct loop lets the agent decide each step based on what it has already learned.

Implementation is a manual loop (not the LangGraph prebuilt `create_react_agent`) so every plan decision is visible in the operator UI's trail. Each turn:

1. `react_plan` emits one `ReActAction` via Pydantic structured output — either a tool to call (with a focus phrase) or a terminal `submit` with the typology matches.
2. The conditional edge `route_react_next` reads `react_next_action.action` and routes to either `react_execute` (loop back) or `react_synthesize` (exit).
3. `react_execute` runs the chosen tool, appends a finding to the trail, increments `react_step`.
4. On `submit`, `react_synthesize` assembles the accumulated findings into a single `EvidenceBundle`.

Bounded by `react_budget` (default 6). On budget exhaustion the planner is forced to submit on best-available evidence.

### Phase 2 — Narrative drafting (map-reduce + verifier loop)

Once the EvidenceBundle is assembled, the FinCEN narrative is a structured artifact with five known sections (introduction, subjects, suspicious_activity, investigation_summary, conclusion). Drafting them in parallel via `Send()` is dramatically faster than sequential, and each section can be redrafted independently if the verifier rejects it.

Implementation:

1. `dispatch_drafters` returns `[Send("draft_section", ...) for each section]`.
2. Each `draft_section` runs concurrently, producing a `NarrativeSection` with bracketed citations.
3. `reduce_sections` orders the parallel results into a single `SARNarrative`.
4. `verify_citations` walks every citation against the EvidenceBundle and the txn index.
5. On failure, the conditional edge routes back through `redraft_reset` and `dispatch_drafters`, with a corrective hint added to the prompt.
6. Bounded by `MAX_VERIFIER_CYCLES`. Exceeded budget routes to analyst review with the failure log surfaced.

## Two-Layer Citation Defense

Like the PA agent, the most dangerous failure mode is LLM-fabricated evidence — citing a transaction the customer never made or a sanctions hit that doesn't exist. Two defensive layers:

**Layer 1: Prompt discipline.** The drafter prompt enumerates the bracketed citation kinds (`[txn_id]`, `[sanctions:Name]`, `[adverse_media:...]`, `[INDICATOR-ID]`) and explicitly instructs the LLM to omit citations rather than invent them.

**Layer 2: Deterministic verifier.** Every citation runs through `verify_citation` which routes by `kind` and confirms:
- For transactions: the `txn_id` exists in the windowed transaction index AND the cited quote appears (substring match, or 80%+ of substantive words present) in the transaction's text representation.
- For sanctions: a SanctionsScreenResult with the matching `queried_name` exists AND the quote appears in its serialized form.
- For adverse media: at least one AdverseMediaHit's headline/source matches the quote.
- For typology indicators: the indicator ID is in the matched typologies' `matched_indicators` list.

If any citation fails, the section is flagged unsupported and the agent redrafts.

## Decision Gate

`_decide_route` is the policy enforcement point:

- No matched typologies → `no_typology_match` (graph terminates; no SAR drafted).
- Top typology in `HEIGHTENED_REVIEW_TYPOLOGIES` → `review_first`, regardless of confidence.
- Top typology below `MIN_TYPOLOGY_CONFIDENCE` (0.65) → `review_first`.
- Otherwise → `draft`.

All deterministic Python. Adjustments require a code review, not a prompt change.

## State Model

`AgentState` is a `TypedDict` with Pydantic models embedded as field types. The `react_actions` list uses `Annotated[list[dict], operator.add]` so the ReAct execute node can append findings without lock contention. The `drafted_sections` field uses the same pattern for the parallel section drafters.

Heavy objects (the Chroma typology retriever) stay in module-level singletons, never in state, so checkpointer serialization stays cheap.

## HITL Implementation

Two `interrupt_before` configurations:

- `pre_draft_review` — triggered by the decision gate when the route is `review_first` (low confidence, heightened-review typology, or verifier-budget exhausted).
- `final_approval` — mandatory on every successful run before downloads unlock.

The UI inspects `graph.get_state(config).next` to surface the pause, collects the analyst's decision, writes it into state via `graph.update_state`, and resumes with `graph.invoke(None, config)`.

In production, replace `MemorySaver` with a persistent checkpointer (Postgres, Redis) so paused cases survive process restarts.

## Customer Isolation

Every tool client takes a `customer_id` and scopes its result to that customer. The agent never has access to cross-customer aggregates within a session — minimum-necessary at the retrieval layer.

A future "ring detection" supervisor (multiple customers correlated) would be a separate agent layered on top of this one, with its own access controls.

## Failure Modes & Fallbacks

| Failure | Behavior |
|---|---|
| Anthropic API error in `react_plan` | Force `submit` action with empty typology matches; route through synthesize → decision_rationale → likely `no_typology_match` |
| Anthropic API error in `react_execute` | Tool wrapper catches and emits a "Tool error: ..." finding; loop continues |
| Anthropic API error in `decision_rationale` | Falls back to a deterministic confidence-only summary |
| Anthropic API error in `draft_section` | Falls back to a placeholder section noting the failure; verifier will reject; redraft cycle re-attempts |
| Verifier rejects every redraft | Routes to `pre_draft_review` with the failure log; analyst adjudicates |
| `customer_id` not found | `kyc_load_node` records `kyc_not_found` error; graph terminates early |
| Verifier finds no citations to verify | Auto-passes (defensive — but Streamlit surfaces the suspicious "0 citations" state) |

## Observability

Every node emits a JSONL audit row via `tools/audit_log.py`. Entries have a stable `{case_id, ts, actor, event, details}` shape; `details` is NPI-redacted before persistence. This is the audit artifact a BSA examiner would expect to see during a sample SAR review.

LangSmith tracing is supported but **disabled by default**. Do not enable on real customer NPI without confirming your LangSmith plan covers the captured telemetry.

## What This Is Not

- **Not a SAR filing system.** The deliverable is a downloadable narrative + `.docx`. Submission to FinCEN is the analyst's manual step in the BSA E-File portal.
- **Not a substitute for BSA officer judgment.** Heightened-review categories pause for analyst review. The final approval HITL is mandatory and ungated.
- **Not a real transaction-monitoring system.** The alert intake assumes the alert already exists from an upstream monitoring platform.
- **Not a cross-customer ring detector.** Each case is scoped to one customer per minimum-necessary.
- **Not BSA-compliant out of the box.** The architecture supports compliant deployment; the actual compliance work (BAAs with model providers, encryption at rest, signed audit logs, examiner-defensible documentation) is the deployer's responsibility.

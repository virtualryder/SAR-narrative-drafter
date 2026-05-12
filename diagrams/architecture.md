# Architecture Diagrams

## Agent graph (Mermaid)

```mermaid
flowchart TD
    START([AML alert filed]) --> intake[intake_node<br/>case_id, audit]
    intake --> kyc[kyc_load_node<br/>load customer CIF]

    kyc --> plan[react_plan<br/>LLM picks next action]
    plan -->|tool| exec[react_execute<br/>run chosen tool, append finding]
    exec --> plan

    plan -->|submit| synth[react_synthesize<br/>assemble EvidenceBundle]
    synth --> rationale[decision_rationale<br/>LLM summary + Python _decide_route]

    rationale -->|draft| reset[redraft_reset<br/>clear drafted_sections]
    rationale -->|review_first / no_match| prereview{{pre_draft_review<br/>INTERRUPT}}
    prereview -->|approved / edit| reset
    prereview -->|rejected| finalize[finalize_node]

    reset -- Send fan-out --> drafters[draft_section × N<br/>parallel LLM drafters]
    drafters --> reduce[reduce_sections<br/>assemble SARNarrative]

    reduce --> verify[verify_citations<br/>DETERMINISTIC]
    verify -->|all supported| render[render_narrative<br/>plain-text + .docx]
    verify -->|cycle < MAX, redraft| reset
    verify -->|cycle ≥ MAX, fallback| prereview

    render --> final{{final_approval<br/>INTERRUPT — mandatory}}
    final --> finalize
    finalize --> END_F([END — analyst downloads + submits via BSA E-File])

    classDef llm fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
    classDef tool fill:#dcfce7,stroke:#16a34a,color:#14532d
    classDef terminal fill:#fef3c7,stroke:#d97706,color:#78350f
    classDef interrupt fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
    classDef determ fill:#e0e7ff,stroke:#4338ca,color:#312e81

    class plan,rationale,drafters llm
    class kyc,exec,synth,reduce,render,finalize tool
    class verify,reset determ
    class prereview,final interrupt
    class END_F terminal
```

## Layered system view

```mermaid
flowchart TB
    subgraph Presentation
        UI[Streamlit UI<br/>alert intake + investigation trace + dual HITL panels + downloads]
    end

    subgraph Orchestration
        LG[LangGraph<br/>typed state, ReAct loop, Send fan-out, checkpointer, interrupts]
    end

    subgraph Reasoning
        PLAN[ReAct planner — Claude + Pydantic ReActAction]
        DRAFT[Section drafter × N — Claude + Pydantic NarrativeSection]
        RAT[Decision-rationale writer — Claude]
    end

    subgraph Policy & Verification
        GATE[Decision gate _decide_route]
        VER[Citation verifier — deterministic]
        PHI[GLBA NPI redactor]
        TYP[Heightened-review typology list]
    end

    subgraph Integration
        KYC[KYCClient — customer master]
        TXN[TransactionClient — txn warehouse]
        CPT[CounterpartyClient — sanctions + adverse media]
        PSAR[PriorSARClient — BSA case management]
        TY[TypologyRetriever — Chroma RAG]
        WRT[NarrativeWriter — FinCEN text + .docx]
        AUD[AuditLog — JSONL → SIEM]
    end

    UI <--> LG
    LG --> PLAN
    LG --> RAT
    LG --> DRAFT
    LG --> GATE
    LG --> VER
    LG --> PHI
    LG --> TYP
    LG --> KYC
    LG --> TXN
    LG --> CPT
    LG --> PSAR
    LG --> TY
    LG --> WRT
    LG --> AUD
```

## Sequence — happy-path structuring scenario

```mermaid
sequenceDiagram
    autonumber
    actor Analyst
    participant UI as Streamlit
    participant G as LangGraph
    participant LLM as Claude
    participant DB as Tool clients
    participant Verifier

    Analyst->>UI: Submit alert (structuring)
    UI->>G: invoke(alert)
    G->>G: intake → kyc_load
    DB-->>G: customer profile
    loop ReAct (≤ MAX_REACT_BUDGET turns)
        G->>LLM: plan next action
        LLM-->>G: query_transactions / query_counterparty / submit
        opt non-submit
            G->>DB: tool call
            DB-->>G: finding
        end
    end
    G->>G: react_synthesize → EvidenceBundle
    G->>LLM: decision_rationale
    LLM-->>G: short summary
    Note over G: _decide_route → "draft"
    par parallel — one per section
        G->>LLM: draft introduction
        LLM-->>G: NarrativeSection
    and
        G->>LLM: draft subjects
        LLM-->>G: NarrativeSection
    and
        G->>LLM: draft suspicious_activity
        LLM-->>G: NarrativeSection
    and
        G->>LLM: draft investigation_summary
        LLM-->>G: NarrativeSection
    and
        G->>LLM: draft conclusion
        LLM-->>G: NarrativeSection
    end
    G->>G: reduce_sections → SARNarrative
    G->>Verifier: verify_citations
    Verifier-->>G: passed=True
    G->>G: render_narrative (FinCEN text + .docx)
    G-->>UI: paused at final_approval
    UI-->>Analyst: review + approve
    Analyst->>UI: approved
    UI->>G: resume(final_review={decision: approved})
    G-->>UI: finalize → final_message
    UI-->>Analyst: download narrative + .docx
```

## Sequence — verifier rejects a fabricated citation

```mermaid
sequenceDiagram
    autonumber
    participant G as LangGraph
    participant LLM as Claude
    participant Verifier

    G->>LLM: draft suspicious_activity
    LLM-->>G: NarrativeSection citing [T-2026-100245] "wire $50K to Cyprus"
    G->>Verifier: verify
    Verifier-->>G: passed=False — T-2026-100245 is a cash_deposit, not a wire
    Note over G: cycle=1 < MAX_VERIFIER_CYCLES
    G->>G: redraft_reset → re-dispatch drafters with hint
    G->>LLM: draft suspicious_activity (with corrective hint)
    LLM-->>G: NarrativeSection with corrected citation
    G->>Verifier: verify
    Verifier-->>G: passed=True
    G->>G: render
```

## Sequence — heightened-review typology pauses for analyst

```mermaid
sequenceDiagram
    autonumber
    actor Analyst
    participant UI as Streamlit
    participant G as LangGraph

    Analyst->>UI: Submit elder-exploitation alert
    UI->>G: invoke
    G->>G: intake → kyc_load → ReAct loop → react_synthesize
    Note over G: Top typology = ELDER_FINANCIAL_EXPLOITATION
    Note over G: _decide_route → "review_first" (heightened category)
    G-->>UI: paused at pre_draft_review
    UI-->>Analyst: surface EvidenceBundle + typology match
    Analyst->>UI: rejected (insufficient evidence)
    UI->>G: resume(pre_review={decision: rejected})
    G->>G: finalize
    G-->>UI: final_message: "Case closed before draft"
```

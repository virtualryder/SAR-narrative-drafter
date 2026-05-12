# SAR Narrative Drafter

**A production-shaped AI agent that takes a Tier-1 AML alert, runs a ReAct iterative investigation across transactions, KYC, sanctions screens, adverse media, prior SARs, and the AML typology library, drafts a FinCEN-shaped Suspicious Activity Report narrative with verified citations, and gates everything behind two mandatory human approvals before the analyst downloads the artifacts and submits them via the BSA E-File portal themselves.**

Built with LangGraph, Anthropic Claude, and Streamlit. Deployable locally in minutes or to Railway with a `Dockerfile` and `railway.toml` that are already included.

---

## The Problem This Solves

Suspicious Activity Reports are the front-line regulatory artifact for financial-crime detection in the United States. Banks, broker-dealers, money services businesses, and casinos must file a SAR with FinCEN within 30 days of detecting potentially suspicious activity. The structured fields of the SAR are easy; the **narrative** is hard. FinCEN's guidance is explicit: the narrative must answer the "5 W's plus how" — who, what, when, where, why, and how — in chronological order, citing specific transactions with amounts, dates, accounts, and counterparties, and explaining the institution's investigative steps and why the activity is believed suspicious.

A typical Tier-1 AML analyst handles dozens of alerts a week. The work splits roughly into:

1. **Triage** — clear obvious false positives (most of them).
2. **Investigate** — for the non-false-positives, pull customer KYC, transaction history in the window, screen counterparties against OFAC and PEP lists, check adverse media, check prior SARs, identify which AML typology fits.
3. **Draft** — write the narrative citing the specific evidence found, formatted to FinCEN expectations.
4. **Review and file** — supervisor sign-off, then submit via the BSA E-File portal.

**The bottleneck is steps 2 and 3.** Industry studies routinely report that analysts spend hours per SAR on documentation, and the most common reason a SAR is sent back by a BSA officer or pulled in an examiner audit isn't a wrong conclusion — it's a vague or unsupported narrative. Specific transactions weren't cited; the typology indicators weren't named; the investigative steps weren't documented.

This is exactly the kind of structured-evidence-to-structured-document workflow an agent does well — *if* the citations resolve back to real records and the institution retains full human authority over the filing decision.

---

## Why This Was Built

This project demonstrates what a **responsible** AI agent for a regulated financial-crime workflow looks like. The goal is not to automate the filing decision — that responsibility sits with the BSA officer and the institution. The goal is to eliminate the evidence-assembly and document-drafting toil between "an alert fired" and "a complete, citation-verified narrative is ready for the analyst to review."

Several deliberate design choices that matter in this regulated domain:

- **The LLM extracts and drafts. Python decides.** The route between "ready to draft" and "BSA-officer review first" is deterministic code over a structured evidence bundle — not an LLM judgment call.
- **Citations are verified deterministically.** Every `[txn_id]`, `[sanctions:...]`, `[adverse_media:...]`, and `[indicator_id]` reference in the narrative must resolve back to a real record. Fabricated evidence is caught and the agent redrafts (bounded).
- **No auto-filing to FinCEN.** The output is a plain-text narrative ready to paste into the BSA E-File portal and a `.docx` case file for internal records. The analyst submits via the portal themselves.
- **Two mandatory analyst approvals.** Pre-draft review fires when evidence is borderline; final approval is required on every successful run before downloads unlock.
- **Heightened-review typology list.** Elder financial exploitation, human trafficking, terror financing, and child exploitation always require analyst pre-review regardless of evidence strength.
- **GLBA NPI stays out of logs.** Names, full account numbers, tax IDs, addresses, and exact dates are dropped or year-only-redacted before anything is persisted to the audit trail.

---

## What This Demonstrates

| Capability | Implementation |
|---|---|
| ReAct iterative investigation | Plan → execute → plan loop with structured Pydantic action decisions and bounded budget (composes the IR agent pattern) |
| Map-reduce narrative drafting | LangGraph `Send()` fans out one drafter per FinCEN section, reducer assembles the SARNarrative (composes the PA agent pattern) |
| Deterministic citation verifier | Every bracketed reference must resolve to a real txn / sanctions / media / indicator record; loose 80%-word tolerance |
| Bounded redraft cycle | Verifier failure routes back to a redraft with corrective hints, bounded by `MAX_VERIFIER_CYCLES` |
| Dual HITL interrupts | Pre-draft analyst review for borderline cases; mandatory final approval on every successful run |
| Heightened-review categories | Elder exploitation / human trafficking / terror financing always pause for analyst review |
| GLBA-shaped redaction | Field-drop + pattern redaction for names, account numbers, EINs, SSNs, addresses, dates collapsed to year |
| Production submission artifacts | Plain-text FinCEN narrative (for BSA E-File paste) + polished `.docx` case file (for internal records) |
| Defensive failure modes | Tool errors degrade to "tool failed" findings; LLM failures fall back to deterministic templates |
| Deployable | Multi-stage Dockerfile, Railway `railway.toml`, ONNX embedding model pre-warmed at build time |

---

## Architecture Overview

```
┌──────────────────────────────────────────────────────────────────────────┐
│                  SAR Narrative Drafter — LangGraph                       │
├──────────────────────────────────────────────────────────────────────────┤
│                                                                          │
│   intake                                                                 │
│      │                                                                   │
│      ▼                                                                   │
│   kyc_load (deterministic — load customer CIF)                           │
│      │                                                                   │
│      ▼                                                                   │
│   react_plan ◄──────────────────────────────┐                           │
│      │  (LLM picks next tool via Pydantic)  │                           │
│      ▼ conditional (route_react_next)       │                           │
│      ├── tool → react_execute ──────────────┘  (loop, ≤ MAX_REACT_BUDGET)│
│      └── submit → react_synthesize                                       │
│                       │                                                  │
│                       ▼                                                  │
│              decision_rationale                                          │
│                       │                                                  │
│                       │ conditional (_decide_route)                      │
│                       ├──► draft path                                    │
│                       ├──► review_first → pre_draft_review (INTERRUPT)   │
│                       └──► no_typology_match → finalize → END            │
│                                                                          │
│   ┌─────────────────────────────────────────────────────────────┐       │
│   │  Map-reduce drafting + verifier loop                        │       │
│   │                                                             │       │
│   │  dispatch_drafters → Send(N) → draft_section × N (parallel) │       │
│   │       │                                                     │       │
│   │       ▼                                                     │       │
│   │  reduce_sections → verify_citations                         │       │
│   │       │                                                     │       │
│   │       │ conditional (_verifier_router)                      │       │
│   │       ├──► render_narrative                                 │       │
│   │       ├──► redraft (cycle, bounded)                         │       │
│   │       └──► fallback_review → pre_draft_review               │       │
│   └─────────────────────────────────────────────────────────────┘       │
│                       │                                                  │
│                       ▼                                                  │
│              render_narrative (FinCEN text + .docx case file)            │
│                       │                                                  │
│                       ▼                                                  │
│              final_approval (INTERRUPT — mandatory on every case)        │
│                       │                                                  │
│                       ▼                                                  │
│              finalize → END (analyst downloads; never auto-files)        │
│                                                                          │
└──────────────────────────────────────────────────────────────────────────┘
```

A Mermaid version of this flow lives in [`diagrams/architecture.md`](./diagrams/architecture.md).

### Key design decisions

**Two distinct agentic patterns, one graph.** Phase 1 is iterative ReAct investigation (the same pattern as the incident-response agent's ReAct mode). Phase 2 is map-reduce narrative drafting with a verifier loop (the same pattern as the prior-authorization agent). The combination matters: the investigation phase is exploratory and the agent decides what to investigate next; the drafting phase is structured because the output schema (FinCEN sections) is known.

**Citations as the integrity contract.** Every claim in the narrative is a bracketed reference: `[T-2026-100245]` for a transaction, `[sanctions:Helia Holdings Ltd]` for a sanctions screen result, `[adverse_media:...]` for a media hit, `[STRUCT-IND-01]` for a typology indicator. The verifier walks every citation and confirms it resolves back to a real record. Without this, an LLM that confidently cites a transaction amount the customer never made is a regulatory disaster.

**Decision routing is deterministic Python.** Whether a case goes straight to drafting or pauses for analyst review depends on three checks in `_decide_route`: (a) is there at least one matched typology, (b) does the top typology meet `MIN_TYPOLOGY_CONFIDENCE`, and (c) is the matched typology in the `HEIGHTENED_REVIEW_TYPOLOGIES` set. None of these are LLM calls. An examiner asking "what makes this case auto-draftable" gets a code answer, not a prompt answer.

**Structured output everywhere.** Every LLM call binds to a Pydantic schema via `.with_structured_output(...)`: `ReActAction` for the planner, `NarrativeSection` for the drafter. The LLM never returns free text that downstream code has to parse.

---

## Technology Stack

- **Python 3.11+**
- **LangGraph** — graph orchestration with `Send()` for parallel fan-out, MemorySaver checkpointing, HITL interrupts
- **LangChain** — structured output binding
- **Anthropic Claude** (`langchain-anthropic`) — primary LLM
- **Pydantic** — schemas for every LLM call's output
- **Chroma** (`chromadb`) — typology RAG corpus, ONNX MiniLM embedder (offline-capable)
- **python-docx** — internal case-file rendering
- **Streamlit** — analyst UI with dual HITL panels and download buttons
- **pytest** — unit + integration coverage
- **python-dotenv** — env config

---

## Installation

```bash
# 1. Clone the repo
git clone https://github.com/virtualryder/SAR-narrative-drafter.git
cd SAR-narrative-drafter

# 2. Create and activate a virtual environment
python -m venv .venv

source .venv/bin/activate          # macOS / Linux
.venv\Scripts\activate             # Windows (Command Prompt)
.venv\Scripts\Activate.ps1         # Windows (PowerShell)

# 3. Install dependencies
pip install -r requirements.txt

# 4. Set your API key
cp .env.example .env
# Open .env and set ANTHROPIC_API_KEY=sk-ant-...
```

> **No API key yet?** The deterministic test suites run without one:
> ```bash
> pytest tests/test_financial_pii.py tests/test_verifier.py tests/test_models.py tests/test_routers.py -v
> ```

## Deploy to Railway

The project ships with a multi-stage `Dockerfile` and `railway.toml`, same pattern as the other agents in the portfolio:

1. Push to a GitHub repo (e.g., `sar-narrative-drafter`).
2. In [Railway](https://railway.app/new), choose **Deploy from GitHub repo**.
3. Railway detects `railway.toml`, builds with the `Dockerfile`, and starts the container. The healthcheck targets Streamlit's `/_stcore/health`.
4. In the service's **Variables** tab, set:
   - `ANTHROPIC_API_KEY` — required
   - `INSTITUTION_*` env vars to override the demo filing-institution identity
   - (optional) `LANGSMITH_*` for tracing — **do not enable on real customer NPI** without confirming your LangSmith plan
5. In **Settings → Volumes**, create a 1 GB volume mounted at `/data`. The Dockerfile sets `AUDIT_LOG_DIR=/data/audit` so the JSONL audit log (BSA five-year-retention record) survives redeploys.
6. Every push to the connected branch redeploys.

### Running the container locally

```bash
docker build -t sar-drafter .

docker run --rm -p 8501:8501 \
  -e ANTHROPIC_API_KEY=$ANTHROPIC_API_KEY \
  -v $(pwd)/data/audit:/data/audit \
  sar-drafter
```

---

## Running

### Streamlit demo

```bash
streamlit run app.py
```

Use the **"Try a sample alert"** dropdown for three pre-built scenarios.

### Tests

```bash
# Deterministic suites — no API key needed
pytest tests/test_financial_pii.py tests/test_verifier.py tests/test_models.py tests/test_routers.py -v

# End-to-end (requires ANTHROPIC_API_KEY)
pytest tests/test_graph.py -v
```

---

## Example Workflows

The Streamlit demo's "Pick a sample" dropdown loads three scenarios covering the most common SAR-fileable typologies:

| Sample | What it demonstrates |
|---|---|
| Structuring / CTR evasion | Nine sub-$10K cash deposits across three branches in seven business days for a W-2 customer. Strong STRUCTURING match (≥85% confidence); decision route is "draft"; agent fans out 5 section drafters, all citations verify, lands at final approval. |
| Suspicious wires to high-risk jurisdiction | Three round-dollar outbound wires totaling $225K to a Cyprus shell company with an adverse-media hit (OCCRP). Strong WIRE_HIGH_RISK_JURISDICTION match; sanctions screen + adverse-media populated; agent cites the wires, the screen result, and the media hit. |
| Trade-based money laundering | Multiple third-party payers fund a single invoice; outbound supplier wire is 10× the bill-of-lading declared value; counterparty has adverse media for invoice-mismatch laundering. Strong TBML match; agent cites the BOL declared value, each inbound wire, the outbound wire, and the media hit. |

---

## Security Considerations

SAR investigation handles GLBA nonpublic personal information (NPI), counterparty identifiers, and the institution's BSA program internals. The architecture choices below mitigate the principal failure modes.

**Least-privilege LLM scope.** The LLM picks tools, drafts text, and synthesizes evidence. It never directly queries customer master, transaction warehouses, or sanctions vendors — those calls run from Python with credentials never exposed to a prompt.

**Deterministic citation verifier.** Every `[ref_id]` in the narrative must resolve back to a real source record. The verifier rejects fabricated transaction IDs, fabricated sanctions hits, fabricated indicator references, and quotes that don't appear in source text. Without this layer, a confidently wrong narrative could land in front of a BSA examiner.

**GLBA NPI redaction.** The audit log flows through `src/utils/financial_pii.py` first, which drops names, tax IDs (SSN + EIN), addresses, full account numbers, IBANs, BICs, phones, emails, and collapses dates to year-only. Pseudonymous internal identifiers (`CIF-700001`, `T-2026-100245`, `ALERT-2026-04812`) are kept so audit entries are correlatable.

**Two mandatory analyst gates.**
- *Pre-draft review*: triggered automatically when the decision gate doesn't return "draft" — low confidence, heightened-review category, or verifier-budget exhaustion.
- *Final approval*: required on every successful run before the FinCEN narrative and the `.docx` case file download. The graph cannot exit `final_approval` without an explicit decision.

**Customer isolation.** Each tool call is scoped to one customer ID. The agent never has access to cross-customer aggregates within a session.

**Never auto-files to FinCEN.** The output is a downloadable plain-text narrative + `.docx`. The analyst pastes into the BSA E-File portal and submits there. The agent removes the documentation-mapping toil, not the institution's authority.

**Bounded verifier loop.** `MAX_VERIFIER_CYCLES` caps the redraft cycle. If the LLM cannot produce a draft with supported citations within the budget, the case routes to analyst review with the failure log surfaced.

**Disclaimer.** Typology cards, fixture customers, transactions, and counterparty intel are all fictional. No real customer NPI is present.

---

## Customizing for Your Environment

**Wire in real data sources.** Each tool client (`KYCClient`, `TransactionClient`, `CounterpartyClient`, `PriorSARClient`) is a clean Python class with a method signature that maps onto a real backend: customer master systems (Hogan, Fiserv DNA, Jack Henry SilverLake), transaction warehouses, sanctions vendors (Refinitiv World-Check, Dow Jones Risk, LexisNexis Bridger), and BSA case management systems. Replace the JSON-fixture reads with API calls; the agent code doesn't change.

**Extend the typology library.** Drop additional `*.md` files into `data/typologies/`. The Chroma retriever picks them up at startup. Each file should declare a `**Typology ID:**` line so the retriever can extract its canonical ID.

**Tune the decision gate.** `_decide_route` in `src/agent/nodes.py` is a few lines of Python. Adjust `MIN_TYPOLOGY_CONFIDENCE`, `HEIGHTENED_REVIEW_TYPOLOGIES`, or add jurisdiction-specific overlays there.

**Switch LLM providers.** Replace `ChatAnthropic` with `ChatOpenAI` or `ChatBedrock`. The structured-output binding works identically. For institutions standardized on Bedrock for HIPAA/PCI-adjacent workloads, Bedrock + AWS BAA is the natural choice.

**Add output formats.** A second renderer alongside `narrative_writer.py` could emit JSON matching FinCEN's BSA E-File API schema directly.

---

## Future Enhancements

The current build is a working portfolio-quality system. Reasonable production extensions:

- **Direct BSA E-File integration.** Today the analyst pastes the narrative; a future version could call the FinCEN secure submission API (still with human-press-the-button as the final step).
- **Continuous monitoring of high-risk customers.** Schedule the agent to re-run for high-risk-rated customers on a cadence; flag changes that warrant a SAR amendment.
- **Cross-customer linkage detection.** Currently the agent is scoped to one customer per case (minimum-necessary). A separate supervisor agent could correlate alert patterns across customers (e.g., a smurfing ring) and surface candidate consolidated investigations.
- **30-day clock dashboard.** Surface the regulatory 30-day filing deadline countdown on the operator pane, with escalation at 7 days remaining.
- **Multi-jurisdiction overlays.** Add NYDFS Part 504 considerations, EU AMLD requirements, FATF mutual-evaluation flags.
- **Continuous Model Risk Management evidence package.** Generate SR 11-7-style model documentation as the agent runs, so BSA model risk officers have the artifacts they need at examination time.

---

## Repository Structure

```
04-sar-narrative-drafter/
├── README.md
├── requirements.txt
├── .env.example
├── .gitignore
├── Dockerfile                          # Multi-stage prod image, non-root
├── .dockerignore
├── railway.toml                        # Railway IaC: Docker build + healthcheck
├── .streamlit/config.toml              # Streamlit server settings
├── app.py                              # Streamlit two-pane demo
├── src/
│   ├── config.py
│   ├── agent/
│   │   ├── state.py                    # Typed state with ReAct + map-reduce fields
│   │   ├── nodes.py                    # All node functions; ReAct + map-reduce + routers
│   │   ├── graph.py                    # Graph wiring + interrupts
│   │   ├── verifier.py                 # Deterministic citation verifier
│   │   └── prompts.py
│   ├── tools/
│   │   ├── data_queries.py             # KYC / transactions / counterparty / prior SAR clients
│   │   ├── typology_retriever.py       # Chroma RAG over AML typologies
│   │   ├── narrative_writer.py         # FinCEN plain-text + python-docx case file
│   │   └── audit_log.py                # PII-redacted JSONL
│   ├── models/
│   │   ├── alert.py
│   │   ├── customer.py
│   │   ├── transaction.py
│   │   ├── typology.py
│   │   ├── evidence.py
│   │   └── narrative.py
│   └── utils/
│       └── financial_pii.py            # GLBA NPI redaction
├── data/
│   ├── customers/                      # 3 synthetic KYC profiles
│   ├── transactions/                   # 3 transaction histories
│   ├── typologies/                     # 3 AML typology cards
│   ├── counterparties/                 # Mocked sanctions + adverse-media intel
│   └── sample_alerts/
├── tests/
│   ├── test_financial_pii.py
│   ├── test_verifier.py
│   ├── test_models.py
│   ├── test_routers.py
│   └── test_graph.py
├── docs/
│   ├── architecture.md
│   └── agent_workflow.md
└── diagrams/
    └── architecture.md                 # Mermaid + ASCII
```

---

## License

MIT (see `LICENSE`). Fictional customers, transactions, counterparties, and typology guidance are released under the same license. No real GLBA NPI is present.

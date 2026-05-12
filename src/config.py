"""
Configuration module.

Same 12-factor pattern used across the portfolio: all env-driven settings flow
through a single `Settings` dataclass instantiated once per process.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


# ── Paths ────────────────────────────────────────────────────────────────────
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
CUSTOMERS_DIR = DATA_DIR / "customers"
TRANSACTIONS_DIR = DATA_DIR / "transactions"
TYPOLOGIES_DIR = DATA_DIR / "typologies"
COUNTERPARTIES_DIR = DATA_DIR / "counterparties"
PRIOR_SARS_DIR = DATA_DIR / "prior_sars"
SAMPLE_ALERTS_DIR = DATA_DIR / "sample_alerts"
OUTPUT_DIR = DATA_DIR / "output"

CHROMA_PERSIST_DIR = Path(os.getenv("CHROMA_PERSIST_DIR", DATA_DIR / "chroma"))

# Production deployments point this at a mounted volume so JSONL audit logs
# survive redeploys (regulatory record-keeping under FinCEN's BSA rules).
AUDIT_LOG_DIR = Path(os.getenv("AUDIT_LOG_DIR", DATA_DIR / "audit"))


@dataclass(frozen=True)
class Settings:
    """Immutable runtime settings — instantiated once via `get_settings()`."""

    # LLM
    anthropic_api_key: str
    anthropic_model: str

    # Service identity
    service_name: str
    service_env: str

    # Filing institution — surfaced on every SAR narrative
    institution_name: str
    institution_ein: str
    institution_tin: str
    institution_city: str
    institution_state: str
    institution_filer_name: str
    institution_filer_phone: str

    # LangSmith (optional)
    langsmith_tracing: bool
    langsmith_project: str | None

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            anthropic_api_key=os.getenv("ANTHROPIC_API_KEY", ""),
            anthropic_model=os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-5-20250929"),
            service_name=os.getenv("SERVICE_NAME", "sar-narrative-drafter"),
            service_env=os.getenv("SERVICE_ENV", "development"),
            institution_name=os.getenv("INSTITUTION_NAME", "First Northshore Bank, N.A."),
            institution_ein=os.getenv("INSTITUTION_EIN", "12-3456789"),
            institution_tin=os.getenv("INSTITUTION_TIN", "987654321"),
            institution_city=os.getenv("INSTITUTION_CITY", "Northshore"),
            institution_state=os.getenv("INSTITUTION_STATE", "IL"),
            institution_filer_name=os.getenv("INSTITUTION_FILER_NAME", "AML Investigations"),
            institution_filer_phone=os.getenv("INSTITUTION_FILER_PHONE", "555-0100"),
            langsmith_tracing=os.getenv("LANGSMITH_TRACING", "").lower() == "true",
            langsmith_project=os.getenv("LANGSMITH_PROJECT"),
        )


_settings: Settings | None = None


def get_settings() -> Settings:
    """Return a cached Settings instance and ensure runtime dirs exist."""
    global _settings
    if _settings is None:
        _settings = Settings.from_env()
        AUDIT_LOG_DIR.mkdir(parents=True, exist_ok=True)
        CHROMA_PERSIST_DIR.mkdir(parents=True, exist_ok=True)
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    return _settings


# ── Domain constants ─────────────────────────────────────────────────────────

#: Currency Transaction Report threshold (31 CFR 1010.311). Cash transactions
#: aggregating > $10,000 in a single business day require a CTR filing.
#: Structuring (31 USC 5324) is splitting transactions to avoid this threshold.
CTR_THRESHOLD_USD: float = 10_000.00

#: Bounded ReAct investigation budget. Each turn the agent picks ONE tool to
#: call. After this many calls, the planner is forced to commit.
MAX_REACT_BUDGET: int = 8

#: Maximum citation-verifier redraft cycles. If the LLM keeps producing
#: unsupported citations, route to analyst review rather than loop forever.
MAX_VERIFIER_CYCLES: int = 2

#: Minimum aggregate score across matched typology indicators for the agent
#: to proceed with drafting without analyst pre-review.
MIN_TYPOLOGY_CONFIDENCE: float = 0.65

#: Categories of suspicious activity that ALWAYS require analyst pre-review,
#: regardless of evidence strength. Mirrors FinCEN guidance on heightened-
#: risk categories.
HEIGHTENED_REVIEW_TYPOLOGIES: frozenset[str] = frozenset({
    "elder_financial_exploitation",
    "human_trafficking",
    "terror_financing",
    "child_exploitation",
})

#: FinCEN narrative sections, in the order they appear in the final narrative.
#: Each section is drafted in parallel via LangGraph Send().
SAR_NARRATIVE_SECTIONS: tuple[str, ...] = (
    "introduction",          # Filing institution context + summary of suspicion
    "subjects",              # Identifying info about subject(s) of the SAR
    "suspicious_activity",   # Chronological account of suspicious transactions
    "investigation_summary", # Investigative steps taken + supporting evidence
    "conclusion",            # Why we believe this is suspicious + next steps
)

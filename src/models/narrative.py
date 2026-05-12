"""
SAR narrative output model.

The narrative is decomposed into FinCEN's required sections. Each section is
drafted in parallel via LangGraph `Send()`. Citations are bracketed `[txn-id]`
references that the verifier resolves against the transaction corpus.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


# ── Citations ───────────────────────────────────────────────────────────────

class NarrativeCitation(BaseModel):
    """A reference back to a specific piece of source evidence."""

    ref_id: str = Field(
        description=(
            "ID of the cited record — txn_id for a transaction, indicator_id for a "
            "typology indicator, or 'sanctions:<name>' for a sanctions hit."
        )
    )
    kind: str = Field(description="transaction | typology_indicator | sanctions | adverse_media")
    quote: str = Field(
        description="Short verbatim excerpt from the source — used by the verifier."
    )
    relevance: str = Field(description="One sentence: why this is cited here.")


# ── Sections ─────────────────────────────────────────────────────────────────

class NarrativeSection(BaseModel):
    """One discrete section of the SAR narrative."""

    section_id: str = Field(
        description=(
            "Must be one of: introduction | subjects | suspicious_activity | "
            "investigation_summary | conclusion"
        )
    )
    heading: str
    body: str = Field(description="Plain prose — uses inline [ref_id] citations.")
    citations: list[NarrativeCitation] = Field(default_factory=list)


# ── Final narrative ─────────────────────────────────────────────────────────

class SARNarrative(BaseModel):
    """The fully drafted SAR narrative, prior to analyst approval."""

    alert_id: str
    customer_id: str
    sar_case_id: str = Field(description="Internal case identifier")
    primary_typology: str = Field(description="The most-confident matched typology")
    primary_typology_confidence: float = Field(ge=0.0, le=1.0)
    fincen_category: str = Field(
        description="FinCEN suspicious activity category surfaced in Part II of the SAR."
    )
    sections: list[NarrativeSection]

    @property
    def all_citations(self) -> list[NarrativeCitation]:
        """Flatten every citation across all sections."""
        return [c for s in self.sections for c in s.citations]

    def section_by_id(self, section_id: str) -> NarrativeSection | None:
        return next((s for s in self.sections if s.section_id == section_id), None)

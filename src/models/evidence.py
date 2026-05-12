"""
Evidence collected during the ReAct investigation phase.

The agent gathers structured findings from each tool call and accumulates
them into an `EvidenceBundle` that the narrative drafter cites against.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


# ── Individual evidence atoms ────────────────────────────────────────────────

class InvestigationFinding(BaseModel):
    """A single tool-call result during the ReAct loop."""

    step: int
    tool: str = Field(description="query_transactions | query_kyc | query_counterparty | ...")
    focus: str = Field(description="What the agent told the tool to focus on")
    rationale: str = Field(description="Why the agent chose this tool this turn")
    summary: str = Field(description="LLM summary of what the tool returned")
    referenced_ids: list[str] = Field(
        default_factory=list,
        description="Transaction IDs / customer IDs / typology IDs surfaced in this finding.",
    )


class SanctionsScreenResult(BaseModel):
    """Result of an OFAC / PEP / sanctions screen against a name + jurisdiction."""

    queried_name: str
    matched: bool
    match_list: list[str] = Field(
        default_factory=list,
        description="Specific lists matched: 'OFAC SDN', 'EU consolidated', 'UN 1267', etc.",
    )
    match_strength: Literal["exact", "strong", "weak", "none"] = "none"
    is_pep: bool = False
    notes: str = ""


class AdverseMediaHit(BaseModel):
    """A single adverse-media result tied to a name."""

    queried_name: str
    headline: str
    source: str
    date: str
    category: str = Field(
        description="fraud | corruption | sanctions_evasion | trafficking | other_negative"
    )
    relevance: Literal["high", "medium", "low"] = "medium"


class TypologyMatch(BaseModel):
    """A typology that the agent believes is supported by the evidence."""

    typology_id: str
    typology_name: str
    matched_indicators: list[str] = Field(
        default_factory=list,
        description="indicator_ids from the typology that the agent found evidence for",
    )
    confidence: float = Field(ge=0.0, le=1.0)
    rationale: str
    supporting_txn_ids: list[str] = Field(default_factory=list)


# ── Aggregate evidence bundle ────────────────────────────────────────────────

class EvidenceBundle(BaseModel):
    """
    Everything the investigation phase produced, handed off to the narrative
    drafter as a single typed payload.
    """

    findings: list[InvestigationFinding] = Field(default_factory=list)
    sanctions_results: list[SanctionsScreenResult] = Field(default_factory=list)
    adverse_media: list[AdverseMediaHit] = Field(default_factory=list)
    matched_typologies: list[TypologyMatch] = Field(default_factory=list)
    investigation_summary: str = ""

    @property
    def aggregate_confidence(self) -> float:
        """Max confidence across all matched typologies; 0 if none."""
        if not self.matched_typologies:
            return 0.0
        return max(m.confidence for m in self.matched_typologies)

    @property
    def has_sanctions_hit(self) -> bool:
        return any(s.matched and s.match_strength in ("exact", "strong") for s in self.sanctions_results)

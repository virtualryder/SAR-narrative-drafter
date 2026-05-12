"""
AML typology library.

A typology describes a recognized money-laundering / illicit-finance pattern
along with the indicators that signal it. Modeled loosely on FinCEN's
Financial Action Task Force (FATF) typology guidance and FinCEN advisories.

The typology corpus is the knowledge base the agent retrieves over during
investigation — when the agent sees evidence X, it looks up which typologies
list X as an indicator and how strongly.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


IndicatorStrength = Literal["strong", "moderate", "weak"]


class TypologyIndicator(BaseModel):
    """One observable behavior that suggests a particular typology."""

    indicator_id: str = Field(description="Stable ID — e.g. 'STRUCT-IND-01'")
    description: str = Field(
        description=(
            "Concrete behavior that an analyst could verify in the data, e.g. "
            "'Multiple cash deposits under $10,000 across different branches on the same day.'"
        )
    )
    strength: IndicatorStrength = Field(
        description="How diagnostic this indicator is for the typology."
    )


class Typology(BaseModel):
    """A recognized AML typology with its diagnostic indicators."""

    typology_id: str = Field(description="Stable typology code — e.g. 'STRUCTURING'")
    name: str
    fincen_category: str = Field(
        description=(
            "Mapped FinCEN suspicious activity category (used in SAR Part II), e.g. "
            "'Structuring' or 'Other suspicious activities'."
        )
    )
    description: str = Field(description="One-paragraph description of the typology")
    indicators: list[TypologyIndicator]
    common_red_flags: list[str] = Field(
        default_factory=list,
        description="Plain-English red flags an analyst would recognize.",
    )
    references: list[str] = Field(
        default_factory=list,
        description="FinCEN advisories, FATF guidance, FFIEC manual sections, etc.",
    )

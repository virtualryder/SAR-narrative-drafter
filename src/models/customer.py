"""
Customer KYC profile.

Modeled on the typical CIP / KYC record: identifying information, KYC risk
rating, beneficial ownership for entities, occupation/business type, expected
activity, and prior SAR / CTR history. The full record is sensitive — only
PII-redacted fragments make it into the agent's audit log.
"""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


CustomerRisk = Literal["low", "medium", "high", "prohibited"]
CustomerType = Literal["individual", "entity", "shell_suspect"]


class BeneficialOwner(BaseModel):
    """For entity customers — a 25%+ beneficial owner."""

    name: str
    ownership_percent: float = Field(ge=0.0, le=100.0)
    role: Optional[str] = None
    country: Optional[str] = None
    is_pep: bool = False


class Customer(BaseModel):
    """A customer's KYC / CIP record."""

    customer_id: str = Field(description="Bank's internal CIF identifier")
    customer_type: CustomerType
    name: str
    legal_name: Optional[str] = Field(
        default=None, description="For entities; legal vs. trade name"
    )
    date_of_birth: Optional[str] = None
    tax_id: Optional[str] = Field(
        default=None, description="SSN for individuals, EIN for entities — treat as NPI"
    )
    address: Optional[str] = None
    country_of_citizenship: Optional[str] = None
    country_of_residence: Optional[str] = None

    occupation: Optional[str] = None
    business_type: Optional[str] = Field(
        default=None, description="NAICS-shaped business category for entities"
    )
    annual_revenue_usd: Optional[float] = None
    expected_activity: str = Field(
        default="",
        description="Free-text description of expected transaction patterns at onboarding",
    )

    account_open_date: str
    primary_branch: Optional[str] = None

    risk_rating: CustomerRisk = "low"
    risk_rating_rationale: str = ""
    is_pep: bool = False
    is_high_risk_industry: bool = False
    is_high_risk_jurisdiction: bool = False

    beneficial_owners: list[BeneficialOwner] = Field(default_factory=list)
    prior_sar_count: int = 0
    prior_ctr_count: int = 0
    prior_sar_ids: list[str] = Field(default_factory=list)

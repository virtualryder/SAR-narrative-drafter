"""
AML alert input — what the transaction monitoring system or the analyst hands
to the agent to investigate.

Modeled on the shape that real Tier-1 alerts carry: an alert ID from the
monitoring platform, the subject customer, the rule(s) that fired, a short
description, and the time window the analyst is supposed to investigate.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class AMLAlert(BaseModel):
    """A suspicious activity alert pulled from the transaction monitoring system."""

    alert_id: str = Field(description="Monitoring platform alert ID, e.g. 'ALERT-2026-04812'")
    customer_id: str = Field(description="Bank's internal customer identifier (CIF)")
    rule_ids: list[str] = Field(
        default_factory=list,
        description="Which monitoring rules triggered (e.g. 'STRUCT-CASH-001').",
    )
    description: str = Field(
        description="Free-text alert summary from the monitoring platform."
    )
    window_start: str = Field(description="ISO date — start of the activity window to investigate")
    window_end: str = Field(description="ISO date — end of the activity window to investigate")
    analyst_assigned: str = Field(default="", description="Analyst who is investigating")
    priority: str = Field(default="medium", description="low | medium | high")

"""
Transaction record.

Each transaction has a stable `txn_id` that the citation verifier resolves
against when checking the drafted narrative. Citations of the form
[txn_id] must match an existing transaction in the corpus.
"""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


TransactionType = Literal[
    "cash_deposit",
    "cash_withdrawal",
    "wire_in",
    "wire_out",
    "ach_credit",
    "ach_debit",
    "check_deposit",
    "check_paid",
    "internal_transfer",
    "atm_withdrawal",
    "card_purchase",
    "other",
]


class Transaction(BaseModel):
    """A single posted transaction."""

    txn_id: str = Field(description="Stable internal transaction ID — verifier resolves against this")
    customer_id: str
    account_id: str = Field(description="Customer's account; treat full account # as NPI")
    txn_type: TransactionType
    amount_usd: float
    posted_date: str = Field(description="ISO date")
    posted_time: Optional[str] = Field(default=None, description="HH:MM if known")
    description: str = Field(default="", description="Short transaction description / memo")
    branch: Optional[str] = Field(default=None, description="Branch where transaction occurred")
    teller_id: Optional[str] = None

    # Counterparty fields (populated for wires, ACH, checks)
    counterparty_name: Optional[str] = None
    counterparty_account: Optional[str] = None
    counterparty_bank: Optional[str] = None
    counterparty_country: Optional[str] = None
    wire_purpose: Optional[str] = None

    # Risk flags (set by monitoring; not by the agent)
    flagged_by_rules: list[str] = Field(default_factory=list)

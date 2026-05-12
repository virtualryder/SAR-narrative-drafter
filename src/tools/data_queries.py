"""
Data-query tools for the investigation phase.

In production these wrap real bank systems:
  - query_kyc       → CIF / customer master
  - query_txns      → transaction monitoring data warehouse / Hogan / Fiserv
  - query_cpty      → Refinitiv World-Check / Dow Jones Risk / LexisNexis Bridger
  - query_prior_sars→ BSA case management system
  - query_trade_docs→ trade finance system

For the demo all five hit local JSON fixtures. The class shapes mirror what
real client wrappers look like so swapping in a production backend is a
file-level change.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Optional

from ..config import (
    COUNTERPARTIES_DIR,
    CUSTOMERS_DIR,
    PRIOR_SARS_DIR,
    TRANSACTIONS_DIR,
)
from ..models.customer import Customer
from ..models.evidence import AdverseMediaHit, SanctionsScreenResult
from ..models.transaction import Transaction


# ── KYC / customer master ───────────────────────────────────────────────────

class KYCClient:
    """Reads customer KYC / CIF records from local JSON fixtures."""

    def __init__(self, customers_dir: Path | None = None) -> None:
        self.dir = customers_dir or CUSTOMERS_DIR

    def get(self, customer_id: str) -> Optional[Customer]:
        path = self.dir / f"{customer_id}.json"
        if not path.exists():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        data.pop("_comment", None)
        return Customer(**data)


# ── Transactions ─────────────────────────────────────────────────────────────

class TransactionClient:
    """Reads transaction history. Supports basic filtering by date + type."""

    def __init__(self, transactions_dir: Path | None = None) -> None:
        self.dir = transactions_dir or TRANSACTIONS_DIR

    def list(
        self,
        customer_id: str,
        *,
        window_start: Optional[str] = None,
        window_end: Optional[str] = None,
        txn_types: Optional[list[str]] = None,
        flagged_only: bool = False,
    ) -> list[Transaction]:
        path = self.dir / f"{customer_id}.json"
        if not path.exists():
            return []
        data = json.loads(path.read_text(encoding="utf-8"))
        txns = [Transaction(**t) for t in data.get("transactions", [])]

        if window_start:
            txns = [t for t in txns if t.posted_date >= window_start]
        if window_end:
            txns = [t for t in txns if t.posted_date <= window_end]
        if txn_types:
            allowed = set(txn_types)
            txns = [t for t in txns if t.txn_type in allowed]
        if flagged_only:
            txns = [t for t in txns if t.flagged_by_rules]
        return sorted(txns, key=lambda t: (t.posted_date, t.posted_time or ""))

    def get(self, customer_id: str, txn_id: str) -> Optional[Transaction]:
        for t in self.list(customer_id):
            if t.txn_id == txn_id:
                return t
        return None

    def trade_documents(self, customer_id: str) -> list[dict]:
        """Return any trade documents (BOL, invoice) linked to the customer."""
        path = self.dir / f"{customer_id}.json"
        if not path.exists():
            return []
        data = json.loads(path.read_text(encoding="utf-8"))
        return data.get("trade_documents", [])


# ── Counterparty intel: sanctions + adverse media ───────────────────────────

class CounterpartyClient:
    """
    Mocked sanctions/PEP + adverse-media screen, keyed by counterparty name.
    Real backends: OFAC, EU consolidated, UN 1267, Dow Jones, World-Check.
    """

    def __init__(self, intel_dir: Path | None = None) -> None:
        path = (intel_dir or COUNTERPARTIES_DIR) / "counterparty_intel.json"
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            self._by_name = {c["name"]: c for c in data.get("counterparties", [])}
        else:
            self._by_name = {}

    def screen_sanctions(self, name: str) -> SanctionsScreenResult:
        record = self._by_name.get(name)
        if not record:
            return SanctionsScreenResult(
                queried_name=name,
                matched=False,
                notes="No counterparty intel record found.",
            )
        s = record.get("sanctions", {})
        return SanctionsScreenResult(
            queried_name=name,
            matched=bool(s.get("matched", False)),
            match_list=s.get("match_list", []),
            match_strength=s.get("match_strength", "none"),
            is_pep=bool(s.get("is_pep", False)),
            notes=s.get("notes", ""),
        )

    def adverse_media(self, name: str) -> list[AdverseMediaHit]:
        record = self._by_name.get(name)
        if not record:
            return []
        hits = record.get("adverse_media", [])
        return [
            AdverseMediaHit(
                queried_name=name,
                headline=h["headline"],
                source=h["source"],
                date=h["date"],
                category=h["category"],
                relevance=h.get("relevance", "medium"),
            )
            for h in hits
        ]


# ── Prior SARs ───────────────────────────────────────────────────────────────

class PriorSARClient:
    """Looks up prior SAR history for a customer."""

    def __init__(self, sars_dir: Path | None = None) -> None:
        self.dir = sars_dir or PRIOR_SARS_DIR

    def list(self, customer_id: str) -> list[dict]:
        path = self.dir / f"{customer_id}.json"
        if not path.exists():
            return []
        data = json.loads(path.read_text(encoding="utf-8"))
        return data.get("prior_sars", [])

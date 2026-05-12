"""
Pydantic model validation tests for the SAR drafter.

Deterministic — no API key required. Confirms the fixture data shapes parse
and the EvidenceBundle helper properties behave as documented.
"""

from __future__ import annotations

import json
from pathlib import Path

from src.config import (
    CUSTOMERS_DIR,
    SAMPLE_ALERTS_DIR,
    TRANSACTIONS_DIR,
)
from src.models.alert import AMLAlert
from src.models.customer import Customer
from src.models.evidence import (
    AdverseMediaHit,
    EvidenceBundle,
    InvestigationFinding,
    SanctionsScreenResult,
    TypologyMatch,
)
from src.models.transaction import Transaction


# ── Fixtures parse ──────────────────────────────────────────────────────────

def test_all_customer_fixtures_validate():
    for path in sorted(CUSTOMERS_DIR.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        data.pop("_comment", None)
        c = Customer(**data)
        assert c.customer_id.startswith("CIF-"), path.name


def test_all_transaction_fixtures_validate():
    for path in sorted(TRANSACTIONS_DIR.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        data.pop("_comment", None)
        txns = [Transaction(**t) for t in data.get("transactions", [])]
        assert txns, f"no transactions in {path.name}"
        for t in txns:
            assert t.txn_id.startswith("T-")
            assert t.amount_usd > 0


def test_sample_alerts_parse():
    path = SAMPLE_ALERTS_DIR / "sample_alerts.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    samples = data.get("samples", [])
    assert len(samples) >= 3
    for s in samples:
        alert = AMLAlert(**s["alert"])
        assert alert.alert_id.startswith("ALERT-")


# ── EvidenceBundle helper logic ────────────────────────────────────────────

def _typology(id_: str, conf: float) -> TypologyMatch:
    return TypologyMatch(
        typology_id=id_, typology_name=id_, confidence=conf, rationale="test",
        matched_indicators=[], supporting_txn_ids=[],
    )


def test_aggregate_confidence_is_max_when_typologies_present():
    bundle = EvidenceBundle(
        matched_typologies=[_typology("A", 0.4), _typology("B", 0.85), _typology("C", 0.6)],
    )
    assert bundle.aggregate_confidence == 0.85


def test_aggregate_confidence_zero_with_no_typologies():
    bundle = EvidenceBundle()
    assert bundle.aggregate_confidence == 0.0


def test_has_sanctions_hit_true_on_strong_match():
    bundle = EvidenceBundle(sanctions_results=[
        SanctionsScreenResult(queried_name="X", matched=True, match_strength="strong"),
    ])
    assert bundle.has_sanctions_hit is True


def test_has_sanctions_hit_false_on_weak_match():
    bundle = EvidenceBundle(sanctions_results=[
        SanctionsScreenResult(queried_name="X", matched=True, match_strength="weak"),
    ])
    assert bundle.has_sanctions_hit is False

"""
Citation verifier tests — the most security-critical piece besides PII.

The deterministic verifier guarantees that fabricated transaction citations
cannot make it into a delivered SAR narrative. These tests lock that in.
"""

from __future__ import annotations

import pytest

from src.agent.verifier import verify_citation
from src.models.evidence import (
    AdverseMediaHit,
    EvidenceBundle,
    SanctionsScreenResult,
    TypologyMatch,
)
from src.models.narrative import NarrativeCitation
from src.models.transaction import Transaction


@pytest.fixture
def evidence() -> tuple[EvidenceBundle, dict[str, Transaction]]:
    txn = Transaction(
        txn_id="T-2026-100245",
        customer_id="CIF-700001",
        account_id="ACCT-1",
        txn_type="cash_deposit",
        amount_usd=9500.00,
        posted_date="2026-04-08",
        description="Cash deposit — teller 218",
        branch="Northshore Westside Branch",
    )
    sanctions = SanctionsScreenResult(
        queried_name="Helia Holdings Ltd",
        matched=False,
        match_strength="none",
        notes="FATF watch-listed jurisdiction; no direct OFAC hit",
    )
    media = AdverseMediaHit(
        queried_name="Helia Holdings Ltd",
        headline="Limassol shell-company network featured in OCCRP investigation",
        source="OCCRP",
        date="2026-02-18",
        category="sanctions_evasion",
        relevance="high",
    )
    typology = TypologyMatch(
        typology_id="STRUCTURING",
        typology_name="Structuring (CTR Evasion)",
        matched_indicators=["STRUCT-IND-01", "STRUCT-IND-03"],
        confidence=0.92,
        rationale="Nine sub-$10K cash deposits across three branches in seven business days.",
        supporting_txn_ids=["T-2026-100245"],
    )
    bundle = EvidenceBundle(
        sanctions_results=[sanctions],
        adverse_media=[media],
        matched_typologies=[typology],
    )
    return bundle, {txn.txn_id: txn}


# ── Transaction citations ───────────────────────────────────────────────────

def test_transaction_citation_with_verbatim_quote_passes(evidence):
    bundle, index = evidence
    c = NarrativeCitation(
        ref_id="T-2026-100245",
        kind="transaction",
        quote="cash_deposit 9500.0",
        relevance="One of nine sub-$10K cash deposits across branches.",
    )
    check = verify_citation(c, txn_index=index, evidence=bundle)
    assert check.supported is True


def test_transaction_citation_with_unknown_id_fails(evidence):
    bundle, index = evidence
    c = NarrativeCitation(
        ref_id="T-2026-999999",     # not in evidence
        kind="transaction",
        quote="cash_deposit 9500.0",
        relevance="...",
    )
    check = verify_citation(c, txn_index=index, evidence=bundle)
    assert check.supported is False
    assert "not in evidence" in check.reason


def test_transaction_citation_with_fabricated_quote_fails(evidence):
    bundle, index = evidence
    c = NarrativeCitation(
        ref_id="T-2026-100245",
        kind="transaction",
        quote="wire transfer to Cayman Islands for $50,000",
        relevance="...",
    )
    check = verify_citation(c, txn_index=index, evidence=bundle)
    assert check.supported is False


# ── Sanctions citations ─────────────────────────────────────────────────────

def test_sanctions_citation_passes_on_substring(evidence):
    bundle, index = evidence
    c = NarrativeCitation(
        ref_id="sanctions:Helia Holdings Ltd",
        kind="sanctions",
        quote="FATF watch-listed jurisdiction",
        relevance="Counterparty in a FATF-monitored country.",
    )
    check = verify_citation(c, txn_index=index, evidence=bundle)
    assert check.supported is True


def test_sanctions_citation_unknown_name_fails(evidence):
    bundle, index = evidence
    c = NarrativeCitation(
        ref_id="sanctions:Nonexistent Corp",
        kind="sanctions",
        quote="something",
        relevance="...",
    )
    check = verify_citation(c, txn_index=index, evidence=bundle)
    assert check.supported is False


# ── Adverse media citations ─────────────────────────────────────────────────

def test_adverse_media_citation_passes(evidence):
    bundle, index = evidence
    c = NarrativeCitation(
        ref_id="adverse_media:Limassol shell-company",
        kind="adverse_media",
        quote="OCCRP investigation",
        relevance="Adverse media tied counterparty to sanctions-evasion.",
    )
    check = verify_citation(c, txn_index=index, evidence=bundle)
    assert check.supported is True


# ── Typology indicator citations ────────────────────────────────────────────

def test_typology_indicator_citation_passes(evidence):
    bundle, index = evidence
    c = NarrativeCitation(
        ref_id="STRUCT-IND-01",
        kind="typology_indicator",
        quote="STRUCT-IND-01 cash deposits below threshold across branches",
        relevance="Matched the diagnostic indicator for structuring.",
    )
    check = verify_citation(c, txn_index=index, evidence=bundle)
    assert check.supported is True


def test_empty_quote_always_fails(evidence):
    bundle, index = evidence
    c = NarrativeCitation(
        ref_id="T-2026-100245", kind="transaction", quote="", relevance="..."
    )
    check = verify_citation(c, txn_index=index, evidence=bundle)
    assert check.supported is False

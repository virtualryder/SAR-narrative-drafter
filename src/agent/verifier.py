"""
Citation verifier — deterministic-first.

Every bracketed reference in the drafted narrative must resolve back to a
real source record:

  - ref_id starts with 'T-' (or matches a known txn pattern) → look up in
    the evidence bundle's transactions
  - ref_id starts with 'sanctions:' → look up in sanctions_results
  - ref_id starts with 'adverse_media:' → look up in adverse_media
  - ref_id looks like '<TYPOLOGY>-IND-NN' → look up in matched_typologies'
    matched_indicators

The quote field must appear (whitespace-normalized substring match, with
80%-of-words loose tolerance) in the source record's text representation.

Same defense-in-depth principle as the PA agent's verifier: the LLM cannot
fabricate evidence past this gate.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..models.evidence import EvidenceBundle
from ..models.narrative import NarrativeCitation
from ..models.transaction import Transaction


@dataclass(frozen=True)
class CitationCheck:
    citation: NarrativeCitation
    supported: bool
    reason: str


_WS = re.compile(r"\s+")


def _normalize(text: str) -> str:
    return _WS.sub(" ", text.strip().lower())


def _transaction_repr(t: Transaction) -> str:
    """A flat text representation of a transaction the verifier matches against."""
    return (
        f"{t.txn_id} {t.txn_type} {t.amount_usd} {t.posted_date} "
        f"{t.description or ''} {t.branch or ''} "
        f"{t.counterparty_name or ''} {t.counterparty_country or ''} "
        f"{t.wire_purpose or ''}"
    ).lower()


def verify_citation(
    citation: NarrativeCitation,
    *,
    txn_index: dict[str, Transaction],
    evidence: EvidenceBundle,
) -> CitationCheck:
    """Verify a single citation against indexed evidence."""
    ref = citation.ref_id.strip()
    quote = (citation.quote or "").strip()

    if not quote:
        return CitationCheck(citation, False, "empty quote")

    norm_quote = _normalize(quote)

    # ── Transaction citations ───────────────────────────────────────────────
    if citation.kind == "transaction" or ref.startswith("T-"):
        txn = txn_index.get(ref)
        if txn is None:
            return CitationCheck(citation, False, f"transaction {ref!r} not in evidence bundle")
        src = _transaction_repr(txn)
        if norm_quote in src:
            return CitationCheck(citation, True, "quote substring matches transaction record")
        # Loose match
        words = [w for w in norm_quote.split() if len(w) > 2]
        if words and sum(1 for w in words if w in src) / len(words) >= 0.8:
            return CitationCheck(citation, True, "80%+ word overlap with transaction record")
        return CitationCheck(citation, False, f"quote not in transaction {ref}")

    # ── Sanctions citations ─────────────────────────────────────────────────
    if citation.kind == "sanctions" or ref.startswith("sanctions:"):
        name = ref.split(":", 1)[1] if ":" in ref else ""
        match = next(
            (s for s in evidence.sanctions_results if s.queried_name == name),
            None,
        )
        if match is None:
            return CitationCheck(citation, False, f"sanctions screen for {name!r} not in evidence bundle")
        src = _normalize(
            f"{match.queried_name} matched={match.matched} {match.match_strength} "
            f"{' '.join(match.match_list)} {match.notes}"
        )
        if norm_quote in src or _word_overlap(norm_quote, src) >= 0.8:
            return CitationCheck(citation, True, "quote supported by sanctions screen record")
        return CitationCheck(citation, False, f"quote not supported by sanctions screen for {name}")

    # ── Adverse media citations ─────────────────────────────────────────────
    if citation.kind == "adverse_media" or ref.startswith("adverse_media:"):
        for h in evidence.adverse_media:
            src = _normalize(f"{h.headline} {h.source} {h.category} {h.queried_name}")
            if norm_quote in src or _word_overlap(norm_quote, src) >= 0.8:
                return CitationCheck(citation, True, "quote supported by adverse-media hit")
        return CitationCheck(citation, False, "no adverse-media hit supports the cited quote")

    # ── Typology-indicator citations ────────────────────────────────────────
    if citation.kind == "typology_indicator" or "IND-" in ref:
        for m in evidence.matched_typologies:
            if ref in m.matched_indicators:
                # Indicator IDs are themselves the evidence; if the quote
                # contains the indicator ID we accept it.
                if ref.lower() in norm_quote or _word_overlap(norm_quote, m.rationale.lower()) >= 0.5:
                    return CitationCheck(citation, True, f"indicator {ref} matched in typology {m.typology_id}")
        return CitationCheck(citation, False, f"indicator {ref} not in any matched typology")

    return CitationCheck(citation, False, f"unrecognized citation kind / ref_id format: {ref}")


def verify_narrative(
    narrative,
    evidence: EvidenceBundle,
    txn_index: dict[str, Transaction],
) -> tuple[bool, list[dict]]:
    """
    Verify every citation in every section.
    Returns (all_passed, unsupported_list).
    """
    unsupported: list[dict] = []
    for section in narrative.sections:
        for citation in section.citations:
            check = verify_citation(citation, txn_index=txn_index, evidence=evidence)
            if not check.supported:
                unsupported.append({
                    "section_id": section.section_id,
                    "ref_id": citation.ref_id,
                    "kind": citation.kind,
                    "quote_preview": (citation.quote or "")[:80],
                    "reason": check.reason,
                })
    return len(unsupported) == 0, unsupported


# ── Helpers ─────────────────────────────────────────────────────────────────

def _word_overlap(norm_quote: str, src: str) -> float:
    words = [w for w in norm_quote.split() if len(w) > 2]
    if not words:
        return 0.0
    return sum(1 for w in words if w in src) / len(words)

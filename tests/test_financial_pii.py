"""
Financial PII redaction tests.

Deterministic — no API key required. Locks in the patterns so a regression
cannot silently let NPI (nonpublic personal information) leak into audit
logs.
"""

from __future__ import annotations

import pytest

from src.utils.financial_pii import redact_dict, redact_text


@pytest.mark.parametrize("raw,must_contain,must_not_contain", [
    ("SSN 123-45-6789",                        "[REDACTED_SSN]",   "123-45-6789"),
    ("EIN 12-3456789",                         "[REDACTED_EIN]",   "12-3456789"),
    ("Call 555-867-5309",                      "[REDACTED_PHONE]", "867-5309"),
    ("Internal extension 555-0100",            "[REDACTED_PHONE]", "555-0100"),
    ("Email aml@bank.example",                 "[REDACTED_EMAIL]", "aml@bank.example"),
    ("Routing: 021000021",                     "[REDACTED_RTN]",   "021000021"),
    ("Server 192.168.10.4",                    "[REDACTED_IP]",    "192.168.10.4"),
    ("Branch ZIP 60614",                       "[REDACTED_ZIP]",   "60614"),
])
def test_pattern_redactions(raw, must_contain, must_not_contain):
    out = redact_text(raw)
    assert must_contain in out
    assert must_not_contain not in out


@pytest.mark.parametrize("raw,expected", [
    ("Posted 2026-04-15",        "2026-XX-XX"),
    ("Cleared 04/15/2026",       "XX/XX/2026"),
])
def test_dates_collapse_to_year_only(raw, expected):
    assert expected in redact_text(raw)


def test_account_numbers_redacted():
    out = redact_text("Account 1234-5678-9012-3456 had $9,800 deposited")
    assert "[REDACTED_ACCT]" in out
    assert "1234-5678-9012-3456" not in out


def test_redact_dict_drops_npi_keys():
    payload = {
        "customer_id": "CIF-700001",        # internal pseudonym, kept
        "name": "Marcus J. Whitfield",      # dropped
        "tax_id": "999-00-1234",            # dropped
        "address": "412 Larkin Avenue",     # dropped
        "alert_id": "ALERT-2026-04812",     # kept
        "note": "Customer called 555-867-5309 on 2026-04-15",
    }
    out = redact_dict(payload)
    for forbidden in ("name", "tax_id", "address"):
        assert forbidden not in out
    assert out["customer_id"] == "CIF-700001"
    assert out["alert_id"] == "ALERT-2026-04812"
    assert "[REDACTED_PHONE]" in out["note"]
    assert "2026-XX-XX" in out["note"]


def test_redact_dict_recurses_nested():
    out = redact_dict({
        "case": {
            "name": "drop me",
            "txn": {
                "counterparty_account": "drop me",  # NPI key
                "wire_purpose": "Payment to 555-867-5309",
            },
        }
    })
    assert "name" not in out["case"]
    assert "counterparty_account" not in out["case"]["txn"]
    assert "[REDACTED_PHONE]" in out["case"]["txn"]["wire_purpose"]

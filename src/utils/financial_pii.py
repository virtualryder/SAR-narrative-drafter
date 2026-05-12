"""
GLBA / financial PII redaction.

Customer NPI (nonpublic personal information) is regulated under GLBA's
Safeguards Rule. Anything that crosses a trust boundary — audit logs, LLM
prompts, operator UI traces — runs through redact_* first. Drop entire
fields that are NPI-by-construction; pattern-redact text fields that may
contain incidental NPI.

Patterns extend the 311 / PA redactors with finance-specific cases:
account numbers, routing numbers, full SSNs and EINs, IBANs, SWIFT BICs.
"""

from __future__ import annotations

import re
from typing import Any


# Deterministic regex deny-list. Order matters where patterns can overlap.
_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    # Government IDs
    ("ssn",     re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),                                    "[REDACTED_SSN]"),
    ("ein",     re.compile(r"\b\d{2}-\d{7}\b"),                                          "[REDACTED_EIN]"),

    # Phones (10-digit + 7-digit local extensions)
    ("phone",   re.compile(
        r"\b(?:\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b"
        r"|"
        r"\b\d{3}[-.\s]\d{4}\b"
    ), "[REDACTED_PHONE]"),

    # Email
    ("email",   re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b"),                             "[REDACTED_EMAIL]"),

    # IBAN — 2 letters + 2 digits + up to 30 alphanumerics
    ("iban",    re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9 \-]{15,34}\b"),                      "[REDACTED_IBAN]"),

    # SWIFT BIC — 8 or 11 alphanumerics
    ("swift",   re.compile(r"\b[A-Z]{4}[A-Z]{2}[A-Z0-9]{2}([A-Z0-9]{3})?\b"),            "[REDACTED_BIC]"),

    # US ABA routing number — 9 digits with our prefix to avoid colliding with phones
    ("routing", re.compile(r"\bROUTING[:\s]+\d{9}\b", re.I),                             "ROUTING: [REDACTED_RTN]"),

    # Account-number-like sequences: 12-19 digits with optional dashes / spaces.
    # Threshold tightened from 8 to 12 to avoid matching ISO dates (which
    # are 8 digits with dashes) and ID prefixes like 'ALERT-2026-04812'.
    # Real US bank accounts in this length range; card numbers are 13-19.
    ("acct",    re.compile(r"\b(?:\d[\s-]?){12,19}\b"),                                   "[REDACTED_ACCT]"),

    # URLs
    ("url",     re.compile(r"\bhttps?://\S+", re.I),                                     "[REDACTED_URL]"),

    # IPv4 (best-effort)
    ("ipv4",    re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"),                              "[REDACTED_IP]"),

    # ZIP+4 and 5-digit ZIPs (US)
    ("zip",     re.compile(r"\b\d{5}(?:-\d{4})?\b"),                                     "[REDACTED_ZIP]"),
]

# Date patterns: keep year only (Safe-Harbor-style aggressive redaction).
_DATE_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_DATE_US  = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{2,4})\b")


# Fields that are NPI / sensitive by construction — drop entirely from
# logged structures. Keep keys to the bare minimum needed to correlate
# entries in an audit trail (customer_id, alert_id, txn_id are pseudonymous
# internal identifiers, fine to log).
DEFAULT_NPI_KEYS: tuple[str, ...] = (
    "name",
    "legal_name",
    "customer_name",
    "date_of_birth",
    "dob",
    "tax_id",
    "ssn",
    "ein",
    "address",
    "phone",
    "email",
    "counterparty_account",
    "account_number",
    "iban",
    "swift",
    "beneficial_owners",
)


def redact_text(text: str) -> str:
    """Apply pattern-based redaction. Pure function. No I/O.

    Dates are redacted FIRST so that any subsequent pattern (especially the
    generic account-number regex) cannot mistake a date for an account.
    """
    if not text:
        return text
    out = text
    # Step 1 — collapse dates to year-only (Safe-Harbor-style).
    out = _DATE_ISO.sub(lambda m: f"{m.group(1)}-XX-XX", out)
    out = _DATE_US.sub(_us_date_year_only, out)
    # Step 2 — apply the rest of the deny-list.
    for _, pattern, token in _PATTERNS:
        out = pattern.sub(token, out)
    return out


def redact_dict(
    payload: dict[str, Any],
    drop_keys: tuple[str, ...] = DEFAULT_NPI_KEYS,
) -> dict[str, Any]:
    """Recursively drop NPI-by-construction keys and scrub remaining strings."""
    redacted: dict[str, Any] = {}
    for k, v in payload.items():
        if k.lower() in drop_keys:
            continue
        if isinstance(v, str):
            redacted[k] = redact_text(v)
        elif isinstance(v, dict):
            redacted[k] = redact_dict(v, drop_keys)
        elif isinstance(v, list):
            redacted[k] = [
                redact_dict(i, drop_keys) if isinstance(i, dict)
                else redact_text(i) if isinstance(i, str)
                else i
                for i in v
            ]
        else:
            redacted[k] = v
    return redacted


def _us_date_year_only(m: re.Match[str]) -> str:
    year = m.group(3)
    if len(year) == 2:
        year = f"20{year}" if int(year) < 50 else f"19{year}"
    return f"XX/XX/{year}"

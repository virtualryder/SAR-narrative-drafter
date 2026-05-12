"""
Structured audit logging — same JSONL pattern as the other portfolio agents
but plugged into the financial-PII redactor. Every node decision, every tool
call, every analyst HITL action emits a row.

FinCEN's BSA rules (31 CFR 1010.430) require institutions to retain SAR
supporting documentation for five years. The audit log is part of that
record-keeping in a real deployment; ship it to a SIEM or WORM-protected
storage in production.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..config import AUDIT_LOG_DIR
from ..utils.financial_pii import redact_dict


def _today_log_path() -> Path:
    AUDIT_LOG_DIR.mkdir(parents=True, exist_ok=True)
    return AUDIT_LOG_DIR / f"audit_{datetime.now(timezone.utc):%Y%m%d}.jsonl"


def emit(
    *,
    case_id: str,
    actor: str,
    event: str,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Append a structured audit entry. Returns the entry dict so callers can
    pipe it into the agent's `audit_trail` for UI display.
    """
    entry = {
        "case_id": case_id,
        "ts": datetime.now(timezone.utc).isoformat(),
        "actor": actor,
        "event": event,
        "details": redact_dict(details or {}),
    }
    with _today_log_path().open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry

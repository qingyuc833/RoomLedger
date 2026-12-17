"""Input events and immutable, evidence-carrying read models."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Literal


def _text(name: str, value: str, limit: int | None = None) -> str:
    identifier = limit is None
    limit = limit or 256
    if not isinstance(value, str) or not value.strip() or "\0" in value or len(value) > limit:
        raise ValueError(f"{name} must be nonblank, NUL-free text up to {limit} characters")
    if identifier and value != value.strip():
        raise ValueError(f"{name} cannot start or end with whitespace")
    return value


def _time(value: int) -> int:
    if type(value) is not int or not 0 <= value < 2**63:
        raise ValueError("time must be a nonnegative signed 64-bit integer")
    return value


@dataclass(frozen=True, slots=True)
class Message:
    """Use stable opaque IDs and a common event-time unit within a room."""

    id: str
    room: str
    speaker: str
    text: str
    at: int
    reply_to: str | None = None


@dataclass(frozen=True, slots=True)
class Claim:
    """A single-valued field. None explicitly withdraws the speaker's statement."""

    subject: str
    key: str
    value: str | None
    quote: str
    kind: Literal["state", "deny", "pending"] = "state"


@dataclass(frozen=True, slots=True)
class Evidence:
    message_id: str
    speaker: str
    at: int
    value: str | None
    quote: str
    kind: Literal["state", "deny", "pending"] = "state"


@dataclass(frozen=True, slots=True)
class Finding:
    room: str
    subject: str
    key: str
    status: Literal["unknown", "reported", "confirmed", "conflict", "withdrawn", "pending"]
    value: str | None
    evidence: tuple[Evidence, ...] = ()


class MessageConflict(ValueError):
    """An existing source ID has different content or annotations."""


@dataclass(frozen=True, slots=True)
class Snapshot:
    """Consistent live findings, including empty slots which may be filled later."""

    room: str
    findings: tuple[Finding, ...]

    def to_json(self, *, max_chars: int = 4096, include_reports: bool = False) -> str:
        """Build a prompt fragment without quotes. Preserve whole rows in request order.

        An empty result does not establish absence. Conflict and withdrawal carry
        no value. Reported values are hidden unless explicitly requested.
        """
        if type(max_chars) is not int or max_chars < 2:
            raise ValueError("max_chars must allow at least []")
        size = 2
        parts = []
        for finding in self.findings:
            if finding.status == "unknown":
                continue
            value = finding.value
            if finding.status == "reported" and not include_reports:
                value = None
            row = json.dumps(
                {
                    "subject": finding.subject,
                    "key": finding.key,
                    "status": finding.status,
                    "value": value,
                },
                separators=(",", ":"),
                ensure_ascii=False,
            )
            required = len(row) + bool(parts)
            if size + required <= max_chars:
                parts.append(row)
                size += required
        return "[" + ",".join(parts) + "]"

"""Mask likely secrets in text before it is sent to the model.

This is a safety net on top of the file-name rules in safety.py: a key pasted into
``config.py`` is not caught by file name, but is caught here. It is pattern-based, so it
cannot be perfect; treat it as defense in depth, not a guarantee.
"""

from __future__ import annotations

import re

MARK = "[REDACTED:"

_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "private-key",
        re.compile(
            r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----"
            r".*?-----END [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----",
            re.S,
        ),
    ),
    ("aws-access-key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("github-token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})\b")),
    ("slack-token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b")),
    ("anthropic-key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}\b")),
    ("nvidia-key", re.compile(r"\bnvapi-[A-Za-z0-9_-]{20,}\b")),
    ("openai-key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{32,}\b")),
    ("stripe-key", re.compile(r"\b[sr]k_live_[A-Za-z0-9]{16,}\b")),
    ("google-api-key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("telegram-bot-token", re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{35}\b")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")),
]

# api_key = "long-literal", "password": "long-literal", ...
_ASSIGNMENT = re.compile(
    r"""(?i)\b([\w.-]*(?:api[_-]?key|secret|token|passw(?:or)?d|private[_-]?key|access[_-]?key)[\w.-]*)"""
    r"""(["']?\s*[:=]\s*)(["'])(?!\[REDACTED)([^"'\s]{8,})\3"""
)


def redact(text: str) -> tuple[str, int]:
    """Return (masked_text, number_of_masked_values)."""
    total = 0
    for name, pattern in _PATTERNS:
        text, n = pattern.subn(f"{MARK}{name}]", text)
        total += n
    text, n = _ASSIGNMENT.subn(lambda m: f"{m[1]}{m[2]}{m[3]}{MARK}credential]{m[3]}", text)
    return text, total + n


def contains_mask(text: str) -> bool:
    return MARK in text

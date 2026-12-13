"""Optional JSONL log of a session for debugging. Stored outside the project."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import AGENT_HOME
from .redact import redact

MAX_FIELD_CHARS = 4_000


def _clean(value: Any) -> Any:
    if isinstance(value, str):
        text, _ = redact(value)
        return text if len(text) <= MAX_FIELD_CHARS else text[:MAX_FIELD_CHARS] + "...[truncated]"
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_clean(v) for v in value]
    return value


class Transcript:
    def __init__(self, path: Path | None) -> None:
        self.path = path

    def log(self, kind: str, **data: Any) -> None:
        if self.path is None:
            return
        record = {"time": datetime.now().isoformat(timespec="seconds"), "kind": kind, **_clean(data)}
        try:
            with open(self.path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
        except OSError:
            self.path = None  # logging must never break the session


def open_transcript(root: Path, enabled: bool = True) -> Transcript:
    if not enabled:
        return Transcript(None)
    folder = AGENT_HOME / "transcripts"
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError:
        return Transcript(None)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    return Transcript(folder / f"{stamp}-{root.name or 'project'}.jsonl")

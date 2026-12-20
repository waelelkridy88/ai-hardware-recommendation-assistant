"""Chat logging for learning and evaluation (ADR-0006).

One JSON line per turn, in a file per UTC day: logs/chats/chats-YYYY-MM-DD.jsonl.
The logs never leave the machine and are never committed (.gitignore).

Privacy rules, applied in code before anything is written:
- No IP address, browser details or other client data; the session id is random.
- Emails and long digit runs (phone, card or ID numbers) in customer text are masked.
  Budgets such as "5000" or "5,000" are kept: they are short digit runs.
- Files older than the retention period are deleted (at start-up and once a day).

Logging must never break a chat: a failure to write is reported in the server log only.
"""

import json
import logging
import os
import re
import threading
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

RECORD_VERSION = 1
DEFAULT_DIRECTORY = Path("logs/chats")
DEFAULT_RETENTION_DAYS = 30

_DIGIT = r"[0-9\u0660-\u0669\u06F0-\u06F9]"          # Western, Arabic-Indic and Persian digits
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# 9 or more digits, optionally separated by spaces, dashes, dots or parentheses, with an optional "+".
_LONG_NUMBER = re.compile(rf"\+?{_DIGIT}(?:[\s\-.()]*{_DIGIT}){{8,}}")
_FILE_NAME = re.compile(r"^chats-(\d{4}-\d{2}-\d{2})\.jsonl$")


def mask(text: str) -> str:
    """Hide emails and long numbers (phones, cards, Emirates ID) in free text."""
    return _LONG_NUMBER.sub("[number]", _EMAIL.sub("[email]", text))


def mask_all(value: Any) -> Any:
    """mask() applied to every string inside a JSON-like value."""
    if isinstance(value, str):
        return mask(value)
    if isinstance(value, list):
        return [mask_all(v) for v in value]
    if isinstance(value, dict):
        return {k: mask_all(v) for k, v in value.items()}
    return value


@dataclass
class ChatLogger:
    directory: Path = DEFAULT_DIRECTORY
    retention_days: int = DEFAULT_RETENTION_DAYS
    enabled: bool = True
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    _purged_on: date | None = field(default=None, repr=False)

    @classmethod
    def from_env(cls) -> "ChatLogger":
        """CHAT_LOG_ENABLED (default 1), CHAT_LOG_DIR (default logs/chats, relative to the
        folder the server starts in), CHAT_LOG_RETENTION_DAYS (default 30)."""
        return cls(
            directory=Path(os.environ.get("CHAT_LOG_DIR", DEFAULT_DIRECTORY)),
            retention_days=int(os.environ.get("CHAT_LOG_RETENTION_DAYS", DEFAULT_RETENTION_DAYS)),
            enabled=os.environ.get("CHAT_LOG_ENABLED", "1").strip().lower() not in {"0", "false", "no", "off"},
        )

    def write(self, record: dict, now: datetime | None = None) -> None:
        """Append one turn. Never raises."""
        if not self.enabled:
            return
        now = now or datetime.now(UTC)
        try:
            line = json.dumps({"v": RECORD_VERSION, "time": now.isoformat(timespec="seconds"), **record},
                              ensure_ascii=False, default=str)
            with self._lock:
                self.directory.mkdir(parents=True, exist_ok=True)
                with open(self.directory / f"chats-{now.date().isoformat()}.jsonl", "a", encoding="utf-8") as f:
                    f.write(line + "\n")
                if self._purged_on != now.date():
                    self._purge(now.date())
        except Exception:
            log.exception("could not write the chat log")

    def purge(self, today: date | None = None) -> list[Path]:
        """Delete log files older than the retention period. Never raises."""
        if not self.enabled:
            return []
        try:
            with self._lock:
                return self._purge(today or datetime.now(UTC).date())
        except Exception:
            log.exception("could not delete old chat logs")
            return []

    def _purge(self, today: date) -> list[Path]:
        self._purged_on = today
        if not self.directory.is_dir():
            return []
        oldest_kept = today - timedelta(days=self.retention_days)
        removed = []
        for path in self.directory.iterdir():
            match = _FILE_NAME.match(path.name)
            if match and date.fromisoformat(match.group(1)) < oldest_kept:
                path.unlink()
                removed.append(path)
        if removed:
            log.info("deleted %d chat log file(s) older than %d days", len(removed), self.retention_days)
        return removed

"""An in-memory ring of recent log records, for the terminal panel on the status page.

Lines are kept as they were logged. Secrets are masked when the page reads them, so a
value that was logged before it became known (or changed) is still hidden.
"""
from __future__ import annotations

import itertools
import json
import logging
import time
from collections import deque
from dataclasses import dataclass

MAX_LINES = 1000
MIN_SECRET_LENGTH = 4  # Masking "1" or "ab" everywhere would wreck the log.
MASK = "***"
# Keys whose values are credentials in hub messages.
SECRET_KEYS = frozenset({"token", "tok", "password", "local_key"})


@dataclass(frozen=True, slots=True)
class LogLine:
    seq: int
    t: float
    level: str
    logger: str
    text: str


class LogBuffer(logging.Handler):
    def __init__(self, max_lines: int = MAX_LINES) -> None:
        super().__init__(level=logging.DEBUG)
        self._lines: deque[LogLine] = deque(maxlen=max_lines)
        self._seq = itertools.count(1)

    def emit(self, record: logging.LogRecord) -> None:
        try:
            text = record.getMessage()
            if record.exc_info:
                text += "\n" + (logging.Formatter().formatException(record.exc_info))
        except Exception:  # A bad format string must not break logging.
            text = str(record.msg)
        self._lines.append(LogLine(next(self._seq), record.created, record.levelname, record.name, text))

    def since(self, after: int = 0, secrets: tuple[str, ...] = ()) -> tuple[list[dict], int]:
        """Lines newer than `after`, with secrets masked, and the newest sequence number."""
        wanted = sorted({s for s in secrets if len(s) >= MIN_SECRET_LENGTH}, key=len, reverse=True)
        out = []
        for line in list(self._lines):
            if line.seq <= after:
                continue
            text = line.text
            for secret in wanted:
                text = text.replace(secret, MASK)
            out.append({"seq": line.seq, "t": line.t, "level": line.level, "logger": line.logger, "text": text})
        last = self._lines[-1].seq if self._lines else after
        return out, max(last, after)

    def clear(self) -> None:
        self._lines.clear()


def redact_json(raw: str) -> str:
    """A hub message as one line of text, with credential values masked."""
    try:
        data = json.loads(raw)
    except ValueError:
        return "<unreadable message>"

    def walk(value):
        if isinstance(value, dict):
            return {k: (MASK if k in SECRET_KEYS and v else walk(v)) for k, v in value.items()}
        if isinstance(value, list):
            return [walk(v) for v in value]
        return value

    text = json.dumps(walk(data), separators=(",", ":"), ensure_ascii=False)
    return text if len(text) <= 600 else text[:599] + "…"  # Photos are base64; don't flood the panel.


BUFFER = LogBuffer()


def install(console_level: int = logging.INFO) -> LogBuffer:
    """Send the agent's own loggers to the buffer at DEBUG, and keep the console at `console_level`.
    Other libraries stay at WARNING, so their debug output (which can hold credentials) never lands here."""
    root = logging.getLogger()
    if BUFFER not in root.handlers:
        root.addHandler(BUFFER)
    for handler in root.handlers:
        if handler is not BUFFER:
            handler.setLevel(console_level)
    logging.getLogger("pumpomatic").setLevel(logging.DEBUG)
    return BUFFER

"""Comment-preserving edits of agent.ini."""

from __future__ import annotations

import os
import re
from pathlib import Path

_SECTION = re.compile(r"^\s*\[([^\]]+)\]")
_KEY = re.compile(r"^(?P<indent>\s*)(?P<key>[^\s=:#;\[][^=:]*?)(?P<sep>[^\S\r\n]*[=:][^\S\r\n]*)(?P<value>.*?)(?P<eol>\r?\n?)$")


def update_ini(text: str, changes: dict[tuple[str, str], str]) -> str:
    """Return text with the (section, key) -> value changes applied.

    Only `key = value` lines whose value differs are rewritten. Missing keys
    are inserted at the end of their section and missing sections are appended.
    Comments, blank lines and ordering are left untouched.
    """
    lines = text.splitlines(keepends=True)
    newline = "\r\n" if "\r\n" in text else "\n"
    # Lookup by (section, lowercase key), the way configparser matches keys.
    pending = {(s, k.lower()): (k, v) for (s, k), v in changes.items()}
    done: set[tuple[str, str]] = set()
    section: str | None = None
    # Last key line (or header) of each section, used as the insert position.
    last_line: dict[str, int] = {}
    order: list[str] = []
    for i, line in enumerate(lines):
        m = _SECTION.match(line)
        if m:
            section = m.group(1)
            if section not in last_line:
                order.append(section)
                last_line[section] = i
            continue
        if section is None:
            continue
        km = _KEY.match(line)
        if not km:
            continue
        last_line[section] = i
        ident = (section, km.group("key").strip().lower())
        if ident in pending and ident not in done:
            done.add(ident)
            new = pending[ident][1]
            if km.group("value") != new:
                lines[i] = f"{km.group('indent')}{km.group('key')}{km.group('sep')}{new}{km.group('eol') or newline}"

    # Group missing keys by section, keeping the caller's order.
    missing: dict[str, list[tuple[str, str]]] = {}
    for ident, (key, value) in pending.items():
        if ident not in done:
            missing.setdefault(ident[0], []).append((key, value))

    inserts: dict[int, list[str]] = {}
    appended: list[str] = []
    for sec, items in missing.items():
        new_lines = [f"{k} = {v}{newline}" for k, v in items]
        if sec in last_line:
            inserts.setdefault(last_line[sec], []).extend(new_lines)
        else:
            appended.append(f"[{sec}]{newline}")
            appended.extend(new_lines)

    out: list[str] = []
    for i, line in enumerate(lines):
        if i in inserts and not line.endswith(("\n", "\r")):
            line += newline
        out.append(line)
        out.extend(inserts.get(i, []))
    if appended:
        if out and not out[-1].endswith(("\n", "\r")):
            out[-1] += newline
        out.extend(appended)
    return "".join(out)


def write_atomic(path: str | Path, text: str) -> None:
    """Write text to path via a temp file in the same directory and os.replace."""
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    try:
        with open(tmp, "w", encoding="utf-8", newline="") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        if os.name == "posix":
            os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise

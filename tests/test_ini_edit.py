"""Property tests for the comment-preserving INI editor."""
from __future__ import annotations

import re

from hypothesis import given, settings, strategies as st

from pumpomatic.agent.ini_edit import update_ini

_NAME = st.from_regex(r"[a-z][a-z0-9_]{0,8}", fullmatch=True)
_VALUE = st.from_regex(r"[A-Za-z0-9][A-Za-z0-9 ._/-]{0,10}[A-Za-z0-9]|[A-Za-z0-9]", fullmatch=True)
_COMMENT = st.from_regex(r"[#;] ?[A-Za-z0-9 =:\[\]]{0,20}", fullmatch=True)
_SECTION_RE = re.compile(r"^\[([^\]]+)\]")
_KEY_RE = re.compile(r"^([^\s=:#;\[][^=:]*?)\s*[=:]\s*(.*)$")


@st.composite
def ini_and_changes(draw):
    sections = draw(st.lists(_NAME, min_size=1, max_size=4, unique=True))
    lines: list[str] = []
    existing: list[tuple[str, str]] = []
    for sec in sections:
        lines += draw(st.lists(st.one_of(_COMMENT, st.just("")), max_size=2))
        lines.append(f"[{sec}]")
        keys = draw(st.lists(_NAME, max_size=4, unique=True))
        for key in keys:
            lines += draw(st.lists(st.one_of(_COMMENT, st.just("")), max_size=2))
            lines.append(f"{key} = {draw(_VALUE)}")
            existing.append((sec, key))
    lines += draw(st.lists(st.one_of(_COMMENT, st.just("")), max_size=2))
    text = "\n".join(lines) + "\n"

    changes: dict[tuple[str, str], str] = {}
    if existing:
        for ident in draw(st.lists(st.sampled_from(existing), max_size=5, unique=True)):
            changes[ident] = draw(_VALUE)
    # New keys in existing sections and keys in a brand new section.
    for sec in draw(st.lists(st.sampled_from(sections), max_size=2)):
        changes[(sec, "zz_new")] = draw(_VALUE)
    if draw(st.booleans()):
        changes[("zz_newsec", "k")] = draw(_VALUE)
    return text, changes


@settings(max_examples=100)
@given(ini_and_changes())
def test_writes_preserve_comments_and_unchanged_lines(case):
    """Feature: agent-web-ui, Property 4: Writes preserve comments and unchanged lines

    **Validates: Requirements 4.2**
    """
    text, changes = case
    out = update_ini(text, changes)
    out_lines = out.splitlines()

    # Every comment, blank and unchanged-key line survives verbatim, in order.
    preserved: list[str] = []
    section = None
    for line in text.splitlines():
        m = _SECTION_RE.match(line)
        if m:
            section = m.group(1)
            preserved.append(line)
            continue
        km = _KEY_RE.match(line) if section else None
        if km:
            new = changes.get((section, km.group(1)))
            if new is not None and new != km.group(2):
                continue  # rewritten on purpose
        preserved.append(line)
    it = iter(out_lines)
    assert all(any(p == o for o in it) for p in preserved)

    # Section order unchanged: input sections come first, in the same order.
    in_secs = [m.group(1) for l in text.splitlines() if (m := _SECTION_RE.match(l))]
    out_secs = [m.group(1) for l in out_lines if (m := _SECTION_RE.match(l))]
    assert out_secs[: len(in_secs)] == in_secs

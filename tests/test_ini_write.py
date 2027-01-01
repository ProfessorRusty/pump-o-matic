"""Example tests for the atomic agent.ini write and secret clearing."""
from __future__ import annotations

import configparser
import os
import stat

import pytest

from pumpomatic.agent import ini_edit
from pumpomatic.agent.ini_edit import update_ini, write_atomic

OLD = "[PLUG]\n# keep me\ndriver = tuya\nlocal_key = abcdefghijklmnop\n"


def test_replace_failure_keeps_old_file_and_leaves_no_tmp(tmp_path, monkeypatch):
    """**Validates: Requirements 4.3**"""
    path = tmp_path / "agent.ini"
    path.write_text(OLD, encoding="utf-8")

    def boom(src, dst):
        raise OSError("disk on fire")

    monkeypatch.setattr(ini_edit.os, "replace", boom)
    with pytest.raises(OSError, match="disk on fire"):
        write_atomic(path, "[PLUG]\ndriver = none\n")

    assert path.read_text(encoding="utf-8") == OLD
    assert sorted(p.name for p in tmp_path.iterdir()) == ["agent.ini"]


@pytest.mark.skipif(os.name != "posix", reason="POSIX file modes only")
def test_written_file_has_mode_600(tmp_path):
    """**Validates: Requirements 4.4**"""
    path = tmp_path / "agent.ini"
    path.write_text(OLD, encoding="utf-8")
    path.chmod(0o644)

    write_atomic(path, "[PLUG]\ndriver = none\n")

    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert path.read_text(encoding="utf-8") == "[PLUG]\ndriver = none\n"
    assert not (tmp_path / "agent.ini.tmp").exists()


def test_clearing_a_secret_writes_an_empty_value(tmp_path):
    """**Validates: Requirements 6.5**"""
    path = tmp_path / "agent.ini"
    path.write_text(OLD, encoding="utf-8")

    write_atomic(path, update_ini(path.read_text(encoding="utf-8"), {("PLUG", "local_key"): ""}))

    cp = configparser.ConfigParser()
    cp.read(path, encoding="utf-8")
    assert cp["PLUG"]["local_key"] == ""
    assert cp["PLUG"]["driver"] == "tuya"
    assert "# keep me" in path.read_text(encoding="utf-8")

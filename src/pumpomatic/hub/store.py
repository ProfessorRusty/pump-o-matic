"""SQLite storage. Small and synchronous: every query here is a single-row lookup."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

from pumpomatic.core.adapter import Identity
from pumpomatic.core.panel import Control, Pumper, Stats
from pumpomatic.core.protocol import Contributor, RunReport

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    id INTEGER PRIMARY KEY,
    created_at REAL NOT NULL
);
-- One account can have a Telegram and a Discord identity (linked with /link).
CREATE TABLE IF NOT EXISTS identities (
    platform TEXT NOT NULL,
    user_id TEXT NOT NULL,
    account_id INTEGER NOT NULL REFERENCES accounts(id),
    name TEXT NOT NULL,
    PRIMARY KEY (platform, user_id)
);
CREATE TABLE IF NOT EXISTS devices (
    id TEXT PRIMARY KEY,
    account_id INTEGER NOT NULL REFERENCES accounts(id),
    name TEXT NOT NULL,
    token_hash TEXT NOT NULL UNIQUE,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS panels (
    id TEXT PRIMARY KEY,
    device_id TEXT NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
    platform TEXT NOT NULL,
    chat_id TEXT NOT NULL,
    message_id TEXT NOT NULL,
    controls TEXT NOT NULL,
    created_at REAL NOT NULL,
    closed INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS panels_by_device ON panels(device_id) WHERE closed = 0;
"""

# Run in order; PRAGMA user_version records how many have run. Append, never edit.
MIGRATIONS = [
    SCHEMA,  # 1: the original tables (IF NOT EXISTS, so safe on databases made before migrations).
    # 2: running stats.
    """
    ALTER TABLE devices ADD COLUMN liters_per_minute REAL;
    ALTER TABLE devices ADD COLUMN stats_since REAL NOT NULL DEFAULT 0;
    CREATE TABLE runs (
        id TEXT PRIMARY KEY,                -- The agent's run id; repeats are ignored.
        device_id TEXT NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
        requested_seconds REAL NOT NULL,
        ran_seconds REAL NOT NULL,
        outcome TEXT NOT NULL,
        finished_at REAL NOT NULL           -- Hub time, so it compares with stats_since.
    );
    CREATE INDEX runs_by_device ON runs(device_id, finished_at);
    -- Who gets credit for a run: one row, or one per burst contributor.
    CREATE TABLE credits (
        run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
        device_id TEXT NOT NULL,
        platform TEXT NOT NULL,
        user_id TEXT NOT NULL,
        name TEXT NOT NULL,
        seconds REAL NOT NULL,
        finished_at REAL NOT NULL
    );
    CREATE INDEX credits_by_device ON credits(device_id, finished_at);
    """,
]


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class Device:
    id: str
    account_id: int
    name: str


@dataclass(frozen=True, slots=True)
class Panel:
    id: str
    device_id: str
    platform: str
    chat_id: str
    message_id: str
    controls: list[Control]


class Store:
    def __init__(self, path: Path | str) -> None:
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self._migrate()

    def _migrate(self) -> None:
        version = self.db.execute("PRAGMA user_version").fetchone()[0]
        for number, script in enumerate(MIGRATIONS[version:], start=version + 1):
            self.db.executescript(f"BEGIN;\n{script}\nPRAGMA user_version = {number};\nCOMMIT;")

    def close(self) -> None:
        self.db.close()

    # ---- accounts ---------------------------------------------------------

    def account_for(self, who: Identity, *, create: bool = True) -> int | None:
        row = self.db.execute(
            "SELECT account_id FROM identities WHERE platform = ? AND user_id = ?", (who.platform, who.user_id)
        ).fetchone()
        if row:
            self.db.execute(
                "UPDATE identities SET name = ? WHERE platform = ? AND user_id = ?", (who.name, who.platform, who.user_id)
            )
            self.db.commit()
            return row["account_id"]
        if not create:
            return None
        with self.db:
            account = self.db.execute("INSERT INTO accounts (created_at) VALUES (?)", (time.time(),)).lastrowid
            self.db.execute(
                "INSERT INTO identities (platform, user_id, account_id, name) VALUES (?, ?, ?, ?)",
                (who.platform, who.user_id, account, who.name),
            )
        return account

    def identities_of(self, account_id: int) -> list[Identity]:
        rows = self.db.execute(
            "SELECT platform, user_id, name FROM identities WHERE account_id = ? ORDER BY platform", (account_id,)
        ).fetchall()
        return [Identity(r["platform"], r["user_id"], r["name"]) for r in rows]

    def merge_accounts(self, keep: int, absorb: int) -> None:
        """Link two accounts: everything `absorb` had (identities, devices) moves to `keep`."""
        if keep == absorb:
            return
        with self.db:
            self.db.execute("UPDATE identities SET account_id = ? WHERE account_id = ?", (keep, absorb))
            self.db.execute("UPDATE devices SET account_id = ? WHERE account_id = ?", (keep, absorb))
            self.db.execute("DELETE FROM accounts WHERE id = ?", (absorb,))

    def detach_identity(self, who: Identity) -> int:
        """Move one identity to a new, empty account. Its old account keeps the devices."""
        with self.db:
            account = self.db.execute("INSERT INTO accounts (created_at) VALUES (?)", (time.time(),)).lastrowid
            self.db.execute(
                "UPDATE identities SET account_id = ? WHERE platform = ? AND user_id = ?",
                (account, who.platform, who.user_id),
            )
        return account

    def identity_names(self, account_id: int, platform: str) -> list[str]:
        rows = self.db.execute(
            "SELECT name FROM identities WHERE account_id = ? AND platform = ?", (account_id, platform)
        ).fetchall()
        return [r["name"] for r in rows]

    def account_name(self, account_id: int) -> str:
        row = self.db.execute("SELECT name FROM identities WHERE account_id = ? LIMIT 1", (account_id,)).fetchone()
        return row["name"] if row else f"account {account_id}"

    # ---- devices ----------------------------------------------------------

    def add_device(self, device_id: str, account_id: int, name: str, token: str) -> Device:
        with self.db:
            self.db.execute(
                "INSERT INTO devices (id, account_id, name, token_hash, created_at) VALUES (?, ?, ?, ?, ?)",
                (device_id, account_id, name, hash_token(token), time.time()),
            )
        return Device(device_id, account_id, name)

    def device_by_token(self, token: str) -> Device | None:
        row = self.db.execute(
            "SELECT id, account_id, name FROM devices WHERE token_hash = ?", (hash_token(token),)
        ).fetchone()
        return Device(row["id"], row["account_id"], row["name"]) if row else None

    def device(self, device_id: str) -> Device | None:
        row = self.db.execute("SELECT id, account_id, name FROM devices WHERE id = ?", (device_id,)).fetchone()
        return Device(row["id"], row["account_id"], row["name"]) if row else None

    def devices_of(self, account_id: int) -> list[Device]:
        rows = self.db.execute(
            "SELECT id, account_id, name FROM devices WHERE account_id = ? ORDER BY created_at", (account_id,)
        ).fetchall()
        return [Device(r["id"], r["account_id"], r["name"]) for r in rows]

    def rename_device(self, device_id: str, name: str) -> None:
        with self.db:
            self.db.execute("UPDATE devices SET name = ? WHERE id = ?", (name, device_id))

    def set_liters_per_minute(self, device_id: str, value: float | None) -> None:
        with self.db:
            self.db.execute("UPDATE devices SET liters_per_minute = ? WHERE id = ?", (value, device_id))

    # ---- stats ------------------------------------------------------------

    def record_run(self, device_id: str, report: RunReport) -> bool:
        """Store a run and credit it. Returns False for a repeat (already stored)."""
        now = time.time()
        shares = report.contributors or [Contributor(requester=report.requester, seconds=report.requested_seconds)]
        requested = sum(c.seconds for c in shares) or 1
        with self.db:
            inserted = self.db.execute(
                "INSERT OR IGNORE INTO runs (id, device_id, requested_seconds, ran_seconds, outcome, finished_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (report.run_id, device_id, report.requested_seconds, report.ran_seconds, report.outcome, now),
            ).rowcount
            if not inserted:
                return False
            self.db.executemany(
                "INSERT INTO credits (run_id, device_id, platform, user_id, name, seconds, finished_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        report.run_id, device_id, c.requester.platform, c.requester.user_id, c.requester.name,
                        report.ran_seconds * c.seconds / requested, now,
                    )
                    for c in shares
                ],
            )
        return True

    def stats(self, device_id: str, top: int = 3) -> Stats:
        device = self.db.execute(
            "SELECT liters_per_minute, stats_since FROM devices WHERE id = ?", (device_id,)
        ).fetchone()
        if device is None:
            return Stats()
        since = device["stats_since"]
        totals = self.db.execute(
            "SELECT COUNT(*) AS runs, COALESCE(SUM(ran_seconds), 0) AS seconds FROM runs"
            " WHERE device_id = ? AND finished_at >= ?",
            (device_id, since),
        ).fetchone()
        # One row per person: linked identities share an account, so they count together,
        # and earlier credits join up as soon as someone links. Pressers without an account
        # count by platform id. With one max() aggregate, SQLite takes the bare `name` from
        # that row: the newest name, on whichever platform they last pumped from.
        ranked = self.db.execute(
            "SELECT c.name, SUM(c.seconds) AS seconds, GROUP_CONCAT(DISTINCT c.platform) AS platforms,"
            " MAX(c.rowid) FROM credits AS c"
            " LEFT JOIN identities AS i ON i.platform = c.platform AND i.user_id = c.user_id"
            " WHERE c.device_id = ? AND c.finished_at >= ?"
            " GROUP BY COALESCE('account:' || i.account_id, c.platform || ':' || c.user_id)"
            " ORDER BY seconds DESC, c.name LIMIT ?",
            (device_id, since, top),
        ).fetchall()
        return Stats(
            total_seconds=totals["seconds"],
            runs=totals["runs"],
            liters_per_minute=device["liters_per_minute"],
            top=[Pumper(r["name"], r["seconds"], tuple(sorted(r["platforms"].split(",")))) for r in ranked],
            since=since,
        )

    def reset_stats(self, device_id: str) -> None:
        """Start counting from now. Old runs stay in the database."""
        with self.db:
            self.db.execute("UPDATE devices SET stats_since = ? WHERE id = ?", (time.time(), device_id))

    def delete_device(self, device_id: str) -> None:
        with self.db:
            self.db.execute("DELETE FROM devices WHERE id = ?", (device_id,))

    # ---- panels -----------------------------------------------------------

    def add_panel(self, panel: Panel) -> None:
        with self.db:
            self.db.execute(
                "INSERT INTO panels (id, device_id, platform, chat_id, message_id, controls, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    panel.id,
                    panel.device_id,
                    panel.platform,
                    panel.chat_id,
                    panel.message_id,
                    json.dumps([c.to_dict() for c in panel.controls]),
                    time.time(),
                ),
            )

    def panel(self, panel_id: str) -> Panel | None:
        row = self.db.execute("SELECT * FROM panels WHERE id = ? AND closed = 0", (panel_id,)).fetchone()
        return self._panel(row) if row else None

    def open_panels(self, device_id: str) -> list[Panel]:
        rows = self.db.execute("SELECT * FROM panels WHERE device_id = ? AND closed = 0", (device_id,)).fetchall()
        return [self._panel(r) for r in rows]

    def open_panels_in_chat(self, device_id: str, platform: str, chat_id: str) -> list[Panel]:
        rows = self.db.execute(
            "SELECT * FROM panels WHERE device_id = ? AND platform = ? AND chat_id = ? AND closed = 0",
            (device_id, platform, chat_id),
        ).fetchall()
        return [self._panel(r) for r in rows]

    def open_panels_in_chat_any(self, platform: str, chat_id: str) -> list[Panel]:
        rows = self.db.execute(
            "SELECT * FROM panels WHERE platform = ? AND chat_id = ? AND closed = 0 ORDER BY created_at",
            (platform, chat_id),
        ).fetchall()
        return [self._panel(r) for r in rows]

    def close_panel(self, panel_id: str) -> None:
        with self.db:
            self.db.execute("UPDATE panels SET closed = 1 WHERE id = ?", (panel_id,))

    @staticmethod
    def _panel(row: sqlite3.Row) -> Panel:
        controls = [Control(**c) for c in json.loads(row["controls"])]
        return Panel(row["id"], row["device_id"], row["platform"], row["chat_id"], row["message_id"], controls)

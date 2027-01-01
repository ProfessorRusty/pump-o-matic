import sqlite3
import time

import pytest

from pumpomatic.core import protocol as p
from pumpomatic.core.adapter import Identity
from pumpomatic.core.panel import Pumper, Stats, render_text, stats_lines
from pumpomatic.hub.store import MIGRATIONS, SCHEMA, Store

AMY = p.Requester(platform="telegram", user_id="1", name="@amy")
BOB = p.Requester(platform="telegram", user_id="2", name="@bob")
AMY_DISCORD = p.Requester(platform="discord", user_id="900", name="Amy")


def ranking(stats):
    return [(pumper.name, pumper.seconds) for pumper in stats.top]


def report(run_id, who, ran, contributors=()):
    return p.RunReport(
        run_id=run_id, requester=who, contributors=list(contributors), requested_seconds=ran,
        ran_seconds=ran, outcome="finished", finished_at=time.time(),
    )


@pytest.fixture
def store(tmp_path):
    store = Store(tmp_path / "hub.db")
    account = store.account_for(Identity("telegram", "1", "@amy"))
    store.add_device("d1", account, "Pump", "token")
    store.set_liters_per_minute("d1", 1.3)
    yield store
    store.close()


def test_totals_and_ranking(store):
    assert store.record_run("d1", report("r1", AMY, 10))
    assert store.record_run("d1", report("r2", BOB, 30))
    assert store.record_run("d1", report("r3", AMY.model_copy(update={"name": "@amy_new"}), 5))
    assert not store.record_run("d1", report("r1", AMY, 10))  # A resent report counts once.
    stats = store.stats("d1")
    assert stats.runs == 3 and stats.total_seconds == 45
    assert ranking(stats) == [("@bob", 30), ("@amy_new", 15)]  # Grouped by id, newest name.


def test_burst_credit_is_split_by_share(store):
    shares = [p.Contributor(requester=AMY, seconds=3), p.Contributor(requester=BOB, seconds=1)]
    run = report("r1", AMY, 4, shares).model_copy(update={"ran_seconds": 2})  # Stopped halfway.
    store.record_run("d1", run)
    assert dict(ranking(store.stats("d1"))) == {"@amy": 1.5, "@bob": 0.5}


def test_reset_counts_from_now(store):
    store.record_run("d1", report("r1", AMY, 10))
    store.reset_stats("d1")
    assert store.stats("d1").total_seconds == 0 and ranking(store.stats("d1")) == []
    time.sleep(0.01)
    store.record_run("d1", report("r2", BOB, 2))
    assert ranking(store.stats("d1")) == [("@bob", 2)]


def test_migrates_a_database_from_before_stats(tmp_path):
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.executescript(SCHEMA)  # What the first scaffold created: no user_version.
    old.execute("INSERT INTO accounts (id, created_at) VALUES (1, 0)")
    old.execute("INSERT INTO devices (id, account_id, name, token_hash, created_at) VALUES ('d1', 1, 'Pump', 'h', 0)")
    old.commit()
    old.close()
    store = Store(path)
    assert store.db.execute("PRAGMA user_version").fetchone()[0] == len(MIGRATIONS)
    assert store.record_run("d1", report("r1", AMY, 3))
    assert store.stats("d1").total_seconds == 3
    store.close()
    Store(path).close()  # Reopening runs nothing twice.


def test_panel_shows_v2_style_stats():
    stats = Stats(
        total_seconds=63,
        liters_per_minute=1.3,
        top=[Pumper("@bob", 40, ("telegram",)), Pumper("@amy", 23, ("discord", "telegram"))],
    )
    assert stats_lines(stats) == [
        "Total on time: 1m 3s",
        "Air pumped: 1.37 L (0.36 gal)",
        "",
        "🏆 Top pumpers",
        "1. ✈️ @bob: 40s · 0.87 L (0.23 gal)",
        "2. 🎮✈️ @amy: 23s · 0.50 L (0.13 gal)",
    ]
    assert "Air pumped" not in "\n".join(stats_lines(Stats(total_seconds=5)))  # No flow rate set.
    assert stats_lines(Stats(total_seconds=5, top=[Pumper("@bob", 5, ())]))[-1] == "1. @bob: 5s"  # No flow rate.
    assert "Top pumpers" in render_text("Pump", False, None, stats)  # Still shown while offline.


def test_linked_accounts_count_as_one_pumper(store):
    store.record_run("d1", report("r1", AMY, 10))
    store.record_run("d1", report("r2", AMY_DISCORD, 5))
    assert len(store.stats("d1").top) == 2  # Not linked yet: two people.
    amy = store.account_for(Identity("telegram", "1", "@amy"))
    discord_amy = store.account_for(Identity("discord", "900", "Amy"))
    store.merge_accounts(keep=amy, absorb=discord_amy)
    [pumper] = store.stats("d1").top  # Earlier credits join up too.
    assert (pumper.name, pumper.seconds, pumper.platforms) == ("Amy", 15, ("discord", "telegram"))
    assert pumper.label == "🎮✈️ Amy"


def test_merge_moves_identities_and_devices(store):
    amy = store.account_for(Identity("telegram", "1", "@amy"))
    other = store.account_for(Identity("discord", "900", "Amy"))
    store.add_device("d2", other, "Second", "token2")
    store.merge_accounts(keep=amy, absorb=other)
    assert {d.id for d in store.devices_of(amy)} == {"d1", "d2"}
    assert {i.platform for i in store.identities_of(amy)} == {"discord", "telegram"}
    new = store.detach_identity(Identity("discord", "900", "Amy"))
    assert store.devices_of(new) == [] and len(store.devices_of(amy)) == 2  # Devices stay put.

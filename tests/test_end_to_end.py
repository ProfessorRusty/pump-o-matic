"""Hub and agent over a real WebSocket, with a fake chat platform instead of Telegram."""

import asyncio
import time
import types

import pytest
from aiohttp.test_utils import TestServer

from pumpomatic.agent.camera import StubCamera
from pumpomatic.agent.client import AgentClient
from pumpomatic.agent.plug import StubPlug
from pumpomatic.agent.pump import PumpQueue
from pumpomatic.agent.settings import TokenStore
from pumpomatic.core.adapter import Identity
from pumpomatic.core.panel import PanelView
from pumpomatic.hub.__main__ import build_web_app
from pumpomatic.hub.devices import DeviceHub
from pumpomatic.hub.service import Service
from pumpomatic.hub.store import Store

OWNER = Identity("fake", "1", "@owner")
GUEST = Identity("fake", "2", "@guest")
CHAT = "-100"


class FakeChat:
    def __init__(self, platform="fake"):
        self.platform = platform
        self.panels: dict[str, PanelView] = {}
        self.photos: list[tuple[str, bytes, str]] = []
        self.texts: list[str] = []
        self.closed: list[str] = []

    async def send_panel(self, chat_id, view):
        message_id = str(len(self.panels) + 1)
        self.panels[message_id] = view
        return message_id

    async def edit_panel(self, chat_id, message_id, view):
        self.panels[message_id] = view
        return True

    async def close_panel(self, chat_id, message_id, text):
        self.closed.append(message_id)

    async def send_photo(self, chat_id, photo, caption, reply_to=None):
        self.photos.append((chat_id, photo, caption))

    async def send_text(self, chat_id, text, reply_to=None):
        self.texts.append(text)


async def eventually(condition, timeout=5.0):
    async with asyncio.timeout(timeout):
        while not condition():
            await asyncio.sleep(0.02)


def token_for(view: PanelView, label: str) -> str:
    return next(b.token for row in view.rows for b in row if b.label == label)


@pytest.fixture
async def system(tmp_path):
    store = Store(tmp_path / "hub.db")
    devices = DeviceHub(store)
    service = Service(store, devices, press_cooldown=0)
    chat = FakeChat()
    service.add_adapter(chat)
    server = TestServer(build_web_app(devices))
    await server.start_server()

    plug = StubPlug()
    pump = PumpQueue(plug, max_seconds=5, max_per_user=3, gap_seconds=0)
    await pump.start()
    client = AgentClient(
        url=str(server.make_url("/agent")).replace("http", "ws"),
        name="Test pump",
        tokens=TokenStore(tmp_path / "agent-state.json"),
        pump=pump,
        camera=StubCamera(8, 8),
        buttons=("0.2", "1"),
        liters_per_minute=1.3,
    )
    task = asyncio.create_task(client.run_forever())
    yield service, chat, client, plug, devices
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    await pump.close()
    await service.close()
    await server.close()
    store.close()


async def pair(service, client):
    await eventually(lambda: client.status.pairing_code)
    assert service.pair(OWNER, "nope").startswith("That code is unknown or has expired")
    reply = service.pair(OWNER, client.status.pairing_code.lower())  # Codes are case-insensitive.
    assert "is paired" in reply
    await eventually(lambda: client.status.paired)


async def test_pair_publish_press(system):
    service, chat, client, plug, devices = system
    await pair(service, client)
    assert "online" in service.list_devices(OWNER)

    assert await service.publish_panel(GUEST, CHAT) is not None  # Guests own nothing.
    assert await service.publish_panel(OWNER, CHAT) is None
    view = chat.panels["1"]

    toast = await service.press(GUEST, token_for(view, "📸 Photo"))
    assert toast.text == "Photo taken, and it's on its way. Smile for the lab! 📸"
    await eventually(lambda: chat.photos)
    assert chat.photos[0][1].startswith(b"\x89PNG") and "@guest" in chat.photos[0][2]

    toast = await service.press(GUEST, token_for(view, "⚡ 0.2s"))
    assert "Locked in" in toast.text
    await eventually(lambda: "on" in plug.history)
    await eventually(lambda: "@guest" in chat.panels["1"].text)  # The panel shows the queue.
    await eventually(lambda: not plug.is_on and plug.history[-1] == "off")

    toast = await service.press(GUEST, token_for(view, "⏹ Stop"))
    assert toast.alert and "owner" in toast.text
    assert (await service.press(OWNER, token_for(view, "⏹ Stop"))).text.startswith("Stopped")

    assert (await service.press(GUEST, "p:unknown:0")).alert


async def test_reconnect_uses_token_and_disconnect_stops_pump(system):
    service, chat, client, plug, devices = system
    await pair(service, client)
    assert await service.publish_panel(OWNER, CHAT) is None
    await service.press(GUEST, token_for(chat.panels["1"], "⚡ 1s"))
    await eventually(lambda: plug.is_on)

    # Drop the link from the hub side: the agent must switch off at once.
    device_id = next(iter(devices._online))
    devices.disconnect(device_id)
    await eventually(lambda: not plug.is_on)
    assert not client.pump.snapshot().accepting

    # It comes back with its saved token, no new pairing code.
    await eventually(lambda: devices.is_online(device_id))
    await eventually(lambda: client.pump.snapshot().accepting)
    assert client.status.pairing_code == ""
    await eventually(lambda: "online" in chat.panels["1"].text)


async def test_replacing_a_panel_closes_the_old_one(system):
    service, chat, client, plug, devices = system
    await pair(service, client)
    await service.publish_panel(OWNER, CHAT)
    await service.publish_panel(OWNER, CHAT)
    await eventually(lambda: chat.closed == ["1"])
    assert (await service.press(GUEST, token_for(chat.panels["1"], "📸 Photo"))).alert


async def test_stats_reach_the_panel_and_survive_a_disconnect(system):
    service, chat, client, plug, devices = system
    await pair(service, client)
    await service.publish_panel(OWNER, CHAT)
    await service.press(GUEST, token_for(chat.panels["1"], "⚡ 0.2s"))
    await eventually(lambda: "1. @guest: 0s" in chat.panels["1"].text)
    assert "Air pumped:" in chat.panels["1"].text

    # A run cut short by a lost connection is still counted once the agent is back.
    await service.press(OWNER, token_for(chat.panels["1"], "⚡ 1s"))
    await eventually(lambda: plug.is_on)
    device_id = next(iter(devices._online))
    devices.disconnect(device_id)
    await eventually(lambda: devices.is_online(device_id))
    await eventually(lambda: service.store.stats(device_id).runs == 2)

    text = service.stats(GUEST, CHAT)  # Anyone in the chat can ask.
    assert "Test pump" in text and "Runs: 2" in text and "@owner" in text and "@guest" in text
    assert "no devices" in service.reset_stats(GUEST)  # Only the owner can reset.
    assert "zero" in service.reset_stats(OWNER)
    assert "Runs: 0" in service.stats(GUEST, CHAT)
    await eventually(lambda: "Top pumpers" not in chat.panels["1"].text)


async def test_hub_shutdown_drops_agents_at_once_without_touching_panels(system):
    service, chat, client, plug, devices = system
    await pair(service, client)
    await service.publish_panel(OWNER, CHAT)
    await service.press(GUEST, token_for(chat.panels["1"], "⚡ 1s"))
    await eventually(lambda: plug.is_on)
    before = chat.panels["1"]
    await service.close()
    await devices.close_all()
    await eventually(lambda: not plug.is_on, timeout=2)
    await asyncio.sleep(1.2)  # Longer than one edit gap.
    assert chat.panels["1"] is before  # No "offline" edit through a bot that is shutting down.


async def test_only_listed_owners_can_pair(system):
    service, chat, client, plug, devices = system
    service.allowed_owners = {"fake": frozenset({OWNER.user_id})}
    await eventually(lambda: client.status.pairing_code)
    refusal = service.pair(GUEST, client.status.pairing_code)
    assert "only pairs pumps for its owners" in refusal and GUEST.user_id in refusal  # Tells them their id.
    assert not client.status.paired  # The code is still usable by a real owner.
    assert "is paired" in service.pair(OWNER, client.status.pairing_code)


async def test_unpaired_agents_are_capped(system, monkeypatch):
    service, chat, client, plug, devices = system
    import aiohttp
    from pumpomatic.core import protocol as p
    monkeypatch.setattr("pumpomatic.hub.devices.MAX_PENDING", 1)
    await eventually(lambda: client.status.pairing_code)  # Fills the only slot.
    async with aiohttp.ClientSession() as session:
        async with session.ws_connect(client.url) as ws:
            await ws.send_str(p.dump(p.Hello(name="spam", actions=[])))
            reply = p.parse_hub_message((await ws.receive()).data)
    assert isinstance(reply, p.Rejected) and "Too many" in reply.reason


async def test_pump_command_queues_a_run_with_a_message(system):
    service, chat, client, plug, devices = system
    await pair(service, client)
    assert "No lab bench" in await service.pump(GUEST, CHAT, ["1"])  # No panel here yet.
    await service.publish_panel(OWNER, CHAT)

    reply = await service.pump(GUEST, CHAT, ["0.2", "here", "we\n", "go"])
    assert reply.startswith("Locked in: 0.2s")
    await eventually(lambda: "@guest: 0.2s - here we go" in chat.panels["1"].text)
    await eventually(lambda: plug.history.count("on") == 1 and not plug.is_on)

    await service.press(OWNER, token_for(chat.panels["1"], "⏸ Pause"))  # Keep the next run waiting.
    long = await service.pump(OWNER, CHAT, ["0.2", "x" * 60])
    assert long.startswith("Locked in")
    await eventually(lambda: "1. @owner: 0.2s - " + "x" * 40 + "\n" in chat.panels["1"].text)
    assert "x" * 41 not in chat.panels["1"].text  # Trimmed to 40, as in v2.


async def test_first_press_never_waits_even_just_after_boot(system, monkeypatch):
    """time.monotonic() counts from boot, so on a fresh machine it can be smaller than the cooldown."""
    import pumpomatic.hub.service as service_module

    clock = [5.0]  # Five seconds after boot.
    fake_time = types.SimpleNamespace(monotonic=lambda: clock[0], strftime=time.strftime, localtime=time.localtime)
    monkeypatch.setattr(service_module, "time", fake_time)
    service, chat, client, plug, devices = system
    await pair(service, client)
    await service.publish_panel(OWNER, CHAT)
    service.press_cooldown = 60
    assert (await service.pump(GUEST, CHAT, ["0.2"])).startswith("Locked in")
    assert "try again in 60s" in await service.pump(GUEST, CHAT, ["0.2"])
    clock[0] += 61
    assert (await service.pump(GUEST, CHAT, ["0.2"])).startswith("Locked in")


async def test_pump_command_refusals(system):
    service, chat, client, plug, devices = system
    await pair(service, client)
    await service.publish_panel(OWNER, CHAT)
    assert (await service.pump(GUEST, CHAT, [])).startswith("Tell me how long")
    assert (await service.pump(GUEST, CHAT, ["lots"])).startswith("Tell me how long")
    assert "at most 1" in await service.pump(GUEST, CHAT, ["2"])  # Longest button is 1s.
    assert "at most 1" in await service.pump(GUEST, CHAT, ["0"])
    for odd in ("nan", "inf", "-1"):
        assert "at most 1" in await service.pump(GUEST, CHAT, [odd])
    service.press_cooldown = 60
    assert (await service.pump(GUEST, CHAT, ["0.2"])).startswith("Locked in")
    assert "Patience" in await service.pump(GUEST, CHAT, ["0.2"])  # Shares the button cooldown.
    devices.disconnect(next(iter(devices._online)))
    await eventually(lambda: not devices._online)
    assert "offline" in await service.pump(OWNER, CHAT, ["0.2"])


async def test_the_hub_words_what_the_agent_did(system, monkeypatch):
    from pumpomatic.hub import wording

    monkeypatch.setitem(wording.AGENT_RESULTS, "queued", "Spot {position}, {seconds:g}s.")
    monkeypatch.setitem(wording.AGENT_RESULTS, "limit_reached", "Easy: {mine} of {max}.")
    service, chat, client, plug, devices = system
    await pair(service, client)
    await service.publish_panel(OWNER, CHAT)
    client.pump.pause()  # Keep runs waiting, so the limit is reached.
    assert await service.pump(GUEST, CHAT, ["0.2"]) == "Spot 1, 0.2s."
    for _ in range(2):
        await service.pump(GUEST, CHAT, ["0.2"])
    assert await service.pump(GUEST, CHAT, ["0.2"]) == "Easy: 3 of 3."


async def test_pump_command_with_two_pumps_in_one_chat(system):
    service, chat, client, plug, devices = system
    await pair(service, client)
    await service.publish_panel(OWNER, CHAT)  # Message "1": Test pump, owned by @owner.
    from pumpomatic.core.panel import build_controls
    from pumpomatic.hub.store import Panel
    guest_account = service.store.account_for(GUEST)
    service.store.add_device("spare1", guest_account, "Spare pump", "spare-token")  # @guest's, offline.
    controls = build_controls(devices.connection(next(iter(devices._online))).actions)
    service.store.add_panel(Panel("sparepnl", "spare1", "fake", CHAT, "99", controls))

    refusal = await service.pump(GUEST, CHAT, ["0.2"])
    assert "several here (Spare pump, Test pump)" in refusal and "/pump all" in refusal

    # Reply to a panel.
    assert (await service.pump(GUEST, CHAT, ["0.2", "hi"], reply_to="1")).startswith("Locked in")
    assert "Spare pump is offline" in await service.pump(GUEST, CHAT, ["0.2"], reply_to="99")
    assert "several here" in await service.pump(GUEST, CHAT, ["0.2"], reply_to="12345")  # Not a panel.

    # Target an owner.
    assert (await service.pump(GUEST, CHAT, ["@OWNER", "0.2", "yo"])).startswith("Locked in")  # Any case.
    assert "Spare pump is offline" in await service.pump(OWNER, CHAT, ["@guest", "0.2"])
    assert "@nobody has no pump in this chat" in await service.pump(GUEST, CHAT, ["@nobody", "0.2"])
    assert (await service.pump(GUEST, CHAT, ["@owner"])).startswith("Tell me how long")

    # Every pump. Paused, so the run waits on the panel where we can see it.
    await service.press(OWNER, token_for(chat.panels["1"], "⏸ Pause"))
    everyone = await service.pump(OWNER, CHAT, ["all", "0.2", "together"])
    assert "• Spare pump is offline." in everyone and "• Test pump: Locked in: 0.2s" in everyone
    await eventually(lambda: "together" in chat.panels["1"].text)


async def test_owner_with_two_pumps_in_one_chat_must_reply(system):
    service, chat, client, plug, devices = system
    await pair(service, client)
    await service.publish_panel(OWNER, CHAT)
    from pumpomatic.hub.store import Panel
    service.store.add_device("spare2", service.store.account_for(OWNER), "Spare pump", "t2")
    service.store.add_panel(Panel("sparep2", "spare2", "fake", CHAT, "98", []))
    assert "@owner has several pumps here (Spare pump, Test pump)" in await service.pump(GUEST, CHAT, ["@owner", "1"])


# ---- a second platform, account linking ----------------------------------------

OTHER_OWNER = Identity("other", "7", "Owner Two")  # The owner, on a second platform.
OTHER_CHAT = "555"


def link_code(reply: str) -> str:
    return reply.split("Your link code: ")[1].split()[0]


async def test_linked_account_controls_the_pump_from_both_platforms(system):
    service, chat, client, plug, devices = system
    other = FakeChat("other")
    service.add_adapter(other)
    await pair(service, client)
    await service.publish_panel(OWNER, CHAT)
    assert "no devices" in (await service.publish_panel(OTHER_OWNER, OTHER_CHAT) or "").lower()

    code = link_code(service.link(OWNER))
    assert "another platform" in service.link(OWNER, code)  # Must come from the other side.
    assert service.link(OTHER_OWNER, code.lower()).startswith("Linked. ")
    assert "unknown or expired" in service.link(OTHER_OWNER, code)  # Single use.
    assert "Test pump" in service.list_devices(OTHER_OWNER) and "@owner on Fake" in service.list_devices(OTHER_OWNER)

    assert await service.publish_panel(OTHER_OWNER, OTHER_CHAT) is None  # A panel on each platform.
    await service.press(GUEST, token_for(chat.panels["1"], "⚡ 1s"))
    await eventually(lambda: "@guest" in other.panels["1"].text)  # One state change refreshes both.
    assert (await service.press(OTHER_OWNER, token_for(other.panels["1"], "⏹ Stop"))).text.startswith("Stopped")

    assert "Unlinked" in service.unlink(OTHER_OWNER)
    assert "owner" in (await service.press(OTHER_OWNER, token_for(other.panels["1"], "⏹ Stop"))).text
    assert "isn't linked" in service.unlink(OTHER_OWNER)


async def test_link_refuses_a_second_identity_on_one_platform(system):
    service, chat, client, plug, devices = system
    service.link(OTHER_OWNER, link_code(service.link(OWNER)))
    stranger = Identity("other", "8", "Someone else")
    assert "only one per platform" in service.link(stranger, link_code(service.link(OWNER)))


async def test_a_linked_owner_may_pair_from_an_unlisted_platform(system):
    service, chat, client, plug, devices = system
    service.allowed_owners = {"fake": frozenset({OWNER.user_id})}
    await eventually(lambda: client.status.pairing_code)
    assert "/link" in service.pair(OTHER_OWNER, client.status.pairing_code)  # Points at linking.
    service.link(OTHER_OWNER, link_code(service.link(OWNER)))
    assert "is paired" in service.pair(OTHER_OWNER, client.status.pairing_code)


async def test_runs_carry_the_account_so_linked_presses_count_once(system):
    service, chat, client, plug, devices = system
    await pair(service, client)
    service.link(OTHER_OWNER, link_code(service.link(OWNER)))
    other = FakeChat("other")
    service.add_adapter(other)
    await service.publish_panel(OWNER, CHAT)
    await service.publish_panel(OTHER_OWNER, OTHER_CHAT)
    await service.press(OWNER, token_for(chat.panels["1"], "⏸ Pause"))
    for _ in range(2):
        assert "Locked in" in (await service.press(OWNER, token_for(chat.panels["1"], "⚡ 1s"))).text
    assert "Locked in" in (await service.press(OTHER_OWNER, token_for(other.panels["1"], "⚡ 1s"))).text
    refused = await service.press(OTHER_OWNER, token_for(other.panels["1"], "⚡ 1s"))
    assert "You already have 3 in the queue" in refused.text  # max_per_user=3 across both platforms.
    keys = {entry.requester.key for entry in client.pump.snapshot().queue}
    assert len(keys) == 1 and keys.pop().startswith("account:")


async def test_pump_on_picks_a_pump_by_id_or_name(system):
    service, chat, client, plug, devices = system
    await pair(service, client)
    assert "No lab bench" in await service.pump_on(GUEST, CHAT, 0.2)
    await service.publish_panel(OWNER, CHAT)
    [(device_id, label)] = service.pump_choices("fake", CHAT)
    assert label == "Test pump (@owner)"  # Only one pump: no "all" choice.
    assert (await service.pump_on(GUEST, CHAT, 0.2, "hi", device=device_id)).startswith("Locked in")
    service._last_press.clear()
    assert (await service.pump_on(GUEST, CHAT, 0.2, device="test PUMP")).startswith("Locked in")
    service._last_press.clear()
    assert "pump called" in await service.pump_on(GUEST, CHAT, 0.2, device="nope")
    assert (await service.pump_on(GUEST, CHAT, 0.2, device="all")).startswith("Locked in")


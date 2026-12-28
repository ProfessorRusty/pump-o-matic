"""TuyaPlug against a fake tinytuya module. No network, no hardware."""

import sys
import types

import pytest

from pumpomatic.agent.plug import TuyaPlug
from pumpomatic.agent.settings import load_settings

KEY = "0123456789abcdef"


class FakeOutlet:
    """Answers like a tinytuya OutletDevice. Tests change `on_reply` and friends."""

    def __init__(self, dev_id, address, local_key, version, **kwargs):
        self.args = (dev_id, address, local_key, version)
        self.on = True  # Plugs can be on at startup; the agent must not trust that.
        self.closed = False
        self.status_reply = None  # None: report the real state.
        self.off_reply = "state"  # "state", None (no reply) or a dict to return as is.
        self.stuck_on = False

    def status(self):
        return self.status_reply if self.status_reply is not None else {"dps": {"1": self.on, "9": 0}}

    def turn_on(self):
        self.on = True
        return {"dps": {"1": True}}

    def turn_off(self):
        if not self.stuck_on:
            self.on = False
        if self.off_reply == "state":
            return {"dps": {"1": self.on}}
        return self.off_reply

    def close(self):
        self.closed = True


@pytest.fixture
def tinytuya(monkeypatch):
    module = types.SimpleNamespace(devices=[], scans=[])

    def outlet(*args, **kwargs):
        device = FakeOutlet(*args, **kwargs)
        module.devices.append(device)
        return device

    def find_device(dev_id=None, address=None):
        module.scans.append((dev_id, address))
        if dev_id == "found-id":
            return {"ip": address or "192.168.1.77", "version": "3.4", "id": dev_id}
        return {"ip": None, "version": None, "id": None}

    module.OutletDevice = outlet
    module.find_device = find_device
    monkeypatch.setitem(sys.modules, "tinytuya", module)
    return module


async def test_connects_with_ip_and_version_without_scanning(tinytuya):
    plug = TuyaPlug("abc", KEY, "192.168.1.50", "3.3")
    await plug.connect()
    assert tinytuya.scans == []
    assert tinytuya.devices[0].args == ("abc", "192.168.1.50", KEY, 3.3)
    await plug.turn_off()
    assert not tinytuya.devices[0].on
    await plug.close()
    assert tinytuya.devices[0].closed


async def test_finds_ip_and_version_by_scanning(tinytuya):
    plug = TuyaPlug("found-id", KEY)
    await plug.connect()
    assert tinytuya.scans == [("found-id", None)]
    assert tinytuya.devices[0].args[1:] == ("192.168.1.77", KEY, 3.4)
    await plug.close()


async def test_missing_device_names_the_setting(tinytuya):
    with pytest.raises(OSError, match="PLUG.device_id"):
        await TuyaPlug("nobody", KEY).connect()


async def test_wrong_key_says_what_to_check(tinytuya):
    plug = TuyaPlug("abc", KEY, "192.168.1.50", "3.3")
    original = tinytuya.OutletDevice

    def bad_key(*args, **kwargs):
        device = original(*args, **kwargs)
        device.status_reply = {"Error": "Check device key or version", "Err": "914", "Payload": None}
        return device

    tinytuya.OutletDevice = bad_key
    with pytest.raises(OSError, match="PLUG.local_key"):
        await plug.connect()
    assert tinytuya.devices[0].closed


async def test_refuses_a_device_without_a_switch(tinytuya):
    original = tinytuya.OutletDevice

    def bulb(*args, **kwargs):
        device = original(*args, **kwargs)
        device.status_reply = {"dps": {"20": True}}
        return device

    tinytuya.OutletDevice = bulb
    with pytest.raises(OSError, match="single plug"):
        await TuyaPlug("abc", KEY, "192.168.1.50", "3.3").connect()


async def test_switch_off_without_a_reply_asks_for_the_state(tinytuya):
    plug = TuyaPlug("abc", KEY, "192.168.1.50", "3.3")
    await plug.connect()
    tinytuya.devices[0].off_reply = None
    await plug.turn_off()  # Confirmed by status().
    await plug.close()


async def test_unconfirmed_switch_off_raises(tinytuya):
    """The pump queue turns this into its fault latch."""
    plug = TuyaPlug("abc", KEY, "192.168.1.50", "3.3")
    await plug.connect()
    await plug.turn_on()
    tinytuya.devices[0].stuck_on = True
    with pytest.raises(OSError, match="did not confirm"):
        await plug.turn_off()
    tinytuya.devices[0].off_reply = {"Error": "Network Error: Device Unreachable", "Err": "905", "Payload": None}
    with pytest.raises(OSError, match="Unreachable"):
        await plug.turn_off()
    await plug.close()


def _ini(tmp_path, plug: str):
    path = tmp_path / "agent.ini"
    path.write_text("[PLUG]\n" + plug)
    return path


def test_tuya_settings(tmp_path):
    s = load_settings(_ini(tmp_path, f"driver = tuya\ndevice_id = abc\nlocal_key = {KEY}\nip = 10.0.0.9\n"))
    assert (s.plug_driver, s.tuya_device_id, s.tuya_local_key, s.plug_ip, s.tuya_version) == (
        "tuya", "abc", KEY, "10.0.0.9", ""
    )


@pytest.mark.parametrize(
    ("plug", "message"),
    [
        (f"driver = tuya\nlocal_key = {KEY}\n", "device_id"),
        ("driver = tuya\ndevice_id = abc\nlocal_key = short\n", "local_key"),
        (f"driver = tuya\ndevice_id = abc\nlocal_key = {KEY}\nversion = 3.6\n", "PLUG.version"),
    ],
)
def test_tuya_settings_are_checked(tmp_path, plug, message):
    with pytest.raises(SystemExit, match=message):
        load_settings(_ini(tmp_path, plug))

"""/unpair with no name: a button per device, so same-named pumps can be told apart."""
import pytest

from pumpomatic.core.adapter import Identity
from pumpomatic.hub.devices import DeviceHub
from pumpomatic.hub.service import Service
from pumpomatic.hub.store import Store

OWNER = Identity("fake", "1", "@owner")
GUEST = Identity("fake", "2", "@guest")


@pytest.fixture
def service(tmp_path):
    store = Store(tmp_path / "hub.db")
    yield Service(store, DeviceHub(store), press_cooldown=0)
    store.close()


def add(service, name, device_id):
    account = service.store.account_for(OWNER)
    service.store.add_device(device_id, account, name, "tok-" + device_id)


def test_no_devices_gives_a_plain_message(service):
    assert "no devices" in service.unpair_picker(OWNER)


def test_same_named_devices_get_distinct_buttons(service):
    add(service, "Big Pump", "aaaa11111111")
    add(service, "Big Pump", "bbbb22222222")
    view = service.unpair_picker(OWNER)
    labels = [b.label for row in view.rows for b in row]
    assert labels == ["🗑 Big Pump …1111", "🗑 Big Pump …2222"]
    assert "(id …2222)" in view.text


async def test_button_removes_exactly_that_device(service):
    add(service, "Big Pump", "aaaa11111111")
    add(service, "Big Pump", "bbbb22222222")
    view = service.unpair_picker(OWNER)
    toast = await service.press(OWNER, view.rows[1][0].token)
    assert "has left the lab" in toast.text
    assert [d.id for d in service.store.devices_of(service.store.account_for(OWNER))] == ["aaaa11111111"]
    again = await service.press(OWNER, view.rows[1][0].token)
    assert again.text == "That one has already left the lab."


async def test_only_the_owner_can_press(service):
    add(service, "Big Pump", "aaaa11111111")
    token = service.unpair_picker(OWNER).rows[0][0].token
    toast = await service.press(GUEST, token)
    assert toast.text == "That isn't your device."
    assert service.store.device("aaaa11111111") is not None


def test_picker_is_capped_at_the_button_limit(service):
    for i in range(7):
        add(service, f"Pump {i}", f"{i:012d}")
    view = service.unpair_picker(OWNER)
    assert len(view.rows) == 5
    assert "/unpair NAME" in view.text

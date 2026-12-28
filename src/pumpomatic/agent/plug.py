"""Plug drivers. StubPlug touches no hardware; KasaPlug uses python-kasa;
TuyaPlug uses tinytuya for Geeni, Smart Life and other Tuya-based plugs."""

from __future__ import annotations

import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Protocol

logger = logging.getLogger(__name__)
DEVICE_TIMEOUT = 10


class Plug(Protocol):
    async def connect(self) -> None: ...
    async def turn_on(self) -> None: ...
    async def turn_off(self) -> None: ...
    async def close(self) -> None: ...


class StubPlug:
    """Logs instead of switching. `history` records calls for tests."""

    def __init__(self) -> None:
        self.is_on = False
        self.history: list[str] = []
        self.fail_off = False  # Tests set this to simulate a plug that won't switch off.

    async def connect(self) -> None:
        self.history.append("connect")

    async def turn_on(self) -> None:
        self.history.append("on")
        self.is_on = True
        logger.info("[stub] plug ON")

    async def turn_off(self) -> None:
        self.history.append("off")
        if self.fail_off:
            raise OSError("stub plug refused to switch off")
        self.is_on = False
        logger.info("[stub] plug OFF")

    async def close(self) -> None:
        self.history.append("close")


class KasaPlug:
    """One Kasa plug, by IP or by discovery when exactly one device answers.

    Ported from kasa_bot.connected_plug in the original bot. Untested against
    hardware in this repo so far.
    """

    def __init__(self, ip: str = "", username: str = "", password: str = "") -> None:
        self.ip = ip
        self.username = username
        self.password = password
        self._device = None
        self._others: list = []

    async def connect(self) -> None:
        from kasa import Credentials, Device, DeviceConfig, DeviceType, Discover, KasaException
        from kasa import TimeoutError as KasaTimeout

        credentials = Credentials(self.username, self.password) if self.username else None
        if self.ip:
            try:
                device = await Discover.discover_single(self.ip, credentials=credentials)
            except KasaTimeout:
                logger.warning("No discovery response. Trying a direct legacy connection.")
                async with asyncio.timeout(DEVICE_TIMEOUT):
                    device = await Device.connect(config=DeviceConfig(self.ip, credentials=credentials))
            if device is None:
                raise KasaException(f"No supported device at {self.ip}.")
        else:
            devices = await Discover.discover(credentials=credentials)
            if len(devices) != 1:
                for other in devices.values():
                    await other.disconnect()
                found = ", ".join(devices) or "none"
                raise KasaException(f"Set PLUG.ip to select a plug. Discovered: {found}.")
            device = next(iter(devices.values()))
        async with asyncio.timeout(DEVICE_TIMEOUT):
            await device.update()
        if device.device_type != DeviceType.Plug:
            await device.disconnect()
            raise KasaException(f"Device at {device.host} is not a single plug.")
        self._device = device
        logger.info("Connected to plug at %s.", device.host)

    async def turn_on(self) -> None:
        async with asyncio.timeout(DEVICE_TIMEOUT):
            await self._device.turn_on()

    async def turn_off(self) -> None:
        async with asyncio.timeout(DEVICE_TIMEOUT):
            await self._device.turn_off()

    async def close(self) -> None:
        if self._device is not None:
            await self._device.disconnect()


TUYA_SCAN_TIMEOUT = 25  # tinytuya listens for broadcasts for up to 18 seconds.
TUYA_SWITCH = "1"  # The on/off data point of a single-outlet Tuya plug.
TUYA_KEY_ERRORS = ("904", "914")  # Unexpected payload; check device key or version.


class TuyaPlug:
    """One Tuya-based plug (Geeni, Smart Life, ...) over the local network.

    Needs the device ID and local key from the tinytuya wizard; see
    AGENT_SETUP_TUYA.md. tinytuya is synchronous, so every call runs on one
    worker thread: calls never overlap, and a switch-off queued behind a
    slow switch-on still runs after it. Untested against hardware so far.
    """

    def __init__(self, device_id: str, local_key: str, ip: str = "", version: str = "") -> None:
        self.device_id = device_id
        self.local_key = local_key
        self.ip = ip
        self.version = version
        self._device = None
        self._thread = ThreadPoolExecutor(max_workers=1, thread_name_prefix="tuya")

    async def _call(self, fn, timeout: float = DEVICE_TIMEOUT):
        async with asyncio.timeout(timeout):
            return await asyncio.get_running_loop().run_in_executor(self._thread, fn)

    async def connect(self) -> None:
        ip, version = await self._call(self._find, TUYA_SCAN_TIMEOUT)
        self._device = await self._call(lambda: self._open(ip, version))
        logger.info("Connected to Tuya plug %s at %s (protocol %s).", self.device_id, ip, version)

    def _find(self) -> tuple[str, str]:
        if self.ip and self.version:
            return self.ip, self.version
        import tinytuya

        found = tinytuya.find_device(self.device_id, self.ip or None)
        if not found.get("ip"):
            where = f"at {self.ip}" if self.ip else "on the network"
            raise OSError(
                f"No Tuya device {self.device_id} answered {where}. Check PLUG.device_id, "
                "or set PLUG.ip and PLUG.version from the tinytuya wizard."
            )
        return self.ip or found["ip"], self.version or str(found["version"])

    def _open(self, ip: str, version: str):
        import tinytuya

        device = tinytuya.OutletDevice(
            self.device_id,
            ip,
            self.local_key,
            version=float(version),
            connection_timeout=3,
            connection_retry_limit=2,
            connection_retry_delay=1,
        )
        try:
            if _switch_state(device.status()) is None:
                raise OSError(f"The Tuya device at {ip} answered without an on/off switch. Is it a single plug?")
        except Exception:
            device.close()
            raise
        return device

    async def turn_on(self) -> None:
        await self._call(lambda: _switch_state(self._device.turn_on()))

    async def turn_off(self) -> None:
        await self._call(self._off)

    def _off(self) -> None:
        state = _switch_state(self._device.turn_off())
        if state is None:  # Some plugs send no state back for a command: ask.
            state = _switch_state(self._device.status())
        if state is not False:
            raise OSError("The Tuya plug did not confirm it switched off.")

    async def close(self) -> None:
        try:
            if self._device is not None:
                await self._call(self._device.close)
        finally:
            self._thread.shutdown(wait=False)


def _switch_state(reply) -> bool | None:
    """The switch state in a tinytuya reply, None if it has none. Raises on an error reply."""
    if not isinstance(reply, dict):
        return None
    if "Error" in reply:
        hint = " Check PLUG.local_key and PLUG.version." if reply.get("Err") in TUYA_KEY_ERRORS else ""
        raise OSError(f"Tuya plug: {reply['Error']}.{hint}")
    dps = reply.get("dps")
    if isinstance(dps, dict) and TUYA_SWITCH in dps:
        return bool(dps[TUYA_SWITCH])
    return None

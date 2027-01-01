"""Owns the running parts of the agent (plug, pump, camera, hub client) so they can be rebuilt in-process."""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pumpomatic.core.panel import LITERS_PER_US_GALLON

from .camera import Camera, OpenCVCamera, StubCamera
from .client import AgentClient
from .plug import KasaPlug, Plug, StubPlug, TuyaPlug
from .pump import PumpQueue
from .settings import AgentSettings, TokenStore

logger = logging.getLogger("pumpomatic.agent")


def build_plug(s: AgentSettings) -> Plug | None:
    if s.plug_driver == "kasa":
        return KasaPlug(s.plug_ip, s.kasa_username, s.kasa_password)
    if s.plug_driver == "tuya":
        return TuyaPlug(s.tuya_device_id, s.tuya_local_key, s.plug_ip, s.tuya_version)
    return StubPlug() if s.plug_driver == "stub" else None


def build_camera(s: AgentSettings) -> Camera | None:
    if s.camera_driver == "opencv":
        return OpenCVCamera(s.camera_port, s.camera_width, s.camera_height)
    return StubCamera() if s.camera_driver == "stub" else None


@dataclass(frozen=True, slots=True)
class ReloadResult:
    applied: bool
    error: str = ""


def max_liters(s: AgentSettings) -> float | None:
    """The max volume in liters. None when it is off, or when there is no flow rate to measure it by."""
    if not s.max_volume or not s.liters_per_minute:
        return None
    return s.max_volume * (LITERS_PER_US_GALLON if s.max_volume_unit == "gallons" else 1)


def volume_limit_seconds(s: AgentSettings) -> float | None:
    """The max volume as seconds of pumping at the configured flow."""
    liters = max_liters(s)
    return liters / s.liters_per_minute * 60 if liters and s.liters_per_minute else None


class Runtime:
    """mode: setup (no valid settings, nothing running), running, restarting (during reload), failed."""

    def __init__(self, config_path: Path | None = None) -> None:
        self.config_path = config_path  # The agent.ini the settings page reads and writes.
        self.client: AgentClient | None = None
        self.settings: AgentSettings | None = None
        self.mode: Literal["setup", "running", "restarting", "failed"] = "setup"
        self.first_run = False
        self.config_errors: dict[str, str] = {}
        self.reload_error = ""
        # Ask once per start whether to reset the stats. Cleared by an answer or by any reset.
        self.ask_reset = True
        self._pump: PumpQueue | None = None
        self._connection: asyncio.Task | None = None
        self._lock = asyncio.Lock()

    async def start(
        self,
        settings: AgentSettings | None,
        *,
        first_run: bool = False,
        config_errors: dict[str, str] | None = None,
    ) -> None:
        """Start with valid settings, or with None to wait in setup mode (no plug, no hub connection)."""
        async with self._lock:
            self.first_run = first_run
            self.config_errors = dict(config_errors or {})
            self.reload_error = ""
            if settings is None:
                self.settings = None
                self.mode = "setup"
                return
            try:
                await self._bring_up(settings)
            except BaseException:
                await self._tear_down()
                self.mode = "failed"
                raise
            self.mode = "running"

    async def reload(self, settings: AgentSettings) -> ReloadResult:
        """Swap to new settings. On failure, restore the previous ones and report the error."""
        async with self._lock:
            previous = self.settings
            previous_mode = self.mode
            self.mode = "restarting"
            self.reload_error = ""
            await self._tear_down()  # The pump's close() switches the plug off first.
            try:
                await self._bring_up(settings)
            except Exception as exc:
                error = str(exc) or type(exc).__name__
                logger.warning("Reload failed: %s", error)
                await self._tear_down()
                self.reload_error = error
                if previous is None:
                    self.settings = None
                    self.mode = previous_mode if previous_mode == "setup" else "failed"
                    return ReloadResult(False, error)
                try:
                    await self._bring_up(previous)
                except Exception as back:
                    await self._tear_down()
                    self.reload_error = f"{error} Restoring the previous settings also failed: {back}"
                    self.mode = "failed"
                    return ReloadResult(False, self.reload_error)
                self.mode = "running"
                return ReloadResult(False, error)
            self.config_errors = {}
            self.first_run = False
            self.mode = "running"
            return ReloadResult(True)

    async def stop(self) -> None:
        async with self._lock:
            await self._tear_down()
            logger.info("Agent stopped.")

    # ---- internals --------------------------------------------------------

    async def _bring_up(self, s: AgentSettings) -> None:
        plug = build_plug(s)
        camera = build_camera(s)
        if plug:
            pump = PumpQueue(
                plug,
                max_seconds=s.max_seconds,
                max_per_user=s.max_user_in_queue,
                gap_seconds=s.gap_seconds,
                volume_limit_seconds=volume_limit_seconds(s),
            )
            self._pump = pump
            await pump.start()
            logger.info("Plug ready (%s driver). Power is off.", s.plug_driver)
        # TokenStore reads the same file on every build, so a saved token survives reloads.
        self.client = AgentClient(
            url=s.hub_url,
            name=s.name,
            tokens=TokenStore(s.state_path),
            pump=self._pump,
            camera=camera,
            buttons=s.buttons,
            liters_per_minute=s.liters_per_minute,
            max_liters=max_liters(s),
        )
        self.settings = s
        self._connection = asyncio.create_task(self.client.run_forever(), name="hub-connection")

    async def _tear_down(self) -> None:
        connection, pump = self._connection, self._pump
        self._connection = self._pump = self.client = None
        if connection:
            connection.cancel()
            await asyncio.gather(connection, return_exceptions=True)
        if pump:
            await pump.close()  # Switches the plug off.

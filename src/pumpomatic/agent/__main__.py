"""Run the agent: python -m pumpomatic.agent [--config agent.ini]"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import logging
import signal
from pathlib import Path

from aiohttp import web

from .camera import Camera, OpenCVCamera, StubCamera
from .client import AgentClient
from .plug import KasaPlug, Plug, StubPlug, TuyaPlug
from .pump import PumpQueue
from .settings import AgentSettings, TokenStore, load_settings
from .ui import build_ui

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


async def run(settings: AgentSettings) -> None:
    plug = build_plug(settings)
    pump = None
    if plug:
        pump = PumpQueue(
            plug,
            max_seconds=settings.max_seconds,
            max_per_user=settings.max_user_in_queue,
            gap_seconds=settings.gap_seconds,
        )
        await pump.start()
        logger.info("Plug ready (%s driver). Power is off.", settings.plug_driver)
    client = AgentClient(
        url=settings.hub_url,
        name=settings.name,
        tokens=TokenStore(settings.state_path),
        pump=pump,
        camera=build_camera(settings),
        buttons=settings.buttons,
        liters_per_minute=settings.liters_per_minute,
    )
    runner = None
    if settings.ui_port:
        runner = web.AppRunner(build_ui(client), access_log=None)
        await runner.setup()
        await web.TCPSite(runner, "127.0.0.1", settings.ui_port).start()
        logger.info("Status page: http://127.0.0.1:%d", settings.ui_port)

    stop = asyncio.Event()
    with contextlib.suppress(NotImplementedError):  # Not available on Windows.
        for sig in (signal.SIGINT, signal.SIGTERM):
            asyncio.get_running_loop().add_signal_handler(sig, stop.set)
    connection = asyncio.create_task(client.run_forever())
    try:
        await stop.wait()
    finally:
        connection.cancel()
        await asyncio.gather(connection, return_exceptions=True)
        if pump:
            await pump.close()  # Switches the plug off.
        if runner:
            await runner.cleanup()
        logger.info("Agent stopped.")


def main() -> None:
    parser = argparse.ArgumentParser(description="pump-o-matic agent")
    parser.add_argument("--config", type=Path, default=Path("agent.ini"))
    args = parser.parse_args()
    logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO)
    settings = load_settings(args.config)
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(run(settings))


if __name__ == "__main__":
    main()

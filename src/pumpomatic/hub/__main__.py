"""Run the hub: python -m pumpomatic.hub [--config hub.ini] [--no-telegram] [--no-discord]"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import logging
import signal
from pathlib import Path

from aiohttp import web

from pumpomatic.core.adapter import StartupError

from .devices import DeviceHub
from .service import Service
from .settings import HubSettings, load_settings
from .store import Store

logger = logging.getLogger("pumpomatic.hub")


def build_web_app(devices: DeviceHub) -> web.Application:
    app = web.Application()
    app.router.add_get("/agent", devices.handle)

    async def health(_: web.Request) -> web.Response:
        return web.json_response({"ok": True})

    app.router.add_get("/healthz", health)
    return app


async def run(settings: HubSettings, *, telegram: bool, discord: bool) -> None:
    store = Store(settings.database)
    devices = DeviceHub(store)
    owners = {"telegram": settings.telegram_owner_ids, "discord": settings.discord_owner_ids}
    service = Service(store, devices, press_cooldown=settings.press_cooldown, allowed_owners=owners)

    adapters = []
    if telegram:
        from .telegram import TelegramAdapter  # Each platform's library is only imported when used.

        adapters.append(TelegramAdapter(settings.telegram_token, service))
    if discord:
        from .discord import DiscordAdapter

        adapters.append(DiscordAdapter(settings.discord_token, service))
    if adapters and not service.allowed_owners:
        logger.warning("No owner_ids are set: anyone who finds the bot can pair a pump to this hub.")
    if not adapters:
        logger.warning("No chat platform is on. Only agents can connect.")

    runner = web.AppRunner(build_web_app(devices), access_log=None)
    await runner.setup()
    await web.TCPSite(runner, settings.host, settings.port).start()
    logger.info("Agents connect to ws://%s:%d/agent", settings.host, settings.port)

    stop = asyncio.Event()
    with contextlib.suppress(NotImplementedError):  # Not available on Windows.
        for sig in (signal.SIGINT, signal.SIGTERM):
            asyncio.get_running_loop().add_signal_handler(sig, stop.set)
    starting = {asyncio.create_task(adapter.start()) for adapter in adapters}
    stopping = asyncio.create_task(stop.wait())
    try:
        # Ctrl+C must work even while a platform is still unreachable. A failed start
        # (e.g. a rejected token) stops the hub; the others keep starting meanwhile.
        pending = {*starting, stopping}
        while stopping in pending:
            done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
            for task in done - {stopping}:
                task.result()  # Re-raises a startup failure.
    finally:
        for task in (*starting, stopping):
            if not task.done():
                task.cancel()
        await asyncio.gather(*starting, stopping, return_exceptions=True)
        # Order matters: stop taking chat updates, stop editing panels, then drop the
        # agents (they switch their pumps off and retry until the hub is back).
        for adapter in adapters:
            try:
                await adapter.stop()
            except Exception:
                logger.exception("Could not stop the %s adapter cleanly", adapter.platform)
        await service.close()
        await devices.close_all()
        await runner.cleanup()
        store.close()
        logger.info("Hub stopped.")


def main() -> None:
    parser = argparse.ArgumentParser(description="pump-o-matic hub")
    parser.add_argument("--config", type=Path, default=Path("hub.ini"))
    parser.add_argument("--no-telegram", action="store_true", help="run without Telegram (agent development)")
    parser.add_argument("--no-discord", action="store_true", help="run without Discord")
    args = parser.parse_args()
    logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)  # Logs every getUpdates call at INFO.
    logging.getLogger("discord").setLevel(logging.WARNING)  # Gateway chatter.
    settings = load_settings(args.config, require_chat=not args.no_telegram and not args.no_discord)
    telegram = bool(settings.telegram_token) and not args.no_telegram
    discord = bool(settings.discord_token) and not args.no_discord
    try:
        asyncio.run(run(settings, telegram=telegram, discord=discord))
    except KeyboardInterrupt:
        pass
    except StartupError as exc:
        raise SystemExit(str(exc)) from None


if __name__ == "__main__":
    main()

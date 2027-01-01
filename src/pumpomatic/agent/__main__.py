"""Run the agent: python -m pumpomatic.agent [--config agent.ini]"""
from __future__ import annotations
import argparse
import asyncio
import contextlib
import logging
import signal
from configparser import ConfigParser, Error as ConfigError
from dataclasses import dataclass, field
from pathlib import Path
from aiohttp import web
from .logbuffer import install as install_log_buffer
from .runtime import Runtime, build_camera, build_plug  # noqa: F401  (re-exported)
from .settings import DEFAULT_INI, AgentSettings, SettingsError, ensure_ini, settings_from_config
from .ui import build_ui
logger = logging.getLogger("pumpomatic.agent")
DEFAULT_UI_PORT = 8781
@dataclass(frozen=True, slots=True)
class Startup:
    """What to start with: valid settings, or None (setup mode) plus the reasons."""
    settings: AgentSettings | None
    first_run: bool
    config_errors: dict[str, str] = field(default_factory=dict)
    ui_port: int = DEFAULT_UI_PORT  # 0 means no UI.
def read_startup(path: Path) -> Startup:
    """Create the file if missing, then read it. Never raises for a bad file."""
    first_run = ensure_ini(path)
    config = ConfigParser(interpolation=None)
    try:
        config.read_string(DEFAULT_INI)  # Defaults for anything missing.
        with path.open(encoding="utf-8-sig") as file:
            config.read_file(file)
    except (ConfigError, OSError, UnicodeDecodeError) as exc:
        return Startup(None, first_run, {"": f"Cannot read {path}: {exc}"})
    try:
        settings = settings_from_config(config, path)
    except SettingsError as error:
        return Startup(None, first_run, error.errors, _ui_port(config))
    if first_run:  # Defaults are valid, but nothing runs until the user saves once.
        return Startup(None, True, {}, settings.ui_port)
    return Startup(settings, first_run, {}, settings.ui_port)
def _ui_port(config: ConfigParser) -> int:
    """UI.port if it is a valid port, otherwise the default."""
    try:
        port = int(config.get("UI", "port").strip())
    except (ValueError, ConfigError):
        return DEFAULT_UI_PORT
    return port if 0 <= port <= 65535 else DEFAULT_UI_PORT
async def run(path: Path) -> None:
    startup = read_startup(path)
    runtime = Runtime(path)
    if startup.settings is None:
        for message in startup.config_errors.values():
            logger.warning("%s", message)
        logger.info("Waiting for valid settings. The plug and the Hub connection are not started.")
    await runtime.start(startup.settings, first_run=startup.first_run, config_errors=startup.config_errors)
    app_runner = None
    if startup.ui_port:
        app_runner = web.AppRunner(build_ui(runtime), access_log=None)
        await app_runner.setup()
        await web.TCPSite(app_runner, "127.0.0.1", startup.ui_port).start()
        print(f"Settings page: http://127.0.0.1:{startup.ui_port}", flush=True)
    stop = asyncio.Event()
    with contextlib.suppress(NotImplementedError):  # Not available on Windows.
        for sig in (signal.SIGINT, signal.SIGTERM):
            asyncio.get_running_loop().add_signal_handler(sig, stop.set)
    try:
        await stop.wait()
    finally:
        await runtime.stop()
        if app_runner:
            await app_runner.cleanup()
def main() -> None:
    parser = argparse.ArgumentParser(description="pump-o-matic agent")
    parser.add_argument("--config", type=Path, default=Path("agent.ini"))
    args = parser.parse_args()
    logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO)
    install_log_buffer()  # The status page shows this, at DEBUG. The console stays at INFO.
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(run(args.config))
if __name__ == "__main__":
    main()

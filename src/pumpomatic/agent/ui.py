"""A small status page on 127.0.0.1, so you can see the pairing code and what the
agent is doing without reading logs. Phase 3 can grow this into a full local app."""

from __future__ import annotations

import logging
from configparser import ConfigParser, Error as ConfigError
from dataclasses import asdict
from pathlib import Path

from aiohttp import web

from pumpomatic.core.panel import Pumper, format_duration, format_liters, format_volume

from .client import AgentStatus
from .logbuffer import BUFFER, LogBuffer
from .ini_edit import update_ini, write_atomic
from .runtime import Runtime
from .schema import FIELDS
from .settings import DEFAULT_INI, SettingsError, collect_errors, settings_from_config
from .ui_page import PAGE

logger = logging.getLogger("pumpomatic.agent")


UI_HOST = "127.0.0.1"  # The UI must only ever be bound to this address (Requirement 7.1).
_STATE_CHANGING = {"POST", "PUT"}
_READ_ONLY = {"GET", "HEAD"}


def _local_port(request: web.Request) -> int | None:
    """Port the request arrived on, taken from the accepted socket."""
    sockname = request.transport.get_extra_info("sockname") if request.transport else None
    return sockname[1] if sockname else None


def _reject(status: int, message: str) -> web.Response:
    return web.json_response({"error": message}, status=status)


def make_guard(port: int | None = None):
    """Middleware that blocks DNS rebinding and cross-site writes (Requirements 7.2-7.5).

    Runs before routing, so a rejected request never reaches a handler and cannot change
    the settings file, the token store or the running agent. `port` defaults to the port
    the connection was accepted on."""

    @web.middleware
    async def guard(request: web.Request, handler):
        actual = port if port is not None else _local_port(request)
        host = request.headers.get("Host", "").lower()
        if actual is None or host not in (f"{UI_HOST}:{actual}", f"localhost:{actual}"):
            return _reject(403, "Forbidden host")
        if request.method in _READ_ONLY:
            return await handler(request)
        origin = request.headers.get("Origin")
        if origin is not None and origin != f"http://{host}":
            return _reject(403, "Forbidden origin")
        if request.method not in _STATE_CHANGING:
            return _reject(405, "Method not allowed")
        if request.content_type != "application/json":
            return _reject(415, "Content-Type must be application/json")
        return await handler(request)

    return guard


def _stored_config(path: Path) -> tuple[ConfigParser, str]:
    """The file's settings over the defaults, plus the file text (DEFAULT_INI when it is missing)."""
    config = ConfigParser(interpolation=None)
    config.read_string(DEFAULT_INI)
    try:
        text = path.read_text(encoding="utf-8-sig")
        config.read_string(text)
    except (OSError, ConfigError, UnicodeDecodeError):
        text = DEFAULT_INI if not path.exists() else ""
    return config, text


def _stored_values(config: ConfigParser) -> dict[str, str]:
    return {f.name: config.get(f.section, f.key, fallback="") for f in FIELDS}


async def _body_values(request: web.Request) -> dict[str, str | None] | web.Response:
    """The submitted {"values": {...}} as schema-field -> str | None, or an error response."""
    try:
        body = await request.json()
    except ValueError:
        return _reject(400, "Body must be valid JSON.")
    values = body.get("values") if isinstance(body, dict) else None
    if not isinstance(values, dict):
        return _reject(400, 'Body must be {"values": {...}}.')
    known = {f.name for f in FIELDS}
    out: dict[str, str | None] = {}
    for name, value in values.items():
        if name not in known:
            continue
        if value is not None and not isinstance(value, str):
            return _reject(400, f"{name} must be a string or null.")
        out[name] = value
    return out


def _merge(stored: dict[str, str], submitted: dict[str, str | None]) -> dict[str, str]:
    """Stored values overlaid with the submitted ones. null keeps the stored value."""
    merged = dict(stored)
    for name, value in submitted.items():
        if value is not None:
            merged[name] = value
    return merged


def _config_from(merged: dict[str, str]) -> ConfigParser:
    config = ConfigParser(interpolation=None)
    config.read_string(DEFAULT_INI)
    for name, value in merged.items():
        section, _, key = name.partition(".")
        config.set(section, key, value)
    return config


def hub_stats(status: AgentStatus) -> dict | None:
    """The hub's totals, worded and ranked the way the chat panels and /stats show them."""
    s = status.stats
    if s is None:
        return None
    top = [
        {
            "rank": rank,
            "label": Pumper(t.name, t.seconds, tuple(t.platforms)).label,
            "time": format_duration(t.seconds),
            "volume": format_volume(t.seconds, s.liters_per_minute) if s.liters_per_minute else "",
        }
        for rank, t in enumerate((t for t in s.top if t.seconds > 0), 1)
    ]
    return {
        "total_on": format_duration(s.total_seconds),
        "air_pumped": format_volume(s.total_seconds, s.liters_per_minute) if s.liters_per_minute else "",
        "runs": s.runs,
        "since": s.since,
        "top": top,
    }


def volume_status(client) -> dict | None:
    """How much of the max volume is used. None when there is no limit."""
    pump = client.pump if client else None
    lpm = client.liters_per_minute if client else None
    if pump is None or pump.volume_limit_seconds is None or not lpm:
        return None
    used = min(pump.used_seconds, pump.volume_limit_seconds)
    return {
        "limit": format_liters(pump.volume_limit_seconds / 60 * lpm),
        "used": format_liters(used / 60 * lpm),
        "percent": round(used / pump.volume_limit_seconds * 100, 1),
        "popped": pump.popped,
    }


def build_ui(runtime: Runtime, port: int | None = None, logs: LogBuffer | None = None) -> web.Application:
    """Routes for the settings page. Serve with a TCPSite bound to UI_HOST only.

    `port` is optional; when omitted the guard uses the port of the accepted connection."""
    app = web.Application(middlewares=[make_guard(port)])
    log_buffer = logs if logs is not None else BUFFER

    def config_path() -> Path:
        return runtime.config_path or Path("agent.ini")

    async def index(_: web.Request) -> web.Response:
        return web.Response(text=PAGE, content_type="text/html")

    async def status_json(_: web.Request) -> web.Response:
        client = runtime.client
        s = client.status if client else AgentStatus()
        pump = client.pump.snapshot().model_dump() if client and client.pump else None
        name = client.name if client else (runtime.settings.name if runtime.settings else "")
        return web.json_response(
            {
                "mode": runtime.mode,
                "first_run": runtime.first_run,
                "connected": s.connected,
                "paired": s.paired,
                "owner": s.owner,
                "pairing_code": s.pairing_code,
                "pair_command": f"/pair {s.pairing_code}" if s.pairing_code else "",
                "pairing_expires_at": s.pairing_expires_at,
                "rejected_reason": s.rejected_reason,
                "last_error": s.last_error,
                "reload_error": runtime.reload_error,
                "name": name,
                "config_errors": dict(runtime.config_errors),
                "pump": pump,
                "log": list(s.log),
                "chat": list(s.chat),
                "stats": hub_stats(s),
                "ask_reset": bool(runtime.ask_reset and s.stats and s.stats.runs > 0 and s.paired),
                "volume": volume_status(client),
            }
        )

    def known_secrets() -> tuple[str, ...]:
        """Every credential the agent holds, so the log can mask them wherever they turn up."""
        found = []
        if runtime.settings:
            found += [runtime.settings.kasa_password, runtime.settings.tuya_local_key]
        if runtime.client:
            found.append(runtime.client.tokens.load() or "")
        try:
            config, _text = _stored_config(config_path())
            stored = _stored_values(config)
            found += [stored[f.name] for f in FIELDS if f.secret]
        except Exception:  # An unreadable file has nothing to hide.
            pass
        return tuple(x for x in found if x)

    async def logs_json(request: web.Request) -> web.Response:
        try:
            after = max(0, int(request.query.get("after", "0")))
        except ValueError:
            return web.json_response({"error": "after must be a whole number."}, status=400)
        lines, last = log_buffer.since(after, known_secrets())
        return web.json_response({"lines": lines, "last": last})

    async def get_settings(_: web.Request) -> web.Response:
        config, _text = _stored_config(config_path())
        stored = _stored_values(config)
        values: dict[str, object] = {}
        for f in FIELDS:
            values[f.name] = {"set": bool(stored[f.name])} if f.secret else stored[f.name]
        return web.json_response({"fields": [asdict(f) | {"name": f.name} for f in FIELDS], "values": values})

    async def validate(request: web.Request) -> web.Response:
        submitted = await _body_values(request)
        if isinstance(submitted, web.Response):
            return submitted
        config, _text = _stored_config(config_path())
        errors = collect_errors(_config_from(_merge(_stored_values(config), submitted)))
        return web.json_response({"errors": errors})

    async def put_settings(request: web.Request) -> web.Response:
        submitted = await _body_values(request)
        if isinstance(submitted, web.Response):
            return submitted
        path = config_path()
        config, text = _stored_config(path)
        stored = _stored_values(config)
        merged = _merge(stored, submitted)
        new_config = _config_from(merged)
        errors = collect_errors(new_config)
        if errors:
            return web.json_response(
                {"saved": False, "applied": False, "errors": errors, "error": "", "restart_needed_for": []},
                status=422,
            )
        changed = [f for f in FIELDS if merged[f.name] != stored[f.name]]
        try:
            new_text = update_ini(text, {(f.section, f.key): merged[f.name] for f in changed})
            write_atomic(path, new_text)
        except OSError as exc:
            logger.warning("Could not save %s: %s", path, exc.strerror or type(exc).__name__)
            return web.json_response(
                {"saved": False, "applied": False, "errors": {}, "error": f"Could not save {path}: {exc.strerror or exc}",
                 "restart_needed_for": []},
                status=500,
            )
        # Key names only: secret values never reach a log.
        logger.info(
            "Settings saved. Changed: %s",
            ", ".join(f"{f.name} (secret)" if f.secret else f.name for f in changed) or "nothing",
        )
        try:
            settings = settings_from_config(new_config, path)
        except SettingsError as exc:  # Validated above; defensive.
            return web.json_response(
                {"saved": True, "applied": False, "errors": exc.errors, "error": str(exc), "restart_needed_for": []}
            )
        result = await runtime.reload(settings)
        if result.applied:
            logger.info("Settings applied.")
        restart = ["UI.port"] if settings.ui_port != _local_port(request) else []
        return web.json_response(
            {"saved": True, "applied": result.applied, "errors": {}, "error": result.error, "restart_needed_for": restart}
        )

    async def new_code(_: web.Request) -> web.Response:
        client = runtime.client
        if client is None:
            return _reject(409, "The agent is not running yet.")
        await client.reconnect()
        return web.json_response({"ok": True})

    async def forget(request: web.Request) -> web.Response:
        try:
            body = await request.json()
        except ValueError:
            body = None
        if not isinstance(body, dict) or body.get("confirm") is not True:
            return _reject(400, 'Send {"confirm": true} to forget the pairing.')
        client = runtime.client
        if client is None:
            return _reject(409, "The agent is not running yet.")
        await client.forget_pairing()
        logger.info("Pairing forgotten from the settings page.")
        return web.json_response({"ok": True})

    async def reset_stats(request: web.Request) -> web.Response:
        try:
            body = await request.json()
        except ValueError:
            body = None
        if not isinstance(body, dict) or body.get("confirm") is not True:
            return _reject(400, 'Send {"confirm": true} to reset the stats.')
        client = runtime.client
        if client is None or not await client.reset_stats():
            return _reject(409, "Not connected to the hub as a paired pump.")
        runtime.ask_reset = False
        return web.json_response({"ok": True})

    async def keep_stats(_: web.Request) -> web.Response:
        """The answer to the start-up question was: keep them."""
        runtime.ask_reset = False
        return web.json_response({"ok": True})

    app.router.add_get("/", index)
    app.router.add_get("/status.json", status_json)
    app.router.add_get("/api/logs", logs_json)
    app.router.add_get("/api/settings", get_settings)
    app.router.add_post("/api/settings/validate", validate)
    app.router.add_put("/api/settings", put_settings)
    app.router.add_post("/api/pairing/new-code", new_code)
    app.router.add_post("/api/pairing/forget", forget)
    app.router.add_post("/api/stats/reset", reset_stats)
    app.router.add_post("/api/stats/keep", keep_stats)
    return app

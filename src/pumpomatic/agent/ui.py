"""A small status page on 127.0.0.1, so you can see the pairing code and what the
agent is doing without reading logs. Phase 3 can grow this into a full local app."""

from __future__ import annotations

from html import escape

from aiohttp import web

from .client import AgentClient


def build_ui(client: AgentClient) -> web.Application:
    app = web.Application()

    async def status_json(_: web.Request) -> web.Response:
        s = client.status
        pump = client.pump.snapshot().model_dump() if client.pump else None
        return web.json_response(
            {
                "connected": s.connected,
                "paired": s.paired,
                "owner": s.owner,
                "pairing_code": s.pairing_code,
                "last_error": s.last_error,
                "pump": pump,
                "log": list(s.log),
            }
        )

    async def index(_: web.Request) -> web.Response:
        s = client.status
        if s.pairing_code:
            headline = f"<p>Send this to the bot:</p><p class=code>/pair {escape(s.pairing_code)}</p>"
        elif s.paired:
            headline = f"<p>Paired with <b>{escape(s.owner)}</b>.</p>"
        else:
            headline = "<p>Connecting to the hub...</p>"
        pump = ""
        if client.pump:
            state = client.pump.snapshot()
            pump = (
                f"<p>Plug: <b>{state.plug}</b>{' · paused' if state.paused else ''}"
                f"{' · not accepting' if not state.accepting else ''}</p>"
                f"<p>Queue: {len(state.queue) + (1 if state.running else 0)}</p>"
                f"<p class=muted>{escape(state.detail)}</p>"
            )
        log = "".join(f"<li>{escape(line)}</li>" for line in s.log)
        error = f"<p class=err>{escape(s.last_error)}</p>" if s.last_error and not s.connected else ""
        html = f"""<!doctype html><html><head><meta charset=utf-8>
<meta http-equiv=refresh content=2><title>{escape(client.name)} · pump-o-matic agent</title>
<style>body{{font:16px system-ui;max-width:40rem;margin:2rem auto;padding:0 1rem}}
.code{{font:700 2rem ui-monospace,monospace;letter-spacing:.1em}}.muted{{color:#666}}.err{{color:#b00}}
li{{font:13px ui-monospace,monospace;margin:.2rem 0}}</style></head><body>
<h1>{escape(client.name)}</h1>
<p>Hub: {'🟢 connected' if s.connected else '🔴 disconnected'}</p>{error}
{headline}{pump}<h2>Recent</h2><ul>{log}</ul></body></html>"""
        return web.Response(text=html, content_type="text/html")

    app.router.add_get("/", index)
    app.router.add_get("/status.json", status_json)
    return app

"""Agent connections: the /agent WebSocket, pairing codes and request/response.

An agent connects, says hello and either:
- has a token: we look it up and send welcome, or
- has none: we issue a pairing code and wait for someone to send /pair CODE.
"""

from __future__ import annotations

import asyncio
import logging
import secrets
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field

from aiohttp import WSCloseCode, WSMsgType, web
from pydantic import ValidationError

from pumpomatic.core import protocol as p

from .store import Device, Store

logger = logging.getLogger(__name__)
PAIRING_TTL = 10 * 60
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # No 0/O, 1/I/L.
REQUEST_TIMEOUT = 30
MAX_FRAME = 16 * 2**20  # Photos travel as base64 inside JSON.
MAX_PENDING = 100  # Unpaired agents waiting with a code. Stops a script from filling memory.


class DeviceOffline(Exception):
    pass


@dataclass
class Connection:
    ws: web.WebSocketResponse
    name: str
    actions: list[p.ActionSpec]
    liters_per_minute: float | None = None
    wants_stats: bool = False  # The agent asked for StatsUpdate messages.
    device_id: str | None = None  # Set once welcomed or paired.
    state: p.PumpState | None = None
    pending: dict[str, asyncio.Future[p.Result]] = field(default_factory=dict)


@dataclass
class PendingPair:
    connection: Connection
    expires: float


class DeviceHub:
    def __init__(self, store: Store) -> None:
        self.store = store
        self._online: dict[str, Connection] = {}
        self._codes: dict[str, PendingPair] = {}
        self._sockets: set[web.WebSocketResponse] = set()  # Every agent socket, paired or not.
        # Set by the Service.
        self.on_change: Callable[[str], None] = lambda device_id: None
        self.on_stats_change: Callable[[str], None] = lambda device_id: None  # Totals changed, or the agent came online.
        self.on_popped: Callable[[str, p.Popped], None] = lambda device_id, message: None

    # ---- queries ----------------------------------------------------------

    def is_online(self, device_id: str) -> bool:
        return device_id in self._online

    def connection(self, device_id: str) -> Connection | None:
        return self._online.get(device_id)

    # ---- pairing ----------------------------------------------------------

    def claim(self, code: str, account_id: int, owner_name: str) -> Device | None:
        """Bind the agent waiting with `code` to an account. Single use."""
        self._expire_codes()
        pending = self._codes.pop(code.strip().upper(), None)
        if pending is None or pending.connection.ws.closed:
            return None
        conn = pending.connection
        token = secrets.token_urlsafe(32)
        device = self.store.add_device(uuid.uuid4().hex[:12], account_id, conn.name, token)
        self.store.set_liters_per_minute(device.id, conn.liters_per_minute)
        self._go_online(conn, device)
        asyncio.create_task(conn.ws.send_str(p.dump(p.Paired(device_id=device.id, token=token, owner=owner_name))))
        return device

    def _new_code(self, conn: Connection) -> str:
        self._expire_codes()
        while True:
            code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(6))
            if code not in self._codes:
                self._codes[code] = PendingPair(conn, time.monotonic() + PAIRING_TTL)
                return code

    def _expire_codes(self) -> None:
        now = time.monotonic()
        for code in [c for c, pend in self._codes.items() if pend.expires < now]:
            del self._codes[code]

    # ---- requests ---------------------------------------------------------

    def send_stats(self, conn: Connection, update: p.StatsUpdate) -> None:
        if conn.wants_stats and not conn.ws.closed:
            asyncio.create_task(conn.ws.send_str(p.dump(update)))

    async def send_run(self, device_id: str, run: p.Run) -> asyncio.Future[p.Result]:
        """Send an action. The returned future resolves with the agent's Result."""
        conn = self._online.get(device_id)
        if conn is None or conn.ws.closed:
            raise DeviceOffline
        loop = asyncio.get_running_loop()
        future: asyncio.Future[p.Result] = loop.create_future()
        conn.pending[run.request_id] = future
        loop.call_later(REQUEST_TIMEOUT, self._expire_request, conn, run.request_id)
        await conn.ws.send_str(p.dump(run))
        return future

    @staticmethod
    def _expire_request(conn: Connection, request_id: str) -> None:
        future = conn.pending.pop(request_id, None)
        if future and not future.done():
            future.set_exception(TimeoutError("The device did not answer in time."))

    def disconnect(self, device_id: str) -> None:
        conn = self._online.get(device_id)
        if conn:
            asyncio.create_task(conn.ws.close())

    # ---- websocket --------------------------------------------------------

    async def handle(self, request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(heartbeat=20, max_msg_size=MAX_FRAME)
        await ws.prepare(request)
        self._sockets.add(ws)
        conn: Connection | None = None
        try:
            async for msg in ws:
                if msg.type != WSMsgType.TEXT:
                    continue
                try:
                    message = p.parse_agent_message(msg.data)
                except ValidationError as exc:
                    logger.warning("Bad message from %s: %s", request.remote, exc.errors()[:1])
                    continue
                if conn is None:
                    if not isinstance(message, p.Hello):
                        break
                    conn = await self._hello(ws, message)
                    if conn is None:
                        break
                else:
                    self._message(conn, message)
        finally:
            self._sockets.discard(ws)
            if conn is not None:
                self._gone(conn)
        return ws

    async def close_all(self) -> None:
        """Hub shutdown: close every agent socket now, rather than wait for agents to hang up."""
        await asyncio.gather(
            *(ws.close(code=WSCloseCode.GOING_AWAY, message=b"hub shutting down") for ws in list(self._sockets)),
            return_exceptions=True,
        )

    async def _hello(self, ws: web.WebSocketResponse, hello: p.Hello) -> Connection | None:
        if hello.protocol != p.PROTOCOL_VERSION:
            await ws.send_str(p.dump(p.Rejected(reason=f"Hub speaks protocol {p.PROTOCOL_VERSION}; update the agent.")))
            return None
        conn = Connection(
            ws=ws,
            name=hello.name[:64],
            actions=hello.actions,
            liters_per_minute=hello.liters_per_minute,
            wants_stats=hello.stats,
        )
        if hello.token:
            device = self.store.device_by_token(hello.token)
            if device is None:
                await ws.send_str(p.dump(p.Rejected(reason="Unknown device token. Pair again.", forget_token=True)))
                return None
            if device.name != conn.name:
                self.store.rename_device(device.id, conn.name)
            self.store.set_liters_per_minute(device.id, hello.liters_per_minute)
            self._go_online(conn, device)
            owner = self.store.account_name(device.account_id)
            await ws.send_str(p.dump(p.Welcome(device_id=device.id, owner=owner)))
        else:
            self._expire_codes()
            if len(self._codes) >= MAX_PENDING:
                logger.warning("Refused an unpaired agent: %d already waiting to pair", len(self._codes))
                await ws.send_str(p.dump(p.Rejected(reason="Too many devices are waiting to pair. Try again later.")))
                return None
            code = self._new_code(conn)
            await ws.send_str(p.dump(p.PairingCode(code=code, expires_in=PAIRING_TTL)))
            logger.info("Agent %r is waiting to pair with code %s", conn.name, code)
        return conn

    def _go_online(self, conn: Connection, device: Device) -> None:
        old = self._online.get(device.id)
        if old is not None and old is not conn:
            asyncio.create_task(old.ws.close(message=b"replaced by a newer connection"))
        conn.device_id = device.id
        self._online[device.id] = conn
        logger.info("Device %s (%s) online", device.id, conn.name)
        self.on_change(device.id)
        self.on_stats_change(device.id)

    def _message(
        self, conn: Connection, message: p.Hello | p.Result | p.State | p.RunReport | p.ResetStats | p.Popped
    ) -> None:
        if conn.device_id is None:
            return  # Not paired yet; only hello is meaningful.
        match message:
            case p.State(state=state):
                conn.state = state
                self.on_change(conn.device_id)
            case p.Popped():
                logger.info("Device %s reached its max volume on %s's run", conn.device_id, message.requester.name)
                self.on_popped(conn.device_id, message)
            case p.ResetStats():
                self.store.reset_stats(conn.device_id)
                logger.info("Device %s reset its stats", conn.device_id)
                self.on_change(conn.device_id)
                self.on_stats_change(conn.device_id)
            case p.RunReport():
                if self.store.record_run(conn.device_id, message):
                    self.on_change(conn.device_id)  # Panels show the new totals.
                    self.on_stats_change(conn.device_id)
            case p.Result(request_id=request_id):
                future = conn.pending.pop(request_id, None)
                if future and not future.done():
                    future.set_result(message)

    def _gone(self, conn: Connection) -> None:
        for code in [c for c, pend in self._codes.items() if pend.connection is conn]:
            del self._codes[code]
        for future in conn.pending.values():
            if not future.done():
                future.set_exception(DeviceOffline())
        conn.pending.clear()
        if conn.device_id and self._online.get(conn.device_id) is conn:
            del self._online[conn.device_id]
            logger.info("Device %s offline", conn.device_id)
            self.on_change(conn.device_id)

"""Property 8: requests with a foreign Host or Origin are refused and change nothing."""
import asyncio
import json
import tempfile
from pathlib import Path

import aiohttp
from aiohttp.test_utils import TestServer
from hypothesis import HealthCheck, given, settings, strategies as st

from pumpomatic.agent.runtime import Runtime
from pumpomatic.agent.settings import DEFAULT_INI
from pumpomatic.agent.ui import build_ui

_TOKEN_JSON = '{"token": "secret-token-value"}'
_ALPHABET = "abcdefghijklmnopqrstuvwxyz0123456789.-"

_hostnames = st.text(_ALPHABET, min_size=1, max_size=20)
_ports = st.one_of(st.none(), st.integers(1, 65535))
# (method, path) pairs that can change state, plus reads that the Host check also covers.
_WRITES = [
    ("PUT", "/api/settings"),
    ("POST", "/api/settings/validate"),
    ("POST", "/api/pairing/new-code"),
    ("POST", "/api/pairing/forget"),
]
_READS = [("GET", "/"), ("GET", "/status.json"), ("GET", "/api/settings")]
_BODY = {"values": {"HUB.name": "Changed by a foreign request", "PUMP.max_seconds": "7"}}


def _snapshot(runtime: Runtime, ini: Path, tokens: Path) -> tuple:
    return (
        ini.read_bytes(),
        tokens.read_bytes(),
        runtime.mode,
        runtime.settings,
        runtime.client,
        runtime.reload_error,
        dict(runtime.config_errors),
    )


async def _send(method: str, path: str, headers: dict[str, str], expect_403: bool, make_headers) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        ini, tokens = Path(tmp) / "agent.ini", Path(tmp) / "agent-state.json"
        ini.write_text(DEFAULT_INI, encoding="utf-8")
        tokens.write_text(_TOKEN_JSON, encoding="utf-8")
        runtime = Runtime(ini)
        await runtime.start(None)
        server = TestServer(build_ui(runtime))
        await server.start_server(host="127.0.0.1")
        try:
            before = _snapshot(runtime, ini, tokens)
            async with aiohttp.ClientSession(skip_auto_headers=["User-Agent"]) as session:
                async with session.request(
                    method,
                    f"http://127.0.0.1:{server.port}{path}",
                    data=json.dumps(_BODY),
                    headers={"Content-Type": "application/json", **make_headers(server.port)},
                ) as resp:
                    assert resp.status == 403
                    await resp.read()
            assert _snapshot(runtime, ini, tokens) == before
        finally:
            await server.close()


_cfg = dict(max_examples=100, deadline=None, suppress_health_check=list(HealthCheck))


@settings(**_cfg)
@given(
    request=st.sampled_from(_WRITES + _READS),
    host=_hostnames,
    port=_ports,
    wrong_port=st.integers(1, 65535),
    kind=st.sampled_from(["arbitrary", "wrong-port-local", "no-port-local"]),
)
def test_foreign_host_is_rejected_and_changes_nothing(request, host, port, wrong_port, kind):
    """Feature: agent-web-ui, Property 8: Foreign requests change nothing

    **Validates: Requirements 7.2, 7.3, 7.5**
    """
    method, path = request

    def make_headers(real_port: int) -> dict[str, str]:
        if kind == "wrong-port-local":
            other = wrong_port if wrong_port != real_port else (real_port % 65535) + 1
            return {"Host": f"{host and 'localhost'}:{other}"}
        if kind == "no-port-local":
            return {"Host": "127.0.0.1"}
        value = host if port is None else f"{host}:{port}"
        if value in (f"127.0.0.1:{real_port}", f"localhost:{real_port}"):
            value += "x"
        return {"Host": value}

    asyncio.run(_send(method, path, {}, True, make_headers))


@settings(**_cfg)
@given(
    request=st.sampled_from(_WRITES),
    scheme=st.sampled_from(["http", "https"]),
    host=_hostnames,
    port=_ports,
    local=st.sampled_from(["127.0.0.1", "localhost"]),
    use_local_host=st.booleans(),
)
def test_foreign_origin_is_rejected_and_changes_nothing(request, scheme, host, port, local, use_local_host):
    """Feature: agent-web-ui, Property 8: Foreign requests change nothing

    **Validates: Requirements 7.2, 7.3, 7.5**
    """
    method, path = request

    def make_headers(real_port: int) -> dict[str, str]:
        page_host = f"{local}:{real_port}"
        origin = f"{scheme}://{host}" + (f":{port}" if port is not None else "")
        if origin == f"http://{page_host}":
            origin = "null"
        return {"Host": page_host, "Origin": origin}

    asyncio.run(_send(method, path, {}, True, make_headers))

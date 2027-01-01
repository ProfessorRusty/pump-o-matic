# Design Document

## Overview

The Agent's status page becomes a local single-page app with three sections: Status, Pairing and Settings. The settings form edits every `agent.ini` key. Saving writes the file in place, keeping comments, then reloads the plug, pump, camera and Hub connection inside the running process. The Pairing section turns the existing pairing code into a guided flow. No Hub or protocol change is needed.

Key decisions:

- **Schema-driven form.** One field schema (`schema.py`) lists every INI key with its label, help, type, choices, secret flag and visibility rule. The page renders from it, so new keys need one schema entry.
- **One set of validation rules.** `settings.py` is refactored so `load_settings` and the UI validator call the same collector. Startup keeps its current `SystemExit` messages. The UI gets all errors per field at once.
- **Comment-preserving writes.** A small line-based INI editor replaces values in place. `ConfigParser.write` would drop the comments.
- **In-process reload.** A new `Runtime` class owns the plug, pump, camera and `AgentClient`. Saving calls `Runtime.reload`, which builds the new set before tearing down the old one where possible, and rolls back on failure.
- **No new dependencies in the page.** HTML, CSS and JS ship as one Python string module, so the PyInstaller build in `packaging/` needs no data-file rules. The page polls `/status.json` every 2 seconds instead of using WebSockets.
- **Localhost hardening.** Middleware rejects foreign `Host` and `Origin` headers and non-JSON writes. This blocks DNS rebinding and cross-site requests against a page that can reconfigure hardware.
- **First run stays in setup.** When `agent.ini` is missing, the Agent writes the defaults, starts only the UI, and connects to the Hub after the first save.

## Architecture

```mermaid
flowchart LR
    Browser -->|GET /, polls /status.json| UI[ui.py routes + guard middleware]
    Browser -->|PUT /api/settings| UI
    UI --> Schema[schema.py]
    UI --> Validator[settings.py collect_errors]
    UI --> Editor[ini_edit.py]
    Editor --> File[(agent.ini)]
    UI --> Runtime[runtime.py]
    Runtime --> Plug[Plug + PumpQueue]
    Runtime --> Cam[Camera]
    Runtime --> Client[AgentClient]
    Client <-->|WebSocket, unchanged protocol| Hub
    Client --> Tokens[(agent-state.json)]
```

Save sequence:

```mermaid
sequenceDiagram
    participant B as Browser
    participant U as ui.py
    participant V as Validator
    participant E as ini_edit
    participant R as Runtime
    B->>U: PUT /api/settings {values}
    U->>U: guard: Host, Origin, JSON
    U->>V: merge with stored secrets, collect_errors
    alt errors
        U-->>B: 422 {errors: {field: message}}
    else valid
        U->>E: update_ini(text, changes)
        E->>E: write temp file, os.replace
        U->>R: reload(new settings)
        alt start fails
            R->>R: restore previous config
            U-->>B: 200 {saved: true, applied: false, error}
        else ok
            U-->>B: 200 {saved: true, applied: true, restart_needed_for: [UI.port]}
        end
    end
```

## Components and Interfaces

### `agent/schema.py` (new)

```python
@dataclass(frozen=True, slots=True)
class FieldSpec:
    section: str          # "HUB", "PLUG", ...
    key: str              # "driver"
    label: str
    help: str
    kind: Literal["text", "number", "choice", "list", "secret"]
    choices: tuple[str, ...] = ()
    visible_when: tuple[str, tuple[str, ...]] | None = None  # ("PLUG.driver", ("tuya",))

FIELDS: tuple[FieldSpec, ...]
```

Visibility rules: Kasa fields (`username`, `password`) show for `kasa`. Tuya fields (`device_id`, `local_key`, `version`) show for `tuya`. `PLUG.ip` shows for `kasa` and `tuya`. Secret fields are `PLUG.password` and `PLUG.local_key`.

### `agent/settings.py` (refactored)

```python
class SettingsError(Exception):
    errors: dict[str, str]        # "PUMP.max_seconds" -> message naming the field

def collect_errors(config: ConfigParser) -> dict[str, str]: ...
def settings_from_config(config: ConfigParser, path: Path) -> AgentSettings:  # raises SettingsError
def load_settings(path: Path) -> AgentSettings:  # unchanged signature; SettingsError -> SystemExit(first message)
def config_from_values(values: dict[str, str]) -> ConfigParser: ...
```

`collect_errors` holds every rule now in `load_settings`. Messages stay identical, so `tests/test_settings.py` and `tests/test_tuya.py` keep passing. `load_settings` keeps the create-and-exit behavior for the CLI path; the UI path uses a new `ensure_ini(path) -> bool` that creates defaults and returns whether it did.

### `agent/ini_edit.py` (new)

```python
def update_ini(text: str, changes: dict[tuple[str, str], str]) -> str
```

Walks lines, tracks the current `[SECTION]`, and rewrites only `key = value` lines named in `changes`. Lines whose value is unchanged are left byte-identical. A missing key is inserted at the end of its section. A missing section is appended. Comments, blank lines and order are never touched. `write_atomic(path, text)` writes `agent.ini.tmp` in the same directory, applies mode 600 on POSIX, and calls `os.replace`.

### `agent/runtime.py` (new)

```python
class Runtime:
    client: AgentClient | None
    settings: AgentSettings | None
    mode: Literal["setup", "running", "restarting", "failed"]
    first_run: bool
    config_errors: dict[str, str]
    reload_error: str

    async def start(self, settings: AgentSettings | None) -> None
    async def reload(self, settings: AgentSettings) -> ReloadResult
    async def stop(self) -> None
```

`reload` sets `mode = "restarting"`, stops the old client and pump (the pump's `close()` switches the plug off), builds the new plug, camera, pump and client, and starts them. If any step raises, it rebuilds from the previous `AgentSettings`, sets `reload_error`, and returns `applied=False`. `build_plug` and `build_camera` move here from `__main__.py`. The `TokenStore` path is derived from the config path and never changes on reload, so a saved token keeps working.

### `agent/client.py` (additions)

- `AgentStatus` gains `pairing_expires_at: float` (epoch seconds, set from `expires_in` in `PairingCode`) and `rejected_reason: str`.
- `reconnect()` closes the current WebSocket. `run_forever` then reconnects and the Hub sends a fresh `PairingCode` to an unpaired Agent.
- `forget_pairing()` calls `tokens.clear()`, resets `status.paired` and `status.owner`, then calls `reconnect()`.
- The terminal `print` of the pairing code stays.

### `agent/ui.py` (rewritten)

Routes:

| Route | Purpose |
| --- | --- |
| `GET /` | The page. |
| `GET /status.json` | Existing fields, plus `mode`, `first_run`, `pair_command`, `pairing_expires_at`, `rejected_reason`, `reload_error`, `name`, `config_errors`. Never includes a secret or the device token. |
| `GET /api/settings` | Schema plus current values. Secret fields return `{"set": true/false}`. |
| `POST /api/settings/validate` | Returns `{errors}` for the submitted values. Writes nothing. |
| `PUT /api/settings` | Validates, writes, reloads. See the save sequence. |
| `POST /api/pairing/new-code` | Calls `client.reconnect()`. |
| `POST /api/pairing/forget` | Body `{"confirm": true}` required. Calls `client.forget_pairing()`. |

Guard middleware, applied to every route:

1. Reject when `Host` is not `127.0.0.1:<port>` or `localhost:<port>` (403).
2. For non-GET requests: reject when `Content-Type` is not `application/json`, and reject when `Origin` is present and not equal to `http://<Host>` (403).
3. Only `POST` and `PUT` are registered for state changes.

The page (`ui_page.py`, a string constant) holds the layout, a tab bar, the form renderer driven by `/api/settings`, the button-duration chip editor, debounced validation (300 ms after input), the pairing panel and a 2-second status poll. The pairing panel shows the code in large type, the `/pair CODE` command with a copy button, a countdown from `pairing_expires_at`, and numbered Telegram and Discord steps. It switches to the paired state when the poll sees `paired`.

### `agent/__main__.py` (changed)

`main` calls `ensure_ini`, tries `settings_from_config`, and starts `Runtime` with either the settings or `None` plus the errors. The UI runs on `UI.port` if it is readable and valid, otherwise on 8781. `UI.port = 0` starts no UI. If the file is invalid or new, the Agent does not start the plug or the Hub connection. The Agent prints `Settings page: http://127.0.0.1:<port>` at start.

## Data Models

Settings payload (`PUT /api/settings`, `POST /api/settings/validate`):

```json
{
  "values": {
    "HUB.url": "wss://…/agent",
    "HUB.name": "My pump",
    "PLUG.driver": "tuya",
    "PLUG.local_key": null,
    "PUMP.buttons": "2, 5, 10",
    "PUMP.max_seconds": "60"
  }
}
```

All values are strings, matching the INI file. A secret field set to `null` means keep the stored value. A secret set to a string replaces it. An empty string clears it.

Save response: `{"saved": bool, "applied": bool, "errors": {field: msg}, "error": str, "restart_needed_for": ["UI.port"]}`.

`GET /api/settings` response: `{"fields": [FieldSpec as JSON], "values": {"HUB.url": "…", "PLUG.password": {"set": true}}}`.

`Runtime.mode` transitions: `setup` (first run or invalid file) to `running` after a valid save. `running` to `restarting` to `running` on a good reload. `restarting` back to `running` on a failed reload, with the previous settings and `reload_error` set.

## Error Handling

| Situation | Behavior |
| --- | --- |
| Invalid field on save | 422 with all errors. File untouched. |
| Disk write fails | Temp file removed, `os.replace` not reached, 500 with the reason. Running Agent untouched. |
| Reload fails (plug driver error, bad camera) | Previous settings restored and started. Response has `applied: false` and the error. |
| Invalid file at startup | UI starts in `setup` mode with `config_errors`. No plug, no Hub connection. |
| Foreign `Host` or `Origin`, wrong content type | 403 or 415. Nothing changes. |
| `forget` without `confirm: true` | 400. Token unchanged. |
| Hub `Rejected` | `rejected_reason` shown in the Pairing section. |
| Hub unreachable | Pairing section shows "waiting for the Hub" and `last_error`. |

Secrets are never passed to `logger` or `status.log`. Log lines for saves name the changed keys only, and secret keys are listed as "changed" without values.

## Testing Strategy

Property-based tests use **Hypothesis**, added to the `dev` dependency group, with at least 100 examples per property. Each test carries the tag `Feature: agent-web-ui, Property N: <title>`. Example tests use the existing pytest and pytest-asyncio setup, and aiohttp's test client for the routes.

Example and integration tests cover:

- Page sections, status fields, `/status.json` field compatibility, and the absence of external URLs in the served HTML.
- Field visibility rules, carried as data in the schema and checked as data.
- Atomic write failure (patch `os.replace` to raise), POSIX mode 600, and write-failure reporting.
- Reload with a stub plug: plug off before the new plug starts, token reuse against a fake Hub, rollback when the plug builder raises, and the `UI.port` notice.
- Pairing: code, command and expiry in status, `reconnect` yields a new code from a fake Hub, paired state after `Paired`, rejected reason, forget with and without `confirm`.
- First run: file created and process keeps running, no Hub connection until first save, `UI.port = 0` starts no UI, and an invalid file starts the UI only.
- Compatibility: terminal pairing print (capsys), identical key set, and no new message types in `protocol.py`.
- Secrets not in captured logs after a save.

Front-end behavior with no practical automated check (live update timing, 360 to 1920 px layout, clipboard copy, confirm dialog, countdown, post-first-save navigation) gets a manual checklist in the PR description.

## Correctness Properties

### Property 1: Schema covers every INI key

*For any* section and key present in `DEFAULT_INI`, the schema SHALL contain exactly one field for it, with a non-empty label and help text, and the schema SHALL contain no field that is absent from `DEFAULT_INI`.

**Validates: Requirements 2.1, 2.3, 11.1**

### Property 2: Validator agrees with startup loading

*For any* generated set of setting values, `collect_errors` returns an empty mapping if and only if `load_settings` accepts the file written from those values. *For any* invalid value, the error mapping contains that field's key, and *for any* set of independently invalid fields, it contains every one of them.

**Validates: Requirements 3.2, 3.3, 3.5**

### Property 3: Save then load round trip

*For any* valid set of setting values, writing them with `update_ini` and reading the result with `load_settings` yields an `AgentSettings` equal to the one built directly from those values, including secret fields that the user replaced.

**Validates: Requirements 4.1, 4.7, 6.4**

### Property 4: Writes preserve comments and unchanged lines

*For any* valid set of changes applied to a settings file, every comment line, blank line and line for an unchanged key in the output is identical to the same line in the input, and the order of sections is unchanged.

**Validates: Requirements 4.2**

### Property 5: Invalid submissions leave the file unchanged

*For any* invalid set of setting values sent to `PUT /api/settings`, the response is 422 with a non-empty error mapping, and the bytes of the settings file before and after are equal.

**Validates: Requirements 4.5**

### Property 6: Secrets never appear in responses

*For any* non-empty values of `PLUG.password`, `PLUG.local_key` and the device token, no response body from `GET /`, `GET /status.json`, `GET /api/settings`, `POST /api/settings/validate` or `PUT /api/settings` contains those strings.

**Validates: Requirements 6.1, 6.7**

### Property 7: Unchanged secrets are kept

*For any* stored secret values and any valid change to other fields, submitting `null` for the secret fields leaves the secret values in the file equal to the stored ones.

**Validates: Requirements 6.3**

### Property 8: Foreign requests change nothing

*For any* request whose `Host` is outside `127.0.0.1` and `localhost` on the running port, or any state-changing request whose `Origin` differs from the page origin, the response is 403 and the settings file, the token file and the running configuration are unchanged.

**Validates: Requirements 7.2, 7.3, 7.5**

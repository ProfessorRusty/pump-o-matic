# Implementation Plan

## Overview

Implementation is in Python 3.11, in `src/pumpomatic/agent/`. Work goes bottom-up: schema and validation, the INI editor, client hooks, the runtime, the web routes with their guard, then the page. Property tests use Hypothesis. Tasks marked `*` are optional test tasks.

## Tasks

- [x] 1. Schema and shared validation
  - [x] 1.1 Add `hypothesis` to the `dev` dependency group in `pyproject.toml` and refresh `uv.lock`
    - _Requirements: 3.2_
  - [x] 1.2 Create `agent/schema.py` with `FieldSpec` and `FIELDS`
    - One field per key in `DEFAULT_INI`, with label, help text, kind, choices, secret flag and visibility rule
    - Kasa-only, Tuya-only and IP visibility rules as data
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8, 11.1_
  - [x] 1.3 Refactor `agent/settings.py`
    - Add `SettingsError`, `collect_errors`, `settings_from_config`, `config_from_values` and `ensure_ini`
    - Make `load_settings` call the shared collector and raise `SystemExit` with the same first message as today
    - Keep `tests/test_settings.py` and `tests/test_tuya.py` passing unchanged
    - _Requirements: 3.2, 3.3, 3.5, 10.1, 10.5, 11.1_
  - [x] 1.4 Write property test for schema coverage
    - **Property 1: Schema covers every INI key**
    - **Validates: Requirements 2.1, 2.3, 11.1**
  - [x] 1.5 Write property test for validator and loader agreement
    - **Property 2: Validator agrees with startup loading**
    - **Validates: Requirements 3.2, 3.3, 3.5**

- [x] 2. Comment-preserving INI editor
  - [x] 2.1 Create `agent/ini_edit.py` with `update_ini` and `write_atomic`
    - Rewrite only changed `key = value` lines, insert missing keys and sections, write a temp file then `os.replace`, apply mode 600 on POSIX
    - _Requirements: 4.1, 4.2, 4.3, 4.4_
  - [x] 2.2 Write property test for save then load round trip
    - **Property 3: Save then load round trip**
    - **Validates: Requirements 4.1, 4.7, 6.4**
  - [x] 2.3 Write property test for comment preservation
    - **Property 4: Writes preserve comments and unchanged lines**
    - **Validates: Requirements 4.2**
  - [x] 2.4 Write example tests for the file write
    - `os.replace` failure leaves the old file intact, mode 600 on POSIX, clearing a secret writes an empty value
    - _Requirements: 4.3, 4.4, 6.5_

- [x] 3. Client hooks for pairing
  - [x] 3.1 Extend `agent/client.py`
    - Add `pairing_expires_at` and `rejected_reason` to `AgentStatus`, set them from `PairingCode` and `Rejected`
    - Add `reconnect()` and `forget_pairing()`; keep the terminal pairing print
    - _Requirements: 8.4, 8.6, 8.9, 9.2, 11.2, 11.3_
  - [x] 3.2 Write example tests against a fake Hub
    - New code after `reconnect`, paired state after `Paired`, rejected reason, forget clears the token and requests a new code, terminal print present (capsys)
    - _Requirements: 8.6, 8.8, 8.9, 9.2, 11.2_

- [x] 4. Checkpoint: settings, editor and client
  - Ensure all tests pass, ask the user if questions arise.

- [x] 5. Runtime and startup
  - [x] 5.1 Create `agent/runtime.py` with `Runtime`
    - Move `build_plug` and `build_camera` here; implement `start`, `reload` (plug off before the new plug starts, rollback on failure) and `stop`
    - Track `mode`, `first_run`, `config_errors` and `reload_error`; keep the token file across reloads
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5, 5.7, 5.8_
  - [x] 5.2 Update `agent/__main__.py`
    - Use `ensure_ini`, start in setup mode on a new or invalid file without plug or Hub connection, fall back to port 8781 when `UI.port` is unreadable, skip the UI when `UI.port` is 0, print the settings page address
    - _Requirements: 10.1, 10.4, 10.5, 10.6_
  - [x] 5.3 Write example tests for reload and startup
    - Plug-off ordering, token reuse, rollback with a failing plug builder, first-run behavior, invalid-file behavior, `UI.port = 0`
    - _Requirements: 5.2, 5.4, 5.5, 5.8, 10.1, 10.4, 10.5_

- [x] 6. Web routes and guard
  - [x] 6.1 Add the guard middleware in `agent/ui.py`
    - Enforce `Host`, `Origin` and JSON content type; bind to 127.0.0.1 only
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.5_
  - [x] 6.2 Rewrite the routes in `agent/ui.py`
    - `GET /status.json` (existing fields kept, new fields added, no secrets), `GET /api/settings` (secrets as `{"set": bool}`), `POST /api/settings/validate`, `PUT /api/settings` (validate, merge kept secrets, write, reload, report `restart_needed_for`), `POST /api/pairing/new-code`, `POST /api/pairing/forget` (requires `confirm: true`)
    - Log changed keys only, never secret values
    - _Requirements: 1.2, 1.3, 1.4, 1.8, 3.5, 4.1, 4.5, 4.6, 5.1, 5.3, 5.6, 5.7, 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 6.7, 8.1, 8.2, 8.4, 8.9, 8.10, 9.1, 9.2, 9.4, 10.2_
  - [x] 6.3 Write property test for invalid submissions
    - **Property 5: Invalid submissions leave the file unchanged**
    - **Validates: Requirements 4.5**
  - [x] 6.4 Write property test for secret exposure
    - **Property 6: Secrets never appear in responses**
    - **Validates: Requirements 6.1, 6.7**
  - [x] 6.5 Write property test for kept secrets
    - **Property 7: Unchanged secrets are kept**
    - **Validates: Requirements 6.3**
  - [x] 6.6 Write property test for foreign requests
    - **Property 8: Foreign requests change nothing**
    - **Validates: Requirements 7.2, 7.3, 7.5**
  - [x] 6.7 Write example tests for the routes
    - `/status.json` field compatibility, no external URLs in the served HTML, wrong content type rejected, forget without confirm, write failure reported, no secrets in captured logs, `UI.port` notice
    - _Requirements: 1.6, 1.8, 4.6, 5.6, 6.6, 7.4, 9.4_

- [x] 7. Page
  - [x] 7.1 Create `agent/ui_page.py` with the page shell
    - Status, Pairing and Settings tabs, responsive layout from 360 to 1920 px, no external resources, 2-second status poll, restarting state, first-run welcome on the Settings tab
    - _Requirements: 1.1, 1.5, 1.6, 1.7, 5.7, 10.2_
  - [x] 7.2 Add the settings form to the page
    - Render from `/api/settings`; choice fields for drivers, show and hide by schema rules, duration chip editor for buttons, secret "set" indicator with replace and clear, debounced validation with per-field errors, Save disabled while invalid or restarting, notice for a `UI.port` change, move to the Pairing tab after the first save
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8, 3.1, 3.3, 3.4, 5.3, 5.5, 5.6, 6.2, 10.3_
  - [x] 7.3 Add the Pairing panel to the page
    - Large code, `/pair CODE` command with copy and confirmation, expiry countdown, expired state with new-code button, Telegram and Discord steps, paired state with owner, rejected reason, waiting-for-Hub state with last error, forget button with confirmation and the `/unpair` reminder
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.5, 8.6, 8.7, 8.8, 8.9, 8.10, 9.1, 9.3, 9.5_

- [x] 8. Checkpoint: full feature
  - Ensure all tests pass, run through the manual front-end checklist (live update, 360 to 1920 px layout, copy, confirm dialog, countdown), ask the user if questions arise.

- [x] 9. Documentation
  - [x] 9.1 Update `AGENT_SETUP.md`, `AGENT_SETUP_WINDOWS.md` and `CHANGELOG.md`
    - Describe the settings form, guided pairing and first-run setup, in Professor Rusty's voice
    - _Requirements: 11.4_

## Notes

- Tasks marked `*` are optional and can be skipped for a faster first version.
- The Hub and `protocol.py` do not change.
- Each property test runs at least 100 Hypothesis examples and carries the tag `Feature: agent-web-ui, Property N: <title>`.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "1.2", "2.1", "3.1"] },
    { "id": 1, "tasks": ["1.3", "1.4", "2.3", "2.4", "3.2"] },
    { "id": 2, "tasks": ["1.5", "2.2", "4"] },
    { "id": 3, "tasks": ["5.1"] },
    { "id": 4, "tasks": ["5.2", "5.3"] },
    { "id": 5, "tasks": ["6.1"] },
    { "id": 6, "tasks": ["6.2"] },
    { "id": 7, "tasks": ["6.3", "6.4", "6.5", "6.6", "6.7", "7.1"] },
    { "id": 8, "tasks": ["7.2", "7.3"] },
    { "id": 9, "tasks": ["8"] },
    { "id": 10, "tasks": ["9.1"] }
  ]
}
```

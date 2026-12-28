# Porting kasa-telegram-bot v2

v2 is a single process: Telegram handlers, the queue and the plug all live together. Here is where each v2 piece goes in the split design.

| v2 (`v2/telegram_utils.py`, `v2/kasa_utils.py`) | New home | Status |
| --- | --- | --- |
| `kasa_on` stub | `agent/plug.py` `StubPlug`, `KasaPlug` | done (Kasa untested) |
| `capture_photo` (opencv) | `agent/camera.py` `OpenCVCamera` | done (untested on hardware) |
| `process_queue`, `QueueEntry`, `stop_queue`, gate/pause | `agent/pump.py` `PumpQueue` | done |
| `timeout_seconds` (gap between runs) | `agent.ini` `PUMP.gap_seconds` | done |
| `max_user_in_queue` | `agent.ini` `PUMP.max_user_in_queue`, checked in `PumpQueue.enqueue` | done |
| `admin_ids` | the device owner is the admin. Extra admins: add an `admins` table to the hub | todo |
| `build_keyboard`, `render`, `queue_text` | `core/panel.py` `build_controls`, `render_panel` | done |
| `request_edit` / `edit_menus` (edit coalescing) | `hub/service.py` `_schedule_refresh` | done |
| `format_volume`, `liters_per_minute` | `agent.ini` `PUMP.liters_per_minute`, sent in `hello`, stored per device; `core/panel.py` `format_volume` | done |
| Running total and top pumpers (`total_seconds`, `credit_entry`, `top_pumpers`) | the agent sends a `run_report` per run; the hub stores `runs` and `credits` (split by burst share) and renders `stats_lines`. Persistent, per device, with `/stats` and `/resetstats`. | done |
| Burst mode (`Burst`, `add_to_burst`, `close_burst`) | hub collects clicks, then sends one `run{action: "pump", contributors: [...]}`. `Run.contributors` already exists. | todo |
| `/add <seconds> [note]` | `/pump [@owner\|all] <seconds> [message]` in `hub/service.py`: same 40-character note and longest-button cap, plus picking a pump when a chat has several | done |
| Bans (`bans.json`, `/ban`, `/unban`) | hub `bans` table keyed by (platform, user_id) per device owner, checked in `Service.press` | todo |
| Sessions and transcripts (`/session`) | hub: a session is a time range over `runs`/`credits` (like `stats_since`), plus a log written from presses and `state` events | todo |
| `drop_pending_updates=True` on start | `hub/telegram.py` `start` | done |
| config.ini created on first run, chmod 600 | `core/config.py` `load_ini`, used by `hub.ini` and `agent.ini` | done |

v2's offline tests (the 201-press burst, a slow switch, a delayed edit) are worth bringing over as each feature lands. `tests/test_end_to_end.py` shows how to drive the hub and agent without Telegram.

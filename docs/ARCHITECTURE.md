# Architecture

## Pieces

| Package | Runs | Responsibility |
| --- | --- | --- |
| `pumpomatic.core` | both | Wire protocol (pydantic), panel model and rendering, `ChatAdapter` interface |
| `pumpomatic.hub` | server | `DeviceHub` (agent WebSocket, pairing), `Service` (platform-neutral bot logic), `Store` (SQLite), one adapter per chat platform |
| `pumpomatic.agent` | next to the hardware | `AgentClient` (dial out, reconnect), `PumpQueue` (owns the plug), plug and camera drivers, local status page |

The `Service` doesn't know which platforms exist. An adapter (`hub/telegram.py`, `hub/discord.py`) turns commands and button presses into `Service` calls, and turns `PanelView`s and photos into platform messages.

## Who owns what

| Concern | Lives in | Why |
| --- | --- | --- |
| Plug on/off, timers, queue, pause/stop | agent | Safety must not depend on the network |
| `max_user_in_queue`, `max_seconds` | agent | The agent holds the queue, so there's no race |
| Identities, pairing, device ownership, `/link` | hub | Shared across chat platforms |
| Owner-only buttons, press cooldown, (bans) | hub | Policy about chat users |
| Panel text, edit coalescing | hub | Platform rate limits |
| Measuring each run's on time | agent | It holds the timer |
| Running stats (totals, top pumpers) | hub (SQLite `runs`, `credits`) | Persistent and shared across chats and platforms |

The hub only ever asks "run for N seconds". It never sends a bare "on".

## Pairing

1. An agent with no token connects and sends `hello{token: null}`.
2. The hub replies `pairing_code{code}`. The code is 6 characters, single use, and expires after 10 minutes.
3. The owner DMs `/pair CODE`, and the hub creates the device. The hub sends `paired{token}` and stores only a SHA-256 hash of the token.
4. On later connects the agent sends the token and gets `welcome`. An unknown token gets `rejected{forget_token}`, and the agent re-pairs.

## Protocol (v1)

Each frame is one JSON object with a `type` field. The schemas are in `src/pumpomatic/core/protocol.py`.

- **Agent → hub:**
  - `hello`: token, name, and the action manifest
  - `result`: the reply to a `run`, with an optional photo as base64. It carries a `code` and `data` (such as `queued` with the position) as well as the agent's plain `message`.
  - `state`: a full `PumpState` snapshot after every change
  - `run_report`: one per finished run, with the measured on time, for the stats. The agent holds reports while the hub is unreachable and resends them; the hub drops repeats by `run_id`.
- **Hub → agent:** `pairing_code`, `paired`, `welcome`, `rejected` and `run`. A `run` carries the action, its arg, the requester and the contributors.

**The panel comes from the manifest.** The agent declares actions such as `pump` with args `2, 5, 10`, `photo`, and `pause`/`resume`/`stop` marked admin-only. The hub turns each declared action into buttons, so a new agent action needs no hub change. Buttons carry only `p:<panel>:<index>`; Telegram's limit is 64 bytes.

**Presses.** After a press, the hub waits up to 3 seconds for the agent's `result`, and the hub words the toast from the result's `code` and `data`, using `hub/wording.py`. The bot's voice stays on the hub, so changing it never needs an agent update. A code the hub doesn't know, or an agent from before codes, falls back to the agent's `message`. A slower result is posted to the chat when it arrives, and so is a photo.

**Liveness.** Both sides send WebSocket heartbeats, every 10 seconds from the agent. A dead link halts the pump within about two heartbeats. The agent reconnects with exponential backoff, capped at 30 seconds.

## Phases

**Phase 1: Telegram (this scaffold)**
- [x] Hub and agent, pairing, `/panel` in any chat, presses, photos, owner-only admin buttons
- [x] Agent safety: off at start, off after every run, halt on disconnect, fault and retry when switch-off fails
- [x] Running stats: total on time, air pumped and top pumpers on panels, plus `/stats` and `/resetstats`
- [ ] Port the rest of v2 (see `PORTING_V2.md`): burst mode, `/add` with a note, bans, sessions and transcripts
- [ ] Try `KasaPlug`, `TuyaPlug` and `OpenCVCamera` on real hardware
- [ ] Decide how to clear a fault: today it takes an agent restart, by design

**Phase 2: Discord**
- [x] `hub/discord.py` using discord.py 2.7. Commands are slash commands, and a `PanelView` is a message with buttons (`custom_id` = the same token). Presses are read in `on_interaction`, not through discord.py Views, so panels survive restarts. Presses and slow commands are deferred at once, because Discord allows 3 seconds and a press can wait that long for the agent; the toast is an ephemeral follow-up.
- [x] Account linking: `/link` issues a one-time code (in memory, 10 minutes) on one platform, and `/link CODE` on the other merges the redeemer's account into the issuer's: identities and devices. One identity per platform per account. `/unlink` moves an identity to a new, empty account. Whoever redeems a code gets the issuer's pumps, so codes are shown only in a Telegram private chat or a Discord ephemeral reply.
- [x] Pairing allowlist: with any `owner_ids` set, a person may pair if any of their linked identities is listed for its platform.
- [x] A panel per platform. A device can have open panels in Telegram and Discord at once, and state changes refresh all of them.
- [x] One person, one count: the hub adds its account id to `Requester` (optional, so older agents ignore it and newer agents work with older hubs), and the agent counts `max_user_in_queue` by it. The leaderboard groups credits by account through `identities`, so credits from before linking join up, and shows a platform icon per name.

**Phase 3: Agent as an app**
- Grow the status page into a local control UI: config editor, test buttons, live preview.
- Package it with PyInstaller (Windows and Linux) or as a tray app. Optionally add a browser agent (`getUserMedia`) that speaks the same protocol, for camera-only setups with no install.
- Possible later: short clips or a refreshing photo (`editMessageMedia`). Telegram has no live video for bots.

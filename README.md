# pump-o-matic

🦝 *Welcome to my lab, guinea pig. I'm Professor Rusty, and this is my pump-o-matic: a real pump that a whole chat runs together, with a webcam so we can all admire the results. Pay attention, and mind the gauge.*

Control a pump and webcam from Telegram and Discord. Post a control panel into any chat so everyone in it can press buttons. The presses run on a small **agent** next to the hardware.

```
 Telegram ─┐
 Discord  ─┴► HUB (bots) ◄── WebSocket ── AGENT ──► Kasa or Tuya plug
              pairing, panels,   (agent dials out,  └─► webcam
              who-may-press       no open ports)
```

- The **hub** runs the bots. It holds accounts, pairing, panels, permissions and press cooldowns. It never touches hardware.
- The **agent** runs on the machine with the plug and camera. It owns the queue, the timers and switch-off. If it loses the hub, it switches the pump off and refuses work until the hub is back.

**Connecting your own pump?** Follow [AGENT_SETUP.md](AGENT_SETUP.md), or [AGENT_SETUP_WINDOWS.md](AGENT_SETUP_WINDOWS.md) on Windows. Each release has the agent attached as [pump-o-matic-agent.zip](https://github.com/ProfessorRusty/pump-o-matic/releases/latest/download/pump-o-matic-agent.zip). To build it yourself, run `packaging/build_agent_zip.sh`. It builds `dist/pump-o-matic-agent.zip` and refuses to include config, tokens or databases.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the protocol and phases, and [docs/PORTING_V2.md](docs/PORTING_V2.md) for where each feature of the original `kasa-telegram-bot` v2 goes.

**Safety:** a software timer is not a safety device. A power or network failure on the agent machine can still leave the plug on. Only connect loads where that is acceptable.

## Quick start (no hardware, no Telegram)

*A dry run first. Every good experiment starts on paper.*

Requires [uv](https://docs.astral.sh/uv/) and Python 3.11+.

```sh
uv sync --all-extras
uv run pumpomatic-hub --no-telegram     # terminal 1; creates hub.ini on first run
uv run pumpomatic-agent                 # terminal 2; creates agent.ini
```

A new `agent.ini` points at the hosted hub. To use the local hub instead, set `url = ws://localhost:8780/agent` under `[HUB]`, then run the agent again.

The agent prints a pairing code and shows it at http://127.0.0.1:8781. Both default to stub drivers: a fake plug that logs, and a test-pattern camera.

## With Telegram

*Time to let the whole group chat play with my apparatus.*

1. Create a bot with `/newbot` in [@BotFather](https://t.me/botfather). Put the token in `hub.ini` under `TELEGRAM.bot_token`.
2. `uv run pumpomatic-hub`
3. `uv run pumpomatic-agent`. It prints `/pair CODE`.
4. In a **private** chat with your bot, send `/pair CODE`.
5. In any chat, including a group you add the bot to, send `/panel`. Everyone there can now press the buttons.

| Command | Where | What |
| --- | --- | --- |
| `/pair CODE` | private | Link the agent showing CODE to you |
| `/devices` | any | Your devices and whether they're online |
| `/panel [name]` | any | Post controls here. A new panel replaces the old one in that chat. |
| `/unpair [name]` | private on Telegram, any on Discord | Remove a device. Without a name: a button per device, so same-named pumps can be told apart. |
| `/pump [@owner\|all] seconds [message]` | any | Queue a run with a message (up to 40 characters), up to the pump's longest button. With several pumps in a chat: name the owner, use `all`, or send it as a reply to a pump's panel. |
| `/stats [name]` | any | Total on time, air pumped and top 10 pumpers for the device(s) with a panel in this chat |
| `/resetstats [name]` | any | Owner only: count the stats from zero, which also refills the max volume. Old runs stay in the database. The agent's Status tab has the same button. |
| `/link [CODE]` | private | Without a code: get one. With a code from the other platform: link the two accounts. |
| `/unlink` | any | Split this account from the linked one. The pumps stay with the other. |

Panels show the running stats, the same as v2: total on time, "Air pumped" (from `PUMP.liters_per_minute` in `agent.ini`) and the top 3 pumpers, each with their time and the air they pumped. Stats are kept per device in the hub's database, so they survive restarts. A run counts the time the plug was actually on, and its credit goes to whoever pressed. If the hub is unreachable when a run ends, the agent holds the report and sends it on reconnect. The hub also sends the totals to the agent, which shows them on its page and uses them for the optional `PUMP.max_volume` limit.

Each name on Top pumpers has an icon for where they pumped from: ✈️ Telegram, 🎮 Discord, or both once linked.

Anyone can press the pump and photo buttons. Pause, Resume and Stop are for the device owner only. Each person waits `press_cooldown_seconds` between presses on a panel. Each person may have at most `max_user_in_queue` runs queued; the agent enforces this.

## With Discord

*Another audience for the experiment? Ambitious. I approve.*

Telegram and Discord can run side by side from one hub. Each turns on when its token is set.

1. In the [Discord Developer Portal](https://discord.com/developers/applications), create an application. Under **Bot**, reset and copy the token. It needs no privileged intents.
2. Under **Installation**, untick **User Install**, so the bot is only added to servers.
3. Put the token in `hub.ini` under `DISCORD.bot_token`, and your Discord user id in `DISCORD.owner_ids` (or leave it empty and `/link` from your Telegram account).
4. Start the hub. It registers the slash commands and logs an invite link with the permissions it needs: View Channel, Send Messages, Send Messages in Threads, Attach Files and Read Message History. Open it to add the bot to a server.

The commands are the same as on Telegram, as slash commands. The differences:

- `/pair` and `/link` work in any channel, because Discord shows the code and the reply only to you.
- `/pump` can't be a reply, so it has a `device` option instead: start typing and pick a pump with a panel in that channel, or "All pumps here".
- A button press answers with a message only the presser sees, instead of a toast.

`/link` connects your Telegram and Discord accounts: send `/link` on one platform, then `/link CODE` on the other within 10 minutes. After that your pumps and owner buttons work from both, a pump's panels on both platforms update together, and you count as one person on Top pumpers and for the queue limit.

## Real hardware

*Now for the real apparatus. Hold still while I check the connections.*

In `agent.ini`, set `PLUG.driver = kasa` (with `ip`, plus `username`/`password` if your model needs them) or `PLUG.driver = tuya` for Geeni and other Tuya plugs (with `device_id` and `local_key` from the tinytuya wizard; see [AGENT_SETUP_TUYA.md](AGENT_SETUP_TUYA.md)). Set `WEBCAM.driver = opencv` with the camera `port`. The Kasa and webcam drivers are ported from the original bot; the Tuya driver is new. None has been run against hardware in this repo yet.

## Hosting the hub

**Docker + Cloudflare Tunnel** (this machine now, Raspberry Pi later): see [docs/DEPLOY.md](docs/DEPLOY.md).

Long polling means the hub needs no public URL for Telegram. Agents need to reach the hub's port:

- **Same LAN:** run both on one machine. The default `ws://localhost:8780/agent` works.
- **Internet:** put the hub behind TLS (Caddy, nginx or a tunnel) and point agents at `wss://your-host/agent`.

## Building the agent as an app

```sh
uv run --with pyinstaller pyinstaller --onefile --name pumpomatic-agent packaging/agent_entry.py
```

This mirrors the original `build.bat` and was checked on Linux: about 100 MB, mostly OpenCV. Build on each OS you ship for. The status page is the agent's UI for now; see Phase 3 in the architecture doc.

## Tests

```sh
uv run pytest
```

The tests cover the protocol, panel encoding, the pump queue's safety rules (switch-off on stop, halt and fault) and an end-to-end run. In that run a real hub and agent talk over WebSocket, with fake chat platforms in place of Telegram and Discord. You don't need a token, plug or webcam.

GitHub Actions (`.github/workflows/ci.yml`) runs the tests on every push and pull request, then builds the agent zip. Each run keeps the zip for 30 days, under **Artifacts** on its page in the Actions tab.

## Releases

Changes go in [CHANGELOG.md](CHANGELOG.md) under **Unreleased** as they're made. To release, for example, 0.2.0:

1. In `pyproject.toml`, set `version = "0.2.0"`. Then run `uv lock`, which records the new version in `uv.lock`.
2. In `CHANGELOG.md`, rename `## [Unreleased]` to `## [0.2.0] - YYYY-MM-DD`, and add a fresh, empty `## [Unreleased]` above it. At the bottom, update the links:

   ```
   [Unreleased]: https://github.com/ProfessorRusty/pump-o-matic/compare/v0.2.0...HEAD
   [0.2.0]: https://github.com/ProfessorRusty/pump-o-matic/compare/v0.1.0...v0.2.0
   ```

   For the first release, the version's link is `.../releases/tag/v0.1.0`.
3. Commit, then tag and push: `git tag -m v0.2.0 v0.2.0 && git push origin main v0.2.0`. Your git config signs tags, so the tag needs a message, and `-m` saves git opening an editor for one.

The tag starts the release job. It checks that the tag matches `pyproject.toml`, runs the tests, and publishes a GitHub release. The release notes come from that version's changelog section, and the agent zip is attached. If anything doesn't match, nothing is published. The download link above always points at the newest release.

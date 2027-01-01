# Changelog

Notable changes to pump-o-matic. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

Add each change under **Unreleased** as you make it. To release, see [Releases](README.md#releases) in the README.

## [Unreleased]

## [0.2.0] - 2027-01-01

### Added

- **Agent settings page:** the agent's local page (`http://127.0.0.1:8781`) is now a small app with Status, Pairing and Settings tabs. It updates live and loads nothing from outside your computer.
- **Settings form:** edit every `agent.ini` setting with labels, help text and checks beside each field. Save is disabled until everything is valid. Fields that don't apply to the chosen plug driver are hidden, and buttons are an editable list of durations. Saving keeps your comments, writes the file safely, and applies the change without restarting the program. If the new settings fail to start, the agent goes back to the old ones.
- **Secrets stay hidden:** the Kasa password and Tuya local key show only as "set". Leave them alone to keep them, type a new value, or clear them.
- **Guided pairing:** the Pairing tab shows the code in large type, a copy button for the `/pair CODE` command, a countdown, and steps for Telegram and Discord. An expired code can be replaced with one click. The tab switches to the owner's name once the hub confirms, and shows the hub's reason if it refuses. You can also forget a pairing, with a confirmation and a reminder to `/unpair`.
- **First-run setup:** starting the agent with no `agent.ini` creates one and opens the settings page, rather than exiting. The first save moves you on to pairing.
- **Unpair picker:** `/unpair` with no name shows a button for each device, so you can remove the one you mean. Devices with the same name get an id tail on their buttons (and in the list) to tell them apart, and a button removes that exact device. Only the device's owner can press it. `/unpair NAME` still works. On Discord the `name` option is now optional, and the picker is private.
- **Live queue:** the Status tab shows who is pumping now and who is waiting, with a chat-style feed of each request (name, seconds and their message), finished runs, and pause, resume and stop. It's kept in memory, so it starts empty when the agent restarts.
- **Debug log:** the old Recent activity list is now a collapsed Debug log. Open it for a terminal-style view of the agent's own log lines at debug level, including the messages sent to and from the hub. It shows the newest 1000 lines, scrolls with the newest unless you scroll up, and loads nothing until you open it. Tokens, passwords and Tuya keys are masked.
- **Hub stats on the agent page:** the Pump card now shows the same totals as `/stats` in the chats: total on time and air pumped (when the pump's flow is set). A separate Top pumpers card lists the top 10, named as they are in the bots. The hub sends them when the agent connects, after each recorded run and after `/resetstats`, and only to agents that ask, so older agents keep working. Update the hub first.
- **Reset stats from the agent:** a Reset stats button on the Pump card, with a confirmation. It does the same as `/resetstats` in the chats.
- **Max volume:** an optional `PUMP.max_volume` setting, in liters or gallons (`PUMP.max_volume_unit`). Once the pump has moved that much air since the stats were last reset, it stops taking requests. The run that reaches the limit is cut short at the limit and the rest of the queue is dropped. The bot announces it in every chat with a panel, naming whoever popped it. Resetting the stats, from the chats or the agent, opens the pump again. Ignored unless `liters_per_minute` is set.
- **Reset on start:** when the agent starts and the hub has stats for it, the Status tab asks whether to reset them or keep them.
- **Volume per pumper:** Top pumpers on the panels, in `/stats` and on the agent page now show how much air each person pumped, in liters and gallons, next to their time. Shown when the pump's flow rate is set.

- **Voice guide:** added `docs/VOICE.md`, which describes Professor Rusty's voice and how to write in it.
### Changed
- **Rusty's voice refresh:** the bot now speaks in a new Rusty voice across Telegram, Discord, result wording, the agent page and the docs. There is no protocol change and no `agent.ini` change, so deploying the Hub alone ships it. Rusty may call you a fond insult from a short list in `docs/VOICE.md` (for example "guinea pig" or "menace").

- The agent page is titled "Rusty's Pump-o-Matic" rather than the pump's name, and picks up Professor Rusty's voice in its welcome, empty states, pairing steps and confirmations. Errors, warnings and settings help stay plain.
- An `agent.ini` with invalid values no longer stops the agent. It opens the settings page with the errors showing and doesn't touch the plug or the hub until they're fixed.
- The page only answers requests for `127.0.0.1` or `localhost`, and only from the page itself.
- The agent prints the page's address when it starts, and still prints the pairing code in the terminal. No `agent.ini` keys were renamed or removed, and the hub protocol stays at version 1. The new messages are optional, so older agents and hubs keep working.
- Updated `AGENT_SETUP.md` and `AGENT_SETUP_WINDOWS.md` to match.
- On Telegram, `/unpair` only works in a private chat with the bot, with or without a name. In a group the bot asks you to message it directly.

## [0.1.0] - 2026-12-28

The first release: a rewrite of the original `kasa-telegram-bot` v2 as a hub and an agent.

### Added

- **Hub:** the Telegram and Discord bots. It keeps accounts, pairing, panels, permissions, press cooldowns and stats in SQLite, and never touches hardware. Agents connect to it over a WebSocket at `/agent`. Runs in Docker behind a Cloudflare Tunnel.
- **Agent:** runs next to the plug and camera and dials out to the hub, so it needs no open ports. It owns the queue, the timers and switch-off. It switches off at start, after every run and when it loses the hub, and latches a fault when a switch-off isn't confirmed.
- **Plugs:** TP-Link Kasa, and Geeni and other Tuya plugs over local control with tinytuya. Setup guide: `AGENT_SETUP_TUYA.md`.
- **Webcam:** photos from an OpenCV camera, and a test-pattern stub for trying it without hardware.
- **Panels:** post controls into any chat with `/panel`. Anyone can press the pump and photo buttons, and only the owner can pause, resume and stop.
- **Commands:** `/pump` with a note, `/stats`, `/resetstats`, `/devices`, `/unpair`, and `/link` to join a Telegram and a Discord account into one.
- **Stats:** total on time, air pumped and Top pumpers, kept per pump on the hub.
- **Professor Rusty:** the bots' voice. The hub writes every reply, so agents send what happened (a result code with its numbers) and the hub words it. Agents from before result codes still work; their replies show in their own plain wording.
- **Agent zip:** `packaging/build_agent_zip.sh` builds `pump-o-matic-agent.zip` and refuses to include config, tokens or databases. GitHub Actions runs the tests and builds the zip on every push, and attaches it to each release.

[Unreleased]: https://github.com/ProfessorRusty/pump-o-matic/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/ProfessorRusty/pump-o-matic/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/ProfessorRusty/pump-o-matic/releases/tag/v0.1.0

# Changelog

Notable changes to pump-o-matic. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

Add each change under **Unreleased** as you make it. To release, see [Releases](README.md#releases) in the README.

## [Unreleased]

### Added

- **Agent settings page:** the agent's local page (`http://127.0.0.1:8781`) is now a small app with Status, Pairing and Settings tabs. It updates live and loads nothing from outside your computer.
- **Settings form:** edit every `agent.ini` setting with labels, help text and checks beside each field. Save is disabled until everything is valid. Fields that don't apply to the chosen plug driver are hidden, and buttons are an editable list of durations. Saving keeps your comments, writes the file safely, and applies the change without restarting the program. If the new settings fail to start, the agent goes back to the old ones.
- **Secrets stay hidden:** the Kasa password and Tuya local key show only as "set". Leave them alone to keep them, type a new value, or clear them.
- **Guided pairing:** the Pairing tab shows the code in large type, a copy button for the `/pair CODE` command, a countdown, and steps for Telegram and Discord. An expired code can be replaced with one click. The tab switches to the owner's name once the hub confirms, and shows the hub's reason if it refuses. You can also forget a pairing, with a confirmation and a reminder to `/unpair`.
- **First-run setup:** starting the agent with no `agent.ini` creates one and opens the settings page, rather than exiting. The first save moves you on to pairing.
- **Unpair picker:** `/unpair` with no name shows a button for each device, so you can remove the one you mean. Devices with the same name get an id tail on their buttons (and in the list) to tell them apart, and a button removes that exact device. Only the device's owner can press it. `/unpair NAME` still works. On Discord the `name` option is now optional, and the picker is private.

### Changed

- An `agent.ini` with invalid values no longer stops the agent. It opens the settings page with the errors showing and doesn't touch the plug or the hub until they're fixed.
- The page only answers requests for `127.0.0.1` or `localhost`, and only from the page itself.
- The agent prints the page's address when it starts, and still prints the pairing code in the terminal. The `agent.ini` keys and the hub protocol are unchanged.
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

[Unreleased]: https://github.com/ProfessorRusty/pump-o-matic/commits/main

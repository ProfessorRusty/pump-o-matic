# Changelog

Notable changes to pump-o-matic. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

Add each change under **Unreleased** as you make it. To release, see [Releases](README.md#releases) in the README.

## [Unreleased]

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

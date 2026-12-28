# Deploying the hub with Docker and a Cloudflare Tunnel

The hub runs in Docker next to a `cloudflared` container. The tunnel connects *out* to Cloudflare, so you don't need to open or forward any ports on your router. Agents anywhere connect to `wss://pump.<your-domain>/agent`, and Cloudflare provides the TLS certificate.

```
agent (anywhere) ──wss──► Cloudflare ──tunnel──► cloudflared ──► hub:8780   (both in Docker here)
```

The same files work on a Raspberry Pi with a 64-bit OS, since every image is built for amd64 and arm64.

## 1. Data folder

`data/` holds `hub.ini` (with the bot token) and `pumpomatic.db`. Git ignores it.

```sh
mkdir -p data && chmod 700 data
cp hub.ini pumpomatic.db data/     # or start the container once and it creates data/hub.ini
```

In `data/hub.ini`, set `TELEGRAM.owner_ids` to your Telegram user id. Only listed owners can `/pair` a pump to this hub. The hub logs your id when you send `/start`. For Discord, see [Adding Discord](#adding-discord) below.

To let someone else pair a pump, add their id to `owner_ids` (comma-separated), then run `docker compose restart hub`. The bot tells them their id when it refuses their `/pair`. Agent setup for other people is in [AGENT_SETUP.md](../AGENT_SETUP.md).

Only one process can poll Telegram per bot token, so stop any hub you started with `uv run` first. The same goes for a Discord token: two hubs on one would both answer every command.

## 2. Create the tunnel in Cloudflare

The dashboard wording changes from time to time. These are the steps as of late 2026:

1. In the Cloudflare dashboard, open **Zero Trust** (Cloudflare One), then **Networks → Tunnels → Create a tunnel**.
2. Choose **Cloudflared**, name it `pump-o-matic` and save.
3. On the install screen, pick **Docker** and copy the token: the long string after `--token`. You don't need to run the command it shows.
4. Add a **public hostname**:
   - Subdomain: `pump` (or anything you like)
   - Domain: your domain
   - Service: type **HTTP**, URL **`hub:8780`**. This is the Compose service name, not `localhost`.
5. Save. WebSockets are on by default for proxied hostnames.

## 3. Start it

```sh
cp .env.example .env               # then paste the token after TUNNEL_TOKEN=
docker compose up -d --build
docker compose logs -f tunnel      # wait for "Registered tunnel connection"
curl https://pump.<your-domain>/healthz   # {"ok": true}
```

## 4. Point an agent at it

A new `agent.ini` already points at `wss://pump-o-matic.rustys-workshop.dev/agent`, the default in `src/pumpomatic/agent/settings.py`. Change that default if you host the hub under another name. For an existing agent, set it in `agent.ini`:

```ini
[HUB]
url = wss://pump.<your-domain>/agent
```

An agent that's already paired keeps its token, so it reconnects as the same device. A new machine shows a pairing code. Send it to the bot with `/pair CODE`.

## Day to day

| Task | Command |
| --- | --- |
| Logs | `docker compose logs -f hub` |
| Restart after a code change | `docker compose up -d --build hub` |
| Stop | `docker compose down` |
| Back up | copy `data/` while the hub is stopped, or use `sqlite3 data/pumpomatic.db ".backup backup.db"` |

## Adding Discord

The same container runs the Discord bot when `DISCORD.bot_token` is set. Discord connects out over a WebSocket, like Telegram's long polling, so the tunnel needs no change.

1. In the [Discord Developer Portal](https://discord.com/developers/applications), create an application, for example "Professor Rusty".
2. **Bot**: click **Reset Token** and copy it. Leave the privileged intents off; the bot doesn't need them.
3. **Installation**: untick **User Install**, keep **Guild Install**, and set **Install Link** to **None**. The hub logs its own invite link with the right permissions.
4. In `data/hub.ini`:

   ```ini
   [DISCORD]
   bot_token = <the token>
   owner_ids =
   ```

   You can leave `owner_ids` empty and link your Discord account to your Telegram one (below). That pairs as an owner from either. To let someone pair from Discord without a Telegram account, add their Discord user id. The bot tells them their id when it refuses their `/pair`.
5. Rebuild and restart: `docker compose up -d --build hub`.
6. The hub registers the slash commands and sets the app's description (Professor Rusty's, from `hub/discord.py`) at every start, so edit them there, not in the Portal. In `docker compose logs hub`, find `Discord: connected as …. Invite link: https://discord.com/oauth2/authorize?…`. Open it, pick your server and approve.
7. In Discord, type `/link`. Copy the code from the reply, then send `/link CODE` to the bot on Telegram, in a private chat. Your pumps now work from both.
8. In a channel, send `/panel`.

To let someone add the bot to their own server, send them the invite link from the log.

## Moving to the Raspberry Pi

1. Copy the project and `data/` to the Pi. Leave `.venv` behind.
2. Copy `.env` too, or create a new tunnel.
3. On the Pi, run `docker compose up -d --build`.
4. Stop the containers on the old machine first. Two hubs on one bot token would fight over Telegram updates and answer Discord commands twice, and two connectors on one tunnel would split agent traffic between two hubs.

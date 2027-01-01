# Setting up a pump-o-matic agent on Windows

🦝 *Ah, a new lab partner with their own equipment. Professor Rusty here. Follow along step by step, and we'll have your apparatus on the bench before the coffee cools.*

The **agent** is the small program that runs on a computer next to your pump and webcam. It connects out to the pump-o-matic hub over the internet. When people press buttons in Telegram or Discord, the hub passes the press to your agent, and the agent switches your plug and takes photos.

```
Telegram ─┐
Discord  ─┴► hub (pump-o-matic.rustys-workshop.dev) ◄── your agent ──► smart plug
                                                                    └─► webcam
```

You don't need to open any ports or change your router. The agent always dials out.

This guide uses plain Python and the Command Prompt or PowerShell. It doesn't need any developer tools. Using Linux, macOS or uv instead? See [AGENT_SETUP.md](AGENT_SETUP.md).

**Safety first.** The agent switches the plug off when it starts, after every run, and whenever it loses the hub. But a software timer is not a safety device. A power cut, a crash, Windows going to sleep, or a closed window can still leave the plug on. Only connect something where that would be acceptable, and keep your own way to cut the power.

## What you need

*Every good experiment starts with a proper inventory. Check yours twice. I certainly would.*

- A Windows 10 or 11 PC that stays on near the pump.
- A **smart plug** on the same network as that PC: a **TP-Link Kasa** plug, or a **Geeni** or other Tuya plug (see [AGENT_SETUP_TUYA.md](AGENT_SETUP_TUYA.md)). You can skip this to test, or to run a camera only.
- A **USB webcam**, if you want photos (optional).
- **Telegram** or **Discord** (or both), and permission from the hub's admin to pair a pump. See step 6.

## 1. Install Python

*First, the foundations. Even a genius needs a working Python.*

1. Download **Python 3.13** from [python.org/downloads/windows](https://www.python.org/downloads/windows/). Choose "Windows installer (64-bit)". Anything from 3.11 up works.
2. Run the installer. On the first screen, tick **"Add python.exe to PATH"**, then click **Install Now**.
3. Open **Command Prompt**. Press the Windows key, type `cmd` and press Enter. Then check the install:

   ```bat
   py --version
   ```

   It should print `Python 3.13.x`. If `py` isn't found, close and reopen Command Prompt, or run the installer again with "Add python.exe to PATH" ticked.

## 2. Get the agent and install it

1. Download [pump-o-matic-agent.zip](https://github.com/ProfessorRusty/pump-o-matic/releases/latest/download/pump-o-matic-agent.zip) from the latest release.
2. Right-click it, choose **Extract All…**, and extract it somewhere permanent, such as `C:\pump-o-matic-agent`. Don't run it from inside the zip, or from Downloads if you clean that folder out.
3. In Command Prompt, go to that folder and install:

   ```bat
   cd C:\pump-o-matic-agent
   py -m venv .venv
   .venv\Scripts\python -m pip install ".[agent,webcam]"
   ```

This puts the agent and everything it needs into a private `.venv` folder inside `C:\pump-o-matic-agent`. Nothing else on your PC changes. Leave out `,webcam` (type `".[agent]"`) if you don't have a camera. The install downloads about 70 MB, mostly the camera library.

To uninstall everything later, delete the folder.

## 3. Create your config

```bat
.venv\Scripts\pumpomatic-agent
```

The first run creates **`agent.ini`** in the folder, and keeps running. It prints the address of its settings page:

```
Settings page: http://127.0.0.1:8781
```

Open that address in your browser. It opens on the **Settings** tab with a welcome message, and nothing connects to the hub until you save. Keep `agent.ini` private: it can hold your Kasa password or your Tuya plug's key.

## 4. Fill in your settings

*The paperwork. I know, darling, but sloppy notes make for sloppy science. Happily, you now get a proper form, and it scolds you before you make a mess.*

On the **Settings** tab, every setting has a label and a line of help, grouped under the same names as in `agent.ini`. Change what you need, then press **Save**.

- **Mistakes show up beside the field** as you type, and Save stays switched off until they're fixed.
- **Fields you don't need are hidden.** Pick `kasa` or `tuya` as the plug driver and only that driver's fields appear.
- **Buttons are a list of durations.** Add and remove the seconds you want.
- **Passwords and keys are never shown.** A stored one says "set". Leave it alone to keep it, type a new one to replace it, or choose to clear it.
- **Saving applies straight away.** The agent switches the plug off, restarts the plug, camera and hub connection, and tells you when the new settings are live. If something fails to start, it goes back to your old settings and shows you why. Your pairing is kept.
- **The one exception is the page's own port.** A new `[UI] port` applies the next time you start the agent.

After your first save, the page moves you on to the **Pairing** tab.

Prefer Notepad? `agent.ini` still works exactly as before (`notepad agent.ini`, then restart the agent), and the form writes to the same file. It keeps your comments. Below is what each setting means.

### Hub

```ini
[HUB]
url = wss://pump-o-matic.rustys-workshop.dev/agent
name = Rusty's garage pump
```

- `url`: already set to the hosted hub. Change it only if the hub's admin gives you a different address.
- `name`: **change this.** It's what people see in chats and in `/devices`. If you run more than one agent, give each a different name.

### Plug

```ini
[PLUG]
driver = kasa
ip = 192.168.1.50
username =
password =
device_id =
local_key =
version =
```

- `driver`: `kasa` for a Kasa plug, `tuya` for a Geeni or other Tuya plug, `stub` for a pretend plug that only logs (good for a first test), or `none` for a camera with no pump.
- `ip`: the plug's address on your network. Leave it blank if it's your only Kasa device, and the agent will find it. To list your plugs, run this in the agent folder:

  ```bat
  .venv\Scripts\kasa discover
  ```

- `username` and `password`: your TP-Link/Kasa account, which only newer plugs need. Fill in both or neither. They stay on your PC and are never sent to the hub.
- `device_id`, `local_key` and `version`: for a Tuya plug only. Kasa plugs leave them blank. **Using a Geeni or other Tuya plug?** Follow [AGENT_SETUP_TUYA.md](AGENT_SETUP_TUYA.md) to get them, then come back for `[PUMP]`.

### Pump

```ini
[PUMP]
buttons = 2, 5, 10
max_seconds = 60
max_user_in_queue = 3
gap_seconds = 3
liters_per_minute = 1.3
max_volume = 0
max_volume_unit = liters
```

| Setting | What it does |
| --- | --- |
| `buttons` | One ⚡ button per duration, in seconds |
| `max_seconds` | The longest single run allowed, whatever is asked |
| `max_user_in_queue` | How many runs one person can have waiting |
| `gap_seconds` | Pause between one run ending and the next starting |
| `liters_per_minute` | Your pump's flow, for the "Air pumped" stat and each top pumper's air. Set it to `0` to hide them. |
| `max_volume` | Optional. Once the pump has moved this much air since the stats were last reset, it stops taking requests and the bot tells every chat with a panel who popped it. The run that reaches the limit stops at the limit. `0` or blank turns it off. Only works when `liters_per_minute` is set. |
| `max_volume_unit` | `liters` or `gallons`, for `max_volume` |

*Know your limits, lab partner. Balloons certainly do.*

### Webcam

```ini
[WEBCAM]
driver = opencv
port = 0
resolution_width = 1920
resolution_height = 1080
```

- `driver`: `opencv` for a real camera, `stub` for a test pattern, or `none` for no 📸 button.
- `port`: the camera number. `0` is usually the first webcam. On a laptop, `0` is often the built-in camera, so try `1` for a USB one.
- Webcams must be allowed in Windows Settings → Privacy & security → **Camera**. Turn on "Let desktop apps access your camera".

### The settings page

*My bench, your view. Everything the apparatus is up to, without squinting at a terminal.*

```ini
[UI]
port = 8781
```

The agent serves this page, **Rusty's Pump-o-Matic**, at http://127.0.0.1:8781. It has three tabs:

- **Status** shows whether you're connected and what the pump is doing. The Pump card has your stats from the hub: total on time, air pumped, and how much of the max volume is used, with a **Reset stats** button. The **Top pumpers** card lists the top 10, with each person's time and air pumped. Below them are a live queue that reads like a chat (who queued what, with their messages) and a collapsed **Debug log** you can open for a terminal-style view of everything the agent is doing. When the agent starts and the hub has stats for it, the tab asks whether to reset them or keep them.
- **Pairing** guides you through pairing.
- **Settings** is the form.

Only your PC can open it. Set the port to `0` to turn it off; you'll then edit `agent.ini` by hand.

If `agent.ini` has a mistake when the agent starts, it doesn't give up. It opens the page on the default port with the Settings tab and the errors showing, and waits without touching the plug or the hub until you've fixed them.

## 5. Start the agent

*The moment of truth. Watch for your pairing code: it's shy and only sticks around for 10 minutes.*

If you've just saved your settings, the agent is already running, so skip to the **Pairing** tab. Otherwise double-click **`start-agent.bat`** in the agent folder, or run this in Command Prompt:

```bat
.venv\Scripts\pumpomatic-agent
```

While it's unpaired, the **Pairing** tab shows the code in large type, the exact command to send, and a countdown. Press **Copy** to put `/pair CODE` on your clipboard. The window still prints it too:

```
    Pair this device: send  /pair K88PG8  to the bot.
```

The code is valid for 10 minutes. When it expires, the page says so. Press **Get a new code**, with no need to restart the agent. If the hub is unreachable, the tab says the agent is waiting and shows the last error.

If **Windows Defender Firewall** asks about Python, allow it on **Private networks**. The agent needs that to find and talk to your plug.

**To stop the agent, press Ctrl+C in its window.** That switches the plug off cleanly before it exits; with `start-agent.bat`, answer `Y` when asked "Terminate batch job?". **Don't close the window with the ✕ while a run is going.** That kills the agent instantly, and the plug can stay on.

## 6. Pair it

*Time we were properly introduced. Keep that code between us.* 😉

The Pairing tab lists these steps for Telegram and Discord too. Pair from whichever platform you use. To use both, pair from one and link the other afterwards (see below).

**Telegram**

1. Open a **private** chat with **@rustys_pump_o_matic_bot** and send `/start`.
2. Send `/pair CODE`, using the code your agent showed.

**Discord**

1. Add **Professor Rusty** to a server you manage with [this invite link](https://discord.com/oauth2/authorize?client_id=1586880253123493940&scope=bot+applications.commands&permissions=274878008320). You need the Manage Server permission there. The link asks only for the permissions the bot uses: viewing channels, sending messages and photos, and replying to its own panels.
2. In any channel of that server, type `/pair` and enter the code. Only you see the code and the reply.

If the bot says it only pairs pumps for its owners, it also tells you your user id on that platform. Send that id to the hub's admin. Once they've added you, pair again. If you're already an owner on the other platform, link your accounts instead; then you can pair from either.

Once paired, the agent saves a token in `agent-state.json` and reconnects by itself from then on. The Pairing tab switches to show your name as the owner within a few seconds, with no refresh. If the hub turns the pairing down, the tab shows its reason. Keep that file private. Anyone who has it could pose as your pump.

To move the pump to a different account, press **Forget pairing** on the Pairing tab and confirm. The agent deletes its token and shows a new code. The hub still lists the pump, so also send `/unpair name` to the bot.

## 7. Post your controls

*Now put your apparatus on display. Go on, your lab partners are waiting.*

In any Telegram group after adding the bot to it, or any channel in a Discord server that has the bot, send:

```
/panel
```

If you have more than one pump, send `/panel Rusty's garage pump`. Everyone in the group can now tap ⚡ to queue a run and 📸 for a photo. Only you can use ⏸ Pause, ▶ Resume and ⏹ Stop.

| Command | What it does |
| --- | --- |
| `/devices` | Your pumps and whether they're online |
| `/panel [name]` | Post the controls in this chat |
| `/pump [@owner\|all] seconds [message]` | Queue a run with a short message, up to the longest button. With several pumps in a chat, name the owner, use `all`, or reply to a pump's panel. |
| `/stats` | Total on time, air pumped and the top 10 pumpers, with each one's time and air pumped |
| `/resetstats [name]` | Start your pump's stats from zero, which also refills the max volume. **Reset stats** on the agent's Status tab does the same. |
| `/unpair [name]` | Remove a pump from your account. With no name, the bot shows a button for each of your pumps. On Telegram, send it in a private chat with the bot. |
| `/link [CODE]` | Link your Telegram and Discord accounts (see below) |
| `/unlink` | Split them again |

On Discord, `/pump` has a `device` option instead of `@owner` and replies: start typing and pick a pump from the list.

### Using both Telegram and Discord

*Pumping on both? Ambitious. I like that in a lab partner. Link them, and I'll keep one set of notes on you.*

Link your two accounts once, and your pumps, owner buttons and stats work from both. Your runs count once toward the per-person queue limit, and once on Top pumpers.

1. Send `/link` to the bot on either platform: in a private chat on Telegram, or anywhere on Discord. It replies with a code that only you can see.
2. Within 10 minutes, send `/link CODE` from your account on the other platform.

Keep the code to yourself: whoever redeems it gets control of your pumps. `/unlink` splits the accounts again. The pumps stay with the account you didn't send it from.

## Keep it running

- **Stop the PC sleeping.** In Settings → System → Power & battery (or Power & sleep), set sleep to **Never** while plugged in. A sleeping PC can't switch the plug off.
- **Start at login.** Press Windows key + R, type `shell:startup` and press Enter. A folder opens. Right-click `start-agent.bat`, choose **Create shortcut**, and drag the shortcut into that folder. The agent then starts in its own window each time you log in.

## Updating

When the hub's admin sends a new zip:

1. Stop the agent with Ctrl+C.
2. Extract the new zip **over** your existing folder and say yes to replacing files. Your `agent.ini` and `agent-state.json` aren't in the zip, so they're kept.
3. Reinstall, in the agent folder:

   ```bat
   .venv\Scripts\python -m pip install ".[agent,webcam]"
   ```

4. Start the agent again. It reconnects as the same pump, with no new pairing.

## Troubleshooting

*Even the finest experiments misbehave. Don't panic. Consult the chart.*

| You see | What to do |
| --- | --- |
| `'py' is not recognized…` | Python isn't on PATH. Run the Python installer again, choose **Modify**, and tick "Add Python to environment variables". Then reopen Command Prompt. |
| `'.venv\Scripts\pumpomatic-agent' is not recognized…` | You're not in the agent folder, or step 2 didn't finish. `cd C:\pump-o-matic-agent` and rerun the install line. |
| `Can't connect to the hub: … getaddrinfo failed` | The PC can't look up the hub's address. Check the internet connection and the `url` spelling. The agent keeps retrying by itself. |
| `Can't connect to the hub: … 502` or connection refused | The hub is down or restarting. The agent reconnects once it's back. |
| `Hub rejected us: Unknown device token. Pair again.` | The pump was removed with `/unpair`, or the hub lost its data. The agent shows a new pairing code; send it with `/pair CODE`. |
| `Hub speaks protocol N; update the agent.` | Get the latest zip from the hub's admin and follow "Updating". |
| The Pairing tab says the code expired | Press **Get a new code**. |
| The page opens on Settings with red errors and nothing connects | `agent.ini` has an invalid value. Fix the marked fields and press Save. |
| `Too many devices are waiting to pair` | Try again in a few minutes. |
| `Set PLUG.ip to select a plug. Discovered: …` | More than one Kasa device answered. Copy the right address into `ip`. |
| `Set PLUG.ip … Discovered: none` | No plug answered. Check that the plug is on the same network as the PC, and that the firewall allows Python on Private networks. Or put the plug's IP from the Kasa app into `ip`. |
| `Could not open webcam 0` | Try `port = 1`. Close any other app using the camera, such as Teams, Zoom, OBS or the Camera app. Check the camera privacy setting in step 4. |
| Errors that start `Tuya plug:` or mention `PLUG.local_key` | See the troubleshooting table in [AGENT_SETUP_TUYA.md](AGENT_SETUP_TUYA.md). |
| Panel says the plug is **FAULT** | The plug didn't confirm it switched off. **Check it by hand.** The agent keeps trying to switch it off but takes no new runs until you restart it. |
| Buttons say "is offline" | The agent isn't running or can't reach the hub. Check its window or the Status tab. |
| Panel says **Max volume reached** | The pump has moved its `max_volume` since the stats were last reset. Send `/resetstats`, or press **Reset stats** on the Status tab, to pump again. |

## What the agent shares with the hub

- **Sent:** your pump's name, the buttons and limits from `[PUMP]`, the live queue (who's waiting and for how long), how long each run lasted, photos (only when someone taps 📸), and who popped it when the pump reaches its max volume.
- **Never sent:** your Kasa username and password, your Tuya plug's device ID and local key, your plug's IP address and your camera settings.
- **Received:** your pump's stats, including the top pumpers' display names, shown on your settings page.

The settings page is local too. It only answers requests for `127.0.0.1` or `localhost` from your own PC, and it never shows your passwords, keys or pairing token.

## Removing a pump

*Leaving so soon? The lab door is always open.*

1. Send `/unpair` to the bot and press the pump's button, or send `/unpair name`. On Telegram, do this in a private chat with the bot.
2. Press **Forget pairing** on the Pairing tab, or stop the agent and delete `agent-state.json`.
3. To start over, run the agent again for a new pairing code. To remove it completely, delete the agent folder.

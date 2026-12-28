# Using a Geeni or other Tuya plug

🦝 *A Geeni plug, is it? Clever little things, but shy. They won't take orders from a stranger until you've learned their secret handshake. Professor Rusty will walk you through it. It's a longer experiment than a Kasa plug, so pour a fresh coffee first.*

This guide adds one step to the normal agent setup: getting your plug's **local key**, so the agent can switch it over your home network. Do it alongside [AGENT_SETUP.md](AGENT_SETUP.md) (Linux and macOS) or [AGENT_SETUP_WINDOWS.md](AGENT_SETUP_WINDOWS.md) (Windows). Install the agent from step 1 or 2 of that guide first, then come back here before you fill in `[PLUG]`.

**Which plugs work?** Geeni plugs are made by Tuya, like plugs sold under many other names that use the **Smart Life** or **Tuya Smart** app. If your plug's app looks like Geeni or Smart Life, it's almost certainly Tuya. The agent supports **single-outlet** plugs. Power strips and multi-outlet plugs aren't supported yet.

**How it works.** The agent talks to the plug directly on your network, using [tinytuya](https://github.com/jasonacox/tinytuya). It never goes through Tuya's or Geeni's cloud. The plug encrypts its local traffic with a 16-character **local key**, and the only place to get that key is Tuya's developer website. You do that once, below. After that, the agent needs no Tuya account and no internet connection to the plug.

**This plug has a different safety check.** After every switch-off, the agent asks the plug whether it's really off. If the plug doesn't confirm, the panel shows **FAULT** and the agent takes no new runs until you restart it. The [safety notes](AGENT_SETUP.md) in the main guide still apply.

## What you need

*Inventory, darling. A phone, a plug and a little patience.*

- The plug, plugged in near the pump, on the **same Wi-Fi network** as the agent's computer.
- A phone with the **Smart Life** app, from the App Store or Google Play.
- About 30 minutes.

## 1. Move the plug to the Smart Life app

*Tuya's developer site only shakes hands with Smart Life and Tuya Smart accounts, not Geeni ones. So first, a small relocation.*

If your plug is already in **Smart Life** or **Tuya Smart**, skip to step 2.

1. In the **Geeni** app, remove the plug: open it, open its settings, and choose **Remove Device**.
2. Put the plug in pairing mode. Hold its button for about 5 seconds, until the light blinks quickly.
3. In **Smart Life**, sign up with a real account (not a guest account) and tap **+** to add the plug. It works there just as it did in Geeni.

From now on, use Smart Life for this plug, not Geeni. **Don't remove and re-add the plug again later.** Each time a plug is paired it gets a new local key, and the agent stops working until you update `agent.ini` (see "Updating the key").

## 2. Make a Tuya developer account and project

*The paperwork office. Tuya rearranges its furniture often, so the buttons may have wandered a little. Look nearby.*

1. Sign up at [platform.tuya.com](https://platform.tuya.com) (it may also appear as iot.tuya.com). It's free. If you're asked for an account type, choose **Skip this step**.
2. In the left menu, click **Cloud**, then **Create Cloud Project**.
   - **Project name and description:** anything, such as "pump-o-matic".
   - **Industry:** Smart Home. **Development Method:** Smart Home.
   - **Data Center:** the one for your region. In the US, choose **Western America Data Center**. In Europe, try **Central Europe Data Center** first.
3. Click **Create**. If it then asks you to authorize API services, click **Authorize**. You can also skip the setup wizard it offers.
4. Open the project's **Service API** tab. Make sure **IoT Core** and **Authorization** are listed. If one is missing, click **Go to Authorize**, pick it, and click **Subscribe**. Turn off popup blockers first: when one blocks this, nothing happens and there's no error.

## 3. Link your Smart Life account

*Now we introduce your phone to the project. Have it ready.*

1. In the project, open the **Devices** tab, then **Link Tuya App Account**, then **Add App Account**.
2. If it asks how to link, choose **Automatic** and **Read Only Status**. The agent can still switch the plug: it doesn't use the cloud for that. A QR code appears.
3. In **Smart Life** on your phone, open the **Me** tab and tap the scan icon in the top-right corner. Scan the QR code and confirm.
4. Back on the website, your plug should now appear under **Devices**.

**No devices?** The project's data center doesn't match your Smart Life account. Edit the project and add another data center, or create a new project with a different one. Some UK users needed Central Europe rather than Western Europe.

**QR code won't scan?** Turn off dark-mode browser extensions such as Dark Reader, then reload the page.

## 4. Get the key with the tinytuya wizard

*The moment of revelation. The wizard asks the cloud for your plug's secret, once, and writes it down for you.*

On the project's **Overview** tab, find the **Access ID/Client ID** and **Access Secret/Client Secret**. Keep that page open.

Open a terminal in the agent's folder, the one where `agent.ini` lives, and run the wizard:

**Linux and macOS**

```sh
uv run python -m tinytuya wizard
```

**Windows** (Command Prompt, in `C:\pump-o-matic-agent`)

```bat
.venv\Scripts\python -m tinytuya wizard
```

Answer its questions:

| It asks for | Type |
| --- | --- |
| API Key | the **Access ID/Client ID** |
| API Secret | the **Access Secret/Client Secret** |
| any Device ID | `scan`, or the plug's Device ID from the website's **Devices** tab |
| Your Region | the data center you chose: `us` for Western America, `us-e` for Eastern America, `eu` for Central Europe, `eu-w` for Western Europe, `in` or `sg` |
| Download DP Name mappings? | `n` (the agent doesn't need them) |
| Poll local devices? | `Y` |

The wizard lists your devices. Find your plug by its name in Smart Life:

```
    [
        {
            "name": "Pump plug",
            "id": "eb1234567890abcdefgh",
            "key": "a1B2c3D4e5F6g7H8",
            ...
        }
    ]
```

After polling, it also shows each plug's **IP address** and **version**, such as `3.3`:

```
Pump plug   Product ID = keyabc123  [Valid Broadcast]:
    Address = 192.168.1.77   Device ID = eb1234567890abcdefgh (len:20)  Local Key = a1B2c3D4e5F6g7H8  Version = 3.3  Type = default, MAC = ...
```

If a plug shows no address, it didn't answer the scan. That's often a firewall. See "Troubleshooting".

**Keep the new files private.** The wizard saves `tinytuya.json` (your Tuya API secret), plus `devices.json`, `tuya-raw.json` and `snapshot.json` (your plugs' keys) in this folder. Treat them like `agent.ini`. Keep them if you might run the wizard again, and never share them.

## 5. Fill in `[PLUG]`

*Copy carefully now. One wrong character and the plug will pretend it's never met you.*

Open `agent.ini` and fill in `[PLUG]` with what the wizard showed:

```ini
[PLUG]
driver = tuya
ip = 192.168.1.77
username =
password =
device_id = eb1234567890abcdefgh
local_key = a1B2c3D4e5F6g7H8
version = 3.3
```

- `driver`: `tuya`.
- `device_id`: the plug's `id` from the wizard.
- `local_key`: the plug's `key`, exactly 16 characters. Keys mix capitals, numbers and symbols, so copy and paste it rather than retyping it.
- `ip`: the plug's address. If you leave it blank, the agent searches the network for the plug at every start. That can take up to 18 seconds, and needs the firewall to allow it (see "Troubleshooting").
- `version`: the plug's protocol version, from `3.1` to `3.5`. Leave it blank to detect it at start, which also searches the network.
- `username` and `password`: leave blank. They're for Kasa plugs.

**Give the plug a fixed address.** Your router can hand the plug a different IP after a power cut. In your router's settings, look for **DHCP reservation** (or "static lease" or "address reservation") and reserve the plug's current IP. Or leave `ip` blank and let the agent find the plug each time.

## 6. Test it

*Stand back, lab partner.*

Start the agent, as in the main guide. A working plug logs:

```
Connected to Tuya plug eb1234567890abcdefgh at 192.168.1.77 (protocol 3.3).
Plug ready (tuya driver). Power is off.
```

Continue with pairing in the main guide. Once your panel is up, tap the shortest ⚡ button and check that the plug clicks on, then off.

## Updating the key

The local key changes whenever the plug is reset, or removed and added again in Smart Life. When that happens, the agent stops at startup with a "Check PLUG.local_key and PLUG.version" error. To fix it, run the wizard again (step 4) and copy the new `key` into `local_key`.

The wizard needs the **IoT Core** service, and Tuya gives that as a free trial, typically for one month. If the wizard fails after that, renew it at [platform.tuya.com](https://platform.tuya.com): go to **Cloud**, then **Project Management**, and look for **Extend trial period** or **Upgrade IoT Core Plan** (the free trial edition). Tuya asks a few questions and usually approves within minutes. **The agent itself doesn't need the trial.** A plug that already works keeps working after the trial ends.

## Troubleshooting

*When the handshake fails, it's nearly always one of these.*

| You see | What to do |
| --- | --- |
| `PLUG.local_key must be the 16-character key…` | The key in `agent.ini` is the wrong length. Copy it again from the wizard, with no quotes or spaces. |
| `Tuya plug: Check device key or version. Check PLUG.local_key and PLUG.version.` | The key or version is wrong, or the plug was paired again and has a new key. Run the wizard again. Also try `version = 3.4` or `3.5`, or leave it blank. |
| `Tuya plug: Network Error: Unable to Connect.` or `Device Unreachable` | Check the plug is powered and on the same network, and that `ip` is still its address (see the wizard, or your router's device list). Close any other program that controls the plug locally, such as Home Assistant: Tuya plugs accept one local connection at a time. If this keeps happening, try closing the Smart Life app on your phone too. |
| `No Tuya device … answered on the network` | The agent couldn't find the plug with a network search. Set `ip` and `version` from the wizard, so no search is needed. Or allow it through your firewall: UDP ports 6666, 6667 and 7000 in, and TCP 6668 out. On Windows, allow Python on **Private networks**. |
| `…answered without an on/off switch. Is it a single plug?` | The device isn't a single plug: a bulb, a power strip or a sensor. Check you copied the right `device_id`. |
| The wizard says `Check DeviceID and Region` or finds no devices | The region doesn't match your project's data center, or your Smart Life account isn't linked yet (step 3). |
| The wizard can't get keys after a month | The IoT Core trial has ended. Renew it (see "Updating the key"). |
| Panel says the plug is **FAULT** | The plug didn't confirm it switched off. **Check it by hand.** The agent keeps trying but takes no new runs until you restart it. |

## What stays on your computer

The device ID, local key, IP address and the wizard's files stay on your computer, and are never sent to the pump-o-matic hub. The agent doesn't contact Tuya's cloud: only the wizard does, when you run it.

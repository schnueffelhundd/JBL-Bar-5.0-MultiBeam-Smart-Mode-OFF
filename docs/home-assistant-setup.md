# Home Assistant setup (step by step, for beginners)

**Home Assistant is required** for the automatic switching. If you don't use Home
Assistant, you can still run the command by hand (see the README, "Manual use"),
but it won't happen on its own.

Tested with **Home Assistant OS**. Everything below is done in the Home Assistant
web interface. The included script `jbl_standard.py` needs **no extra packages** —
Home Assistant already ships Python, and it can reach the soundbar on your network.

> Throughout this guide, replace `<HA>` with your Home Assistant address
> (for example `192.168.1.10:8123`).

## 1. Install the "File editor" add‑on
*Settings → Add‑ons → Add‑on Store →* search **"File editor"** → **Install** →
**Start** → turn on **"Show in sidebar"** → **Open Web UI**.

(The File editor lets you create/edit files through the browser — no command line.)

## 2. Create the script
In the File editor: **folder icon (top left) → new‑file icon** → name it
**`jbl_standard.py`** (it will live in your config folder, which Home Assistant
calls `/config/jbl_standard.py`).
Paste the contents of
[`../homeassistant/jbl_standard.py`](../homeassistant/jbl_standard.py) → **save**
(the red disk icon). The file should be about 5 KB afterwards.

## 3. Register the command (shell_command)
In the File editor, open **`configuration.yaml`** and add this at the very end
(not indented). **Change the IP** to your soundbar's address:
```yaml
shell_command:
  jbl_bar_standard: "JBL_IP=192.168.1.50 python3 /config/jbl_standard.py"
```
Save.

## 4. Check and restart
Go to **Developer Tools → "YAML" tab → "Check configuration"** (must be green) →
then **"Restart" (full restart)**. Direct link: `http://<HA>/developer-tools/yaml`

> `shell_command` is only registered after a **full restart**.

## 5. Test it
Go to **Developer Tools → "Actions" tab** → search for `jbl` →
choose **`shell_command.jbl_bar_standard`** → **"Perform action"**.
The soundbar should audibly switch to Standard.

- If the action isn't listed: step 3 or 4 wasn't completed.
- If you see `python3: not found`: change `python3` to `/usr/bin/python3` in step 3.

## 6. Create the automation
Go to **Settings → Automations & scenes → Automations → Create automation →
Start with an empty automation → ⋮ (top right) → "Edit in YAML"**, then paste the
contents of
[`../homeassistant/automation.yaml.example`](../homeassistant/automation.yaml.example)
and set **`entity_id`** to your trigger device → **Save**.

**How to find the trigger entity:** go to **Developer Tools → States**, filter by
your device (e.g. `apple`), turn the device on/off, and watch which
`media_player.…` entity changes to `playing`/`idle`. Use that name.

The example waits **10 seconds** after the device turns on, then sends the command
(and once more 20 seconds later as a safety net). This is tuned for waking the
soundbar from standby. If your soundbar needs longer to be ready, increase the
first `delay`.

## 7. Finishing touches
- Give the soundbar a **fixed IP** in your router (DHCP reservation) so the
  command keeps reaching it.
- Watch the first real power‑on: if 10 seconds is too short (Smart comes back
  afterwards), increase the `delay` in the automation.

## Troubleshooting
- **Nothing happens:** correct IP? Soundbar on the same network? Did the test in
  step 5 work?
- **Switches too early (Smart returns afterwards):** increase the `delay`.
- **Action missing from the list:** did you do a full restart after step 3?

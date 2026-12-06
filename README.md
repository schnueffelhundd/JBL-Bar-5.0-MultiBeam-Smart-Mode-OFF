# JBL Bar 5.0 MultiBeam – Turn Smart Mode OFF on startup

[![Buy Me A Coffee](https://raw.githubusercontent.com/pachadotdev/buymeacoffee-badges/main/bmc-yellow.svg)](https://buymeacoffee.com/schnueffelhundd)

The **JBL Bar 5.0 MultiBeam** always powers on in **"Smart Mode"**, and there is
**no setting** to change that — every time you switch it on, Smart Mode is back.
This project automatically switches the soundbar to **"Standard"** (Smart Mode
off) after it turns on, **without modifying the firmware**.

It talks to the soundbar's internal control bus (WAMP over TCP port 9999) and
sends the exact same button event the remote sends when you change the sound
mode. Technical details: [docs/how-it-works.md](docs/how-it-works.md).

> ⚠️ **Not affiliated with JBL/Harman.** Unofficial, use at your own risk.
> Only tested on the **Bar 5.0 MultiBeam** (firmware 23.29.21.70). Other models
> are **not** supported.

## ✅ Requirements (please read first)

- A **JBL Bar 5.0 MultiBeam** on your home network (Wi‑Fi or Ethernet).
- **Home Assistant is required** for the automatic part. The soundbar itself has
  no option to remember "Standard", so something on your network has to send the
  command after each power‑on — this project uses Home Assistant for that.
  (New to Home Assistant? See <https://www.home-assistant.io>.)
- Python 3 (already included on the machine that runs the command; Home
  Assistant brings its own). **No extra Python packages needed.**

You can also run the command **manually** without Home Assistant (see
"Manual use" below), but then it won't happen automatically.

## 🚀 Easiest way: the guided setup

On any computer on the same network that has Python 3, run:

```bash
python3 jbl-setup
```

The assistant will:
1. find your soundbar on the network,
2. test the connection,
3. let you try the "switch to Standard" command live, and
4. create ready‑to‑use Home Assistant files for you (in the `out/` folder).

Then follow [docs/home-assistant-setup.md](docs/home-assistant-setup.md) to paste
those files into Home Assistant.

## 🏠 Home Assistant setup (step by step)

Full beginner‑friendly guide: **[docs/home-assistant-setup.md](docs/home-assistant-setup.md)**.

In short:
1. Copy [`homeassistant/jbl_standard.py`](homeassistant/jbl_standard.py) into your
   Home Assistant `/config/` folder.
2. Add the `shell_command` from
   [`configuration.yaml.example`](homeassistant/configuration.yaml.example) and
   restart Home Assistant.
3. Create the automation from
   [`automation.yaml.example`](homeassistant/automation.yaml.example) and set the
   trigger to the device you turn on when you start watching (e.g. your Apple TV).

## 🔧 Manual use (command line, optional)

```bash
# find the soundbar on the network
python3 jbl_bar.py discover

# switch to Standard (turn Smart Mode off) — safe to run anytime
python3 jbl_bar.py standard
python3 jbl_bar.py standard --ip 192.168.1.50

# flip the mode once / capture bus events (for troubleshooting)
python3 jbl_bar.py toggle
python3 jbl_bar.py listen 60
```

## 📁 Project structure

```
jbl_bar.py                 core module + command line (standard / toggle / listen / discover)
jbl-setup                  interactive setup assistant
homeassistant/
  jbl_standard.py          standalone script to drop into Home Assistant's /config folder
  configuration.yaml.example
  automation.yaml.example
docs/
  how-it-works.md          technical background (WAMP, audmode, firmware)
  home-assistant-setup.md  step-by-step Home Assistant guide
  firmware-notes.md        reverse-engineering notes (for the curious)
```

## ⚙️ Configuration notes

- **Soundbar IP address:** chosen via `--ip`, else the `JBL_IP` environment
  variable, else automatic discovery (mDNS), else the fallback in `jbl_bar.py`.
  Give the soundbar a **fixed IP** (DHCP reservation in your router) so it stays
  reachable.
- **Mode values:** `audmode = 0` → Standard (Smart off), `audmode = 1` → Smart.

## 📜 License

MIT — see [LICENSE](LICENSE).

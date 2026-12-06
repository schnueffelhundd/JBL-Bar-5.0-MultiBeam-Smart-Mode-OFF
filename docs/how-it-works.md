# How it works (technical background)

## The problem
The JBL Bar 5.0 MultiBeam has two sound modes: **Smart** (adaptive — it
automatically switches between a music and a movie EQ) and **Standard** (a fixed,
neutral EQ). Smart is the factory default, and the firmware **deliberately
re‑enables it after every power‑on**. The firmware image even says so literally:

```
power off done, restore smart mode and restore Virtualize Atmos state
```

There is **no** setting (not on the remote, not in the JBL app, not on the
internal bus) that permanently stores "Standard at startup". All `userSetup`
commands are read‑only (`defaultEqModeGet`), there is no setter, and the mode is
not persisted to `/data`. This is intentional on the manufacturer's side — which
is why an external helper (Home Assistant) is needed to send the command after
each power‑on.

## The platform
- SoC: **MediaTek MT8518** (internal codename "Linkbar"), Linux 4.9, systemd, UBIFS.
- Chromecast built‑in; visible on the LAN via mDNS as `_googlecast._tcp`.
- Firmware this documentation is based on: **23.29.21.70**.

## The control bus (WAMP)
Internally, all modules communicate over **WAMP** (Web Application Messaging
Protocol) on **TCP port 9999**:
- Transport: **rawsocket** (not WebSocket), serialization **msgpack**.
- Realm: **`default`**.
- The port is **open on the LAN**, so we can talk to it from another device.

Relevant topics / procedures:
| URI | Meaning |
| --- | --- |
| `com.harman.mcu-cli.inputEvent` | Button events from the MCU / remote (we can publish these!) |
| `com.harman.audio.audmodeChanged` | Event: the current audio mode changed |
| `com.harman.dsp.setWorkMode` | Set a DSP preset (but `audio-ui` overrides it again) |

## The trick
The Smart ⇄ Standard switch is the button event **`effectiveMode`**. The remote
gesture (hold Mute + press "+") produces exactly this event internally. We simply
**publish it ourselves** on `com.harman.mcu-cli.inputEvent`:

```
PUBLISH  com.harman.mcu-cli.inputEvent  ["effectiveMode", "0"]
```

`audio-ui` handles this like a real button press (including the correct Smart
logic — unlike a direct `dsp.setWorkMode`, which gets overridden immediately).

## Reading the state
After switching, `com.harman.audio.audmodeChanged` fires:
- **`audmode = 1` → Smart (on)**
- **`audmode = 0` → Standard (Smart off)**

`effectiveMode` is a two‑state toggle, so the approach is **idempotent**: "press,
read `audmode`, repeat until it is 0". No matter which state the soundbar was in,
it ends up on Standard. Because it deterministically powers on in Smart (1), a
single press is effectively enough.

## Why an external trigger (Home Assistant)?
Because the firmware has no persistent "boot in Standard", the nudge has to come
from outside — **after** the soundbar is awake (otherwise it overrides it again).
`jbl_standard.py` does exactly that, and Home Assistant calls it the moment your
source (e.g. an Apple TV) turns on. See
[home-assistant-setup.md](home-assistant-setup.md).

> The only way to do it "entirely without an external helper" would be to modify
> the firmware (a root hook inside the soundbar). That is technically possible
> (the USB update only checks an MD5, and the root filesystem is unsigned), but
> it is invasive and carries a bricking risk — intentionally **not** chosen here.

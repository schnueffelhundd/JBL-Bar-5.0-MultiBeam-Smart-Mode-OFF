# Firmware notes (reverse-engineering background)

Informational notes from analyzing the **publicly downloadable** JBL Bar 5.0
MultiBeam firmware (version **23.29.21.70**) on my own device. Nothing here is
required to use this project — it just explains what the soundbar looks like
under the hood and why the chosen approach (a network command via Home Assistant)
makes sense.

> This is research on freely available firmware for understanding and
> interoperability. It is not a jailbreak guide. Use responsibly.

## Platform
- SoC: **MediaTek MT8518** (internal codename "Linkbar"), ARM Cortex-A53/A7.
- OS: **Linux 4.9**, **systemd**, root filesystem on **UBIFS**.
- Chromecast built-in; discoverable on the LAN via mDNS (`_googlecast._tcp`).
- A separate **MCU** handles the buttons, IR remote, LED and front display.

## Firmware package
The USB update is a ZIP containing `update.zip` + `checksum.txt`. `update.zip`
holds the partition images:

| File | What it is |
| --- | --- |
| `tee.img` | TrustZone/TEE — U-Boot FIT image (`d00d feed`) |
| `boot.img` | kernel + ramdisk — U-Boot FIT image |
| `system.ubi` | root filesystem (UBIFS, LZO-compressed) |
| `recovery.ubi` | recovery system (ships mtd-utils) |
| `chrome.ubi` | Chromecast component |

## Update mechanism & integrity
- Manual USB update is entered with a **button combo on the soundbar**
  (power + volume-down held ~10 s → display shows "UPDATING").
- The USB updater verifies **only an MD5** (`md5sum -c` against `checksum.txt`);
  there is **no cryptographic signature** on the USB update path.
- The **network OTA** path is different: it is **signed** (OpenSSL `RSA_verify` /
  `X509_verify`, `otacerts.zip`).

## Verified boot
- `boot.img` and `tee.img` are U-Boot **FIT images with signature nodes**
  (`sha256,rsa2048`, key "dev").
- The **root filesystem is unsigned** (no dm-verity found in `/etc`).
- Whether the bootloader actually **enforces** the FIT signature at boot is
  **unverified** (the bootloader itself is not in the update package).

## Control bus (WAMP)
All userspace modules talk over **WAMP** on **TCP 9999** (rawsocket transport,
msgpack serialization, realm `default`). The port is reachable on the LAN.

| URI | Role |
| --- | --- |
| `com.harman.mcu-cli.inputEvent` | MCU/remote button events (publishable) |
| `com.harman.audio.audmodeChanged` | audio mode changed (event) |
| `com.harman.dsp.setWorkMode` | set DSP preset (re-asserted by `audio-ui`) |
| `com.harman.userSetup.defaultEqModeGet` | read factory default EQ mode (no setter) |

## How the sound mode works
- Smart vs Standard is **Linux/DSP logic**, not the MCU. `dsp-client` applies DSP
  presets from `libharman_dsp.so` (`ap_params_standard` / `music` / `movie`).
- **Smart** = adaptive auto-switch between the music and movie presets.
  **Standard** = the fixed `standard` preset.
- The remote's mode button maps to the MCU event **`effectiveMode`**; `audio-ui`
  toggles Smart on/off from it. State is reported as `audmode` (0 = Standard,
  1 = Smart). See [how-it-works.md](how-it-works.md) for how this project uses it.
- The firmware **re-enables Smart on every power-on by design**
  (`power off done, restore smart mode`), and there is **no persistent setter**
  to change that — hence the external nudge after boot.

## Debug surfaces (observed in the image)
- **ADB** daemon service enabled (USB gadget `rndis_adb`); network-ADB is gated by
  a `/data/network_adb` flag.
- **Serial console**: `serial-getty@ttyS0` at **921600 baud**; `root` present in
  `/etc/shadow` (hash not cracked / password unknown).

## Why not modify the firmware?
Because the USB update only checks an MD5 and the root filesystem is unsigned, an
on-device auto-standard hook is *technically* feasible. But it means repacking and
flashing a system image — invasive, with a real bricking risk, and overkill for
simply turning off a sound mode. This project therefore stays fully external:
it only sends the same button event the remote sends, over the network. No files
on the soundbar are modified.

## Tools used
Firmware unpacking: `binwalk` / `unblob` / `ubi_reader` (UBIFS + LZO).
Binary/string analysis: `strings`, `grep`, and Ghidra for the native binaries.

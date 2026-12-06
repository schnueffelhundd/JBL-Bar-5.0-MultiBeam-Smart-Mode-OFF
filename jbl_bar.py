#!/usr/bin/env python3
"""
jbl_bar.py — control the JBL Bar 5.0 MultiBeam via its internal WAMP bus.

The soundbar always powers on in "Smart Mode" by firmware design. This module
talks to the soundbar's WAMP rawsocket bus (TCP 9999, realm 'default', msgpack)
and injects the 'effectiveMode' button event — exactly as if you pressed the
sound-mode button on the remote — until the state reaches
audmode = 0 (Standard, i.e. Smart off).

No external Python dependencies (bundled mini msgpack).

CLI:
  python3 jbl_bar.py standard           # force Standard / Smart off (idempotent)
  python3 jbl_bar.py toggle             # flip the mode once
  python3 jbl_bar.py listen [seconds]   # capture WAMP events (diagnostics)
  python3 jbl_bar.py discover           # find the soundbar on the network

  --ip 192.168.1.50   set a fixed IP (otherwise: $JBL_IP, then mDNS, then fallback)
"""
import argparse, os, socket, struct, subprocess, sys, time

PORT = 9999
REALM = "default"
TOPIC_IN = "com.harman.mcu-cli.inputEvent"
T_AUD = "com.harman.audio.audmodeChanged"
FALLBACK_IP = "192.168.1.50"
MDNS_CAST = "_googlecast._tcp"

# WAMP-Nachrichtentypen
HELLO, WELCOME, ABORT = 1, 2, 3
SUBSCRIBE, SUBSCRIBED, EVENT = 32, 33, 36
PUBLISH, PUBLISHED, ERROR = 16, 17, 8

# ------------------------------------------------------------------ msgpack
def mp_pack(o):
    if o is None: return b"\xc0"
    if o is True: return b"\xc3"
    if o is False: return b"\xc2"
    if isinstance(o, int):
        if 0 <= o < 128: return bytes([o])
        if -32 <= o < 0: return bytes([0xe0 | (o + 32)])
        if 0 <= o <= 0xff: return b"\xcc" + bytes([o])
        if 0 <= o <= 0xffff: return b"\xcd" + struct.pack(">H", o)
        if 0 <= o <= 0xffffffff: return b"\xce" + struct.pack(">I", o)
        if 0 <= o <= 0xffffffffffffffff: return b"\xcf" + struct.pack(">Q", o)
        return b"\xd3" + struct.pack(">q", o)
    if isinstance(o, str):
        b = o.encode("utf-8"); n = len(b)
        if n < 32: return bytes([0xa0 | n]) + b
        if n < 256: return b"\xd9" + bytes([n]) + b
        return b"\xda" + struct.pack(">H", n) + b
    if isinstance(o, (list, tuple)):
        n = len(o)
        head = bytes([0x90 | n]) if n < 16 else b"\xdc" + struct.pack(">H", n)
        return head + b"".join(mp_pack(x) for x in o)
    if isinstance(o, dict):
        n = len(o)
        head = bytes([0x80 | n]) if n < 16 else b"\xde" + struct.pack(">H", n)
        return head + b"".join(mp_pack(k) + mp_pack(v) for k, v in o.items())
    raise TypeError(f"mp_pack: {type(o)}")

def mp_unpack(buf, i=0):
    c = buf[i]; i += 1
    if c < 0x80: return c, i
    if c >= 0xe0: return c - 256, i
    if 0x80 <= c <= 0x8f:
        d = {}; n = c & 0x0f
        for _ in range(n):
            k, i = mp_unpack(buf, i); v, i = mp_unpack(buf, i); d[k] = v
        return d, i
    if 0x90 <= c <= 0x9f:
        a = []; n = c & 0x0f
        for _ in range(n):
            v, i = mp_unpack(buf, i); a.append(v)
        return a, i
    if 0xa0 <= c <= 0xbf:
        n = c & 0x1f; return buf[i:i+n].decode("utf-8", "replace"), i + n
    if c == 0xc0: return None, i
    if c == 0xc2: return False, i
    if c == 0xc3: return True, i
    if c == 0xca: return struct.unpack(">f", buf[i:i+4])[0], i + 4
    if c == 0xcb: return struct.unpack(">d", buf[i:i+8])[0], i + 8
    if c == 0xcc: return buf[i], i + 1
    if c == 0xcd: return struct.unpack(">H", buf[i:i+2])[0], i + 2
    if c == 0xce: return struct.unpack(">I", buf[i:i+4])[0], i + 4
    if c == 0xcf: return struct.unpack(">Q", buf[i:i+8])[0], i + 8
    if c == 0xd0: return struct.unpack(">b", buf[i:i+1])[0], i + 1
    if c == 0xd1: return struct.unpack(">h", buf[i:i+2])[0], i + 2
    if c == 0xd2: return struct.unpack(">i", buf[i:i+4])[0], i + 4
    if c == 0xd3: return struct.unpack(">q", buf[i:i+8])[0], i + 8
    if c == 0xd9: n = buf[i]; i += 1; return buf[i:i+n].decode("utf-8", "replace"), i + n
    if c == 0xda: n = struct.unpack(">H", buf[i:i+2])[0]; i += 2; return buf[i:i+n].decode("utf-8", "replace"), i + n
    if c == 0xdb: n = struct.unpack(">I", buf[i:i+4])[0]; i += 4; return buf[i:i+n].decode("utf-8", "replace"), i + n
    if c == 0xdc:
        n = struct.unpack(">H", buf[i:i+2])[0]; i += 2; a = []
        for _ in range(n): v, i = mp_unpack(buf, i); a.append(v)
        return a, i
    if c == 0xdd:
        n = struct.unpack(">I", buf[i:i+4])[0]; i += 4; a = []
        for _ in range(n): v, i = mp_unpack(buf, i); a.append(v)
        return a, i
    if c == 0xde:
        n = struct.unpack(">H", buf[i:i+2])[0]; i += 2; d = {}
        for _ in range(n):
            k, i = mp_unpack(buf, i); v, i = mp_unpack(buf, i); d[k] = v
        return d, i
    raise ValueError(f"mp_unpack: unbekannter code 0x{c:02x} @ {i-1}")

# ------------------------------------------------------------------ discovery
def discover(timeout=6):
    """Return a list of (name, ip) for JBL soundbars found via avahi/mDNS."""
    found = []
    try:
        out = subprocess.run(["avahi-browse", "-rpt", MDNS_CAST],
                             capture_output=True, text=True, timeout=timeout).stdout
        for line in out.splitlines():
            if line.startswith("=") and "JBL" in line:
                p = line.split(";")
                if len(p) > 7 and p[7]:
                    found.append((p[3].replace("\\", ""), p[7]))
    except Exception:
        pass
    return found

def resolve_ip(explicit=None):
    if explicit: return explicit
    if os.environ.get("JBL_IP"): return os.environ["JBL_IP"]
    d = discover()
    if d: return d[0][1]
    return FALLBACK_IP

# ------------------------------------------------------------------ WAMP
class Bar:
    def __init__(self, ip, timeout=6):
        self.ip = ip
        self.s = socket.create_connection((ip, PORT), timeout=timeout)
        self.s.sendall(b"\x7f\xf2\x00\x00")  # rawsocket handshake, msgpack
        r = self._recvn(4)
        if r[0] != 0x7f or (r[1] & 0x0f) != 2:
            raise RuntimeError(f"RawSocket-Handshake fehlgeschlagen: {r.hex()}")
        self._send([HELLO, REALM, {"roles": {"subscriber": {}, "publisher": {}, "caller": {}}}])
        m = self._recv()
        if m[0] != WELCOME:
            raise RuntimeError(f"WAMP-Join auf realm '{REALM}' abgelehnt: {m}")
        self.session = m[1]
        self.rid = 0
        self.submap = {}

    def close(self):
        try: self.s.close()
        except Exception: pass

    def _recvn(self, n):
        b = b""
        while len(b) < n:
            c = self.s.recv(n - len(b))
            if not c: raise ConnectionError("Socket geschlossen")
            b += c
        return b

    def _send(self, msg):
        p = mp_pack(msg)
        self.s.sendall(b"\x00" + len(p).to_bytes(3, "big") + p)

    def _recv(self):
        h = self._recvn(4)
        return mp_unpack(self._recvn(int.from_bytes(h[1:4], "big")))[0]

    def _next(self):
        self.rid += 1
        return self.rid

    def call(self, proc, args=None):
        self._send([CALL, self._next(), {}, proc] + ([list(args)] if args is not None else []))
        m = self._recv()
        if m[0] == RESULT:
            return {"ok": True, "args": m[3] if len(m) > 3 else [], "kw": m[4] if len(m) > 4 else {}}
        return {"ok": False, "error": m}

    def subscribe(self, topic):
        self._send([SUBSCRIBE, self._next(), {}, topic])
        m = self._recv()
        if m[0] == SUBSCRIBED:
            self.submap[m[2]] = topic
        return m

    def publish_key(self, key, value="0"):
        self._send([PUBLISH, self._next(), {"acknowledge": True}, TOPIC_IN, [key, value]])

    def wait_event(self, topic=T_AUD, timeout=3.0):
        self.s.settimeout(timeout); end = time.time() + timeout
        while time.time() < end:
            try: m = self._recv()
            except socket.timeout: return None
            if m[0] == EVENT and self.submap.get(m[1]) == topic:
                return m[4][0] if len(m) > 4 and m[4] else None
        return None

CALL, RESULT = 48, 50

def set_standard(ip=None, tries=4, verbose=True):
    """Inject effectiveMode until audmode == 0 (Standard). Idempotent."""
    ip = resolve_ip(ip)
    bar = Bar(ip); bar.subscribe(T_AUD)
    try:
        for n in range(tries):
            bar.publish_key("effectiveMode", "0")
            aud = bar.wait_event(T_AUD)
            if verbose: print(f"[{ip}] attempt {n+1}: audmode={aud}")
            if aud == 0:
                if verbose: print("OK: Standard active (Smart off).")
                return 0
        print("WARN: could not confirm audmode=0.", file=sys.stderr)
        return 1
    finally:
        bar.close()

def toggle(ip=None):
    ip = resolve_ip(ip)
    bar = Bar(ip); bar.subscribe(T_AUD)
    try:
        bar.publish_key("effectiveMode", "0")
        aud = bar.wait_event(T_AUD)
        print(f"[{ip}] toggled -> audmode={aud} ({'Smart' if aud==1 else 'Standard' if aud==0 else '?'})")
        return 0
    finally:
        bar.close()

def listen(ip=None, seconds=60):
    ip = resolve_ip(ip)
    bar = Bar(ip)
    for pre in ["com.harman", "com", ""]:
        bar._send([SUBSCRIBE, bar._next(), {"match": "prefix"}, pre])
        r = bar._recv()
        if r[0] == SUBSCRIBED: bar.submap[r[2]] = f"PREFIX:{pre or '*'}"
    print(f"[{ip}] listening for {seconds}s …")
    bar.s.settimeout(1.0); end = time.time() + seconds
    try:
        while time.time() < end:
            try: m = bar._recv()
            except socket.timeout: continue
            if m[0] == EVENT:
                t = bar.submap.get(m[1], m[1])
                print(f"[{time.strftime('%H:%M:%S')}] {t} args={m[4] if len(m)>4 else []}", flush=True)
    finally:
        bar.close()
    return 0

# ------------------------------------------------------------------ CLI
def main():
    ap = argparse.ArgumentParser(description="JBL Bar 5.0 MultiBeam – control the sound mode")
    ap.add_argument("cmd", choices=["standard", "toggle", "listen", "discover"])
    ap.add_argument("arg", nargs="?", help="listen: seconds")
    ap.add_argument("--ip", help="fixed IP of the soundbar")
    a = ap.parse_args()
    try:
        if a.cmd == "standard": return set_standard(a.ip)
        if a.cmd == "toggle":   return toggle(a.ip)
        if a.cmd == "listen":   return listen(a.ip, int(a.arg or 60))
        if a.cmd == "discover":
            for name, ip in discover() or []:
                print(f"{ip}\t{name}")
            return 0
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr); return 2

if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""
JBL Bar 5.0 MultiBeam: force Standard mode (turn Smart off). Idempotent.

Standalone script for Home Assistant's /config folder. It talks to the
soundbar's WAMP rawsocket bus (TCP 9999, realm 'default', msgpack) and injects
the 'effectiveMode' button event until the state is audmode=0 (Standard).
No external Python dependencies.

Usage:
  python3 jbl_standard.py                 -> switch to Standard
  JBL_IP=1.2.3.4 python3 jbl_standard.py  -> override the soundbar IP
"""
import socket, struct, sys, os, subprocess, time

PORT = 9999
REALM = "default"
TOPIC_IN = "com.harman.mcu-cli.inputEvent"
T_AUD = "com.harman.audio.audmodeChanged"
HELLO, WELCOME, ABORT, SUBSCRIBE, SUBSCRIBED, PUBLISH, PUBLISHED, EVENT, ERROR = \
    1, 2, 3, 32, 33, 16, 17, 36, 8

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
        n = len(o); head = bytes([0x90 | n]) if n < 16 else b"\xdc" + struct.pack(">H", n)
        return head + b"".join(mp_pack(x) for x in o)
    if isinstance(o, dict):
        n = len(o); head = bytes([0x80 | n]) if n < 16 else b"\xde" + struct.pack(">H", n)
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
    if c == 0xd9: n = buf[i]; i += 1; return buf[i:i+n].decode("utf-8","replace"), i + n
    if c == 0xda: n = struct.unpack(">H", buf[i:i+2])[0]; i += 2; return buf[i:i+n].decode("utf-8","replace"), i + n
    if c == 0xdb: n = struct.unpack(">I", buf[i:i+4])[0]; i += 4; return buf[i:i+n].decode("utf-8","replace"), i + n
    if c == 0xdc:
        n = struct.unpack(">H", buf[i:i+2])[0]; i += 2; a = []
        for _ in range(n): v, i = mp_unpack(buf, i); a.append(v)
        return a, i
    if c == 0xde:
        n = struct.unpack(">H", buf[i:i+2])[0]; i += 2; d = {}
        for _ in range(n):
            k, i = mp_unpack(buf, i); v, i = mp_unpack(buf, i); d[k] = v
        return d, i
    raise ValueError(f"mp_unpack: unknown code 0x{c:02x}")

def find_bar_ip():
    if os.environ.get("JBL_IP"): return os.environ["JBL_IP"]
    # Optional mDNS discovery if avahi is available; otherwise the fallback below.
    try:
        out = subprocess.run(["avahi-browse", "-rpt", "_googlecast._tcp"],
              capture_output=True, text=True, timeout=6).stdout
        for line in out.splitlines():
            if line.startswith("=") and "JBL" in line:
                parts = line.split(";")
                if len(parts) > 7 and parts[7]: return parts[7]
    except Exception:
        pass
    return "192.168.1.50"  # fallback - change to your soundbar's IP

class Bar:
    def __init__(self, ip):
        self.s = socket.create_connection((ip, PORT), timeout=6)
        self.s.sendall(b"\x7f\xf2\x00\x00")
        r = self._recvn(4)
        if r[0] != 0x7f or (r[1] & 0x0f) != 2:
            raise RuntimeError(f"RawSocket handshake failed: {r.hex()}")
        self._send([HELLO, REALM, {"roles": {"subscriber": {}, "publisher": {}}}])
        m = self._recv()
        if m[0] != WELCOME: raise RuntimeError(f"WAMP join rejected: {m}")
        self.rid = 0; self.submap = {}
    def _recvn(self, n):
        b = b""
        while len(b) < n:
            c = self.s.recv(n - len(b))
            if not c: raise ConnectionError("socket closed")
            b += c
        return b
    def _send(self, msg): p = mp_pack(msg); self.s.sendall(b"\x00" + len(p).to_bytes(3, "big") + p)
    def _recv(self):
        h = self._recvn(4); return mp_unpack(self._recvn(int.from_bytes(h[1:4], "big")))[0]
    def _next(self): self.rid += 1; return self.rid
    def subscribe(self, topic):
        self._send([SUBSCRIBE, self._next(), {}, topic]); m = self._recv()
        if m[0] == SUBSCRIBED: self.submap[m[2]] = topic
        return m
    def publish_key(self, key, value="0"):
        self._send([PUBLISH, self._next(), {"acknowledge": True}, TOPIC_IN, [key, value]])
    def wait_aud(self, timeout=3.0):
        self.s.settimeout(timeout); end = time.time() + timeout
        while time.time() < end:
            try: m = self._recv()
            except socket.timeout: return None
            if m[0] == EVENT and self.submap.get(m[1]) == T_AUD:
                return m[4][0] if len(m) > 4 and m[4] else None
        return None

def ensure_standard():
    ip = find_bar_ip()
    bar = Bar(ip); bar.subscribe(T_AUD)
    # effectiveMode toggles Smart<->Standard. Boot state = Smart (1).
    # Press, read the resulting audmode, repeat until 0 (Standard).
    for attempt in range(4):
        bar.publish_key("effectiveMode", "0")
        aud = bar.wait_aud()
        print(f"[{ip}] attempt {attempt+1}: audmode={aud}")
        if aud == 0:
            print("OK: Standard active (Smart off).")
            return 0
    print("WARN: could not confirm audmode=0.")
    return 1

if __name__ == "__main__":
    try:
        sys.exit(ensure_standard())
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr); sys.exit(2)

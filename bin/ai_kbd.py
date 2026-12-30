#!/usr/bin/env python3
"""ai-kbd: brick-proof probe for Redragon Dharma 98 (K740BG-RGB, 258a:010c).

BRICK-PROOF BY CONSTRUCTION:
- Feature reports this tool can send, exhaustively:
  * documented READ requests cmd 0x84 / 0x8a (send_feature allowlist)
  * volatile direct-mode stream cmd 0x08 with exact documented header
    (send_direct_frame validates every header byte)
  * the three documented direct-mode enable reports and one disable
    report, byte-exact (send_mode_report allowlist)
  There is no code path that can emit a config/color-table write, reset,
  keybind, macro, or ISP command. Direct mode is volatile: firmware
  reverts ~1s after frames stop; nothing is written to flash.
- Reads use the documented SET-then-GET pattern: SET_FEATURE carries the
  read-request frame, GET_FEATURE returns the data. Nothing is written
  to the keyboard's flash.
- Device identity is verified from sysfs (VID:PID 258a:010c) and the HID
  report descriptor (feature report 0x06, 519-byte payload) before any
  report is sent. If either check fails, the tool refuses to talk.
"""
import argparse
import array
import fcntl
import glob
import os
import sys
import time

VID, PID = "258A", "010C"
REPORT_ID = 0x06
REPORT_LEN = 520          # 1 report-id byte + 519 payload
ALLOWED_CMDS = {0x84, 0x8A}   # read config, read color table. NOTHING else.

# HIDIOCSFEATURE / HIDIOCGFEATURE ioctl numbers, computed not hardcoded:
# _IOC(dir, 'H', nr, size); SET = _IOC(_IOC_WRITE|_IOC_READ, 'H', 0x06, len)
def _ioc(direction, nr, size):
    return (direction << 30) | (size << 16) | (ord('H') << 8) | nr

def hidiocsfeature(length):
    return _ioc(0b11, 0x06, length)

def hidiocgfeature(length):
    return _ioc(0b11, 0x07, length)


class Refuse(Exception):
    pass


def find_nodes(sysfs="/sys/class/hidraw"):
    """Return hidraw nodes belonging to 258a:010c, from sysfs uevent files."""
    nodes = []
    for path in sorted(glob.glob(os.path.join(sysfs, "hidraw*"))):
        uevent = os.path.join(path, "device", "uevent")
        try:
            text = open(uevent).read().upper()
        except OSError:
            continue
        if f"HID_ID=0003:0000{VID}:0000{PID}" in text or \
           (VID in text and PID in text and "HID_ID" in text):
            nodes.append({
                "name": os.path.basename(path),
                "dev": "/dev/" + os.path.basename(path),
                "descriptor": os.path.join(path, "device", "report_descriptor"),
            })
    return nodes


def descriptor_has_feature_06(desc_bytes):
    """Walk HID report descriptor items; True if a Feature item exists
    under report ID 0x06 with report size 8 and count 519."""
    i, report_id, size, count = 0, None, None, None
    while i < len(desc_bytes):
        b = desc_bytes[i]
        if b == 0xFE:  # long item
            if i + 2 >= len(desc_bytes):
                break
            i += 3 + desc_bytes[i + 1]
            continue
        item_size = b & 0x03
        if item_size == 3:
            item_size = 4
        data = desc_bytes[i + 1:i + 1 + item_size]
        val = int.from_bytes(data, "little") if data else 0
        tag, typ = b & 0xFC, b & 0x0C
        if tag == 0x84:      # Report ID (global)
            report_id = val
        elif tag == 0x74:    # Report Size (global)
            size = val
        elif tag == 0x94:    # Report Count (global)
            count = val
        elif tag == 0xB0 and typ == 0x00:  # Feature (main)
            if report_id == REPORT_ID and size == 8 and count == 519:
                return True
        i += 1 + item_size
    return False


def pick_node(nodes):
    """The config channel is the node whose descriptor has feature 0x06."""
    for node in nodes:
        try:
            desc = open(node["descriptor"], "rb").read()
        except OSError:
            continue
        node["descriptor_len"] = len(desc)
        node["has_feature_06"] = descriptor_has_feature_06(desc)
    good = [n for n in nodes if n.get("has_feature_06")]
    if not good:
        raise Refuse("no hidraw node exposes feature report 0x06/519B - "
                     "protocol differs from F75 docs, stopping (no reports sent)")
    if len(good) > 1:
        raise Refuse(f"{len(good)} nodes claim feature 0x06 - ambiguous, stopping")
    return good[0]


def send_feature(fd, frame, ioctl_fn=fcntl.ioctl):
    """Send one feature report. Hard allowlist: read commands only."""
    if len(frame) != REPORT_LEN:
        raise Refuse(f"frame length {len(frame)} != {REPORT_LEN}")
    if frame[0] != REPORT_ID:
        raise Refuse(f"report id {frame[0]:#x} != 0x06")
    if frame[1] not in ALLOWED_CMDS:
        raise Refuse(f"cmd {frame[1]:#x} not in read-only allowlist "
                     f"{sorted(hex(c) for c in ALLOWED_CMDS)} - refused")
    buf = array.array('B', frame)
    ioctl_fn(fd, hidiocsfeature(REPORT_LEN), buf, True)


def get_feature(fd, ioctl_fn=fcntl.ioctl):
    buf = array.array('B', bytes(REPORT_LEN))
    buf[0] = REPORT_ID
    ioctl_fn(fd, hidiocgfeature(REPORT_LEN), buf, True)
    return bytes(buf)


def read_region(fd, cmd, length, ioctl_fn=fcntl.ioctl):
    """Documented SET-then-GET read. Header: 06 CMD 00 00 01 00 L0 L1."""
    frame = bytearray(REPORT_LEN)
    frame[0] = REPORT_ID
    frame[1] = cmd
    frame[4] = 0x01                      # addr 00 00 01 00
    frame[6] = length & 0xFF             # little-endian length
    frame[7] = (length >> 8) & 0xFF
    send_feature(fd, bytes(frame), ioctl_fn)
    time.sleep(0.05)
    return get_feature(fd, ioctl_fn)


def snapshot_dir():
    d = os.path.expanduser("~/.local/share/ai-kbd/snapshots")
    os.makedirs(d, exist_ok=True)
    return d


def cmd_probe(args):
    nodes = find_nodes()
    if not nodes:
        print("No 258a:010c hidraw nodes found. Keyboard plugged in?")
        return 1
    for n in nodes:
        print(f"found {n['dev']}")
    node = pick_node(nodes)
    print(f"config channel: {node['dev']} "
          f"(descriptor {node['descriptor_len']}B, feature 0x06/519B present)")
    try:
        fd = os.open(node["dev"], os.O_RDWR)
    except PermissionError:
        print(f"Permission denied on {node['dev']} - install the udev rule "
              f"(see README), replug keyboard, retry.")
        return 1
    try:
        raw = read_region(fd, 0x84, 0x0080)
    finally:
        os.close(fd)
    # Response layout: report id + 128-byte config (offset per F75 docs;
    # print generously so we can see the real layout either way)
    print(f"config read returned {len(raw)} bytes")
    print("first 24:", raw[:24].hex(' '))
    for off in (0, 1, 8):
        chunk = raw[off:off + 128]
        if len(chunk) == 128 and chunk[126:128] == b'\x5a\xa5':
            print(f"trailer 5A A5 found at config offset {off}+126 - "
                  f"protocol match CONFIRMED")
            print(f"effect byte (offset 10): {chunk[10]}")
            break
    else:
        print("no 5A A5 trailer at expected offsets - protocol may differ; "
              "raw dump saved, nothing written")
        print("bytes 120-140:", raw[120:140].hex(' '))
    path = os.path.join(snapshot_dir(),
                        time.strftime("config-%Y%m%d-%H%M%S.bin"))
    open(path, "wb").write(raw)
    print(f"snapshot saved: {path}")
    return 0


def cmd_snapshot(args):
    nodes = find_nodes()
    node = pick_node(nodes)
    fd = os.open(node["dev"], os.O_RDWR)
    try:
        cfg = read_region(fd, 0x84, 0x0080)
        tbl = read_region(fd, 0x8A, 0x0200)
    finally:
        os.close(fd)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    for name, data in (("config", cfg), ("colortable", tbl)):
        path = os.path.join(snapshot_dir(), f"{name}-{stamp}.bin")
        open(path, "wb").write(data)
        print(f"{name}: {len(data)}B -> {path}")
    return 0



# --- Stage 2: volatile direct-mode stream (documented, F75-verified) ---
# Frame: 06 08 00 00 01 00 7A 01 + 122 x RGB. Enable/disable are the
# exact small feature reports from cloudglides/aula-f75-linux direct-mode.ts.
DIRECT_HEADER = bytes([0x06, 0x08, 0x00, 0x00, 0x01, 0x00, 0x7A, 0x01])
NUM_LEDS = 122
ENABLE_REPORTS = [
    (0x39, bytes([0x20, 0x06, 0x00, 0x01, 0x00])),
    (0x3C, bytes([0x20, 0x01, 0x00])),
    (0x39, bytes([0x20, 0x06, 0x01, 0x01, 0x00])),
]
DISABLE_REPORT = (0x3C, bytes([0x20, 0x00, 0x00]))
MODE_REPORTS = ENABLE_REPORTS + [DISABLE_REPORT]


def build_direct_frame(colors):
    """colors: dict slot->(r,g,b) or list of 122 tuples."""
    frame = bytearray(REPORT_LEN)
    frame[:8] = DIRECT_HEADER
    items = colors.items() if isinstance(colors, dict) else enumerate(colors)
    for idx, (r, g, b) in items:
        if not (0 <= idx < NUM_LEDS):
            raise Refuse(f"slot {idx} outside 0..{NUM_LEDS - 1}")
        off = 8 + idx * 3
        frame[off:off + 3] = bytes([r & 0xFF, g & 0xFF, b & 0xFF])
    return bytes(frame)


def send_direct_frame(fd, frame, ioctl_fn=fcntl.ioctl):
    if len(frame) != REPORT_LEN or frame[:8] != DIRECT_HEADER:
        raise Refuse("direct frame header mismatch - refused")
    buf = array.array('B', frame)
    ioctl_fn(fd, hidiocsfeature(REPORT_LEN), buf, True)


def send_mode_report(fd, report_id, body, ioctl_fn=fcntl.ioctl):
    if (report_id, bytes(body)) not in MODE_REPORTS:
        raise Refuse(f"mode report {report_id:#x}/{bytes(body).hex()} "
                     f"not in documented enable/disable allowlist - refused")
    frame = bytearray(REPORT_LEN)
    frame[0] = report_id
    frame[1:1 + len(body)] = body
    buf = array.array('B', frame)
    ioctl_fn(fd, hidiocsfeature(REPORT_LEN), buf, True)


def open_config_channel():
    nodes = find_nodes()
    if not nodes:
        raise Refuse("no 258a:010c hidraw nodes found")
    node = pick_node(nodes)
    try:
        return os.open(node["dev"], os.O_RDWR), node
    except PermissionError:
        raise Refuse(f"permission denied on {node['dev']} - udev rule + replug")


def stream(fd, frame_fn, seconds, fps=20):
    """Send frames at fps for `seconds`; frame_fn(t)->frame bytes.
    Always sends disable on exit. Volatile: revert ~1s after stop."""
    for report_id, body in ENABLE_REPORTS:
        try:
            send_mode_report(fd, report_id, body)
        except OSError:
            pass  # some firmware does not need enable reports
        time.sleep(0.005)
    start = time.monotonic()
    try:
        while time.monotonic() - start < seconds:
            send_direct_frame(fd, frame_fn(time.monotonic() - start))
            time.sleep(1.0 / fps)
    finally:
        try:
            send_mode_report(fd, *DISABLE_REPORT)
        except OSError:
            pass


def cmd_stream(args):
    fd, node = open_config_channel()
    print(f"streaming solid {args.color} to {node['dev']} for {args.seconds}s "
          f"(volatile, reverts after stop)")
    rgb = tuple(int(args.color[i:i + 2], 16) for i in (0, 2, 4))
    frame = build_direct_frame([rgb] * NUM_LEDS)
    try:
        stream(fd, lambda t: frame, args.seconds)
    finally:
        os.close(fd)
    print("done - keyboard should revert to its onboard effect within ~1s")
    return 0


def cmd_slot(args):
    fd, node = open_config_channel()
    print(f"lighting slot {args.slot} white on {node['dev']} for {args.seconds}s")
    frame = build_direct_frame({args.slot: (255, 255, 255)})
    try:
        stream(fd, lambda t: frame, args.seconds)
    finally:
        os.close(fd)
    return 0

# --- Whole-board effects: color(t) -> (r,g,b), rendered at 20fps ---
import colorsys
import math
import random as _random

def _hsv(h, s, v):
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, s, v)
    return (round(r * 255), round(g * 255), round(b * 255))

def _lerp_rgb(a, b, f):
    return tuple(round(a[i] + (b[i] - a[i]) * f) for i in range(3))

def _smooth(f):
    return f * f * (3 - 2 * f)

def effect_color(name, t, state):
    """Pure-ish color function; state dict carries storm/candle randomness."""
    if name == "aurora":
        # slow hue drift green->teal->blue->purple->pink, breathing value
        h = 0.36 + 0.30 * (0.5 + 0.5 * math.sin(t * 0.11))
        v = 0.45 + 0.30 * (0.5 + 0.5 * math.sin(t * 0.23 + 1.0))
        return _hsv(h, 0.85, v)
    if name == "ocean":
        swell = 0.5 + 0.5 * math.sin(t * 0.35)
        base = _lerp_rgb((0, 18, 70), (0, 90, 160), _smooth(swell))
        if state.get("bio_until", 0) < t and _random.random() < 0.004:
            state["bio_until"] = t + 1.2
        if t < state.get("bio_until", 0):
            f = math.sin((state["bio_until"] - t) / 1.2 * math.pi)
            base = _lerp_rgb(base, (0, 255, 220), f * 0.8)
        return base
    if name == "breathe":
        phase = (t % 7.0) / 7.0
        f = _smooth(math.sin(phase * math.pi))
        return _lerp_rgb((10, 4, 30), (90, 40, 200), f)
    if name == "party":
        return _hsv(t * 0.045, 0.9, 0.85)
    if name == "candle":
        if t >= state.get("next", 0):
            state["from"] = state.get("to", (255, 140, 40))
            state["to"] = (_random.randint(220, 255),
                           _random.randint(95, 160),
                           _random.randint(15, 55))
            state["start"], state["next"] = t, t + _random.uniform(0.25, 0.7)
        f = _smooth(min(1.0, (t - state["start"]) /
                        max(0.01, state["next"] - state["start"])))
        return _lerp_rgb(state["from"], state["to"], f)
    if name == "storm":
        # near-black calm, rare double-flash strike, rumble flicker
        if t >= state.get("next_strike", 3.0):
            state["strike_t"] = t
            state["next_strike"] = t + _random.uniform(4.0, 11.0)
            state["double"] = _random.random() < 0.6
        st = t - state.get("strike_t", -99)
        if st < 0.07:
            return (120, 135, 200)          # pre-flicker
        if st < 0.14:
            return (8, 10, 26)
        if st < 0.30:
            return (245, 248, 255)          # main flash
        if state.get("double") and 0.37 < st < 0.50:
            return (200, 215, 255)          # second flash
        if st < 2.2:                        # decay + rumble
            f = max(0.0, 1.0 - st / 2.2)
            base = _lerp_rgb((7, 10, 24), (90, 105, 160), f * f)
            if _random.random() < 0.3:
                base = _lerp_rgb(base, (60, 75, 130), 0.5)
            return base
        drift = 0.5 + 0.5 * math.sin(t * 0.4)
        return _lerp_rgb((4, 6, 16), (10, 14, 34), drift)
    if name == "amen":
        # 174 BPM, 16 steps/bar; hits on a classic amen-ish pattern,
        # each hit flashes then decays smoothly. Colors cycle per bar.
        step_dur = 60.0 / 174.0 / 4.0
        step = int(t / step_dur)
        frac = (t - step * step_dur) / step_dur
        hits = {0: 1.0, 3: 0.55, 6: 0.8, 7: 0.45, 10: 0.9, 12: 0.6, 14: 0.75}
        amp = hits.get(step % 16, 0.0)
        bar = step // 16
        hue = (bar * 0.13) % 1.0
        v = 0.06 + amp * math.exp(-frac * 3.5)
        return _hsv(hue, 0.75, min(1.0, v))
    raise Refuse(f"unknown effect {name}")

EFFECTS = ["storm", "aurora", "ocean", "breathe", "party", "candle", "amen"]

def cmd_effect(args):
    fd, node = open_config_channel()
    state = {}
    print(f"{args.name} on {node['dev']} - Ctrl-C to stop "
          f"(volatile, reverts ~1s after)")
    try:
        def frame_fn(t):
            cells = (hacker_frame(args.name, t, state, args.text)
                     if args.name in HACKER_EFFECTS else
                     spatial_frame(args.name, t, state, args.text)
                     if args.name in SPATIAL_EFFECTS
                     else effect_frame(args.name, t, state))
            if cells is None:
                cells = [effect_color(args.name, t, state)] * NUM_LEDS
            return build_direct_frame(cells)
        stream(fd, frame_fn,
            args.seconds if args.seconds > 0 else 10 ** 9)
    except KeyboardInterrupt:
        print("\nstopped")
    finally:
        os.close(fd)
    return 0

# --- Per-slot effects (work without layout map: randomness/texture) ---
def effect_frame(name, t, state):
    """Return list of 122 RGB tuples for per-slot effects, else None."""
    rnd = _random
    if name == "sparkle":
        if "lvl" not in state:
            state["lvl"] = [0.0] * NUM_LEDS
        out = []
        for i in range(NUM_LEDS):
            state["lvl"][i] *= 0.82
            if rnd.random() < 0.012:
                state["lvl"][i] = 1.0
            v = state["lvl"][i]
            out.append(_lerp_rgb((6, 4, 18), (255, 240, 200), v))
        return out
    if name == "starfield":
        if "stars" not in state:
            state["stars"] = [(rnd.random(), rnd.uniform(0.5, 2.5))
                              for _ in range(NUM_LEDS)]
        out = []
        for phase, speed in state["stars"]:
            v = max(0.0, math.sin(t * speed + phase * 6.28)) ** 3
            out.append(_lerp_rgb((2, 2, 10), (200, 220, 255), v))
        return out
    if name == "rain":
        if "drops" not in state:
            state["drops"] = [0.0] * NUM_LEDS
        out = []
        for i in range(NUM_LEDS):
            state["drops"][i] *= 0.88
            if rnd.random() < 0.008:
                state["drops"][i] = 1.0
            out.append(_lerp_rgb((4, 8, 22), (90, 160, 255),
                                 state["drops"][i]))
        return out
    if name == "fire":
        out = []
        for i in range(NUM_LEDS):
            n = (math.sin(t * 7 + i * 1.7) + math.sin(t * 11 + i * 0.6)
                 + rnd.uniform(-0.6, 0.6)) / 2.6
            f = max(0.0, min(1.0, 0.55 + n * 0.55))
            out.append(_lerp_rgb((60, 4, 0), (255, 170, 30), f * f))
        return out
    if name == "lava":
        out = []
        for i in range(NUM_LEDS):
            n = 0.5 + 0.5 * math.sin(t * 0.5 + i * 0.35) * math.sin(t * 0.23 + i)
            out.append(_lerp_rgb((40, 0, 8), (255, 70, 10), _smooth(n)))
        return out
    if name == "confetti":
        if "cells" not in state:
            state["cells"] = [(0, 0, 0)] * NUM_LEDS
            state["lvl"] = [0.0] * NUM_LEDS
        out = []
        for i in range(NUM_LEDS):
            state["lvl"][i] *= 0.90
            if rnd.random() < 0.02:
                state["cells"][i] = _hsv(rnd.random(), 0.9, 1.0)
                state["lvl"][i] = 1.0
            c = state["cells"][i]
            out.append(tuple(round(x * state["lvl"][i]) for x in c))
        return out
    if name == "matrix":
        if "cols" not in state:
            state["lvl"] = [0.0] * NUM_LEDS
        out = []
        for i in range(NUM_LEDS):
            state["lvl"][i] *= 0.86
            if rnd.random() < 0.01:
                state["lvl"][i] = 1.0
            v = state["lvl"][i]
            out.append((round(30 * v), round(255 * v), round(70 * v)))
        return out
    if name == "fireflies":
        if "flies" not in state:
            state["flies"] = [(rnd.uniform(0, 6.28), rnd.uniform(0.2, 0.7))
                              for _ in range(NUM_LEDS)]
        out = []
        for phase, speed in state["flies"]:
            v = max(0.0, math.sin(t * speed + phase)) ** 8
            out.append(_lerp_rgb((3, 6, 3), (190, 255, 90), v))
        return out
    return None

PER_SLOT_EFFECTS = ["sparkle", "starfield", "rain", "fire", "lava",
                    "confetti", "matrix", "fireflies"]

# More whole-board color effects via effect_color extension
_extra_color = effect_color
def effect_color(name, t, state):  # noqa: F811 - wraps original
    if name == "sunset":
        f = 0.5 + 0.5 * math.sin(t * 0.07)
        return _lerp_rgb((255, 90, 40), (70, 20, 110), _smooth(f))
    if name == "neon":
        palette = [(255, 0, 170), (0, 240, 255), (170, 0, 255), (0, 255, 150)]
        seg = (t / 2.4) % len(palette)
        i, f = int(seg), _smooth(seg - int(seg))
        return _lerp_rgb(palette[i], palette[(i + 1) % len(palette)], f)
    if name == "vaporwave":
        f = 0.5 + 0.5 * math.sin(t * 0.15)
        return _lerp_rgb((255, 110, 199), (90, 200, 255), _smooth(f))
    if name == "police":
        phase = t % 1.2
        if phase < 0.12 or 0.24 < phase < 0.36:
            return (255, 20, 20)
        if 0.6 < phase < 0.72 or 0.84 < phase < 0.96:
            return (30, 60, 255)
        return (5, 5, 12)
    if name == "heartbeat":
        phase = t % 1.1
        v = math.exp(-((phase - 0.12) ** 2) / 0.004) + \
            0.6 * math.exp(-((phase - 0.34) ** 2) / 0.004)
        return _lerp_rgb((16, 2, 6), (255, 30, 60), min(1.0, v))
    if name == "christmas":
        f = 0.5 + 0.5 * math.sin(t * 0.8)
        return _lerp_rgb((200, 20, 30), (20, 190, 70), _smooth(f))
    if name == "halloween":
        f = 0.5 + 0.5 * math.sin(t * 0.5)
        return _lerp_rgb((255, 110, 0), (110, 30, 190), _smooth(f))
    if name == "rainbow":
        return _hsv(t * 0.08, 0.95, 0.9)
    if name == "blackout":
        return (0, 0, 0)
    return _extra_color(name, t, state)

EFFECTS = EFFECTS + PER_SLOT_EFFECTS + [
    "sunset", "neon", "vaporwave", "police", "heartbeat",
    "christmas", "halloween", "rainbow", "blackout"]

def cmd_mapframe(args):
    """Binary layout mapping: light slots where bit N of slot index is set.
    7 photos (bits 0-6) identify every slot's physical key."""
    fd, node = open_config_channel()
    frame = build_direct_frame(
        {i: (255, 255, 255) for i in range(NUM_LEDS) if i & (1 << args.bit)})
    print(f"mapframe bit {args.bit}: slots with bit {args.bit} lit white, "
          f"{args.seconds}s - photograph the keyboard")
    try:
        stream(fd, lambda t: frame, args.seconds)
    finally:
        os.close(fd)
    return 0

# --- Spatial effects on decoded grid ---
# Decoded live via quadrant test Dec 20: slot = col*6 + row, col 0..19
# left->right, row 0..5 top(F-row)->bottom.
GRID_COLS, GRID_ROWS = 20, 6
def slot_at(col, row):
    return col * 6 + row

FONT = {  # 3x5
 'L':["100","100","100","100","111"],'O':["111","101","101","101","111"],
 'C':["111","100","100","100","111"],'K':["101","110","100","110","101"],
 'E':["111","100","110","100","111"],'D':["110","101","101","101","110"],
 ' ':["000","000","000","000","000"],'!':["010","010","010","000","010"],
 'A':["111","101","111","101","101"],'B':["110","101","110","101","110"],
 'F':["111","100","110","100","100"],'G':["111","100","101","101","111"],
 'H':["101","101","111","101","101"],'I':["111","010","010","010","111"],
 'J':["111","001","001","101","111"],'M':["101","111","111","101","101"],
 'N':["101","111","111","111","101"],'P':["111","101","111","100","100"],
 'R':["111","101","110","101","101"],'S':["111","100","111","001","111"],
 'T':["111","010","010","010","010"],'U':["101","101","101","101","111"],
 'V':["101","101","101","101","010"],'W':["101","101","111","111","101"],
 'X':["101","101","010","101","101"],'Y':["101","101","010","010","010"],
 'Z':["111","001","010","100","111"],
}
def text_pixels(text):
    cols=[]
    for ch in text.upper():
        glyph=FONT.get(ch,FONT[' '])
        for x in range(3):
            cols.append([glyph[y][x]=='1' for y in range(5)])
        cols.append([False]*5)
    return cols

DICK = [  # simplified, flying right: shaft + head + balls, 8x5
 "00000011",
 "11111111",
 "11111111",
 "11000011",
 "11000000",
]

def spatial_frame(name, t, state, text="LOCKED"):
    cells=[(0,0,0)]*NUM_LEDS
    def put(col,row,rgb):
        if 0<=col<GRID_COLS and 0<=row<GRID_ROWS:
            cells[slot_at(col,row)]=rgb
    if name=="wave":
        for col in range(GRID_COLS):
            for row in range(GRID_ROWS):
                put(col,row,_hsv(col/GRID_COLS - t*0.15 + row*0.03,0.9,0.85))
    elif name=="ripple":
        cx,cy=GRID_COLS/2,GRID_ROWS/2
        for col in range(GRID_COLS):
            for row in range(GRID_ROWS):
                d=math.hypot(col-cx,(row-cy)*1.6)
                v=0.5+0.5*math.sin(d*1.4 - t*5)
                put(col,row,_hsv(0.75-d*0.02,0.85,0.15+0.75*v))
    elif name=="columns":
        for col in range(GRID_COLS):
            v=0.5+0.5*math.sin(t*3+col*0.9)
            for row in range(GRID_ROWS):
                put(col,row,_hsv(col/GRID_COLS,0.9,0.1+0.85*v))
    elif name=="text":
        pix=text_pixels(text+"   ")
        off=int(t*6)%len(pix)
        for col in range(GRID_COLS):
            column=pix[(off+col)%len(pix)]
            for row in range(5):
                if column[row]:
                    put(col,row,(255,30,30))
    elif name=="locked":
        pix=text_pixels("LOCKED")
        # fit: 23 cols -> squeeze by dropping spacer cols, static + pulse
        cols=[c for i,c in enumerate(pix) if i%4!=3]
        v=0.85+0.15*math.sin(t*2.4)
        for col,column in enumerate(cols[:GRID_COLS]):
            for row in range(5):
                if column[row]:
                    put(col,row,tuple(round(x*v) for x in (255,25,25)))
    elif name=="dicks":
        # three dicks flying right at different rows/speeds, bobbing
        for k,(base_row,speed,phase,hue) in enumerate(
                [(0,7.0,0.0,0.92),(2,5.0,9.0,0.55),(3,9.0,17.0,0.13)]):
            x0=int((t*speed+phase)%(GRID_COLS+12))-10
            bob=1 if math.sin(t*6+phase)>0.6 else 0
            for dy,rowstr in enumerate(DICK):
                for dx,ch in enumerate(rowstr):
                    if ch=='1':
                        put(x0+dx,base_row+dy//2+bob,_hsv(hue,0.65,0.95))
    elif name=="quadrant":
        for col in range(GRID_COLS):
            for row in range(GRID_ROWS):
                rgb=(255,0,0) if col<10 and row<3 else (0,255,0) if col>=10 and row<3 else (0,0,255) if col<10 else (255,255,0)
                put(col,row,rgb)
    elif name=="snake":
        length=26
        head=int(t*14)
        for i in range(length):
            pos=head-i
            col=pos%GRID_COLS
            row=(pos//GRID_COLS)%GRID_ROWS
            if (pos//GRID_COLS)%2: col=GRID_COLS-1-col
            v=1-i/length
            put(col,row,_hsv(0.35,0.9,v))
    return cells

SPATIAL_EFFECTS=["wave","ripple","columns","text","locked","dicks","snake","quadrant"]
EFFECTS=EFFECTS+SPATIAL_EFFECTS

# --- k-rad hacker batch ---
def hacker_frame(name,t,state,text="NOPE"):
    cells=[(0,0,0)]*NUM_LEDS
    def put(c,r,rgb):
        if 0<=c<GRID_COLS and 0<=r<GRID_ROWS: cells[slot_at(c,r)]=rgb
    if name in ("nope","bounce"):
        pix=text_pixels(text)
        w=len(pix)
        span=max(1,GRID_COLS-w)
        # ping-pong offset, ease at ends
        ph=(t*0.35)%2
        f=ph if ph<1 else 2-ph
        off=round(_smooth(f)*span)
        for x,column in enumerate(pix):
            for row in range(5):
                if column[row]: put(off+x,row,(255,25,25))
    elif name=="matrix2":
        if "heads" not in state:
            state["heads"]=[_random.uniform(-6,0) for _ in range(GRID_COLS)]
            state["speed"]=[_random.uniform(4,11) for _ in range(GRID_COLS)]
        dt=min(0.1,t-state.get("last",t)); state["last"]=t
        for c in range(GRID_COLS):
            state["heads"][c]+=state["speed"][c]*dt
            if state["heads"][c]>GRID_ROWS+4:
                state["heads"][c]=_random.uniform(-6,-1)
                state["speed"][c]=_random.uniform(4,11)
            for r in range(GRID_ROWS):
                d=state["heads"][c]-r
                if 0<=d<4:
                    v=max(0.0,1-d/4)
                    put(c,r,(round(180*v) if d<0.6 else 0,round(255*v),round(60*v)))
    elif name=="glitch":
        base=spatial_frame("wave",t,state)
        cells[:]=base
        if _random.random()<0.25:
            shift=_random.randint(-4,4); row=_random.randrange(GRID_ROWS)
            for c in range(GRID_COLS):
                cells[slot_at(c,row)]=base[slot_at((c+shift)%GRID_COLS,row)]
        if _random.random()<0.08:
            for _ in range(14):
                cells[_random.randrange(NUM_LEDS)]=(255,255,255)
    elif name=="radar":
        ang=t*1.8
        for c in range(GRID_COLS):
            for r in range(GRID_ROWS):
                dx,dy=c-9.5,(r-2.5)*2.2
                a=math.atan2(dy,dx)
                d=(ang-a)%(2*math.pi)
                v=max(0.0,1-d/1.8)
                ring=0.25 if abs(math.hypot(dx,dy)%4)<0.5 else 0
                put(c,r,(0,round(255*max(v*v,ring*0.4)),round(70*v)))
    elif name=="helix":
        for c in range(GRID_COLS):
            for k,hue in [(0,0.52),(math.pi,0.85)]:
                r=2.5+2.3*math.sin(c*0.55-t*4+k)
                put(c,round(r),_hsv(hue,0.9,0.95))
                if c%3==0:
                    for rr in range(GRID_ROWS):
                        if abs(rr-r)<2.2: put(c,rr,_hsv(hue,0.7,0.25))
    elif name=="equalizer":
        for c in range(GRID_COLS):
            h=3+2.6*math.sin(t*2.7+c*1.3)*math.sin(t*1.1+c*0.4)
            for r in range(GRID_ROWS):
                if GRID_ROWS-r<=h:
                    put(c,r,_hsv(0.33-(GRID_ROWS-r)*0.055,0.95,0.9))
    elif name=="pong":
        # ball bounces, paddles track with lag
        bx=abs(((t*7)%38)-19); by=abs(((t*4.3)%10)-5)
        for r in range(GRID_ROWS):
            if abs(r-by)<=1: put(0,r,(0,255,255)); put(19,r,(255,0,200))
        put(round(bx),round(by),(255,255,255))
    elif name=="binary":
        n=int(t*2)%(1<<20)
        for c in range(GRID_COLS):
            if n>>c&1:
                for r in range(GRID_ROWS): put(c,r,(0,220,120))
    elif name=="scanline":
        x=(t*9)%(GRID_COLS+6)-3
        for c in range(GRID_COLS):
            v=max(0.0,1-abs(c-x)/3)
            for r in range(GRID_ROWS):
                put(c,r,(round(255*v),round(40*v),round(200*v)))
    elif name=="invaders":
        sprite=["10100000101","01100001110","11111111111","10111111101","00110001100"]
        off=int(t*2.2)%8
        bob=1 if int(t*2.2)%2 else 0
        for y,rowstr in enumerate(sprite):
            for x,ch in enumerate(rowstr):
                if ch=='1': put(off+x,y+bob,(80,255,80))
    elif name=="typer":
        msg=text_pixels("ACCESS GRANTED   ")
        shown=int(t*7)%(len(msg)+8)
        for x in range(min(shown,len(msg),GRID_COLS)):
            for row in range(5):
                if msg[x][row]: put(x,row,(0,255,140))
        if int(t*2)%2 and shown<GRID_COLS:
            for row in range(5): put(shown,row,(0,255,140))
    return cells
HACKER_EFFECTS=["nope","matrix2","glitch","radar","helix","equalizer","pong","binary","scanline","invaders","typer"]
EFFECTS=EFFECTS+HACKER_EFFECTS

MENU_GROUPS = [
    ("HACKER", ["nope", "matrix2", "glitch", "radar", "helix",
                "equalizer", "pong", "binary", "scanline", "invaders",
                "typer"]),
    ("SPATIAL", ["wave", "ripple", "columns", "text", "locked",
                 "dicks", "snake"]),
    ("WEATHER + MOOD", ["storm", "aurora", "ocean", "breathe", "party",
                        "candle", "sunset", "neon", "vaporwave", "police",
                        "heartbeat", "christmas", "halloween", "rainbow",
                        "amen", "blackout"]),
    ("TEXTURE", ["sparkle", "starfield", "rain", "fire", "lava",
                 "confetti", "matrix", "fireflies"]),
]

def menu_choices():
    """Flat [(number, name)] in menu order."""
    out, n = [], 0
    for _group, names in MENU_GROUPS:
        for name in names:
            n += 1
            out.append((n, name))
    return out

def run_effect(name, text="NOPE"):
    fd, node = open_config_channel()
    state = {}
    print(f"{name} - Ctrl-C back to menu")
    try:
        def frame_fn(t):
            if name in HACKER_EFFECTS:
                cells = hacker_frame(name, t, state, text)
            elif name in SPATIAL_EFFECTS:
                cells = spatial_frame(name, t, state, text)
            else:
                cells = effect_frame(name, t, state)
                if cells is None:
                    cells = [effect_color(name, t, state)] * NUM_LEDS
            return build_direct_frame(cells)
        stream(fd, frame_fn, 10 ** 9)
    except KeyboardInterrupt:
        print("\n(back)")
    finally:
        os.close(fd)

def cmd_menu(args):
    choices = menu_choices()
    by_name = {name: name for _n, name in choices}
    by_num = {str(n): name for n, name in choices}
    while True:
        print("\n=== ai-kbd: Dharma 98 light canvas ===")
        n = 0
        for group, names in MENU_GROUPS:
            print(f"\n{group}")
            row = []
            for name in names:
                n += 1
                row.append(f"{n:>2} {name:<11}")
                if len(row) == 3:
                    print("  " + "".join(row)); row = []
            if row:
                print("  " + "".join(row))
        print("\nType a number or name, q to quit. "
              "text/nope ask for a word.")
        try:
            pick = input("kbd> ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print(); return 0
        if pick in ("q", "quit", "exit", ""):
            return 0
        name = by_num.get(pick) or by_name.get(pick)
        if not name:
            print(f"no effect '{pick}' - numbers 1-{len(choices)} or a name")
            continue
        text = "NOPE"
        if name in ("text", "nope", "typer"):
            try:
                word = input(f"word for {name} [NOPE]: ").strip()
            except (EOFError, KeyboardInterrupt):
                continue
            if word:
                text = word.upper()
        try:
            run_effect(name, text)
        except Refuse as e:
            print(f"refused: {e}")
            return 1
    return 0

def main(argv=None):
    p = argparse.ArgumentParser(prog="ai-kbd",
                                description="Brick-proof K740 probe (read-only)")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("probe", help="descriptor check + config read (read-only)")
    sub.add_parser("snapshot", help="save config + color table reads to disk")
    sp = sub.add_parser("stream", help="volatile direct stream: solid color")
    sp.add_argument("--color", default="7a2ea0", help="hex RRGGBB")
    sp.add_argument("--seconds", type=float, default=5)
    sl = sub.add_parser("slot", help="volatile: light one LED slot white")
    sl.add_argument("slot", type=int)
    sl.add_argument("--seconds", type=float, default=3)
    ef = sub.add_parser("effect", help="whole-board effect, Ctrl-C stops")
    ef.add_argument("name", choices=EFFECTS)
    ef.add_argument("--text", default="LOCKED", help="for effect text")
    ef.add_argument("--seconds", type=float, default=0,
                    help="0 = run until Ctrl-C")
    mf = sub.add_parser("mapframe", help="binary layout mapping frame")
    mf.add_argument("bit", type=int, choices=range(7))
    mf.add_argument("--seconds", type=float, default=10)
    sub.add_parser("menu", help="interactive effect menu")
    args = p.parse_args(argv)
    try:
        return {"probe": cmd_probe, "snapshot": cmd_snapshot,
                "stream": cmd_stream, "slot": cmd_slot, "effect": cmd_effect, "mapframe": cmd_mapframe, "menu": cmd_menu}[args.cmd](args)
    except Refuse as e:
        print(f"REFUSED: {e}")
        return 2


if __name__ == "__main__":
    sys.exit(main())

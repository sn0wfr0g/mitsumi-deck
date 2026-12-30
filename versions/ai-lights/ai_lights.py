#!/usr/bin/env python3
"""ai-lights: control Jimi's AiDot A19 from selekta (MiTSUMi deck companion).

Cloud login (email/password) fetches the device list + local keys via the
python-aidot library; commands then go straight to the bulb over the LAN.
Config lives in ~/.config/ai-lights/config.json (0600). The AiDot password
is typed once during `ai-lights setup`, on selekta only, never in chat.
"""

import argparse
import asyncio
import getpass
import json
import logging
import math
import os
import random
import signal
import sys

CONFIG_DIR = os.path.expanduser("~/.config/ai-lights")
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")
DEFAULT_EMAIL = "ayeohtea@gmail.com"
COUNTRY_CODE = "US"
CONNECT_TIMEOUT = 15.0

# The library logs device actions at WARNING; keep our output clean and
# make sure nothing device-shaped leaks into terminal scrollback.
logging.getLogger("aidot").setLevel(logging.CRITICAL)

COLORS = {
    "red": (255, 0, 0), "orange": (255, 128, 0), "yellow": (255, 220, 0),
    "green": (0, 255, 0), "cyan": (0, 255, 255), "blue": (0, 80, 255),
    "purple": (160, 0, 255), "pink": (255, 80, 180), "magenta": (255, 0, 255),
    "white": (255, 255, 255),
}

# scene name -> (kind, value, brightness_pct)
SCENES = {
    "work": ("cct", 5000, 100),
    "movie": ("cct", 2700, 25),
    "bedtime": ("cct", 2700, 10),
    "night": ("cct", 2700, 5),
    "blackout": ("off", None, None),
}


def load_config():
    try:
        with open(CONFIG_PATH) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def save_config(cfg):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    os.chmod(CONFIG_DIR, 0o700)
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(cfg, fh, indent=2)
    os.chmod(tmp, 0o600)
    os.replace(tmp, CONFIG_PATH)


def parse_color(text):
    text = text.strip().lower()
    if text in COLORS:
        return COLORS[text]
    if text.startswith("#") and len(text) == 7:
        try:
            return tuple(int(text[i:i + 2], 16) for i in (1, 3, 5))
        except ValueError:
            pass
    parts = text.replace(",", " ").split()
    if len(parts) == 3:
        try:
            rgb = tuple(int(p) for p in parts)
        except ValueError:
            rgb = None
        if rgb and all(0 <= v <= 255 for v in rgb):
            return rgb
    raise ValueError(
        "color must be a name (%s), #rrggbb, or 'r g b'"
        % ", ".join(sorted(COLORS)))


def parse_temp(text):
    named = {"warm": 2700, "neutral": 4000, "cool": 5000, "daylight": 6500}
    if text.strip().lower() in named:
        return named[text.strip().lower()]
    kelvin = int(text)
    if not 2000 <= kelvin <= 7000:
        raise ValueError("temperature must be 2000-7000K or warm/neutral/cool/daylight")
    return kelvin


async def connect(cfg):
    """Log in, find the light, wait for the LAN connection. Returns
    (session, client, device_client, device_dict). Caller closes."""
    import aiohttp
    from aidot.client import AidotClient

    session = aiohttp.ClientSession()
    client = AidotClient(session, cfg.get("country", COUNTRY_CODE),
                         cfg["email"], cfg["password"])
    try:
        await client.async_post_login()
        result = await client.async_get_all_device()
        devices = [d for d in result.get("device_list", [])
                   if d.get("type") == "light"]
        if not devices:
            raise RuntimeError(
                "logged in, but no lights on this AiDot account. "
                "Is the bulb added under %s in the app?" % cfg["email"])
        wanted = cfg.get("device_id")
        device = next((d for d in devices if d.get("id") == wanted), devices[0])
        dc = client.get_device_client(device)
        deadline = asyncio.get_event_loop().time() + CONNECT_TIMEOUT
        while not dc.connect_and_login:
            if asyncio.get_event_loop().time() > deadline:
                raise RuntimeError(
                    "found '%s' in the cloud but could not reach it on the LAN. "
                    "Check the bulb is powered, on house Wi-Fi, and selekta is "
                    "on the same network." % device.get("name", "light"))
            await asyncio.sleep(0.25)
        # give the status sync a beat to land
        await asyncio.sleep(0.6)
        return session, client, dc, device
    except Exception:
        try:
            await client.async_close()
        except Exception:
            pass
        await session.close()
        raise


async def disconnect(session, client):
    try:
        await client.async_close()
    except Exception:
        pass
    await session.close()


def status_line(dc, device):
    st = dc.status
    name = device.get("name") or dc.info.name or "light"
    if not st.online:
        return "%s: offline" % name
    state = "on" if st.on else "off"
    pct = round(st.dimming * 100 / 255) if st.dimming else 0
    return "%s: %s, brightness %d%%, %dK, rgbw %s" % (
        name, state, pct, st.cct, st.rgbw)


async def apply_scene(dc, name):
    kind, value, pct = SCENES[name]
    if kind == "off":
        await dc.async_turn_off()
        return
    await dc.async_turn_on()
    await dc.async_set_cct(value)
    await dc.async_set_brightness(round(pct * 255 / 100))


EFFECTS = ("party", "breathe", "candle", "sunrise", "sunset", "focus",
           "storm", "bomb", "rain", "aurora", "ocean", "campfire",
           "volcano", "eclipse", "dawn", "fog")


async def _pct(dc, pct):
    await dc.async_set_brightness(round(max(1, min(100, pct)) * 255 / 100))


def _lerp(a, b, frac):
    return a + (b - a) * frac


def _ease(frac):
    """Smoothstep: gentle start, gentle landing, no visible steps."""
    return frac * frac * (3 - 2 * frac)


async def _fade_rgb(dc, start, end, seconds, sleep, fps=6):
    """Crossfade between two colors in small eased steps."""
    steps = max(2, int(seconds * fps))
    for i in range(1, steps + 1):
        frac = _ease(i / steps)
        rgb = tuple(round(_lerp(start[c], end[c], frac)) for c in range(3))
        await dc.async_set_rgbw((rgb[0], rgb[1], rgb[2], 0))
        if i < steps:
            await sleep(seconds / steps)
    return end


async def run_effect(dc, name, minutes=None, sleep=asyncio.sleep):
    """Animated effects. Loop effects run until Ctrl-C (the menu catches
    it and returns); sunrise/sunset/focus run for `minutes`.
    Everything crossfades in small eased steps - no hard color jumps."""
    if name == "party":
        print("party mode - smooth color drift, Ctrl-C to stop")
        await dc.async_turn_on()
        await _pct(dc, 100)
        # Neighbouring hues, so each crossfade travels a short,
        # pleasing path around the wheel instead of jumping across it.
        palette = [(255, 0, 128), (200, 0, 255), (120, 40, 255),
                   (40, 80, 255), (0, 180, 255), (0, 255, 200),
                   (0, 255, 110), (80, 255, 0), (200, 255, 0),
                   (255, 200, 0), (255, 110, 0), (255, 40, 60)]
        current = palette[0]
        await dc.async_set_rgbw((current[0], current[1], current[2], 0))
        i = 1
        while True:
            current = await _fade_rgb(
                dc, current, palette[i % len(palette)], 2.4, sleep)
            i += 1
            await sleep(0.4)
    elif name == "breathe":
        print("breathe - slow purple/blue swell, Ctrl-C to stop")
        await dc.async_turn_on()
        deep, soft = (90, 20, 220), (60, 90, 255)
        current = deep
        await dc.async_set_rgbw((deep[0], deep[1], deep[2], 0))
        while True:
            # ~7s inhale (brighten + shift blue), ~7s exhale back.
            for target, lo, hi in ((soft, 8, 55), (deep, 55, 8)):
                steps = 42
                for i in range(1, steps + 1):
                    frac = _ease(i / steps)
                    rgb = tuple(round(_lerp(current[c], target[c], frac))
                                for c in range(3))
                    await dc.async_set_rgbw((rgb[0], rgb[1], rgb[2], 0))
                    await _pct(dc, _lerp(lo, hi, frac))
                    await sleep(7.0 / steps)
                current = target
    elif name == "candle":
        print("candle - warm flicker, Ctrl-C to stop")
        await dc.async_turn_on()
        await dc.async_set_cct(2700)
        level = target = 44.0
        while True:
            # Small random target, eased toward it in fine steps:
            # a living flame, not a strobe.
            target = max(30.0, min(56.0, target + random.uniform(-7, 7)))
            steps = 8
            for i in range(1, steps + 1):
                await _pct(dc, _lerp(level, target, _ease(i / steps)))
                await sleep(0.09)
            level = target
            await sleep(random.uniform(0.1, 0.45))
    elif name == "sunrise":
        mins = minutes or 20
        steps = max(30, int(mins * 30))  # a small step every ~2s
        print("sunrise over %g min - Ctrl-C to stop" % mins)
        await dc.async_turn_on()
        for i in range(steps + 1):
            frac = _ease(i / steps)
            await dc.async_set_cct(int(_lerp(2700, 5000, frac)))
            await _pct(dc, _lerp(1, 100, frac))
            if i < steps:
                await sleep(mins * 60 / steps)
        print("sunrise done - full daylight-ish")
    elif name == "sunset":
        mins = minutes or 20
        steps = max(30, int(mins * 30))
        start = round(dc.status.dimming * 100 / 255) if dc.status.dimming else 50
        print("sunset over %g min from %d%% - Ctrl-C to stop" % (mins, start))
        for i in range(steps + 1):
            frac = _ease(i / steps)
            await dc.async_set_cct(int(_lerp(4000, 2700, frac)))
            await _pct(dc, max(1, _lerp(start, 1, frac)))
            if i < steps:
                await sleep(mins * 60 / steps)
        await dc.async_turn_off()
        print("sunset done - lights out")
    elif name == "storm":
        print("lightning storm - Ctrl-C to stop")
        await dc.async_turn_on()
        # Near-black room. The strike needs darkness to punch through;
        # a lit base kills it. Slow cloud drift so the dark breathes.
        base = (7, 10, 24)
        await dc.async_set_rgbw((base[0], base[1], base[2], 0))
        await _pct(dc, 6)
        while True:
            # long, uneven calm; clouds drift while we wait
            wait = random.uniform(4.0, 11.0)
            drift_steps = max(2, int(wait / 1.4))
            for _ in range(drift_steps):
                await _pct(dc, random.uniform(4, 9))
                await sleep(wait / drift_steps)
            if random.random() < 0.25:
                # distant storm: soft double pulse on the horizon
                for peak in (30, 20):
                    await _fade_rgb(dc, base, (90, 110, 175), 0.4, sleep)
                    await _pct(dc, peak)
                    await _fade_rgb(dc, (90, 110, 175), base, 0.8, sleep)
                    await _pct(dc, 6)
            else:
                # strike: pre-flicker, double/triple flash, jagged decay,
                # then thunder rumble flicker in the dark
                await dc.async_set_rgbw((180, 195, 240, 0))
                await _pct(dc, 45)
                await sleep(0.07)
                await _pct(dc, 8)
                await sleep(random.uniform(0.08, 0.2))
                await dc.async_set_rgbw((245, 248, 255, 0))
                await _pct(dc, 100)
                await sleep(random.uniform(0.09, 0.16))
                await _pct(dc, 22)
                await sleep(0.07)
                await _pct(dc, random.uniform(70, 95))
                await sleep(0.1)
                if random.random() < 0.5:
                    await _pct(dc, 15)
                    await sleep(0.06)
                    await _pct(dc, random.uniform(55, 80))
                    await sleep(0.09)
                await _fade_rgb(dc, (245, 248, 255), base, 1.8, sleep)
                await _pct(dc, 6)
                # rumble: low uneven flicker while thunder rolls
                for _ in range(random.randint(3, 6)):
                    await _pct(dc, random.uniform(7, 14))
                    await sleep(random.uniform(0.25, 0.6))
                    await _pct(dc, 5)
                    await sleep(random.uniform(0.2, 0.5))
    elif name == "bomb":
        print("bomb - flash, fireball, embers, silence. Ctrl-C to stop")
        while True:
            await dc.async_turn_on()
            await dc.async_set_rgbw((255, 250, 240, 0))
            await _pct(dc, 100)
            await sleep(0.35)
            await _fade_rgb(dc, (255, 250, 240), (255, 140, 0), 1.2, sleep)
            await _fade_rgb(dc, (255, 140, 0), (200, 40, 0), 2.5, sleep)
            for i in range(20, 0, -1):
                await _pct(dc, i * 2)
                await sleep(0.22)
            await dc.async_turn_off()
            await sleep(random.uniform(4.0, 8.0))
    elif name == "rain":
        print("rain on a window - Ctrl-C to stop")
        await dc.async_turn_on()
        current = (70, 95, 130)
        await dc.async_set_rgbw((current[0], current[1], current[2], 0))
        while True:
            target = (random.randint(55, 95), random.randint(80, 120),
                      random.randint(115, 160))
            current = await _fade_rgb(dc, current, target, 3.2, sleep)
            await _pct(dc, random.uniform(24, 40))
    elif name == "aurora":
        print("aurora borealis - Ctrl-C to stop")
        await dc.async_turn_on()
        palette = [(0, 255, 140), (0, 230, 200), (0, 180, 255),
                   (90, 60, 255), (190, 40, 220), (0, 255, 90)]
        current = palette[0]
        await dc.async_set_rgbw((current[0], current[1], current[2], 0))
        i = 1
        while True:
            await _pct(dc, random.uniform(35, 65))
            current = await _fade_rgb(
                dc, current, palette[i % len(palette)], 5.0, sleep)
            i += 1
    elif name == "ocean":
        print("ocean depths - Ctrl-C to stop")
        await dc.async_turn_on()
        deep, glow = (0, 30, 110), (0, 200, 230)
        current = deep
        await dc.async_set_rgbw((deep[0], deep[1], deep[2], 0))
        while True:
            for lo, hi in ((10, 34), (34, 10)):
                steps = 36
                for i in range(1, steps + 1):
                    await _pct(dc, _lerp(lo, hi, _ease(i / steps)))
                    await sleep(6.0 / steps)
            if random.random() < 0.5:
                current = await _fade_rgb(dc, current, glow, 1.4, sleep)
                await _pct(dc, 55)
                current = await _fade_rgb(dc, current, deep, 2.2, sleep)
    elif name == "campfire":
        print("campfire - Ctrl-C to stop")
        await dc.async_turn_on()
        await dc.async_set_rgbw((255, 120, 20, 0))
        level = target = 52.0
        while True:
            target = max(34.0, min(72.0, target + random.uniform(-13, 13)))
            steps = 10
            for i in range(1, steps + 1):
                await _pct(dc, _lerp(level, target, _ease(i / steps)))
                await sleep(0.11)
            level = target
            if random.random() < 0.18:
                await _pct(dc, min(90, level + 22))  # ember pop
                await sleep(0.16)
                await _pct(dc, level)
            await sleep(random.uniform(0.15, 0.6))
    elif name == "volcano":
        print("volcano - Ctrl-C to stop")
        await dc.async_turn_on()
        dark, lava = (90, 8, 0), (255, 70, 0)
        current = dark
        await dc.async_set_rgbw((dark[0], dark[1], dark[2], 0))
        while True:
            for lo, hi in ((8, 26), (26, 8)):
                steps = 30
                for i in range(1, steps + 1):
                    await _pct(dc, _lerp(lo, hi, _ease(i / steps)))
                    await sleep(5.0 / steps)
            if random.random() < 0.45:
                current = await _fade_rgb(dc, current, lava, 1.8, sleep)
                await _pct(dc, 85)
                await sleep(random.uniform(0.6, 1.6))
                current = await _fade_rgb(dc, current, dark, 3.0, sleep)
                await _pct(dc, 12)
    elif name == "eclipse":
        mins = minutes or 3
        print("solar eclipse over %g min, looping - Ctrl-C to stop" % mins)
        while True:
            await dc.async_turn_on()
            await dc.async_set_cct(5000)
            steps = max(30, int(mins * 20))
            for i in range(steps + 1):  # daylight eaten away
                frac = _ease(i / steps)
                await _pct(dc, _lerp(100, 4, frac))
                if i < steps:
                    await sleep(mins * 30 / steps)
            await dc.async_set_rgbw((210, 225, 255, 0))  # corona
            await _pct(dc, 14)
            await sleep(6)
            await dc.async_set_cct(5000)
            for i in range(steps + 1):  # and back
                frac = _ease(i / steps)
                await _pct(dc, _lerp(4, 100, frac))
                if i < steps:
                    await sleep(mins * 30 / steps)
    elif name == "dawn":
        print("northern dawn - Ctrl-C to stop")
        await dc.async_turn_on()
        palette = [(120, 60, 140), (230, 90, 140), (255, 140, 90),
                   (255, 195, 110), (255, 230, 180)]
        current = palette[0]
        await dc.async_set_rgbw((current[0], current[1], current[2], 0))
        await _pct(dc, 22)
        i = 1
        while True:
            await _pct(dc, 22 + 13 * (i % len(palette)))
            current = await _fade_rgb(
                dc, current, palette[i % len(palette)], 6.0, sleep)
            i += 1
    elif name == "fog":
        print("fog - barely moving, Ctrl-C to stop")
        await dc.async_turn_on()
        await dc.async_set_rgbw((215, 222, 228, 0))
        level = target = 36.0
        while True:
            target = max(28.0, min(46.0, target + random.uniform(-5, 5)))
            steps = 40
            for i in range(1, steps + 1):
                await _pct(dc, _lerp(level, target, _ease(i / steps)))
                await sleep(8.0 / steps)
            level = target
    elif name == "focus":
        mins = minutes or 25
        print("focus %g min: work light on, then break color" % mins)
        await apply_scene(dc, "work")
        elapsed = 0
        while elapsed < mins * 60:
            chunk = min(60, mins * 60 - elapsed)
            await sleep(chunk)
            elapsed += chunk
            left = int(mins * 60 - elapsed)
            if left > 0:
                print("focus: %d min left" % (left // 60 + (1 if left % 60 else 0)))
        # Ease into break green instead of snapping.
        await _fade_rgb(dc, (255, 255, 255), (0, 255, 160), 3.0, sleep)
        await _pct(dc, 60)
        print("focus done - break time (green). Ctrl-C / menu for what's next")
    else:
        raise ValueError("effect must be one of: %s" % ", ".join(EFFECTS))


async def run_command(cfg, args):
    session, client, dc, device = await connect(cfg)
    try:
        cmd = args.command
        if cmd in (None, "status"):
            print(status_line(dc, device))
        elif cmd == "list":
            print("%s (%s) id=%s" % (device.get("name"), device.get("modelId"),
                                     device.get("id")))
            print(status_line(dc, device))
        elif cmd == "on":
            await dc.async_turn_on()
            print("on")
        elif cmd == "off":
            await dc.async_turn_off()
            print("off")
        elif cmd == "toggle":
            if dc.status.on:
                await dc.async_turn_off()
                print("off")
            else:
                await dc.async_turn_on()
                print("on")
        elif cmd == "brightness":
            pct = max(1, min(100, args.value))
            await dc.async_set_brightness(round(pct * 255 / 100))
            print("brightness %d%%" % pct)
        elif cmd == "color":
            r, g, b = parse_color(args.value)
            await dc.async_set_rgbw((r, g, b, 0))
            print("color rgb(%d,%d,%d)" % (r, g, b))
        elif cmd == "temp":
            kelvin = parse_temp(args.value)
            lo = getattr(dc.info, "cct_min", None) or 2700
            hi = getattr(dc.info, "cct_max", None) or 6500
            kelvin = max(lo, min(hi, kelvin))
            await dc.async_set_cct(kelvin)
            print("temperature %dK" % kelvin)
        elif cmd == "scene":
            await apply_scene(dc, args.value)
            print("scene %s" % args.value)
        elif cmd == "effect":
            await run_effect(dc, args.value, getattr(args, "minutes", None))
        await asyncio.sleep(0.4)  # let the command flush before closing
    finally:
        await disconnect(session, client)


async def run_setup():
    print("AiDot setup for ai-lights (password stays on selekta, 0600 config).")
    email = input("AiDot email [%s]: " % DEFAULT_EMAIL).strip() or DEFAULT_EMAIL
    country = input("Country code [US]: ").strip().upper() or "US"
    # Retry loop: a flaky key can drop characters from the hidden password;
    # showing the typed length lets Jimi spot a short entry. Only a login
    # that actually succeeds gets saved.
    for attempt in range(1, 6):
        password = getpass.getpass("AiDot password (attempt %d/5): " % attempt)
        if not password:
            print("no password entered, nothing saved.")
            return 1
        print("typed %d characters; logging in and looking for the bulb..."
              % len(password))
        cfg = {"email": email, "password": password, "country": country}
        try:
            session, client, dc, device = await connect(cfg)
        except Exception as exc:
            print("attempt %d failed: %s" % (attempt, exc))
            continue
        try:
            print("found: %s" % status_line(dc, device))
            cfg["device_id"] = device.get("id")
            cfg["device_name"] = device.get("name")
            save_config(cfg)
            print("saved to %s" % CONFIG_PATH)
            print("try: ai-lights on | off | brightness 50 | color purple | scene movie")
            return 0
        finally:
            await disconnect(session, client)
    print("5 attempts failed, nothing saved. Check the password in the app.")
    return 1


MENU = """
  MiTSUMi Lights
  CONTROL   1 On    2 Off    3 Toggle    + / - Brightness
            5 Color <name>    6 Temp <warm|cool|K>
  SCENES    7 Work  8 Movie  9 Bedtime   0 Blackout
  EFFECTS   p Party   r Breathe   f Candle
            u Sunrise d Sunset    o Focus
  WEATHER   storm  bomb  rain  aurora  ocean
            campfire  volcano  eclipse  dawn  fog
  . repeat last    Enter status    ? help    q quit
  (words work too: color blue, movie, sunrise 10, fog)
"""



HELP = """
  Type a number, a letter, or a word. Examples:
    1 / on / off / toggle     +  -   brightness up/down 10
    color purple    blue      temp warm    brightness 50
    work  movie  bedtime  blackout
    party  breathe  candle  sunrise 10  sunset 20  focus 25
    storm  bomb  rain  aurora  ocean  campfire
    volcano  eclipse  dawn  fog
    .  repeat last action     Enter  status     q  quit
  Ctrl-C stops a running effect and returns here.
"""

def parse_menu_choice(text):
    """Map a menu line to (action, argument). Accepts numbers and words:
    '1'/'on', 'color blue', 'brightness 50', 'movie', '' = status."""
    text = text.strip().lower()
    if not text:
        return ("status", None)
    parts = text.split(None, 1)
    head = parts[0]
    arg = parts[1].strip() if len(parts) > 1 else None
    aliases = {
        "1": "on", "on": "on",
        "2": "off", "off": "off",
        "3": "toggle", "toggle": "toggle", "t": "toggle",
        "4": "brightness", "brightness": "brightness", "b": "brightness",
        "5": "color", "color": "color", "colour": "color", "c": "color",
        "6": "temp", "temp": "temp", "temperature": "temp",
        "7": "work", "work": "work",
        "8": "movie", "movie": "movie",
        "9": "bedtime", "bedtime": "bedtime",
        "0": "blackout", "blackout": "blackout",
        "s": "status", "status": "status",
        "q": "quit", "quit": "quit", "exit": "quit",
        "p": "party", "party": "party", "rave": "party",
        "r": "breathe", "breathe": "breathe",
        "f": "candle", "candle": "candle", "flicker": "candle",
        "u": "sunrise", "sunrise": "sunrise", "wake": "sunrise",
        "d": "sunset", "sunset": "sunset", "fade": "sunset",
        "o": "focus", "focus": "focus", "pomodoro": "focus",
        "storm": "storm", "lightning": "storm", "thunder": "storm",
        "bomb": "bomb", "explosion": "bomb",
        "rain": "rain", "aurora": "aurora", "ocean": "ocean",
        "campfire": "campfire", "volcano": "volcano",
        "eclipse": "eclipse", "dawn": "dawn", "fog": "fog",
    }
    # a bare color name means "color <name>"
    if head in COLORS and arg is None:
        return ("color", head)
    if head in ("+", "++", "-", "--"):
        return ("nudge", head)
    if head == ".":
        return ("repeat", None)
    if head in ("?", "help"):
        return ("help", None)
    if head in aliases:
        return (aliases[head], arg)
    return (None, None)


async def wait_for_status(dc, predicate, timeout=3.0):
    """The bulb's reported status lags the command (live Dec 20: status
    printed 0.5s after a command still showed the previous state, and
    'offline' flickers right after off/scene changes). Poll until the
    expected state shows up or the timeout passes. Returns True if the
    expected state was confirmed."""
    deadline = asyncio.get_event_loop().time() + timeout
    while True:
        try:
            if predicate(dc.status):
                return True
        except Exception:
            pass
        if asyncio.get_event_loop().time() >= deadline:
            return False
        await asyncio.sleep(0.15)


async def run_menu(cfg):
    session, client, dc, device = await connect(cfg)
    # Track intended on/off locally: dc.status can be stale, and toggling
    # off a stale read sends the wrong command.
    intended_on = bool(dc.status.on)
    last_action = (None, None)
    effect_task = None
    # Ctrl-C during an effect must stop the effect only, not the
    # whole menu (live Dec 20: it dropped to the shell). asyncio.run
    # turns SIGINT into a task cancellation, so intercept it here
    # and cancel just the effect task.
    loop = asyncio.get_running_loop()
    def _sigint():
        if effect_task is not None and not effect_task.done():
            effect_task.cancel()
        else:
            raise KeyboardInterrupt
    try:
        loop.add_signal_handler(signal.SIGINT, _sigint)
    except (NotImplementedError, RuntimeError):
        pass
    try:
        print(status_line(dc, device))
        while True:
            print(MENU)
            try:
                choice = input("lights> ")
            except (EOFError, KeyboardInterrupt):
                print()
                break
            action, arg = parse_menu_choice(choice)
            if action is None:
                print("? try: on, color blue, movie, storm, party — or ? for help")
                continue
            if action == "quit":
                break
            if action == "help":
                print(HELP)
                continue
            if action == "repeat":
                if last_action[0] is None:
                    print("(nothing to repeat yet)")
                    continue
                action, arg = last_action
            elif action != "status":
                last_action = (action, arg)

            async def do(act=action, a=arg):
                nonlocal intended_on
                if act == "on":
                    await dc.async_turn_on()
                    intended_on = True
                    return lambda st: st.online and st.on
                if act == "off" or act == "blackout":
                    await dc.async_turn_off()
                    intended_on = False
                    return lambda st: (not st.online) or (not st.on)
                if act == "toggle":
                    if intended_on:
                        await dc.async_turn_off()
                        intended_on = False
                        return lambda st: (not st.online) or (not st.on)
                    await dc.async_turn_on()
                    intended_on = True
                    return lambda st: st.online and st.on
                if act == "nudge":
                    cur = round(dc.status.dimming * 100 / 255) \
                        if dc.status.dimming else 50
                    pct = max(1, min(100, cur + (10 if a.startswith("+") else -10)))
                    await dc.async_set_brightness(round(pct * 255 / 100))
                    intended_on = True
                    print("brightness %d%%" % pct)
                    return lambda st: st.online
                if act == "brightness":
                    pct = int(a) if a else int(input("brightness 1-100: "))
                    pct = max(1, min(100, pct))
                    await dc.async_set_brightness(round(pct * 255 / 100))
                    intended_on = True
                    return lambda st: st.online and abs(
                        round(st.dimming * 100 / 255) - pct) <= 2
                if act == "color":
                    r, g, b = parse_color(
                        a or input("color name/#hex/r g b: "))
                    await dc.async_set_rgbw((r, g, b, 0))
                    intended_on = True
                    return lambda st: st.online and tuple(st.rgbw[:3]) == (r, g, b)
                if act == "temp":
                    kelvin = parse_temp(a or input(
                        "warm/neutral/cool or Kelvin: "))
                    await dc.async_set_cct(kelvin)
                    intended_on = True
                    return lambda st: st.online and abs(st.cct - kelvin) <= 150
                if act in EFFECTS:
                    nonlocal effect_task
                    mins = float(a) if a else None
                    effect_task = asyncio.ensure_future(
                        run_effect(dc, act, mins))
                    try:
                        await effect_task
                    except asyncio.CancelledError:
                        print("\n(effect stopped)")
                    finally:
                        effect_task = None
                    intended_on = act != "sunset"
                    return lambda st: True
                if act in ("work", "movie", "bedtime"):
                    await apply_scene(dc, act)
                    intended_on = True
                    _kind, _cct, pct = SCENES[act]
                    return lambda st: st.online and st.on and abs(
                        round(st.dimming * 100 / 255) - pct) <= 3
                return lambda st: st.online  # status

            try:
                predicate = await do()
            except (ValueError, EOFError) as exc:
                print("nope: %s" % exc)
                continue
            except KeyboardInterrupt:
                print()
                if action in EFFECTS:
                    print("(effect stopped)")
                    continue
                break
            except Exception as exc:
                # Transient 'Device offline' must not kill the menu:
                # reconnect once and retry the same action.
                print("hiccup: %s — reconnecting..." % exc)
                try:
                    await disconnect(session, client)
                    session, client, dc, device = await connect(cfg)
                    predicate = await do()
                except Exception as exc2:
                    print("still failing: %s" % exc2)
                    continue
            confirmed = await wait_for_status(dc, predicate)
            print(status_line(dc, device))
            if not confirmed and action != "status":
                print("(bulb hasn't confirmed that yet — status may lag; "
                      "press Enter to re-check)")
        return 0
    finally:
        await disconnect(session, client)


async def run_diag():
    """Try the login against each AiDot region and print status/code/msg
    only (never tokens/password). Diagnoses wrong-region vs wrong-password."""
    import aiohttp
    from aidot.client import AidotClient, rsa_password_encrypt
    from aidot.login_const import APP_ID, API_URL_TEMPLATE

    email = input("AiDot email [%s]: " % DEFAULT_EMAIL).strip() or DEFAULT_EMAIL
    password = getpass.getpass("AiDot password: ")
    # (country_code, country_name, region) — one probe per server region
    probes = [("US", "United States", "us"),
              ("GB", "United Kingdom", "eu"),
              ("JP", "Japan", "jp")]
    async with aiohttp.ClientSession() as session:
        probe_client = AidotClient(session, "US", email, password)
        terminal_id = await probe_client.get_terminal_id()
        for code, name, region in probes:
            url = API_URL_TEMPLATE.format(region=region) + \
                "/users/loginWithFreeVerification"
            data = {
                "countryKey": "region:%s" % name,
                "username": email,
                "password": rsa_password_encrypt(password),
                "terminalId": terminal_id,
                "webVersion": "0.5.0",
                "area": "Asia/Shanghai",
                "UTC": "UTC+8",
            }
            try:
                async with session.post(
                        url, headers={"Appid": APP_ID, "Terminal": "app"},
                        json=data) as resp:
                    body = await resp.json(content_type=None)
                    safe = {k: body.get(k) for k in
                            ("code", "msg", "message") if isinstance(body, dict)}
                    print("%s (%s): HTTP %s %s" % (code, region, resp.status, safe))
            except Exception as exc:
                print("%s (%s): %s" % (code, region, exc))
    print("code 560080 = user/password incorrect on that region.")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="ai-lights", description=__doc__)
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("setup", help="enter AiDot email/password once, verify bulb")
    sub.add_parser("diag", help="probe login across regions, print codes only")
    sub.add_parser("menu", help="interactive Lights menu")
    sub.add_parser("status")
    sub.add_parser("list")
    sub.add_parser("on")
    sub.add_parser("off")
    sub.add_parser("toggle")
    p = sub.add_parser("brightness"); p.add_argument("value", type=int)
    p = sub.add_parser("color"); p.add_argument("value")
    p = sub.add_parser("temp"); p.add_argument("value")
    p = sub.add_parser("scene"); p.add_argument("value", choices=sorted(SCENES))
    p = sub.add_parser("effect"); p.add_argument("value", choices=list(EFFECTS))
    p.add_argument("minutes", nargs="?", type=float)
    args = parser.parse_args(argv)

    try:
        if args.command == "setup":
            return asyncio.run(run_setup())
        if args.command == "diag":
            return asyncio.run(run_diag())
        cfg = load_config()
        if not cfg:
            print("not set up yet. run: ai-lights setup")
            return 1
        if args.command == "menu":
            return asyncio.run(run_menu(cfg))
        asyncio.run(run_command(cfg, args))
        return 0
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        name = type(exc).__name__
        if "UserOrPassIncorrect" in name or "AuthFailed" in name:
            print("AiDot login failed: email/password rejected. "
                  "Re-run: ai-lights setup")
        else:
            print("ai-lights failed: %s" % exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())

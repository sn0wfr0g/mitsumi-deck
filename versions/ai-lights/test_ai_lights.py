#!/usr/bin/env python3
"""Offline tests: fake aiohttp + aidot modules, no network, no bulb."""
import asyncio
import os
import sys
import tempfile
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

CALLS = []


class FakeStatus:
    online = True
    on = True
    dimming = 128
    cct = 4000
    rgbw = (255, 0, 0, 0)


class FakeInfo:
    name = "Desk A19"
    cct_min = 2700
    cct_max = 6500


class FakeDeviceClient:
    connect_and_login = True
    status = FakeStatus()
    info = FakeInfo()

    async def async_turn_on(self): CALLS.append(("on",))
    async def async_turn_off(self): CALLS.append(("off",))
    async def async_set_brightness(self, v): CALLS.append(("brightness", v))
    async def async_set_rgbw(self, v): CALLS.append(("rgbw", v))
    async def async_set_cct(self, v): CALLS.append(("cct", v))


class FakeClient:
    def __init__(self, session, country, email, password):
        CALLS.append(("client", country, email))
        self.dc = FakeDeviceClient()

    async def async_post_login(self): CALLS.append(("login",))

    async def async_get_all_device(self):
        return {"device_list": [
            {"id": "dev1", "name": "Desk A19", "type": "light",
             "modelId": "A19"},
            {"id": "cam1", "name": "Cam", "type": "camera"},
        ]}

    def get_device_client(self, device):
        CALLS.append(("get_dc", device["id"]))
        return self.dc

    async def async_close(self): CALLS.append(("close",))


class FakeSession:
    async def close(self): CALLS.append(("session_close",))


aiohttp = types.ModuleType("aiohttp")
aiohttp.ClientSession = FakeSession
sys.modules["aiohttp"] = aiohttp
aidot = types.ModuleType("aidot")
client_mod = types.ModuleType("aidot.client")
client_mod.AidotClient = FakeClient
sys.modules["aidot"] = aidot
sys.modules["aidot.client"] = client_mod

import ai_lights  # noqa: E402

CFG = {"email": "ayeohtea@gmail.com", "password": "x", "device_id": "dev1"}


class Args:
    def __init__(self, command, value=None):
        self.command = command
        self.value = value


class TestParse(unittest.TestCase):
    def test_colors(self):
        self.assertEqual(ai_lights.parse_color("purple"), (160, 0, 255))
        self.assertEqual(ai_lights.parse_color("#ff8000"), (255, 128, 0))
        self.assertEqual(ai_lights.parse_color("1 2 3"), (1, 2, 3))
        with self.assertRaises(ValueError):
            ai_lights.parse_color("chartreuse-ish")

    def test_temp(self):
        self.assertEqual(ai_lights.parse_temp("warm"), 2700)
        self.assertEqual(ai_lights.parse_temp("4500"), 4500)
        with self.assertRaises(ValueError):
            ai_lights.parse_temp("9000")


class TestCommands(unittest.TestCase):
    def setUp(self):
        CALLS.clear()
        FakeDeviceClient.status.on = True

    def run_cmd(self, command, value=None):
        asyncio.run(ai_lights.run_command(CFG, Args(command, value)))

    def test_on_off_toggle(self):
        self.run_cmd("off")
        self.assertIn(("off",), CALLS)
        CALLS.clear()
        self.run_cmd("toggle")  # status.on True -> off
        self.assertIn(("off",), CALLS)

    def test_brightness_maps_pct(self):
        self.run_cmd("brightness", 50)
        self.assertIn(("brightness", 128), CALLS)

    def test_color_and_temp_clamp(self):
        self.run_cmd("color", "blue")
        self.assertIn(("rgbw", (0, 80, 255, 0)), CALLS)
        CALLS.clear()
        self.run_cmd("temp", "7000")  # clamps to device max 6500
        self.assertIn(("cct", 6500), CALLS)

    def test_scene_movie(self):
        self.run_cmd("scene", "movie")
        self.assertIn(("on",), CALLS)
        self.assertIn(("cct", 2700), CALLS)
        self.assertIn(("brightness", 64), CALLS)

    def test_scene_blackout(self):
        self.run_cmd("scene", "blackout")
        self.assertIn(("off",), CALLS)
        self.assertNotIn(("on",), CALLS)


class TestConfig(unittest.TestCase):
    def test_roundtrip_perms(self):
        with tempfile.TemporaryDirectory() as td:
            ai_lights.CONFIG_DIR = os.path.join(td, "ai-lights")
            ai_lights.CONFIG_PATH = os.path.join(ai_lights.CONFIG_DIR,
                                                 "config.json")
            ai_lights.save_config({"email": "a@b.c", "password": "x"})
            self.assertEqual(ai_lights.load_config()["email"], "a@b.c")
            mode = os.stat(ai_lights.CONFIG_PATH).st_mode & 0o777
            self.assertEqual(mode, 0o600)


class TestSetupRetry(unittest.TestCase):
    def test_retries_until_login_works(self):
        import builtins
        attempts = {"n": 0}

        async def flaky_connect(cfg):
            attempts["n"] += 1
            if attempts["n"] < 3:
                raise RuntimeError("400 login")
            dc = FakeDeviceClient()
            return FakeSession(), FakeClient(None, "US", cfg["email"], "x"), \
                dc, {"id": "dev1", "name": "Desk A19"}

        orig_connect = ai_lights.connect
        orig_input = builtins.input
        orig_getpass = ai_lights.getpass.getpass
        ai_lights.connect = flaky_connect
        builtins.input = lambda prompt="": ""
        ai_lights.getpass.getpass = lambda prompt="": "secretpw"
        try:
            with tempfile.TemporaryDirectory() as td:
                ai_lights.CONFIG_DIR = os.path.join(td, "ai-lights")
                ai_lights.CONFIG_PATH = os.path.join(
                    ai_lights.CONFIG_DIR, "config.json")
                rc = asyncio.run(ai_lights.run_setup())
                self.assertEqual(rc, 0)
                self.assertEqual(attempts["n"], 3)
                self.assertEqual(
                    ai_lights.load_config()["device_id"], "dev1")
        finally:
            ai_lights.connect = orig_connect
            builtins.input = orig_input
            ai_lights.getpass.getpass = orig_getpass




class TestMenuParse(unittest.TestCase):
    def test_numbers_and_words(self):
        self.assertEqual(ai_lights.parse_menu_choice("1"), ("on", None))
        self.assertEqual(ai_lights.parse_menu_choice("color blue"),
                         ("color", "blue"))
        self.assertEqual(ai_lights.parse_menu_choice("blue"),
                         ("color", "blue"))
        self.assertEqual(ai_lights.parse_menu_choice(""), ("status", None))
        self.assertEqual(ai_lights.parse_menu_choice("party"),
                         ("party", None))
        self.assertEqual(ai_lights.parse_menu_choice("sunrise 10"),
                         ("sunrise", "10"))
        self.assertEqual(ai_lights.parse_menu_choice("colpr blue"),
                         (None, None))


class TestWaitForStatus(unittest.TestCase):
    def test_polls_until_confirmed(self):
        dc = FakeDeviceClient()
        dc.status = FakeStatus()
        dc.status.on = False
        flips = {"n": 0}
        orig_sleep = asyncio.sleep

        async def fake_sleep(_s):
            flips["n"] += 1
            if flips["n"] >= 2:
                dc.status.on = True
            await orig_sleep(0)

        # wait_for_status uses asyncio.sleep directly; patch module ref
        real = ai_lights.asyncio.sleep
        ai_lights.asyncio.sleep = fake_sleep
        try:
            ok = asyncio.run(ai_lights.wait_for_status(
                dc, lambda st: st.online and st.on, timeout=2))
        finally:
            ai_lights.asyncio.sleep = real
        self.assertTrue(ok)


class TestEffects(unittest.TestCase):
    def setUp(self):
        CALLS.clear()

    def test_party_cycles_until_interrupt(self):
        dc = FakeDeviceClient()
        sleeps = {"n": 0}

        async def fake_sleep(_s):
            sleeps["n"] += 1
            if sleeps["n"] >= 3:
                raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            asyncio.run(ai_lights.run_effect(dc, "party", sleep=fake_sleep))
        colors = [c for c in CALLS if c[0] == "rgbw"]
        self.assertGreaterEqual(len(colors), 3)
        self.assertEqual(len(set(colors)), len(colors))

    def test_sunrise_ramps_up(self):
        dc = FakeDeviceClient()

        async def fake_sleep(_s):
            pass

        asyncio.run(ai_lights.run_effect(dc, "sunrise", minutes=1,
                                         sleep=fake_sleep))
        levels = [c[1] for c in CALLS if c[0] == "brightness"]
        self.assertEqual(levels, sorted(levels))
        self.assertEqual(levels[-1], 255)

    def test_sunset_ends_off(self):
        dc = FakeDeviceClient()
        dc.status = FakeStatus()

        async def fake_sleep(_s):
            pass

        asyncio.run(ai_lights.run_effect(dc, "sunset", minutes=1,
                                         sleep=fake_sleep))
        self.assertEqual(CALLS[-1], ("off",))


class TestSmoothFades(unittest.TestCase):
    def test_fade_rgb_interpolates_in_small_steps(self):
        CALLS.clear()
        dc = FakeDeviceClient()
        sleeps = []
        async def fake_sleep(s):
            sleeps.append(s)
        end = asyncio.run(ai_lights._fade_rgb(
            dc, (255, 0, 0), (0, 0, 255), 2.4, fake_sleep))
        self.assertEqual(end, (0, 0, 255))
        rgbs = [c[1] for c in CALLS if c[0] == "rgbw"]
        self.assertGreaterEqual(len(rgbs), 12)
        self.assertEqual(rgbs[-1], (0, 0, 255, 0))
        # no channel jumps more than 40 in one step: smooth, not choppy
        prev = (255, 0, 0, 0)
        for rgb in rgbs:
            for a, b in zip(prev, rgb):
                self.assertLessEqual(abs(a - b), 40)
            prev = rgb

    def test_ease_endpoints(self):
        self.assertEqual(ai_lights._ease(0), 0)
        self.assertEqual(ai_lights._ease(1), 1)
        self.assertAlmostEqual(ai_lights._ease(0.5), 0.5)



class TestWeatherEffects(unittest.TestCase):
    def test_each_weather_effect_runs_and_stops(self):
        for name in ("storm", "bomb", "rain", "aurora", "ocean",
                     "campfire", "volcano", "eclipse", "dawn", "fog"):
            CALLS.clear()
            dc = FakeDeviceClient()
            ticks = {"n": 0}
            async def fake_sleep(s):
                ticks["n"] += 1
                if ticks["n"] > 60:
                    raise KeyboardInterrupt
            with self.assertRaises(KeyboardInterrupt):
                asyncio.run(ai_lights.run_effect(
                    dc, name, 0.01, sleep=fake_sleep))
            self.assertTrue(CALLS, name)

    def test_weather_words_parse(self):
        for word in ("storm", "lightning", "bomb", "rain", "aurora",
                     "ocean", "campfire", "volcano", "eclipse",
                     "dawn", "fog"):
            action, _arg = ai_lights.parse_menu_choice(word)
            self.assertIn(action, ai_lights.EFFECTS, word)



class TestMenuInterface(unittest.TestCase):
    def test_nudge_repeat_help_parse(self):
        self.assertEqual(ai_lights.parse_menu_choice("+"), ("nudge", "+"))
        self.assertEqual(ai_lights.parse_menu_choice("-"), ("nudge", "-"))
        self.assertEqual(ai_lights.parse_menu_choice("."), ("repeat", None))
        self.assertEqual(ai_lights.parse_menu_choice("?"), ("help", None))
        self.assertEqual(ai_lights.parse_menu_choice("help"), ("help", None))

    def test_menu_shows_weather_and_help(self):
        for word in ("storm", "bomb", "aurora", "fog", "repeat"):
            self.assertIn(word, ai_lights.MENU)


if __name__ == "__main__":
    unittest.main(verbosity=2)

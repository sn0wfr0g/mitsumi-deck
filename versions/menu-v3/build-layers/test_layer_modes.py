#!/usr/bin/env python3
"""Focused tests for layer_modes.py.txt.

Loads the real ai-menu, execs the layer into its namespace, then fakes
every probe and external command.  No network, no live services, no
sudo, no processes: all state lives in a temp directory.
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
MENU = os.path.join(os.path.dirname(HERE), "ai-menu")
LAYER = os.path.join(HERE, "layer_modes.py.txt")
MENU_SRC = open(MENU).read()
LAYER_SRC = open(LAYER).read()
MODELS = [
    {"rel": "rp/ModelA.gguf", "name": "ModelA.gguf", "ctx": 24576,
     "size_bytes": 1024 ** 3, "copies": []},
    {"rel": "chat/ModelB.gguf", "name": "ModelB.gguf", "ctx": 32768,
     "size_bytes": 2 * 1024 ** 3, "copies": ["old/ModelB.gguf"]},
]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        m = types.ModuleType("ai_menu_under_test")
        m.__file__ = MENU
        exec(compile(MENU_SRC, MENU, "exec"), m.__dict__)
        exec(compile(LAYER_SRC, LAYER, "exec"), m.__dict__)
        self.m = m
        m.ST = m.Style(plain=True)
        d = self.tmp.name
        for attr, name in [
                ("STATE", "current"), ("MODES_FILE", "modes.json"),
                ("PROFILES_FILE", "profiles.json"),
                ("NIGHT_STATE", "night-mode.json"),
                ("INHIBIT_STATE", "inhibit.pid"),
                ("DOCTOR_FILE", "last-doctor.txt"),
                ("DECK_STATE_FILE", "deck.json"),
                ("BLACK_BOX_FILE", "black-box.jsonl")]:
            setattr(m, attr, os.path.join(d, name))
        self.svc = {k: True for k in
                    ("kobold", "tavern", "kokoro", "innkeeper", "ollama")}
        self.running = "ModelA"
        self.vram = (1000, 12288, 11288)
        self.brightness = {"HDMI-A-3": 80, "HDMI-A-2": 90}
        self.sound = {"tool": "pactl", "sink": "bluez.real-sink",
                      "muted": False, "volume": "55%"}
        self.tz = "America/Los_Angeles"
        self.ups = {"ups.status": "OL", "battery.charge": "100"}
        self.inhibit_pid = None
        self.hogs = []
        self.steam_available = True
        self.events, self.asks, self.confirms = [], [], []
        self.ask_queue, self.confirm_queue = [], []
        self.service_fail, self.run_rc = set(), {}
        self.run_hook = self.capture_hook = None
        self.brightness_fail = False
        self.keep_awake_fail = False
        self.picker_result = None
        self.submenus = []
        self.write_state("rp/ModelA.gguf")

        m.leave_alt = lambda: None
        m.probe_all = lambda: {
            "kobold": (self.svc["kobold"],
                       self.running if self.svc["kobold"] else None),
            "tavern": self.svc["tavern"], "kokoro": self.svc["kokoro"],
            "innkeeper": self.svc["innkeeper"], "ollama": self.svc["ollama"],
            "vram": self.vram, "hog": None}
        m._kobold = lambda: (self.svc["kobold"],
                             self.running if self.svc["kobold"] else None)
        m.service_is_up = lambda key: self.svc[key]
        m.service_change = self.fake_service_change
        m.run = self.fake_run
        m.capture = self.fake_capture
        m.ask = self.fake_ask
        m.confirm = self.fake_confirm
        m._sound = lambda: dict(self.sound) if self.sound else None
        m._timezone = lambda: self.tz
        m._ups = lambda: dict(self.ups) if self.ups else None
        m._inhibit_pid = lambda: self.inhibit_pid
        m._hogs = lambda: list(self.hogs)
        m._brightness = lambda: (dict(self.brightness)
                                 if self.brightness is not None else None)
        m._tool_available = lambda name: self.steam_available
        m.get_models = lambda refresh=False: [dict(x) for x in MODELS]
        m.picker_select = lambda mode="pick": self.picker_result
        m.doctor_text = lambda: "--- MiTSUMi Doctor (read-only) ---\n--- end Doctor ---"
        m.free_the_card = lambda: self.events.append(("free_card",))
        self.real_submenu = m.submenu
        m.submenu = lambda title, items, intro=(): self.submenus.append(
            (title, list(items), intro))
        self.real_launch_steam = m._mode_launch_steam
        m._mode_launch_steam = lambda: (self.events.append(("steam",)),
                                    (True, "Steam launch asked"))[1]

        def set_keep_awake(on):
            self.events.append(("keep_awake", on))
            if self.keep_awake_fail:
                return False, "inhibitor exited at once"
            self.inhibit_pid = 4242 if on else None
            return True, "keep-awake %s" % ("on" if on else "off")
        m.set_keep_awake = set_keep_awake

        def set_brightness(values):
            self.events.append(("brightness", dict(values)))
            if not self.brightness_fail:
                self.brightness.update(values)
            return (not self.brightness_fail,
                    "brightness read back: %s" % (self.brightness,))
        m.set_brightness_map = set_brightness
        m.set_gpu_cap_confirmed = lambda w: (
            self.events.append(("gpu_cap", w)), (True, "GPU cap read back"))[1]

    # ---- fakes / helpers ----
    def fake_service_change(self, key, action):
        self.events.append(("service", key, action))
        if (key, action) in self.service_fail:
            return False, "%s probed wrong after %s" % (key, action)
        if key == "ollama" and action == "stop":
            return True, "Ollama unload asked; port up"
        self.svc[key] = action == "start"
        return True, "%s probed %s" % (key, "up" if self.svc[key] else "down")

    def fake_run(self, argv):
        self.events.append(("run", list(argv)))
        if self.run_hook:
            self.run_hook(argv)
        return self.run_rc.get(argv[0], 0)

    def fake_capture(self, argv, timeout=4, inp=None):
        self.events.append(("capture", list(argv)))
        if self.capture_hook:
            self.capture_hook(argv)
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")

    def fake_ask(self, prompt):
        self.asks.append(prompt)
        return self.ask_queue.pop(0) if self.ask_queue else ""

    def fake_confirm(self, prompt):
        self.confirms.append(prompt)
        return self.confirm_queue.pop(0) if self.confirm_queue else False

    def call(self, fn, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            result = fn(*args)
        return result, out.getvalue()

    def write_state(self, rel):
        with open(self.m.STATE, "w") as f:
            f.write(rel + "\n")

    def write_json(self, path, data):
        with open(path, "w") as f:
            json.dump(data, f)

    def write_modes(self, modes):
        self.write_json(self.m.MODES_FILE, {"version": 1, "modes": modes})

    def state(self, **kw):
        got = {"services": dict(self.svc), "running_model": self.running,
               "picked": "rp/ModelA.gguf", "vram": self.vram, "hogs": [],
               "brightness": dict(self.brightness), "keep_awake": False,
               "steam": True, "night_undo": None,
               "night_undo_corrupt": False}
        got.update(kw)
        return got

    def runs(self):
        return [e[1] for e in self.events if e[0] == "run"]


class Plans(Base):
    def test_unknown_mode_blocked(self):
        p = self.m.mode_plan("rm -rf", self.state())
        self.assertTrue(p["blocked"]); self.assertEqual(p["actions"], [])

    def test_play_plan_picked_mismatch_and_noops(self):
        p = self.m.mode_plan("play", self.state(running_model="Other"))
        self.assertEqual([a["argv"] for a in p["actions"]], [["ai-nike"]])
        self.assertTrue(any("not the running" in w for w in p["warnings"]))
        self.assertTrue(any("already up" in n for n in p["noops"]))

    def test_play_no_picked_warns_not_invents(self):
        p = self.m.mode_plan("play", self.state(picked=""))
        self.assertTrue(any("No picked" in w for w in p["warnings"]))

    def test_bedtime_default_keep_awake_then_own_menu(self):
        p = self.m.mode_plan("bedtime", self.state())
        self.assertEqual([a["kind"] for a in p["actions"]],
                         ["keep_awake", "run"])
        self.assertIn("own menu", p["steps"][1])

    def test_bedtime_config_off_leaves_keep_awake_alone(self):
        st = self.state(keep_awake=True,
                        config={"modes": {"bedtime": {"keep_awake": False}}})
        p = self.m.mode_plan("bedtime", st)
        self.assertEqual([a["kind"] for a in p["actions"]], ["run"])
        self.assertTrue(any("left exactly" in n for n in p["noops"]))

    def test_bedtime_already_awake_noop(self):
        p = self.m.mode_plan("bedtime", self.state(keep_awake=True))
        self.assertTrue(any("already on" in n for n in p["noops"]))

    def test_forge_kobold_up_explicit_choice_vram_ollama(self):
        svc = dict(self.svc, ollama=False)
        p = self.m.mode_plan("forge", self.state(
            services=svc, vram=(11000, 12288, 1288),
            hogs=[(99, "koboldcpp", 9000)]))
        self.assertIn("Ask explicitly", p["steps"][0])
        self.assertTrue(any("never stopped silently" in w for w in p["warnings"]))
        self.assertTrue(any("Ollama probed down" in w for w in p["warnings"]))
        self.assertTrue(any("1,288 MiB" in w for w in p["warnings"]))

    def test_forge_kobold_down_clean(self):
        p = self.m.mode_plan("forge", self.state(
            services=dict(self.svc, kobold=False), running_model=None))
        self.assertEqual(p["steps"], ["Launch ai-makecard"])

    def test_game_order_stops_unload_free_steam(self):
        p = self.m.mode_plan("game", self.state())
        self.assertEqual([a["kind"] for a in p["actions"]],
                         ["service"] * 5 + ["free_card", "steam"])
        self.assertTrue(any("Unload Ollama" in s for s in p["steps"]))
        self.assertTrue(any("gpu_cap_watts=null" in n for n in p["noops"]))

    def test_game_configured_cap_and_opt_outs(self):
        st = self.state(config={"modes": {"game": {
            "launch_steam": False, "free_card": False, "gpu_cap_watts": 130}}})
        p = self.m.mode_plan("game", st)
        self.assertEqual(p["actions"][-1]["kind"], "gpu_cap")
        self.assertTrue(any("separate sudo confirm" in s for s in p["steps"]))

    def test_game_steam_missing_and_down_noops(self):
        svc = {k: False for k in self.svc}
        p = self.m.mode_plan("game", self.state(services=svc, steam=False))
        self.assertTrue(any("Steam not found" in w for w in p["warnings"]))
        self.assertEqual(len([n for n in p["noops"] if "already down" in n]), 5)

    def test_config_cannot_inject_commands_or_bad_values(self):
        st = self.state(config={"modes": {
            "play": {"command": "evil; rm -rf ~"},
            "game": {"gpu_cap_watts": "130; evil", "launch_steam": "yes"},
            "blackout": {"brightness": -5}}})
        self.assertEqual(self.m.mode_plan("play", st)["actions"][0]["argv"],
                         ["ai-nike"])
        p = self.m.mode_plan("game", st)
        self.assertNotIn("gpu_cap", [a["kind"] for a in p["actions"]])
        self.assertTrue(p["warnings"])

    def test_work_default_status_only(self):
        p = self.m.mode_plan("work", self.state(
            services={k: False for k in self.svc}))
        self.assertEqual([a["kind"] for a in p["actions"]], ["status"])
        self.assertTrue(any("status-only" in n for n in p["noops"]))

    def test_work_configured_services_and_keep_awake(self):
        st = self.state(services=dict(self.svc, kokoro=False),
                        config={"modes": {"work": {
                            "services": ["kokoro", "tavern"],
                            "keep_awake": True}}})
        p = self.m.mode_plan("work", st)
        self.assertEqual([a["kind"] for a in p["actions"]],
                         ["status", "service", "keep_awake"])
        self.assertTrue(any("SillyTavern already up" in n for n in p["noops"]))

    def test_work_ollama_config_refused(self):
        st = self.state(config={"modes": {"work": {"services": ["ollama"]}}})
        p = self.m.mode_plan("work", st)
        self.assertEqual([a["kind"] for a in p["actions"]], ["status"])
        self.assertTrue(any("unstartable" in w for w in p["warnings"]))

    def test_blackout_brightness_only_with_undo(self):
        p = self.m.mode_plan("blackout", self.state())
        self.assertIn("Save brightness", p["steps"][0])
        self.assertTrue(any("Do Not Disturb, DPMS" in n for n in p["noops"]))
        self.assertEqual([a["kind"] for a in p["actions"]], ["blackout"])

    def test_blackout_unreported_blocked(self):
        p = self.m.mode_plan("blackout", self.state(brightness=None))
        self.assertTrue(p["blocked"]); self.assertEqual(p["actions"], [])

    def test_blackout_corrupt_undo_blocked(self):
        p = self.m.mode_plan("blackout",
                             self.state(night_undo_corrupt=True))
        self.assertTrue(p["blocked"])

    def test_blackout_existing_undo_kept(self):
        p = self.m.mode_plan("blackout",
                             self.state(night_undo={"HDMI-A-3": 80}))
        self.assertTrue(any("Existing undo" in n for n in p["noops"]))

    def test_blackout_already_dark_no_invented_undo(self):
        p = self.m.mode_plan("blackout", self.state(
            brightness={"HDMI-A-3": 0, "HDMI-A-2": 0}))
        self.assertEqual(p["actions"], [])

    def test_corrupt_modes_file_defaults_and_untouched(self):
        open(self.m.MODES_FILE, "w").write("{broken")
        p = self.m.mode_plan("work", self.state())
        self.assertTrue(any("corrupt" in w for w in p["warnings"]))
        self.assertEqual(open(self.m.MODES_FILE).read(), "{broken")

    def test_bad_section_warns_once(self):
        st = self.state(config={"modes": {"game": "nope"}})
        p = self.m.mode_plan("game", st)
        self.assertEqual(len([w for w in p["warnings"]
                              if "game config" in w]), 1)

    def test_plan_is_side_effect_free(self):
        for name in self.m._MODE_ORDER:
            self.m.mode_plan(name, self.state())
        self.assertEqual(self.events, [])
        self.assertFalse(os.path.exists(self.m.NIGHT_STATE))


class RunModes(Base):
    def test_cancel_is_enter_no_and_changes_nothing(self):
        ok, out = self.call(self.m.run_mode, "game")
        self.assertFalse(ok); self.assertEqual(self.events, [])
        self.assertIn("PLAN FIRST", out)

    def test_play_success_records(self):
        self.confirm_queue = [True]
        ok, _ = self.call(self.m.run_mode, "play")
        self.assertTrue(ok); self.assertEqual(self.runs(), [["ai-nike"]])
        deck = self.m.load_deck_state()
        self.assertEqual((deck["last_mode"], deck["last_mode_ok"]),
                         ("play", True))
        self.assertTrue(os.path.exists(self.m.BLACK_BOX_FILE))

    def test_play_failure_honest_partial(self):
        self.confirm_queue, self.run_rc = [True], {"ai-nike": 3}
        ok, out = self.call(self.m.run_mode, "play")
        self.assertFalse(ok); self.assertIn("Partial", out)
        self.assertFalse(self.m.load_deck_state()["last_mode_ok"])

    def test_bedtime_order(self):
        self.confirm_queue = [True]
        ok, _ = self.call(self.m.run_mode, "bedtime")
        self.assertTrue(ok)
        self.assertEqual(self.events[:2],
                         [("keep_awake", True), ("run", ["ai-bedtime"])])

    def test_bedtime_keep_awake_failure_partial_but_launches(self):
        self.confirm_queue, self.keep_awake_fail = [True], True
        ok, _ = self.call(self.m.run_mode, "bedtime")
        self.assertFalse(ok); self.assertEqual(self.runs(), [["ai-bedtime"]])

    def test_forge_enter_cancels(self):
        self.confirm_queue, self.ask_queue = [True], [""]
        ok, _ = self.call(self.m.run_mode, "forge")
        self.assertFalse(ok); self.assertEqual(self.runs(), [])
        self.assertTrue(self.svc["kobold"])

    def test_forge_stop_first_separate_confirm(self):
        self.confirm_queue, self.ask_queue = [True, True], ["1"]
        ok, _ = self.call(self.m.run_mode, "forge")
        self.assertTrue(ok); self.assertFalse(self.svc["kobold"])
        self.assertEqual(self.runs(), [["ai-makecard"]])
        self.assertIn("Stop KoboldCpp now?", self.confirms[1])

    def test_forge_stop_declined(self):
        self.confirm_queue, self.ask_queue = [True, False], ["1"]
        ok, _ = self.call(self.m.run_mode, "forge")
        self.assertFalse(ok); self.assertEqual(self.runs(), [])

    def test_forge_stop_failure_never_launches(self):
        self.confirm_queue, self.ask_queue = [True, True], ["1"]
        self.service_fail = {("kobold", "stop")}
        ok, _ = self.call(self.m.run_mode, "forge")
        self.assertFalse(ok); self.assertEqual(self.runs(), [])

    def test_forge_anyway_is_explicit(self):
        self.confirm_queue, self.ask_queue = [True], ["2"]
        ok, _ = self.call(self.m.run_mode, "forge")
        self.assertTrue(ok); self.assertTrue(self.svc["kobold"])

    def test_game_success_and_stop_expected(self):
        self.confirm_queue = [True]
        ok, out = self.call(self.m.run_mode, "game")
        self.assertTrue(ok)
        self.assertIn(("free_card",), self.events)
        self.assertIn(("steam",), self.events)
        self.assertEqual(self.m.load_deck_state()["stop_expected"],
                         list(self.m._MODE_STARTABLE))
        self.assertIn("Probed now", out)

    def test_game_partial_continues_safely(self):
        self.confirm_queue = [True]
        self.service_fail = {("kokoro", "stop")}
        ok, out = self.call(self.m.run_mode, "game")
        self.assertFalse(ok); self.assertIn("Partial", out)
        self.assertIn(("steam",), self.events)

    def test_game_configured_gpu_cap_only(self):
        self.write_modes({"game": {"gpu_cap_watts": 130}})
        self.confirm_queue = [True]
        self.call(self.m.run_mode, "game")
        self.assertIn(("gpu_cap", 130), self.events)

    def test_work_default_starts_nothing(self):
        self.svc = {k: False for k in self.svc}
        self.confirm_queue = [True]
        ok, _ = self.call(self.m.run_mode, "work")
        self.assertTrue(ok)
        self.assertEqual([e for e in self.events if e[0] == "service"], [])

    def test_work_configured_start_clears_expected(self):
        self.svc["kokoro"] = False
        self.m.update_deck_state(stop_expected=["kokoro", "tavern"])
        self.write_modes({"work": {"services": ["kokoro"]}})
        self.confirm_queue = [True]
        ok, _ = self.call(self.m.run_mode, "work")
        self.assertTrue(ok); self.assertTrue(self.svc["kokoro"])
        self.assertEqual(self.m.load_deck_state()["stop_expected"], ["tavern"])

    def test_blackout_saves_undo_and_verifies(self):
        self.confirm_queue = [True]
        ok, _ = self.call(self.m.run_mode, "blackout")
        self.assertTrue(ok)
        self.assertEqual(json.load(open(self.m.NIGHT_STATE)),
                         {"HDMI-A-3": 80, "HDMI-A-2": 90})
        self.assertEqual(set(self.brightness.values()), {0})

    def test_blackout_never_overwrites_original_undo(self):
        self.write_json(self.m.NIGHT_STATE, {"HDMI-A-3": 100, "HDMI-A-2": 100})
        self.brightness = {"HDMI-A-3": 30, "HDMI-A-2": 30}
        self.confirm_queue = [True]
        self.call(self.m.run_mode, "blackout")
        self.assertEqual(json.load(open(self.m.NIGHT_STATE))["HDMI-A-3"], 100)

    def test_blackout_unverified_keeps_undo(self):
        self.confirm_queue, self.brightness_fail = [True], True
        ok, _ = self.call(self.m.run_mode, "blackout")
        self.assertFalse(ok); self.assertTrue(os.path.exists(self.m.NIGHT_STATE))

    def test_blackout_blocked_asks_nothing(self):
        self.brightness = None
        ok, _ = self.call(self.m.run_mode, "blackout")
        self.assertFalse(ok); self.assertEqual(self.confirms, [])

    def test_undo_blackout_success(self):
        self.write_json(self.m.NIGHT_STATE, {"HDMI-A-3": 80, "HDMI-A-2": 90})
        self.brightness = {"HDMI-A-3": 0, "HDMI-A-2": 0}
        self.confirm_queue = [True]
        ok, _ = self.call(self.m._undo_blackout)
        self.assertTrue(ok); self.assertFalse(os.path.exists(self.m.NIGHT_STATE))

    def test_undo_blackout_cancel_and_corrupt(self):
        self.write_json(self.m.NIGHT_STATE, {"HDMI-A-3": 80})
        ok, _ = self.call(self.m._undo_blackout)
        self.assertFalse(ok); self.assertTrue(os.path.exists(self.m.NIGHT_STATE))
        open(self.m.NIGHT_STATE, "w").write("junk")
        ok, _ = self.call(self.m._undo_blackout)
        self.assertFalse(ok); self.assertEqual(open(self.m.NIGHT_STATE).read(), "junk")

    def test_undo_failure_keeps_file(self):
        self.write_json(self.m.NIGHT_STATE, {"HDMI-A-3": 80})
        self.brightness = {"HDMI-A-3": 0, "HDMI-A-2": 0}
        self.confirm_queue, self.brightness_fail = [True], True
        ok, _ = self.call(self.m._undo_blackout)
        self.assertFalse(ok); self.assertTrue(os.path.exists(self.m.NIGHT_STATE))

    def test_config_screen_write_and_decline(self):
        ok, out = self.call(self.m._modes_config_screen)
        self.assertIn("work", out); self.assertFalse(os.path.exists(self.m.MODES_FILE))
        self.confirm_queue = [True]
        self.call(self.m._modes_config_screen)
        self.assertEqual(json.load(open(self.m.MODES_FILE))["modes"]["work"]
                         ["services"], [])

    def test_config_corrupt_replaced_only_on_confirm(self):
        open(self.m.MODES_FILE, "w").write("{x")
        self.call(self.m._modes_config_screen)
        self.assertEqual(open(self.m.MODES_FILE).read(), "{x")
        self.confirm_queue = [True]
        self.call(self.m._modes_config_screen)
        self.assertIn("modes", json.load(open(self.m.MODES_FILE)))

    def test_modes_menu_discoverable_and_bound(self):
        self.m.modes_menu()
        title, items, _intro = self.submenus[0]
        self.assertEqual([i[0] for i in items[:6]],
                         ["Play", "Bedtime", "Forge", "Game", "Work", "Blackout"])
        seen = []
        self.m.run_mode = lambda n: seen.append(n)
        # Lambdas captured the global by name, so rebinding proves binding.
        items[3][2](); items[0][2]()
        self.assertEqual(seen, ["game", "play"])

    def test_steam_detached_argv_no_shell(self):
        calls = []
        real = self.m.subprocess.Popen
        self.m.subprocess.Popen = lambda argv, **kw: calls.append((argv, kw))
        try:
            ok, detail = self.real_launch_steam()
        finally:
            self.m.subprocess.Popen = real
        self.assertTrue(ok)
        self.assertEqual(calls[0][0], [self.m.STEAM_BIN])
        self.assertNotIn("shell", calls[0][1])
        self.assertIn("not verified", detail)

    def test_steam_missing_helper(self):
        self.steam_available = False
        self.assertFalse(self.real_launch_steam()[0])


class Doctor(Base):
    def test_clean_has_no_findings(self):
        self.assertEqual(self.m.doctor_findings(), [])

    def test_structured_muted_timezone_ups_stale(self):
        self.sound["muted"], self.tz, self.ups = True, "America/Chicago", None
        open(self.m.INHIBIT_STATE, "w").write("999999\n")
        got = self.m.doctor_findings()
        self.assertEqual([f["repair"] for f in got],
                         ["unmute", "timezone", "nut-restart", "stale-keep-awake"])
        for f in got:
            self.assertEqual(set(f), {"severity", "title", "evidence", "repair"})

    def test_down_services_and_ollama_no_launcher(self):
        self.svc = {k: False for k in self.svc}
        got = self.m.doctor_findings()
        self.assertEqual([f["repair"] for f in got],
                         ["start-kobold", "start-tavern", "start-kokoro",
                          "start-innkeeper", None])

    def test_kobold_down_without_picked_no_repair(self):
        self.svc["kobold"] = False; os.remove(self.m.STATE)
        got = self.m.doctor_findings()
        self.assertEqual(got[0]["repair"], None)

    def test_expected_down_skipped_kokoro_survivor_evidenced(self):
        self.svc.update(kobold=False, tavern=False, innkeeper=False)
        self.m.update_deck_state(last_mode="game",
                                 stop_expected=list(self.m._MODE_STARTABLE))
        got = self.m.doctor_findings()
        self.assertEqual([f["repair"] for f in got], ["stop-kokoro"])
        self.assertIn("stop_expected", got[0]["evidence"])

    def test_kokoro_up_without_evidence_is_not_survivor(self):
        self.assertEqual(self.m.doctor_findings(), [])

    def test_mismatch_and_hog_have_no_auto_repair(self):
        self.running = "Other"
        self.assertIsNone(self.m.doctor_findings()[0]["repair"])
        self.svc["kobold"] = False
        self.vram, self.hogs = (11000, 12288, 1288), [(7, "game", 9000)]
        got = [f for f in self.m.doctor_findings() if "GPU mostly" in f["title"]]
        self.assertEqual(got[0]["repair"], None)

    def test_ups_battery_and_unreadable_states_no_repair(self):
        self.ups = {"ups.status": "OB LB", "battery.charge": "20"}
        self.sound, self.tz = None, None
        got = self.m.doctor_findings()
        self.assertEqual([f["repair"] for f in got], [None, None, None])

    def test_fix_report_first_saved_then_unmute_reverified(self):
        self.sound["muted"] = True
        self.capture_hook = lambda argv: self.sound.update(muted=False)
        self.ask_queue, self.confirm_queue = ["1", ""], [True]
        ok, out = self.call(self.m.doctor_fix)
        self.assertTrue(ok)
        self.assertLess(out.index("MiTSUMi Doctor"), out.index("FIX IT"))
        self.assertIn("Doctor", open(self.m.DOCTOR_FILE).read())
        self.assertIn("@DEFAULT_SINK@", self.events[0][1])
        self.assertIn("Re-probed", out)

    def test_fix_enter_and_declined_confirm(self):
        self.sound["muted"] = True
        self.call(self.m.doctor_fix)
        self.assertEqual(self.events, [])
        self.ask_queue, self.confirm_queue = ["1", ""], [False]
        self.call(self.m.doctor_fix)
        self.assertEqual(self.events, [])

    def test_fix_nut_sudo_argv_and_verify(self):
        self.ups = None
        self.run_hook = lambda argv: setattr(
            self, "ups", {"ups.status": "OL", "battery.charge": "100"})
        self.ask_queue, self.confirm_queue = ["1", ""], [True]
        ok, _ = self.call(self.m.doctor_fix)
        self.assertTrue(ok)
        self.assertEqual(self.runs()[0][1:], [self.m.SYSTEMCTL, "restart",
                         "nut-driver@cyberpower.service", "nut-server.service"])

    def test_fix_timezone_sudo_argv(self):
        self.tz = "America/Chicago"
        self.run_hook = lambda argv: setattr(self, "tz", "America/Los_Angeles")
        self.ask_queue, self.confirm_queue = ["1", ""], [True]
        self.assertTrue(self.call(self.m.doctor_fix)[0])
        self.assertEqual(self.runs()[0][-1], "America/Los_Angeles")

    def test_fix_stale_keep_awake(self):
        open(self.m.INHIBIT_STATE, "w").write("999999\n")
        self.ask_queue, self.confirm_queue = ["1", ""], [True]
        self.assertTrue(self.call(self.m.doctor_fix)[0])
        self.assertFalse(os.path.exists(self.m.INHIBIT_STATE))

    def test_fix_start_and_stop_services(self):
        self.svc["kokoro"] = False
        self.ask_queue, self.confirm_queue = ["1", ""], [True]
        self.assertTrue(self.call(self.m.doctor_fix)[0])
        self.assertTrue(self.svc["kokoro"])
        self.m.update_deck_state(stop_expected=["kokoro"])
        self.ask_queue, self.confirm_queue = ["1", ""], [True]
        self.assertTrue(self.call(self.m.doctor_fix)[0])
        self.assertFalse(self.svc["kokoro"])

    def test_fix_unverified_is_not_claimed(self):
        self.svc["kokoro"] = False
        self.m.service_change = lambda k, a: (True, "said ok")
        self.ask_queue, self.confirm_queue = ["1", ""], [True]
        ok, out = self.call(self.m.doctor_fix)
        self.assertFalse(ok); self.assertIn("Not verified", out)

    def test_unknown_repair_refused(self):
        self.assertFalse(self.m._doctor_do_repair("kill-easyeffects")[0])
        self.assertFalse(self.m._doctor_do_repair("start-ollama")[0])
        self.assertEqual(self.events, [])

    def test_no_safe_repair_changes_nothing(self):
        self.running = "Other"
        ok, out = self.call(self.m.doctor_fix)
        self.assertTrue(ok); self.assertIn("No safe", out)
        self.assertEqual(self.events, [])


class Profiles(Base):
    def save_profile(self, name, **fields):
        profiles = self.m.load_profiles()
        profiles[name].update(fields)
        self.assertTrue(self.m._save_profiles(profiles))

    def test_seeds_only_known_voice(self):
        p = self.m.load_profiles()
        self.assertEqual(list(p), ["MiTSUMi", "Wren", "June", "Stheno"])
        self.assertEqual(p["MiTSUMi"]["voice"], "af_heart")
        for name in ("Wren", "June", "Stheno"):
            self.assertEqual((p[name]["model"], p[name]["voice"],
                              p[name]["launch"]), (None, None, "none"))

    def test_corrupt_degrades_and_save_refused(self):
        open(self.m.PROFILES_FILE, "w").write("{bad")
        self.assertIn("MiTSUMi", self.m.load_profiles())
        ok, _ = self.call(self.m._save_profiles, self.m.load_profiles())
        self.assertFalse(ok)
        self.assertEqual(open(self.m.PROFILES_FILE).read(), "{bad")

    def test_unknown_fields_preserved(self):
        self.write_json(self.m.PROFILES_FILE, {
            "version": 1, "future_top": {"x": 1}, "profiles": {
                "Wren": {"voice": "v", "future_field": [1, 2]}}})
        profiles = self.m.load_profiles()
        profiles["Wren"]["launch"] = "ai-nike"
        self.assertTrue(self.m._save_profiles(profiles))
        raw = json.load(open(self.m.PROFILES_FILE))
        self.assertEqual(raw["future_top"], {"x": 1})
        self.assertEqual(raw["profiles"]["Wren"]["future_field"], [1, 2])

    def test_evil_fields_normalized(self):
        self.write_json(self.m.PROFILES_FILE, {"profiles": {"Wren": {
            "launch": "evil; rm", "services": ["kokoro", "evil"],
            "context": "huge", "model": 42}}})
        p = self.m.load_profiles()["Wren"]
        self.assertEqual((p["launch"], p["services"], p["context"], p["model"]),
                         ("none", [], None, None))

    def test_add_custom_and_duplicates(self):
        self.ask_queue = ["Nova"]
        self.assertTrue(self.call(self.m._add_profile)[0])
        self.assertIn("Nova", self.m.load_profiles())
        self.ask_queue = ["nova"]
        self.assertFalse(self.call(self.m._add_profile)[0])
        self.ask_queue = ["bad\x01name"]
        self.assertFalse(self.call(self.m._add_profile)[0])

    def test_configure_from_picked(self):
        self.ask_queue = ["1", "b"]
        self.call(self.m._configure_profile, "Wren")
        self.assertEqual(self.m.load_profiles()["Wren"]["model"],
                         "rp/ModelA.gguf")

    def test_configure_from_loaded_unambiguous(self):
        self.running = "ModelB"
        self.ask_queue = ["2", "b"]
        self.call(self.m._configure_profile, "June")
        self.assertEqual(self.m.load_profiles()["June"]["model"],
                         "chat/ModelB.gguf")

    def test_configure_loaded_missing_not_guessed(self):
        self.running = "Ghost"
        self.ask_queue = ["2", "b"]
        _ok, out = self.call(self.m._configure_profile, "June")
        self.assertIsNone(self.m.load_profiles()["June"]["model"])
        self.assertIn("not guessed", out)

    def test_configure_picker_voice_launch_services_context(self):
        self.picker_result = dict(MODELS[1])
        self.ask_queue = ["3", "4", "af_bella", "5", "2", "6",
                          "kokoro, tavern", "7", "16384", "b"]
        self.call(self.m._configure_profile, "Stheno")
        p = self.m.load_profiles()["Stheno"]
        self.assertEqual((p["model"], p["voice"], p["launch"],
                          p["services"], p["context"]),
                         ("chat/ModelB.gguf", "af_bella", "ai-bedtime",
                          ["kokoro", "tavern"], 16384))

    def test_configure_invalid_values_kept(self):
        self.ask_queue = ["6", "ollama", "7", "12", "5", "9", "b"]
        self.call(self.m._configure_profile, "Wren")
        p = self.m.load_profiles()["Wren"]
        self.assertEqual((p["services"], p["context"], p["launch"]),
                         ([], None, "none"))

    def test_launch_unconfigured(self):
        ok, out = self.call(self.m.launch_profile, "Wren")
        self.assertFalse(ok); self.assertIn("Unconfigured", out)
        self.assertEqual(self.confirms, [])

    def test_launch_mitsumi_voice_is_label_only(self):
        self.confirm_queue = [True]
        ok, out = self.call(self.m.launch_profile, "MiTSUMi")
        self.assertTrue(ok); self.assertEqual(self.runs(), [["ai-nike"]])
        self.assertIn("not sent anywhere", out)

    def test_launch_cancel(self):
        ok, _ = self.call(self.m.launch_profile, "MiTSUMi")
        self.assertFalse(ok); self.assertEqual(self.events, [])

    def test_launch_switch_services_target_order(self):
        self.svc["kokoro"] = False
        self.save_profile("Wren", model="chat/ModelB.gguf", voice="v",
                          context=16384, launch="ai-nike",
                          services=["kokoro"])
        self.confirm_queue = [True, True]
        ok, _ = self.call(self.m.launch_profile, "Wren")
        self.assertTrue(ok)
        self.assertEqual(self.m.picked_rel(), "chat/ModelB.gguf")
        self.assertEqual(self.events, [("service", "kokoro", "start"),
                                       ("run", ["ai-nike"])])
        self.assertEqual(self.m.load_deck_state()["last_profile"], "Wren")

    def test_launch_switch_declined_changes_nothing(self):
        self.save_profile("Wren", model="chat/ModelB.gguf",
                          launch="ai-nike", services=["kokoro"])
        self.confirm_queue = [True, False]
        ok, _ = self.call(self.m.launch_profile, "Wren")
        self.assertFalse(ok)
        self.assertEqual(self.m.picked_rel(), "rp/ModelA.gguf")
        self.assertEqual(self.events, [])

    def test_launch_stale_or_traversal_model_blocked(self):
        self.save_profile("Wren", model="../../etc/passwd", launch="ai-nike")
        ok, out = self.call(self.m.launch_profile, "Wren")
        self.assertFalse(ok); self.assertIn("not in ai-load", out)
        self.assertEqual(self.m.picked_rel(), "rp/ModelA.gguf")

    def test_launch_same_model_no_extra_confirm(self):
        self.save_profile("Wren", model="rp/ModelA.gguf", launch="none",
                          services=["kokoro"])
        self.confirm_queue = [True]
        self.assertTrue(self.call(self.m.launch_profile, "Wren")[0])
        self.assertEqual(len(self.confirms), 1)

    def test_launch_partial_service_honest(self):
        self.svc["kokoro"] = False
        self.service_fail = {("kokoro", "start")}
        self.save_profile("Wren", launch="ai-nike", services=["kokoro"])
        self.confirm_queue = [True]
        ok, out = self.call(self.m.launch_profile, "Wren")
        self.assertFalse(ok); self.assertIn("Partial", out)
        self.assertEqual(self.runs(), [["ai-nike"]])

    def test_unknown_profile(self):
        self.assertFalse(self.call(self.m.launch_profile, "Nobody")[0])

    def test_profiles_menu_and_limits(self):
        self.m.profiles_menu()
        self.assertEqual(self.submenus[0][0], "Character / session profiles")
        self.assertEqual(len(self.submenus[0][1]), 4)
        _ok, out = self.call(self.m._show_profiles)
        self.assertIn("cannot be cleanly selected", out)
        self.assertIn("ai-load decides", out)

    def test_write_picked_rejects_controls(self):
        self.assertFalse(self.m._profile_write_picked("a.gguf\nevil"))
        self.assertEqual(self.m.picked_rel(), "rp/ModelA.gguf")

    def test_context_and_voice_never_in_argv(self):
        self.save_profile("Wren", model="rp/ModelA.gguf", voice="secret-voice",
                          context=16384, launch="ai-bedtime")
        self.confirm_queue = [True]
        self.call(self.m.launch_profile, "Wren")
        self.assertEqual(self.runs(), [["ai-bedtime"]])


class SmokeAndHostile(Base):
    def test_real_submenu_entry_and_exit(self):
        self.m.submenu = self.real_submenu
        for fn, needle in [(self.m.modes_menu, "Blackout"),
                           (self.m.profiles_menu, "Add custom")]:
            self.ask_queue = ["b"]
            _ok, out = self.call(fn)
            self.assertIn(needle, out)
        self.assertEqual(self.events, [])

    def test_corrupt_deck_types_do_not_invent_survivor(self):
        self.write_json(self.m.DECK_STATE_FILE,
                        {"stop_expected": "kokoro", "last_mode": 42})
        self.assertEqual(self.m.doctor_findings(), [])
        self.write_json(self.m.DECK_STATE_FILE,
                        {"stop_expected": ["kokoro", "evil", 3]})
        self.assertEqual([f["repair"] for f in self.m.doctor_findings()],
                         ["stop-kokoro"])

    def test_ansi_and_controls_in_profiles_stripped(self):
        self.write_json(self.m.PROFILES_FILE, {"profiles": {
            "Bad\x1b[31mName": {"launch": "ai-nike"},
            "Wren": {"voice": "\x1b[31mred", "model": "a\n.gguf"}}})
        p = self.m.load_profiles()
        self.assertEqual(list(p), ["MiTSUMi", "Wren", "June", "Stheno"])
        self.assertEqual((p["Wren"]["voice"], p["Wren"]["model"]), (None, None))

    def test_game_plan_names_broad_tavern_pattern(self):
        p = self.m.mode_plan("game", self.state())
        self.assertTrue(any("node server.js" in w for w in p["warnings"]))

    def test_profile_switch_warns_running_model_unchanged(self):
        profiles = self.m.load_profiles()
        profiles["Wren"].update(model="chat/ModelB.gguf", launch="none",
                                services=["kokoro"])
        self.m._save_profiles(profiles)
        _ok, out = self.call(self.m.launch_profile, "Wren")  # Enter cancels
        self.assertIn("does not switch the running model", out)

    def test_malformed_injected_state_degrades(self):
        p = self.m.mode_plan("forge", {"services": "x", "vram": "lots",
                                       "hogs": ["x", 3], "picked": None})
        self.assertEqual(p["actions"][0]["kind"], "forge")
        self.assertIsNone(p["state"]["vram"])

    def test_no_forbidden_routes_in_layer(self):
        for needle in ("shell=True", "os.system", "AiDot", "easyeffects",
                       "whisper", "ai-import", "dpms force"):
            self.assertNotIn(needle.lower(),
                             LAYER_SRC.lower().replace(
                                 "easyeffects is\n    never killed", "")
                             .replace("converts whisper .bin", ""))


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    count = suite.countTestCases()
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    print("%d tests, %d failures, %d errors"
          % (count, len(result.failures), len(result.errors)))
    sys.exit(0 if result.wasSuccessful() else 1)

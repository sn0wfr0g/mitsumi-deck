#!/usr/bin/env python3
"""Focused, mocked tests for layer_ux.py.txt.

Loads the real ai-menu core, execs the UX layer into the same namespace
(exactly how the parent will insert it), stubs sibling layers and every
live edge (probes, subprocess runners, services, picker), and runs in
a temp HOME.  Nothing live is touched.
"""
import contextlib
import io
import json
import os
import re
import stat
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
CORE = os.path.join(HERE, "..", "ai-menu")
LAYER = os.path.join(HERE, "layer_ux.py.txt")

ROC = {"rel": "rp/Rocinante-12B-Q5.gguf", "name": "Rocinante-12B-Q5.gguf",
       "ctx": 24576, "size_bytes": 8 * 1024**3,
       "copies": ["llm/Rocinante-12B-Q5.gguf"]}
STH = {"rel": "chat/Stheno-8B-Q5.gguf", "name": "Stheno-8B-Q5.gguf",
       "ctx": 32768, "size_bytes": 6 * 1024**3, "copies": []}
QWEN = {"rel": "instruct/qwen3-14b-abliterated.gguf",
        "name": "qwen3-14b-abliterated.gguf", "ctx": 16384,
        "size_bytes": 9 * 1024**3, "copies": []}


class UX(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        home = self.tmp.name
        ns = {"__name__": "ai_menu_under_test", "__file__": CORE}
        with open(CORE) as f:
            exec(compile(f.read(), CORE, "exec"), ns)
        with open(LAYER) as f:
            exec(compile(f.read(), LAYER, "exec"), ns)
        self.ns = ns
        cfg = os.path.join(home, ".config", "ai-model")
        os.makedirs(cfg)
        ns.update(
            HOME=home, CONFIG_DIR=cfg,
            DECK_STATE_FILE=os.path.join(cfg, "deck.json"),
            BLACK_BOX_FILE=os.path.join(cfg, "black-box.jsonl"),
            MODEL_MEMORY_FILE=os.path.join(cfg, "model-memory.json"),
            PROFILES_FILE=os.path.join(cfg, "profiles.json"),
            MODES_FILE=os.path.join(cfg, "modes.json"),
            STATE=os.path.join(cfg, "current"),
            TAGS_FILE=os.path.join(cfg, "tags.json"),
        )
        ns["ST"] = ns["Style"](plain=True)
        self.home, self.cfg = home, cfg
        self.models = [dict(ROC), dict(STH), dict(QWEN)]
        self.answers, self.calls, self.menus = [], [], []
        self.original = {k: ns.get(k) for k in ("submenu", "confirm")}

        def ask(prompt=""):
            if not self.answers:
                raise AssertionError("unexpected ask: %r" % prompt)
            return self.answers.pop(0)

        def record(name, result=None):
            def fn(*args, **kwargs):
                self.calls.append((name, args, kwargs))
                return result
            return fn
        self.record = record
        ns["ask"] = ask
        ns["pause"] = lambda: self.calls.append(("pause", (), {}))
        ns["leave_alt"] = lambda: None
        ns["fitted_enabled"] = lambda: False
        ns["get_models"] = lambda refresh=False: list(self.models)
        ns["run"] = record("run", 0)
        ns["load_picked"] = record("load_picked", 0)
        ns["dispatch_main"] = record("dispatch_main")
        ns["service_change"] = record("service_change", (True, "probed up"))
        ns["probe_all"] = lambda: (_ for _ in ()).throw(
            AssertionError("live probe"))
        ns["picker_select"] = record("picker_select", dict(STH))
        ns["innkeeper"] = record("innkeeper")
        ns["run_report"] = record("run_report")
        for name in ("modes_menu", "run_mode", "doctor_fix", "profiles_menu",
                     "downloads_menu", "phone_remote_menu", "black_box_menu",
                     "restore_points_menu", "fix_sound", "services_menu",
                     "display_menu", "gpu_menu", "network"):
            ns[name] = record(name)
        ns["submenu"] = lambda title, items, intro=(): self.menus.append(
            (title, list(items)))
        self.write_json(ns["MODES_FILE"], {"modes": {
            "rp-night": {"label": "RP night", "hint": "tavern + rocinante"},
            "game": {"label": "Game", "hint": "free the card"}}})
        self.write_json(ns["PROFILES_FILE"], {"profiles": {
            "cozy": {"label": "Cozy"}}})
        for key in ("AI_BEDTIME_DIR", "AI_MAKECARD_CARDS", "AI_BENCH_LOG"):
            self.addCleanup(os.environ.pop, key, None)
            os.environ.pop(key, None)

    # helpers
    def write_json(self, path, data):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            json.dump(data, f)

    def deck(self, data):
        self.write_json(self.ns["DECK_STATE_FILE"], data)

    def say(self, *answers):
        self.answers += list(answers)

    def call(self, fn, *args, **kwargs):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            result = fn(*args, **kwargs)
        return result, out.getvalue()

    def called(self, name):
        return [c for c in self.calls if c[0] == name]

    def story(self, name, state, mtime, text="SECRET-STORY-TEXT"):
        path = os.path.join(self.home, "ai", "bedtime", name)
        os.makedirs(path)
        self.write_json(os.path.join(path, "state.json"), state)
        with open(os.path.join(path, "story.txt"), "w") as f:
            f.write(text)
        os.utime(os.path.join(path, "state.json"), (mtime, mtime))
        return path

    # ---- registry ----
    def test_main_numbers_stable_and_unique(self):
        reg = self.ns["action_registry"]()
        mains = [e for e in reg if e["kind"] == "main"]
        self.assertEqual([e["main"] for e in mains],
                         [str(i) for i in range(1, 21)])
        self.assertEqual(mains[13]["label"], "Doctor")
        self.assertEqual(len({e["id"] for e in reg}), len(reg))

    def test_registry_utilities_modes_services_no_doctor_dupe(self):
        reg = self.ns["action_registry"]()
        ids = {e["id"] for e in reg}
        for ident in ("action:sound", "action:gpu", "action:fix",
                      "action:model-memory", "action:attract",
                      "mode:rp-night", "service:kokoro", "service:ollama"):
            self.assertIn(ident, ids)
        self.assertEqual([e["label"] for e in reg].count("Doctor"), 1)
        self.assertFalse(any(e["kind"] == "model" for e in reg))

    def test_mode_discovery_callable_and_flat_file(self):
        self.ns["mode_definitions"] = lambda: [
            {"id": "zeta", "label": "Zeta"}, "plain", {"nope": 1}]
        ids = {e["id"] for e in self.ns["action_registry"]()}
        self.assertIn("mode:zeta", ids)
        self.assertIn("mode:plain", ids)
        del self.ns["mode_definitions"]
        self.write_json(self.ns["MODES_FILE"], {"alpha": {"label": "Alpha"}})
        self.assertIn("mode:alpha",
                      {e["id"] for e in self.ns["action_registry"]()})

    def test_mode_discovery_garbage_degrades(self):
        with open(self.ns["MODES_FILE"], "w") as f:
            f.write("{not json")
        reg = self.ns["action_registry"]()
        self.assertIn("action:modes", {e["id"] for e in reg})
        self.assertFalse(any(e["kind"] == "mode" for e in reg))

    def test_missing_sibling_plain_not_crash(self):
        for name in ("doctor_fix", "downloads_menu", "run_mode",
                     "dispatch_main"):
            self.ns.pop(name, None)
        reg = {e["id"]: e for e in self.ns["action_registry"]()}
        for ident in ("action:fix", "action:downloads", "mode:game",
                      "main:14"):
            ok, out = self.call(self.ns["_ux_invoke"], reg[ident])
            self.assertFalse(ok)
            self.assertIn("not in this build", out)

    # ---- palette search ----
    def test_slash_sound_and_doctor(self):
        self.assertEqual(self.ns["palette_search"]("/sound")[0]["id"],
                         "action:sound")
        self.assertEqual(self.ns["palette_search"]("/doctor")[0]["id"],
                         "main:14")
        self.assertEqual(self.ns["palette_search"]("fix")[0]["id"],
                         "action:fix")

    def test_fuzzy_subsequence(self):
        self.assertEqual(self.ns["palette_search"]("dctr")[0]["id"], "main:14")
        self.assertIn("action:sound",
                      [e["id"] for e in self.ns["palette_search"]("snd")[:3]])
        self.assertIn("model:" + ROC["rel"],
                      [e["id"] for e in self.ns["palette_search"]("rcnnt")])

    def test_model_search_and_multi_token(self):
        top = self.ns["palette_search"]("rocinante")[0]
        self.assertEqual((top["kind"], top["model"]["rel"]),
                         ("model", ROC["rel"]))
        self.assertEqual(self.ns["palette_search"]("model stheno")[0]["id"],
                         "model:" + STH["rel"])
        self.assertEqual(self.ns["palette_search"]("stheno zzzzz"), [])

    def test_search_deterministic_and_capped(self):
        a = [e["id"] for e in self.ns["palette_search"]("e")]
        b = [e["id"] for e in self.ns["palette_search"]("e")]
        self.assertEqual(a, b)
        self.assertLessEqual(len(a), 40)

    def test_search_never_invents_commands(self):
        known = {e["id"] for e in self.ns["action_registry"]()} | {
            "model:" + m["rel"] for m in self.models}
        for query in ("; rm -rf /", "$(reboot)", "sudo rm", "`id`",
                      "ai-load --delete", "../../etc/passwd"):
            for entry in self.ns["palette_search"](query):
                self.assertIn(entry["id"], known)

    def test_empty_palette_favorites_then_recents_stale_dropped(self):
        self.deck({"favorites": ["action:sound", "model:gone.gguf",
                                 {"id": "main:14"}],
                   "recents": [{"id": "action:sound"}, {"id": "service:kokoro"},
                               {"id": "nope"}]})
        self.ns["update_model_memory"](ROC, favorite=True)
        rows = self.ns["palette_search"]("")
        self.assertEqual([r["id"] for r in rows],
                         ["action:sound", "main:14", "model:" + ROC["rel"],
                          "service:kokoro"])
        self.assertEqual([r["source"] for r in rows],
                         ["favorite"] * 3 + ["recent"])

    def test_corrupt_deck_state_search_still_works(self):
        with open(self.ns["DECK_STATE_FILE"], "w") as f:
            f.write("{broken")
        self.assertEqual(self.ns["palette_search"]("sound")[0]["id"],
                         "action:sound")
        self.assertEqual(self.ns["palette_search"](""), [])

    # ---- palette UI ----
    def test_palette_runs_main_and_records_once(self):
        self.say("1")
        entry, _ = self.call(self.ns["palette"], "/doctor")
        self.assertEqual(entry["id"], "main:14")
        self.assertEqual(self.called("dispatch_main")[0][1], ("14",))
        self.assertEqual(self.ns["load_deck_state"]()["recents"][0]["id"],
                         "main:14")

    def test_dispatch_recording_not_doubled(self):
        def dispatch(c):
            self.ns["record_action"]("main:" + c, "Doctor")
        self.ns["dispatch_main"] = dispatch
        self.say("1")
        self.call(self.ns["palette"], "doctor")
        with open(self.ns["BLACK_BOX_FILE"]) as f:
            self.assertEqual(len(f.read().splitlines()), 1)

    def test_palette_favorite_toggle_stable_list(self):
        before = [e["id"] for e in self.ns["palette_search"]("sound")]
        self.say("*1", "*1", "b")
        _r, out = self.call(self.ns["palette"], "sound")
        self.assertIn("Favorited Sound", out)
        self.assertIn("Unfavorited Sound", out)
        self.assertEqual(self.ns["load_deck_state"]().get("favorites"), [])
        self.assertEqual(before[0], "action:sound")

    def test_palette_favorite_model_syncs_memory(self):
        self.say("*1", "b")
        self.call(self.ns["palette"], "rocinante")
        self.assertTrue(self.ns["model_memory_entry"](ROC)["favorite"])
        self.assertIn("model:" + ROC["rel"],
                      self.ns["load_deck_state"]()["favorites"])

    def test_palette_enter_back_and_bad_number(self):
        self.say("")
        self.assertIsNone(self.call(self.ns["palette"], "sound")[0])
        self.say("99", "*99", "b")
        _r, out = self.call(self.ns["palette"], "sound")
        self.assertEqual(out.count("No such number."), 2)
        self.assertFalse(self.called("fix_sound"))

    def test_palette_typed_command_runs_nothing(self):
        self.say("; rm -rf /; reboot", "b")
        _r, out = self.call(self.ns["palette"], "")
        self.assertFalse(self.called("run"))
        self.assertFalse(self.called("dispatch_main"))
        self.assertIn("never typed commands", out)

    def test_palette_model_opens_details_no_silent_load(self):
        self.say("1", "b")
        _r, out = self.call(self.ns["palette"], "rocinante")
        self.assertIn("24576 ctx", out)
        self.assertFalse(os.path.exists(self.ns["STATE"]))
        self.assertFalse(self.called("load_picked"))

    def test_palette_service_confirmed_directed(self):
        self.say("1", "1", "y")
        self.call(self.ns["palette"], "kokoro")
        self.assertEqual(self.called("service_change")[0][1],
                         ("kokoro", "start"))

    def test_service_enter_is_no_and_ollama_unload_only(self):
        reg = {e["id"]: e for e in self.ns["action_registry"]()}
        self.say("2", "")
        self.call(self.ns["_ux_invoke"], reg["service:tavern"])
        self.assertFalse(self.called("service_change"))
        self.say("1", "y")
        _r, out = self.call(self.ns["_ux_invoke"], reg["service:ollama"])
        self.assertIn("no known launcher", out)
        self.assertEqual(self.called("service_change")[0][1],
                         ("ollama", "stop"))

    def test_mode_needs_confirm(self):
        reg = {e["id"]: e for e in self.ns["action_registry"]()}
        self.say("")
        self.call(self.ns["_ux_invoke"], reg["mode:rp-night"])
        self.assertFalse(self.called("run_mode"))
        self.say("y")
        self.call(self.ns["_ux_invoke"], reg["mode:rp-night"])
        self.assertEqual(self.called("run_mode")[0][1], ("rp-night",))

    def test_report_pops_out_through_run_report(self):
        reg = {e["id"]: e for e in self.ns["action_registry"]()}
        self.call(self.ns["_ux_invoke"], reg["action:network"])
        self.assertEqual(self.called("run_report")[0][1][0], "network")
        self.assertFalse(self.called("network"))

    def test_fitted_palette_smoke(self):
        self.ns["fitted_enabled"] = lambda: True
        seen = {}

        def fitted_ask(build, prompt="> "):
            lines, meta = build(80, 24)
            seen.update(lines=lines, meta=meta, prompt=prompt)
            return "b", meta
        self.ns["fitted_ask"] = fitted_ask
        self.assertIsNone(self.ns["palette"]("sound"))
        self.assertEqual(len(seen["lines"]), 23)
        self.assertTrue(all(self.ns["visible_width"](l) <= 79
                            for l in seen["lines"]))

    # ---- continue ----
    def full_continue(self):
        self.deck({"last_action": {"id": "action:sound", "label": "Sound",
                                   "when": "2026-12-15T10:00:00"},
                   "last_model": ROC["rel"], "last_mode": "rp-night",
                   "last_profile": {"id": "cozy", "label": "Cozy"}})
        self.story("old", {"title": "Old", "style": "calm",
                           "created": "2026-12-01"}, 1000)
        self.story("20261215-moon",
                   {"title": "Moon Diner", "style": "cartoon",
                    "created": "2026-12-15T01:00:00", "shelf": "library",
                    "seed": "SECRET-SEED", "story": "SECRET-STORY-TEXT",
                    "spoken_chars": 9999}, 2000)
        self.story(".trash", {"title": "Trashed"}, 3000)
        cards = os.path.join(self.home, "ai", "makecard", "out", "cards")
        self.write_json(os.path.join(cards, "nike.json"),
                        {"data": {"name": "Nike",
                                  "description": "SECRET-CARD-TEXT"}})
        os.utime(os.path.join(cards, "nike.json"), (2000, 2000))

    def test_continue_items_metadata_only(self):
        self.full_continue()
        items = self.ns["continue_items"]()
        self.assertEqual([i["id"] for i in items],
                         ["last-action", "last-model", "last-mode",
                          "last-profile", "bedtime", "card"])
        self.assertTrue(all(i["available"] for i in items))
        blob = repr(items)
        for secret in ("SECRET-STORY-TEXT", "SECRET-SEED", "SECRET-CARD-TEXT",
                       "Trashed"):
            self.assertNotIn(secret, blob)
        bed = items[4]
        self.assertIn("Moon Diner", bed["label"])
        self.assertIn("2026-12-15", bed["hint"])
        self.assertIn("library", bed["hint"])
        self.assertIn("Nike", items[5]["label"])

    def test_continue_stale_rows(self):
        self.deck({"last_action": {"id": "model:gone.gguf", "label": "Gone"},
                   "last_model": "rp/gone.gguf", "last_mode": "vanished",
                   "last_profile": "vanished"})
        items = self.ns["continue_items"]()
        self.assertEqual(len(items), 4)
        self.assertFalse(any(i["available"] for i in items))
        _r, out = self.call(self.ns["_ux_continue_run"], items[1])
        self.assertIn("stale", out)
        self.assertFalse(self.called("run"))

    def test_continue_picked_fallback_and_corrupt_bedtime(self):
        with open(self.ns["STATE"], "w") as f:
            f.write("llm/Rocinante-12B-Q5.gguf\n")   # a copy alias
        path = os.path.join(self.home, "ai", "bedtime", "broken")
        os.makedirs(path)
        with open(os.path.join(path, "state.json"), "w") as f:
            f.write("{nope")
        items = {i["id"]: i for i in self.ns["continue_items"]()}
        self.assertTrue(items["last-model"]["available"])
        self.assertFalse(items["bedtime"]["available"])
        self.assertIn("corrupt", items["bedtime"]["reason"])

    def test_continue_launchers(self):
        self.full_continue()
        items = {i["id"]: i for i in self.ns["continue_items"]()}
        self.call(self.ns["_ux_continue_run"], items["bedtime"])
        self.assertEqual(self.called("run")[-1][1], (["ai-bedtime"],))
        self.say("1")
        self.call(self.ns["_ux_continue_run"], items["card"])
        self.assertEqual(self.called("run")[-1][1], (["ai-makecard"],))
        self.say("2")
        self.call(self.ns["_ux_continue_run"], items["card"])
        self.assertTrue(self.called("innkeeper"))
        self.say("")       # Enter: no launcher
        before = len(self.called("run"))
        self.call(self.ns["_ux_continue_run"], items["card"])
        self.assertEqual(len(self.called("run")), before)

    def test_continue_mode_confirmed_profile_opens_screen(self):
        self.full_continue()
        items = {i["id"]: i for i in self.ns["continue_items"]()}
        self.say("")
        self.call(self.ns["_ux_continue_run"], items["last-mode"])
        self.assertFalse(self.called("run_mode"))
        self.call(self.ns["_ux_continue_run"], items["last-profile"])
        self.assertTrue(self.called("profiles_menu"))

    def test_continue_menu_and_empty(self):
        _r, out = self.call(self.ns["continue_menu"])
        self.assertIn("Nothing to continue", out)
        self.full_continue()
        self.ns["continue_menu"]()
        title, items = self.menus[-1]
        self.assertEqual(title, "Continue")
        self.assertEqual(len(items), 6)
        self.assertTrue(all(i[3] == "nav" for i in items))

    def test_latest_card_png(self):
        cards = os.path.join(self.home, "ai", "makecard", "out", "cards")
        os.makedirs(cards)
        for name, mtime in (("a.json", 1000), ("b.png", 2000),
                            ("c.txt", 3000)):
            with open(os.path.join(cards, name), "wb") as f:
                f.write(b"{}")
            os.utime(os.path.join(cards, name), (mtime, mtime))
        items = self.ns["continue_items"]()
        self.assertIn("b.png", items[-1]["label"])

    # ---- model memory ----
    def test_memory_roundtrip_flags_private(self):
        entry = self.ns["update_model_memory"](
            ROC, favorite=True, rating=4, weird=True, note="great  at\nRP")
        self.assertEqual(entry["note"], "great at RP")
        self.assertEqual(self.ns["model_memory_flags"](ROC),
                         "fav 4/5 weird note")
        mode = stat.S_IMODE(os.stat(self.ns["MODEL_MEMORY_FILE"]).st_mode)
        self.assertEqual(mode, 0o600)
        self.assertEqual(self.ns["model_memory_flags"](STH), "")

    def test_memory_validation(self):
        for changes in ({"rating": 0}, {"rating": 6}, {"rating": True},
                        {"rating": "4"}, {"favorite": "yes"},
                        {"weird": 1}, {"note": 3}, {"delete": True},
                        {"last_picked": 12}):
            with self.assertRaises(ValueError):
                self.ns["update_model_memory"](ROC, **changes)
        self.assertFalse(os.path.exists(self.ns["MODEL_MEMORY_FILE"]))
        self.ns["update_model_memory"](ROC, rating=5, note="a\x1b[31mb\x07")
        self.assertNotIn("\x1b", self.ns["model_memory_entry"](ROC)["note"])
        self.ns["update_model_memory"](ROC, rating=None)
        self.assertIsNone(self.ns["model_memory_entry"](ROC)["rating"])

    def test_memory_unknown_fields_preserved(self):
        self.ns["update_model_memory"](ROC, rating=3)
        data = json.load(open(self.ns["MODEL_MEMORY_FILE"]))
        data["future"] = {"x": 1}
        key = next(iter(data["models"]))
        data["models"][key]["future_field"] = "keep me"
        self.write_json(self.ns["MODEL_MEMORY_FILE"], data)
        self.ns["update_model_memory"](ROC, note="n")
        data = json.load(open(self.ns["MODEL_MEMORY_FILE"]))
        self.assertEqual(data["future"], {"x": 1})
        self.assertEqual(data["models"][key]["future_field"], "keep me")

    def test_memory_copy_alias_identity(self):
        self.ns["update_model_memory"](ROC, rating=5)
        renamed = dict(ROC, rel="llm/Rocinante-12B-Q5.gguf", copies=[])
        self.assertEqual(self.ns["model_memory_entry"](renamed)["rating"], 5)
        self.ns["update_model_memory"](renamed, note="moved")
        data = json.load(open(self.ns["MODEL_MEMORY_FILE"]))
        self.assertEqual(len(data["models"]), 1)      # one model, one row
        entry = next(iter(data["models"].values()))
        self.assertIn(ROC["rel"], entry["aliases"])

    def test_memory_inode_identity(self):
        model = dict(ROC, inode=4242, dev=7)
        self.ns["update_model_memory"](model, rating=2)
        moved = dict(model, rel="elsewhere/renamed.gguf",
                     name="renamed.gguf", copies=[])
        self.assertEqual(self.ns["model_memory_entry"](moved)["rating"], 2)

    def test_memory_name_size_cautious(self):
        self.ns["update_model_memory"](ROC, rating=5)
        same = {"rel": "new/" + ROC["name"], "name": ROC["name"],
                "ctx": 1, "size_bytes": ROC["size_bytes"], "copies": []}
        self.assertEqual(self.ns["model_memory_entry"](same)["rating"], 5)
        different = dict(same, size_bytes=123)
        self.assertIsNone(self.ns["model_memory_entry"](different)["rating"])
        # Ambiguous name+size: no guessing.
        data = json.load(open(self.ns["MODEL_MEMORY_FILE"]))
        data["models"]["rel:other"] = {"rel": "other", "name": ROC["name"],
                                       "size_bytes": ROC["size_bytes"],
                                       "rating": 1}
        self.write_json(self.ns["MODEL_MEMORY_FILE"], data)
        self.assertIsNone(self.ns["model_memory_entry"](same)["rating"])

    def test_memory_corrupt_never_overwritten(self):
        with open(self.ns["MODEL_MEMORY_FILE"], "w") as f:
            f.write("{precious notes")
        self.assertEqual(self.ns["load_model_memory"]()["models"], {})
        self.assertIsNone(self.ns["update_model_memory"](ROC, rating=5))
        with open(self.ns["MODEL_MEMORY_FILE"]) as f:
            self.assertEqual(f.read(), "{precious notes")

    def test_note_model_event(self):
        self.ns["note_model_event"](ROC, "picked")
        self.ns["note_model_event"](ROC, "loaded")
        entry = self.ns["model_memory_entry"](ROC)
        self.assertTrue(entry["last_picked"] and entry["last_loaded"])
        with self.assertRaises(ValueError):
            self.ns["note_model_event"](ROC, "deleted")

    def test_details_benchmarks_and_tags(self):
        log = os.path.join(self.cfg, "benchmarks.log")
        os.environ["AI_BENCH_LOG"] = log
        with open(log, "w") as f:
            f.write(json.dumps({"when": "2026-12-14", "model":
                                "Rocinante-12B-Q5", "tok_s": 31.5,
                                "vram_used": 9000}) + "\n")
            f.write("{corrupt line\n")
            f.write(json.dumps({"when": "x", "model": "Other",
                                "tok_s": 1}) + "\n")
        self.write_json(self.ns["TAGS_FILE"],
                        {"models": {ROC["rel"]: {"tags": ["rp"],
                                                 "note": "verified"}}})
        self.say("b")
        _r, out = self.call(self.ns["model_details"], ROC)
        self.assertIn("31.5 tok/s", out)
        self.assertNotIn("Other", out)
        self.assertIn("tags: rp", out)
        self.assertIn("Prune stays parked", out)

    def test_details_pick_confirms_separately(self):
        self.say("1", "", "b")                 # Enter at pick confirm
        self.call(self.ns["model_details"], ROC)
        self.assertFalse(os.path.exists(self.ns["STATE"]))
        self.say("1", "y", "")                 # pick yes, load Enter=no
        self.call(self.ns["model_details"], ROC)
        self.assertEqual(open(self.ns["STATE"]).read().strip(), ROC["rel"])
        self.assertFalse(self.called("load_picked"))
        self.assertTrue(self.ns["model_memory_entry"](ROC)["last_picked"])
        self.say("1", "y", "y")
        self.call(self.ns["model_details"], ROC)
        self.assertTrue(self.called("load_picked"))
        self.assertTrue(self.ns["model_memory_entry"](ROC)["last_loaded"])

    def test_details_traps_refused(self):
        for name in ("kokoro-v1.gguf", "ggml-base.en.bin"):
            model = {"rel": "x/" + name, "name": name, "ctx": 0,
                     "size_bytes": 1, "copies": []}
            self.say("1", "b")
            _r, out = self.call(self.ns["model_details"], model)
            self.assertIn("Not picking", out)
            self.assertFalse(os.path.exists(self.ns["STATE"]))

    def test_details_plan_is_argv(self):
        self.say("3", "b")
        self.call(self.ns["model_details"], ROC)
        argv = self.called("run")[0][1][0]
        self.assertEqual(argv[1:], ["--plan", ROC["rel"]])

    def test_edit_memory_ui(self):
        self.say("2", "9", "2", "5", "1", "3", "4", "keeper", "b")
        _r, out = self.call(self.ns["_ux_edit_model_memory"], ROC)
        self.assertIn("nothing changed", out)
        entry = self.ns["model_memory_entry"](ROC)
        self.assertEqual((entry["rating"], entry["favorite"],
                          entry["weird"], entry["note"]),
                         (5, True, True, "keeper"))
        self.say("4", "", "2", "", "b")        # blanks cancel
        self.call(self.ns["_ux_edit_model_memory"], ROC)
        self.assertEqual(self.ns["model_memory_entry"](ROC)["note"], "keeper")

    def test_model_memory_menu_and_list(self):
        self.ns["model_memory_menu"]()
        title, items = self.menus[-1]
        self.assertEqual(title, "Model memory")
        self.assertEqual(len(items), 3)
        _r, out = self.call(items[0][2])       # empty remembered list
        self.assertIn("Nothing here yet", out)
        self.ns["update_model_memory"](STH, rating=3)
        self.ns["update_model_memory"](ROC, favorite=True, rating=5)
        self.say("1", "b", "b")
        _r, out = self.call(self.ns["_ux_memory_list"], False)
        self.assertLess(out.index("Rocinante"), out.index("Stheno"))
        self.say("b")
        self.call(items[2][2])                 # picker_select stub -> STH
        self.assertTrue(self.called("picker_select"))

    # ---- attract ----
    def test_attract_exact_rows_and_widths(self):
        stats = {"time": "Tue 2026-12-15 14:00", "running": "Rocinante",
                 "picked": ROC["rel"], "vram": "9,000 / 12,288 MiB used",
                 "services": "tavern up  kokoro up", "models": "60"}
        for cols, rows in ((200, 50), (80, 24), (79, 26), (60, 18),
                           (40, 12), (24, 8), (10, 2), (120, 5)):
            frame = self.ns["attract_screen"](cols, rows, stats, 3)
            self.assertEqual(len(frame), rows, (cols, rows))
            self.assertTrue(all(self.ns["visible_width"](l) <= cols - 1
                                for l in frame), (cols, rows))

    def test_attract_plain_ascii_and_stats(self):
        frame = self.ns["attract_screen"](
            80, 30, {"running": "Rocinante", "vram": "9 GiB"}, 0)
        blob = "\n".join(frame)
        blob.encode("ascii")                   # raises if not pure ASCII
        self.assertIn("MiTSUMi", blob)
        self.assertIn("Rocinante", blob)
        self.assertIn("any key wakes", blob)
        self.assertIn("o    o", blob)

    def test_attract_color_and_blink(self):
        self.ns["ST"].on = True
        open_eyes = "\n".join(self.ns["attract_screen"](100, 40, {}, 0))
        blink = "\n".join(self.ns["attract_screen"](100, 40, {}, 6))
        self.assertIn("\033[", open_eyes)
        self.assertNotEqual(open_eyes, blink)
        frame = self.ns["attract_screen"](100, 40, {}, 6)
        self.assertTrue(all(self.ns["visible_width"](l) <= 99 for l in frame))

    def test_attract_pure_no_probe(self):
        # probe_all is stubbed to raise in setUp.
        self.assertEqual(len(self.ns["attract_screen"](80, 24)), 24)

    def test_attract_plain_disabled_plainly(self):
        ok, out = self.call(self.ns["attract_mode"])
        self.assertFalse(ok)
        self.assertIn("color terminal", out)
        self.assertNotIn("\033[?1049h", out)

    def test_attract_idle_default_setting_clamp(self):
        self.assertEqual(self.ns["attract_idle_seconds"](), 0)
        self.say("10")
        self.call(self.ns["_ux_attract_settings"])
        self.assertEqual(self.ns["attract_idle_seconds"](), 600)
        self.say("999")
        _r, out = self.call(self.ns["_ux_attract_settings"])
        self.assertIn("nothing changed", out)
        self.assertEqual(self.ns["attract_idle_seconds"](), 600)
        self.deck({"attract_idle_minutes": "soon"})
        self.assertEqual(self.ns["attract_idle_seconds"](), 0)
        self.deck({"attract_idle_minutes": 9999})
        self.assertEqual(self.ns["attract_idle_seconds"](), 180 * 60)
        self.deck({"attract_idle_minutes": True})
        self.assertEqual(self.ns["attract_idle_seconds"](), 0)

    # ---- help / extras ----
    def test_help_keys_plain(self):
        self.say("")
        _r, out = self.call(self.ns["help_screen"])
        out.encode("ascii")
        for key in ("1-20", "m", "/", "c", "e", "f", "h", "d", "a",
                    "MiTSUMi", "parked", "ggml-base.en.bin"):
            self.assertIn(key, out)

    def test_help_fitted(self):
        self.ns["fitted_enabled"] = lambda: True
        self.ns["fitted_ask"] = lambda build, prompt="> ": (
            "b", build(80, 24)[1])
        self.assertIsNone(self.ns["help_screen"]())

    def test_extras_all_screens(self):
        self.ns["extras_menu"]()
        title, items = self.menus[-1]
        labels = [i[0] for i in items]
        self.assertEqual(title, "Extras")
        for label in ("Command palette", "Continue", "Modes", "Doctor fix",
                      "Profiles", "Downloads", "Phone remote", "Black box",
                      "Restore points", "Model memory", "Attract",
                      "Attract on idle", "Display / output", "Help"):
            self.assertIn(label, labels)

    def test_extras_missing_layer_hint_and_fn(self):
        self.ns.pop("downloads_menu")
        self.ns["extras_menu"]()
        item = next(i for i in self.menus[-1][1] if i[0] == "Downloads")
        self.assertEqual(item[1], "not in this build")
        _r, out = self.call(item[2])
        self.assertIn("not in this build yet", out)

    def test_extras_real_submenu_smoke(self):
        self.ns["submenu"] = self.original["submenu"]
        self.say("b")
        _r, out = self.call(self.ns["extras_menu"])
        self.assertIn("EXTRAS", out)
        self.assertIn("Command palette", out)

    def test_exact_name_and_no_shell(self):
        with open(LAYER) as f:
            text = f.read()
        self.assertIn("MiTSUMi", text)
        for wrong in re.findall(r"(?i)mitsumi", text):
            self.assertEqual(wrong, "MiTSUMi")
        for banned in ("shell=True", "os.system", "os.popen", "eval(",
                       "exec(", "shutil.rmtree", "os.remove", "os.unlink"):
            self.assertNotIn(banned, text)

    def test_service_screen_path_and_meta_not_recorded(self):
        reg = {e["id"]: e for e in self.ns["action_registry"]()}
        self.say("3")
        self.assertTrue(self.call(self.ns["_ux_invoke"],
                                  reg["service:kobold"])[0])
        self.assertTrue(self.called("services_menu"))
        self.ns["help_screen"] = self.record("help_screen")
        self.call(self.ns["_ux_invoke"], reg["action:help"])
        self.assertNotEqual(self.ns["load_deck_state"]()["last_action"]["id"],
                            "action:help")

    def test_attract_any_key_wakes_on_a_pty(self):
        import pty
        self.ns["fitted_enabled"] = lambda: True
        self.ns["_ux_attract_stats"] = lambda: {"running": "Rocinante"}
        self.ns["term_size"] = lambda: (80, 24)
        self.ns["_enter_alt"] = lambda: None
        master, slave = pty.openpty()
        old_in, old_out = sys.stdin, sys.stdout
        try:
            os.write(master, b"x")
            sys.stdin = os.fdopen(os.dup(slave), "r")
            sys.stdout = os.fdopen(os.dup(slave), "w")
            self.assertTrue(self.ns["attract_mode"]())
            sys.stdout.flush()
        finally:
            for stream in (sys.stdin, sys.stdout):
                try:
                    stream.close()
                except Exception:
                    pass
            sys.stdin, sys.stdout = old_in, old_out
            os.close(master); os.close(slave)

    def test_required_functions_exist(self):
        for name in ("action_registry", "palette", "palette_search",
                     "continue_menu", "continue_items", "model_memory_menu",
                     "load_model_memory", "model_memory_entry",
                     "update_model_memory", "model_details",
                     "attract_screen", "attract_mode", "help_screen",
                     "extras_menu", "model_memory_flags", "note_model_event",
                     "attract_idle_seconds"):
            self.assertTrue(callable(self.ns.get(name)), name)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    print("%d tests, %d failures, %d errors" % (
        result.testsRun, len(result.failures), len(result.errors)))
    sys.exit(0 if result.wasSuccessful() else 1)

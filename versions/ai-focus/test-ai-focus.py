#!/usr/bin/env python3
"""Offline tests: mocked Kokoro/Whisper/clock. No mic, speaker, network."""
import importlib.util
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

os.environ["AI_FOCUS_STATE"] = str(
    Path(tempfile.mkdtemp()) / "state.json")

spec = importlib.util.spec_from_loader(
    "ai_focus",
    importlib.machinery.SourceFileLoader(
        "ai_focus", str(Path(__file__).with_name("ai-focus"))))
af = importlib.util.module_from_spec(spec)
spec.loader.exec_module(af)

T0 = 1_000_000.0


class SessionLogic(unittest.TestCase):
    def test_checkins_and_close(self):
        s = af.Session("the report", minutes=50, checkin_minutes=10, now=T0)
        self.assertEqual(s.due_events(T0 + 60), [])          # quiet early
        ev = s.due_events(T0 + 10 * 60)
        self.assertEqual(ev[0][0], "checkin")
        self.assertIn("the report", ev[0][1])
        # no burst-nag after a long gap: one check-in only
        ev = s.due_events(T0 + 44 * 60)
        self.assertEqual(len([e for e in ev if e[0] == "checkin"]), 1)
        ev = s.due_events(T0 + 50 * 60)
        self.assertEqual(ev[0][0], "close")
        self.assertIn("day is counted", ev[0][1])
        self.assertEqual(s.status, "done")

    def test_halfway(self):
        s = af.Session("packing", minutes=50, checkin_minutes=30, now=T0)
        ev = s.due_events(T0 + 25 * 60)
        self.assertIn("Halfway", ev[0][1])

    def test_pause_math(self):
        s = af.Session("email", minutes=50, checkin_minutes=10, now=T0)
        s.pause(T0 + 600)
        self.assertEqual(s.elapsed(T0 + 3600), 600)          # frozen
        self.assertEqual(s.due_events(T0 + 3600), [])        # quiet paused
        s.resume(T0 + 3600)
        self.assertEqual(s.elapsed(T0 + 3660), 660)
        self.assertEqual(s.remaining(T0 + 3660), 50 * 60 - 660)

    def test_replies(self):
        s = af.Session("report", minutes=50, checkin_minutes=10, now=T0)
        s.due_events(T0 + 600)
        r = s.handle_reply("stuck", T0 + 610)
        self.assertIn("Smallest next", r)
        self.assertEqual(s.checkins[-1]["reply"], "stuck")
        r = s.handle_reply("switching to laundry", T0 + 620)
        self.assertEqual(s.task, "laundry")
        self.assertIn("laundry", r)
        self.assertEqual(s.handle_reply("back", T0 + 630),
                         "Good. I'm here.")

    def test_state_roundtrip(self):
        s = af.Session("report", minutes=25, checkin_minutes=10, now=T0)
        s.due_events(T0 + 600)
        s.handle_reply("on it", T0 + 605, source="phone")
        af.save_state(s, T0 + 605)
        back = af.load_state()
        self.assertEqual(back.task, "report")
        self.assertEqual(back.checkins[0]["source"], "phone")
        d = json.loads(af.STATE_PATH.read_text())
        self.assertEqual(d["remaining_seconds"], 25 * 60 - 605)


class Voice(unittest.TestCase):
    def test_speak_posts_lang_code_and_plays(self):
        seen = {}

        class FakeResp:
            def read(self):
                return b"RIFFfake"
            def __enter__(self):
                return self
            def __exit__(self, *a):
                pass

        def opener(req, timeout=None):
            seen["url"] = req.full_url
            seen["payload"] = json.loads(req.data)
            return FakeResp()

        played = []
        ok = af.speak("hello", voice="jf_alpha", opener=opener,
                      player=["pw-play"],
                      runner=lambda cmd, **k: played.append(cmd))
        self.assertTrue(ok)
        self.assertEqual(seen["payload"]["lang_code"], "a")  # EN phonemes
        self.assertEqual(seen["payload"]["voice"], "jf_alpha")
        self.assertTrue(played[0][1].endswith(".wav"))
        self.assertFalse(Path(played[0][1]).exists())        # cleaned up

    def test_speak_failure_is_soft(self):
        def opener(req, timeout=None):
            raise OSError("kokoro down")
        self.assertFalse(af.speak("hi", opener=opener))
        self.assertFalse(af.speak("hi", enabled=False))

    def test_transcribe_pluggable(self):
        with mock.patch.dict(os.environ,
                             {"AI_FOCUS_STT_CMD": "echo still on it # {wav}"}):
            self.assertEqual(af.transcribe("/tmp/x.wav"), "still on it")

    def test_transcribe_missing_whisper_clear_error(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("AI_FOCUS_STT_CMD", None)
            with mock.patch.object(af, "find_whisper", return_value=None):
                with self.assertRaises(RuntimeError) as cm:
                    af.transcribe("/tmp/x.wav")
        self.assertIn("whisper", str(cm.exception).lower())


class PhoneSync(unittest.TestCase):
    def test_phone_state_reply_action_and_token(self):
        s = af.Session("report", minutes=50, checkin_minutes=10)
        s.due_events(s.started_at + 600)
        server = af.make_phone_server(s, "sekrit-token", 0)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            base = f"http://127.0.0.1:{port}"
            with urllib.request.urlopen(
                    base + "/sekrit-token/state.json") as r:
                state = json.loads(r.read())
            self.assertEqual(state["task"], "report")
            self.assertEqual(len(state["checkins"]), 1)

            req = urllib.request.Request(
                base + "/sekrit-token/reply",
                data=json.dumps({"text": "still on it"}).encode(),
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req) as r:
                self.assertTrue(json.loads(r.read())["ok"])
            # phone reply landed in the same shared session/state file
            self.assertEqual(s.checkins[-1]["reply"], "still on it")
            self.assertEqual(s.checkins[-1]["source"], "phone")
            self.assertEqual(af.load_state().checkins[-1]["reply"],
                             "still on it")

            req = urllib.request.Request(
                base + "/sekrit-token/action",
                data=json.dumps({"action": "pause"}).encode(),
                headers={"Content-Type": "application/json"})
            urllib.request.urlopen(req).read()
            self.assertEqual(s.status, "paused")

            with self.assertRaises(urllib.error.HTTPError) as cm:
                urllib.request.urlopen(base + "/wrong-token/state.json")
            self.assertEqual(cm.exception.code, 404)
        finally:
            server.shutdown()


class Runner(unittest.TestCase):
    def test_full_block_mocked_clock_and_voice(self):
        s = af.Session("the report", minutes=1, checkin_minutes=0.5,
                       now=T0)
        clock = {"now": T0}
        spoken = []

        def fake_speak(text, voice, enabled):
            spoken.append(text)
            return True

        inputs = iter([None, "on it", None, None, None, None])

        def input_fn():
            clock["now"] += 15
            try:
                return next(inputs)
            except StopIteration:
                return None

        with mock.patch.object(af, "speak", fake_speak):
            af.run_block(s, voice_on=True, phone=False, input_fn=input_fn,
                         now_fn=lambda: clock["now"],
                         sleep_fn=lambda _: None, max_ticks=20)
        self.assertEqual(s.status, "done")
        self.assertTrue(any("Got it" in t for t in spoken))
        self.assertTrue(any("day is counted" in t for t in spoken))
        self.assertTrue(af.LOG_PATH.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)

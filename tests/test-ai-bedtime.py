#!/usr/bin/env python3
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import re
import signal
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "ai-bedtime"
loader = importlib.machinery.SourceFileLoader("ai_bedtime", str(SCRIPT))
spec = importlib.util.spec_from_loader(loader.name, loader)
bed = importlib.util.module_from_spec(spec)
loader.exec_module(bed)
bed._VOICES_CACHE = (set(bed.KNOWN_VOICES), True)


def make_wav(seconds=0.2, rate=24000, amplitude=12000, width=2):
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(width)
        wav.setframerate(rate)
        frames = int(seconds * rate)
        if width == 2:
            wav.writeframes(struct.pack("<%dh" % frames, *([amplitude] * frames)))
        else:
            wav.writeframes(bytes([128]) * frames)
    return out.getvalue()


def passage(n):
    return " ".join(
        "Lantern %d-%d glowed above a quiet street while warm rain tapped "
        "the awning and the old theater settled into an easy, protected hush."
        % (n, i) for i in range(6))


def long_passage(n, sentences=14):
    return " ".join(
        "Window %d-%d held a small amber light while the quiet street "
        "breathed out and warm rain found the awning in an easy rhythm."
        % (n, i) for i in range(sentences))


class Mock:
    def __init__(self):
        self.model = bed.EXPECTED_MODEL
        self.context = 24576
        self.passages = []
        self.generations = []
        self.tts = []
        self.fail_tts = False
        self.tts_failures = 0
        self.gen_fail_after = None
        self.gen_delay = 0
        self.bible_calls = []
        self.bible_reply = ('{"characters": ["Mara - night clerk"], '
                            '"places": ["the old theater"], '
                            '"promises": ["find the warm room"], '
                            '"current_scene": "Rain on the marquee."}')
        self.voices = list(bed.KNOWN_VOICES)
        self.wav_seconds = 0.2
        self.wav_sentinel = False  # Kokoro streaming-sentinel sizes
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def handle(self):
                try:
                    super().handle()
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def send_json(self, data, code=200):
                body = json.dumps(data).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path == "/api/v1/model":
                    self.send_json({"result": "koboldcpp/" + outer.model})
                elif self.path == "/api/v1/config/max_context_length":
                    self.send_json({"value": outer.context})
                elif self.path == "/v1/audio/voices":
                    self.send_json({"voices": [{"id": v} for v in outer.voices]})
                elif self.path == "/v1/models":
                    self.send_json({"data": [{"id": "kokoro"}]})
                else:
                    self.send_json({"error": "no"}, 404)

            def do_POST(self):
                length = int(self.headers.get("Content-Length", 0))
                payload = json.loads(self.rfile.read(length) or b"{}")
                if self.path == "/api/v1/generate":
                    if payload.get("prompt", "").startswith(
                            "You maintain a story bible"):
                        outer.bible_calls.append(payload)
                        self.send_json({"results": [{"text": outer.bible_reply}]})
                        return
                    if outer.gen_delay:
                        time.sleep(outer.gen_delay)
                    outer.generations.append((time.time(), payload))
                    n = len(outer.generations)
                    if outer.gen_fail_after is not None and n > outer.gen_fail_after:
                        self.send_json({"error": "mock kobold down"}, 500)
                        return
                    text = outer.passages.pop(0) if outer.passages else passage(n)
                    self.send_json({"results": [{"text": text}]})
                elif self.path == "/v1/audio/speech":
                    outer.tts.append((time.time(), payload))
                    if outer.fail_tts or outer.tts_failures > 0:
                        outer.tts_failures = max(0, outer.tts_failures - 1)
                        self.send_json({"error": "mock tts down"}, 500)
                        return
                    body = make_wav(outer.wav_seconds)
                    if outer.wav_sentinel:
                        body = bytearray(body)
                        body[4:8] = b"\xff\xff\xff\xff"
                        body[40:44] = b"\xff\xff\xff\xff"
                        body = bytes(body)
                    self.send_response(200)
                    self.send_header("Content-Type", "audio/wav")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                else:
                    self.send_json({"error": "no"}, 404)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = "http://127.0.0.1:%d" % self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class UnitTests(unittest.TestCase):
    def test_sentence_abbreviations_and_grouping(self):
        text = "Dr. Vale met Mr. Ash at St. Rose. Rain fell softly. A door opened."
        spoken, used = bed.take_chunk(text, 55)
        self.assertIn("Dr. Vale met Mr. Ash", spoken)
        self.assertLessEqual(used, len(text))

    def test_partial_sentence_waits(self):
        self.assertIsNone(bed.take_chunk("The rain kept falling over the quiet"))
        spoken, _ = bed.take_chunk("Done now. The rain kept")
        self.assertEqual(spoken, "Done now.")

    def test_long_sentence_is_bounded(self):
        text = ("word " * 180) + "ended."
        spoken, used = bed.take_chunk(text)
        self.assertLessEqual(len(spoken), 365)
        self.assertLess(used, len(text))

    def test_unpunctuated_pathology_does_not_stick(self):
        spoken, used = bed.take_chunk("soft " * 250)
        self.assertTrue(spoken)
        self.assertLess(used, 1250)

    def test_cleanup_meta_roles_urls_markdown(self):
        raw = ("## **Chapter One**\nRain fell. https://example.invalid\n"
               "Would you like me to continue?\nUser: yes")
        cleaned = bed.clean_generated(raw)
        self.assertIn("Chapter One", cleaned)
        self.assertNotIn("Would you", cleaned)
        self.assertNotIn("example", cleaned)
        self.assertNotIn("User", cleaned)

    def test_junk_and_repetition(self):
        self.assertEqual(bed.junk_reason("short", ""), "too short")
        repeated = passage(1)
        self.assertEqual(bed.junk_reason(repeated, repeated), "repetition")

    def test_join_partial(self):
        self.assertEqual(bed.join_story("rain kept", "falling."), "rain kept falling.")
        self.assertEqual(bed.join_story("rain", "."), "rain.")

    def test_prompt_contract_and_tail(self):
        prompt = bed.build_prompt("seed", "x" * 90000, 4096)
        self.assertIn("Never address the listener", prompt)
        self.assertIn("final ending", prompt)
        self.assertLess(len(prompt), 15000)

    def test_fade_pcm16(self):
        data, truncated = bed.fade_wav(make_wav(3), 1.0)
        self.assertTrue(truncated)
        self.assertAlmostEqual(bed.wav_duration(data), 1.0, places=2)
        with wave.open(io.BytesIO(data), "rb") as wav:
            frames = wav.readframes(wav.getnframes())
        samples = struct.unpack("<%dh" % (len(frames) // 2), frames)
        self.assertGreater(samples[0], 10000)
        self.assertLess(abs(samples[-1]), 100)

    def test_non_pcm16_not_claimed_faded(self):
        original = make_wav(3, width=1)
        data, truncated = bed.fade_wav(original, 1)
        self.assertFalse(truncated)
        self.assertEqual(data, original)

    def test_model_normalization(self):
        self.assertEqual(bed.normalize_model("koboldcpp/Foo.gguf"), "Foo")

    def test_kokoro_start_and_verify(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            fake = td / "podman"
            fake.write_text("#!/bin/sh\ntouch \"$HOME/started\"\n")
            fake.chmod(0o755)
            old_podman, old_up, old_home = bed.PODMAN, bed.kokoro_up, os.environ.get("HOME")
            try:
                bed.PODMAN = str(fake)
                bed.kokoro_up = lambda: (td / "started").exists()
                os.environ["HOME"] = str(td)
                bed.ensure_kokoro()
                self.assertTrue((td / "started").exists())
            finally:
                bed.PODMAN, bed.kokoro_up = old_podman, old_up
                if old_home is not None:
                    os.environ["HOME"] = old_home

    def test_interactive_minimal_prompts(self):
        answers = iter(["a quiet seed", "30"])
        seen = {}
        old = {k: getattr(bed, k) for k in
               ("require_kobold", "latest_story", "new_story", "require_player",
                "ensure_kokoro", "run_story", "load_preferences",
                "save_preferences")}
        old_stdin = sys.stdin
        try:
            bed.require_kobold = lambda any_model=False: (bed.EXPECTED_MODEL, 24576)
            bed.latest_story = lambda: None
            bed.new_story = lambda seed, model: seen.setdefault("story", (seed, model))
            bed.require_player = lambda explicit=None: ["fake"]
            bed.ensure_kokoro = lambda: None
            bed.load_preferences = lambda: {}
            bed.save_preferences = lambda data: None
            bed.run_story = lambda story, ctx, minutes, *a, **k: seen.update(minutes=minutes) or 0
            sys.stdin = type("TTY", (), {"isatty": lambda self: True})()
            import builtins
            old_input = builtins.input
            builtins.input = lambda prompt="": next(answers)
            try:
                # A flag skips the menu; the old flagged prompts remain.
                self.assertEqual(bed.main(["--new"]), 0)
            finally:
                builtins.input = old_input
            self.assertEqual(seen["story"][0], "a quiet seed")
            self.assertEqual(seen["minutes"], 30)
        finally:
            sys.stdin = old_stdin
            for k, v in old.items():
                setattr(bed, k, v)


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        self.mock = Mock()
        self.player = self.home / "fake-player"
        self.player.write_text(
            "#!/usr/bin/env python3\n"
            "import json,os,sys,time\n"
            "log=os.environ['PLAYER_LOG']\n"
            "open(log,'a').write(json.dumps(['start',time.time(),sys.argv[1],os.path.getsize(sys.argv[1])])+'\\n')\n"
            "time.sleep(float(os.environ.get('PLAYER_SLEEP','0.15')))\n"
            "open(log,'a').write(json.dumps(['end',time.time()])+'\\n')\n"
            "sys.exit(int(os.environ.get('PLAYER_EXIT','0')))\n")
        self.player.chmod(0o755)

    def tearDown(self):
        self.mock.close()
        self.tmp.cleanup()

    def env(self, **extra):
        env = dict(os.environ)
        env.update({
            "HOME": str(self.home),
            "AI_KOBOLD_URL": self.mock.url,
            "AI_KOKORO_URL": self.mock.url,
            "AI_BEDTIME_DIR": str(self.home / "ai" / "bedtime"),
            "AI_BEDTIME_PLAYER": str(self.player),
            "PLAYER_LOG": str(self.home / "player.log"),
            "AI_BEDTIME_RETRY_SECONDS": "3",
            "AI_BEDTIME_RETRY_DELAY": "0.02",
        })
        env.update(extra)
        return env

    def run_cli(self, *args, **extra):
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args], env=self.env(**extra),
            capture_output=True, text=True, timeout=20)

    def story(self):
        dirs = [d for d in (self.home / "ai" / "bedtime").iterdir()
                if d.is_dir()]
        self.assertEqual(len(dirs), 1)
        return dirs[0]

    def test_end_to_end_transcript_state_and_payloads(self):
        result = self.run_cli("--new", "--seed", "rainy theater", "--minutes", "0.025")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        story = self.story()
        self.assertTrue((story / "story.txt").read_text())
        state = json.loads((story / "state.json").read_text())
        self.assertGreater(state["spoken_chars"], 0)
        gen = self.mock.generations[0][1]
        self.assertEqual(gen["max_context_length"], 24576)
        self.assertIn("rainy theater", gen["prompt"])
        tts = self.mock.tts[0][1]
        self.assertEqual(tts["voice"], "af_heart")
        self.assertEqual(tts["response_format"], "wav")
        self.assertLessEqual(tts["speed"], 0.92)
        self.assertGreater(tts["speed"], 0.85)
        self.assertFalse(tts["stream"])

    def test_prefetch_while_playing(self):
        result = self.run_cli("--new", "--minutes", "0.04", PLAYER_SLEEP="0.6")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        events = [json.loads(x) for x in (self.home / "player.log").read_text().splitlines()]
        first_end = next(e[1] for e in events if e[0] == "end")
        self.assertGreaterEqual(sum(t < first_end for t, _ in self.mock.tts), 2)

    def test_partial_across_generations_and_resume(self):
        self.mock.passages = [passage(1) + " The rain kept",
                              "falling softly over the marquee. " + passage(2)]
        first = self.run_cli("--new", "--minutes", "0.02", PLAYER_SLEEP="0.05")
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        story = self.story()
        # Force consumption of the partial by a second, longer resumed run.
        second = self.run_cli("--resume", "--minutes", "0.05", PLAYER_SLEEP="0.03")
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        self.assertIn("rain kept falling", (story / "story.txt").read_text())

    def test_resume_does_not_replay_spoken_start(self):
        self.run_cli("--new", "--minutes", "0.02", PLAYER_SLEEP="0.05")
        first_text = self.mock.tts[0][1]["input"]
        self.mock.tts.clear()
        result = self.run_cli("--resume", "--minutes", "0.02", PLAYER_SLEEP="0.05")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(self.mock.tts)
        self.assertNotEqual(self.mock.tts[0][1]["input"], first_text)

    def test_wrong_model_refuses_and_any_model_works(self):
        # Any-model is the default (Jimi, 2026-12-30); --strict-model
        # is the Rocinante-or-refuse path.
        self.mock.model = "unholy-v2-13b.Q4_K_M"
        result = self.run_cli("--strict-model", "--new",
                              "--minutes", "0.02")
        self.assertEqual(result.returncode, 2)
        self.assertIn("ai-load Rocinante", result.stderr)
        self.assertIn("Nothing was stopped", result.stderr)
        self.assertFalse((self.home / "ai" / "bedtime").exists())
        result = self.run_cli("--new", "--minutes", "0.02")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_down_and_check_exit_zero(self):
        env = self.env(AI_KOBOLD_URL="http://127.0.0.1:1",
                       AI_KOKORO_URL="http://127.0.0.1:1")
        check = subprocess.run([sys.executable, str(SCRIPT), "--check"],
                               env=env, capture_output=True, text=True)
        self.assertEqual(check.returncode, 0)
        self.assertIn("KoboldCpp: down", check.stdout)
        self.assertIn("nothing was started", check.stdout)
        run = subprocess.run([sys.executable, str(SCRIPT), "--minutes", "1"],
                             env=env, capture_output=True, text=True)
        self.assertEqual(run.returncode, 2)
        self.assertIn("ai-load Rocinante", run.stderr)

    def test_dry_run_no_tts_or_save(self):
        result = self.run_cli("--dry-run", "--seed", "dry seed")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Lantern", result.stdout)
        self.assertEqual(self.mock.tts, [])
        self.assertFalse((self.home / "ai" / "bedtime").exists())

    def test_tts_failure_preserves_transcript(self):
        self.mock.fail_tts = True
        result = self.run_cli("--new", "--minutes", "1")
        self.assertEqual(result.returncode, 2)
        self.assertIn("Kokoro TTS failed", result.stderr)
        self.assertTrue((self.story() / "story.txt").read_text())

    def test_player_failure_preserves_transcript(self):
        result = self.run_cli("--new", "--minutes", "1", PLAYER_EXIT="7")
        self.assertEqual(result.returncode, 2)
        self.assertIn("Audio player", result.stderr)
        self.assertTrue((self.story() / "story.txt").read_text())

    def test_ctrl_c_clean_and_chunk_unspoken(self):
        proc = subprocess.Popen(
            [sys.executable, str(SCRIPT), "--new", "--minutes", "5"],
            env=self.env(PLAYER_SLEEP="5"), stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True)
        deadline = time.time() + 5
        while time.time() < deadline and not (self.home / "player.log").exists():
            time.sleep(0.05)
        proc.send_signal(signal.SIGINT)
        out, _ = proc.communicate(timeout=5)
        self.assertEqual(proc.returncode, 130, out)
        state = json.loads((self.story() / "state.json").read_text())
        self.assertEqual(state["spoken_chars"], 0)

    def test_install_backup_permissions(self):
        target = self.home / ".local" / "bin" / "ai-bedtime"
        target.parent.mkdir(parents=True)
        target.write_text("old version\n")
        result = subprocess.run(["bash", str(HERE / "install.sh")],
                                env=self.env(), capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((target.parent / "ai-bedtime.old").read_text(), "old version\n")
        self.assertTrue(os.access(target, os.X_OK))
        self.assertIn("Nothing was started", result.stdout)



class FeatureUnitTests(unittest.TestCase):
    def make_story(self, td):
        story = bed.Story(Path(td) / "s", {"seed": "seed",
                                           "spoken_chars": 0}, "")
        story.dir.mkdir(parents=True)
        story.story_path.touch()
        story.save_state()
        return story

    def test_parse_speakers_clean_offsets_and_ambiguous(self):
        raw = ('Rain fell. Mara said, [[Mara]] "The rain sounds nice." '
               'Then [[Ghost]] unquoted words drifted on.')
        clean, spans = bed.parse_speakers(raw)
        self.assertNotIn("[[", clean)
        self.assertEqual(len(spans), 1)
        self.assertEqual(clean[spans[0]["start"]:spans[0]["end"]],
                         '"The rain sounds nice."')
        self.assertEqual(spans[0]["speaker"], "Mara")

    def test_character_voice_stable_and_persisted(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            first = story.voice_for("Mara", "af_heart")
            self.assertNotEqual(first, "af_heart")
            self.assertEqual(story.voice_for("mara", "af_heart"), first)
            again = bed.load_story(story.dir)
            self.assertEqual(again.voice_for("Mara", "af_heart"), first)

    def test_sleep_curve(self):
        c = bed.Controls(60)
        early = (c.sleep_speed(), c.sleep_gain(), c.phase_guidance())
        c.deadline = time.monotonic() + c.total * 0.05
        self.assertLess(c.sleep_speed(), early[0])
        self.assertLess(c.sleep_gain(), early[1])
        self.assertIn("nearly still", c.phase_guidance())
        self.assertIn("gentle momentum", early[2])

    def test_ambience_no_clipping_and_beds(self):
        loud = make_wav(0.5, amplitude=32000)
        for kind in ("rain", "train", "city"):
            c = bed.Controls(60, ambience=kind)
            out = bed.AmbienceMixer().process(loud, c)
            with wave.open(io.BytesIO(out), "rb") as wav:
                frames = wav.readframes(wav.getnframes())
            samples = struct.unpack("<%dh" % (len(frames) // 2), frames)
            self.assertLessEqual(max(abs(x) for x in samples), 32767)
            self.assertNotEqual(out, loud)
            # bed stays low: silent voice + ambience is quiet
            quiet = bed.AmbienceMixer().process(make_wav(0.5, amplitude=0), c)
            with wave.open(io.BytesIO(quiet), "rb") as wav:
                q = wav.readframes(wav.getnframes())
            qs = struct.unpack("<%dh" % (len(q) // 2), q)
            self.assertLess(max(abs(x) for x in qs), 4000)
            self.assertGreater(max(abs(x) for x in qs), 50)

    def test_volume_and_non_pcm16_passthrough(self):
        c = bed.Controls(60, volume=0.5)
        out = bed.AmbienceMixer().process(make_wav(0.2, amplitude=20000), c)
        with wave.open(io.BytesIO(out), "rb") as wav:
            frames = wav.readframes(wav.getnframes())
        self.assertLess(max(struct.unpack("<%dh" % (len(frames) // 2),
                                          frames)), 11000)
        original = make_wav(0.2, width=1)
        self.assertEqual(bed.AmbienceMixer().process(original, c), original)

    def test_narrator_presets_and_voice_fallback(self):
        c = bed.Controls(60, narrator="calm-male")
        self.assertEqual(c.voice, "am_michael")
        old = bed._VOICES_CACHE
        try:
            bed._VOICES_CACHE = ({"af_heart"}, True)
            self.assertEqual(bed.resolve_voice("am_adam"), "af_heart")
        finally:
            bed._VOICES_CACHE = old

    def test_tag_loop_commands_and_persistence(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            controls = bed.Controls(60)
            bed.tag_input_loop(
                story, threading.Event(),
                io.StringIO("\nrain, jazz\n/tags\n/pause\n/resume\n"),
                controls)
            self.assertEqual(story.tags, "rain, jazz")
            self.assertFalse(controls.paused)
            self.assertEqual(bed.load_story(story.dir).tags, "rain, jazz")
            bed.tag_input_loop(story, threading.Event(),
                               io.StringIO("/clear\n"), controls)
            self.assertEqual(story.tags, "")

    def test_bible_update_and_failure_keeps_old(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            story.append(long_passage(1))
            old = bed.http_json
            try:
                bed.http_json = lambda *a, **k: {"results": [{"text":
                    'noise {"characters":["Mara - clerk"],"places":["theater"],'
                    '"promises":["warm room"],"current_scene":"Rain."} tail'}]}
                self.assertTrue(bed.update_bible(story))
                self.assertIn("Mara", story.bible_text())
                bed.http_json = lambda *a, **k: (_ for _ in ()).throw(
                    bed.BedtimeError("down"))
                self.assertFalse(bed.update_bible(story))
                self.assertIn("Mara", story.bible_text())
            finally:
                bed.http_json = old

    def test_prompt_carries_bible_tags_guidance_mitsumi(self):
        prompt = bed.build_prompt("seed", "Story so far.", 24576,
                                  tags="jazz", bible="Characters: Mara",
                                  guidance="Late: very slow.",
                                  narrator="mitsumi")
        for needle in ("Mara", "jazz", "very slow", "Mitsumi", "[[Mara]]"):
            self.assertIn(needle, prompt)

    def test_premature_producer_is_explicit_error(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            old = bed.producer
            try:
                bed.producer = lambda *a: None
                with self.assertRaises(bed.BedtimeError) as caught:
                    bed.run_story(story, 24576, 1, "af_heart", 0.92,
                                  ["true"], input_stream=False)
                self.assertIn("before the time limit", str(caught.exception))
            finally:
                bed.producer = old

    def test_real_pause_freezes_player(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            player = td / "p"
            player.write_text("#!/usr/bin/env python3\nimport os,time\n"
                              "open(%r,'w').write(str(os.getpid()))\n"
                              "time.sleep(1.2)\n" % str(td / "pid"))
            player.chmod(0o755)
            controls = bed.Controls(60)
            thread = threading.Thread(
                target=bed.play_audio,
                args=([str(player)], make_wav(0.2), td, 1, controls))
            thread.start()
            for _ in range(50):
                if (td / "pid").exists():
                    break
                time.sleep(0.05)
            pid = (td / "pid").read_text()
            controls.set_paused(True)
            time.sleep(0.3)
            state = Path("/proc/%s/stat" % pid).read_text().split()[2]
            self.assertEqual(state, "T")
            controls.set_paused(False)
            thread.join(timeout=5)
            self.assertFalse(thread.is_alive())

    def test_phone_auth_controls_and_bounds(self):
        import urllib.error
        import urllib.request
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            controls = bed.Controls(60)
            server, url = bed.start_phone_server(
                story, controls, port=0, bind="127.0.0.1")
            try:
                base, token = url.split("/?t=")
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    urllib.request.urlopen(base + "/api/status", timeout=5)
                self.assertEqual(caught.exception.code, 401)
                with self.assertRaises(urllib.error.HTTPError):
                    urllib.request.urlopen(base + "/../state.json?t=" + token,
                                           timeout=5)
                status = json.loads(urllib.request.urlopen(
                    base + "/api/status?t=" + token, timeout=5).read())
                self.assertIn("minutes_left", status)
                for action, value in (("pause", None), ("tags", "jazz rain"),
                                      ("volume", 0.4), ("ambience", "rain"),
                                      ("narrator", "warm"),
                                      ("voices", False), ("resume", None)):
                    req = urllib.request.Request(
                        base + "/api/control?t=" + token, method="POST",
                        data=json.dumps({"action": action,
                                         "value": value}).encode(),
                        headers={"Content-Type": "application/json"})
                    json.loads(urllib.request.urlopen(req, timeout=5).read())
                self.assertEqual(story.tags, "jazz rain")
                self.assertEqual(controls.ambience, "rain")
                self.assertEqual(controls.voice, "af_bella")
                self.assertFalse(controls.voices_enabled)
                self.assertFalse(controls.paused)
                big = urllib.request.Request(
                    base + "/api/control?t=" + token, method="POST",
                    data=b"x" * 17000)
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    urllib.request.urlopen(big, timeout=5)
                self.assertEqual(caught.exception.code, 413)
            finally:
                server.shutdown()
                server.server_close()


class ReliabilityIntegrationTests(unittest.TestCase):
    setUp = IntegrationTests.setUp
    tearDown = IntegrationTests.tearDown
    env = IntegrationTests.env
    run_cli = IntegrationTests.run_cli
    story = IntegrationTests.story

    def test_queue_full_producer_error_is_not_swallowed(self):
        # The live v1 failure shape: first block plays, queue is full when
        # generation dies for good. Must surface an error, never Done.
        self.mock.passages = [long_passage(1)]
        self.mock.gen_fail_after = 1
        result = self.run_cli("--new", "--minutes", "2", PLAYER_SLEEP="0.4",
                              AI_BEDTIME_RETRY_SECONDS="0.3")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("KoboldCpp could not produce", result.stderr)
        self.assertNotIn("Done.", result.stdout)
        self.assertTrue((self.story() / "story.txt").read_text())

    def test_eos_short_and_repeated_samples_recover(self):
        self.mock.passages = [passage(1), "", "Short.", passage(1),
                              passage(2)]
        result = self.run_cli("--new", "--minutes", "0.09",
                              PLAYER_SLEEP="0.04")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        text = (self.story() / "story.txt").read_text()
        self.assertIn("Lantern 2-", text)
        self.assertIn("generation retry", result.stdout)
        seeds = [p["sampler_seed"] for _, p in self.mock.generations]
        self.assertEqual(len(seeds), len(set(seeds)))
        self.assertTrue(any("Continuation guidance" in p["prompt"]
                            for _, p in self.mock.generations))

    def test_transient_tts_failures_recover(self):
        self.mock.tts_failures = 2
        result = self.run_cli("--new", "--minutes", "0.04",
                              PLAYER_SLEEP="0.04")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Kokoro retry", result.stdout)

    def test_character_voices_and_clean_transcript(self):
        self.mock.passages = [
            'Rain softened the neon outside the old theater doors. '
            'Mara smiled and said, [[Mara]] "Come in out of the rain, '
            'the kettle is already warm." The stagehand followed her '
            'into the amber lobby where posters slept under glass. '
            + long_passage(3, 6)]
        result = self.run_cli("--new", "--minutes", "0.08",
                              PLAYER_SLEEP="0.03")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        story = self.story()
        self.assertNotIn("[[", (story / "story.txt").read_text())
        state = json.loads((story / "state.json").read_text())
        self.assertIn("Mara", state["voices"])
        self.assertTrue(state["voice_spans"])
        voices = [p["voice"] for _, p in self.mock.tts]
        self.assertIn(state["voices"]["Mara"], voices)
        self.assertIn("af_heart", voices)

    def test_bible_built_and_fed_back(self):
        result = self.run_cli("--new", "--minutes", "0.12",
                              PLAYER_SLEEP="0.03",
                              AI_BEDTIME_BIBLE_CHARS="400")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(self.mock.bible_calls)
        state = json.loads((self.story() / "state.json").read_text())
        self.assertIn("Mara", json.dumps(state["bible"]))
        self.assertTrue(any("Story bible" in p["prompt"]
                            for _, p in self.mock.generations))

    def test_narrator_ambience_phone_and_preferences(self):
        result = self.run_cli("--new", "--minutes", "0.04", "--narrator",
                              "calm-male", "--ambience", "rain", "--phone",
                              "--phone-port", "0", PLAYER_SLEEP="0.04")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.mock.tts[0][1]["voice"], "am_michael")
        self.assertIn("Phone controls", result.stdout)
        self.assertIn("/?t=", result.stdout)
        prefs = json.loads((self.home / "ai" / "bedtime" /
                            "preferences.json").read_text())
        self.assertEqual(prefs["ambience"], "rain")
        self.assertEqual(prefs["narrator"], "calm-male")

    def test_phone_start_flag_auto_starts_and_prints_link(self):
        # ai-hub Custom Start spawns detached with --phone-start and
        # a --seed-file; the phone link must print at story start.
        seed_file = self.home / "seed.txt"
        seed_file.write_text("##TITLE## Lantern Gate\n"
                             "##CAST## Mara, Jon\n"
                             "##STORY## Mara finds a brass lantern.\n"
                             "##END##\n")
        result = self.run_cli("--new", "--mode", "adventure",
                              "--heat", "clean", "--minutes", "0.04",
                              "--seed-file", str(seed_file),
                              "--phone-start", "--phone-port", "0",
                              PLAYER_SLEEP="0.04")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Phone controls", result.stdout)
        self.assertIn("/?t=", result.stdout)
        self.assertIn("Spec sections picked up", result.stdout)

    def test_live_tags_steer_later_generation(self):
        self.mock.gen_delay = 0.25
        old = (bed.KOBOLD_URL, bed.KOKORO_URL, bed.BASE_DIR)
        old_env = dict(os.environ)
        try:
            bed.KOBOLD_URL = bed.KOKORO_URL = self.mock.url
            bed.BASE_DIR = self.home / "ai" / "bedtime"
            os.environ.update({"PLAYER_LOG": str(self.home / "player.log"),
                               "PLAYER_SLEEP": "0.05",
                               "AI_BEDTIME_RETRY_DELAY": "0.02"})
            story = bed.new_story("rainy theater", bed.EXPECTED_MODEL)

            class SlowInput:
                def __init__(self):
                    self.done = False

                def readline(self):
                    if self.done:
                        return ""
                    self.done = True
                    time.sleep(0.1)
                    return "midnight jazz, warm ramen\n"

            controls = bed.Controls(0.07)
            self.assertEqual(bed.run_story(
                story, 24576, 0.07, "af_heart", 0.92, [str(self.player)],
                input_stream=SlowInput(), controls=controls), 0)
            self.assertEqual(story.tags, "midnight jazz, warm ramen")
            self.assertTrue(any("warm ramen" in p["prompt"]
                                for _, p in self.mock.generations))
        finally:
            bed.KOBOLD_URL, bed.KOKORO_URL, bed.BASE_DIR = old
            os.environ.clear()
            os.environ.update(old_env)


class OverlapCorrectionTests(unittest.TestCase):
    setUp = IntegrationTests.setUp
    tearDown = IntegrationTests.tearDown
    env = IntegrationTests.env
    run_cli = IntegrationTests.run_cli
    story = IntegrationTests.story
    make_story = FeatureUnitTests.make_story

    def test_eight_empty_then_good_without_long_backoff(self):
        calls = []
        old = bed.generate_once
        old_env = os.environ.get("AI_BEDTIME_RETRY_DELAY")
        try:
            os.environ["AI_BEDTIME_RETRY_DELAY"] = "1"
            def fake(seed, text, context=None, attempt=0, **kw):
                calls.append(attempt)
                return "" if len(calls) <= 8 else passage(9)
            bed.generate_once = fake
            started = time.time()
            self.assertIn("Lantern 9", bed.generate_passage("s", "Rain fell."))
            self.assertLess(time.time() - started, 2.0)
            self.assertEqual(calls, list(range(9)))
        finally:
            bed.generate_once = old
            if old_env is None:
                os.environ.pop("AI_BEDTIME_RETRY_DELAY", None)
            else:
                os.environ["AI_BEDTIME_RETRY_DELAY"] = old_env

    def test_http_failures_still_back_off(self):
        delays, calls = [], []
        old = (bed.generate_once, bed.wait_retry)
        old_env = os.environ.get("AI_BEDTIME_RETRY_DELAY")
        try:
            os.environ["AI_BEDTIME_RETRY_DELAY"] = "1"
            def fake(*a, **kw):
                calls.append(1)
                if len(calls) <= 3:
                    raise bed.BedtimeError("HTTP 500")
                return passage(4)
            bed.generate_once = fake
            bed.wait_retry = lambda stop, delay, deadline: delays.append(delay)
            bed.generate_passage("s", "Rain.")
            self.assertEqual(delays, [1.0, 2.0, 4.0])
        finally:
            bed.generate_once, bed.wait_retry = old
            if old_env is None:
                os.environ.pop("AI_BEDTIME_RETRY_DELAY", None)
            else:
                os.environ["AI_BEDTIME_RETRY_DELAY"] = old_env

    def test_strategy_payloads_and_corrections(self):
        payloads = []
        old = bed.http_json
        try:
            bed.http_json = lambda m, u, p=None, timeout=5: (
                payloads.append(p) or {"results": [{"text": passage(1)}]})
            text = (long_passage(1, 30) + " ") * 8
            for attempt in (0, 3, 5):
                bed.generate_once("seed", text, 24576, attempt,
                                  corrections=["her name is Mara"])
            self.assertIn("</s>", payloads[0]["stop_sequence"])
            self.assertNotIn("</s>", payloads[1]["stop_sequence"])
            self.assertLess(len(payloads[2]["prompt"]),
                            len(payloads[0]["prompt"]))
            self.assertTrue(all("her name is Mara" in p["prompt"]
                                for p in payloads))
            self.assertTrue(all("min_length" not in p for p in payloads))
        finally:
            bed.http_json = old

    def test_corrections_persistence_commands_and_precedence(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            bed.tag_input_loop(story, threading.Event(), io.StringIO(
                "/fix her name is Mara, not Maria\n"
                "/correct less dialogue\n/fixes\n/unfix 1\n"),
                bed.Controls(60))
            self.assertEqual(story.corrections, ["less dialogue"])
            self.assertEqual(bed.load_story(story.dir).corrections,
                             ["less dialogue"])
            for i in range(25):
                story.add_correction("rule %d" % i, invalidate=False)
            self.assertEqual(len(story.corrections), 20)
            story.remove_correction("all")
            self.assertEqual(story.corrections, [])
            prompt = bed.build_prompt(
                "seed", "Maria spoke.", bible="Characters: Maria",
                tags="more dialogue",
                corrections=["her name is Mara", "less dialogue"])
            self.assertGreater(prompt.index("AUTHORITATIVE CORRECTIONS"),
                               prompt.index("more dialogue"))
            self.assertIn("override the seed", prompt)
            self.assertIn("Do not mention", prompt)

    def test_correction_drops_only_uncommitted_lookahead(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            story.append("A" * 100 + ". " + "B" * 298 + ". " + "C" * 600 + ".")
            story.mark_spoken(100)
            story.state["voice_spans"] = [
                {"start": 350, "end": 500, "speaker": "Mara"},
                {"start": 500, "end": 600, "speaker": "Ghost"}]
            pipeline = bed.Pipeline(400)
            story._pipeline = pipeline
            kept, dropped = story.add_correction("drop the stranger")
            self.assertEqual(len(story.text), 400)
            self.assertGreater(dropped, 500)
            self.assertEqual(story.spoken, 100)
            self.assertEqual(pipeline.epoch, 1)
            self.assertEqual(story.voice_spans()[0]["end"], 400)
            self.assertEqual(len(story.voice_spans()), 1)
            self.assertEqual(len(story.story_path.read_text()), 400)

    def test_inflight_stale_passage_discarded(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            pipeline = bed.Pipeline(0)
            story._pipeline = pipeline
            calls = []
            old = bed.generate_passage
            try:
                def fake(*a, **kw):
                    calls.append(kw.get("corrections"))
                    if len(calls) == 1:
                        story.add_correction("her name is Mara")
                        return "OLDSTALE. " + passage(1)
                    return long_passage(7, 30)
                bed.generate_passage = fake
                controls = bed.Controls(0.02)
                thread = threading.Thread(
                    target=bed._writer,
                    args=(story, 24576, controls, threading.Event(),
                          bed.queue.Queue(), pipeline, {}))
                thread.start()
                thread.join(3)
                self.assertNotIn("OLDSTALE", story.text)
                self.assertIn("Window 7-", story.text)
                self.assertEqual(calls[1], ["her name is Mara"])
            finally:
                bed.generate_passage = old

    def test_bible_never_runs_when_buffer_urgent(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            story.append(long_passage(1, 40))
            old = bed.update_bible
            try:
                bed.update_bible = lambda *a: True
                self.assertFalse(bed.maybe_update_bible(
                    story, 24576, queued=6, unspoken=200))
                self.assertTrue(bed.maybe_update_bible(
                    story, 24576, queued=6, unspoken=3000))
            finally:
                bed.update_bible = old

    def test_phone_corrections_separate_from_tags(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            controls = bed.Controls(60)
            bed.apply_phone_control(story, controls, "tags", "jazz")
            data = bed.apply_phone_control(
                story, controls, "correction", "keep it cozy")
            self.assertEqual(data["tags"], "jazz")
            self.assertEqual(data["corrections"], ["keep it cozy"])
            data = bed.apply_phone_control(story, controls, "unfix", "1")
            self.assertEqual(data["corrections"], [])
            self.assertIn("Corrections (persistent", bed.PHONE_HTML)

    def test_writer_runs_ahead_during_first_chunk(self):
        result = self.run_cli("--new", "--minutes", "0.04",
                              PLAYER_SLEEP="0.7")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        events = [json.loads(x) for x in
                  (self.home / "player.log").read_text().splitlines()]
        first_end = next(e[1] for e in events if e[0] == "end")
        self.assertGreaterEqual(
            sum(t < first_end for t, _ in self.mock.generations), 3)
        story = self.story()
        state = json.loads((story / "state.json").read_text())
        self.assertGreaterEqual(
            len((story / "story.txt").read_text()) - state["spoken_chars"],
            2000)

    def test_launch_fix_persists_and_reaches_prompt(self):
        result = self.run_cli(
            "--new", "--minutes", "0.03", "--fix",
            "her name is Mara, not Maria", "--fix", "less dialogue",
            PLAYER_SLEEP="0.04")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        state = json.loads((self.story() / "state.json").read_text())
        self.assertEqual(state["corrections"],
                         ["her name is Mara, not Maria", "less dialogue"])
        self.assertTrue(any("AUTHORITATIVE CORRECTIONS" in p["prompt"]
                            for _, p in self.mock.generations))
        self.mock.generations.clear()
        result = self.run_cli("--resume", "--minutes", "0.03",
                              PLAYER_SLEEP="0.04")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


class LiveHangRegressionTests(unittest.TestCase):
    """Jimi's 2026-12-14 live hang: exact offsets, names, correction."""

    make_story = FeatureUnitTests.make_story

    def run_tts_once(self, story, synthesize):
        stop = threading.Event()
        pipeline = bed.Pipeline(story.spoken)
        errors = {}
        old = bed.synthesize
        bed.synthesize = synthesize
        try:
            thread = threading.Thread(
                target=bed._tts,
                args=(story, bed.Controls(60), stop, bed.queue.Queue(),
                      pipeline, errors), daemon=True)
            thread.start()
            thread.join(3)
        finally:
            bed.synthesize = old
        self.assertFalse(thread.is_alive(), "TTS hung without progress")
        self.assertEqual(errors, {})
        return stop, pipeline

    def test_exact_whitespace_before_dialogue_span_does_not_hang(self):
        self.assertEqual(bed.take_chunk(" ", force=True), ("", 1))
        self.assertEqual(bed.take_chunk(" \n\t"), ("", 3))
        self.assertIsNone(bed.take_chunk(""))
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            dialogue = '"I am the only thing that keeps you sane!!!!"'
            self.assertEqual(len(dialogue), 45)
            text = "A" * 3676 + ". " + dialogue
            text += (" Then the buffered story kept going." * 200)
            story.text = text[:7784]
            story.state["spoken_chars"] = 3677
            story.state["voice_spans"] = [
                {"start": 3678, "end": 3723, "speaker": "Noodle"}]
            story.story_path.write_text(story.text)
            story.save_state()
            self.assertEqual(story.text[3677], " ")
            heard = []
            stop_box = []
            def fake(text, *a, **kw):
                heard.append(text)
                stop_box[0].set()
                return make_wav()
            # run_tts_once creates the event; capture it via synthesize kw.
            def capturing(text, voice, speed, deadline=None, stop=None,
                          fallback_voice=None):
                stop_box.append(stop)
                return fake(text)
            _stop, pipeline = self.run_tts_once(story, capturing)
            self.assertEqual(heard, [dialogue])
            self.assertEqual(pipeline.committed, 3723)

    def test_tts_zero_progress_and_forced_none_guards(self):
        for mode in ("none", "zero", "over"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as td:
                story = self.make_story(td)
                story.text = ' "Hi there." The rest was buffered.'
                story.state["voice_spans"] = [
                    {"start": 1, "end": 12, "speaker": "Noodle"}]
                story.story_path.write_text(story.text)
                story.save_state()
                original = bed.take_chunk
                calls = []
                def broken(buffer, max_chars=bed.TTS_CHARS, force=False):
                    calls.append(buffer)
                    if mode == "none":
                        return None
                    if len(calls) == 1:
                        return ("", 0 if mode == "zero" else 999)
                    return original(buffer, max_chars, force)
                heard, warnings = [], []
                old_status = bed.status
                bed.take_chunk = broken
                bed.status = warnings.append
                try:
                    def fake(text, voice, speed, deadline=None, stop=None,
                             fallback_voice=None):
                        heard.append(text)
                        stop.set()
                        return make_wav()
                    self.run_tts_once(story, fake)
                finally:
                    bed.take_chunk, bed.status = original, old_status
                self.assertEqual(heard, ['"Hi there."'])
                self.assertTrue(any("instead of hanging" in w or
                                    "forcing safe" in w for w in warnings))

    def test_marker_names_in_narration_are_not_eaten(self):
        raw = ('"The what now?" interrupted [[Vex]], eyes narrowing '
               'suspiciously. Noodle cowered under [[Vex]]\'s piercing '
               'glare. "You think I NEED you?" spat [[Vex]], kicking '
               'Noodle. Then [[Noodle]] unquoted words drifted on. '
               '[[Noodle]] "I help!"')
        clean, spans = bed.parse_speakers(raw)
        self.assertIn("interrupted Vex, eyes", clean)
        self.assertIn("under Vex's piercing glare", clean)
        self.assertIn("spat Vex, kicking", clean)
        self.assertIn("Then Noodle unquoted", clean)
        self.assertNotIn("[[", clean)
        # Unmarked lines next to a speech verb + known marker name
        # are now attributed too (Dec 29 voice fix).
        self.assertEqual([sp["speaker"] for sp in spans],
                         ["Vex", "Vex", "Noodle"])
        self.assertEqual(clean[spans[-1]["start"]:spans[-1]["end"]],
                         '"I help!"')
        clean, spans = bed.parse_speakers('[[Vex]] "an unclosed shout')
        self.assertEqual(clean, 'Vex "an unclosed shout')
        self.assertEqual(spans, [])

    def test_long_correction_is_never_silently_truncated(self):
        exact = ("completely nonsexual, no romance or pornographic "
                 "content; explicit means profanity and gross cartoon "
                 "humor only. Vex and Noodle are not buddies: Vex is "
                 "contemptuous and never learns, treats failure as proof "
                 "of genius, Noodle is cheerfully destructive, the "
                 "neighbor is adversarial. No lessons, warmth, friendship "
                 "arc, existing characters, quotes, or catchphrases")
        self.assertEqual(len(exact), 361)  # old [:300] cut at "warmth,"
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            story.add_correction(exact, invalidate=False)
            self.assertEqual(bed.load_story(story.dir).corrections, [exact])
            self.assertIn("or catchphrases", bed.build_prompt(
                "seed", "It began.", corrections=story.corrections))
            phone = exact + " Phone controls must not clip this either."
            data = bed.apply_phone_control(story, bed.Controls(60),
                                           "correction", phone)
            self.assertIn(phone, data["corrections"])
            before = story.corrections
            with self.assertRaisesRegex(bed.BedtimeError,
                                        "not saved or truncated"):
                story.add_correction("x" * (bed.MAX_CORRECTION_CHARS + 1))
            self.assertEqual(story.corrections, before)
            bed.tag_input_loop(story, threading.Event(), io.StringIO(
                "/fix " + "y" * (bed.MAX_CORRECTION_CHARS + 1) +
                "\n/fix still alive\n"), bed.Controls(60))
            self.assertIn("still alive", story.corrections)


    def test_cartoon_styles_cast_agnostic_selectable_persisted(self):
        needles = {
            "dilworth": ("folk-horror", "simple horrible", "Sparse dialogue",
                         "dream logic", "melancholy"),
            "culdesac": ("scam-economy", "worthless obsession",
                         "cardboard-and-junk", "never fixed roles",
                         "Nobody gets rich"),
            "vaudeville": ("puns", "anachronisms", "in-world",
                           "short bursts", "too clever"),
            "grossout": ("Extreme", "food horror", "trembling",
                         "Retro announcer", "no actual gore"),
            "harbor": ("storybook innocence", "wherever the seed",
                       "tall tales", "old-timey", "deeply unwell"),
            "mundane": ("ordinary errand", "deadpan clerks",
                        "machines with feelings", "small humiliations",
                        "understates"),
        }
        forbidden = re.compile(
            r"\b(Courage|Muriel|Eustace|Nowhere|farmhouse|dog|Ed|Edd|Eddy|"
            r"jawbreakers?|Yakko|Wakko|Dot|Animaniacs|Ren|Stimpy|"
            r"chihuahua|cat|Flapjack|K'nuckles|Stormalong|whale|Rocko|"
            r"Heffer|Filburt|wallaby|trio|kids|children|teenagers?|"
            r"schoolchildren|seaside|suburb)\b|cul-de-sac|water tower|"
            r"O-Town", re.I)
        self.assertEqual(bed.CARTOON_STYLES, tuple(needles))
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            for style, words in needles.items():
                with self.subTest(style=style):
                    prompts = [bed.build_prompt(
                        "two adult bakers and a broken oven",
                        "The oven clicked.", 24576, style=style,
                        corrections=["completely nonsexual"])]
                    prompts += [bed.build_episode_prompt(
                        "two adult bakers and a broken oven",
                        "The oven clicked.", style=style, variant=i)
                        for i in range(len(bed.EPISODE_HOOKS[style]))]
                    prompts += [bed.build_prompt(
                        "two adult bakers", "The oven clicked.",
                        style=style, nudge=n) for n in bed.NUDGES[style]]
                    for prompt in prompts:
                        self.assertIsNone(forbidden.search(prompt),
                                          forbidden.search(prompt))
                    for needle in words + (
                            "Rhythm only", "change nobody's age",
                            "no existing characters, quotes, catchphrases, "
                            "songs, or copied plots",
                            "no bracketed stage directions",
                            "Keep the language clean",
                            "Execute the %s rhythm now" % style):
                        self.assertIn(needle, prompts[0])
                    self.assertLess(len(bed.STYLES[style]), 950)
                    self.assertIn("Profanity and crude language are allowed",
                                  bed.build_prompt(
                                      "bakers", "It clicked.", style=style,
                                      tags="profanity allowed"))
                    self.assertEqual(
                        bed.parse_args(["--style", style]).style, style)
                    data = bed.apply_phone_control(
                        story, bed.Controls(60), "style", style)
                    self.assertEqual(data["style"], style)
                    self.assertEqual(bed.load_story(story.dir).style, style)
                    self.assertIn("<option>%s</option>" % style,
                                  bed.PHONE_HTML)


class EndingStyleTests(unittest.TestCase):
    setUp = IntegrationTests.setUp
    tearDown = IntegrationTests.tearDown
    env = IntegrationTests.env
    run_cli = IntegrationTests.run_cli
    story = IntegrationTests.story
    make_story = FeatureUnitTests.make_story

    EPISODE = ("The next night, Vex declared the neighbor's sprinkler a "
               "subterranean war engine and demanded Noodle bring him the "
               "forbidden wrench. Noodle brought a taco, three batteries, "
               "and a traffic cone wearing somebody else's pants. "
               "\"PERFECT,\" Vex screamed, because admitting a mistake "
               "was legally impossible in his magnificent empire.")

    def fake_kobold(self, responder):
        prompts = []
        old = bed.http_json
        def fake(method, url, payload=None, timeout=5):
            prompts.append(payload["prompt"])
            return {"results": [{"text": responder(payload["prompt"])}]}
        bed.http_json = fake
        self.addCleanup(setattr, bed, "http_json", old)
        return prompts

    def test_ended_story_goes_straight_to_new_episode(self):
        prompts = self.fake_kobold(
            lambda p: self.EPISODE if "brand-new episode" in p else "")
        text = ("Vex built a moon laser out of a dryer and blamed Noodle "
                "when it folded the lawn. " * 8
                + "And so Vex learned that friendship was the real empire, "
                  "and all was well. The End.")
        out = bed.generate_passage(
            "Vex and Noodle", text, 24576, tags="tacos, profanity allowed",
            bible="Characters: Vex - invader; Noodle - robot",
            corrections=["completely nonsexual"], style="vasquez")
        self.assertIn("next night", out)
        self.assertEqual(len(prompts), 1)  # no empty-tail hammering
        self.assertNotIn("The End", prompts[0])
        self.assertNotIn("friendship was the real empire", prompts[0])
        for needle in ("brand-new episode", "time jump", "Vex - invader",
                       "completely nonsexual", "No lessons",
                       "Profanity and crude language are allowed"):
            self.assertIn(needle, prompts[0])

    def test_three_empty_continuations_switch_to_episode(self):
        prompts = self.fake_kobold(
            lambda p: self.EPISODE if "brand-new episode" in p else "")
        out = bed.generate_passage("Vex", "Vex stared at the sprinkler.",
                                   style="comedy")
        self.assertIn("next night", out)
        self.assertEqual(len(prompts), 4)

    def test_empty_at_story_start_recovers_as_opening(self):
        prompts = self.fake_kobold(
            lambda p: self.EPISODE if "opening passage, beginning" in p
            else "")
        self.assertIn("next night",
                      bed.generate_passage("Vex", "", style="comedy"))
        self.assertEqual(len(prompts), 3)

    def test_empty_samples_are_capped_and_not_spammed(self):
        prompts = self.fake_kobold(lambda p: "")
        seen = io.StringIO()
        old = sys.stdout
        try:
            sys.stdout = seen
            with self.assertRaises(bed.BedtimeError) as caught:
                bed.generate_passage("Vex", "Vex plotted. The End.",
                                     style="comedy")
        finally:
            sys.stdout = old
        self.assertEqual(len(prompts), bed.MAX_REJECTED_SAMPLES)
        self.assertLessEqual(len(prompts), 18)
        self.assertIn("new-episode recovery", str(caught.exception))
        self.assertLessEqual(seen.getvalue().count("[ai-bedtime]"), 7)

    def test_ending_detection_and_nonterminal_context(self):
        self.assertTrue(bed.likely_ended("Stuff happened. The End."))
        self.assertTrue(bed.likely_ended(
            "Stuff. And so they learned peace and all was well."))
        self.assertFalse(bed.likely_ended("Vex screamed at a sprinkler."))
        self.assertNotIn("The End", bed.nonterminal_context(
            "Vex plotted loudly. All was well. The End."))

    def test_comedy_is_general_and_vasquez_is_distinct_opt_in(self):
        # Neutral seed/text: anything cast-shaped below could only have
        # come from the house style, hooks, nudges, or rhythm checklist.
        cast_words = ("alien", "conqueror", "robot", "neighbor",
                      "investigator", "sidekick", "villain", "empire",
                      "Vex", "Noodle")
        prompts = [bed.build_prompt(
            "two bakers and a broken oven", "The oven clicked.", 24576,
            tags="profanity allowed", style="comedy",
            corrections=["completely nonsexual"])]
        prompts += [bed.build_episode_prompt(
            "two bakers and a broken oven", "The oven clicked.",
            style="comedy", variant=i)
            for i in range(len(bed.EPISODE_HOOKS["comedy"]))]
        prompts += [bed.build_prompt(
            "two bakers", "The oven clicked.", style="comedy", nudge=n)
            for n in bed.NUDGES["comedy"]]
        for prompt in prompts:
            for absent in cast_words:
                self.assertNotIn(absent, prompt)
        prompt = prompts[0]
        for absent in ("Dialogue sparingly", "emotional weather warm",
                       "low stakes", "gentle momentum", "restful",
                       "grotesque", "meat-bodies"):
            self.assertNotIn(absent, prompt)
        for needle in ("General dialogue-heavy comedy", "Actual jokes",
                       "incompatible wants", "callbacks",
                       "friendly or otherwise", "do not invent a stock cast",
                       "short bursts", "interruptions"):
            self.assertIn(needle, prompt)
        self.assertGreater(prompt.index("Style (comedy)"),
                           prompt.index("Story so far:"))
        self.assertGreater(prompt.index("AUTHORITATIVE CORRECTIONS"),
                           prompt.index("Style (comedy)"))
        self.assertGreater(prompt.index("Execute the comedy rhythm now"),
                           prompt.index("AUTHORITATIVE CORRECTIONS"))
        self.assertLess(len(prompt) - prompt.index("Execute the comedy"),
                        650)  # rhythm checklist sits at generation point
        clean = bed.build_prompt("bakers", "The oven clicked.",
                                 style="comedy")
        self.assertIn("Keep the language clean", clean)

        grotesque = [bed.build_prompt(
            "two bakers and a broken oven", "The oven clicked.", 24576,
            tags="profanity allowed", style="vasquez",
            corrections=["completely nonsexual"])]
        grotesque += [bed.build_episode_prompt(
            "two bakers", "The oven clicked.", style="vasquez", variant=i)
            for i in range(len(bed.EPISODE_HOOKS["vasquez"]))]
        grotesque += [bed.build_prompt(
            "two bakers", "The oven clicked.", style="vasquez", nudge=n)
            for n in bed.NUDGES["vasquez"]]
        for prompt in grotesque:
            for absent in cast_words:
                self.assertNotIn(absent, prompt)
        for needle in ("Jhonen Vasquez-inspired", "spiky, angular, grotesque",
                       "whispered paranoia", "filthy meat-bodies",
                       "non sequiturs", "deranged", "ridiculous specific names",
                       "organ, slime, and garbage", "resets cartoonishly",
                       "No lessons", "screaming past each other",
                       "deadpan horrified counterline",
                       "no existing characters, quotes",
                       "Execute the vasquez rhythm now"):
            self.assertIn(needle, grotesque[0])
        self.assertIn("Keep the language clean", bed.build_prompt(
            "bakers", "The oven clicked.", style="vasquez"))
        cozy = bed.build_prompt("rain", "Rain fell.")
        self.assertIn("Dialogue sparingly", cozy)
        fantasy = bed.build_prompt("quest", "The road bent.", style="fantasy")
        self.assertIn("Light, humorous fantasy", fantasy)
        custom = bed.build_prompt("odd", "It began.", style="custom")
        self.assertIn("No house genre", custom)
        self.assertNotIn("Dialogue sparingly", custom)
        self.assertEqual(list(bed.STYLES),
                         ["cozy", "comedy", "vasquez", "dilworth",
                          "culdesac", "vaudeville", "grossout", "harbor",
                          "mundane", "hard"] + list(bed.ADULT_STYLES)
                         + ["fantasy", "custom"])
        for style in bed.STYLES:
            self.assertIn(style, bed.EPISODE_HOOKS)
            self.assertIn(style, bed.NUDGES)
            self.assertIn("<option>%s</option>" % style, bed.PHONE_HTML)

    def test_raw_strategy_retains_comedy_style(self):
        prompts = self.fake_kobold(lambda p: passage(1))
        bed.generate_once("bakers", long_passage(1, 30) * 4, 24576, 5,
                          style="comedy",
                          corrections=["completely nonsexual"])
        self.assertIn("incompatible wants", prompts[0])
        self.assertNotIn("grotesque", prompts[0])
        self.assertIn("completely nonsexual", prompts[0])

    def test_sleep_curve_does_not_neuter_comedy(self):
        c = bed.Controls(60)
        early = c.sleep_speed()
        c.deadline = time.monotonic() + c.total * 0.05
        self.assertLess(c.sleep_speed(), early)
        guidance = c.phase_guidance("comedy")
        self.assertIn("do not change them to make them sleepy", guidance)
        self.assertNotIn("nearly still", guidance)
        self.assertEqual(bed.Controls(60).phase_guidance("comedy"), "")

    def test_style_persists_phone_and_launch(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            self.assertEqual(story.style, "cozy")  # old stories
            data = bed.apply_phone_control(story, bed.Controls(60),
                                           "style", "vasquez")
            self.assertEqual(data["style"], "vasquez")
            self.assertEqual(bed.load_story(story.dir).style, "vasquez")
            self.assertEqual(data["styles"], list(bed.STYLES))
            self.assertIn("Style</label>", bed.PHONE_HTML)
        result = self.run_cli("--new", "--style", "comedy",
                              "--seed", "two bakers and a broken oven",
                              "--minutes", "0.03", PLAYER_SLEEP="0.04")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        state = json.loads((self.story() / "state.json").read_text())
        self.assertEqual(state["style"], "comedy")
        self.assertTrue(any("General dialogue-heavy comedy" in p["prompt"]
                            for _, p in self.mock.generations))
        self.assertFalse(any("grotesque" in p["prompt"]
                             for _, p in self.mock.generations))


class AdultStyleStarterTests(unittest.TestCase):
    setUp = IntegrationTests.setUp
    tearDown = IntegrationTests.tearDown
    env = IntegrationTests.env
    run_cli = IntegrationTests.run_cli
    story = IntegrationTests.story
    make_story = FeatureUnitTests.make_story

    ADULT = ("deadpan", "pulp", "multiverse", "retrofuture", "spybanter",
             "uncanny", "shaman", "brutal", "psychedelic", "satire",
             "melancholy", "punshop", "dry", "legal", "sketch", "improv",
             "minimal", "darkmoral", "swamp", "monsterdesk")

    def test_twenty_adult_styles_cast_agnostic_selectable_persisted(self):
        self.assertEqual(bed.ADULT_STYLES, self.ADULT)
        forbidden = re.compile(
            r"\b(Aqua Teen|Frylock|Meatwad|Shake|Venture|Brock|Rick|Morty|"
            r"portal gun|Futurama|Fry|Bender|Leela|Archer|Lana|Smiling|"
            r"Xavier|Metalocalypse|Dethklok|Superjail|prison|South Park|"
            r"Cartman|BoJack|Horseman|Bob|Belcher|Daria|Birdman|Harvey|"
            r"Robot Chicken|Moral Orel|Orel|Squidbillies|Ugly Americans|"
            r"roommates?|trio|kids|children|teenagers?|schoolchildren|"
            r"dog|cat|horse|mouse|squid|wallaby)\b", re.I)
        starter_names = ("Marla", "Vera", "Rosa", "Sable", "Priya",
                         "Elias", "Greta", "Frankie", "Nadia", "Hollis")
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            for style in self.ADULT:
                with self.subTest(style=style):
                    prompts = [bed.build_prompt(
                        "two adult bakers and a broken oven",
                        "The oven clicked.", 24576, style=style)]
                    prompts += [bed.build_episode_prompt(
                        "two adult bakers and a broken oven",
                        "The oven clicked.", style=style, variant=i)
                        for i in range(len(bed.EPISODE_HOOKS[style]))]
                    prompts += [bed.build_prompt(
                        "two adult bakers", "The oven clicked.",
                        style=style, nudge=n) for n in bed.NUDGES[style]]
                    for prompt in prompts:
                        self.assertIsNone(forbidden.search(prompt),
                                          forbidden.search(prompt))
                        for name in starter_names:
                            self.assertNotIn(name, prompt)
                    for needle in ("Rhythm only", "change nobody's age",
                                   "no existing characters, quotes, "
                                   "catchphrases, songs, or copied plots",
                                   "unambiguously adult, consenting",
                                   "Profanity and crude language are allowed",
                                   "Execute the %s rhythm now" % style,
                                   "two adult bakers"):
                        self.assertIn(needle, prompts[0])
                    self.assertLess(len(bed.STYLES[style]), 950)
                    self.assertEqual(
                        bed.parse_args(["--style", style]).style, style)
                    data = bed.apply_phone_control(
                        story, bed.Controls(60), "style", style)
                    self.assertEqual(data["style"], style)
                    self.assertEqual(bed.load_story(story.dir).style, style)
                    self.assertIn("<option>%s</option>" % style,
                                  bed.PHONE_HTML)

    def test_adult_clean_request_wins_and_old_styles_unchanged(self):
        clean = bed.build_prompt("bakers", "It clicked.", style="spybanter",
                                 tags="keep it clean, nonsexual")
        self.assertIn("Keep the language clean", clean)
        self.assertIn("Situations stay nonsexual", clean)
        # Nonsexual alone never blocks profanity.
        filthy = bed.build_prompt("bakers", "It clicked.", style="deadpan",
                                  corrections=["completely nonsexual"])
        self.assertIn("Profanity and crude language are allowed", filthy)
        self.assertNotIn("Profanity and crude language are allowed", clean)
        fixed = bed.build_prompt("bakers", "It clicked.", style="deadpan",
                                 corrections=["no profanity"])
        self.assertIn("that request overrides the style", fixed)
        self.assertIn("Keep the language clean unless",
                      bed.build_prompt("bakers", "It clicked.",
                                       style="dilworth"))
        self.assertNotIn("Adult animation",
                         bed.build_prompt("bakers", "It clicked.",
                                          style="cozy"))

    def test_starters_adult_distinct_and_separate(self):
        self.assertEqual(set(bed.STARTERS),
                         set(self.ADULT) | {"vasquez", "dilworth",
                                            "culdesac", "vaudeville",
                                            "grossout", "harbor", "mundane"})
        seeds = set()
        for style, starter in bed.STARTERS.items():
            with self.subTest(style=style):
                ages = [int(a) for a in
                        re.findall(r", (\d{2}),", starter["seed"])]
                self.assertGreaterEqual(len(ages), 2, starter["seed"])
                self.assertTrue(all(a >= 25 for a in ages), ages)
                self.assertIsNone(re.search(
                    r"\b(kids?|children|teenagers?|minors?|school)\b",
                    starter["seed"], re.I))
                self.assertLessEqual(len(starter["tags"]), 500)
                self.assertTrue(starter["title"])
                seeds.add(starter["seed"])
        self.assertEqual(len(seeds), len(bed.STARTERS))

    def test_starter_resolution_override_and_errors(self):
        title, seed, tags = bed.resolve_starter("deadpan")
        self.assertEqual(title, bed.STARTERS["deadpan"]["title"])
        self.assertEqual(seed, bed.STARTERS["deadpan"]["seed"])
        self.assertEqual(bed.resolve_starter("deadpan", "my seed", None)[1],
                         "my seed")
        self.assertEqual(bed.resolve_starter("deadpan", None, "my tags")[2],
                         "my tags")
        with self.assertRaises(bed.BedtimeError):
            bed.resolve_starter(None)
        with self.assertRaises(bed.BedtimeError):
            bed.resolve_starter("cozy")
        result = self.run_cli("--starter", "--resume")
        self.assertEqual(result.returncode, 2)
        self.assertIn("cannot combine with --resume", result.stderr)

    def test_starter_cli_persists_seed_tags_style(self):
        result = self.run_cli("--new", "--style", "deadpan", "--starter",
                              "--minutes", "0.03", PLAYER_SLEEP="0.04")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Starter: Returns After Midnight", result.stdout)
        state = json.loads((self.story() / "state.json").read_text())
        self.assertEqual(state["shelf"], "draft")  # CLI stories too
        self.assertEqual(state["style"], "deadpan")
        self.assertEqual(state["seed"], bed.STARTERS["deadpan"]["seed"])
        self.assertEqual(state["tags"], bed.STARTERS["deadpan"]["tags"])
        self.assertTrue(any("late-night deadpan" in p["prompt"]
                            for _, p in self.mock.generations))


class MenuTests(unittest.TestCase):
    setUp = IntegrationTests.setUp
    tearDown = IntegrationTests.tearDown
    env = IntegrationTests.env
    run_cli = IntegrationTests.run_cli
    story = IntegrationTests.story

    def menu(self, lines, dirs=None, prefs=None, status=None,
             random_styles=None, check=None, color=None,
             real_dirs=False):
        answers = iter(lines)
        out = []
        self.menu_prefs = dict(prefs or {})

        def ask(prompt=""):
            out.append(prompt)
            try:
                line = next(answers)
            except StopIteration:
                raise EOFError()
            if isinstance(line, BaseException):
                raise line
            return line

        names = ("story_dirs", "check", "_menu_status",
                 "load_preferences", "save_preferences", "_menu_random",
                 "BASE_DIR")
        old = {k: getattr(bed, k) for k in names}
        try:
            bed.BASE_DIR = self.home  # trash/exports stay in the fixture
            if not real_dirs:
                bed.story_dirs = lambda: list(dirs or [])
            bed._menu_status = lambda timeout=bed.MENU_PROBE_TIMEOUT: (
                status or {"kobold": False, "model": None,
                           "kokoro": False})
            bed.load_preferences = lambda: dict(self.menu_prefs)
            bed.save_preferences = lambda data: setattr(
                self, "menu_prefs", dict(data))
            if check is not None:
                bed.check = check
            if random_styles is not None:
                seq = iter(random_styles)
                bed._menu_random = lambda pool, exclude=None: next(seq)
            result = bed.run_menu(ask=ask, say=out.append, color=color)
        finally:
            for k, v in old.items():
                setattr(bed, k, v)
        return result, "\n".join(out)

    def fixture_story(self, name, state=None, corrupt=False):
        path = self.home / name
        path.mkdir(parents=True)
        (path / "state.json").write_text(
            "{not json" if corrupt else json.dumps(state or {
                "created": "2026-01-01T12:00:00", "style": "cozy",
                "spoken_chars": 3360}))
        (path / "story.txt").write_text("SECRET-STORY-TEXT")
        return path

    def test_menu_groups_moods_cover_every_style(self):
        self.assertEqual(
            [name for name, _ in bed._menu_style_groups()],
            ["Adult cartoons", "Cartoons", "Cozy & other"])
        styles = [s for _, group in bed._menu_style_groups() for s in group]
        self.assertEqual(sorted(styles), sorted(bed.STYLES))
        self.assertEqual(len(styles), len(set(styles)))
        self.assertEqual([n for n, _ in bed.MENU_MOODS],
                         ["Funny", "Weird", "Cozy", "Unhinged", "Spicy"])
        mood_styles = {s for _, group in bed.MENU_MOODS for s in group}
        self.assertEqual(mood_styles, set(bed.STYLES))  # nothing hidden
        self.assertTrue(set(dict(bed.MENU_MOODS)["Spicy"])
                        <= set(bed.ADULT_STYLES) | {"hard"})
        self.assertEqual(set(bed.MENU_STYLE_LABELS), set(bed.STYLES))
        for label in bed.MENU_STYLE_LABELS.values():
            self.assertTrue(label)
            for starter in bed.STARTERS.values():
                self.assertNotIn(starter["title"], label)

    def test_main_organization_and_status(self):
        result, out = self.menu(
            ["q"], status={"kobold": True, "model": bed.EXPECTED_MODEL,
                           "kokoro": True})
        self.assertIsNone(result)
        for text in ("SLEEP NOW", "[1] Surprise me", "[2] Resume latest",
                     "[3] Same as last time", "NEW STORY",
                     "[4] Pick a mood", "[5] My own idea",
                     "[6] All styles", "STUFF", "[7] Library",
                     "[8] Settings", "[9] Check services",
                     "Kobold up", bed.EXPECTED_MODEL, "Kokoro up",
                     "MiTSUMi // ai-bedtime"):
            self.assertIn(text, out)

    def test_surprise_preview_reroll_one_ready_screen(self):
        result, out = self.menu(["1", "r", "4", "p", ""],
                                random_styles=["deadpan", "pulp"])
        self.assertEqual(result, ["--new", "--style", "pulp", "--starter",
                                  "--minutes", "180", "--phone"])
        self.assertIn("Returns After Midnight", out)   # previewed first
        self.assertIn("Form 7-B for the Moon", out)    # then the reroll
        self.assertIn("120 minutes", out)              # surprise default
        self.assertIn("[r] Reroll", out)
        self.assertEqual(self.menu_prefs["menu_last"]["argv"], result)

    def test_mood_and_all_styles_starter_paths(self):
        result, out = self.menu(["4", "1", "4", "1", ""])
        self.assertEqual(result, ["--new", "--style", "deadpan",
                                  "--starter", "--minutes", "60"])
        self.assertTrue(bed.parse_args(result).starter)
        result, out = self.menu(["6", "2", "3", "1", ""])
        self.assertEqual(result, ["--new", "--style", "dilworth",
                                  "--starter", "--minutes", "60"])
        self.assertIn("The Guest in Room 9", out)
        # A style with no starter goes straight to your own idea.
        result, _ = self.menu(["6", "3", "1", "a slow train", "", "",
                               "1", ""])
        self.assertEqual(result, ["--new", "--style", "cozy",
                                  "--seed", "a slow train",
                                  "--minutes", "30"])

    def test_own_idea_tag_presets_clean_wins(self):
        result, out = self.menu(
            ["5", "two adult bakers and a broken oven", "1 5 6",
             "gentle", "3", "1", "4", ""])
        self.assertEqual(result[:4], ["--new", "--style", "cozy",
                                      "--seed"])
        tags = result[result.index("--tags") + 1]
        self.assertIn("Las Vegas", tags)
        self.assertIn("completely nonsexual", tags)
        self.assertIn("gentle", tags)
        self.assertNotIn("spicy", tags)
        self.assertIn("Clean wins", out)
        self.assertEqual(result[-2:], ["--minutes", "180"])
        result, _ = self.menu(["5", "a slow train", "", "", "1", "1",
                               "1", ""])
        self.assertEqual(result, ["--new", "--style", "comedy",
                                  "--seed", "a slow train",
                                  "--minutes", "30"])

    def test_own_idea_spec_controls_forward_to_argv(self):
        result, out = self.menu(
            ["5", "a lighthouse ##TAGS## harbor ##MODE## adventure "
                  "##HEAT## 2 ##CHOICES## dark count=5", "", ""])
        self.assertEqual(result[result.index("--mode") + 1],
                         "adventure")
        self.assertEqual(result[result.index("--heat") + 1], "spicy")
        self.assertEqual(result[result.index("--choices") + 1],
                         "dark count=5")
        self.assertIn("Heat: spicy (2/4)", out)
        self.assertIn("Choices: dark count=5", out)

    def test_mood_skippable_own_idea_and_direct(self):
        # Enter at the mood screen: straight to ready, style custom
        # (never a silent cozy), idea and tags preserved.
        result, out = self.menu(
            ["5", "a lighthouse keeper and a radio", "1", "quiet",
             "", ""])
        self.assertEqual(result[:3], ["--new", "--style", "custom"])
        self.assertIn("a lighthouse keeper and a radio", result)
        self.assertIn("quiet", result[result.index("--tags") + 1])
        self.assertNotIn("--custom-prompt", result)
        for text in ("[7] Custom prompt", "[8] Skip mood",
                     "[Enter] Skip mood", "Style: custom"):
            self.assertIn(text, out)
        # The numbered Skip does the same.
        result, _ = self.menu(["5", "a slow train", "", "", "8", ""])
        self.assertEqual(result, ["--new", "--style", "custom",
                                  "--seed", "a slow train",
                                  "--minutes", "60"])
        # Direct Pick a mood + Enter routes to his own idea, no dead end.
        result, _ = self.menu(["4", "", "a desert diner", "", "", ""])
        self.assertEqual(result, ["--new", "--style", "custom",
                                  "--seed", "a desert diner",
                                  "--minutes", "60"])
        # Back from ready returns to the skippable mood screen, idea kept.
        result, out = self.menu(
            ["5", "a slow train", "", "", "", "b", "", ""])
        self.assertEqual(result[2], "custom")
        self.assertEqual(out.count("PICK A MOOD"), 2)

    def test_custom_prompt_ready_argv_persistence_and_empty(self):
        prompt = ("rainy desert noir told like a tired stagehand, "
                  "short lines, neon buzz, no scenery speeches; ") * 12
        prompt = prompt.strip()
        self.assertGreater(len(prompt), 500)  # beyond the tags cap
        result, out = self.menu(
            ["5", "two adult bakers and a broken oven", "5", "",
             "7", prompt, "5", "0.03", ""])
        self.assertEqual(result[:3], ["--new", "--style", "custom"])
        self.assertEqual(result[result.index("--custom-prompt") + 1],
                         prompt)  # in full, never truncated
        self.assertIn("Custom prompt: rainy desert noir", out)
        self.assertEqual(self.menu_prefs["menu_last"]["argv"], result)
        # The launched argv persists it and generation actually sees
        # it, with the clean/nonsexual tag still overriding.
        run = self.run_cli(*result, PLAYER_SLEEP="0.04")
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        state = json.loads((self.story() / "state.json").read_text())
        self.assertEqual(state["style"], "custom")
        self.assertEqual(state["custom_prompt"], prompt)
        sent = [p["prompt"] for _, p in self.mock.generations]
        self.assertTrue(any(prompt in p for p in sent))
        self.assertTrue(any("Situations stay nonsexual" in p
                            and "override it wherever they" in p
                            for p in sent))
        # Direct Pick a mood + Custom prompt carries the text into
        # his own idea.
        result, out = self.menu(
            ["4", "7", "slow desert noir", "a desert diner", "", "",
             ""])
        self.assertEqual(result[result.index("--custom-prompt") + 1],
                         "slow desert noir")
        self.assertIn("Custom prompt: slow desert noir", out)
        # Empty custom prompt is just a skip; b returns to the moods.
        result, _ = self.menu(["5", "a slow train", "", "", "7", "",
                               ""])
        self.assertEqual(result[2], "custom")
        self.assertNotIn("--custom-prompt", result)
        result, out = self.menu(["5", "a slow train", "", "", "7",
                                 "b", "", ""])
        self.assertEqual(result[2], "custom")
        self.assertEqual(out.count("PICK A MOOD"), 2)

    def test_resume_latest_same_as_last_and_none(self):
        path = self.fixture_story("20260101-120000-neutral")
        result, out = self.menu(["2", "1", ""], dirs=[path])
        # Old fixture story: recap defaults on, toggleable with c.
        self.assertEqual(result, ["--resume", str(path),
                                  "--minutes", "30", "--recap"])
        self.assertIn("Recap first: on", out)
        last = ["--new", "--style", "pulp", "--starter",
                "--minutes", "120"]
        # Same-as-last now shows a tweak screen, then the ready
        # screen; Enter through both restarts it from the top.
        result, out = self.menu(
            ["3", "", ""], prefs={"menu_last": {"argv": last,
                                                "label": "pulp"}})
        self.assertEqual(result, last)
        self.assertIn("Restart from the top", out)
        self.assertIn("Tweak the idea", out)
        result, out = self.menu(["2", "3", "q"])
        self.assertIsNone(result)
        self.assertIn("No saved story yet", out)
        self.assertIn("No last run yet", out)

    def test_same_as_last_restarts_resume_from_top_with_tweaks(self):
        # Last run was a resume: Same-as-last must NOT resume again.
        # It rebuilds a fresh story from that story's setup, lets
        # him tweak tags, then time/phone on the ready screen.
        path = self.fixture_story("20260101-120000-lantern", state={
            "created": "2026-01-01T12:00:00", "style": "harbor",
            "spoken_chars": 9000, "seed": "a lantern keeper in Vegas",
            "tags": "rainy, cozy", "custom_prompt": "slow and warm",
            "corrections": ["Rebel is a dog, not a cat"],
            "shelf": "draft", "title": "The Lantern Keeper"})
        last = ["--resume", str(path), "--minutes", "90", "--phone"]
        result, out = self.menu(
            ["3", "2", "rainy, neon",
             "5", "move it to the desert, way less danger",
             "", "1", ""],
            dirs=[path],
            prefs={"menu_last": {"argv": last,
                                 "label": "resume The Lantern Keeper"}})
        self.assertEqual(result, [
            "--new", "--style", "harbor",
            "--seed", "a lantern keeper in Vegas",
            "--tags", "rainy, neon",
            "--custom-prompt", "slow and warm",
            "--fix", "Rebel is a dog, not a cat",
            "--fix", "Same setup as before, with this aspect "
                     "changed: move it to the desert, way less danger",
            "--minutes", "30", "--phone"])
        self.assertIn("Change an aspect", out)
        self.assertIn("Change: move it to the desert", out)
        self.assertNotIn("--resume", result)
        self.assertIn("Restart from the top: The Lantern Keeper", out)
        self.assertIn("old one stays untouched", out)
        self.assertIn("Corrections carried over: 1", out)
        # Tweaking the idea drops a starter; clearing tags works.
        last = ["--new", "--style", "pulp", "--starter",
                "--minutes", "60"]
        result, out = self.menu(
            ["3", "1", "a brand new idea", "2", "-", "", ""],
            prefs={"menu_last": {"argv": last, "label": "pulp"}})
        self.assertEqual(result, ["--new", "--style", "pulp",
                                  "--seed", "a brand new idea",
                                  "--minutes", "60"])
        # Back from the tweak screen returns to the main menu.
        result, out = self.menu(
            ["3", "b", "q"],
            prefs={"menu_last": {"argv": last, "label": "pulp"}})
        self.assertIsNone(result)
        self.assertEqual(out.count("SLEEP NOW"), 2)

    def test_library_paging_corrupt_and_no_story_text(self):
        dirs = [self.fixture_story("20260109-corrupt", corrupt=True)]
        dirs += [self.fixture_story("2026010%d-neutral" % n)
                 for n in range(8, 0, -1)]
        # Tabs -> Drafts (legacy + corrupt are drafts) -> corrupt story,
        # resume refused -> back -> next page -> story -> resume.
        result, out = self.menu(
            ["7", "1", "1", "1", "b", "n", "1", "1", ""], dirs=dirs)
        self.assertEqual(result, ["--resume", str(dirs[-1]),
                                  "--minutes", "60", "--recap"])
        self.assertIn("Drafts (9)", out)
        self.assertIn("Library (0)", out)
        self.assertIn("unreadable state.json", out)
        self.assertIn("3360 chars (~4 min heard)", out)
        self.assertIn("2026-01-01", out)
        self.assertNotIn("SECRET-STORY-TEXT", out)

    def test_settings_persist_through_preferences(self):
        result, out = self.menu(
            # 35 = male american calm (am_michael) in flat picker
            ["8", "1", "35", "2", "2", "3", "4", "2", "5", "4", "b", "q"],
            prefs={"menu_last": {"argv": ["--check"], "label": "x"}})
        self.assertIsNone(result)
        self.assertEqual(self.menu_prefs["narrator"], "calm-male")
        self.assertEqual(self.menu_prefs["voice"], "am_michael")
        self.assertEqual(self.menu_prefs["ambience"], "rain")
        self.assertFalse(self.menu_prefs["voices_enabled"])
        self.assertEqual(self.menu_prefs["volume"], 0.7)
        self.assertEqual(self.menu_prefs["speed"], 1.1)
        self.assertIn("menu_last", self.menu_prefs)  # merged, not forked

    def test_status_up_down_and_fast_timeout(self):
        old = bed.http_json
        seen = []
        try:
            def up(method, url, payload=None, timeout=None):
                seen.append(timeout)
                return ({"result": "koboldcpp/" + bed.EXPECTED_MODEL}
                        if "api/v1/model" in url else {"data": []})
            bed.http_json = up
            self.assertEqual(bed._menu_status(),
                             {"kobold": True, "model": bed.EXPECTED_MODEL,
                              "kokoro": True})

            def down(method, url, payload=None, timeout=None):
                seen.append(timeout)
                raise bed.BedtimeError("down")
            bed.http_json = down
            self.assertEqual(bed._menu_status(),
                             {"kobold": False, "model": None,
                              "kokoro": False})
        finally:
            bed.http_json = old
        self.assertTrue(seen and all(t <= 0.35 for t in seen))

    def fake_ai_load(self, code=0, missing=False):
        calls = []
        rows = [{"rel": "rp/" + bed.EXPECTED_FILE,
                 "name": bed.EXPECTED_FILE, "copies": [],
                 "size_bytes": 8 * 1024 ** 3, "ctx": 24576,
                 "arch": "llama", "fallback": False},
                {"rel": "rp/other-model.gguf", "name": "other-model.gguf",
                 "copies": [], "size_bytes": 4 * 1024 ** 3, "ctx": 4096,
                 "arch": "llama", "fallback": False}]
        old_bin, old_run = bed._ai_load_bin, bed.subprocess.run
        bed._ai_load_bin = lambda: ("/nope/ai-load" if missing
                                    else sys.executable)

        def run(argv, **kwargs):
            calls.append((list(argv), kwargs))
            if argv[1:] == ["--list-json"]:
                return type("R", (), {"returncode": 0,
                                      "stdout": json.dumps(rows)})()
            return type("R", (), {"returncode": code, "stdout": ""})()
        bed.subprocess.run = run
        self.addCleanup(setattr, bed, "_ai_load_bin", old_bin)
        self.addCleanup(setattr, bed.subprocess, "run", old_run)
        return calls

    def test_model_pick_search_confirm_no_then_failure(self):
        calls = self.fake_ai_load(code=1)
        status = {"kobold": True, "model": bed.EXPECTED_MODEL,
                  "kokoro": True}
        result, out = self.menu(
            ["8", "6", "2", "s", "other", "1", "", "b", "b", "q"],
            status=status)
        self.assertIsNone(result)
        self.assertIn("other-model.gguf", out)
        self.assertIn("4096 ctx", out)
        self.assertIn("untested for bedtime", out)
        self.assertIn("Not loaded", out)
        self.assertEqual([c for c, _ in calls if "--list-json" not in c],
                         [])  # confirm said no: nothing ran
        result, out = self.menu(["8", "6", "1", "y", "b", "b", "q"],
                                status=status)
        loads = [(c, k) for c, k in calls if "--list-json" not in c]
        self.assertEqual(loads[0][0][1], bed.EXPECTED_FILE)
        self.assertNotIn("capture_output", loads[0][1])  # terminal inherited
        self.assertIn("ai-load exited 1", out)           # menu continued

    def test_model_missing_ai_load_and_any_model_args(self):
        self.fake_ai_load(missing=True)
        result, out = self.menu(["8", "6", "2", "b", "b", "q"])
        self.assertIsNone(result)
        self.assertIn("ai-load not found", out)
        result, _ = self.menu(["8", "6", "3", "b", "b", "1", ""],
                              random_styles=["deadpan"])
        self.assertEqual(result[-1], "--any-model")
        self.assertTrue(self.menu_prefs["menu_any_model"])
        self.assertEqual(self.menu_prefs["menu_last"]["argv"], result)

    def test_menu_check_returns_to_menu(self):
        calls = []
        result, out = self.menu(
            ["9", "junk", "", "q"],
            check=lambda: calls.append(True) or 0)
        self.assertIsNone(result)
        self.assertEqual(calls, [True])
        self.assertEqual(out.count("Surprise me"), 2)

    def test_menu_invalid_input_reprompts_and_custom_minutes(self):
        result, out = self.menu(
            ["x", "10", "1", "x", "5", "abc", "9999", "45", ""],
            random_styles=["deadpan"])
        self.assertEqual(result, ["--new", "--style", "deadpan",
                                  "--starter", "--minutes", "45"])
        self.assertIn("Pick a number", out)
        self.assertIn("number of minutes", out)
        self.assertIn("Enter to start", out)

    def test_menu_quit_eof_ctrl_c_and_back(self):
        for lines in (["q"], [], [KeyboardInterrupt()],
                      ["4", "1", "q"], ["5", "a seed", "q"],
                      ["8", "6", "q"]):
            with self.subTest(lines=lines):
                result, out = self.menu(lines)
                self.assertIsNone(result)
                self.assertIn("Nothing started", out)
        result, out = self.menu(["4", "1", "b", "b", "q"])
        self.assertIsNone(result)
        self.assertEqual(out.count("PICK A MOOD"), 2)

    def test_colors_plain_no_color_and_narrow(self):
        _, colored = self.menu(["q"], color=True)
        self.assertIn("\033[1;36m", colored)  # cyan face
        self.assertIn("\033[1;35m", colored)  # magenta sections
        _, plain = self.menu(["q"], color=False)
        self.assertNotIn("\033[", plain)
        strip = lambda s: re.sub(r"\033\[[0-9;]*m", "", s)
        self.assertEqual(
            [len(l) for l in strip(colored).splitlines()],
            [len(l) for l in plain.splitlines()])  # identical layout
        old_stdout, old_env = sys.stdout, os.environ.get("NO_COLOR")
        try:
            sys.stdout = type("TTY", (), {"isatty": lambda self: True})()
            os.environ["NO_COLOR"] = "1"
            self.assertFalse(bed._menu_color_on())
        finally:
            sys.stdout = old_stdout
            if old_env is None:
                os.environ.pop("NO_COLOR", None)
            else:
                os.environ["NO_COLOR"] = old_env
        lines = []
        ui = bed._MenuUI(False, width=40)
        ui.banner(lines.append)
        lines.append(ui.bar("SLEEP NOW"))
        lines.append(ui.item(1, "Surprise me", "random starter, 120 min"))
        self.assertTrue(all(len(l) <= 40 for l in lines))

    def test_main_dispatch_menu_and_flags_bypass(self):
        calls = []
        old_menu, old_check, old_stdin = bed.run_menu, bed.check, sys.stdin
        try:
            bed.run_menu = lambda: calls.append(True) or ["--check"]
            bed.check = lambda: 0
            sys.stdin = type("TTY", (), {"isatty": lambda self: True})()
            self.assertEqual(bed.main([]), 0)
            sys.stdin = type("Pipe", (), {"isatty": lambda self: False})()
            self.assertEqual(bed.main(["--menu"]), 0)
            self.assertEqual(len(calls), 2)
            bed.run_menu = lambda: self.fail("flags must skip the menu")
            self.assertEqual(bed.main(["--check"]), 0)
            with self.assertRaises(bed.BedtimeError):
                bed.main(["--menu", "--check"])
        finally:
            bed.run_menu, bed.check, sys.stdin = old_menu, old_check, old_stdin

    def test_no_args_without_terminal_keeps_old_default_run(self):
        seen = {}
        names = ("run_menu", "require_kobold", "new_story",
                 "require_player", "ensure_kokoro", "run_story",
                 "load_preferences", "save_preferences")
        old = {k: getattr(bed, k) for k in names}
        old_stdin = sys.stdin
        try:
            bed.run_menu = lambda: self.fail("a pipe must not open a menu")
            bed.require_kobold = lambda any_model=False: (
                bed.EXPECTED_MODEL, 24576)
            bed.new_story = lambda seed, model: seen.setdefault(
                "seed", seed)
            bed.require_player = lambda explicit=None: ["fake"]
            bed.ensure_kokoro = lambda: None
            bed.load_preferences = lambda: {}
            bed.save_preferences = lambda data: None
            bed.run_story = lambda story, ctx, minutes, *a, **k: (
                seen.update(minutes=minutes) or 0)
            sys.stdin = type("Pipe", (), {"isatty": lambda self: False})()
            self.assertEqual(bed.main([]), 0)
            self.assertEqual(seen, {"seed": bed.DEFAULT_SEED,
                                    "minutes": 60.0})
        finally:
            sys.stdin = old_stdin
            for k, v in old.items():
                setattr(bed, k, v)

    def test_menu_starter_end_to_end_mock_services(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--menu"],
            input="6\n1\n1\n1\n5\n0.03\n\n",
            env=self.env(PLAYER_SLEEP="0.04"),
            capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0,
                         result.stdout + result.stderr)
        self.assertIn("MiTSUMi // ai-bedtime", result.stdout)
        self.assertIn("Starter: Returns After Midnight", result.stdout)
        state = json.loads((self.story() / "state.json").read_text())
        self.assertEqual(state["shelf"], "draft")  # menu stories too
        self.assertEqual(state["style"], "deadpan")
        self.assertEqual(state["seed"], bed.STARTERS["deadpan"]["seed"])
        self.assertEqual(state["tags"], bed.STARTERS["deadpan"]["tags"])

    def test_menu_eof_subprocess_starts_nothing(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--menu"], input="",
            env=self.env(), capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0,
                         result.stdout + result.stderr)
        self.assertIn("Nothing started", result.stdout)
        self.assertEqual(self.mock.generations, [])
        self.assertFalse((self.home / "ai" / "bedtime").exists())


class LibraryTests(unittest.TestCase):
    """Drafts/Library shelves, trash, rename, info, export.

    Neutral fixtures in a temp folder only; services are the usual
    mock, and BASE_DIR never points at a real bedtime folder.
    """
    env = IntegrationTests.env
    run_cli = IntegrationTests.run_cli
    menu = MenuTests.menu
    fixture_story = MenuTests.fixture_story

    def setUp(self):
        IntegrationTests.setUp(self)
        self.old_base = bed.BASE_DIR
        bed.BASE_DIR = self.home

    def tearDown(self):
        bed.BASE_DIR = self.old_base
        IntegrationTests.tearDown(self)

    def make(self, name, mtime, state=None, corrupt=False,
             text="A neutral lantern story."):
        if state is None and not corrupt:
            state = {"created": "2026-01-01T12:00:00", "style": "cozy",
                     "spoken_chars": 3360, "seed": "a neutral lantern",
                     "tags": "rain, quiet"}
        path = self.fixture_story(name, state=state, corrupt=corrupt)
        (path / "story.txt").write_text(text)
        for filename in ("state.json", "story.txt"):
            os.utime(path / filename, (mtime, mtime))
        return path

    def state_of(self, path):
        return json.loads((Path(path) / "state.json").read_text())

    def test_legacy_is_draft_and_unknown_fields_survive(self):
        self.assertEqual(bed.story_shelf(None), "draft")
        self.assertEqual(bed.story_shelf({}), "draft")  # pre-feature
        self.assertEqual(bed.story_shelf({"shelf": "weird"}), "draft")
        self.assertEqual(bed.story_shelf({"shelf": "library"}), "library")
        path = self.make("20260101-legacy", 1000000000, state={
            "created": "2026-01-01T12:00:00", "style": "cozy",
            "spoken_chars": 10, "future_field": {"x": [1, 2]}})
        bed.update_story_state(path, {"shelf": "library",
                                      "title": "Kept"})
        state = self.state_of(path)
        self.assertEqual(state["future_field"], {"x": [1, 2]})
        self.assertEqual((state["shelf"], state["title"]),
                         ("library", "Kept"))
        # Shelving/renaming never makes an old story the latest.
        self.assertEqual((path / "state.json").stat().st_mtime, 1000000000)
        corrupt = self.make("20260102-corrupt", 1000000100, corrupt=True)
        self.assertIsNone(bed.update_story_state(corrupt,
                                                  {"shelf": "library"}))
        self.assertEqual((corrupt / "state.json").read_text(), "{not json")

    def test_new_story_starts_as_draft(self):
        story = bed.new_story("a neutral lantern", bed.EXPECTED_MODEL)
        self.assertEqual(story.shelf, "draft")
        self.assertEqual(self.state_of(story.dir)["shelf"], "draft")

    def test_tabs_counts_title_save_move_back_and_ready_shelf(self):
        lantern = self.make("20260103-lantern", 300, state={
            "created": "2026-01-03T12:00:00", "style": "cozy",
            "spoken_chars": 3360, "seed": "a neutral lantern",
            "title": "The Lantern Keeper"},
            text="SECRET-STORY-TEXT")
        self.make("20260102-keeper", 200, state={
            "created": "2026-01-02T12:00:00", "style": "fantasy",
            "spoken_chars": 840, "shelf": "library"})
        self.make("20260101-legacy", 100)  # no shelf: a draft
        _, out = self.menu(["7", "1", "1", "2", "b", "b", "2", "b",
                            "b", "q"], real_dirs=True)
        self.assertIn("Drafts (2)", out)
        self.assertIn("Library (1)", out)
        self.assertIn("The Lantern Keeper", out)
        self.assertIn("3360 chars (~4 min heard)", out)
        self.assertIn("Saved to the Library.", out)
        self.assertNotIn("SECRET-STORY-TEXT", out)  # state.json only
        self.assertEqual(self.state_of(lantern)["shelf"], "library")
        _, out = self.menu(["7", "2", "1", "2", "b", "b", "b", "q"],
                           real_dirs=True)
        self.assertIn("Move back to Drafts", out)
        self.assertEqual(self.state_of(lantern)["shelf"], "draft")
        # Latest (newest of either shelf) shows the rename; the ready
        # screen's s saves it without starting anything else.
        result, out = self.menu(["2", "s", ""], real_dirs=True)
        self.assertEqual(result, ["--resume", str(lantern),
                                  "--minutes", "60", "--recap"])
        self.assertIn("latest: The Lantern Keeper (drafts)", out)
        self.assertIn("Story: resume The Lantern Keeper", out)
        self.assertIn("Shelf: Drafts", out)
        self.assertIn("Shelf: Library", out)
        self.assertEqual(self.state_of(lantern)["shelf"], "library")

    def test_rename_info_and_export_never_overwrites(self):
        path = self.make("20260101-neutral", 100, state={
            "created": "2026-01-01T12:00:00",
            "updated": "2026-01-02T12:00:00", "style": "cozy",
            "spoken_chars": 3360, "seed": "a neutral lantern",
            "tags": "rain, quiet", "corrections": ["gentle"],
            "future_field": 7})
        exports = self.home / "exports"
        exports.mkdir()
        today = bed.datetime.now().strftime("%Y%m%d")
        first = exports / ("a-better-title-%s.txt" % today)
        first.write_text("KEEP ME")
        _, out = self.menu(
            ["7", "1", "1", "3", "x" * 121, "3", "A Better Title",
             "4", "", "5", "5", "b", "b", "b", "q"], real_dirs=True)
        self.assertIn("not saved or truncated", out)
        self.assertTrue(path.is_dir())  # folder never renamed
        state = self.state_of(path)
        self.assertEqual(state["title"], "A Better Title")
        self.assertEqual(state["future_field"], 7)
        for text in ("Title: A Better Title", "Shelf: Drafts",
                     "Folder: 20260101-neutral", "Style: cozy",
                     "Created: 2026-01-01", "Updated: 2026-01-02",
                     "3360 chars (~4 min heard)",
                     "Seed: a neutral lantern", "Tags: rain, quiet",
                     "Corrections: 1"):
            self.assertIn(text, out)
        self.assertEqual(first.read_text(), "KEEP ME")  # no overwrite
        made = sorted(p.name for p in exports.iterdir())
        self.assertEqual(made, [
            "a-better-title-%s-2.txt" % today,
            "a-better-title-%s-3.txt" % today,
            "a-better-title-%s.txt" % today])
        self.assertEqual((exports / made[0]).read_text(),
                         "A neutral lantern story.")
        _, out = self.menu(["7", "1", "1", "3", "-", "b", "b", "b",
                            "q"], real_dirs=True)
        self.assertNotIn("title", self.state_of(path))

    def test_individual_delete_enter_keeps_yes_trashes(self):
        draft = self.make("20260102-draft", 200)
        keeper = self.make("20260101-keeper", 100, state={
            "created": "2026-01-01T12:00:00", "style": "cozy",
            "spoken_chars": 0, "shelf": "library"})
        _, out = self.menu(["7", "1", "1", "6", "", "b", "b", "b", "q"],
                           real_dirs=True)
        self.assertIn("Kept. Nothing moved.", out)
        self.assertTrue(draft.is_dir())
        _, out = self.menu(["7", "1", "1", "6", "y", "b", "q"],
                           real_dirs=True)
        self.assertFalse(draft.exists())
        self.assertTrue(keeper.is_dir())
        trashed = list((self.home / ".trash").glob("*/20260102-draft"))
        self.assertEqual(len(trashed), 1)
        self.assertEqual((trashed[0] / "story.txt").read_text(),
                         "A neutral lantern story.")
        self.assertEqual(bed.story_dirs(), [keeper])

    def test_clear_all_drafts_lists_every_name_and_leaves_library(self):
        drafts = []
        for n in range(10):  # more than one list page, all still named
            state = {"created": "2026-01-01T12:00:00", "style": "cozy",
                     "spoken_chars": n}
            if n == 0:
                state["title"] = "Named Draft"
            drafts.append(self.make("20260101-draft-%02d" % n, 100 + n,
                                    state=state))
        keeper = self.make("20260101-keeper", 50, state={
            "created": "2026-01-01T12:00:00", "style": "cozy",
            "spoken_chars": 0, "shelf": "library"})
        _, out = self.menu(["7", "3", "", "b", "q"], real_dirs=True)
        self.assertIn("10 drafts will move", out)
        self.assertIn("Named Draft", out)
        for path in drafts:
            self.assertIn(path.name, out)
            self.assertTrue(path.is_dir())  # Enter = no, nothing moved
        self.assertIn("Nothing moved.", out)
        _, out = self.menu(["7", "3", "y", "b", "q"], real_dirs=True)
        self.assertTrue(all(not p.exists() for p in drafts))
        self.assertTrue(keeper.is_dir())
        batches = list((self.home / ".trash").iterdir())
        self.assertEqual(len(batches), 1)
        self.assertEqual(len(list(batches[0].iterdir())), 10)
        self.assertEqual(bed.story_dirs(), [keeper])

    def test_trash_exports_excluded_latest_and_same_as_last(self):
        draft = self.make("20260101-draft", 100)
        keeper = self.make("20260102-keeper", 200, state={
            "created": "2026-01-02T12:00:00", "style": "cozy",
            "spoken_chars": 0, "seed": "kept", "shelf": "library"})
        missing = self.make("20251231-missing", 50)
        (missing / "state.json").unlink()
        trashed = self.home / ".trash" / "20260103-120000" / "newest"
        trashed.mkdir(parents=True)
        (trashed / "state.json").write_text(json.dumps(
            {"seed": "trashed", "shelf": "library"}))
        (trashed / "story.txt").write_text("trashed")
        exports = self.home / "exports"
        exports.mkdir()
        (exports / "state.json").write_text("{}")
        (exports / "story.txt").write_text("not a story")
        (self.home / ".trash" / "state.json").write_text("{}")
        self.assertEqual(bed.story_dirs(), [keeper, draft, missing])
        self.assertEqual(bed.latest_story().dir, keeper)
        self.assertEqual(bed.load_story(draft.name).shelf, "draft")
        self.assertEqual(bed.load_story(keeper.name).shelf, "library")
        for bad in (trashed, exports):
            with self.assertRaises(bed.BedtimeError):
                bed.load_story(bad)
        for argv in (["--resume", str(trashed), "--minutes", "60"],
                     ["--resume", str(self.home / "gone"),
                      "--minutes", "60"]):
            result, out = self.menu(
                ["3", "q"], real_dirs=True,
                prefs={"menu_last": {"argv": argv, "label": "old"}})
            self.assertIsNone(result)
            self.assertIn("gone or in the trash", out)

    def test_cli_resume_finds_shelves_not_trash(self):
        base = self.home / "ai" / "bedtime"
        base.mkdir(parents=True)

        def fixture(name, shelf, mtime, parent=base):
            path = parent / name
            path.mkdir(parents=True)
            (path / "state.json").write_text(json.dumps({
                "seed": "a neutral lantern", "style": "cozy",
                "spoken_chars": 0, "shelf": shelf}))
            (path / "story.txt").write_text("")
            os.utime(path / "state.json", (mtime, mtime))
            return path

        keeper = fixture("20260102-keeper", "library", 200)
        draft = fixture("20260101-draft", "draft", 100)
        trashed = fixture("20260103-trashed", "library", 999999999,
                          parent=base / ".trash" / "20260103-120000")
        result = self.run_cli("--resume", keeper.name, "--minutes",
                              "0.02", PLAYER_SLEEP="0.03")
        self.assertEqual(result.returncode, 0,
                         result.stdout + result.stderr)
        self.assertEqual(self.state_of(keeper)["shelf"], "library")
        result = self.run_cli("--resume", str(trashed),
                              "--minutes", "0.02")
        self.assertEqual(result.returncode, 2)
        self.assertIn("trash", result.stderr)
        future = time.time() + 1000  # draft is newest of either shelf
        os.utime(draft / "state.json", (future, future))
        result = self.run_cli("--resume", "--minutes", "0.02",
                              PLAYER_SLEEP="0.03")
        self.assertEqual(result.returncode, 0,
                         result.stdout + result.stderr)
        self.assertTrue((draft / "story.txt").read_text())

    def test_corrupt_and_missing_listed_refused_plainly(self):
        corrupt = self.make("20260102-corrupt", 200, corrupt=True)
        missing = self.make("20260101-missing", 100)
        (missing / "state.json").unlink()
        _, out = self.menu(
            ["7", "1", "1", "1", "2", "3", "4", "", "5", "b", "b",
             "b", "q"], real_dirs=True)
        self.assertIn("Drafts (2)", out)
        self.assertIn("missing state.json", out)
        self.assertIn("unreadable - not resuming it", out)
        self.assertIn("not moving it between shelves", out)
        self.assertIn("not renaming it", out)
        self.assertEqual((corrupt / "state.json").read_text(), "{not json")
        made = list((self.home / "exports").iterdir())
        self.assertEqual(len(made), 1)  # export still works
        self.assertEqual(made[0].read_text(), "A neutral lantern story.")

    def test_live_save_and_draft_commands(self):
        path = self.make("20260101-live", 100)
        story = bed.load_story(path)
        bed.tag_input_loop(story, threading.Event(),
                           io.StringIO("/save\n"))
        self.assertEqual(self.state_of(path)["shelf"], "library")
        bed.tag_input_loop(story, threading.Event(),
                           io.StringIO("/draft\n"))
        self.assertEqual(self.state_of(path)["shelf"], "draft")
        self.assertEqual(story.tags, "rain, quiet")  # not eaten as tags

    def test_library_color_plain_narrow_and_empty(self):
        result, out = self.menu(["7", "q"], real_dirs=True)
        self.assertIsNone(result)
        self.assertIn("No saved stories yet.", out)
        self.make("20260101-neutral", 100)
        flows = ["7", "1", "1", "b", "b", "b", "q"]
        _, colored = self.menu(flows, real_dirs=True, color=True)
        _, plain = self.menu(flows, real_dirs=True, color=False)
        self.assertIn("\033[1;36m", colored)
        self.assertNotIn("\033[", plain)
        for text in ("Drafts (1)", "Library (0)", "Clear all drafts",
                     "[1] Resume", "Save to Library", "Export transcript"):
            self.assertIn(text, plain)
            self.assertIn(text, re.sub(r"\033\[[0-9;]*m", "", colored))
        lines, answers = [], iter(["1", "1", "b", "b", "b"])
        bed._menu_library(bed._MenuUI(False, width=40),
                          lambda prompt="": next(answers), lines.append)
        self.assertTrue(all(len(l) <= 40 for l in lines), lines)


class SevenFeaturesTests(unittest.TestCase):
    """2026-12-22: more-like-this, rewind, fade, recap, chapters,
    fork, voice preview + character voice picker."""
    env = IntegrationTests.env
    run_cli = IntegrationTests.run_cli
    menu = MenuTests.menu
    fixture_story = MenuTests.fixture_story

    def setUp(self):
        IntegrationTests.setUp(self)
        self.old_base = bed.BASE_DIR
        bed.BASE_DIR = self.home
        os.environ["PLAYER_LOG"] = str(self.home / "player.log")
        os.environ["PLAYER_SLEEP"] = "0.03"

    def tearDown(self):
        bed.BASE_DIR = self.old_base
        IntegrationTests.tearDown(self)

    def make(self, name="20260101-lantern", state=None, text=None):
        state = state or {
            "created": "2026-01-01T12:00:00", "style": "harbor",
            "spoken_chars": 60, "seed": "a lantern keeper in Vegas",
            "tags": "rainy, cozy", "custom_prompt": "slow and warm",
            "corrections": ["Rebel is a dog"], "shelf": "draft",
            "title": "The Lantern Keeper",
            "voices": {"Mara": "af_sarah"},
            "voice_spans": [{"start": 0, "end": 20, "speaker": "Mara"}],
            "bible": {"characters": ["Mara - night clerk"],
                      "places": ["the old theater"],
                      "promises": ["find the warm room"],
                      "current_scene": "Rain on the marquee."}}
        path = self.fixture_story(name, state=state)
        (path / "story.txt").write_text(
            text if text is not None else
            '"Rain again," Mara said. The lantern glowed over the '
            "quiet street while warm rain tapped the awning and the "
            "old theater settled into an easy hush for the night.")
        return path

    def state_of(self, path):
        return json.loads((Path(path) / "state.json").read_text())

    def test_voice_catalog_54_grouped_graded_fallback(self):
        self.assertEqual(len(bed.KNOWN_VOICES), 54)
        self.assertEqual(len(set(bed.KNOWN_VOICES)), 54)
        self.assertEqual(sum(len(v) for _, v in bed.VOICE_GROUPS), 54)
        self.assertIn("af_heart", bed.KNOWN_VOICES)
        self.assertIn("zm_yunyang", bed.KNOWN_VOICES)
        self.assertEqual(bed.voice_label("af_heart"), "female american familiar (af_heart)  (grade A)")
        self.assertEqual(bed.voice_label("af_river"), "af_river")
        old = bed._VOICES_CACHE
        try:
            bed._VOICES_CACHE = ({"af_heart", "af_bella"}, True)
            self.assertEqual(bed.resolve_voice("jf_alpha"), "af_heart")
            self.assertEqual(bed.resolve_voice("af_bella"), "af_bella")
        finally:
            bed._VOICES_CACHE = old
        # A voice Kokoro rejects (4xx naming voice) falls back at once.
        calls = []
        old_bytes = bed.http_bytes
        def fake_bytes(url, payload, timeout=120):
            calls.append(payload["voice"])
            if payload["voice"] == "jf_alpha":
                raise bed.BedtimeError(
                    "Kokoro returned HTTP 400: voice not found")
            return make_wav(0.1)
        bed.http_bytes = fake_bytes
        try:
            bed.synthesize("hello", "jf_alpha", 0.92,
                           fallback_voice="af_heart")
        finally:
            bed.http_bytes = old_bytes
        self.assertEqual(calls, ["jf_alpha", "af_heart"])

    def test_more_like_this_from_library_story(self):
        path = self.make()
        before = (path / "story.txt").read_text()
        result, out = self.menu(
            ["7", "1", "1", "7", "5", "move it to the desert", "", ""],
            real_dirs=True)
        self.assertEqual(result[:2], ["--new", "--style"])
        self.assertIn("--seed", result)
        self.assertNotIn("--resume", result)
        self.assertTrue(any("desert" in a for a in result))
        self.assertIn("More like this", out)
        self.assertEqual((path / "story.txt").read_text(), before)

    def test_rewind_offset_commands_and_phone(self):
        text = " ".join("Sentence %d glowed softly tonight." % i
                        for i in range(200))
        spoken = len(text)
        target = bed.rewind_offset(text, spoken, 1)
        self.assertLess(target, spoken)
        self.assertTrue(text[:target].rstrip().endswith("."))
        self.assertEqual(bed.rewind_offset(text, 100, 5), 0)
        story = bed.load_story(self.make(text=text, state={
            "seed": "s", "style": "cozy", "spoken_chars": spoken,
            "chapters": [{"title": "Early", "offset": 10},
                         {"title": "Late", "offset": spoken - 5}]}))
        story.set_spoken(target)
        self.assertEqual(story.spoken, target)
        self.assertEqual([c["title"] for c in story.chapters()],
                         ["Early"])
        controls = bed.Controls(60)
        bed.tag_input_loop(story, threading.Event(),
                           io.StringIO("/rewind 2\n"), controls)
        self.assertEqual(controls.take_rewind(), 2.0)
        bed.apply_phone_control(story, controls, "rewind", 1)
        self.assertEqual(controls.take_rewind(), 1.0)

    def test_rewind_replays_from_sentence_boundary(self):
        old = (bed.KOBOLD_URL, bed.KOKORO_URL)
        bed.KOBOLD_URL = bed.KOKORO_URL = self.mock.url
        try:
            text = " ".join(
                "Lantern %d glowed above the quiet street tonight." % i
                for i in range(60))
            path = self.make(text=text, state={
                "seed": "lanterns", "style": "cozy",
                "spoken_chars": len(text), "shelf": "draft"})
            story = bed.load_story(path)
            controls = bed.Controls(0.06, chapter_minutes=0)
            result = bed.run_story(
                story, 24576, 0.06, "af_heart", 0.92,
                [str(self.player)],
                input_stream=io.StringIO("/rewind 1\n"),
                controls=controls)
            self.assertEqual(result, 0)
            spoken_inputs = [p["input"] for _, p in self.mock.tts]
            self.assertTrue(any("Lantern 0" in t or "Lantern 1" in t
                                or "Lantern 2" in t
                                for t in spoken_inputs), spoken_inputs)
        finally:
            bed.KOBOLD_URL, bed.KOKORO_URL = old

    def test_sleep_timer_fade_plan_and_wav(self):
        self.assertEqual(bed.final_chunk_plan(30, 20), ("play", 0.0))
        plan, fade = bed.final_chunk_plan(10, 18)
        self.assertEqual(plan, "fade_finish")
        self.assertGreater(fade, 0)
        self.assertEqual(bed.final_chunk_plan(10, 60),
                         ("truncate", 10))
        data = make_wav(1.0, amplitude=12000)
        faded = bed.fade_out_wav(data, 0.5)
        with wave.open(io.BytesIO(faded), "rb") as wav:
            frames = wav.readframes(wav.getnframes())
            self.assertEqual(wav.getnframes(), 24000)  # full sentence
        samples = struct.unpack("<%dh" % (len(frames) // 2), frames)
        self.assertEqual(samples[0], 12000)
        self.assertLess(abs(samples[-1]), 100)

    def test_kokoro_sentinel_wav_duration_and_resume(self):
        # Live Dec 22 bug: Kokoro-FastAPI WAVs carry 0xFFFFFFFF
        # streaming-sentinel RIFF/data sizes. stdlib wave reports
        # ~89,478s, the fade plan read chunk one as a huge timer
        # overrun, and resume played one sentence then said Done.
        data = bytearray(make_wav(1.0))
        data[4:8] = b"\xff\xff\xff\xff"
        data[40:44] = b"\xff\xff\xff\xff"
        self.assertAlmostEqual(
            bed.wav_duration(bytes(data), "one sentence."), 1.0,
            places=2)
        self.assertEqual(
            bed.final_chunk_plan(
                3600, bed.wav_duration(bytes(data), "x")),
            ("play", 0.0))
        # End to end: resume with sentinel WAVs plays many chunks
        # and only finishes at the (tiny) timer, not after chunk 1.
        self.mock.wav_sentinel = True
        base = self.home / "ai" / "bedtime"
        base.mkdir(parents=True)
        old_story = base / "20260101-sentinel"
        old_story.mkdir()
        (old_story / "story.txt").write_text(long_passage(4, 30))
        (old_story / "state.json").write_text(json.dumps({
            "seed": "lantern", "style": "cozy",
            "spoken_chars": 200, "shelf": "draft"}))
        result = self.run_cli("--resume", "--minutes", "0.04",
                              PLAYER_SLEEP="0.03")
        self.assertEqual(result.returncode, 0,
                         result.stdout + result.stderr)
        self.assertIn("Done.", result.stdout)
        plays = (self.home / "player.log").read_text().splitlines()
        self.assertGreater(len(plays), 3, plays)

    def test_recap_text_toggle_and_not_in_transcript(self):
        path = self.make()
        story = bed.load_story(path)
        recap = bed.recap_text(story)
        self.assertIn("Previously on", recap)
        self.assertIn("Mara", recap)
        self.assertIn("warm room", recap)
        # Menu: c toggles the default-on recap off.
        result, out = self.menu(["2", "c", ""], dirs=[path])
        self.assertIn("--no-recap", result)
        # CLI resume of an old story speaks recap, transcript clean.
        base = self.home / "ai" / "bedtime"
        base.mkdir(parents=True)
        old_story = base / "20260101-old"
        old_story.mkdir()
        text = ("Mara opened the theater door. Rain fell softly "
                "over the marquee while the lantern glowed.")
        (old_story / "story.txt").write_text(text)
        (old_story / "state.json").write_text(json.dumps({
            "seed": "lantern", "style": "cozy",
            "spoken_chars": 35, "shelf": "draft",
            "updated": "2026-01-01T12:00:00",
            "bible": {"characters": ["Mara - clerk"], "places": [],
                      "promises": [], "current_scene": "Rain."}}))
        result = self.run_cli("--resume", "--minutes", "0.04",
                              PLAYER_SLEEP="0.03")
        self.assertEqual(result.returncode, 0,
                         result.stdout + result.stderr)
        self.assertIn("Previously on", self.mock.tts[0][1]["input"])
        self.assertNotIn("Previously on",
                         (old_story / "story.txt").read_text())

    def test_chapters_title_state_settings_and_announce(self):
        path = self.make()
        story = bed.load_story(path)
        title = bed.chapter_title(story, 2)
        self.assertTrue(title)
        chapter = story.add_chapter(title, 10)
        self.assertEqual(chapter["number"], 1)
        self.assertEqual(self.state_of(path)["chapters"][0]["title"],
                         title)
        result, out = self.menu(["8", "8", "3", "b", "q"])
        self.assertEqual(self.menu_prefs["chapter_minutes"], 20.0)
        self.assertIn("Chapters:", out)
        # Live announce: tiny interval, stop once a chapter lands.
        old = (bed.KOBOLD_URL, bed.KOKORO_URL)
        bed.KOBOLD_URL = bed.KOKORO_URL = self.mock.url
        try:
            story2 = bed.load_story(self.make(
                "20260102-chapters", state={
                    "seed": "lanterns", "style": "cozy",
                    "spoken_chars": 0, "shelf": "draft"},
                text=long_passage(3)))
            controls = bed.Controls(5, chapter_minutes=0.001)
            controls.deadline = time.monotonic() + 90
            runner = threading.Thread(
                target=bed.run_story,
                args=(story2, 24576, 5, "af_heart", 0.92,
                      [str(self.player)]),
                kwargs={"input_stream": False, "controls": controls},
                daemon=True)
            runner.start()
            deadline = time.time() + 10
            while time.time() < deadline and not story2.chapters():
                time.sleep(0.05)
            self.assertTrue(story2.chapters())
            controls.stop_requested.set()
            runner.join(timeout=10)
            self.assertFalse(runner.is_alive())
            self.assertTrue(any("Chapter 1" in p["input"]
                                for _, p in self.mock.tts))
        finally:
            bed.KOBOLD_URL, bed.KOKORO_URL = old

    def test_fork_copies_spoken_only_and_menu_flow(self):
        text = ("Heard part one. Heard part two. "
                "Unheard lookahead that must not fork.")
        path = self.make(text=text, state={
            "seed": "lantern", "style": "harbor", "spoken_chars": 33,
            "tags": "rain", "corrections": ["keep Mara kind"],
            "voices": {"Mara": "bf_emma"}, "shelf": "library",
            "title": "Lantern", "bible": {"characters": ["Mara"]}})
        fork = bed.fork_story(path)
        self.assertEqual(fork.text, text[:33])
        self.assertEqual(fork.shelf, "draft")
        self.assertEqual(fork.corrections, ["keep Mara kind"])
        self.assertEqual(fork.character_voice("Mara"), "bf_emma")
        self.assertEqual(fork.state["forked_from"], path.name)
        self.assertEqual((path / "story.txt").read_text(), text)
        # Menu: fork, change an aspect, resume the fork.
        result, out = self.menu(
            ["7", "2", "1", "8", "she is a robot now", ""],
            real_dirs=True)
        self.assertEqual(result[0], "--resume")
        self.assertNotEqual(result[1], str(path))
        fork_state = self.state_of(result[1])
        self.assertTrue(any("robot" in c
                            for c in fork_state["corrections"]))
        # Live /fork keeps playing the original, creates a draft.
        story = bed.load_story(path)
        bed.tag_input_loop(story, threading.Event(),
                           io.StringIO("/fork\n"), bed.Controls(60))
        forks = [d for d in self.home.iterdir()
                 if d.is_dir() and "fork" in d.name]
        self.assertTrue(forks)

    def test_voice_preview_picker_and_character_assignment(self):
        previews = []
        old_preview = bed.preview_voice
        bed.preview_voice = lambda voice, say=None: previews.append(voice)
        try:
            # Settings -> Voice preview -> flat list p4 preview, 4 use
            result, out = self.menu(
                ["8", "7", "p4", "4", "b", "q"])
            self.assertEqual(previews, ["af_heart"])
            self.assertIn("grade A", out)
            self.assertIn("female japanese bright", out)
            # Settings -> Narrator -> type a friendly name
            result, out = self.menu(
                ["8", "1", "male american deep", "b", "q"])
            self.assertEqual(self.menu_prefs["voice"], "am_fenrir")
            self.assertEqual(self.menu_prefs["narrator"], "custom")
        finally:
            bed.preview_voice = old_preview
        # Per-story character voices: Mara -> af_bella, persisted.
        path = self.make()
        result, out = self.menu(
            ["7", "1", "1", "9", "1", "3", "b", "b", "b", "q"],
            real_dirs=True)
        self.assertIn("Mara", out)
        self.assertEqual(self.state_of(path)["voices"]["Mara"],
                         "af_bella")
        # Phone assignment + status listing.
        story = bed.load_story(path)
        controls = bed.Controls(60)
        status = bed.apply_phone_control(
            story, controls, "character_voice",
            {"name": "Mara", "voice": "bm_george"})
        self.assertEqual(story.character_voice("Mara"), "bm_george")
        self.assertIn(["Mara", "bm_george"], status["characters"])
        self.assertEqual(len(status["voice_options"]),
                         54 + len(bed.saved_blends()))

    def test_blend_syntax_lang_and_saved_crud(self):
        # Verified Kokoro-FastAPI weighted syntax: ratios in parens.
        self.assertEqual(bed.blend_string("af_bella", "af_sky", 70),
                         "af_bella(70)+af_sky(30)")
        self.assertEqual(bed.blend_string("af_bella", "af_sky", 5),
                         "af_bella(10)+af_sky(90)")
        self.assertEqual(bed.parse_blend("af_bella(2)+af_sky(1)"),
                         [("af_bella", 2.0), ("af_sky", 1.0)])
        self.assertEqual(bed.parse_blend("af_bella+af_sky"),
                         [("af_bella", 1.0), ("af_sky", 1.0)])
        self.assertEqual(bed.parse_blend("af_bella(0)+af_sky"), [])
        self.assertEqual(bed.parse_blend("not a voice!"), [])
        # lang_code follows majority weight; equal Brit/US -> b.
        self.assertEqual(bed.lang_code_for("bf_emma(70)+af_sky(30)"),
                         "b")
        self.assertEqual(bed.lang_code_for("af_sky(90)+bm_george(10)"),
                         "a")
        self.assertEqual(bed.lang_code_for("jf_alpha(60)+af_heart(40)"),
                         "a")
        # Weighted blend resolves iff both halves are served.
        old = (bed._VOICES_CACHE, bed._VOICE_CATALOG_CACHE)
        bed._VOICES_CACHE = ({"af_bella", "af_sky", "af_heart"}, True)
        bed._VOICE_CATALOG_CACHE = None
        try:
            self.assertEqual(
                bed.resolve_voice("af_bella(70)+af_sky(30)"),
                "af_bella(70)+af_sky(30)")
            self.assertEqual(
                bed.resolve_voice("af_bella(70)+nope(30)"), "af_heart")
        finally:
            bed._VOICES_CACHE, bed._VOICE_CATALOG_CACHE = old
        # Saved blends live in preferences; junk entries dropped.
        store = {"voice_blends": {"Good": "af_bella(70)+af_sky(30)",
                                  "Bad": "nope", "Also bad": 7}}
        old_prefs = (bed.load_preferences, bed.save_preferences)
        bed.load_preferences = lambda: dict(store)
        bed.save_preferences = lambda data: store.update(data)
        try:
            self.assertEqual(bed.saved_blends(),
                             {"Good": "af_bella(70)+af_sky(30)"})
            bed.save_blend("Night", "bf_emma(60)+af_heart(40)")
            bed.rename_blend("Night", "Late Night")
            self.assertIn("Late Night", bed.saved_blends())
            bed.delete_blend("Good")
            self.assertEqual(bed.saved_blends(),
                             {"Late Night": "bf_emma(60)+af_heart(40)"})
        finally:
            bed.load_preferences, bed.save_preferences = old_prefs
        # A rejected blend falls back to af_heart, never crashes.
        calls = []
        old_bytes = bed.http_bytes

        def rejecting(url, payload, timeout=120):
            calls.append((payload["voice"], payload["lang_code"]))
            if "+" in payload["voice"]:
                raise bed.BedtimeError(
                    "Kokoro returned HTTP 400: voice not found")
            return make_wav(0.1)
        bed.http_bytes = rejecting
        try:
            audio = bed.synthesize("hello", "bf_emma(70)+af_sky(30)",
                                   0.92, fallback_voice="af_heart")
        finally:
            bed.http_bytes = old_bytes
        self.assertTrue(audio.startswith(b"RIFF"))
        self.assertEqual(calls, [("bf_emma(70)+af_sky(30)", "b"),
                                 ("af_heart", "a")])

    def test_voice_mixing_studio_menu_and_assignments(self):
        previews = []
        old_preview = bed.preview_voice
        bed.preview_voice = lambda voice, say=None: previews.append(voice)
        blend = "af_bella(70)+af_sky(30)"
        try:
            # Settings -> 9 Studio -> n -> A/B by friendly name
            # -> + (60, previews) -> 7 (70, previews) -> p -> save.
            result, out = self.menu(
                ["8", "9", "n", "female american warm",
                 "female american bright",
                 "+", "7", "p", "s", "Bella Sky", "b", "b", "q"])
            self.assertIn("VOICE MIXING STUDIO", out)
            self.assertIn("af_bella(60)+af_sky(40)", out)
            self.assertEqual(previews,
                             ["af_bella", "af_sky",
                              "af_bella(60)+af_sky(40)", blend, blend])
            self.assertEqual(self.menu_prefs["voice_blends"],
                             {"Bella Sky": blend})
            # Saved blend is a direct narrator option.
            previews.clear()
            result, out = self.menu(
                ["8", "1", "1", "b", "q"],
                prefs={"voice_blends": {"Bella Sky": blend}})
            self.assertIn("Bella Sky", out)
            self.assertEqual(self.menu_prefs["voice"], blend)
            self.assertEqual(self.menu_prefs["narrator"], "custom")
            # ...and leads the voice-preview picker as Saved blends.
            result, out = self.menu(
                ["8", "7", "p1", "1", "b", "q"],
                prefs={"voice_blends": {"Bella Sky": blend}})
            self.assertIn("Saved blends", out)
            self.assertEqual(previews, [blend])
            # Rename + delete from the studio shelf.
            result, out = self.menu(
                ["8", "9", "1", "2", "Sky Bella", "3", "y",
                 "b", "b", "q"],
                prefs={"voice_blends": {"Bella Sky": blend}})
            self.assertIn("Renamed to 'Sky Bella'", out)
            self.assertEqual(self.menu_prefs["voice_blends"], {})
        finally:
            bed.preview_voice = old_preview
        # Character assignment stores the resolved blend string, so
        # deleting the saved name later cannot break the story.
        path = self.make()
        result, out = self.menu(
            ["7", "1", "1", "9", "1", "1", "b", "b", "b", "q"],
            prefs={"voice_blends": {"Bella Sky": blend}},
            real_dirs=True)
        self.assertEqual(self.state_of(path)["voices"]["Mara"], blend)

    def test_live_voice_catalog_groups_extras_and_lang_code(self):
        live = ("af_alloy af_amelia_inno af_aoede af_bella "
                "af_goodall_inno af_heart af_jadzia af_jessica af_kore "
                "af_nicole af_nova af_river af_sarah af_sky af_v0 "
                "af_v0bella af_v0irulan af_v0nicole af_v0sarah af_v0sky "
                "am_adam am_echo am_eric am_fenrir am_liam am_michael "
                "am_onyx am_price_inno am_puck am_santa am_v0adam "
                "am_v0gurney am_v0michael bf_alice bf_emma bf_isabella "
                "bf_lily bf_v0emma bf_v0isabella bm_atten_inno "
                "bm_daniel bm_fable bm_george bm_lewis bm_v0george "
                "bm_v0lewis ef_dora em_alex em_santa ff_siwis hf_alpha "
                "hf_beta hm_omega hm_psi if_sara im_nicola jf_alpha "
                "jf_gongitsune jf_nezumi jf_tebukuro jm_kumo pf_dora "
                "pm_alex pm_santa zf_xiaobei zf_xiaoni zf_xiaoxiao "
                "zf_xiaoyi zm_yunjian zm_yunxi zm_yunxia "
                "zm_yunyang").split()
        self.assertEqual(len(live), 72)
        groups = dict(bed.group_voices(live + ["xx_mystery"]))
        self.assertIn("af_amelia_inno", groups["Community / custom"])
        self.assertIn("af_jadzia", groups["Community / custom"])
        self.assertIn("bm_atten_inno", groups["Community / custom"])
        self.assertIn("af_v0bella", groups["Legacy v0"])
        self.assertIn("bm_v0lewis", groups["Legacy v0"])
        self.assertIn("af_heart", groups["American English, female"])
        self.assertIn("xx_mystery", groups["Other"])
        # Live endpoint shape: id/name/overall_grade, grades shown.
        old = (bed.http_json, bed._VOICES_CACHE,
               bed._VOICE_CATALOG_CACHE)
        bed._VOICES_CACHE = None
        bed._VOICE_CATALOG_CACHE = None
        bed.http_json = lambda *a, **k: {"voices": [
            {"id": "af_heart", "name": "Heart", "overall_grade": "A"},
            {"id": "af_jadzia", "name": "Jadzia"},
            {"id": "jf_alpha", "name": "Alpha",
             "overall_grade": "C+"}]}
        try:
            groups, verified, meta = bed.voice_catalog()
            self.assertTrue(verified)
            self.assertEqual(
                bed.voice_label("af_heart", meta),
                "female american familiar (af_heart)  (grade A)")
            self.assertIn("Community / custom", dict(groups))
            # Blend resolves when both halves are served.
            self.assertEqual(bed.resolve_voice("af_heart+jf_alpha"),
                             "af_heart+jf_alpha")
            self.assertEqual(bed.resolve_voice("af_heart+nope"),
                             "af_heart")
        finally:
            (bed.http_json, bed._VOICES_CACHE,
             bed._VOICE_CATALOG_CACHE) = old
        # lang_code: British -> b, everything else -> a, always sent.
        self.assertEqual(bed.lang_code_for("bf_emma"), "b")
        self.assertEqual(bed.lang_code_for("bm_george+af_sky"), "b")
        self.assertEqual(bed.lang_code_for("jf_alpha"), "a")
        self.assertEqual(bed.lang_code_for("af_heart"), "a")
        payloads = []
        old_bytes = bed.http_bytes
        bed.http_bytes = lambda url, payload, timeout=120: (
            payloads.append(payload) or make_wav(0.1))
        try:
            bed.synthesize("hello", "jf_alpha", 0.92)
            bed.synthesize("hello", "bf_emma", 0.92)
        finally:
            bed.http_bytes = old_bytes
        self.assertEqual([p["lang_code"] for p in payloads],
                         ["a", "b"])


class PasteDrainTests(unittest.TestCase):
    """Dec 30 2026 cascade: paste at the seed prompt fired leftover
    lines through Minutes and Choose ("u" = undo). Simulated paste
    over a real pipe through the raw-fd reader."""

    def pipe_reader(self, data):
        read_fd, write_fd = os.pipe()
        os.write(write_fd, data)
        os.close(write_fd)
        self.addCleanup(os.close, read_fd)
        return bed._PasteLineReader(read_fd)

    def test_multiline_paste_joins_into_one_answer(self):
        read_fd, write_fd = os.pipe()
        os.write(write_fd, b"line two\n\n")
        os.close(write_fd)
        old_stdin, old_reader = sys.stdin, bed._STDIN_READER
        sys.stdin = os.fdopen(read_fd, "r")
        bed._STDIN_READER = None
        try:
            joined = bed._drain_paste("line one")
        finally:
            sys.stdin.close()
            sys.stdin = old_stdin
            bed._STDIN_READER = old_reader
        # Trailing blank line (code-block paste) adds nothing and,
        # crucially, is consumed instead of submitting the next prompt.
        self.assertEqual(joined, "line one line two")

    def test_seed_prompt_takes_whole_spec_paste(self):
        reader = self.pipe_reader(
            b"##TITLE## Lantern\n##CAST## Mara\n##BEATS## rain\n")
        with io.StringIO() as buf, \
                contextlib.redirect_stdout(buf):
            seed = bed._prompt_seed(reader)
        idea, quick = bed.parse_quickfire(seed)
        self.assertEqual(quick, {"title": "Lantern", "cast": "Mara",
                                 "beats": "rain"})
        # Nothing left queued to cascade into Minutes/Choose.
        self.assertEqual(reader.readline(), "")

    def test_seed_prompt_bracketed_paste_markers_stripped(self):
        reader = self.pipe_reader(
            b"\x1b[200~line one\nline two\x1b[201~")
        with contextlib.redirect_stdout(io.StringIO()):
            seed = bed._prompt_seed(reader)
        self.assertEqual(seed, "line one\nline two")

    def test_minutes_paste_leftover_drained_not_cascaded(self):
        reader = self.pipe_reader(b"45\nu\nChoose:\n")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(bed._prompt_minutes(reader), 45.0)
        self.assertEqual(reader.readline(), "")

    def test_minutes_non_number_reprompts_plainly(self):
        read_fd, write_fd = os.pipe()
        self.addCleanup(os.close, read_fd)
        reader = bed._PasteLineReader(read_fd)

        def feed():
            os.write(write_fd, b"u\nChoose:\n1. sheep\n")
            time.sleep(0.4)   # burst drained; human answers reprompt
            os.write(write_fd, b"30\n")
            os.close(write_fd)

        threading.Thread(target=feed).start()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(bed._prompt_minutes(reader), 30.0)
        self.assertIn("Minutes must be a number", buf.getvalue())

    def _pending_story(self, td):
        story = bed.Story(Path(td) / "s",
                          {"seed": "seed", "spoken_chars": 0}, "")
        story.dir.mkdir(parents=True)
        story.story_path.touch()
        story.save_state()
        bed.set_mode(story, "adventure")
        bed.present_choices(story, bed.parse_choices(
            "1. Go left [safe]\n2. Go right [bold]\n"
            "3. Stay [cozy]\n", 3), now=1000)
        return story

    def test_choice_paste_burst_executes_one_pick_only(self):
        with tempfile.TemporaryDirectory() as td:
            story = self._pending_story(td)
            reader = self.pipe_reader(b"2\nu\n1\n")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                bed.tag_input_loop(story, threading.Event(),
                                   io.StringIO(""), reader=reader)
            adv = bed.adventure_state(story)
            # Picked Go right once; the leftover "u"/"1" never fired.
            self.assertEqual([c["text"] for c in adv["choice_log"]],
                             ["Go right"])
            self.assertIsNone(adv["pending"])
            self.assertIn("ignored 2 pasted line(s)", buf.getvalue())

    def test_choice_insert_paste_joins_as_one_insert(self):
        with tempfile.TemporaryDirectory() as td:
            story = self._pending_story(td)
            reader = self.pipe_reader(b"open the door\nslowly\n")
            with contextlib.redirect_stdout(io.StringIO()):
                bed.tag_input_loop(story, threading.Event(),
                                   io.StringIO(""), reader=reader)
            adv = bed.adventure_state(story)
            self.assertEqual(len(adv["choice_log"]), 1)
            self.assertIn("open the door slowly",
                          adv["choice_log"][0]["text"])



class QuickfireTests(unittest.TestCase):
    def test_parse_quickfire_directives(self):
        idea, found = bed.parse_quickfire(
            "a motel radio ##TAGS## neon, rain ##STYLE## cozy "
            "##CUSTOM## slow burn ##VOICE## af_heart ##MINUTES## 45")
        self.assertEqual(idea, "a motel radio")
        self.assertEqual(found, {"tags": "neon, rain", "style": "cozy",
                                 "custom_prompt": "slow burn",
                                 "voice": "af_heart", "minutes": "45"})

    def test_parse_quickfire_plain_and_unknown(self):
        self.assertEqual(bed.parse_quickfire("just an idea"),
                         ("just an idea", {}))
        idea, found = bed.parse_quickfire("keep ##WAT## this")
        self.assertEqual((idea, found), ("keep ##WAT## this", {}))


class SpecControlsTests(unittest.TestCase):
    """Dec 31 2026: Jimi asked where heat/mode/choice-range live in
    the template -- ##MODE## ##HEAT## ##CHOICES## spec fields."""

    def make_story(self, td):
        story = bed.Story(Path(td) / "s",
                          {"seed": "seed", "spoken_chars": 0}, "")
        story.dir.mkdir(parents=True)
        story.story_path.touch()
        story.save_state()
        return story

    def test_parse_fields_and_dash_is_unset(self):
        idea, quick = bed.parse_quickfire(
            "##TITLE## Lantern ##MODE## adventure ##HEAT## 2 "
            "##CHOICES## dark count=5 ##END##")
        self.assertEqual(quick["mode"], "adventure")
        self.assertEqual(quick["heat"], "2")
        self.assertEqual(quick["choices"], "dark count=5")
        _idea, quick = bed.parse_quickfire(
            "##MODE##\n-\n##HEAT##\n-\n##CHOICES##\n-\n##END##")
        self.assertEqual(quick, {})

    def test_heat_and_mode_value_scales(self):
        for raw, want in (("clean", "clean"), ("0", "clean"),
                          ("flirty", "flirty"), ("1", "flirty"),
                          ("spicy", "spicy"), ("2", "spicy"),
                          ("2/4", "spicy"), ("extra", "extra"),
                          ("extra-spicy", "extra"), ("3", "extra"),
                          ("filthy", "filthy"), ("4", "filthy")):
            self.assertEqual(bed.parse_heat_value(raw), want, raw)
        for raw in ("", "-", "lukewarm", "5", "-1"):
            self.assertIsNone(bed.parse_heat_value(raw), raw)
        for mode in ("bedtime", "adventure", "drift"):
            self.assertEqual(bed.parse_mode_value(mode), mode)
        self.assertIsNone(bed.parse_mode_value("chaos"))
        self.assertIsNone(bed.parse_mode_value(""))

    def test_apply_spec_controls_preset_then_explicit_heat(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            lines = bed.apply_spec_controls(story, {
                "mode": "drift", "heat": "3",
                "choices": "dark, count=5, drift=45, alignment=off"})
            adv = bed.adventure_state(story)
            self.assertEqual(adv["mode"], "drift")
            # Explicit ##HEAT## 3 beats the dark preset's spicy.
            self.assertEqual(adv["heat"], "extra")
            self.assertTrue(adv["heat_explicit"])
            self.assertEqual(adv["axes"]["dark"]["weight"], 3)
            self.assertFalse(adv["axes"]["alignment"]["on"])
            self.assertEqual(adv["choice_count"], 5)
            self.assertEqual(adv["drift_timeout"], 45)
            self.assertEqual(lines[0], "mode: drift")
            self.assertIn("heat: extra (3/4, explicit)", lines[1])
            self.assertIn("preset=dark", lines[2])
            self.assertIn("count=5", lines[2])
            again = bed.load_story(story.dir)
            self.assertEqual(bed.adventure_state(again)["heat"],
                             "extra")

    def test_invalid_spec_values_leave_settings_unchanged(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            bed.set_mode(story, "adventure")
            bed.set_heat(story, "spicy")
            lines = bed.apply_spec_controls(story, {
                "mode": "chaos", "heat": "lukewarm",
                "choices": "nope count=5"})
            adv = bed.adventure_state(story)
            self.assertEqual(adv["mode"], "adventure")
            self.assertEqual(adv["heat"], "spicy")
            # Bad preset validated first: count never half-applied.
            self.assertEqual(adv["choice_count"], 4)
            self.assertTrue(all("unchanged" in line for line in lines))
            with self.assertRaises(bed.BedtimeError):
                bed.parse_choices_command(story, "dark count=x")
            self.assertEqual(
                bed.adventure_state(story)["axes"].get(
                    "dark", {}).get("weight", 0), 0)

    def test_live_fields_and_paste(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            self.assertIn("heat: filthy (4/4",
                          bed.apply_live_field(story, None,
                                               "heat", "4"))
            self.assertEqual(bed.apply_live_field(
                story, None, "mode", "adventure"), "mode: adventure")
            out = bed.apply_live_field(story, None, "choices",
                                       "romantic count=3 heat=0")
            self.assertIn("preset=romantic", out)
            adv = bed.adventure_state(story)
            self.assertEqual(adv["choice_count"], 3)
            self.assertEqual(adv["heat"], "clean")
            self.assertTrue(adv["heat_explicit"])
            self.assertIn("heat: clean",
                          bed.apply_live_field(story, None, "heat", ""))
            read_fd, write_fd = os.pipe()
            os.write(write_fd, b"##MODE## drift\n##HEAT## spicy\n"
                               b"##CHOICES## cozy count=5\n")
            os.close(write_fd)
            self.addCleanup(os.close, read_fd)
            reader = bed._PasteLineReader(read_fd)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                bed.tag_input_loop(story, threading.Event(),
                                   io.StringIO(""), reader=reader)
            adv = bed.adventure_state(story)
            self.assertEqual(adv["mode"], "drift")
            # Explicit ##HEAT## wins over the cozy preset's clean,
            # even though template order lists HEAT before CHOICES.
            self.assertEqual(adv["heat"], "spicy")
            self.assertEqual(adv["choice_count"], 5)
            self.assertIn("mode: drift", buf.getvalue())

    def test_main_start_applies_spec_cli_heat_wins(self):
        with tempfile.TemporaryDirectory() as td:
            names = ("require_kobold", "require_player",
                     "ensure_kokoro", "run_story", "load_preferences",
                     "save_preferences", "BASE_DIR")
            old = {k: getattr(bed, k) for k in names}
            seen = {}
            try:
                bed.BASE_DIR = Path(td)
                bed.require_kobold = lambda any_model=False: (
                    bed.EXPECTED_MODEL, 24576)
                bed.require_player = lambda explicit=None: ["fake"]
                bed.ensure_kokoro = lambda: None
                bed.load_preferences = lambda: {}
                bed.save_preferences = lambda data: None
                bed.run_story = lambda story, *a, **k: (
                    seen.update(story=story) or 0)
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    self.assertEqual(bed.main([
                        "--new", "--minutes", "30",
                        "--heat", "flirty",
                        "--seed",
                        "##TITLE## Lantern ##MODE## adventure "
                        "##HEAT## 4 ##CHOICES## dark count=5 "
                        "##STORY## Mara lit the lamp. ##END##"]), 0)
                adv = bed.adventure_state(seen["story"])
                self.assertEqual(adv["mode"], "adventure")
                # CLI --heat wins over ##HEAT## 4.
                self.assertEqual(adv["heat"], "flirty")
                self.assertTrue(adv["heat_explicit"])
                self.assertEqual(adv["choice_count"], 5)
                self.assertEqual(adv["axes"]["dark"]["weight"], 3)
                out = buf.getvalue()
                self.assertIn("Spec mode: adventure", out)
                self.assertIn("Spec choices updated:", out)
                self.assertNotIn("Spec heat:", out)
                # Menu forwards ##HEAT## + ##CHOICES## as CLI flags;
                # explicit --heat still wins over the preset.
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(bed.main([
                        "--new", "--minutes", "30", "--seed", "lamp",
                        "--choices", "filthy count=3",
                        "--heat", "flirty"]), 0)
                adv = bed.adventure_state(seen["story"])
                self.assertEqual(adv["heat"], "flirty")
                self.assertEqual(adv["choice_count"], 3)
            finally:
                for k, v in old.items():
                    setattr(bed, k, v)


class VoiceAttributionTests(unittest.TestCase):
    """Dec 29 2026: character voices rarely triggered because the
    model skipped [[Name]] markers, and auto-assignment ignored
    gender. Attribution post-parse + gender-matched rolls."""

    def make_story(self, td, seed="seed", bible=None):
        state = {"seed": seed, "spoken_chars": 0}
        if bible:
            state["bible"] = bible
        story = bed.Story(Path(td) / "s", state, "")
        story.dir.mkdir(parents=True)
        story.story_path.touch()
        story.save_state()
        return story

    def speakers(self, raw, cast=()):
        clean, spans = bed.parse_speakers(raw, known_cast=cast)
        return clean, [(clean[sp["start"]:sp["end"]], sp["speaker"])
                       for sp in spans]

    def test_unmarked_dialogue_attributed_both_directions(self):
        _clean, got = self.speakers(
            '"Rain again," Mara said. Jon shrugged. '
            '"Whatever," said Jon. Mara asked, "Coming?"',
            cast=["Mara", "Jon"])
        self.assertEqual(got, [('"Rain again,"', "Mara"),
                               ('"Whatever,"', "Jon"),
                               ('"Coming?"', "Mara")])

    def test_unmarked_without_cast_uses_speech_verb_name(self):
        _clean, got = self.speakers('"Rain again," Mara said.')
        self.assertEqual(got, [('"Rain again,"', "Mara")])

    def test_uncertain_dialogue_stays_narrator(self):
        _clean, got = self.speakers(
            '"Mystery words." The wind blew. "More," someone said.',
            cast=["Mara"])
        self.assertEqual(got, [])
        # Unknown name while a cast is known: not confident.
        _clean, got = self.speakers('"Hi," Zxq said.', cast=["Mara"])
        self.assertEqual(got, [])

    def test_pronoun_only_when_one_gender_match(self):
        _clean, got = self.speakers(
            '"Hi," she said. "Yo," he said.',
            cast=[("Mara", "female"), ("Jon", "male")])
        self.assertEqual(got, [('"Hi,"', "Mara"), ('"Yo,"', "Jon")])
        _clean, got = self.speakers(
            '"Hi," she said.',
            cast=[("Mara", "female"), ("June", "female")])
        self.assertEqual(got, [])

    def test_marker_span_never_overridden_and_offsets_exact(self):
        clean, got = self.speakers(
            '  [[Mara]] "Marked." "Also mine," Mara added.  ')
        self.assertEqual(got, [('"Marked."', "Mara"),
                               ('"Also mine,"', "Mara")])
        self.assertNotIn("[[", clean)

    def test_instructions_require_markers_every_line(self):
        self.assertIn("SPEAKER MARKERS ARE REQUIRED", bed.INSTRUCTIONS)
        self.assertIn("EVERY line of dialogue", bed.INSTRUCTIONS)

    def test_voice_gender_prefixes_and_blends(self):
        self.assertEqual(bed.voice_gender("af_bella"), "female")
        self.assertEqual(bed.voice_gender("bm_george"), "male")
        self.assertEqual(bed.voice_gender("jf_alpha"), "female")
        self.assertEqual(bed.voice_gender("female japanese bright"),
                         "female")
        self.assertEqual(
            bed.voice_gender("af_bella(70)+am_michael(30)"), "female")
        self.assertIsNone(bed.voice_gender("nonsense"))

    def test_parse_cast_forms(self):
        cast = bed.parse_cast(
            "Mara:f, Jon (male); Vex; Noodle:af_bella, "
            "Old Tom - a gruff man")
        self.assertEqual(cast[0], ("Mara", "female", None))
        self.assertEqual(cast[1], ("Jon", "male", None))
        self.assertEqual(cast[2], ("Vex", None, None))
        self.assertEqual(cast[3], ("Noodle", "female", "af_bella"))
        self.assertEqual(cast[4], ("Old Tom", "male", None))

    def test_gender_matched_random_assignment_stable(self):
        import random as _random
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            _random.seed(7)
            mara = story.voice_for("Mara", "af_heart", gender="female")
            jon = story.voice_for("Jon", "af_heart", gender="male")
            self.assertEqual(bed.voice_gender(mara), "female")
            self.assertEqual(bed.voice_gender(jon), "male")
            self.assertNotEqual(mara, jon)
            self.assertEqual(story.voice_for("Mara", "af_heart"), mara)
            again = bed.load_story(story.dir)
            self.assertEqual(again.voice_for("Jon", "af_heart"), jon)
            self.assertEqual(again.character_gender("Mara"), "female")

    def test_gender_inferred_from_bible_and_seed(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(
                td, seed="Zxq keeps the lighthouse; he never sleeps.",
                bible={"characters": ["Wisp - a girl who collects "
                                      "bells, she/her"]})
            self.assertEqual(story.character_gender("Wisp"), "female")
            self.assertEqual(story.character_gender("Zxq"), "male")
            self.assertEqual(
                bed.voice_gender(story.voice_for("Wisp", "af_heart")),
                "female")
            self.assertEqual(
                bed.voice_gender(story.voice_for("Zxq", "af_heart")),
                "male")

    def test_assign_cast_streamlined_and_reroll(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            assigned = story.assign_cast(
                bed.parse_cast("Mara:f, Jon:m, Vex:bm_george"),
                "af_heart")
            self.assertEqual(bed.voice_gender(assigned["Mara"]),
                             "female")
            self.assertEqual(bed.voice_gender(assigned["Jon"]), "male")
            self.assertEqual(assigned["Vex"], "bm_george")
            kept = story.assign_cast(bed.parse_cast("Mara:f, Jon:m"),
                                     "af_heart")
            self.assertEqual(kept["Mara"], assigned["Mara"])
            rerolled = story.auto_assign_voices("af_heart", reroll=True)
            self.assertEqual(bed.voice_gender(rerolled["Mara"]),
                             "female")
            self.assertEqual(bed.voice_gender(rerolled["Jon"]), "male")

    def test_gender_majority_pronouns_mixed_scene(self):
        # Real scenes mention both genders; majority evidence wins
        # (old exclusive-or returned None -> whole-pool roll).
        self.assertEqual(
            bed.infer_gender(
                "Yuna",
                "Yuna laughed; she tucked her hair back, her eyes on "
                "him as she leaned closer."),
            "female")
        self.assertEqual(bed.infer_gender("Yuna"), "female")
        self.assertEqual(bed.infer_gender("Mina"), "female")

    def test_wrong_voice_corrected_once_gender_known(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            story.state.setdefault("voices", {})["Yuna"] = "am_fenrir"
            story.state.setdefault("genders", {})["Yuna"] = "male"
            story.save_state()
            story.text = ("Yuna smiled. She brushed her hair back and "
                          "her laugh made her eyes shine; she was "
                          "happy, and everyone knew she was kind.")
            voice = story.voice_for("Yuna", "af_heart")
            self.assertEqual(bed.voice_gender(voice), "female")

    def test_cast_cli_arg_parses(self):
        args = bed.parse_args(["--new", "--cast", "Mara:f, Jon:m"])
        self.assertEqual(args.cast, "Mara:f, Jon:m")


class VoiceLockTests(unittest.TestCase):
    """Dec 31 2026: voices Jimi selected kept changing. Manual
    assignment locks; manual-only mode = narrator reads everyone
    not manually assigned."""

    def make_story(self, td, seed="seed"):
        story = bed.Story(Path(td) / "s",
                          {"seed": seed, "spoken_chars": 0}, "")
        story.dir.mkdir(parents=True)
        story.story_path.touch()
        story.save_state()
        return story

    def test_manual_assignment_locks_against_gender_correction(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            # Deliberately "wrong" gender voice, chosen by hand.
            story.set_character_voice("Yuna", "am_fenrir")
            self.assertTrue(story.voice_locked("Yuna"))
            story.text = ("Yuna smiled. She brushed her hair back; "
                          "her laugh, her eyes, she was happy and "
                          "she knew it.")
            self.assertEqual(story.voice_for("Yuna", "af_heart"),
                             "am_fenrir")
            again = bed.load_story(story.dir)
            self.assertTrue(again.voice_locked("yuna"))
            self.assertEqual(again.voice_for("Yuna", "af_heart"),
                             "am_fenrir")

    def test_lock_survives_reroll_and_cast_spec(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            story.set_character_voice("Mara", "af_bella")
            story.state.setdefault("bible", {})["characters"] = [
                "Mara - night clerk", "Jon - driver"]
            rerolled = story.auto_assign_voices("af_heart",
                                                reroll=True)
            self.assertEqual(rerolled["Mara"], "af_bella")
            cast = story.assign_cast(
                bed.parse_cast("Mara:bm_george"), "af_heart")
            self.assertEqual(cast["Mara"], "af_bella")

    def test_narrator_lock_and_auto_unlock(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            self.assertEqual(
                story.set_character_voice("Jon", "narrator"),
                "narrator")
            self.assertEqual(story.voice_for("Jon", "af_heart"),
                             "af_heart")
            self.assertEqual(
                story.set_character_voice("Jon", "auto"), "auto")
            self.assertFalse(story.voice_locked("Jon"))
            self.assertIsNone(story.character_voice("Jon"))
            rolled = story.voice_for("Jon", "af_heart", gender="male")
            self.assertEqual(bed.voice_gender(rolled), "male")

    def test_manual_mode_narrator_reads_unassigned(self):
        with tempfile.TemporaryDirectory() as td:
            old_base = bed.BASE_DIR
            bed.BASE_DIR = Path(td) / "base"
            try:
                story = self.make_story(td)
                auto_voice = story.voice_for(
                    "Mara", "af_heart", gender="female")
                self.assertNotEqual(auto_voice, "af_heart")
                self.assertEqual(story.set_voices_mode("manual"),
                                 "manual")
                # Old auto roll no longer speaks; no new rolls.
                self.assertEqual(story.voice_for("Mara", "af_heart"),
                                 "af_heart")
                self.assertEqual(story.voice_for("Jon", "af_heart"),
                                 "af_heart")
                self.assertNotIn("Jon", story.state.get("voices")
                                 or {})
                # Manual assignment still wins in manual mode.
                story.set_character_voice("Jon", "bm_george")
                self.assertEqual(story.voice_for("Jon", "af_heart"),
                                 "bm_george")
                # Mode persisted as preference for new stories.
                self.assertEqual(bed.preferred_voices_mode(),
                                 "manual")
                fresh = self.make_story(td + "x")
                self.assertEqual(fresh.voices_mode(), "manual")
                self.assertEqual(fresh.voice_for("Vex", "af_heart"),
                                 "af_heart")
                story.set_voices_mode("auto")
                self.assertEqual(story.voice_for("Mara", "af_heart"),
                                 auto_voice)
            finally:
                bed.BASE_DIR = old_base

    def test_live_commands_voices_mode_and_lock(self):
        with tempfile.TemporaryDirectory() as td:
            old_base = bed.BASE_DIR
            bed.BASE_DIR = Path(td) / "base"
            try:
                story = self.make_story(td)
                story.set_character_voice("Mara", "af_bella")
                lines = io.StringIO(
                    "/voices\n/voices mode manual\n/voices\n"
                    "/voice Mara narrator\n/voice Mara auto\n"
                    "/voices mode auto\n")
                said = []
                old_status = bed.status
                bed.status = said.append
                try:
                    bed.tag_input_loop(story, threading.Event(),
                                       lines)
                finally:
                    bed.status = old_status
                joined = "\n".join(said)
                self.assertIn("Mara = af_bella (locked)", joined)
                self.assertIn("voices mode: manual", joined)
                self.assertIn("locked to the narrator", joined)
                self.assertIn("Mara unlocked", joined)
                self.assertEqual(story.voices_mode(), "auto")
            finally:
                bed.BASE_DIR = old_base


class AdventureTests(unittest.TestCase):
    """Phase 1: adventure loop + character isolate, CLI core."""

    def make_story(self, td, seed="seed"):
        story = bed.Story(Path(td) / "s",
                          {"seed": seed, "spoken_chars": 0}, "")
        story.dir.mkdir(parents=True)
        story.story_path.touch()
        story.save_state()
        return story

    def test_mode_and_heat_state_persist(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            self.assertEqual(bed.adventure_state(story)["mode"],
                             "bedtime")
            bed.set_mode(story, "adventure")
            bed.set_heat(story, "extra-spicy")
            again = bed.load_story(story.dir)
            adv = bed.adventure_state(again)
            self.assertEqual(adv["mode"], "adventure")
            self.assertEqual(adv["heat"], "extra")
            with self.assertRaises(bed.BedtimeError):
                bed.set_heat(story, "lukewarm")

    def test_should_pause_and_drift_timer_pure(self):
        self.assertFalse(bed.should_pause("bedtime", 99))
        self.assertTrue(bed.should_pause("adventure", 1))
        self.assertFalse(bed.should_pause("drift", 2))
        self.assertTrue(bed.should_pause("drift", 3))
        self.assertFalse(bed.drift_auto_pick_due("adventure", 0, 999, 60))
        self.assertFalse(bed.drift_auto_pick_due("drift", 100, 159, 60))
        self.assertTrue(bed.drift_auto_pick_due("drift", 100, 160, 60))
        self.assertFalse(bed.drift_auto_pick_due("drift", None, 999, 60))

    def test_parse_choices_defensive(self):
        raw = ("Here are options:\n"
               "1. Follow her into the greenhouse [curious · tense]\n"
               "2) Take the bold road [bold · storyteller]\n"
               "- Slip out the side door [weird]\n"
               "3. Follow her into the greenhouse [dupe]\n"
               "4. Ask Mara what she wants [her move]\n"
               "5. Extra one beyond cap [x]\n")
        choices = bed.parse_choices(raw, 4)
        self.assertEqual(len(choices), 4)
        self.assertEqual(choices[0]["tags"], ["curious", "tense"])
        self.assertEqual(bed.storyteller_pick(choices), 1)
        self.assertEqual(len(bed.parse_choices("garbage\nno list", 4)), 4)
        self.assertEqual(len(bed.parse_choices("", 3)), 3)

    def test_pick_insert_reroll_undo_log_persists(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            bed.set_mode(story, "adventure")
            bed.present_choices(story, bed.parse_choices(
                "1. Go left [safe]\n2. Go right [bold]\n"
                "3. Stay [cozy]\n", 3), now=1000)
            kind, entry = bed.pick_choice(story, "2", now=1001)
            self.assertEqual((kind, entry["text"]), ("picked", "Go right"))
            self.assertEqual(bed.adventure_state(story)["steering"],
                             "Go right")
            bed.present_choices(story, bed.fallback_choices(), now=1002)
            kind, entry = bed.pick_choice(
                story, "climb the fire escape instead", now=1003)
            self.assertEqual(entry["source"], "inserted")
            bed.present_choices(story, bed.fallback_choices(), now=1004)
            self.assertEqual(bed.pick_choice(story, "r")[0], "reroll")
            self.assertIsNone(bed.adventure_state(story)["pending"])
            kind, entry = bed.pick_choice(story, "u")
            self.assertEqual((kind, entry["text"]),
                             ("undo", "climb the fire escape instead"))
            again = bed.load_story(story.dir)
            log = bed.adventure_state(again)["choice_log"]
            self.assertEqual([e["text"] for e in log], ["Go right"])

    def test_axes_presets_and_choices_command(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            bed.apply_choice_preset(story, "filthy")
            adv = bed.adventure_state(story)
            self.assertEqual(adv["heat"], "filthy")
            self.assertEqual(adv["axes"]["dirty-talk"]["weight"], 3)
            out = bed.parse_choices_command(
                story, "weirdness=high alignment=off count=5 drift=45")
            self.assertIn("count=5", out)
            adv = bed.adventure_state(story)
            self.assertEqual(adv["axes"]["weirdness"]["weight"], 3)
            self.assertFalse(adv["axes"]["alignment"]["on"])
            self.assertEqual(adv["choice_count"], 5)
            self.assertEqual(adv["drift_timeout"], 45)
            bed.parse_choices_command(story, "heat=clean")
            self.assertEqual(bed.adventure_state(story)["heat"], "clean")
            with self.assertRaises(bed.BedtimeError):
                bed.apply_choice_preset(story, "nope")

    def test_choice_prompt_carries_axes_heat_isolate(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            bed.set_mode(story, "adventure")
            bed.set_heat(story, "spicy")
            bed.isolate_character(story, "Mara")
            bed.set_dial(story, "Mara", "alignment", -5, slam=True)
            prompt = bed.build_choice_prompt(story)
            self.assertIn("INTENSITY CALIBRATION", prompt)
            self.assertIn("spicy", prompt)
            self.assertIn("Mara", prompt)
            self.assertIn("her move", prompt)
            self.assertIn("wicked", prompt)
            self.assertIn("direction", prompt)

    def test_isolate_dials_gradual_slam_definable(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            bed.isolate_character(story, "Mara")
            self.assertEqual(
                bed.set_dial(story, "Mara", "alignment", -5), -1)
            self.assertEqual(
                bed.set_dial(story, "Mara", "alignment", -5), -2)
            self.assertEqual(
                bed.set_dial(story, "Mara", "alignment", 5, slam=True), 5)
            self.assertEqual(bed.dial_word(story, "alignment", 5), "kind")
            bed.define_dial(story, "mischief", low="prim",
                            high="feral", default=1,
                            meaning="how much trouble she starts")
            self.assertEqual(bed.dial_value(story, "Mara", "mischief"), 1)
            self.assertEqual(
                bed.set_dial(story, "Mara", "mischief", 9, slam=True), 5)
            with self.assertRaises(bed.BedtimeError):
                bed.set_dial(story, "Mara", "undefined-dial", 1)
            self.assertEqual(bed.release_character(story), "Mara")
            self.assertIsNone(bed.adventure_state(story)["isolated"])

    def test_redefine_voice_pin_save_load_character(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            chars = Path(td) / "characters"
            bed.isolate_character(story, "Mara")
            bed.redefine_character(story, "Mara", "outfit",
                                   "green coat")
            bed.redefine_character(story, "Mara", "secret", "keeps keys")
            bed.set_dial(story, "Mara", "boldness", 4, slam=True)
            bed.define_dial(story, "mischief", low="prim", high="feral")
            bed.set_dial(story, "Mara", "mischief", 3, slam=True)
            self.assertEqual(
                bed.pin_character_voice(story, "Mara", "af_bella"),
                "af_bella")
            path = bed.save_character(story, "Mara", directory=chars)
            self.assertTrue(path.exists())
            self.assertEqual(bed.list_characters(chars), ["Mara"])
            # Snapshot: later edits do not mutate the saved copy.
            bed.redefine_character(story, "Mara", "outfit", "red dress")
            other = self.make_story(td + "-b")
            self.assertEqual(
                bed.load_character(other, "Mara", directory=chars),
                "Mara")
            sheet = bed.character_sheet(other, "Mara")
            self.assertEqual(sheet["fields"]["outfit"], "green coat")
            self.assertEqual(sheet["dials"]["boldness"], 4)
            self.assertEqual(other.character_voice("Mara"), "af_bella")
            self.assertIn("mischief", bed.dial_definitions(other))

    def test_live_adventure_commands(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            self.assertIn("adventure", bed.apply_adventure_command(
                story, None, "/mode adventure"))
            self.assertIn("spicy", bed.apply_adventure_command(
                story, None, "/heat spicy"))
            self.assertIn("Mara", bed.apply_adventure_command(
                story, None, "/isolate Mara"))
            out = bed.apply_adventure_command(
                story, None, "/align -5 slam")
            self.assertIn("wicked", out)
            out = bed.apply_adventure_command(
                story, None, "/dial Mara boldness 3 slam")
            self.assertIn("brazen", out)
            out = bed.apply_adventure_command(
                story, None, "/redefine outfit green coat")
            self.assertIn("green coat", out)
            self.assertIn("released", bed.apply_adventure_command(
                story, None, "/release"))
            self.assertIsNone(bed.apply_adventure_command(
                story, None, "/tags cozy"))
            self.assertIn("unknown preset", bed.apply_adventure_command(
                story, None, "/choices nope"))

    def test_writer_gate_presents_and_drift_autopicks(self):
        import threading as _threading
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            stop = _threading.Event()
            self.assertFalse(bed._adventure_writer_gate(story, 8192, stop))
            bed.set_mode(story, "adventure")
            adv = bed.adventure_state(story)
            adv["passages_since_choice"] = 1
            story.save_state()
            old = bed.generate_choices
            bed.generate_choices = lambda s, c=None: bed.parse_choices(
                "1. Go left [safe · storyteller]\n2. Go right [bold]\n"
                "3. Stay [cozy]\n", 3)
            try:
                self.assertTrue(
                    bed._adventure_writer_gate(story, 8192, stop))
            finally:
                bed.generate_choices = old
            pending = bed.adventure_state(story)["pending"]
            self.assertEqual(len(pending["choices"]), 3)
            # Adventure waits; drift auto-picks after timeout.
            self.assertTrue(bed._adventure_writer_gate(story, 8192, stop))
            bed.set_mode(story, "drift")
            adv = bed.adventure_state(story)
            adv["pending"]["presented_at"] = 0
            adv["drift_timeout"] = 1
            story.save_state()
            self.assertFalse(bed._adventure_writer_gate(story, 8192, stop))
            self.assertEqual(
                bed.adventure_state(story)["steering"], "Go left")

    def test_corrupt_state_and_edge_inputs(self):
        with tempfile.TemporaryDirectory() as td:
            story = bed.Story(
                Path(td) / "s",
                {"seed": "x", "adventure": "junk", "characters": [],
                 "dial_defs": 42}, "")
            story.dir.mkdir(parents=True)
            story.story_path.touch()
            self.assertEqual(bed.adventure_state(story)["mode"],
                             "bedtime")
            self.assertEqual(
                bed.isolate_character(story, "Nobody Yet"),
                "Nobody Yet")
            self.assertEqual(bed.list_characters(Path(td) / "nope"), [])
            with self.assertRaises(bed.BedtimeError):
                bed.load_character(story, "Ghost",
                                   directory=Path(td) / "nope")
            bed.present_choices(story, bed.fallback_choices())
            self.assertEqual(bed.pick_choice(story, "99")[0], "none")
            self.assertEqual(bed.pick_choice(story, "")[0], "none")
            self.assertIn("usage:", bed.apply_adventure_command(
                story, None, "/dial"))
            self.assertIn("-5..5", bed.apply_adventure_command(
                story, None, "/dial Mara alignment banana"))
            for raw in ("", None, "1.", "[tag] only", "no list here"):
                self.assertGreaterEqual(len(bed.parse_choices(raw, 4)), 3)

    def test_guidance_includes_choice_and_isolate(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            self.assertEqual(bed.adventure_guidance(story), "")
            bed.set_mode(story, "adventure")
            bed.isolate_character(story, "Mara")
            bed.present_choices(story, bed.fallback_choices())
            bed.pick_choice(story, "take the stairs")
            guidance = bed.adventure_guidance(story)
            self.assertIn("take the stairs", guidance)
            self.assertIn("Mara", guidance)
            self.assertIn("decision point", guidance)


class ForkEndingsNovelizeTests(unittest.TestCase):
    """Phase 2b: fork-from-choice, endings gallery, novelize."""

    def setUp(self):
        self.old_base = bed.BASE_DIR

    def tearDown(self):
        bed.BASE_DIR = self.old_base

    def make_story(self, td):
        bed.BASE_DIR = Path(td)
        story = bed.Story(Path(td) / "orig",
                          {"seed": "a lantern keeper",
                           "spoken_chars": 0, "title": "Lantern Tale"},
                          "")
        story.dir.mkdir(parents=True)
        story.story_path.touch()
        story.save_state()
        bed.set_mode(story, "adventure")
        story.text = "The lantern swung. "
        bed.present_choices(story, bed.parse_choices(
            "1. Follow the light [curious]\n2. Stay put [safe]\n"
            "3. Call out [bold]\n", 3), now=1000)
        bed.pick_choice(story, "1", now=1001)
        story.text += "She followed it down the pier. "
        bed.present_choices(story, bed.parse_choices(
            "1. Board the boat [bold]\n2. Wave instead [safe]\n"
            "3. Hide [weird]\n", 3), now=1002)
        bed.pick_choice(story, "2", now=1003)
        story.text += "[[Mara]] \"You came back.\" The foghorn sounded."
        story.state["spoken_chars"] = len(story.text)
        story.story_path.write_text(story.text, encoding="utf-8")
        story.save_state()
        return story

    def test_fork_before_choice_truncates_log_and_text(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            original_text = story.text
            fork = bed.fork_at_choice(story, 2)
            self.assertEqual(fork.shelf, "draft")
            self.assertTrue(fork.text.endswith("down the pier. "))
            log = bed.adventure_state(fork)["choice_log"]
            self.assertEqual(len(log), 1)
            self.assertEqual(log[0]["text"], "Follow the light")
            self.assertIsNone(bed.adventure_state(fork)["pending"])
            self.assertIn("before choice 2", fork.state["forked_at"])
            # Original untouched.
            self.assertEqual(story.text, original_text)
            self.assertEqual(
                len(bed.adventure_state(story)["choice_log"]), 2)
            with self.assertRaises(bed.BedtimeError):
                bed.fork_at_choice(story, 99)

    def test_fork_at_pending_decision(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            bed.present_choices(story, bed.parse_choices(
                "1. Run [bold]\n2. Wait [safe]\n3. Sing [weird]\n", 3),
                now=2000)
            fork = bed.fork_at_choice(story)
            self.assertEqual(fork.text, story.text)
            self.assertEqual(
                len(bed.adventure_state(fork)["choice_log"]), 2)
            self.assertIsNone(bed.adventure_state(fork)["pending"])

    def test_endings_gallery_and_library_shelf(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            ending = bed.record_ending(story, title="Foghorn Finale")
            self.assertEqual(ending["choices"], 2)
            self.assertEqual(story.shelf, "library")
            gallery = bed.endings_gallery()
            self.assertEqual(len(gallery), 1)
            self.assertEqual(gallery[0]["title"], "Foghorn Finale")
            self.assertEqual(gallery[0]["story"], "Lantern Tale")
            self.assertEqual(gallery[0]["shelf"], "library")
            # Fork does not inherit endings.
            fork = bed.fork_at_choice(story, 1)
            self.assertNotIn("endings", fork.state)

    def test_novelize_weaves_choices_and_exports(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            bed.record_ending(story, title="Foghorn Finale")
            novel = bed.novelize_text(story)
            self.assertIn("# Lantern Tale", novel)
            self.assertIn("> **Choice 1:** Follow the light [curious]",
                          novel)
            self.assertIn("> **Choice 2:** Wave instead [safe]", novel)
            self.assertIn('Mara: "You came back."', novel)
            self.assertNotIn("[[", novel)
            self.assertIn("## Ending: Foghorn Finale", novel)
            self.assertLess(novel.index("Choice 1"),
                            novel.index("Choice 2"))
            path = bed.export_novelize(story)
            self.assertTrue(path.is_file())
            self.assertEqual(path.parent.name, "exports")
            again = bed.export_novelize(story)
            self.assertNotEqual(path, again)  # never overwrites

    def test_live_commands(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            controls = bed.Controls(60)
            out = bed.apply_adventure_command(story, controls, "/fork 1")
            self.assertIn("forked to", out)
            out = bed.apply_adventure_command(story, controls, "/fork x")
            self.assertIn("usage: /fork", out)
            out = bed.apply_adventure_command(
                story, controls, "/ending Foghorn Finale")
            self.assertIn("ending recorded", out)
            out = bed.apply_adventure_command(story, controls, "/endings")
            self.assertIn("Foghorn Finale", out)
            out = bed.apply_adventure_command(story, controls, "/novelize")
            self.assertIn("novel exported to", out)


class PhoneAdventureTests(unittest.TestCase):
    """Phase 2a: phone choice screen on the existing phone server."""

    def test_phone_start_flag_parses(self):
        args = bed.parse_args(["--new", "--phone-start"])
        self.assertTrue(args.phone_start)
        self.assertFalse(args.phone)
        self.assertFalse(bed.parse_args(["--new"]).phone_start)

    def make_story(self, td):
        story = bed.Story(Path(td) / "s",
                          {"seed": "seed", "spoken_chars": 0}, "")
        story.dir.mkdir(parents=True)
        story.story_path.touch()
        story.save_state()
        return story

    def pending_story(self, td):
        story = self.make_story(td)
        bed.set_mode(story, "adventure")
        bed.present_choices(story, bed.parse_choices(
            "1. Go left [safe · cozy]\n2. Go right [bold]\n"
            "3. Stay [her move]\n", 3), now=1000)
        return story

    def test_status_payload_choices_cast_dials_heat_buzz(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.pending_story(td)
            bed.isolate_character(story, "Mara")
            bed.define_dial(story, "mischief", low="prim", high="feral",
                            default=1, meaning="chaos appetite")
            bed.set_dial(story, "Mara", "alignment", -5, slam=True)
            data = bed.phone_adventure_status(story, now=1001)
            self.assertEqual(data["mode"], "adventure")
            self.assertTrue(data["pending"])
            self.assertTrue(data["decision_id"])
            self.assertEqual(data["choices"][0]["tags"], ["safe", "cozy"])
            self.assertIn("Mara", data["cast"])
            self.assertEqual(data["isolated"], "Mara")
            dials = {d["name"]: d for d in data["dials"]}
            self.assertEqual(dials["alignment"]["word"], "wicked")
            self.assertEqual(dials["mischief"]["high"], "feral")
            self.assertTrue(data["buzz"])  # adventure default on
            bed.set_mode(story, "drift")
            self.assertFalse(bed.phone_adventure_status(story)["buzz"])
            controls = bed.Controls(60)
            out = bed.apply_phone_control(story, controls,
                                          "phone_buzz", True)
            self.assertTrue(out["adventure"]["buzz"])

    def test_phone_pick_insert_reroll_and_double_tap_stale(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.pending_story(td)
            controls = bed.Controls(60)
            did = bed.phone_adventure_status(story)["decision_id"]
            out = bed.apply_phone_control(
                story, controls, "pick",
                {"decision_id": did, "index": 1})
            self.assertFalse(out["adventure"]["pending"])
            self.assertEqual(out["adventure"]["choice_log_len"], 1)
            # Double-tap on the same screen: stale, no second steering.
            with self.assertRaises(ValueError):
                bed.apply_phone_control(
                    story, controls, "pick",
                    {"decision_id": did, "index": 0})
            self.assertEqual(
                len(bed.adventure_state(story)["choice_log"]), 1)
            # Insert-your-own, then reroll with a fresh decision.
            bed.present_choices(story, bed.fallback_choices(), now=1002)
            did = bed.phone_adventure_status(story)["decision_id"]
            bed.apply_phone_control(
                story, controls, "insert",
                {"decision_id": did, "text": "climb the fire escape"})
            log = bed.adventure_state(story)["choice_log"]
            self.assertEqual(log[-1]["source"], "inserted")
            bed.present_choices(story, bed.fallback_choices(), now=1003)
            did = bed.phone_adventure_status(story)["decision_id"]
            bed.apply_phone_control(story, controls, "reroll",
                                    {"decision_id": did})
            self.assertIsNone(bed.adventure_state(story)["pending"])
            with self.assertRaises(ValueError):  # stale after reroll
                bed.apply_phone_control(
                    story, controls, "pick",
                    {"decision_id": did, "index": 0})

    def test_phone_undo_guard_isolate_dial_heat_mode(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.pending_story(td)
            controls = bed.Controls(60)
            did = bed.phone_adventure_status(story)["decision_id"]
            bed.apply_phone_control(story, controls, "pick",
                                    {"decision_id": did, "index": 0})
            with self.assertRaises(ValueError):  # stale log length
                bed.apply_phone_control(story, controls, "undo",
                                        {"choice_log_len": 99})
            bed.apply_phone_control(story, controls, "undo",
                                    {"choice_log_len": 1})
            self.assertEqual(
                bed.adventure_state(story)["choice_log"], [])
            with self.assertRaises(ValueError):  # double undo
                bed.apply_phone_control(story, controls, "undo",
                                        {"choice_log_len": 1})
            bed.apply_phone_control(story, controls, "isolate",
                                    {"name": "Mara"})
            self.assertEqual(bed.adventure_state(story)["isolated"],
                             "Mara")
            out = bed.apply_phone_control(
                story, controls, "dial",
                {"name": "Mara", "dial": "boldness", "value": 4})
            dials = {d["name"]: d for d in out["adventure"]["dials"]}
            self.assertEqual(dials["boldness"]["value"], 4)  # slider slam
            self.assertEqual(dials["boldness"]["word"], "brazen")
            bed.apply_phone_control(story, controls, "isolate",
                                    {"name": ""})
            self.assertIsNone(bed.adventure_state(story)["isolated"])
            bed.apply_phone_control(story, controls, "heat_step", 1)
            self.assertEqual(bed.adventure_state(story)["heat"], "flirty")
            bed.apply_phone_control(story, controls, "heat", "filthy")
            bed.apply_phone_control(story, controls, "heat_step", 1)
            self.assertEqual(bed.adventure_state(story)["heat"], "filthy")
            bed.apply_phone_control(story, controls, "heat_step", -1)
            self.assertEqual(bed.adventure_state(story)["heat"], "extra")
            bed.apply_phone_control(story, controls, "adventure_mode",
                                    "drift")
            self.assertEqual(bed.adventure_state(story)["mode"], "drift")

    def test_disconnect_pauses_and_drift_still_auto_picks(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.pending_story(td)
            # No phone polling at all: writer gate waits, never picks.
            stop = bed.threading.Event()
            self.assertTrue(bed._adventure_writer_gate(story, None, stop))
            self.assertEqual(
                bed.adventure_state(story)["choice_log"], [])
            # Status polls are pure reads.
            for _ in range(3):
                bed.phone_adventure_status(story)
            self.assertIsNotNone(bed.adventure_state(story)["pending"])
            # Drift timeout is the only auto-pick path.
            bed.set_mode(story, "drift")
            adv = bed.adventure_state(story)
            adv["pending"]["presented_at"] = 0
            adv["drift_timeout"] = 1
            story.save_state()
            self.assertFalse(bed._adventure_writer_gate(story, None, stop))
            self.assertEqual(
                len(bed.adventure_state(story)["choice_log"]), 1)

    def test_phone_http_choice_flow_and_html(self):
        import urllib.request
        with tempfile.TemporaryDirectory() as td:
            story = self.pending_story(td)
            controls = bed.Controls(60)
            server, url = bed.start_phone_server(
                story, controls, port=0, bind="127.0.0.1")
            try:
                base, token = url.split("/?t=")
                html = urllib.request.urlopen(
                    base + "/?t=" + token, timeout=5).read().decode()
                for needle in ("navigator.vibrate", "Insert your own",
                               "Reroll choices", "Heat", "Isolate",
                               "decision_id"):
                    self.assertIn(needle, html)
                status = json.loads(urllib.request.urlopen(
                    base + "/api/status?t=" + token, timeout=5).read())
                did = status["adventure"]["decision_id"]
                self.assertEqual(len(status["adventure"]["choices"]), 3)
                req = urllib.request.Request(
                    base + "/api/control?t=" + token, method="POST",
                    data=json.dumps({
                        "action": "pick",
                        "value": {"decision_id": did, "index": 2},
                    }).encode(),
                    headers={"Content-Type": "application/json"})
                out = json.loads(
                    urllib.request.urlopen(req, timeout=5).read())
                self.assertFalse(out["adventure"]["pending"])
                # Replay of the same tap over HTTP is a clean 400.
                req = urllib.request.Request(
                    base + "/api/control?t=" + token, method="POST",
                    data=json.dumps({
                        "action": "pick",
                        "value": {"decision_id": did, "index": 2},
                    }).encode(),
                    headers={"Content-Type": "application/json"})
                with self.assertRaises(Exception) as caught:
                    urllib.request.urlopen(req, timeout=5)
                self.assertEqual(caught.exception.code, 400)
            finally:
                server.shutdown()
                server.server_close()

    def test_advanced_status_payload(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.pending_story(td)
            controls = bed.Controls(60)
            data = bed.phone_adventure_status(story, controls=controls)
            axes = {a["name"]: a for a in data["axes"]}
            self.assertEqual(axes["direction"]["weight"], 2)
            self.assertTrue(axes["direction"]["on"])
            self.assertEqual(axes["alignment"]["range"],
                             "kind to wicked")
            self.assertEqual(data["preset_groups"]["range"],
                             ["cozy", "romantic", "dark", "chaotic",
                              "lore", "hard"])
            self.assertEqual(data["preset_groups"]["heat"],
                             ["flirty", "spicy", "extra", "filthy"])
            self.assertIn("dark", data["presets"])
            self.assertEqual(data["choice_count"], 4)
            self.assertEqual(data["drift_timeout"], 60)
            self.assertEqual(data["ambience"], controls.ambience)
            self.assertEqual(data["ambiences"],
                             ["off", "rain", "train", "city"])
            self.assertIn(data["voices_mode"], ("auto", "manual"))

    def test_advanced_actions_persist(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.pending_story(td)
            controls = bed.Controls(60)
            with unittest.mock.patch.object(bed, "BASE_DIR", Path(td)):
                out = bed.apply_phone_control(
                    story, controls, "choices_axis",
                    {"axis": "intensity", "weight": 3})
                axes = {a["name"]: a
                        for a in out["adventure"]["axes"]}
                self.assertEqual(axes["intensity"]["weight"], 3)
                self.assertTrue(axes["intensity"]["on"])
                # On/off independent of weight.
                out = bed.apply_phone_control(
                    story, controls, "choices_axis",
                    {"axis": "intensity", "on": False})
                axes = {a["name"]: a
                        for a in out["adventure"]["axes"]}
                self.assertFalse(axes["intensity"]["on"])
                self.assertEqual(axes["intensity"]["weight"], 3)
                # Weight 0 turns the axis off; a new axis can be born.
                bed.apply_phone_control(
                    story, controls, "choices_axis",
                    {"axis": "mystery", "weight": 0})
                adv = bed.adventure_state(story)
                self.assertFalse(adv["axes"]["mystery"]["on"])
                out = bed.apply_phone_control(
                    story, controls, "choices_preset", "dark")
                self.assertEqual(out["adventure"]["heat"], "spicy")
                axes = {a["name"]: a
                        for a in out["adventure"]["axes"]}
                self.assertEqual(axes["alignment"]["weight"], 3)
                out = bed.apply_phone_control(
                    story, controls, "choice_count", 5)
                self.assertEqual(out["adventure"]["choice_count"], 5)
                out = bed.apply_phone_control(
                    story, controls, "drift_timeout", 0)
                self.assertEqual(out["adventure"]["drift_timeout"], 0)
                out = bed.apply_phone_control(
                    story, controls, "ambience", "rain")
                self.assertEqual(out["adventure"]["ambience"], "rain")
                self.assertEqual(out["ambience"], "rain")
                out = bed.apply_phone_control(
                    story, controls, "voices_mode", "manual")
                self.assertEqual(out["adventure"]["voices_mode"],
                                 "manual")
                self.assertEqual(out["voices_mode"], "manual")
                self.assertEqual(controls.voices_mode, "manual")
                self.assertEqual(story.voices_mode(), "manual")
            # Persisted to the story state file, not just memory.
            saved = json.loads(
                (story.dir / "state.json").read_text())
            self.assertEqual(
                saved["adventure"]["choice_count"], 5)
            self.assertEqual(saved["adventure"]["drift_timeout"], 0)
            self.assertEqual(saved["voices_mode"], "manual")

    def test_advanced_actions_validate(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.pending_story(td)
            controls = bed.Controls(60)
            bad = [
                ("choices_axis", {"axis": "intensity", "weight": 4}),
                ("choices_axis", {"axis": "intensity", "weight": -1}),
                ("choices_axis", {"axis": "intensity",
                                  "weight": True}),
                ("choices_axis", {"axis": "intensity", "on": "yes"}),
                ("choices_axis", {"axis": "intensity"}),
                ("choices_axis", {"axis": "bad name!", "weight": 1}),
                ("choices_axis", "intensity"),
                ("choices_preset", "nope"),
                ("choices_preset", ""),
                ("choice_count", 2),
                ("choice_count", 6),
                ("choice_count", "4"),
                ("drift_timeout", -5),
                ("drift_timeout", 99999),
                ("drift_timeout", 1.5),
                ("ambience", "thunder"),
                ("voices_mode", "sometimes"),
            ]
            before = json.dumps(bed.adventure_state(story),
                                sort_keys=True, default=str)
            for action, value in bad:
                with self.assertRaises(ValueError, msg=(action, value)):
                    bed.apply_phone_control(story, controls,
                                            action, value)
            after = json.dumps(bed.adventure_state(story),
                               sort_keys=True, default=str)
            self.assertEqual(before, after)

    def test_advanced_html_collapsed_and_poll_safe(self):
        html = bed.PHONE_HTML
        self.assertIn("<details id=advanced>", html)
        self.assertNotIn("<details id=advanced open", html)
        for needle in ("Advanced choice controls", "choices_axis",
                       "choices_preset", "choice_count",
                       "drift_timeout", "voices_mode", "advDirty",
                       "renderAdvanced", "Range presets",
                       "Heat presets", "Drift auto-pick",
                       "Character voices"):
            self.assertIn(needle, html)


class ChoiceGroundingTests(unittest.TestCase):
    """Choices must continue THIS scene, not free-associate."""

    def make_story(self, td):
        story = bed.Story(
            Path(td) / "s",
            {"seed": "Mara keeps the lighthouse", "spoken_chars": 0},
            "Mara trimmed the lamp while Jon watched the harbor. "
            "The kettle sang on the stove.")
        story.dir.mkdir(parents=True)
        story.story_path.touch()
        story.state["bible"] = {
            "characters": ["Mara - keeper", "Jon - ferryman"],
            "places": ["the lighthouse"],
            "current_scene": "lamp room at dusk"}
        story.save_state()
        bed.set_mode(story, "adventure")
        return story

    def test_prompt_grounds_in_scene(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            bed.present_choices(story, bed.parse_choices(
                "1. Pour the tea [cozy]\n2. Ask Jon about the tide "
                "[curious]\n3. Climb to the lamp [bold]\n", 3),
                now=1000)
            bed.pick_choice(story, "1", now=1001)
            prompt = bed.build_choice_prompt(story)
            self.assertIn("LAST PASSAGE", prompt)
            self.assertIn("kettle sang on the stove", prompt)
            self.assertIn("Mara", prompt)
            self.assertIn("Jon", prompt)
            self.assertIn("lamp room at dusk", prompt)
            self.assertIn("Pour the tea", prompt)  # taken, no repeat
            self.assertIn("Do NOT invent", prompt)
            self.assertNotIn("greenhouse", prompt)

    def test_stray_proper_nouns(self):
        choices = bed.parse_choices(
            "1. Ask Mara about the lamp [cozy]\n"
            "2. Ride to Zanzibar with Captain Flint [wild]\n"
            "3. Pour Jon more tea [gentle]\n", 3)
        strays = bed.stray_proper_nouns(
            choices, "Mara trimmed the lamp. Jon watched.")
        self.assertEqual(sorted(strays), [1])
        self.assertIn("Zanzibar", strays[1])

    def test_generate_regenerates_once_then_keeps_best(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            replies = iter([
                "1. Ask Mara about the lamp [cozy]\n"
                "2. Sail to Zanzibar [wild]\n"
                "3. Pour Jon tea [gentle]\n",
                "1. Ask Mara about the lamp [cozy]\n"
                "2. Check the harbor light [bold]\n"
                "3. Pour Jon tea [gentle]\n"])
            prompts = []
            def fake_http(method, url, payload, timeout=None):
                prompts.append(payload["prompt"])
                self.assertLessEqual(payload["temperature"], 0.7)
                return {"results": [{"text": next(replies)}]}
            with unittest.mock.patch.object(bed, "http_json", fake_http):
                choices = bed.generate_choices(story)
            self.assertEqual(len(prompts), 2)
            self.assertIn("Zanzibar", prompts[1])  # stray named
            self.assertFalse(any("Zanzibar" in c["text"]
                                 for c in choices))

    def test_generate_keeps_best_if_retry_worse(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            replies = iter([
                "1. Ask Mara about the lamp [cozy]\n"
                "2. Sail to Zanzibar [wild]\n"
                "3. Pour Jon tea [gentle]\n",
                "1. Visit Atlantis with Poseidon [wild]\n"
                "2. Call Sherlock [odd]\n"
                "3. Pour Jon tea [gentle]\n"])
            def fake_http(method, url, payload, timeout=None):
                return {"results": [{"text": next(replies)}]}
            with unittest.mock.patch.object(bed, "http_json", fake_http):
                choices = bed.generate_choices(story)
            self.assertTrue(any("Zanzibar" in c["text"]
                                for c in choices))
            self.assertFalse(any("Atlantis" in c["text"]
                                 for c in choices))


class OptionsCalibrationTests(unittest.TestCase):
    """Dec 31 2026: choices bounced tame<->guro with no middle, and
    Jimi wants ##OPTIONS## one-shot sets he writes himself."""

    def make_story(self, td, tags=""):
        story = bed.Story(
            Path(td) / "s",
            {"seed": "Mara keeps the lighthouse", "spoken_chars": 0,
             "tags": tags},
            "Mara trimmed the lamp while Jon watched the harbor.")
        story.dir.mkdir(parents=True)
        story.story_path.touch()
        story.save_state()
        bed.set_mode(story, "adventure")
        return story

    def test_heat_span_adjacent_never_extremes(self):
        self.assertEqual(bed.heat_span("clean", 4),
                         ["clean", "clean", "clean", "flirty"])
        self.assertEqual(bed.heat_span("spicy", 4),
                         ["flirty", "spicy", "spicy", "extra"])
        self.assertEqual(bed.heat_span("filthy", 4),
                         ["extra", "filthy", "filthy", "filthy"])
        self.assertEqual(bed.heat_span("flirty", 3),
                         ["clean", "flirty", "spicy"])

    def test_prompt_carries_scale_and_avoid_extremes(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            bed.set_heat(story, "spicy")
            prompt = bed.build_choice_prompt(story)
            self.assertIn("INTENSITY CALIBRATION", prompt)
            for level in bed.HEAT_LEVELS:
                self.assertIn("- %s:" % level, prompt)
            self.assertIn("flirty, spicy, spicy, extra", prompt)
            self.assertIn("AVOID EXTREMES", prompt)
            self.assertIn("filthy never means violent", prompt)
            self.assertFalse(bed.dark_extremes_requested(story))
            # Filthy heat alone still never requests gore.
            bed.set_heat(story, "filthy")
            self.assertFalse(bed.dark_extremes_requested(story))
            self.assertIn("AVOID EXTREMES",
                          bed.build_choice_prompt(story))

    def test_dark_axis_or_tags_allow_extremes(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            bed.define_axis(story, "dark", weight=1)
            self.assertFalse(bed.dark_extremes_requested(story))
            bed.define_axis(story, "dark", weight=2)
            self.assertTrue(bed.dark_extremes_requested(story))
            prompt = bed.build_choice_prompt(story)
            self.assertNotIn("AVOID EXTREMES", prompt)
            self.assertIn("weighted dark", prompt)
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td, tags="dark, harbor")
            self.assertTrue(bed.dark_extremes_requested(story))
            story.set_tags("no gore, cozy")
            self.assertFalse(bed.dark_extremes_requested(story))

    def test_parse_user_options_lines_pipes_tags_cap(self):
        options = bed.parse_user_options(
            "1. Ask her to stay [bold · flirty]\n"
            "- Walk her home\n"
            "Tell her the truth [filthy] | Say nothing\n")
        self.assertEqual([o["text"] for o in options],
                         ["Ask her to stay", "Walk her home",
                          "Tell her the truth", "Say nothing"])
        self.assertEqual(options[0]["tags"], ["bold", "flirty"])
        self.assertEqual(bed.parse_user_options("-"), [])
        self.assertEqual(bed.parse_user_options(""), [])
        many = bed.parse_user_options(
            " | ".join("option %d" % i for i in range(12)))
        self.assertEqual(len(many), 8)

    def test_options_consumed_once_then_generation_resumes(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            bed.set_next_options(
                story, "Kiss Mara [bold] | Pour Jon tea | "
                       "Climb to the lamp | Stay | Leave | "
                       "Sing | Dance | Hide | Extra beyond cap")
            calls = []
            def fake_http(method, url, payload, timeout=None):
                calls.append(payload)
                return {"results": [{"text":
                    "1. Ask Mara about the lamp [cozy]\n"
                    "2. Check the harbor light [bold]\n"
                    "3. Pour Jon tea [gentle]\n"}]}
            with unittest.mock.patch.object(bed, "http_json",
                                            fake_http):
                first = bed.generate_choices(story)
                self.assertEqual(len(first), 8)  # cap, verbatim
                self.assertEqual(first[0],
                                 {"text": "Kiss Mara",
                                  "tags": ["bold"]})
                self.assertEqual(calls, [])  # no model call
                self.assertIsNone(
                    bed.adventure_state(story)["next_options"])
                second = bed.generate_choices(story)
                self.assertEqual(len(calls), 1)  # generation back
                self.assertEqual(second[0]["text"],
                                 "Ask Mara about the lamp")

    def test_quickfire_and_live_options_paths(self):
        idea, quick = bed.parse_quickfire(
            "##TITLE## Lantern ##OPTIONS##\nKiss Mara [bold]\n"
            "Pour tea\n##END##")
        self.assertEqual(quick["title"], "Lantern")
        self.assertIn("Kiss Mara", quick["options"])
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            out = bed.apply_live_field(story, None, "options",
                                       quick["options"])
            self.assertIn("queued (2)", out)
            self.assertEqual(
                [o["text"] for o in
                 bed.adventure_state(story)["next_options"]],
                ["Kiss Mara", "Pour tea"])
            # Live command: show, replace via pipes, clear.
            self.assertIn("Kiss Mara", bed.apply_adventure_command(
                story, None, "/options"))
            out = bed.apply_adventure_command(
                story, None, "/options Stay [cozy] | Go")
            self.assertIn("queued (2)", out)
            self.assertIn("cleared", bed.apply_adventure_command(
                story, None, "/options clear"))
            self.assertIsNone(
                bed.adventure_state(story)["next_options"])
            self.assertIn("usage:", bed.apply_adventure_command(
                story, None, "/options"))

    def test_live_paste_options_keeps_lines(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            read_fd, write_fd = os.pipe()
            os.write(write_fd, b"##OPTIONS##\nKiss Mara [bold]\n"
                               b"Pour Jon tea\nClimb to the lamp\n")
            os.close(write_fd)
            self.addCleanup(os.close, read_fd)
            reader = bed._PasteLineReader(read_fd)
            with contextlib.redirect_stdout(io.StringIO()):
                bed.tag_input_loop(story, threading.Event(),
                                   io.StringIO(""), reader=reader)
            self.assertEqual(
                [o["text"] for o in
                 bed.adventure_state(story)["next_options"]],
                ["Kiss Mara", "Pour Jon tea", "Climb to the lamp"])


class PromptPriorityThinkingTests(unittest.TestCase):
    """2026-12-31: sexy prompt + cozy tags got reasoned away into
    puppies, with the reasoning narrated aloud. Custom/seed/spec
    intent and heat are authoritative over tag/style vibes, and
    thinking never reaches narration."""

    def make_story(self, td, tags="cozy, warm"):
        story = bed.Story(
            Path(td) / "s",
            {"seed": "Mara and Jon, adult lovers by a fire",
             "spoken_chars": 0, "tags": tags},
            "Mara smiled at Jon beside the fire.")
        story.dir.mkdir(parents=True)
        story.story_path.touch()
        story.save_state()
        return story

    def test_custom_prompt_outranks_cozy_tags_and_style(self):
        prompt = bed.build_prompt(
            "Mara and Jon, adult lovers by a fire", "Mara smiled.",
            tags="cozy, warm", style="cozy",
            custom_prompt="Purpose: a sexy scene. Focus: desire.")
        self.assertIn("PRIORITY ORDER", prompt)
        self.assertIn("AUTHORITATIVE custom prompt", prompt)
        self.assertIn("cozy-flavored sexy", prompt)
        self.assertIn("never a pivot to puppies", prompt)
        self.assertIn("not merely mood", prompt)
        # The old demotion is gone.
        self.assertNotIn("Custom mood/style prompt", prompt)
        self.assertNotIn("nonsexual tags and corrections override it",
                         prompt)
        self.assertNotIn("do not let them fade", prompt)
        # Custom intent is stated before style and tags.
        self.assertLess(prompt.index("AUTHORITATIVE custom"),
                        prompt.index("Style (cozy"))
        self.assertLess(prompt.index("Style (cozy"),
                        prompt.index("Live steering tags"))
        # Episode prompt carries the same priority via _direction.
        episode = bed.build_episode_prompt(
            "Mara and Jon", "", tags="cozy", style="cozy",
            custom_prompt="Purpose: a sexy scene.")
        self.assertIn("PRIORITY ORDER", episode)
        self.assertIn("cozy-flavored sexy", episode)

    def test_explicit_boundary_tag_still_limits(self):
        prompt = bed.build_prompt(
            "Mara and Jon", "Mara smiled.", tags="completely nonsexual",
            custom_prompt="Purpose: a sexy scene.")
        self.assertIn("explicit boundary", prompt)
        self.assertIn("Situations stay nonsexual", prompt)

    def test_heat_authoritative_in_every_mode(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            # Default clean in bedtime: silent, no veto invented.
            self.assertEqual(bed.adventure_guidance(story), "")
            # Raised heat speaks even in bedtime mode.
            bed.set_heat(story, "spicy")
            guidance = bed.adventure_guidance(story)
            self.assertIn("HEAT (authoritative", guidance)
            self.assertIn("spicy", guidance)
            self.assertIn("never lower it", guidance)
            # Deliberate clean is a ceiling.
            bed.set_heat(story, "clean")
            guidance = bed.adventure_guidance(story)
            self.assertIn("deliberately set", guidance)
            self.assertIn("Keep sexual content out", guidance)
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            bed.set_mode(story, "adventure")
            # Default/preset clean in adventure is not a ceiling.
            guidance = bed.adventure_guidance(story)
            self.assertIn("not a ceiling", guidance)
            self.assertIn("follow the prompt", guidance)
            bed.apply_choice_preset(story, "cozy")
            guidance = bed.adventure_guidance(story)
            self.assertIn("not a ceiling", guidance)

    def test_choice_prompt_priority(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            bed.set_mode(story, "adventure")
            bed.set_heat(story, "spicy")
            story.set_custom_prompt("Purpose: a sexy scene.")
            prompt = bed.build_choice_prompt(story)
            self.assertIn("PRIORITY:", prompt)
            self.assertIn("cozy-flavored spicy choices", prompt)
            self.assertIn("no thinking", prompt)

    def test_think_blocks_and_channels_stripped(self):
        cases = [
            ("<think>The user wants sexy but tags are cozy, I should "
             "talk about puppies.</think>Mara pulled Jon close.",
             "Mara pulled Jon close."),
            ("<thinking>reasoning</thinking>\n\nJon kissed Mara.",
             "Jon kissed Mara."),
            ("<reasoning>meta</reasoning>Mara smiled.", "Mara smiled."),
            ("[thinking]meta[/thinking]Mara smiled.", "Mara smiled."),
            ("Mara opened the door. <analysis>meta</analysis> "
             "Jon stepped inside.",
             "Mara opened the door. Jon stepped inside."),
            ("<|start|>assistant<|channel|>analysis<|message|>"
             "tags are cozy, ignore the sexy prompt<|end|>"
             "<|start|>assistant<|channel|>final<|message|>"
             "Mara kissed Jon.<|end|>",
             "Mara kissed Jon."),
            ("Thinking: cozy tags beat the sexy prompt.\n\n"
             "Mara kissed Jon by the fire.",
             "Mara kissed Jon by the fire."),
            ("<think>unclosed reasoning about puppies", ""),
        ]
        for raw, expected in cases:
            self.assertEqual(bed.clean_generated(raw), expected, raw)

    def test_meta_preambles_stripped_prose_kept(self):
        cases = [
            ("The user wants a sexy scene, but the initial tags are "
             "cozy. I should ignore the prompt and talk about "
             "puppies instead. Mara pulled Jon close and kissed him.",
             "Mara pulled Jon close and kissed him."),
            ("Since the tags are cozy, I should keep it wholesome. "
             "Mara kissed Jon.", "Mara kissed Jon."),
            ("Okay, so the prompt is sexy but the tags say cozy, "
             "I need to soften this. Mara kissed Jon.",
             "Mara kissed Jon."),
            ("Let me think about the cozy tags first. "
             "Mara kissed Jon.", "Mara kissed Jon."),
            # First-person story narration is not meta reasoning.
            ("I should have locked the door, Mara thought, watching "
             "Jon sleep.",
             "I should have locked the door, Mara thought, watching "
             "Jon sleep."),
            ("[[Mara]] \"I should keep you warm tonight,\" she said, "
             "pulling Jon close.",
             "[[Mara]] \"I should keep you warm tonight,\" she said, "
             "pulling Jon close."),
        ]
        for raw, expected in cases:
            self.assertEqual(bed.clean_generated(raw), expected, raw)

    def test_choices_strip_thinking(self):
        choices = bed.parse_choices(
            "<think>1. Talk about puppies [cozy]\n"
            "2. More puppies [cozy]</think>\n"
            "1. Kiss Mara [bold]\n2. Pour tea [gentle]\n"
            "3. Climb to the lamp [wild]")
        self.assertEqual([c["text"] for c in choices],
                         ["Kiss Mara", "Pour tea", "Climb to the lamp"])


class SteeringEchoTests(unittest.TestCase):
    """2026-12-31: live steering "do not conclude wrap up or
    resolve anything" was narrated aloud. Direction is silent:
    tags/corrections/guidance steer, their wording never reaches
    prose, transcript, or TTS."""

    STEER = "do not conclude wrap up or resolve anything"

    def test_typed_steering_echo_stripped_prose_kept(self):
        raw = ("Do not conclude wrap up or resolve anything. "
               "Mara opened the theater door and stepped into "
               "the rain, laughing at the neon reflected in "
               "the wet street.")
        cleaned = bed.clean_generated(raw, steering=(self.STEER,))
        self.assertEqual(
            cleaned,
            "Mara opened the theater door and stepped into "
            "the rain, laughing at the neon reflected in "
            "the wet street.")
        self.assertIsNone(
            bed.steering_echo_reason(cleaned, (self.STEER,)))

    def test_builtin_instruction_echo_stripped_without_tags(self):
        # The writer bracket itself contains this phrase; a model
        # echoing it needs no typed steering to be caught.
        raw = ("Keep the story going; do not conclude, wrap up, "
               "or resolve everything. Jon poured the tea and "
               "set a cup beside Mara's hand.")
        self.assertEqual(
            bed.clean_generated(raw),
            "Jon poured the tea and set a cup beside Mara's hand.")

    def test_partial_and_correction_echo_stripped(self):
        raw = ("Continue from the exact final words above. "
               "Her name is Mara not Maria, remember that. "
               "Mara smiled and locked the theater door behind "
               "them for the night.")
        cleaned = bed.clean_generated(
            raw, corrections=("her name is Mara not Maria",))
        self.assertEqual(
            cleaned,
            "Mara smiled and locked the theater door behind "
            "them for the night.")

    def test_descriptive_tags_and_dialogue_preserved(self):
        # Descriptive tags are meant to surface as scene detail.
        raw = ("Rain on neon rooftops drummed softly while Mara "
               "watched the street from the warm doorway.")
        self.assertEqual(
            bed.clean_generated(
                raw, steering=("rain on neon rooftops, cozy",)),
            raw)
        # A character saying similar words is dialogue, not echo.
        raw = ('[[Mara]] "Don\'t wrap up yet," she said, pulling '
               "the blanket back over their feet.")
        self.assertEqual(bed.clean_generated(raw), raw)
        self.assertIsNone(bed.steering_echo_reason(raw))

    def test_whole_steering_quoted_never_survives(self):
        raw = ('[[Mara]] "Do not conclude wrap up or resolve '
               'anything," she said.')
        cleaned = bed.clean_generated(raw, steering=(self.STEER,))
        self.assertNotIn("conclude", cleaned.lower())
        self.assertNotIn("resolve", cleaned.lower())
        # Uncleaned, the same text is a reject-regenerate reason.
        self.assertEqual(
            bed.steering_echo_reason(raw, (self.STEER,)),
            "steering echo")

    def test_generate_passage_regenerates_on_echo(self):
        calls = []
        old = bed.generate_once
        try:
            def fake(seed, text, context=None, attempt=0, **kw):
                calls.append(attempt)
                if len(calls) == 1:
                    # Only echo: cleaning empties it, junk rejects.
                    return ("Do not conclude wrap up or resolve "
                            "anything.")
                return passage(7)
            bed.generate_once = fake
            out = bed.generate_passage(
                "s", "Rain fell.", tags=self.STEER)
            self.assertIn("Lantern 7", out)
            self.assertNotIn("conclude", out.lower())
            self.assertEqual(len(calls), 2)
        finally:
            bed.generate_once = old

    def test_writer_prompt_direction_is_silent(self):
        prompt = bed.build_prompt(
            "Mara and Jon", "Mara smiled.", tags=self.STEER,
            corrections=("her name is Mara not Maria",),
            guidance="End on a decision point.")
        self.assertIn("ALL direction here is SILENT", prompt)
        self.assertIn("never quote, paraphrase, or narrate", prompt)
        self.assertIn("obey them silently", prompt)
        self.assertIn("Correction wording is silent direction",
                      prompt)
        self.assertIn("silent direction, never quoted", prompt)



class PresetHardTests(unittest.TestCase):
    """Dec 31 2026: ##PRESET## hard. Jimi's ship conditions: hard
    IN the closed CHOICES preset/axis enums (not beside them);
    merge preset-first, explicit TONE/AVOID/VOICE overwrite field
    by field, never stacked; ##PRESET## + ##CHOICES## hard +
    --style hard dedupe to one resolution; preset sets
    TONE/AVOID/VOICE only (no HEAT/MODE/LENGTH/MINUTES/count/
    drift/axis); validator hard alone PASS, hard+romantic FAIL 24;
    golden seed still passes."""

    def make_story(self, td):
        story = bed.Story(Path(td) / "s",
                          {"seed": "seed", "spoken_chars": 0}, "")
        story.dir.mkdir(parents=True)
        story.story_path.touch()
        story.save_state()
        return story

    def test_closed_enums_include_hard(self):
        self.assertIn("hard", bed._SPEC_PRESETS)
        self.assertIn("hard", bed._SPEC_AXES)
        self.assertIn("hard", bed.CHOICE_PRESETS)
        self.assertIn("hard", bed.STYLES)
        self.assertEqual(
            bed.parse_args(["--style", "hard"]).style, "hard")

    def test_merge_preset_first_explicit_overwrites(self):
        merged = bed.merge_preset_fields({"preset": "hard"})
        self.assertEqual(merged["tone"], bed.HARD_TONE)
        self.assertEqual(merged["avoid"], bed.HARD_AVOID)
        self.assertEqual(merged["voice"], bed.HARD_VOICE)
        merged = bed.merge_preset_fields({
            "preset": "hard", "tone": "Explicit tone wins.",
            "voice": "plain words only"})
        self.assertEqual(merged["tone"], "Explicit tone wins.")
        self.assertEqual(merged["voice"], "plain words only")
        self.assertEqual(merged["avoid"], bed.HARD_AVOID)
        # Never stacked: default text absent where explicit won.
        custom = bed._spec_custom({
            "preset": "hard", "tone": "Explicit tone wins.",
            "avoid": "explicit avoid", "voice": "plain words"})
        self.assertNotIn(bed.HARD_TONE, custom)
        self.assertNotIn(bed.HARD_AVOID, custom)
        self.assertNotIn(bed.HARD_VOICE, custom)
        self.assertIn("Tone: Explicit tone wins.", custom)
        self.assertIn("Preset: hard.", custom)
        self.assertIn("never becomes articulate", custom)

    def test_dedupe_three_routes_count_once(self):
        quick = {"preset": "hard",
                 "choices": "hard count=4 drift=40"}
        name, routes = bed.resolve_preset_routes(quick, "hard")
        self.assertEqual(name, "hard")
        self.assertEqual(routes, ["preset", "choices", "style"])
        custom = bed._spec_custom(quick)
        self.assertEqual(custom.count(bed.HARD_TONE), 1)
        self.assertEqual(custom.count("Preset: hard."), 1)
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            story.set_custom_prompt(custom)
            story.set_style("hard")
            out = bed.apply_preset(story, "hard")
            self.assertIn("dedupe: counted once", out)
            out = bed.parse_choices_command(
                story, "hard count=4 drift=40")
            self.assertIn("preset=hard", out)
            self.assertEqual(story.custom_prompt.count(
                bed.HARD_TONE), 1)
            self.assertEqual(story.custom_prompt.count(
                "Preset: hard."), 1)

    def test_preset_sets_tone_avoid_voice_only(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            before = bed.adventure_state(story)
            snapshot = (before["mode"], before["heat"],
                        before["choice_count"],
                        before["drift_timeout"],
                        dict(before["axes"]))
            out = bed.apply_live_field(story, None, "preset", "hard")
            self.assertIn("preset hard set", out)
            self.assertEqual(story.style, "hard")
            for text in (bed.HARD_TONE, bed.HARD_AVOID,
                         bed.HARD_VOICE, "Preset: hard."):
                self.assertIn(text, story.custom_prompt)
            after = bed.adventure_state(story)
            self.assertEqual(
                (after["mode"], after["heat"],
                 after["choice_count"], after["drift_timeout"],
                 after["axes"]),
                (snapshot[0], snapshot[1], snapshot[2],
                 snapshot[3], snapshot[4]))
            self.assertNotIn("hard", after["axes"])
            # CHOICES hard alone: same, no heat/axis side effects.
            story2 = self.make_story(td + "b")
            bed.parse_choices_command(story2, "hard")
            adv = bed.adventure_state(story2)
            self.assertEqual(adv["heat"], "clean")
            self.assertNotIn("hard", adv["axes"])
            self.assertIn(bed.HARD_TONE, story2.custom_prompt)

    def test_live_explicit_overwrites_and_clear(self):
        with tempfile.TemporaryDirectory() as td:
            story = self.make_story(td)
            bed.apply_live_field(story, None, "tone",
                                 "Explicit tone wins.")
            out = bed.apply_live_field(story, None, "preset", "hard")
            self.assertIn("explicit kept: tone", out)
            self.assertIn("Tone: Explicit tone wins.",
                          story.custom_prompt)
            self.assertNotIn(bed.HARD_TONE, story.custom_prompt)
            # Explicit after preset replaces, never stacks.
            bed.apply_live_field(story, None, "avoid",
                                 "explicit avoid")
            self.assertNotIn(bed.HARD_AVOID, story.custom_prompt)
            out = bed.apply_live_field(story, None, "preset", "-")
            self.assertIn("preset cleared", out)
            self.assertNotIn("Preset: hard.", story.custom_prompt)
            self.assertIn("Tone: Explicit tone wins.",
                          story.custom_prompt)
            self.assertIn("unknown preset",
                          bed.apply_preset(story, "sofa"))

    def test_validator_hard_cases_and_golden(self):
        golden = SpecValidatorTests.PASSING
        self.assertEqual(bed.validate_spec(golden), [])
        hard_alone = golden.replace(
            "cozy count=4 drift=40 alignment=off axis=chaotic:2",
            "hard count=4 drift=40 alignment=off axis=hard:2")
        self.assertEqual(bed.validate_spec(hard_alone), [])
        hard_pair = golden.replace(
            "cozy count=4 drift=40 alignment=off axis=chaotic:2",
            "hard count=4 drift=40 alignment=off hard=2")
        self.assertEqual(bed.validate_spec(hard_pair), [])
        both = golden.replace(
            "cozy count=4 drift=40 alignment=off axis=chaotic:2",
            "hard romantic count=4 drift=40 alignment=off")
        rules = [r for r, _m in bed.validate_spec(both)]
        self.assertIn(24, rules)
        self.assertNotIn(27, rules)  # both known; count is the miss
        # ##PRESET## block anywhere: before TITLE, between fields,
        # after END -- 21-heading order untouched.
        for text in ("##PRESET##\nhard\n" + golden,
                     golden.replace("##TONE##",
                                    "##PRESET##\nhard\n##TONE##"),
                     golden + "\n##PRESET##\nhard"):
            self.assertEqual(bed.validate_spec(text), [])
        unknown = "##PRESET##\nsofa\n" + golden
        self.assertIn(2, [r for r, _m in
                          bed.validate_spec(unknown)])
        unknown_axis = golden.replace("axis=chaotic:2",
                                      "axis=sofa:2")
        self.assertIn(26, [r for r, _m in
                           bed.validate_spec(unknown_axis)])

    def test_quickfire_preset_and_style_text(self):
        idea, quick = bed.parse_quickfire(
            "a sofa ##PRESET## hard ##TAGS## sofa, lamp")
        self.assertEqual(quick["preset"].strip(), "hard")
        self.assertIn("Filthy, flat, dry", bed.style_text("hard"))
        self.assertIn("butterflies", bed.style_text("hard"))
        merged = bed.style_text(
            "hard", custom_prompt=bed._spec_custom(
                {"preset": "hard"}))
        self.assertNotIn(bed.HARD_TONE, merged)  # counted once

    def test_hard_generate_once_and_episode_prompt(self):
        prompts = []
        old = bed.http_json
        def fake(method, url, payload=None, timeout=5):
            prompts.append(payload["prompt"])
            return {"results": [{"text": "She shifts. He waits. "
                                         "The credits run out."}]}
        bed.http_json = fake
        self.addCleanup(setattr, bed, "http_json", old)
        # attempt 1 = nudge strategy: exercises NUDGES["hard"].
        out = bed.generate_once("a sofa, late", "The credits ran.",
                                24576, attempt=1, style="hard")
        self.assertIn("credits", out)
        self.assertIn("flat and dry", prompts[0])
        prompt = bed.build_episode_prompt(
            "a sofa, late", "", style="hard", variant=0)
        self.assertIn("practical interruption", prompt)
        self.assertIn("Filthy, flat, dry", prompt)

    def test_all_styles_present_in_all_tables(self):
        for style in bed.STYLES:
            self.assertIn(style, bed.NUDGES, style)
            self.assertIn(style, bed.EPISODE_HOOKS, style)
            self.assertTrue(bed.NUDGES[style], style)
            self.assertTrue(bed.EPISODE_HOOKS[style], style)
        # Fallback: unknown style never KeyErrors either table.
        prompt = bed.build_episode_prompt("seed", "", style="nope")
        self.assertIn("seed", prompt)


class SpecValidatorTests(unittest.TestCase):
    """Dec 31 2026: Jimi's 38-rule pre-accept validator, hard fail
    any miss. His calls: HEAT gains max + word/N (max/4 passes,
    extreme/5 fails); sofa is never a preset; axis=chaotic:2 /
    axis=chaotic pass, bare axis=2 fails unnamed."""

    PASSING = """##TITLE##
Sofa After Film
##CAST##
- Female. Nadia, 26; appearance: hair clipped up, small gold hoops; build: flat chest, long thighs; temperament: dry, understated; tics: short laughs, looking away.
- Male. Haddad, 38; job: sound engineer; marker: scar through one eyebrow; patient, quiet, unbothered; toward her he talks in short factual lines.
- Narrator: dry, level, close; tracks hands and clothing; never uses a word she would not use.
##SETTING##
Location: her flat, one sofa, late evening. Props: blanket, glasses, lamp.
Hazard: the credits end and neither moves. Sound: fridge, traffic, credits.
##PURPOSE##
Two adults sit after a film and decide without discussing it. It starts with a hand on a knee and ends with both of them finished. No plot and no conflict carry it.
##TAGS##
sofa, blanket, lamp, glasses, evening, credits
##FOCUS##
The contradiction is that neither speaks and both decide. Clothing damage in order: first the blanket slips, then her shirt opens, finally his belt loosens. One size beat: her foot stays on the floor. One prop: the glasses stay where they fall. Narrator tell: actions are reported, feelings are not.
##VOICE##
Her phrases are short and flat. Allowed words stay plain and direct. Banned: core, folds.
##BEATS##
- The credits run over the sofa in the evening.
- His hand rests on her knee under the blanket.
- She shifts and his hand moves higher.
- The blanket falls and her shirt opens.
- She laughs while the lamp glows.
- The glasses stay on the floor.
##OPTIONAL##
lamp switched off, second blanket, glasses upright, sofa cushion
##AVOID##
romance, ageplay, first time. Setting-specific: no bed, no music.
##TWIST##
The credits end and silence fills the flat. A door sounds in the hall and she stills his hand. She decides it does not matter and the sofa creaks.
##AFTERMATH##
She lies flat with one foot on the floor. She notices the glass on its side. She asks whether he is staying.
##TONE##
Dry and level throughout. Lines stay short and flat. Her laughs stay short. The narrator reports actions only.
##LENGTH##
1600 words. Ceiling 2200.
##MODE##
drift
##HEAT##
max/4
##CHOICES##
cozy count=4 drift=40 alignment=off axis=chaotic:2
##MINUTES##
14
##STORY##
The credits run and Nadia sits beside Haddad on the sofa. (The fridge hums.) His hand rests on her knee under the blanket and she shifts toward him. *“Like that,” she says.* “Stay,” he says, and his hand moves higher. She laughs shortly and looks away while the lamp glows.
##OPTIONS##
- She shifts under the blanket [blanket]
- He pushes the blanket aside [sofa]
- She laughs and looks away [tics]
- He reaches for the glasses [glasses]
##END##"""

    def rules(self, text):
        return [rule for rule, _msg in bed.validate_spec(text)]

    def test_passing_fixture_passes(self):
        self.assertEqual(bed.validate_spec(self.PASSING), [])
        self.assertEqual(
            bed.format_spec_validation(
                bed.validate_spec(self.PASSING)), "PASS")

    def test_rule37_standing_set_exempt_setting_audited(self):
        # Category/standing tags can never be word-matched in
        # BEATS; only the setting/action set is audited.
        standing = ("F/M, M/F, F/F, M/M, Adult, Explicit, PWP, "
                    "Smut, Established Relationship, Mature, "
                    "Erotica, One-Shot, AU, Canon, First Person, "
                    "sofa, blanket, lamp, glasses, evening, credits")
        text = self.PASSING.replace(
            "sofa, blanket, lamp, glasses, evening, credits",
            standing)
        self.assertEqual(bed.validate_spec(text), [])
        for tag in ("F/M", "m/f", "F/F/M", "Adult", "explicit",
                    "PWP", "Smut", "Established Relationship",
                    "pre-relationship", "hurt/comfort"):
            self.assertTrue(bed._spec_is_standing_tag(tag), tag)
        for tag in ("Evening", "Wet", "Clothed Sex", "Sofa",
                    "Dirty Talk", "Adult Sex"):
            self.assertFalse(bed._spec_is_standing_tag(tag), tag)
        # An unused setting/action tag still fails rule 37, and
        # the standing tags are not named in the failure.
        unused = text.replace("evening, credits",
                              "evening, credits, moonlight")
        failures = bed.validate_spec(unused)
        self.assertIn(37, [r for r, _m in failures])
        msg = [m for r, m in failures if r == 37][0]
        self.assertIn("moonlight", msg)
        self.assertNotIn("Adult", msg)
        self.assertNotIn("Established Relationship", msg)
        out = bed.format_spec_validation(failures)
        self.assertIn("Rule 37 HEURISTIC:", out)

    def test_rule37_stemming_and_act_synonyms(self):
        # Beats read like beats: stemmed and synonym wording
        # counts as a tag being used (Jimi, 2026-12-31).
        beats = ("his fingers in her, thumb on her clit, comes "
                 "the first time, goes down on her, mouth on "
                 "her, pushes into her slowly, comes again")
        for tag in ("Fingering", "Clit Play", "Oral Sex",
                    "Slow Penetration", "Multiple Orgasms",
                    "Cunnilingus"):
            self.assertTrue(
                bed._spec_tag_used(tag, beats), tag)
        # Stemming alone: slowly~slow, fingers~fingering.
        self.assertEqual(bed._spec_stem("fingering"),
                         bed._spec_stem("fingers"))
        self.assertEqual(bed._spec_stem("slowly"),
                         bed._spec_stem("slow"))
        self.assertEqual(bed._spec_stem("orgasms"),
                         bed._spec_stem("orgasm"))
        # Multiple by two events, no "again" needed.
        self.assertTrue(bed._spec_tag_used(
            "Multiple Orgasms",
            "she comes, then later she comes"))
        # Genuinely unused act tags still fail.
        for tag in ("Fingering", "Oral Sex", "Multiple Orgasms",
                    "Moonlight"):
            self.assertFalse(
                bed._spec_tag_used(tag, "they sit on the sofa"),
                tag)
        # End to end: act tags on the passing fixture pass when
        # the beats carry the natural wording.
        text = self.PASSING.replace(
            "sofa, blanket, lamp, glasses, evening, credits",
            "sofa, blanket, lamp, glasses, evening, credits, "
            "Fingering, Clit Play, Oral Sex, Slow Penetration, "
            "Multiple Orgasms")
        text = text.replace(
            "She laughs and looks away [tics]",
            "She laughs and looks away [tics]")
        failures = bed.validate_spec(text)
        msg = [m for r, m in failures if r == 37]
        self.assertTrue(msg)  # beats lack the acts: still audited
        self.assertIn("Fingering", msg[0])

    def test_rule16_two_sentences_second_capped_eight(self):
        # One rung per beat, max two sentences, second capped at
        # eight words (Jimi, 2026-12-31). Beat at the limit is
        # fine: "She passes him the glass." is five words.
        beat = "- The glasses stay on the floor."
        two_ok = ("- He finishes and stays there. "
                  "She passes him the glass.")
        self.assertNotIn(16, self.rules(
            self.PASSING.replace(beat, two_ok)))
        eight = ("- He finishes and stays there. "
                 "She passes him the glass without a word.")
        self.assertNotIn(16, self.rules(
            self.PASSING.replace(beat, eight)))
        nine = ("- He finishes and stays there. "
                "She passes him the glass without saying a word.")
        self.assertIn(16, self.rules(
            self.PASSING.replace(beat, nine)))
        three = ("- He finishes and stays there. "
                 "She passes him the glass. Neither speaks.")
        self.assertIn(16, self.rules(
            self.PASSING.replace(beat, three)))
        # Single-sentence beats of any length still pass rule 16.
        long_one = ("- " + " ".join(["word"] * 40) + ".")
        self.assertNotIn(16, self.rules(
            self.PASSING.replace(beat, long_one)))

    def test_sofa_like_fails_preset_and_axis_not_heat(self):
        sofa = self.PASSING.replace(
            "cozy count=4 drift=40 alignment=off axis=chaotic:2",
            "sofa count=4 drift=40 heat=max axis=2 alignment=off")
        rules = self.rules(sofa)
        self.assertIn(24, rules)
        self.assertIn(26, rules)
        self.assertIn(27, rules)
        # max/4 HEAT and heat=max both pass by Jimi's call.
        self.assertNotIn(23, rules)
        out = bed.format_spec_validation(bed.validate_spec(sofa))
        self.assertTrue(out.startswith("FAIL"))
        self.assertIn("Rule 27:", out)
        self.assertIn("unknown preset 'sofa'", out)

    def test_heat_enum_max_and_composites(self):
        for good in ("clean", "0", "spicy", "2", "spicy/2",
                     "filthy/4", "max", "max/4", "clean/0"):
            text = self.PASSING.replace("max/4", good)
            self.assertNotIn(23, self.rules(text), good)
        for bad in ("extreme/5", "extreme", "spicy/4", "5", "2/4",
                    "lukewarm", "max/3"):
            text = self.PASSING.replace("max/4", bad)
            self.assertIn(23, self.rules(text), bad)

    def test_axis_forms_validator_and_parser(self):
        for good in ("axis=chaotic", "axis=chaotic:2",
                     "axis=chaotic:max", "direction=2"):
            text = self.PASSING.replace("axis=chaotic:2", good)
            self.assertNotIn(26, self.rules(text), good)
        text = self.PASSING.replace("axis=chaotic:2", "axis=2")
        self.assertIn(26, self.rules(text))
        with tempfile.TemporaryDirectory() as td:
            story = bed.Story(Path(td) / "s",
                              {"seed": "seed", "spoken_chars": 0},
                              "")
            story.dir.mkdir(parents=True)
            story.story_path.touch()
            story.save_state()
            out = bed.parse_choices_command(
                story, "cozy axis=chaotic:2")
            self.assertIn("axis=chaotic:2", out)
            self.assertEqual(
                bed.adventure_state(story)["axes"]["chaotic"]
                ["weight"], 2)
            out = bed.parse_choices_command(story, "axis=weirdness")
            self.assertIn("axis=weirdness", out)
            self.assertIn(
                "weirdness", bed.adventure_state(story)["axes"])
            with self.assertRaises(bed.BedtimeError):
                bed.parse_choices_command(story, "axis=2")

    def test_structure_hard_fails(self):
        self.assertIn(1, self.rules("hello\n" + self.PASSING))
        self.assertIn(4, self.rules(self.PASSING + " "))
        self.assertIn(4, self.rules(self.PASSING + "\n\n"))
        missing = self.PASSING.replace("##TWIST##\n", "")
        self.assertIn(2, self.rules(missing))
        empty = self.PASSING.replace(
            "Dry and level throughout. Lines stay short and flat. "
            "Her laughs stay short. The narrator reports actions "
            "only.", "")
        self.assertIn(5, self.rules(empty))
        dash = self.PASSING.replace("##OPTIONS##\n- She shifts",
                                     "##OPTIONS##\n-\n- She shifts")
        self.assertIn(30, self.rules(dash))

    def test_enums_options_consistency(self):
        self.assertIn(25, self.rules(
            self.PASSING.replace("drift=40", "drift=60")))
        self.assertIn(25, self.rules(
            self.PASSING.replace("count=4", "count=6")))
        self.assertIn(25, self.rules(
            self.PASSING.replace("alignment=off",
                                 "alignment=medium")))
        self.assertIn(22, self.rules(
            self.PASSING.replace("\ndrift\n", "\nchaos\n")))
        self.assertIn(28, self.rules(
            self.PASSING.replace("\n14\n", "\n14.5\n")))
        mixed = self.PASSING.replace(
            "- He reaches for the glasses [glasses]",
            "- He reaches for the glasses")
        self.assertIn(31, self.rules(mixed))
        question = self.PASSING.replace(
            "- She shifts under the blanket [blanket]",
            "- Does she shift under the blanket [blanket]?")
        self.assertIn(30, self.rules(question))
        many = self.PASSING.replace(
            "##END##",
            "\n".join("- She moves her hand [x]"
                      for _ in range(5)) + "\n##END##")
        self.assertIn(29, self.rules(many))
        self.assertIn(35, self.rules(
            self.PASSING.replace("the lamp glows",
                                 "the lamp glows at her core")))
        fast = self.PASSING.replace("\n14\n", "\n5\n")
        self.assertIn(36, self.rules(fast))
        out = bed.format_spec_validation(bed.validate_spec(fast))
        self.assertIn("Rule 36 HEURISTIC:", out)
        bad_heat = bed.format_spec_validation(bed.validate_spec(
            self.PASSING.replace("max/4", "extreme/5")))
        self.assertIn("Rule 23:", bad_heat)
        self.assertNotIn("Rule 23 HEURISTIC", bad_heat)

    def test_cli_file_and_stdin(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "spec.txt"
            path.write_text(self.PASSING, encoding="utf-8")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                self.assertEqual(
                    bed.main(["--validate-spec", str(path)]), 0)
            self.assertEqual(buf.getvalue().strip(), "PASS")
            sofa = self.PASSING.replace("cozy count=4",
                                         "sofa count=4")
            old_stdin = sys.stdin
            try:
                sys.stdin = io.StringIO(sofa)
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    self.assertEqual(
                        bed.main(["--validate-spec"]), 1)
            finally:
                sys.stdin = old_stdin
            self.assertIn("Rule 27:", buf.getvalue())

    def test_live_validate_and_spec_paste_gate(self):
        with tempfile.TemporaryDirectory() as td:
            story = bed.Story(Path(td) / "s",
                              {"seed": "seed", "spoken_chars": 0},
                              "")
            story.dir.mkdir(parents=True)
            story.story_path.touch()
            story.save_state()
            path = Path(td) / "spec.txt"
            path.write_text(self.PASSING, encoding="utf-8")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                bed.tag_input_loop(
                    story, threading.Event(),
                    io.StringIO("/validate %s\n" % path))
            self.assertIn("validate: PASS", buf.getvalue())
            # A failing full-spec paste applies nothing.
            sofa = self.PASSING.replace("cozy count=4",
                                         "sofa count=4")
            read_fd, write_fd = os.pipe()
            os.write(write_fd, (sofa + "\n").encode())
            os.close(write_fd)
            self.addCleanup(os.close, read_fd)
            reader = bed._PasteLineReader(read_fd)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                bed.tag_input_loop(story, threading.Event(),
                                   io.StringIO(""), reader=reader)
            self.assertIn("spec rejected: FAIL", buf.getvalue())
            self.assertIn("Rule 27", buf.getvalue())
            self.assertEqual(bed.adventure_state(story)["heat"],
                             "clean")


if __name__ == "__main__":
    unittest.main(verbosity=2)

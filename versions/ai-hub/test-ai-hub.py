#!/usr/bin/env python3
"""ai-hub tests: mocked probes/tools, temp event root, real HTTP on an
ephemeral localhost port. Invented fixtures only, no personal content."""
import importlib.util
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
from importlib.machinery import SourceFileLoader
spec = importlib.util.spec_from_loader(
    "ai_hub", SourceFileLoader("ai_hub", os.path.join(HERE, "ai-hub")))
hub_mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hub_mod)


def fake_status():
    return {"services": {"kobold": {"up": True, "model": "fake-model"},
                         "tavern": {"up": False},
                         "kokoro": {"up": False},
                         "innkeeper": {"up": False},
                         "ollama": {"up": False}},
            "vram": None, "build": hub_mod.BUILD, "time": "t"}


def make_roots(tmp):
    """Invented fixture roots: lantern/mist only, no personal content."""
    import pathlib
    base = pathlib.Path(tmp)
    for d in ("prompts", "bedtime", "characters", "tags", "presets"):
        (base / d).mkdir(parents=True, exist_ok=True)
    (base / "prompts" / "p1.json").write_text(json.dumps(
        {"result": {"title": "Lantern Prompt"}, "body": "secret prose"}))
    story = base / "bedtime" / "20261230-lantern"
    story.mkdir()
    (story / "state.json").write_text(json.dumps({
        "title": "Lantern Story", "shelf": "draft",
        "adventure": {"mode": "adventure", "heat": "spicy",
                      "pending": {"choices": ["open the gate"],
                                  "decision_id": "1-x"},
                      "choice_log": [{"pick": "knock"}],
                      "isolated": "Mara"},
        "characters": {"Mara": {}}}))
    (base / "characters" / "mara.json").write_text(
        json.dumps({"name": "Mara"}))
    (base / "tags" / "lantern.json").write_text(json.dumps(
        {"name": "lantern", "meaning": "a brass lantern",
         "category": "setting", "aliases": ["lamp"], "weight": 2}))
    (base / "tags" / "broken.json").write_text("not json")
    (base / "presets" / "cozy.json").write_text(
        json.dumps({"name": "cozy"}))
    (base / "bedtime" / "preferences.json").write_text(json.dumps(
        {"voice_blends": {"warm": "af_heart"}}))
    return hub_mod.Roots(
        prompts=str(base / "prompts"), bedtime=str(base / "bedtime"),
        characters=str(base / "characters"), tags=str(base / "tags"),
        presets=str(base / "presets"),
        prefs_file=str(base / "bedtime" / "preferences.json"))


class FakeProc:
    pid = 4242


class HubServer:
    def __enter__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.spawn_calls = []

        def fake_popen(argv, **kwargs):
            self.spawn_calls.append((argv, kwargs))
            return FakeProc()

        roots = make_roots(self.tmp.name)
        hub = hub_mod.Hub(
            root=self.tmp.name, token="test-token",
            probe_fn=fake_status,
            tools_fn=lambda: {"tools": {}, "ok": True},
            roots=roots,
            lights_fn=lambda payload: hub_mod.lights_command(
                payload, which=lambda n: "/bin/ai-lights",
                run=lambda argv: (0, "ok " + " ".join(argv[1:]))),
            start_fn=lambda payload: hub_mod.start_command(
                payload, roots=roots, hub_root=self.tmp.name,
                which=lambda n: "/bin/ai-bedtime", popen=fake_popen))
        self.server = ThreadingHTTPServer(
            ("127.0.0.1", 0), hub_mod.make_handler(hub))
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.tmp.cleanup()

    def request(self, path, method="GET", body=None, token="test-token"):
        req = urllib.request.Request(
            "http://127.0.0.1:%d%s" % (self.port, path), method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Content-Type": "application/json",
                     **({"X-Hub-Token": token} if token else {})})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, r.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()


class HttpTests(unittest.TestCase):
    def test_shell_and_pwa_routes(self):
        with HubServer() as s:
            code, body = s.request("/", token=None)
            self.assertEqual(code, 200)
            self.assertIn("MiTSUMi Hub", body)
            self.assertIn("/manifest.webmanifest", body)
            # No external assets: no http(s) src/href anywhere.
            self.assertNotIn('src="http', body)
            self.assertNotIn('href="http', body)
            code, body = s.request("/manifest.webmanifest", token=None)
            self.assertEqual(json.loads(body)["short_name"], "MiTSUMi")
            code, body = s.request("/sw.js", token=None)
            self.assertIn("never cache API", body)

    def test_webui_sections_and_token_handling(self):
        with HubServer() as s:
            code, body = s.request("/", token=None)
            self.assertEqual(code, 200)
            # Big PLAY card first: adventure + pending choices, with the
            # honest note that picks live on ai-bedtime's phone server.
            for marker in ('id="play-card"', 'id="adventure"',
                           'id="choices"', 'id="phone-link"',
                           "/api/adventure", "ai-bedtime phone"):
                self.assertIn(marker, body)
            # Fun sections: library counts, tags, lights, status/tools.
            for marker in ('id="library-card"', "/api/library",
                           'id="tags-card"', "/api/tags",
                           'id="lights-card"', "/api/lights",
                           'data-lights="on"', 'data-lights="off"',
                           'data-lights="toggle"', 'id="brightness"',
                           'id="status-card"', "/api/status",
                           'id="tools-card"', "/api/tools"):
                self.assertIn(marker, body)
            # Phone-first big tap targets, hot-pink/teal dark.
            self.assertIn("min-height:68px", body)
            self.assertIn("#ff2e9a", body)
            self.assertIn("#19e3d2", body)
            # Custom Start card + tappable Library browse.
            for marker in ('id="start-card"', 'id="seed"',
                           'data-mode="adventure"', 'data-mode="drift"',
                           'data-heat="filthy"', 'id="minutes"',
                           'id="start-story"', "/api/start",
                           "/api/start/status",
                           'id="library-detail"', "lib-item",
                           "showLibraryDetail", "libraryFilter"):
                self.assertIn(marker, body)
            # Token: sessionStorage + header, never persistent storage.
            self.assertIn("sessionStorage", body)
            self.assertIn("X-Hub-Token", body)
            self.assertNotIn("localStorage", body)
            # Zero external assets.
            self.assertNotIn('src="http', body)
            self.assertNotIn('href="http', body)
            self.assertNotIn("@import", body)

    def test_api_requires_token(self):
        with HubServer() as s:
            code, _ = s.request("/api/status", token=None)
            self.assertEqual(code, 401)
            code, _ = s.request("/api/status", token="wrong")
            self.assertEqual(code, 401)
            code, body = s.request("/api/status")
            self.assertEqual(code, 200)
            self.assertEqual(json.loads(body)["services"]["kobold"]["model"],
                             "fake-model")

    def test_manifest_and_tools(self):
        with HubServer() as s:
            code, body = s.request("/api/manifest")
            data = json.loads(body)
            self.assertEqual(data["name"], "ai-hub")
            self.assertIn("event-log", data["capabilities"])
            code, body = s.request("/api/tools")
            self.assertTrue(json.loads(body)["ok"])

    def test_events_round_trip_and_limit(self):
        with HubServer() as s:
            code, body = s.request("/api/events", method="POST",
                                   body={"type": "choice-made",
                                         "detail": "lantern"})
            self.assertEqual(code, 201)
            self.assertIn("time", json.loads(body))
            s.request("/api/events", method="POST",
                      body={"type": "dial-changed"})
            code, body = s.request("/api/events?limit=1")
            events = json.loads(body)["events"]
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0]["type"], "dial-changed")
            code, _ = s.request("/api/events", method="POST",
                                body={"no-type": True})
            self.assertEqual(code, 400)
            code, _ = s.request("/api/events?limit=abc")
            self.assertEqual(code, 400)

    def test_phase2_endpoints_token_gated_and_read_only(self):
        with HubServer() as s:
            for path in ("/api/library", "/api/tags", "/api/adventure"):
                code, _ = s.request(path, token=None)
                self.assertEqual(code, 401, path)
            code, _ = s.request("/api/lights", method="POST",
                                body={"command": "on"}, token=None)
            self.assertEqual(code, 401)

            code, body = s.request("/api/library")
            data = json.loads(body)
            self.assertEqual(data["counts"]["story"], 1)
            self.assertEqual(data["counts"]["prompt"], 1)
            self.assertEqual(data["counts"]["blend"], 1)
            self.assertNotIn("secret prose", body)  # index, no bodies

            code, body = s.request("/api/tags")
            data = json.loads(body)
            names = {t["name"]: t for t in data["tags"]}
            self.assertEqual(names["lantern"]["meaning"],
                             "a brass lantern")
            self.assertIsNotNone(names["broken"]["corrupt"])

            code, body = s.request("/api/adventure")
            data = json.loads(body)
            self.assertEqual(data["story"], "Lantern Story")
            self.assertEqual(data["mode"], "adventure")
            self.assertEqual(data["pending"]["decision_id"], "1-x")
            self.assertEqual(data["choice_log_count"], 1)
            self.assertEqual(data["isolated"], "Mara")

    def test_lights_delegation_and_whitelist(self):
        with HubServer() as s:
            code, body = s.request("/api/lights", method="POST",
                                   body={"command": "scene",
                                         "value": "bedtime"})
            self.assertEqual(code, 200)
            self.assertEqual(json.loads(body)["command"],
                             ["scene", "bedtime"])
            for bad in ({"command": "setup"}, {"command": "menu"},
                        {"command": "brightness", "value": 900},
                        {"command": "color", "value": "x; rm -rf"},
                        {"command": "nope"}):
                code, _ = s.request("/api/lights", method="POST", body=bad)
                self.assertEqual(code, 400, bad)

    def test_custom_start_spawns_detached_with_seed_file(self):
        with HubServer() as s:
            code, _ = s.request("/api/start", method="POST",
                                body={"seed": "lantern"}, token=None)
            self.assertEqual(code, 401)
            code, _ = s.request("/api/start/status", token=None)
            self.assertEqual(code, 401)
            # Fixture story has a pending decision: warn, don't refuse.
            code, body = s.request("/api/start", method="POST", body={
                "seed": "##TITLE## Lantern Gate\n##CAST## Mara\n",
                "mode": "adventure", "heat": "spicy", "minutes": 30})
            self.assertEqual(code, 202)
            data = json.loads(body)
            self.assertEqual(data["pid"], 4242)
            self.assertEqual(data["status"], "started")
            self.assertIn("pending", data["warning"])
            argv, kwargs = s.spawn_calls[0]
            self.assertEqual(argv[0], "/bin/ai-bedtime")
            self.assertIn("--new", argv)
            self.assertIn("--phone-start", argv)
            self.assertEqual(argv[argv.index("--mode") + 1], "adventure")
            self.assertEqual(argv[argv.index("--heat") + 1], "spicy")
            self.assertEqual(argv[argv.index("--minutes") + 1], "30")
            seed_path = argv[argv.index("--seed-file") + 1]
            with open(seed_path) as f:
                self.assertIn("##TITLE## Lantern Gate", f.read())
            self.assertTrue(kwargs["start_new_session"])
            self.assertEqual(kwargs["env"]["PYTHONUNBUFFERED"], "1")
            self.assertTrue(os.path.isfile(
                os.path.join(s.tmp.name, "start.log")))
            # Phone link surfaces from the log once the story prints it.
            code, body = s.request("/api/start/status")
            self.assertIsNone(json.loads(body)["phone_url"])
            with open(os.path.join(s.tmp.name, "start.log"), "a") as f:
                f.write("Phone controls:\n"
                        "  http://192.0.2.9:8765/?t=abc123\n")
            code, body = s.request("/api/start/status")
            self.assertEqual(json.loads(body)["phone_url"],
                             "http://192.0.2.9:8765/?t=abc123")

    def test_custom_start_validation_and_missing_tool(self):
        with HubServer() as s:
            for bad in ({"seed": ""}, {"seed": "  "}, {"mode": "x",
                        "seed": "lantern"}, {"heat": "x", "seed": "l"},
                        {"minutes": 0, "seed": "l"},
                        {"minutes": 9999, "seed": "l"},
                        {"minutes": "soon", "seed": "l"},
                        {"seed": "x" * 20001}):
                code, _ = s.request("/api/start", method="POST", body=bad)
                self.assertEqual(code, 400, bad)
            self.assertEqual(s.spawn_calls, [])
        code, result = hub_mod.start_command(
            {"seed": "lantern"}, which=lambda n: None)
        self.assertEqual(code, 503)
        self.assertEqual(result["state"], "missing")

    def test_unknown_route_404(self):
        with HubServer() as s:
            code, _ = s.request("/nope")
            self.assertEqual(code, 404)


class UnitTests(unittest.TestCase):
    def test_probe_all_dead_services_never_guessed(self):
        def boom():
            raise RuntimeError("dead")
        out = hub_mod.probe_all(jobs={"kobold": boom, "vram": boom,
                                      "tavern": boom, "kokoro": boom,
                                      "innkeeper": boom, "ollama": boom})
        self.assertFalse(out["services"]["kobold"]["up"])
        self.assertIsNone(out["services"]["kobold"]["model"])
        self.assertIsNone(out["vram"])

    def test_check_tools_missing_stale_ok(self):
        def fake_run(argv):
            if argv[0].endswith("ai-bedtime"):
                return "usage: ai-bedtime"          # no --adventure: stale
            if argv[0].endswith("ai-menu") and "--manifest" in argv:
                return json.dumps({"name": "ai-menu", "build": "menu-v4",
                                   "capabilities": ["--self-check"]})
            return "usage --self-check --adventure --list-json"
        present = {"ai-bedtime", "ai-menu", "ai-prompt"}
        out = hub_mod.check_tools(
            which=lambda n: "/bin/" + n if n in present else None,
            run=fake_run)
        self.assertEqual(out["tools"]["ai-bedtime"]["state"], "stale")
        self.assertEqual(out["tools"]["ai-menu"]["state"], "ok")
        self.assertEqual(out["tools"]["ai-menu"]["build"], "menu-v4")
        self.assertEqual(out["tools"]["ai-library"]["state"], "missing")
        self.assertFalse(out["ok"])

    def test_event_log_corrupt_lines_counted(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = hub_mod.EventLog(tmp)
            log.append({"type": "a"})
            with open(log.path, "a") as f:
                f.write("not json\n")
            log.append({"type": "b"})
            out = log.read()
            self.assertEqual([e["type"] for e in out["events"]], ["a", "b"])
            self.assertEqual(out["corrupt"], 1)

    def test_token_compare(self):
        hub = hub_mod.Hub(root=tempfile.mkdtemp(), token="sekret")
        self.assertTrue(hub.authorized({"X-Hub-Token": "sekret"}))
        self.assertTrue(hub.authorized(
            {"Authorization": "Bearer sekret"}))
        self.assertFalse(hub.authorized({"X-Hub-Token": "sekre"}))
        open_hub = hub_mod.Hub(root=tempfile.mkdtemp(), token="")
        self.assertTrue(open_hub.authorized({}))

    def test_missing_roots_and_lights_missing_plain(self):
        with tempfile.TemporaryDirectory() as tmp:
            roots = hub_mod.Roots(
                prompts=tmp + "/nope", bedtime=tmp + "/nope",
                characters=tmp + "/nope", tags=tmp + "/nope",
                presets=tmp + "/nope", prefs_file=tmp + "/nope.json")
            self.assertEqual(hub_mod.library_index(roots)["items"], [])
            self.assertEqual(hub_mod.tags_index(roots)["count"], 0)
            self.assertIsNone(
                hub_mod.adventure_state_view(roots)["story"])
        code, result = hub_mod.lights_command(
            {"command": "on"}, which=lambda n: None)
        self.assertEqual(code, 503)
        self.assertEqual(result["state"], "missing")

    def test_self_check_and_manifest_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(hub_mod.self_check(root=tmp), 0)
        self.assertEqual(hub_mod.main(["--manifest"]), 0)


if __name__ == "__main__":
    unittest.main()

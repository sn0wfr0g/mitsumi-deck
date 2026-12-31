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


class HubServer:
    def __enter__(self):
        self.tmp = tempfile.TemporaryDirectory()
        hub = hub_mod.Hub(root=self.tmp.name, token="test-token",
                          probe_fn=fake_status,
                          tools_fn=lambda: {"tools": {}, "ok": True})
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

    def test_self_check_and_manifest_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(hub_mod.self_check(root=tmp), 0)
        self.assertEqual(hub_mod.main(["--manifest"]), 0)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Focused tests for layer_system.py.txt.

Loads the real ai-menu core, then execs only this layer into the same
globals. Everything is temp dirs, a fake hf/qrencode, mocks, and one
127.0.0.1 HTTP server. No real network, services, sudo or downloads.
"""
import contextlib
import hashlib
import http.client
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
AI_MENU = HERE.parent / "ai-menu"
LAYER = HERE / "layer_system.py.txt"
CORE_SRC = AI_MENU.read_text()
LAYER_SRC = LAYER.read_text()
os.environ.pop("AI_DOWNLOAD_DIR", None)

CHECKS = 0
TEMPS = []


def check(name, condition):
    global CHECKS
    CHECKS += 1
    if not condition:
        raise AssertionError("check failed: " + name)


def quiet(fn, *args, **kwargs):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        result = fn(*args, **kwargs)
    return result, out.getvalue()


def write(path, data, mode=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, bytes):
        path.write_bytes(data)
    else:
        path.write_text(data)
    if mode is not None:
        path.chmod(mode)
    return path


def set_ask(g, answers):
    rows = iter(answers)
    prompts = []

    def ask(prompt=""):
        prompts.append(prompt)
        try:
            return next(rows)
        except StopIteration:
            raise AssertionError("ask() ran out of answers at %r" % prompt)

    g["ask"] = ask
    return prompts


def make_env():
    tmp = Path(tempfile.mkdtemp(prefix="mitsumi-system-test-"))
    TEMPS.append(tmp)
    home = tmp / "home"
    home.mkdir()
    g = {"__name__": "ai_menu_system_test", "__file__": str(AI_MENU)}
    exec(compile(CORE_SRC, str(AI_MENU), "exec"), g)
    exec(compile(LAYER_SRC, str(LAYER), "exec"), g)

    config = home / ".config" / "ai-model"
    g.update(
        HOME=str(home),
        CONFIG_DIR=str(config),
        DECK_STATE_FILE=str(config / "deck.json"),
        BLACK_BOX_FILE=str(config / "black-box.jsonl"),
        MODEL_MEMORY_FILE=str(config / "model-memory.json"),
        PROFILES_FILE=str(config / "profiles.json"),
        DOWNLOADS_FILE=str(config / "downloads.json"),
        MODES_FILE=str(config / "modes.json"),
        RESTORE_DIR=str(home / "ai" / "backups" / "restore-points"),
        INHIBIT_STATE=str(config / "inhibit.pid"),
        NIGHT_STATE=str(config / "night-mode.json"),
        STATE=str(config / "current"),
        TAGS_FILE=str(config / "tags.json"),
        DISPLAY_FILE=str(config / "display.json"),
        DOCTOR_FILE=str(config / "last-doctor.txt"),
        DISPLAY_MODE="classic",
        OUTPUT_MODE="inline",
        KILL_WAIT=1.0,
        PROBE=0.05,
        SVC_WAIT=0.2,
    )
    g["ST"] = g["Style"](plain=True)
    g["leave_alt"] = lambda: None
    g["pause"] = lambda: None
    g["URLS"] = {k: "http://127.0.0.1:9" for k in g["URLS"]}

    fake_hf = write(tmp / "bin" / "hf", '''#!/usr/bin/env python3
import json, os, sys, time
args = sys.argv[1:]
assert args[0] == "download" and args[3] == "--local-dir", args
repo, filename, dest = args[1], args[2], args[4]
os.makedirs(dest, exist_ok=True)
with open(os.path.join(dest, "argv.json"), "w") as f:
    json.dump(args, f)
print("token=SHOULD_NOT_LEAK downloading", flush=True)
if "fail" in filename:
    print("fake hf failure", flush=True)
    raise SystemExit(3)
if "slow" in filename:
    time.sleep(30)
if "flaky" in filename:
    marker = os.path.join(dest, ".attempted")
    if not os.path.exists(marker):
        open(marker, "w").write("1")
        time.sleep(30)
path = os.path.join(dest, filename)
os.makedirs(os.path.dirname(path), exist_ok=True)
with open(path, "wb") as f:
    f.write(b"model-bytes-" + filename.encode())
print("done", flush=True)
''', 0o755)
    fake_qr = write(tmp / "bin" / "qrencode", '''#!/usr/bin/env python3
import sys
data = sys.stdin.read()
if any("http://" in x for x in sys.argv):
    raise SystemExit(2)
print("QR-OK" if data.startswith("http://127.0.0.1:") else "QR-BAD")
''', 0o755)
    g["HF_BIN"] = str(fake_hf)
    g["QRENCODE"] = str(fake_qr)
    return g, tmp, home


def wait_status(g, item_id, wanted, timeout=4):
    deadline = time.time() + timeout
    row = None
    while time.time() < deadline:
        row = next(x for x in g["download_queue"]() if x["id"] == item_id)
        if row["status"] in wanted:
            return row
        time.sleep(0.03)
    return row


# ---------------------------------------------------------------- downloads
def test_validation():
    g, tmp, home = make_env()
    v = g["validate_download"]
    ok = v("owner/model", "model-Q4_K_M.gguf")
    check("valid download", ok["ok"] and ok["dest"].endswith("/ai/downloads"))
    check("nested HF file", v("owner/model", "sub/model.gguf")["ok"])
    check("tokenizer is not a secret", v("owner/model", "tokenizer.json")["ok"])
    check("single-name repo", v("gpt2", "config.json")["ok"])
    check("relative dest under home", v("o/m", "m.gguf", "ai/incoming")["ok"])
    check("tilde dest uses deck HOME",
          v("o/m", "m.gguf", "~/ai/x")["dest"] == str(home / "ai" / "x"))

    bad = [
        ("https://huggingface.co/o/m", "m.gguf", None),
        ("../m", "m.gguf", None),
        ("a/b/c", "m.gguf", None),
        ("-owner/model", "m.gguf", None),
        ("owner/model@main", "m.gguf", None),
        ("owner/model", "../evil.gguf", None),
        ("owner/model", "/etc/passwd", None),
        ("owner/model", "a/../../evil.gguf", None),
        ("owner/model", "a\\evil.gguf", None),
        ("owner/model", "--local-dir", None),
        ("owner/model", "", None),
        ("hexgrad/Kokoro-82M", "model.pth", None),
        ("owner/tts", "voices/af.bin", None),
        ("owner/whisper", "ggml-base.en.bin", None),
        ("owner/model", "ggml-base.en.bin", None),
        ("owner/model", ".env", None),
        ("owner/model", "private.key", None),
        ("owner/model", "m.gguf", "/tmp/outside"),
        ("owner/model", "m.gguf", str(home)),
        ("owner/model", "m.gguf", str(home / ".ssh")),
        ("owner/model", "m.gguf", str(home / ".config" / "x")),
        ("owner/model", "m.gguf", str(home / ".local" / "bin")),
    ]
    for repo, filename, dest in bad:
        check("refused %r %r %r" % (repo, filename, dest),
              not v(repo, filename, dest)["ok"])

    outside = tmp / "outside"
    outside.mkdir()
    (home / "ai").mkdir()
    (home / "ai" / "escape").symlink_to(outside, target_is_directory=True)
    check("symlink destination escape refused",
          not v("o/m", "m.gguf", str(home / "ai" / "escape"))["ok"])
    check("Kokoro reason is plain", "Kokoro" in v("x/kokoro", "m.pth")["error"])
    check("Whisper reason is plain",
          "never converted" in v("x/whisper", "ggml.bin")["error"])
    write(home / "ai" / "a-file", "x")
    check("file destination refused", not v("o/m", "m.gguf", "~/ai/a-file")["ok"])
    many = [{"id": str(i), "repo": "o/m", "filename": "%d.gguf" % i,
             "dest": str(home / "ai"), "status": "queued", "detail": "x"}
            for i in range(12)]
    check("fitted intro stays compact",
          len(g["_sys_dl_lines"](many, limit=6, compact=True)) <= 8)
    check("chooser lists every row", "12. [queued]" in "\n".join(g["_sys_dl_lines"](many)))


def test_download_queue():
    g, tmp, home = make_env()
    item, _ = g["_sys_dl_add"]("owner/model", "model.gguf")
    check("queued", item and item["status"] == "queued")
    check("duplicate refused", g["_sys_dl_add"]("owner/model", "model.gguf")[0] is None)
    check("queue state private",
          stat.S_IMODE(os.stat(g["DOWNLOADS_FILE"]).st_mode) == 0o600)
    ok, _msg = g["start_download"](item["id"])
    row = wait_status(g, item["id"], {"complete", "failed"})
    check("fake hf completes", ok and row["status"] == "complete")
    path = home / "ai" / "downloads" / "model.gguf"
    check("finish size", row["size"] == path.stat().st_size)
    check("finish sha256", row["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest())
    argv = json.loads((home / "ai" / "downloads" / "argv.json").read_text())
    check("exact hf argv", argv == ["download", "owner/model", "model.gguf",
                                    "--local-dir", str(home / "ai" / "downloads")])
    check("log tail redacted", "SHOULD_NOT_LEAK" not in g["_sys_dl_log_tail"](item["id"]))
    check("black box has no fake secret",
          "SHOULD_NOT_LEAK" not in Path(g["BLACK_BOX_FILE"]).read_text())
    check("complete not restarted", not g["start_download"](item["id"])[0])
    check("remove row ok", g["_sys_dl_remove"](item["id"])[0])
    check("remove keeps file", path.exists() and not g["download_queue"]())

    failed, _ = g["_sys_dl_add"]("owner/model", "fail.gguf")
    g["start_download"](failed["id"])
    row = wait_status(g, failed["id"], {"failed"})
    check("hf nonzero is failed", row["status"] == "failed" and "exited 3" in row["detail"])

    g["HF_BIN"] = str(tmp / "no-hf")
    missing, _ = g["_sys_dl_add"]("owner/model", "later.gguf")
    ok, msg = g["start_download"](missing["id"])
    check("missing hf honest", not ok and "not found" in msg)
    check("missing hf keeps row", any(x["id"] == missing["id"] for x in g["download_queue"]()))


def test_download_stop_resume_and_pid_safety():
    g, _tmp, home = make_env()
    item, _ = g["_sys_dl_add"]("owner/model", "flaky.gguf")
    ok, _ = g["start_download"](item["id"])
    row = g["download_queue"]()[0]
    check("background running", ok and row["status"] == "running" and row["pid"] > 1)
    check("pid cmdline matches", g["_sys_dl_pid_matches"](row))
    check("no second start", not g["start_download"](item["id"])[0])
    check("running row not removed", not g["_sys_dl_remove"](item["id"])[0])
    ok, msg = g["_sys_dl_stop"](item["id"])
    check("confirmed stop works", ok and "resume restarts hf" in msg)
    check("stopped status", g["download_queue"]()[0]["status"] == "stopped")
    ok, _ = g["start_download"](item["id"])
    row = wait_status(g, item["id"], {"complete", "failed"})
    check("resume restarts and completes", ok and row["status"] == "complete")
    check("attempts counted", row["attempts"] == 2)

    # A saved pid reused by this test process must never be killed.
    other, _ = g["_sys_dl_add"]("owner/model", "other.gguf")
    data = json.loads(Path(g["DOWNLOADS_FILE"]).read_text())
    for x in data["items"]:
        if x["id"] == other["id"]:
            x.update(status="running", pid=os.getpid())
    Path(g["DOWNLOADS_FILE"]).write_text(json.dumps(data))
    g["_SYS_DL_PROCS"].pop(other["id"], None)
    row = next(x for x in g["download_queue"]() if x["id"] == other["id"])
    check("reused pid interrupted, untouched",
          row["status"] == "interrupted" and "not touched" in row["detail"])

    # Detached process finished while menu was closed: exit unseen, file checked.
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    done, _ = g["_sys_dl_add"]("owner/model", "detached.gguf")
    write(home / "ai" / "downloads" / "detached.gguf", b"finished")
    gone, _ = g["_sys_dl_add"]("owner/model", "gone.gguf")
    data = json.loads(Path(g["DOWNLOADS_FILE"]).read_text())
    for x in data["items"]:
        if x["id"] in (done["id"], gone["id"]):
            x.update(status="running", pid=dead.pid)
    Path(g["DOWNLOADS_FILE"]).write_text(json.dumps(data))
    rows = {x["id"]: x for x in g["download_queue"]()}
    check("detached finish verified honestly",
          rows[done["id"]]["status"] == "complete"
          and "exit code not seen" in rows[done["id"]]["detail"]
          and rows[done["id"]]["sha256"])
    check("detached missing file interrupted", rows[gone["id"]]["status"] == "interrupted")


def test_download_corrupt():
    g, _tmp, _home = make_env()
    Path(g["DOWNLOADS_FILE"]).parent.mkdir(parents=True, exist_ok=True)
    Path(g["DOWNLOADS_FILE"]).write_text("{not json")
    check("corrupt queue reads empty", g["download_queue"]() == [])
    item, msg = g["_sys_dl_add"]("o/m", "m.gguf")
    check("corrupt queue not overwritten", item is None and "corrupt" in msg
          and Path(g["DOWNLOADS_FILE"]).read_text() == "{not json")
    Path(g["DOWNLOADS_FILE"]).write_text('{"items":[{"id":"x"}]}')
    check("bad queue shape refused", g["_sys_dl_load"]()[1] is not None)


# ---------------------------------------------------------------- phone
def mock_remote(g):
    state = {"awake": False, "calls": [], "services": {
        "kobold": True, "tavern": True, "kokoro": False,
        "innkeeper": False, "ollama": True}}
    g["probe_all"] = lambda: {
        "kobold": (True, "Model <script>"), "tavern": True, "kokoro": False,
        "innkeeper": False, "ollama": True, "vram": (1000, 12000, 11000)}
    g["_inhibit_pid"] = lambda: 4242 if state["awake"] else None
    g["service_is_up"] = lambda key: state["services"][key]

    def service_change(key, op):
        state["calls"].append((key, op))
        state["services"][key] = op == "start"
        return True, "%s probed %s after %s" % (key, "up" if op == "start" else "down", op)

    def set_keep_awake(on):
        state["calls"].append(("keep-awake", on))
        state["awake"] = on
        return True, "keep-awake " + ("on" if on else "off")

    g["service_change"] = service_change
    g["set_keep_awake"] = set_keep_awake
    g["load_deck_state"] = lambda: {"current_mode": "story"}
    return state


def req(port, method, path, body=None, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
    conn.request(method, path, body=body, headers=headers or {})
    response = conn.getresponse()
    data = response.read().decode("utf-8", "replace")
    heads = {k.lower(): v for k, v in response.getheaders()}
    conn.close()
    return response.status, data, heads


def test_phone_remote():
    g, _tmp, _home = make_env()
    state = mock_remote(g)
    token = "test-token-1234567890"
    try:
        g["make_remote_server"](token="short", host="127.0.0.1")
        short_refused = False
    except ValueError:
        short_refused = True
    check("short token refused", short_refused)
    check("private IP ranks first", g["_sys_ip_rank"]("192.168.1.5") < g["_sys_ip_rank"]("8.8.8.8"))
    check("loopback not LAN", g["_sys_ip_rank"]("127.0.0.1") == 8)

    server = g["make_remote_server"](token=token, host="127.0.0.1", port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    form_headers = {"Content-Type": "application/x-www-form-urlencoded"}
    try:
        check("GET needs token", req(port, "GET", "/")[0] == 401)
        check("wrong token refused", req(port, "GET", "/?t=wrong-token-123456")[0] == 401)
        code, page, heads = req(port, "GET", "/?t=" + token)
        check("remote page", code == 200 and "MiTSUMi" in page)
        check("model escaped", "<script>" not in page and "&lt;script&gt;" in page)
        check("plain HTTP warning", "Plain HTTP" in page and "Do not port-forward" in page)
        check("modes status only", "Modes are status-only" in page and "story" in page)
        check("Bedtime desktop honest", "Bedtime also stays on the desktop" in page)
        check("confirm checkboxes", "name='confirm' value='yes'" in page)
        check("security headers", heads.get("cache-control") == "no-store"
              and heads.get("x-content-type-options") == "nosniff"
              and "default-src 'none'" in heads.get("content-security-policy", ""))
        code, data, _ = req(port, "GET", "/status", headers={"X-MiTSUMi-Token": token})
        status = json.loads(data)
        check("JSON status", code == 200 and status["name"] == "MiTSUMi"
              and status["services"]["kobold"])
        check("no directory route", req(port, "GET", "/../.ssh?t=" + token)[0] == 404)
        check("HEAD refused", req(port, "HEAD", "/?t=" + token)[0] == 405)
        check("PUT refused", req(port, "PUT", "/action")[0] == 405)

        def post(fields):
            return req(port, "POST", "/action",
                        urllib.parse.urlencode(fields), form_headers)

        base = {"token": token, "action": "service", "service": "kokoro", "op": "start"}
        check("POST needs explicit confirm", post(base)[0] == 400 and not state["calls"])
        check("POST wrong token", post(dict(base, token="x" * 20, confirm="yes"))[0] == 401)
        code, page, _ = post(dict(base, confirm="yes"))
        check("Kokoro start allowed", code == 200 and state["calls"][-1] == ("kokoro", "start"))
        check("Kobold terminal start desktop-only",
              post({"token": token, "action": "service", "service": "kobold",
                    "op": "start", "confirm": "yes"})[0] == 400)
        check("Kobold stop allowed",
              post({"token": token, "action": "service", "service": "kobold",
                    "op": "stop", "confirm": "yes"})[0] == 200)
        check("shell action refused",
              post({"token": token, "action": "shell", "op": "id",
                    "confirm": "yes"})[0] == 400)
        check("file action refused",
              post({"token": token, "action": "read", "op": "/etc/passwd",
                    "confirm": "yes"})[0] == 400)
        code, _page, _ = post({"token": token, "action": "keep-awake",
                               "op": "on", "confirm": "yes"})
        check("keep-awake POST", code == 200 and state["awake"])
        check("oversized body refused",
              req(port, "POST", "/action", "x=" + "a" * 5000, form_headers)[0] == 400)
        check("wrong content type refused",
              req(port, "POST", "/action", "{}", {"Content-Type": "application/json"})[0] == 400)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
    check("server stopped cleanly", not thread.is_alive())
    check("token never in black box", token not in Path(g["BLACK_BOX_FILE"]).read_text())
    events = g["black_box_events"]()
    check("remote undo recorded", any(x.get("undo", {}).get("type") == "keep-awake"
                                      for x in events))


def test_phone_menu():
    g, _tmp, _home = make_env()
    mock_remote(g)
    g["_sys_lan_ip"] = lambda: "127.0.0.1"
    g["confirm"] = lambda text: False
    _r, out = quiet(g["phone_remote_menu"])
    check("phone Enter=no leaves off", "Left off" in out and "Plain HTTP" in out)

    g["confirm"] = lambda text: True
    set_ask(g, ["", "q"])
    _r, out = quiet(g["phone_remote_menu"])
    check("QR via stdin", "QR-OK" in out)
    check("menu blocks until q", "Still serving" in out and "stopped" in out)
    url = next(x for x in out.splitlines() if x.startswith("http://127.0.0.1:"))
    token = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)["t"][0]
    check("per-run token long", len(token) >= 24)
    check("menu token not logged", token not in Path(g["BLACK_BOX_FILE"]).read_text())


# ---------------------------------------------------------------- black box
def test_black_box_undo():
    g, _tmp, home = make_env()
    g["confirm"] = lambda text: True

    bright = {"HDMI-A-3": 30, "HDMI-A-2": 30}
    g["_brightness"] = lambda: dict(bright)

    def set_bright(values):
        bright.update(values)
        return True, "brightness read back: %s" % bright

    g["set_brightness_map"] = set_bright
    event = {"id": "b1", "when": "now", "summary": "dimmed",
             "undo": {"type": "brightness", "values": {"HDMI-A-3": 80, "HDMI-A-2": 70}}}
    (ok, _), out = quiet(g["undo_event"], event)
    check("brightness undo verified", ok and bright["HDMI-A-3"] == 80)
    check("actual brightness first", "Brightness now" in out)

    g["confirm"] = lambda text: False
    (ok, msg), _ = quiet(g["undo_event"], event)
    check("undo Enter=no", not ok and msg == "left as-is")
    g["confirm"] = lambda text: True
    bad = dict(event, undo={"type": "brightness", "values": {"HDMI-A-3": 999}})
    check("malformed brightness refused", not quiet(g["undo_event"], bad)[0][0])

    awake = {"on": True}
    g["_inhibit_pid"] = lambda: 123 if awake["on"] else None
    g["set_keep_awake"] = lambda on: (awake.update(on=on) or True, "keep-awake")
    ok = quiet(g["undo_event"], {"summary": "awake", "undo": {
        "type": "keep-awake", "on": False}})[0][0]
    check("keep-awake undo", ok and not awake["on"])
    check("already desired is no-op", quiet(g["undo_event"], {"summary": "awake", "undo": {
        "type": "keep-awake", "on": False}})[0][0])

    services = {"kokoro": False}
    g["service_is_up"] = lambda key: services[key]

    def service_change(key, op):
        services[key] = op == "start"
        return True, "probed"

    g["service_change"] = service_change
    ok = quiet(g["undo_event"], {"summary": "kokoro", "undo": {
        "type": "service", "service": "kokoro", "up": True}})[0][0]
    check("service undo verified", ok and services["kokoro"])

    g["_gpu_extra"] = lambda: (130.0, 50.0)
    called = []
    g["set_gpu_cap_confirmed"] = lambda watts: (called.append(watts) or True, "GPU cap read back: 160 W")
    ok = quiet(g["undo_event"], {"summary": "cap", "undo": {
        "type": "gpu-cap", "watts": 160}})[0][0]
    check("GPU undo uses sudo-confirm helper", ok and called == [160])

    profiles = Path(g["PROFILES_FILE"])
    write(profiles, json.dumps({"current": "new"}))
    ok = quiet(g["undo_event"], {"summary": "profile", "undo": {
        "type": "profile", "path": str(profiles), "data": {"current": "old"}}})[0][0]
    check("JSON profile undo", ok and json.loads(profiles.read_text()) == {"current": "old"})
    check("JSON .old kept", json.loads(Path(str(profiles) + ".old").read_text()) == {"current": "new"})
    check("JSON outside config refused", not quiet(g["undo_event"], {"undo": {
        "type": "json-state", "path": str(home / "evil.json"), "data": {}}})[0][0])
    check("redacted undo refused", not quiet(g["undo_event"], {"undo": {
        "type": "json-state", "path": str(profiles),
        "data": {"x": "[redacted]"}}})[0][0])
    check("unknown undo refused", not quiet(g["undo_event"], {"undo": {
        "type": "delete-models"}})[0][0])
    check("no undo refused", not quiet(g["undo_event"], {"summary": "x"})[0][0])

    g["log_event"]("test", "find-me story", {"token": "never-show"})
    rows = g["_sys_black_box_rows"]("find-me")
    check("black box search", len(rows) == 1 and rows[0]["summary"] == "find-me story")
    check("black box search data redacted", "never-show" not in json.dumps(rows))


# ---------------------------------------------------------------- restore
def setup_restore(g, home):
    write(home / ".local" / "bin" / "ai-menu", "#!/bin/sh\necho MiTSUMi\n", 0o755)
    write(home / ".local" / "bin" / "ai-token-helper", "secret-ish\n", 0o755)
    write(home / ".local" / "bin" / "other", "not ai\n", 0o755)
    write(home / ".config" / "ai-model" / "tags.json", '{"v": 1}\n')
    write(home / ".config" / "ai-model" / "deck.json", '{"mode": "story"}\n')
    write(home / ".config" / "ai-model" / "download-logs" / "x.log", "log\n")
    write(home / ".config" / "ai-model" / "inhibit.pid", "123\n")
    write(home / ".config" / "ai-bedtime" / "config.json", '{"voice": "x"}\n')
    write(home / "ai" / "bedtime" / "story.json", '{"story": 1}\n')
    write(home / "ai" / "bedtime" / ".trash" / "old.json", "{}\n")
    write(home / "ai" / "bedtime" / "exports" / "out.json", "{}\n")
    write(home / "ai" / "makecard" / "out" / "cards" / "card.png", b"PNGDATA")
    write(home / "ai" / "cards" / "a.json", '{"card": 1}\n')
    write(home / ".ssh" / "id_ed25519", "PRIVATE\n")
    write(home / "ai" / "models" / "model.gguf", b"MODEL")
    write(home / "ai" / "bedtime" / ".cache" / "x.json", "{}\n")
    (home / "ai" / "cards" / "link.json").symlink_to(home / "ai" / "bedtime" / "story.json")


def test_restore_points():
    g, _tmp, home = make_env()
    setup_restore(g, home)
    g["confirm"] = lambda text: False
    path, out = quiet(g["create_restore_point"], "manual", True)
    check("restore create Enter=no", path is None and "Skipped" in out)

    path, out = quiet(g["create_restore_point"], "before risky thing", False)
    check("restore point created", path and Path(path).exists())
    check("restore private file", stat.S_IMODE(os.stat(path).st_mode) == 0o600)
    check("restore private dir", stat.S_IMODE(os.stat(g["RESTORE_DIR"]).st_mode) == 0o700)
    manifest, error = g["_sys_restore_inspect"](path)
    paths = {x["path"] for x in manifest["files"]}
    check("manifest verifies", error is None and manifest["format"] == "MiTSUMi restore point")
    check("scripts/configs/cards included", {
        ".local/bin/ai-menu", ".config/ai-model/tags.json",
        ".config/ai-bedtime/config.json", "ai/bedtime/story.json",
        "ai/makecard/out/cards/card.png", "ai/cards/a.json"} <= paths)
    check("secrets/models/cache/trash/exports excluded", not any(
        x in paths for x in (
            ".local/bin/ai-token-helper", ".ssh/id_ed25519", "ai/models/model.gguf",
            "ai/bedtime/.trash/old.json", "ai/bedtime/exports/out.json",
            "ai/bedtime/.cache/x.json", "ai/cards/link.json",
            ".config/ai-model/download-logs/x.log", ".config/ai-model/inhibit.pid")))
    script = next(x for x in manifest["files"] if x["path"] == ".local/bin/ai-menu")
    check("executable mode kept privately", script["mode"] == 0o700)
    check("manifest sha256 real", script["sha256"] == hashlib.sha256(
        (home / ".local" / "bin" / "ai-menu").read_bytes()).hexdigest())

    write(home / ".config" / "ai-model" / "tags.json", '{"v": 2}\n')
    (home / "ai" / "bedtime" / "story.json").unlink()
    write(home / "ai" / "cards" / "extra.json", '{"keep": true}\n')
    g["confirm"] = lambda text: False
    ok, out = quiet(g["restore_point"], path)
    check("restore preview before confirm", not ok and "1 new" in out and "replaced" in out)
    check("restore Enter=no changes nothing",
          json.loads((home / ".config" / "ai-model" / "tags.json").read_text()) == {"v": 2})

    g["confirm"] = lambda text: True
    before = len(g["_sys_restore_list"]())
    ok, out = quiet(g["restore_point"], path)
    check("restore works", ok and "verified" in out)
    check("replaced file restored",
          json.loads((home / ".config" / "ai-model" / "tags.json").read_text()) == {"v": 1})
    check(".old has replaced content", json.loads(
        (home / ".config" / "ai-model" / "tags.json.old").read_text()) == {"v": 2})
    check("missing file restored", (home / "ai" / "bedtime" / "story.json").exists())
    check("absent-from-archive never deleted", (home / "ai" / "cards" / "extra.json").exists())
    check("pre-restore point made", len(g["_sys_restore_list"]()) == before + 1)
    check("script still executable", os.access(home / ".local" / "bin" / "ai-menu", os.X_OK))
    return g, home, path


def make_tar(path, manifest, members):
    with tarfile.open(path, "w:gz") as tar:
        raw = json.dumps(manifest).encode()
        info = tarfile.TarInfo("MANIFEST.json")
        info.size, info.mode = len(raw), 0o600
        tar.addfile(info, io.BytesIO(raw))
        for name, data, kind in members:
            info = tarfile.TarInfo(name)
            info.mode = 0o600
            if kind == "symlink":
                info.type = tarfile.SYMTYPE
                info.linkname = "/etc/passwd"
                tar.addfile(info)
            else:
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))


def test_restore_tamper_and_traversal(g, home, original):
    restore_dir = Path(g["RESTORE_DIR"])
    # Same manifest, one same-size altered file: sha256 must catch it.
    with tarfile.open(original, "r:gz") as src:
        rows = [(m, src.extractfile(m).read()) for m in src.getmembers()]
    tampered = restore_dir / "tampered.tar.gz"
    with tarfile.open(tampered, "w:gz") as tar:
        for member, data in rows:
            if member.name == "files/.config/ai-model/tags.json":
                data = b'{"v": 9}\n'
            info = tarfile.TarInfo(member.name)
            info.size, info.mode = len(data), member.mode
            tar.addfile(info, io.BytesIO(data))
    check("tamper sha refused", "sha256 mismatch" in g["_sys_restore_inspect"](str(tampered))[1])
    g["confirm"] = lambda text: True
    check("tampered restore refused", not quiet(g["restore_point"], str(tampered))[0])
    check("tamper changed nothing",
          json.loads((home / ".config" / "ai-model" / "tags.json").read_text()) == {"v": 1})

    def manifest_for(rel, data=b"x"):
        return {"format": "MiTSUMi restore point", "version": 1, "files": [{
            "path": rel, "sha256": hashlib.sha256(data).hexdigest(),
            "size": len(data), "mode": 0o600}]}

    cases = []
    p = restore_dir / "traversal.tar.gz"
    make_tar(p, manifest_for("../evil"), [("files/../evil", b"x", "file")])
    cases.append(p)
    p = restore_dir / "absolute.tar.gz"
    make_tar(p, manifest_for("/etc/passwd"), [("files/etc/passwd", b"x", "file")])
    cases.append(p)
    p = restore_dir / "ssh.tar.gz"
    make_tar(p, manifest_for(".ssh/id_ed25519"),
             [("files/.ssh/id_ed25519", b"x", "file")])
    cases.append(p)
    p = restore_dir / "link.tar.gz"
    make_tar(p, manifest_for("ai/cards/link.json"),
             [("files/ai/cards/link.json", b"", "symlink")])
    cases.append(p)
    p = restore_dir / "model.tar.gz"
    make_tar(p, manifest_for("ai/cards/model.gguf"),
             [("files/ai/cards/model.gguf", b"x", "file")])
    cases.append(p)
    for case in cases:
        check("unsafe archive refused " + case.name,
              g["_sys_restore_inspect"](str(case))[0] is None)
    corrupt = write(restore_dir / "corrupt.tar.gz", b"not a tar")
    check("corrupt archive refused", g["_sys_restore_inspect"](str(corrupt))[0] is None)
    check("outside restore dir refused",
          g["_sys_restore_inspect"](str(home / "x.tar.gz"))[0] is None)
    old_limit = g["_SYS_RESTORE_TOTAL_LIMIT"]
    g["_SYS_RESTORE_TOTAL_LIMIT"] = 1
    try:
        check("oversized restore refused before writing",
              quiet(g["create_restore_point"], "huge", False)[0] is None)
    finally:
        g["_SYS_RESTORE_TOTAL_LIMIT"] = old_limit


# ---------------------------------------------------------------- menus
def test_menu_smokes():
    g, _tmp, home = make_env()
    setup_restore(g, home)
    g["confirm"] = lambda text: True

    set_ask(g, ["1", "owner/model", "menu.gguf", "", "b"])
    _r, out = quiet(g["downloads_menu"])
    check("downloads menu add", "Queued owner/model/menu.gguf" in out)
    check("downloads menu state", len(g["download_queue"]()) == 1)

    g["log_event"]("test", "menu event", {})
    set_ask(g, ["1", "", "b", "b"])
    _r, out = quiet(g["black_box_menu"])
    check("black box menu view", "menu event" in out)

    set_ask(g, ["1", "menu point", "b"])
    _r, out = quiet(g["restore_points_menu"])
    check("restore menu create", "Verified:" in out and len(g["_sys_restore_list"]()) == 1)

    set_ask(g, ["2", "1", "b"])
    _r, out = quiet(g["restore_points_menu"])
    check("restore menu inspect", "All manifest sha256s verified" in out)

    for name in ("downloads_menu", "validate_download", "download_queue",
                 "start_download", "phone_remote_menu", "make_remote_server",
                 "black_box_menu", "undo_event", "restore_points_menu",
                 "create_restore_point", "restore_point"):
        check("required name " + name, callable(g.get(name)))
    check("exact MiTSUMi spelling", "MiTSUMi" in LAYER_SRC
          and "Mitsumi" not in LAYER_SRC and "AiDot" not in LAYER_SRC)
    check("no shell=True", "shell=True" not in LAYER_SRC)
    check("model prune parked note", "Model prune stays parked" in LAYER_SRC)


def main():
    try:
        test_validation()
        test_download_queue()
        test_download_stop_resume_and_pid_safety()
        test_download_corrupt()
        test_phone_remote()
        test_phone_menu()
        test_black_box_undo()
        g, home, path = test_restore_points()
        test_restore_tamper_and_traversal(g, home, path)
        test_menu_smokes()
    finally:
        for tmp in TEMPS:
            shutil.rmtree(tmp, ignore_errors=True)
    print("layer_system: %d checks passed" % CHECKS)


if __name__ == "__main__":
    main()

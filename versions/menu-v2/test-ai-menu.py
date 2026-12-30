#!/usr/bin/env python3
"""Sandbox tests for menu-v2 ai-menu: fake ai-* commands, fake services,
fake nvidia-smi, fake ai-load --list-json. No selekta, no real services."""
import collections, json, os, pty, select, socket, subprocess, sys, tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
MENU = os.path.join(HERE, "ai-menu")
PASS = FAIL = 0
def check(name, ok, extra=""):
    global PASS, FAIL
    if ok:
        PASS += 1; print("  ok   %s" % name)
    else:
        FAIL += 1; print("  FAIL %s  %s" % (name, extra[:600]))

TMP = tempfile.mkdtemp(prefix="menu-v2-test-")
BIN = os.path.join(TMP, "bin"); os.makedirs(BIN)
LOG = os.path.join(TMP, "calls.log")
STATE = os.path.join(TMP, "current")

def model(rel, ctx, gib, arch="llama"):
    return {"rel": rel, "name": os.path.basename(rel), "copies": [rel],
            "size_bytes": int(gib * 1024**3), "ctx": ctx, "arch": arch,
            "fallback": False}
MODELS = [
    model("Castor-E4B-v1c-Q6_K.gguf", 32768, 5.84, "gemma4"),
    model("Castor-E4B-v1c-Q8_0.gguf", 32768, 7.53, "gemma4"),
    model("deepseek-r1-distill-qwen-14b.gguf", 16384, 8.37, "qwen2"),
    model("ggml-model-Q4_K_M.gguf", 8192, 4.07),
    model("Llama-3.1-8B-Stheno-v3.4.Q5_K_M.gguf", 32768, 5.34),
    model("NewDownload-9B.Q4_K_M.gguf", 32768, 5.0),
    model("qwen3-14b-abliterated-Q4_K_M.gguf", 24576, 8.38, "qwen3"),
    model("Rocinante-12B-v1.1.Q5_K_M.gguf", 24576, 8.13),
    model("rp/Fallen-Gemma3-4B-v1.Q4_K_M.gguf", 32768, 2.32, "gemma3"),
    model("unholy-v2-13b.Q4_K_M.gguf", 4096, 7.33),
]
MODELS_FILE = os.path.join(TMP, "models.json")
json.dump(MODELS, open(MODELS_FILE, "w"))

FAKE = '''#!/usr/bin/env python3
import json, os, sys
name = os.path.basename(sys.argv[0])
with open(os.environ["FAKE_LOG"], "a") as f:
    f.write(json.dumps([name] + sys.argv[1:]) + "\\n")
print("FAKE " + name + " " + " ".join(sys.argv[1:]))
'''
for n in ("ai-nike", "ai-forge", "ai-forge-v", "ai-makecard", "ai-innkeeper",
          "ai-import", "ai-models", "ai-gpu", "ai-st", "ai-kok", "ai-stop"):
    p = os.path.join(BIN, n); open(p, "w").write(FAKE); os.chmod(p, 0o755)
p = os.path.join(BIN, "ai-load")
open(p, "w").write('''#!/usr/bin/env python3
import json, os, sys
if sys.argv[1:] == ["--list-json"]:
    print(open(os.environ["FAKE_MODELS"]).read()); sys.exit(0)
with open(os.environ["FAKE_LOG"], "a") as f:
    f.write(json.dumps(["ai-load"] + sys.argv[1:]) + "\\n")
print("FAKE ai-load " + " ".join(sys.argv[1:]))
'''); os.chmod(p, 0o755)
p = os.path.join(BIN, "nvidia-smi")
open(p, "w").write('''#!/usr/bin/env python3
import os, sys
a = " ".join(sys.argv[1:])
if "compute-apps" in a:
    print(os.environ.get("FAKE_APPS", ""))
elif os.environ.get("FAKE_VRAM", "") == "bad":
    sys.exit(1)
else:
    print(os.environ.get("FAKE_VRAM", "816, 12288, 11095"))
'''); os.chmod(p, 0o755)

# --- fake services ---
KOBOLD_NAME = ["koboldcpp/Rocinante-12B-v1.1.Q5_K_M"]
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        body = json.dumps({"result": KOBOLD_NAME[0]}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(body)))
        self.end_headers(); self.wfile.write(body)
def serve_http():
    s = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return "http://127.0.0.1:%d" % s.server_address[1]
def serve_tcp():
    s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("127.0.0.1", 0)); s.listen(8)
    def loop():
        while True:
            try:
                c, _ = s.accept(); c.close()
            except OSError:
                return
    threading.Thread(target=loop, daemon=True).start()
    return "http://127.0.0.1:%d" % s.getsockname()[1]
def down_url():
    s = socket.socket(); s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]; s.close()
    return "http://127.0.0.1:%d" % port
KOBOLD_UP, TAVERN_UP, KOKORO_UP, INN_UP, OLL_UP = (serve_http(), serve_tcp(),
                                                  serve_tcp(), serve_tcp(), serve_tcp())
DOWN = down_url()

def run_menu(inp, state="unholy-v2-13b.Q4_K_M.gguf", urls=None, extra=None,
             args=()):
    if state is None:
        if os.path.exists(STATE): os.remove(STATE)
    else:
        open(STATE, "w").write(state + "\n")
    open(LOG, "w").close()
    env = dict(os.environ)
    env.update({
        "PATH": BIN + os.pathsep + "/usr/bin" + os.pathsep + "/bin",
        "FAKE_LOG": LOG, "FAKE_MODELS": MODELS_FILE,
        "AI_STATE_FILE": STATE, "AI_TAGS_FILE": os.path.join(HERE, "tags.json"),
        "AI_MODEL_GUIDE": os.path.join(HERE, "MODEL-GUIDE.md"),
        "AI_LOAD_BIN": os.path.join(BIN, "ai-load"),
        "AI_NVIDIA_SMI": os.path.join(BIN, "nvidia-smi"),
        "AI_PROBE_TIMEOUT": "0.3", "AI_SERVICE_WAIT": "0.3",
        "TERM": "xterm-256color", "COLUMNS": "116",
        "AI_KOBOLD_URL": DOWN, "AI_TAVERN_URL": DOWN, "AI_KOKORO_URL": DOWN,
        "AI_INNKEEPER_URL": DOWN, "AI_OLLAMA_URL": DOWN,
    })
    env.pop("NO_COLOR", None)
    if urls: env.update(urls)
    if extra: env.update(extra)
    r = subprocess.run([sys.executable, MENU] + list(args), input=inp,
                       capture_output=True, text=True, timeout=20, env=env)
    calls = [json.loads(l) for l in open(LOG) if l.strip()]
    return r, calls

UP = {"AI_KOBOLD_URL": KOBOLD_UP, "AI_TAVERN_URL": TAVERN_UP,
      "AI_KOKORO_URL": KOKORO_UP, "AI_INNKEEPER_URL": INN_UP,
      "AI_OLLAMA_URL": OLL_UP}

# header states
r, _ = run_menu("0\n")
check("down header: picked+ctx", "unholy-v2-13b.Q4_K_M" in r.stdout and "4096 ctx" in r.stdout, r.stdout)
check("down header: Kobold/services down", "Kobold down" in r.stdout and "Tavern down" in r.stdout and "Ollama" not in r.stdout.split("Services")[1].split("\n")[0], r.stdout)
check("down header: VRAM probed", "816 / 12,288 MiB used - 11,095 MiB free" in r.stdout, r.stdout)
check("non-tty zero escapes", "\033" not in r.stdout, repr(r.stdout[:200]))
check("grouped menu, Mitsumi, dim commands", all(x in r.stdout for x in ("PLAY", "MAKE", "MODELS", "SYSTEM", "Start MiTSUMi", "ai-nike", "ai-makecard")), r.stdout)
check("no Train button", "Train" not in r.stdout, r.stdout)
r, _ = run_menu("0\n", urls=UP)
check("up header: running model from API", "Running  Rocinante-12B-v1.1.Q5_K_M" in r.stdout and "Kobold up" in r.stdout, r.stdout)
check("up header: services + ollama", all(x in r.stdout for x in ("Tavern up", "Kokoro up", "Innkeeper up", "Ollama up")), r.stdout)
check("mismatch line", "Picked is not running - 3 loads it." in r.stdout, r.stdout)
r, _ = run_menu("0\n", state="Rocinante-12B-v1.1.Q5_K_M.gguf", urls=UP)
check("matched: no mismatch, ST tip", "Picked is not running" not in r.stdout and "SillyTavern context should match" in r.stdout, r.stdout)
KOBOLD_NAME[0] = ""
r, _ = run_menu("0\n", urls={"AI_KOBOLD_URL": KOBOLD_UP})
check("Kobold up, model unreadable", "model unreadable" in r.stdout, r.stdout)
KOBOLD_NAME[0] = "koboldcpp/Rocinante-12B-v1.1.Q5_K_M"
r, _ = run_menu("0\n", state=None)
check("no picked", "(none - 2 picks one)" in r.stdout, r.stdout)
r, _ = run_menu("0\n", state="gone.gguf")
check("stale picked", "stale - not in the model list" in r.stdout, r.stdout)
r, _ = run_menu("0\n", extra={"FAKE_VRAM": "11215, 12288, 1073",
                              "FAKE_APPS": "4242, WildLifeC-Win64-Shipping.exe, 10020"})
check("hog named when VRAM low + Kobold down", "WildLifeC" in r.stdout and "10,020 MiB" in r.stdout, r.stdout)
r, _ = run_menu("0\n", extra={"FAKE_VRAM": "bad"})
check("nvidia-smi fail omits VRAM", "MiB used" not in r.stdout and r.returncode == 0, r.stdout)

# input handling
r, _ = run_menu("xyz\n\n0\n")
check("invalid + blank redraw", r.returncode == 0 and r.stdout.count("MiTSUMi") >= 3 and "?" in r.stdout, r.stdout)
r, _ = run_menu("")
check("EOF at menu exits clean", r.returncode == 0, r.stderr)
r, _ = run_menu("2\n")
check("EOF in picker exits clean", r.returncode == 0, r.stderr)
r, _ = run_menu("12\n")
check("EOF in submenu exits clean", r.returncode == 0, r.stderr)
r, _ = run_menu("", args=("--bogus",))
check("bad arg refused", r.returncode != 0 and "usage:" in r.stderr, r.stderr)

# dispatch
for name, inp, want, urls in [
    ("1 ai-nike", "1\n\n0\n", [["ai-nike"]], None),
    ("3 ai-load", "3\n\n0\n", [["ai-load"]], None),
    ("6 ai-makecard", "6\n\n0\n", [["ai-makecard"]], None),
    ("10 ai-models", "10\n\n0\n", [["ai-models"]], None),
    ("11 ai-gpu", "11\n\n0\n", [["ai-gpu"]], None),
    ("8/1 import scan", "8\n1\n\n0\n", [["ai-import", "--scan"]], None),
    ("8/2 import", "8\n2\n\n0\n", [["ai-import"]], None),
    ("8/3 import missing", "8\n3\n\n0\n", [["ai-import", "--missing"]], None),
    ("12/1 ai-st", "12\n1\n\n0\n", [["ai-st"]], None),
    ("12/2 ai-kok", "12\n2\n\n0\n", [["ai-kok"]], None),
    ("7 innkeeper down dispatches", "7\n\n0\n", [["ai-innkeeper"]], None),
]:
    r, calls = run_menu(inp, urls=urls)
    check("dispatch " + name, calls == want, "%r %s" % (calls, r.stdout))
r, calls = run_menu("7\n\n0\n", urls={"AI_INNKEEPER_URL": INN_UP})
check("innkeeper up: no second start", calls == [] and "already up" in r.stdout, r.stdout)
r, calls = run_menu("12\n2\n\n0\n")
check("kokoro probed state reported", "Kokoro probed down." in r.stdout, r.stdout)
r, calls = run_menu("3\n\n0\n", state="Rocinante-12B-v1.1.Q5_K_M.gguf", urls=UP)
check("load reminder + plain URL", "Set SillyTavern context to 24576" in r.stdout and TAVERN_UP in r.stdout, r.stdout)
r, _ = run_menu("4\n\n0\n")
check("guide cheat sheet", "Which model for what" in r.stdout and "MODEL-GUIDE.md" in r.stdout and "not benchmarks" in r.stdout, r.stdout)

# quick card
story = os.path.join(TMP, "story.txt"); open(story, "w").write("x")
r, calls = run_menu("5\n%s\nWren\n\n\n0\n" % story)
check("quick card quiet+char", calls == [["ai-forge", "--char", "Wren", story]], repr(calls))
r, calls = run_menu("5\n%s\n\ny\n\n0\n" % story)
check("quick card verbose auto", calls == [["ai-forge-v", story]], repr(calls))
r, calls = run_menu("5\n/nope/story.txt\n\n0\n")
check("quick card missing file: no dispatch", calls == [] and "No such file" in r.stdout, r.stdout)
r, calls = run_menu("5\n\n\n0\n")
check("quick card blank cancels", calls == [], repr(calls))

# stop confirmation
r, calls = run_menu("13\n\n\n0\n")
check("stop default no + docker gap named", calls == [] and "docker" in r.stdout and "Kept running" in r.stdout, r.stdout)
r, calls = run_menu("13\ny\n\n0\n")
check("stop confirmed", calls == [["ai-stop"]], repr(calls))

# picker: categories rp4 chat1 instruct1 thinking1 small3 forge2 untagged2, Everything=8
r, _ = run_menu("2\n0\n\n0\n")
check("picker category counts", all(x in r.stdout for x in ("RP / story", "(4)", "Small / fast", "(3)", "Untagged", "(2)", "Everything", "(10)")), r.stdout)
r, calls = run_menu("2\n1\n3\nn\n\n0\n")  # RP rows in model order: Stheno,Rocinante,Fallen,unholy? list order preserved
check("picker writes state", open(STATE).read().strip() in
      ("rp/Fallen-Gemma3-4B-v1.Q4_K_M.gguf",), open(STATE).read() + r.stdout)
check("pick without load: no dispatch", calls == [], repr(calls))
r, calls = run_menu("2\n/rocinante\n1\ny\n\n0\n")
check("search+pick+load now", open(STATE).read().strip() == "Rocinante-12B-v1.1.Q5_K_M.gguf" and calls == [["ai-load"]], repr(calls) + r.stdout)
r, _ = run_menu("2\n/castor\n0\n0\n\n0\n")
check("multi-quant visible, rec+untested marked", "Q6_K" in r.stdout and "Q8_0" in r.stdout and "rec quant" in r.stdout and "untested arch" in r.stdout, r.stdout)
r, _ = run_menu("2\n7\n0\n0\n\n0\n")
check("untagged incl. new download", "NewDownload-9B" in r.stdout and "ggml-model" in r.stdout, r.stdout)
r, _ = run_menu("2\n/zzzz\n0\n\n0\n")
check("search no matches", "No matches." in r.stdout and r.returncode == 0, r.stdout)
r, _ = run_menu("2\n8\n0\n0\n\n0\n")
check("everything lists all 10", all(m["name"][:18] in r.stdout for m in MODELS), r.stdout)
r, _ = run_menu("2\n1\n99\n0\n0\n\n0\n")
check("picker invalid number safe", r.returncode == 0 and "?" in r.stdout, r.stdout)
r, calls = run_menu("9\n/qwen3-14b\n1\n\n0\n")
check("check a model = ai-load --plan, state untouched",
      calls == [["ai-load", "--plan", "qwen3-14b-abliterated-Q4_K_M.gguf"]]
      and open(STATE).read().strip() == "unholy-v2-13b.Q4_K_M.gguf", repr(calls))

# 80 columns
r, _ = run_menu("0\n", extra={"COLUMNS": "80"})
long_lines = [l for l in r.stdout.splitlines() if len(l) > 80]
check("80-col menu fits", not long_lines, repr(long_lines))

# pty: color, OSC8, NO_COLOR, --plain
def run_pty(extra=None, args=()):
    open(STATE, "w").write("unholy-v2-13b.Q4_K_M.gguf\n")
    env = dict(os.environ)
    env.update({"PATH": BIN + os.pathsep + "/usr/bin:/bin", "FAKE_LOG": LOG,
                "FAKE_MODELS": MODELS_FILE, "AI_STATE_FILE": STATE,
                "AI_TAGS_FILE": os.path.join(HERE, "tags.json"),
                "AI_LOAD_BIN": os.path.join(BIN, "ai-load"),
                "AI_NVIDIA_SMI": os.path.join(BIN, "nvidia-smi"),
                "TERM": "xterm-256color", "COLUMNS": "116",
                "AI_KOBOLD_URL": DOWN, "AI_TAVERN_URL": TAVERN_UP,
                "AI_KOKORO_URL": DOWN, "AI_INNKEEPER_URL": DOWN,
                "AI_OLLAMA_URL": DOWN})
    env.pop("NO_COLOR", None)
    if extra: env.update(extra)
    master, slave = pty.openpty()
    p = subprocess.Popen([sys.executable, MENU] + list(args), stdin=slave,
                         stdout=slave, stderr=slave, env=env, close_fds=True)
    os.close(slave)
    os.write(master, b"0\n")
    out = b""
    while True:
        rl, _, _ = select.select([master], [], [], 5)
        if not rl: break
        try:
            chunk = os.read(master, 65536)
        except OSError:
            break
        if not chunk: break
        out += chunk
        if p.poll() is not None and not select.select([master], [], [], 0.2)[0]:
            break
    p.wait(timeout=10); os.close(master)
    return out.decode("utf-8", "replace")
out = run_pty()
check("pty ANSI palette", "\033[1;36m" in out and "\033[1;35m" in out and "\033[1;37m" in out and "\033[36m" in out, repr(out[:300]))
check("pty CP437 banner+bars", "╔" in out and "║" in out and "▓▒░ PLAY" in out and "MiTSUMi" in out and "██████████" in out and "\033[35m" in out, repr(out[:400]))
check("pty OSC8 link for up Tavern only", ("\033]8;;" + TAVERN_UP) in out and out.count("\033]8;;http") == 1, repr(out))
import re as _re
check("pty no background/blink", not _re.search(r"\033\[(?:[0-9;]*;)?(?:4[0-9]|10[0-9]|5)m", out), repr(out[:300]))
check("NO_COLOR pty zero escapes", "\033" not in run_pty({"NO_COLOR": "1"}))
check("--plain pty zero escapes", "\033" not in run_pty(args=("--plain",)))
check("TERM=dumb pty zero escapes", "\033" not in run_pty({"TERM": "dumb"}))

# banner / plain skin
r, _ = run_menu("\n0\n")
check("plain pure ASCII", r.stdout.isascii(), repr([c for c in r.stdout if ord(c) > 127][:10]))
check("banner first draw only", r.stdout.count("##########") == 1 and r.stdout.count("MiTSUMi") >= 2, r.stdout)
check("plain block banner bold+shadow", "##      ##   ##   ##########" in r.stdout and "::" in r.stdout and max(len(l) for l in r.stdout.splitlines()) <= 78, r.stdout)
check("plain section bars", "==[ PLAY ]" in r.stdout and ".: tip:" in r.stdout, r.stdout)
r, _ = run_menu("0\n", args=("--no-banner",))
check("--no-banner small banner", "##########" not in r.stdout and "MiTSUMi" in r.stdout, r.stdout)
r, _ = run_menu("0\n", extra={"COLUMNS": "60"})
check("narrow terminal one-line banner", "##########" not in r.stdout and "MiTSUMi" in r.stdout, r.stdout)
r, _ = run_menu("0\n", extra={"COLUMNS": "116"})
check("116-col frame capped 78", max(len(l) for l in r.stdout.splitlines()) <= 78, repr([l for l in r.stdout.splitlines() if len(l) > 78]))

# tags file itself
tags = json.load(open(os.path.join(HERE, "tags.json")))["models"]
primary = collections.Counter(v["tags"][0] for v in tags.values())
check("tags cover 60", len(tags) == 60, str(len(tags)))
check("tags primary counts = guide", dict(primary) == {"small": 11, "thinking": 3,
      "chat": 3, "rp": 26, "instruct": 12, "untagged": 4, "llm": 1}, str(primary))
check("tags untested=12", sum(1 for v in tags.values() if v.get("untested_arch")) == 12)
check("tags rec quants=5", sum(1 for v in tags.values() if v.get("recommended_quant")) == 5)

print("\n%d pass, %d fail" % (PASS, FAIL))
sys.exit(1 if FAIL else 0)

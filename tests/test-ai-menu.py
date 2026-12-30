#!/usr/bin/env python3
"""Sandbox tests for menu-v3 ai-menu: fake ai-* commands, fake services,
fake nvidia-smi, fake ai-load --list-json. No selekta, no real services."""
import collections, fcntl, json, os, pty, select, signal, socket, struct
import subprocess, sys, tempfile, termios, time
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
TLOG = os.path.join(TMP, "tools.log")
FAKEHOME = os.path.join(TMP, "home"); os.makedirs(FAKEHOME)
def tool_calls():
    return [json.loads(l) for l in open(TLOG) if l.strip()] if os.path.exists(TLOG) else []
def tool_has(*bits):
    return any(all(b in " ".join(c) for b in bits) for c in tool_calls())
STATE = os.path.join(TMP, "current")
DISPLAY_FILE = os.path.join(TMP, "display.json")
DOCTOR_FILE = os.path.join(TMP, "last-doctor.txt")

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
          "ai-import", "ai-models", "ai-gpu", "ai-st", "ai-kok", "ai-stop",
          "ai-bedtime", "ai-prompt"):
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
import json, os, sys
a = " ".join(sys.argv[1:])
with open(os.environ["FAKE_TLOG"], "a") as f: f.write(json.dumps(["nvidia-smi"]+sys.argv[1:])+"\\n")
if "-pl" in sys.argv: print("Power limit set")
elif "power.limit" in a: print(os.environ.get("FAKE_POWER","130.00, 55"))
elif "compute-apps" in a:
    print(os.environ.get("FAKE_APPS", ""))
elif os.environ.get("FAKE_VRAM", "") == "bad":
    sys.exit(1)
else:
    print(os.environ.get("FAKE_VRAM", "816, 12288, 11095"))
'''); os.chmod(p, 0o755)

TOOL = r'''#!/usr/bin/env python3
import json, os, sys, time
name=os.path.basename(sys.argv[0]); a=sys.argv[1:]; j=" ".join(a)
with open(os.environ["FAKE_TLOG"],"a") as f: f.write(json.dumps([name]+a)+"\n")
e=os.environ.get
if name=="sudo":
    os.execvp(a[0], a)
elif name=="pactl":
    if a[:1]==["get-default-sink"]: print("bluez_sink.headset")
    elif a[:1]==["get-sink-mute"]: print("Mute: "+e("FAKE_MUTE","yes"))
    elif a[:1]==["get-sink-volume"]: print("Volume: front-left: 18350 /  28% / -33.00 dB")
    elif a[:1]==["get-default-source"]: print("bluez_source.headset")
    elif "sinks" in a: print("51\tbluez_sink.headset\tmodule\ts16le\tRUNNING")
    elif "cards" in a: print("9\tbluez_card.headset\tmodule-bluez")
elif name=="wpctl": print("Volume: 0.28 [MUTED]")
elif name=="upsc":
    if e("FAKE_UPS")=="down": sys.exit(1)
    print("battery.charge: 100\nbattery.runtime: 926\nups.load: 29\nups.status: OL\ndevice.model: CP1500\ninput.voltage: 120")
elif name=="kscreen-doctor":
    if a==["-j"]:
        if e("FAKE_BRIGHT")=="none": print(json.dumps({"outputs":[{"name":"HDMI-A-3","enabled":True}]}))
        else: print(json.dumps({"outputs":[{"name":"HDMI-A-3","enabled":True,"brightness":80},{"name":"HDMI-A-2","enabled":True,"brightness":70}]}))
    elif a==["-o"]: print("Output: 1 HDMI-A-3 Samsung C27F390 enabled primary\n  Geometry: 0,0 1920x1080\nOutput: 2 HDMI-A-2 KTC enabled\n  Geometry: 1920,0 1920x1080")
elif name=="systemctl":
    if "--failed" in a: pass
elif name=="podman":
    if a[:2]==["image","exists"]: sys.exit(0 if e("FAKE_UNSLOTH","1")=="1" else 1)
    elif a[:1]==["ps"]: print("aaa111aaa111 kokoro-tts Up 2 hours\nbbb222bbb222 old-box Exited (0) 3 days ago\nccc333ccc333 fresh Created")
    elif a[:1]==["images"]: print("docker.io/unsloth/unsloth core 12 GB")
    elif a[:2]==["system","df"]: print("Images 3 12GB")
elif name=="journalctl":
    if "-g" in a: print("kernel: Out of memory: Killed process 1\napp segfault at 0\nsystemd: x.service: Failed with result exit-code")
    else: print("Dec 15 host app: something broke")
elif name=="rpm-ostree":
    if "--json" in a: print(json.dumps({"deployments":[{"booted":True,"version":"42.1","checksum":"abc123def456789","pinned":False},{"booted":False,"version":"42.0","checksum":"old123def456789","pinned":True}]}))
    elif a[:1]==["status"]: print("State: idle\nDeployments: bazzite 42.1")
elif name=="flatpak": print("org.example.App 1.2")
elif name=="ollama": print("NAME ID SIZE\nllama-x abc 5GB")
elif name=="timedatectl":
    if a[:1]==["show"]: print(e("FAKE_TZ","America/Chicago"))
elif name=="ss": print('LISTEN 0 128 127.0.0.1:5001 0.0.0.0:* users:(("koboldcpp",pid=4242,fd=3))\nLISTEN 0 128 127.0.0.1:8000 0.0.0.0:*')
elif name=="curl":
    sys.stdin.read() if "@-" in j else None
    print("2500000" if "speed_upload" in j else "12500000")
elif name=="bluetoothctl":
    if a[:1]==["devices"]: print("Device AA:BB:CC:DD:EE:FF Headset")
    elif a[:1]==["info"]: print("Name: Headset\nConnected: yes\nBattery Percentage: 0x50 (80)")
elif name=="parecord": open(a[-1],"wb").write(b"RIFFfakewav"*100)
elif name=="smartctl":
    if "--scan" in a: print("/dev/nvme0 -d nvme # internal\n/dev/sda -d sat # Seagate Hub")
    else: print("Device Model: Fake SSD\nSMART overall-health self-assessment test result: PASSED\nTemperature: 41 Celsius\nPercentage Used: 3%")
elif name=="systemd-inhibit":
    if "--list" in a: pass
    else: time.sleep(60)
'''
for n in ("pactl","wpctl","upsc","kscreen-doctor","systemctl","sudo","podman",
          "journalctl","rpm-ostree","flatpak","pkill","ollama","timedatectl",
          "ss","curl","bluetoothctl","parecord","paplay","smartctl",
          "systemd-inhibit"):
    p=os.path.join(BIN,n); open(p,"w").write(TOOL); os.chmod(p,0o755)

# --- fake services ---
KOBOLD_NAME = ["koboldcpp/Rocinante-12B-v1.1.Q5_K_M"]
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length",0)))
        body = json.dumps({"choices":[{"text":"x "*40}],"usage":{"completion_tokens":64}}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(body)))
        self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        if self.path == "/egress":
            body = json.dumps({"ip":"203.0.113.7","city":"Los Angeles","region":"California","country_name":"United States"}).encode()
            self.send_response(200); self.send_header("Content-Length", str(len(body)))
            self.end_headers(); self.wfile.write(body); return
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
    open(LOG, "w").close(); open(TLOG, "w").close()
    if os.path.exists(DISPLAY_FILE): os.remove(DISPLAY_FILE)
    env = dict(os.environ)
    env.update({
        "PATH": BIN + os.pathsep + "/usr/bin" + os.pathsep + "/bin",
        "FAKE_LOG": LOG, "FAKE_MODELS": MODELS_FILE,
        "AI_STATE_FILE": STATE, "AI_TAGS_FILE": os.path.join(HERE, "tags.json"),
        "AI_MODEL_GUIDE": os.path.join(HERE, "MODEL-GUIDE.md"),
        "AI_LOAD_BIN": os.path.join(BIN, "ai-load"),
        "AI_NVIDIA_SMI": os.path.join(BIN, "nvidia-smi"),
         "AI_PROBE_TIMEOUT": "0.3", "AI_SERVICE_WAIT": "0.3",
        "FAKE_TLOG": TLOG, "AI_HOME": FAKEHOME,
        "AI_INHIBIT_STATE": os.path.join(TMP,"inhibit.pid"),
        "AI_NIGHT_STATE": os.path.join(TMP,"night.json"),
        "AI_BENCH_LOG": os.path.join(TMP,"benchmarks.log"),
        "AI_KILL_WAIT": "0.4", "AI_NET_HOST": "127.0.0.1",
        "AI_NET_PORT": TAVERN_UP.rsplit(":",1)[1], "AI_DNS_NAME": "localhost",
        "AI_EGRESS_URL": KOBOLD_UP + "/egress",
        "AI_SPEEDTEST": "/nonexistent-speedtest", "AI_UJUST": "/nonexistent-ujust",
        "AI_MIC_TMP": os.path.join(TMP,"mic.wav"), "AI_DUP_MIN": "1",
        "AI_DISPLAY_FILE": DISPLAY_FILE, "AI_DOCTOR_FILE": DOCTOR_FILE,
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
check("grouped menu, Mitsumi, no dim command column", all(x in r.stdout for x in ("PLAY", "MAKE", "MODELS", "SYSTEM", "Start MiTSUMi", "Manage Models")) and "ai-nike" not in r.stdout.split("PLAY")[-1], r.stdout)
check("v3 sections+entries", all(x in r.stdout for x in ("MACHINE","Bedtime","dOctor","backUp My Scripts","Stop Everything","Fine-Tune")), r.stdout)
r, _ = run_menu("0\n", urls=UP)
check("up header: running model from API", "Running  Rocinante-12B-v1.1.Q5_K_M" in r.stdout and "Kobold up" in r.stdout, r.stdout)
check("up header: services + ollama", all(x in r.stdout for x in ("Tavern up", "Kokoro up", "Innkeeper up", "Ollama up")), r.stdout)
check("mismatch line", "Picked is not running - 4 loads it." in r.stdout, r.stdout)
r, _ = run_menu("0\n", state="Rocinante-12B-v1.1.Q5_K_M.gguf", urls=UP)
check("matched: no mismatch, ST tip", "Picked is not running" not in r.stdout and "SillyTavern context should match" in r.stdout, r.stdout)
KOBOLD_NAME[0] = ""
r, _ = run_menu("0\n", urls={"AI_KOBOLD_URL": KOBOLD_UP})
check("Kobold up, model unreadable", "model unreadable" in r.stdout, r.stdout)
KOBOLD_NAME[0] = "koboldcpp/Rocinante-12B-v1.1.Q5_K_M"
r, _ = run_menu("0\n", state=None)
check("no picked", "(none - 3 picks one)" in r.stdout, r.stdout)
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
r, _ = run_menu("3\n")
check("EOF in picker exits clean", r.returncode == 0, r.stderr)
r, _ = run_menu("11\n")
check("EOF in submenu exits clean", r.returncode == 0, r.stderr)
r, _ = run_menu("", args=("--bogus",))
check("bad arg refused", r.returncode != 0 and "usage:" in r.stderr, r.stderr)

# dispatch
for name, inp, want, urls in [
    ("1 ai-nike", "1\n\n0\n", [["ai-nike"]], None),
    ("4 ai-load", "4\n\n0\n", [["ai-load"]], None),
    ("7 ai-makecard", "7\n\n0\n", [["ai-makecard"]], None),
    ("5/4 ai-models", "5\n4\n\nb\n0\n", [["ai-models"]], None),
    ("12 ai-gpu", "12\n\n0\n", [["ai-gpu"]], None),
    ("5/2/1 import scan", "5\n2\n1\n\nb\n0\n", [["ai-import", "--scan"]], None),
    ("5/2/2 import", "5\n2\n2\ny\n\nb\n0\n", [["ai-import"]], None),
    ("5/2/3 import missing", "5\n2\n3\n\nb\n0\n", [["ai-import", "--missing"]], None),
    ("2 ai-bedtime", "2\n\n0\n", [["ai-bedtime"]], None),
    ("8 innkeeper down dispatches", "8\n\n0\n", [["ai-innkeeper"]], None),
    ("g ai-prompt", "g\n\n0\n", [["ai-prompt"]], None),
    ("G ai-prompt uppercase", "G\n\n0\n", [["ai-prompt"]], None),
]:
    r, calls = run_menu(inp, urls=urls)
    check("dispatch " + name, calls == want, "%r %s" % (calls, r.stdout))
r, calls = run_menu("8\n\n0\n", urls={"AI_INNKEEPER_URL": INN_UP})
check("innkeeper up: no second start", calls == [] and "already up" in r.stdout, r.stdout)
r, calls = run_menu("13\nb\n0\n")
check("services list probed", "Kokoro" in r.stdout and "8880 down" in r.stdout, r.stdout)
r, calls = run_menu("4\n\n0\n", state="Rocinante-12B-v1.1.Q5_K_M.gguf", urls=UP)
check("load reminder + plain URL", "Set SillyTavern context to 24576" in r.stdout and TAVERN_UP in r.stdout, r.stdout)
r, _ = run_menu("5\n1\n\nb\n0\n")
check("guide cheat sheet", "Which Model for What" in r.stdout and "MODEL-GUIDE.md" in r.stdout and "not benchmarks" in r.stdout, r.stdout)
r, calls = run_menu("g\n\n0\n", extra={"AI_PROMPT_BIN": "/nonexistent/ai-prompt"})
check("prompt missing: plain fix, no dispatch, no crash",
      calls == [] and r.returncode == 0
      and "ai-prompt is not installed yet" in r.stdout
      and "install.sh" in r.stdout, r.stdout + r.stderr)
r, calls = run_menu("/prompt\n1\n\n0\n")
check("palette finds + runs Prompt", calls == [["ai-prompt"]],
      repr(calls) + r.stdout)

# quick card
story = os.path.join(TMP, "story.txt"); open(story, "w").write("x")
r, calls = run_menu("6\n%s\nWren\n\n\n0\n" % story)
check("quick card quiet+char", calls == [["ai-forge", "--char", "Wren", story]], repr(calls))
r, calls = run_menu("6\n%s\n\ny\n\n0\n" % story)
check("quick card verbose auto", calls == [["ai-forge-v", story]], repr(calls))
r, calls = run_menu("6\n/nope/story.txt\n\n0\n")
check("quick card missing file: no dispatch", calls == [] and "No such file" in r.stdout, r.stdout)
r, calls = run_menu("6\n\n\n0\n")
check("quick card blank cancels", calls == [], repr(calls))

# stop confirmation
r, calls = run_menu("16\n\n\n0\n")
check("stop default no + docker gap named", calls == [] and "docker" in r.stdout and "Kept running" in r.stdout, r.stdout)
r, calls = run_menu("16\ny\n\n0\n")
check("stop confirmed", calls == [["ai-stop"]], repr(calls))

# picker: categories rp4 chat1 instruct1 thinking1 small3 forge2 untagged2, Everything=8
r, _ = run_menu("3\n0\n\n0\n")
check("picker category counts", all(x in r.stdout for x in ("RP / Story", "(4)", "Small / Fast", "(3)", "Untagged", "(2)", "Everything", "(10)")), r.stdout)
r, calls = run_menu("3\n1\n3\nn\n\n0\n")  # RP rows in model order: Stheno,Rocinante,Fallen,unholy? list order preserved
check("picker writes state", open(STATE).read().strip() in
      ("rp/Fallen-Gemma3-4B-v1.Q4_K_M.gguf",), open(STATE).read() + r.stdout)
check("pick without load: no dispatch", calls == [], repr(calls))
r, calls = run_menu("3\n/rocinante\n1\ny\n\n0\n")
check("search+pick+load now", open(STATE).read().strip() == "Rocinante-12B-v1.1.Q5_K_M.gguf" and calls == [["ai-load"]], repr(calls) + r.stdout)
r, _ = run_menu("3\n/castor\n0\n0\n\n0\n")
check("multi-quant visible, rec+untested marked", "Q6_K" in r.stdout and "Q8_0" in r.stdout and "rec quant" in r.stdout and "untested arch" in r.stdout, r.stdout)
r, _ = run_menu("3\n7\n0\n0\n\n0\n")
check("untagged incl. new download", "NewDownload-9B" in r.stdout and "ggml-model" in r.stdout, r.stdout)
r, _ = run_menu("3\n/zzzz\n0\n\n0\n")
check("search no matches", "No matches." in r.stdout and r.returncode == 0, r.stdout)
r, _ = run_menu("3\n8\n0\n0\n\n0\n")
check("everything lists all 10", all(m["name"][:18] in r.stdout for m in MODELS), r.stdout)
r, _ = run_menu("3\n1\n99\n0\n0\n\n0\n")
check("picker invalid number safe", r.returncode == 0 and "?" in r.stdout, r.stdout)
r, calls = run_menu("5\n3\n/qwen3-14b\n1\n\nb\n0\n")
check("check a model = ai-load --plan, state untouched",
      calls == [["ai-load", "--plan", "qwen3-14b-abliterated-Q4_K_M.gguf"]]
      and open(STATE).read().strip() == "unholy-v2-13b.Q4_K_M.gguf", repr(calls))

# 80 columns
r, _ = run_menu("0\n", extra={"COLUMNS": "80"})
long_lines = [l for l in r.stdout.splitlines() if len(l) > 80]
check("80-col menu fits", not long_lines, repr(long_lines))

# pty: color, OSC8, NO_COLOR, --plain
def run_pty(extra=None, args=(), inp=b"0\n", size=(190, 46)):
    open(STATE, "w").write("unholy-v2-13b.Q4_K_M.gguf\n")
    open(LOG, "w").close()
    env = dict(os.environ)
    env.update({"PATH": BIN + os.pathsep + "/usr/bin:/bin", "FAKE_LOG": LOG, "FAKE_TLOG": TLOG, "AI_HOME": FAKEHOME,
                "FAKE_MODELS": MODELS_FILE, "AI_STATE_FILE": STATE,
                "AI_TAGS_FILE": os.path.join(HERE, "tags.json"),
                "AI_LOAD_BIN": os.path.join(BIN, "ai-load"),
                "AI_NVIDIA_SMI": os.path.join(BIN, "nvidia-smi"),
                "TERM": "xterm-256color", "COLUMNS": "116",
                "AI_KOBOLD_URL": DOWN, "AI_TAVERN_URL": TAVERN_UP,
                "AI_KOKORO_URL": DOWN, "AI_INNKEEPER_URL": DOWN,
                "AI_OLLAMA_URL": DOWN, "AI_DISPLAY_FILE": DISPLAY_FILE,
                "AI_DOCTOR_FILE": DOCTOR_FILE, "AI_SERVICE_WAIT": "0.3",
                "AI_PROBE_TIMEOUT": "0.3"})
    env.pop("NO_COLOR", None)
    env.pop("WAYLAND_DISPLAY", None); env.pop("DISPLAY", None)
    if os.path.exists(DISPLAY_FILE) and not (extra and extra.get("_keep_display")):
        os.remove(DISPLAY_FILE)
    if extra: extra = {k: v for k, v in extra.items() if not k.startswith("_")}
    env.update(extra or {})
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", size[1], size[0], 0, 0))
    p = subprocess.Popen([sys.executable, MENU] + list(args), stdin=slave,
                         stdout=slave, stderr=slave, env=env, close_fds=True)
    os.close(slave)
    os.write(master, inp)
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
check("pty ANSI palette", "\033[1;96m" in out and "\033[1;97m" in out and "38;5;198" in out, repr(out[:300]))
check("pty teal keys + solid white labels, no magenta keys",
      "\033[1;96m" in out and "\033[1;97m" in out
      and "\033[1;95m" not in out
      and ("Prompt" in out or "rompt" in out), repr(out[:600]))
check("pty graffiti hero+bars", "▀" in out and "▄" in out and "PLAY" in __import__("re").sub(r"\033\[[0-9;]*m", "", out) and "38;5;141" in out and "MiTSUMi // krad" in out and "38;5;55" in out and "38;5;159" in out, repr(out[:400]))
check("pty OSC8 link for up Tavern only", ("\033]8;;" + TAVERN_UP) in out and out.count("\033]8;;http") == 1, repr(out))
import re as _re
check("pty background only in logo cells, no blink",
      not _re.search(r"\033\[(?:5|4[0-7]|49|10[0-7])m", out)
      and all("▀" in seg for seg in _re.findall(r"\033\[[0-9;]*48;5;[0-9]+m.", out)),
      repr(out[:300]))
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

# ---------------- v3 utilities (everything mocked) ----------------
import tarfile as _tarfile, time as _time
def _mk(path, data="x"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f: f.write(data if isinstance(data, bytes) else data.encode())
    return path
_mk(os.path.join(FAKEHOME,"ai/models/a.gguf"), b"SAME"*1000)
_mk(os.path.join(FAKEHOME,"ai/models/sub/b.gguf"), b"SAME"*1000)
os.link(os.path.join(FAKEHOME,"ai/models/a.gguf"), os.path.join(FAKEHOME,"ai/models/c-hardlink.gguf"))
_mk(os.path.join(FAKEHOME,"ai/models/d.gguf"), b"DIFF"*1000)
_mk(os.path.join(FAKEHOME,".cache/huggingface/blob"), b"h"*5000)
_mk(os.path.join(FAKEHOME,"bigfolder/f"), b"b"*9000)
_mk(os.path.join(FAKEHOME,".local/bin/ai-foo"), "#!/bin/bash\n")
_mk(os.path.join(FAKEHOME,".local/bin/ai-token-helper"), "SECRET")
_mk(os.path.join(FAKEHOME,".config/ai-model/tags.json"), "{}")
_mk(os.path.join(FAKEHOME,".config/ai-model/hf-token.txt"), "SECRET")
_mk(os.path.join(FAKEHOME,".ssh/id_ed25519"), "SECRET")
_mk(os.path.join(FAKEHOME,".config/selekta-desktop-backup-20261214-1200/undo.sh"),
    "#!/bin/bash\ntouch \"$AI_HOME/undone\"\n")
MISSING = "/nonexistent-tool-xyz"
def machine(n, rest="", **kw): return run_menu("11\n%d\n%s\nb\n0\n" % (n, rest), **kw)
def system(n, rest="", **kw): return run_menu("14\n%d\n%s\nb\n0\n" % (n, rest), **kw)

r,_ = run_menu("10\n\n0\n", urls=UP)
check("doctor pasteable all fields", all(x in r.stdout for x in (
  "MiTSUMi Doctor (read-only)","Rocinante-12B","KoboldCpp","5001","48912",
  "VRAM:","130 W","55 C","charge 100%","load 29%","America/Chicago",
  "bluez_sink.headset","MUTED","28%","end Doctor")), r.stdout[-1500:])
check("doctor plain no escapes", "\033" not in r.stdout)
r,_ = run_menu("10\n\n0\n", extra={"AI_PACTL":MISSING,"AI_WPCTL":MISSING,"AI_UPSC":MISSING,"AI_NVIDIA_SMI":MISSING})
check("doctor missing tools n/a", r.returncode==0 and r.stdout.count("n/a")>=4, r.stdout[-1000:])
r,_ = run_menu("9\n\n0\n")
check("fine-tune status only, no invented dataset", "status only" in r.stdout and "not stated" in r.stdout and "Llama-3.2-3B" in r.stdout and "present" in r.stdout, r.stdout[-800:])

r,_ = machine(1, "1\n\n")
check("sound reads muted sink first, confirm-no", "MUTED" in r.stdout and "28%" in r.stdout and not tool_has("set-sink-mute"), r.stdout[-800:])
r,_ = machine(1, "1\ny\n")
check("sound unmute confirmed", tool_has("pactl","set-sink-mute"))
r,_ = machine(1, "2\ny\n")
check("sound pipewire restart confirmed, EasyEffects untouched", tool_has("systemctl","pipewire") and not tool_has("EasyEffects"))
r,_ = machine(1, "", extra={"AI_PACTL":MISSING,"AI_WPCTL":MISSING})
check("sound missing tools n/a", "n/a" in r.stdout and r.returncode==0)
r,_ = machine(1, "b\n", extra={"AI_PACTL":MISSING})
check("sound wpctl fallback", "wpctl" in r.stdout, r.stdout[-600:])

r,_ = machine(3, "2\n\n\nb\n")
check("gpu cap confirm-no", "130 W" in r.stdout and not tool_has("-pl"), r.stdout[-800:])
r,_ = machine(3, "2\ny\n\nb\n")
check("gpu cap 130 via sudo, volatile noted", tool_has("sudo","-pl","130") and "resets on reboot" in r.stdout, repr(tool_calls()))
r,_ = machine(3, "4\n999\n\nb\n")
check("gpu cap insane refused", "nothing changed" in r.stdout and not tool_has("-pl"))
_hog = subprocess.Popen([sys.executable,"-c","import time;time.sleep(60)"])
r,_ = machine(3, "1\n\n\nb\n", extra={"FAKE_APPS":"%d, hog.exe, 10020"%_hog.pid})
check("free card confirm-no keeps process", _hog.poll() is None and "hog.exe" in r.stdout)
r,_ = machine(3, "1\ny\n\nb\n", extra={"FAKE_APPS":"%d, hog.exe, 10020"%_hog.pid})
check("free card TERM + VRAM verify", _hog.wait(timeout=5) is not None and "VRAM now" in r.stdout, r.stdout[-700:])
_stub = subprocess.Popen([sys.executable,"-c","import signal,time;signal.signal(signal.SIGTERM,signal.SIG_IGN);time.sleep(60)"])
_time.sleep(0.3)
r,_ = machine(3, "1\ny\n\n\nb\n", extra={"FAKE_APPS":"%d, stub.exe, 9000"%_stub.pid})
check("free card KILL needs second confirm (no)", _stub.poll() is None and "still alive after TERM" in r.stdout, r.stdout[-700:])
r,_ = machine(3, "1\ny\ny\n\nb\n", extra={"FAKE_APPS":"%d, stub.exe, 9000"%_stub.pid})
check("free card KILL on second yes", _stub.wait(timeout=5) is not None)

r,_ = machine(4, "\n")
check("ups read, confirm-no", "charge 100%" in r.stdout and not tool_has("nut-server"), r.stdout[-600:])
r,_ = machine(4, "y\n")
check("ups NUT restart confirmed", tool_has("sudo","nut-driver@cyberpower.service","nut-server.service"))
r,_ = machine(4, "\n", extra={"FAKE_UPS":"down"})
check("ups down graceful", "NUT may be stopped" in r.stdout)
_slow = os.path.join(BIN,"slow-tool"); open(_slow,"w").write("#!/bin/sh\nsleep 10\n"); os.chmod(_slow,0o755)
_t0=_time.time(); r,_ = machine(4, "\n", extra={"AI_UPSC":_slow})
check("tool timeout never hangs", r.returncode==0 and _time.time()-_t0 < 9, str(_time.time()-_t0))

r,_ = machine(5, "")
check("displays actual read", "Samsung C27F390" in r.stdout and "HDMI-A-2" in r.stdout)
r,_ = machine(5, "", extra={"AI_KSCREEN":MISSING})
check("displays missing n/a", "n/a" in r.stdout)
r,_ = machine(9, "")
check("network local/DNS/egress wanted", all(x in r.stdout for x in ("Local IP:","DNS:","Los Angeles","California egress is wanted")), r.stdout[-700:])
r,_ = machine(10, "\n")
check("speed confirm-no", not tool_has("curl"))
r,_ = machine(10, "y\n")
check("speed curl approximate", "~100.0 Mbit/s" in r.stdout and "approximate" in r.stdout, r.stdout[-600:])

r,_ = run_menu("5\n7\n\nb\n0\n")
check("disk hogs report only", "deletes nothing" in r.stdout and "HF cache" in r.stdout and "bigfolder" in r.stdout and os.path.exists(os.path.join(FAKEHOME,"ai/models/a.gguf")), r.stdout[-800:])
r,_ = run_menu("5\n8\n\nb\n0\n")
check("dupes inode-aware report only", "1 duplicate set" in r.stdout and "hardlinked" in r.stdout and "Nothing changed" in r.stdout and os.path.exists(os.path.join(FAKEHOME,"ai/models/sub/b.gguf")), r.stdout[-900:])
r,_ = run_menu("5\n9\n\nb\n0\n")
check("benchmark kobold down plain", "Kobold is down" in r.stdout)
r,_ = run_menu("5\n9\n\n\nb\n0\n", urls={"AI_KOBOLD_URL":KOBOLD_UP})
check("benchmark confirm-no, no log", not os.path.exists(os.path.join(TMP,"benchmarks.log")))
r,_ = run_menu("5\n9\ny\n\nb\n0\n", urls={"AI_KOBOLD_URL":KOBOLD_UP})
check("benchmark logs tok/s", "tok/s" in r.stdout and json.loads(open(os.path.join(TMP,"benchmarks.log")).read())["tokens"]==64, r.stdout[-600:])
r,_ = run_menu("5\n9\n\n\nb\n0\n", urls={"AI_KOBOLD_URL":KOBOLD_UP})
check("benchmark history shown", "History" in r.stdout)

r,_ = machine(2, "\n")
check("bluetooth read-only, no cycling, mic no", "Headset" in r.stdout and "Battery" in r.stdout and "No profile cycling" in r.stdout and not tool_has("parecord"), r.stdout[-800:])
r,_ = machine(2, "y\n")
check("mic 3s record+playback on yes", tool_has("parecord") and tool_has("paplay"))
r,_ = machine(2, "\n", extra={"AI_BLUETOOTHCTL":MISSING})
check("bluetooth missing n/a", "Bluetooth: n/a" in r.stdout)

r,_ = machine(7, "1\n\n\nb\n")
check("plasma restart confirm-no", not tool_has("plasma-plasmashell"))
r,_ = machine(7, "1\ny\n\nb\n")
check("plasma restart yes", tool_has("systemctl","plasma-plasmashell.service"))
r,_ = machine(7, "2\n1\n\n\nb\n")
check("desktop restore confirm-no", not os.path.exists(os.path.join(FAKEHOME,"undone")))
r,_ = machine(7, "2\n1\ny\n\nb\n")
check("desktop restore picked undo.sh", os.path.exists(os.path.join(FAKEHOME,"undone")), r.stdout[-600:])
_empty=os.path.join(TMP,"emptyhome"); os.makedirs(_empty, exist_ok=True)
r,_ = machine(7, "2\n\nb\n", extra={"AI_HOME":_empty})
check("desktop restore none, no guess", "Nothing guessed" in r.stdout)
r,_ = machine(7, "3\ny\n\nb\n")
check("timezone fix via sudo timedatectl", tool_has("sudo","set-timezone","America/Los_Angeles"))
r,_ = machine(7, "3\n\nb\n", extra={"FAKE_TZ":"America/Los_Angeles"})
check("timezone already right", "Already America/Los_Angeles" in r.stdout and not tool_has("set-timezone"))

r,_ = machine(8, "\n")
check("dont-sleep confirm-no", "Keep-awake: off" in r.stdout and not os.path.exists(os.path.join(TMP,"inhibit.pid")))
r,_ = machine(8, "y\n")
_pid=int(open(os.path.join(TMP,"inhibit.pid")).read()) if os.path.exists(os.path.join(TMP,"inhibit.pid")) else -1
check("dont-sleep on, sleep-only", _pid>0 and os.path.exists("/proc/%d"%_pid) and "screens can still" in r.stdout, r.stdout[-600:])
r,_ = machine(8, "y\n")
check("dont-sleep off releases, no orphan", not os.path.exists("/proc/%d"%_pid) and not os.path.exists(os.path.join(TMP,"inhibit.pid")), r.stdout[-600:])

r,_ = machine(6, "1\n\n")
check("night confirm-no + DND honest", "Do Not Disturb" in r.stdout and not tool_has("brightness.30"))
r,_ = machine(6, "1\ny\n")
check("night dim records prior", tool_has("brightness.30") and json.load(open(os.path.join(TMP,"night.json")))["HDMI-A-3"]==80)
r,_ = machine(6, "2\ny\n")
check("night undo restores", tool_has("brightness.80") and not os.path.exists(os.path.join(TMP,"night.json")))
r,_ = machine(6, "", extra={"FAKE_BRIGHT":"none"})
check("night unsupported changes nothing", "does not report" in r.stdout and not tool_has("brightness.30"))
r,_ = machine(11, "\n")
check("disk health sudo confirm-no", not tool_has("smartctl"))
r,_ = machine(11, "y\n")
check("disk health internal+hub", "/dev/nvme0" in r.stdout and "/dev/sda" in r.stdout and "PASSED" in r.stdout, r.stdout[-700:])
r,_ = machine(11, "", extra={"AI_SMARTCTL":MISSING})
check("disk health missing n/a", "n/a" in r.stdout)

r,_ = system(1, "")
check("port map owners", "5001" in r.stdout and "koboldcpp pid 4242" in r.stdout and "no listener" in r.stdout, r.stdout[-700:])
r,_ = system(1, "", extra={"AI_SS":MISSING})
check("port map ss missing probes", "n/a" in r.stdout and "probed" in r.stdout)
r,_ = system(2, "")
check("updates check only, apply left out", "Check only" in r.stdout and "Flatpak updates waiting: 1" in r.stdout and not tool_has("upgrade") and not tool_has("update","-y"), r.stdout[-800:])
r,_ = system(3, "\n")
check("snapshot list, pin no, rollback out", "booted" in r.stdout and "Rollback itself is left out" in r.stdout and not tool_has("pin","0"), r.stdout[-700:])
r,_ = system(3, "y\n")
check("snapshot pin booted confirmed", tool_has("sudo","rpm-ostree","pin","0"))
r,_ = system(3, "", extra={"AI_RPM_OSTREE":MISSING})
check("snapshot missing n/a", "n/a" in r.stdout)
r,_ = system(4, "")
check("logs bounded errors", "something broke" in r.stdout)
r,_ = system(5, "")
check("what crashed plain words", "1 OOM" in r.stdout and "1 segfault" in r.stdout, r.stdout[-600:])
r,_ = system(6, "\n")
check("containers list, prune no, volumes never", "old-box" in r.stdout and "Volumes are never" in r.stdout and not any(c[:2]==["podman","rm"] for c in tool_calls()))
r,_ = system(6, "y\n")
check("containers rm stopped only", tool_has("podman","rm","bbb222") and not tool_has("volume") and not tool_has("rm","aaa111"), repr(tool_calls()))
r,_ = system(6, "", extra={"AI_PODMAN":MISSING})
check("containers missing n/a", "n/a" in r.stdout)

r,_ = run_menu("15\n\n\n0\n")
check("backup confirm-no", not os.path.isdir(os.path.join(FAKEHOME,"ai/backups")))
r,_ = run_menu("15\ny\n\n0\n")
_tars=[os.path.join(FAKEHOME,"ai/backups",n) for n in os.listdir(os.path.join(FAKEHOME,"ai/backups"))]
_names=_tarfile.open(_tars[0]).getnames() if _tars else []
check("backup tarball excludes secrets/ssh", ".local/bin/ai-foo" in _names and not any("token" in n or ".ssh" in n for n in _names), repr(_names))

r,_ = run_menu("13\n3\n1\n\n\nb\n0\n")
check("service start confirm-no", not tool_has("podman","start"))
r,calls = run_menu("13\n3\n1\ny\n\nb\n0\n")
check("kokoro directed podman not toggle, verified", tool_has("podman","start","kokoro-tts") and calls==[] and "probed down" in r.stdout, r.stdout[-700:])
r,_ = run_menu("13\n1\n2\ny\n\nb\n0\n")
check("kobold stop pkill + probe", tool_has("pkill","koboldcpp") and "after stop" in r.stdout)
r,_ = run_menu("13\n4\ny\n\nb\n0\n")
check("ollama unload only, no invented launcher", tool_has("ollama","stop","llama-x") and "will not invent" in r.stdout, r.stdout[-700:])
r,_ = run_menu("13\n2\n1\n\nb\n0\n", urls={"AI_TAVERN_URL":TAVERN_UP})
check("service already up no second start", "already up" in r.stdout)
r,calls = run_menu("16\ny\ny\n\n0\n", urls={"AI_KOKORO_URL":KOKORO_UP})
check("stop everything reports survivor + podman fix", "STILL UP" in r.stdout and tool_has("podman","stop","kokoro-tts"), r.stdout[-800:])
r,_ = run_menu("11\nzz\nq\n0\n")
check("submenu invalid + q back", r.returncode==0 and "?" in r.stdout)
r,_ = run_menu("11\n")
check("EOF in machine submenu clean", r.returncode==0, r.stderr)
r,_ = run_menu("0\n", extra={"COLUMNS":"60"})
check("narrow v3 menu renders", "dOctor" in r.stdout and "Stop Everything" in r.stdout)

# install.sh into a fake home: .old backup, user tags never clobbered
_ih=os.path.join(TMP,"installhome")
_mk(os.path.join(_ih,".local/bin/ai-menu"), "OLD MENU")
_mk(os.path.join(_ih,".config/ai-model/tags.json"), '{"mine": true}')
_env=dict(os.environ); _env["HOME"]=_ih
_ir=subprocess.run(["bash", os.path.join(HERE,"install.sh")], capture_output=True, text=True, env=_env, timeout=20)
check("install .old + tags preserved + executable",
      _ir.returncode==0 and open(os.path.join(_ih,".local/bin/ai-menu.old")).read()=="OLD MENU"
      and open(os.path.join(_ih,".config/ai-model/tags.json")).read()=='{"mine": true}'
      and os.access(os.path.join(_ih,".local/bin/ai-menu"), os.X_OK)
      and os.path.exists(os.path.join(_ih,".config/ai-model/MODEL-GUIDE.md")), _ir.stdout+_ir.stderr)



# ---------------- adaptive display + pop-out ----------------
import importlib.machinery, importlib.util, stat as _stat
_loader = importlib.machinery.SourceFileLoader("ai_menu_mod", MENU)
_spec = importlib.util.spec_from_loader("ai_menu_mod", _loader)
mod = importlib.util.module_from_spec(_spec); _loader.exec_module(mod)
mod.ST.on = True; mod.STATE = STATE; mod.DISPLAY_FILE = DISPLAY_FILE
mod.DOCTOR_FILE = DOCTOR_FILE; mod.TAGS_FILE = os.path.join(HERE, "tags.json")
open(STATE, "w").write("unholy-v2-13b.Q4_K_M.gguf\n")
def _status(running="Rocinante-12B-v1.1.Q5_K_M"):
    return {"kobold": (True, running), "tavern": True, "kokoro": True,
            "innkeeper": False, "ollama": True, "vram": (11574, 12288, 337),
            "hog": None}
for _cols, _rows in [(190,46),(160,42),(120,36),(100,30),(80,24),(60,20),(36,10)]:
    mod.DISPLAY_MODE = "auto"; mod.NO_BANNER = False
    _lines, _meta = mod.main_screen(_status(), MODELS, "a tip", _cols, _rows)
    _frame = mod.fitted_frame(_lines, " " * _meta["margin"] + "> ", "", _cols, _rows)
    check("fitted main exact %dx%d (%s)" % (_cols, _rows, _meta["layout"]),
          len(_frame) == _rows and max(mod.visible_width(x) for x in _frame) <= _cols - 1
          and _frame[-1].strip() == ">", repr((_meta, [mod.visible_width(x) for x in _frame])))
_lines, _meta = mod.main_screen(_status(), MODELS, "tip", 190, 46)
check("screenshot-like: graffiti hero, two menu columns",
      _meta["layout"] == "hero-two" and _meta["logo"] == "xl"
      and "▀" in "\n".join(_lines) and "MiTSUMi // krad" in "\n".join(_lines))
check("layout breakpoints", [
    mod.main_screen(_status(), MODELS, "t", c, r)[1]["layout"]
    for c, r in [(160,42),(100,30),(80,24)]] == ["hero-two", "compact-two", "paged"])
_a, _ = mod.main_screen(_status(), MODELS, "t", 120, 36)
_b, _ = mod.main_screen(_status("unholy-v2-13b.Q4_K_M"), MODELS, "t", 120, 36)
check("warning slot reserved, menu does not jump",
      [i for i,x in enumerate(_a) if "PLAY" in x] == [i for i,x in enumerate(_b) if "PLAY" in x]
      and "Picked is not running" in "\n".join(_a))

# --- graffiti hero / rebalanced layout: deep checks -----------------------
_cock = {"cap": 130.0, "temp": 52.0,
         "ups": "charge 100%, load 29%, runtime 15 min, status OL",
         "disk": "585 GiB free / 1861", "picked": "unholy-v2-13b.Q4_K_M",
         "running": "Rocinante-12B-v1.1.Q5_K_M", "mode": "none",
         "clock": "Tue 13:16:46", "keep_awake": False}
def _plain_lines(frame):
    return [mod._ESC_RE.sub("", x) for x in frame]
check("logo tiers by rows/columns",
      [mod.logo_tier(c, r)[0] for c, r in
       [(190,55),(188,50),(160,42),(120,36),(100,30),(80,24)]]
      == ["xl", "xl", "large", "medium", "classic", "classic"])
for _cols, _rows in [(188,50),(190,55),(190,46),(160,42),(150,40),(150,35),
                     (140,38),(120,36),(112,36)]:
    mod.DISPLAY_MODE = "auto"; mod.NO_BANNER = False; mod.ST.on = True
    _lines, _meta = mod.main_screen(
        _status(), MODELS, "a tip", _cols, _rows,
        cockpit=_cock if _cols >= 150 else None)
    _frame = mod.fitted_frame(_lines, " " * _meta["margin"] + "> ", "",
                              _cols, _rows)
    _pl = _plain_lines(_frame); _text = "\n".join(_pl)
    _art = [x for x in _pl if any(c in x for c in "▀▄█")]
    _lo = min(len(x) - len(x.lstrip()) for x in _art)
    _hi = max(len(x.rstrip()) for x in _art)
    _gaps, _run = [], 0
    for x in _pl[:-2]:
        _run = _run + 1 if not x.strip() else 0; _gaps.append(_run)
    check("hero exact+centred+full %dx%d (%s)" % (_cols, _rows, _meta["layout"]),
          len(_frame) == _rows and _meta["pages"] == 1
          and max(mod.visible_width(x) for x in _frame) <= _cols - 1
          and _frame[-1].strip() == ">"
          and abs((_lo + _hi) / 2 - _cols / 2) <= 3
          and max(_gaps) <= 5  # shorter menu, section breathing room
          and all(x in _text for x in ("Start MiTSUMi", "dOctor",
                                       "Stop Everything", "Quit"))
          and ("charge 100%" in _text and "load 29%" in _text
               and "runtime 15 min" in _text and "status OL" in _text
               and "loa..." not in _text if _cols >= 150 else True),
          repr((_meta, _lo, _hi, max(_gaps))))
check("UPS wrap never ellipsises",
      mod._wrap_value(_cock["ups"], 32)
      == ["charge 100%, load 29%,", "runtime 15 min, status OL"]
      and "".join(mod._wrap_value("x" * 50, 12)) == "x" * 50
      and mod._wrap_value("n/a", 32) == ["n/a"])
_grid = mod._logo_grid(160, 15)
check("logo face/shine/outline/shadow all drawn",
      {c for row in _grid for c in row if c} == {"F", "H", "D", "O", "S"}
      and len(_grid) == 30 and all(len(r) == 160 for r in _grid))
mod.ST.on = False
_lines, _meta = mod.main_screen(_status(), MODELS, "t", 190, 46,
                                cockpit=_cock)
check("plain never gets the graffiti hero",
      _meta["layout"] != "hero-two" and "\033" not in "\n".join(_lines)
      and "▀" not in "\n".join(_lines))
mod.ST.on = True
_att = mod.attract_screen(188, 50, {"running": "Rocinante"}, tick=3)
check("attract big logo exact frame",
      len(_att) == 50 and max(mod.visible_width(x) for x in _att) <= 187
      and "▀" in "\n".join(_att) and "any key wakes" in "\n".join(_att))
_sweep_ok = True
for _cols in range(24, 225, 8):
    for _rows in range(6, 62, 4):
        mod.DISPLAY_MODE = "full" if (_cols + _rows) % 16 == 0 else "auto"
        _lines, _meta = mod.main_screen(
            _status(), MODELS, "t", _cols, _rows,
            cockpit=_cock if _cols >= 150 else None)
        _frame = mod.fitted_frame(_lines, "> ", "12", _cols, _rows)
        _sweep_ok = _sweep_ok and len(_frame) == _rows and all(
            mod.visible_width(x) <= _cols - 1 for x in _frame)
mod.DISPLAY_MODE = "auto"
check("adversarial size sweep: exact rows, nothing wraps", _sweep_ok)
for _cols, _rows in [(60,20),(36,10)]:
    _seen, _page = "", 0
    while True:
        _lines, _meta = mod.main_screen(_status(), MODELS, "t", _cols, _rows, _page)
        _seen += "\n".join(_lines) + "\n"
        _page += 1
        if _page >= _meta["pages"]: break
    _plain_seen = _re.sub(r"\033\[[0-9;]*m", "", _seen)
    check("paged main every choice accessible %dx%d" % (_cols,_rows),
          all(x in _plain_seen for x in ("Start MiTSUMi","dOctor","Stop Everything","Quit","Prompt")), _seen)
_many = [model("m%02d.gguf" % i, 8192, 4) for i in range(60)]
_l1, _m1 = mod.model_list_screen(_many, "Everything", {}, None, None, 80, 24)
_l2, _m2 = mod.model_list_screen(_many, "Everything", {}, None, None, 80, 46)
check("model page size derived from rows", _m1["capacity"] < _m2["capacity"] and _m1["pages"] > _m2["pages"])
_seen = ""
for _page in range(_m1["pages"]):
    _seen += "\n".join(mod.model_list_screen(_many, "Everything", {}, None, None, 80, 24, _page)[0])
check("model paging stable global numbers", "m00" in _seen and "m59" in _seen and " 60" in _seen)
_lines, _meta = mod.submenu_screen("Machine", [("Sound","x",None)]*11, 60, 12)
check("submenu fitted+paged", len(mod.fitted_frame(_lines,"> ","",60,12)) == 12 and _meta["pages"] > 1)
check("ANSI/OSC8/wide clipping", mod.visible_width(mod.clip_visible("\033[1;36mabcdef\033[0m", 3)) == 3
      and mod.visible_width("██") == 2 and mod.visible_width("中文") == 4)
mod.DISPLAY_MODE, mod.OUTPUT_MODE = "classic", "inline"
check("prefs save/load", mod.save_display_prefs() and mod.load_display_prefs() == ("classic","inline")
      and _stat.S_IMODE(os.stat(DISPLAY_FILE).st_mode) == 0o600)
_d = mod._private_tempdir(); _j = os.path.join(_d, "request.json")
mod._write_private_json(_j, {"mode":"pick"})
check("popout temp privacy", _stat.S_IMODE(os.stat(_d).st_mode) == 0o700
      and _stat.S_IMODE(os.stat(_j).st_mode) == 0o600)
import shutil as _shutil; _shutil.rmtree(_d)
check("konsole argv, no shell", mod.popout_argv(["--child-report","doctor","/tmp/x/started"],
      ("konsole","/usr/bin/konsole"))[:3] == ["/usr/bin/konsole","--separate","-e"])
mod.CHILD_MODE = True
check("child never recurses", not mod.should_popout())
mod.CHILD_MODE = False
os.environ["AI_POPOUT_TERMINAL"] = "/nonexistent-konsole-xyz"
check("missing popout terminal detected", mod.find_popout_terminal() is None)
del os.environ["AI_POPOUT_TERMINAL"]

# fake Konsole: exec child, fail before child, close after start, or crash
_kon = os.path.join(BIN, "konsole")
open(_kon, "w").write('''#!/usr/bin/env python3
import json, os, sys
with open(os.environ["FAKE_TLOG"], "a") as f: f.write(json.dumps(["konsole"]+sys.argv[1:])+"\\n")
mode = os.environ.get("FAKE_TERM_MODE", "exec")
if mode == "fail": sys.exit(3)
if mode in ("close", "crash"):
    open(sys.argv[-1], "w").write("started\\n"); sys.exit(0 if mode == "close" else 4)
i = sys.argv.index("-e"); os.execvp(sys.argv[i+1], sys.argv[i+1:])
'''); os.chmod(_kon, 0o755)
POP = {"WAYLAND_DISPLAY":"wayland-test", "AI_POPOUT_TERMINAL":_kon}

out = run_pty(args=("--classic",))
check("classic pty no alternate screen", "\033[?1049h" not in out and "dOctor" in _re.sub(r"\033\[[0-9;]*m", "", out))
out = run_pty(args=("--full",), size=(60,20))
check("full small alternate+paged", "\033[?1049h" in out and "page 1/" in out and "\033[?1049l" in out)
out = run_pty(size=(80,24))
check("auto small compact fitted", "\033[?1049h" in out and "██████████" not in out)
r,_ = run_menu("0\n", args=("--full","--popout"), extra=dict(POP))
check("non-tty full/popout still plain classic", "\033" not in r.stdout and r.returncode == 0)
json.dump({"display":"classic","output":"inline"}, open(DISPLAY_FILE,"w"))
out = run_pty({"_keep_display":"1"}, args=("--full","--inline"), size=(80,24))
check("CLI override one-run, prefs untouched", "\033[?1049h" in out
      and json.load(open(DISPLAY_FILE)) == {"display":"classic","output":"inline"})
out = run_pty(inp=b"d\n6\nb\n0\n")
check("in-app d saves output", json.load(open(DISPLAY_FILE))["output"] == "inline", out[-500:])
out = run_pty(inp=b"d\n3\nb\n0\n")
check("in-app d classic leaves alt", json.load(open(DISPLAY_FILE))["display"] == "classic"
      and "\033[?1049l" in out)
out = run_pty(inp=b"16\n\n0\n")
check("action leaves alt before external output",
      "\033[?1049l" in out and out.index("\033[?1049l") < out.index("FAKE ai-gpu"), repr(out[-700:]))

# pop-out reports / picker through fake Konsole
open(TLOG,"w").close()
out = run_pty(dict(POP), inp=b"14\nq\n0\n")
check("doctor popout q closes + last report saved", "MiTSUMi Doctor" in out
      and ("Saved: " + DOCTOR_FILE) in out and "end Doctor" in open(DOCTOR_FILE).read()
      and _stat.S_IMODE(os.stat(DOCTOR_FILE).st_mode) == 0o600 and tool_has("konsole","--separate"), out[-900:])
open(TLOG,"w").close()
out = run_pty(dict(POP, FAKE_TERM_MODE="fail"), inp=b"14\n\n0\n")
check("popout launch fail falls back inline once", "did not start" in out and "MiTSUMi Doctor" in out)
open(TLOG,"w").close()
out = run_pty(dict(POP), args=("--inline",), inp=b"14\n\n0\n")
check("--inline no terminal", not tool_has("konsole") and "MiTSUMi Doctor" in out)
open(TLOG,"w").close()
out = run_pty(dict(POP), args=("--classic",), inp=b"14\n\n0\n")
check("classic+auto output inline", not tool_has("konsole"))
open(TLOG,"w").close()
out = run_pty(dict(POP), args=("--classic","--popout"), inp=b"14\nq\n0\n")
check("classic+explicit popout", tool_has("konsole","--child-report","doctor"))
open(TLOG,"w").close()
out = run_pty(dict(POP), inp=b"18\n1\nq\nb\n0\n")
check("port map report pops out", tool_has("konsole","port-map") and "5001" in out, out[-700:])
open(TLOG,"w").close()
out = run_pty(dict(POP), inp=b"3\n/rocinante\n1\n\n\n0\n")
_kcalls = [c for c in tool_calls() if c[:1] == ["konsole"]]
check("picker popout selection continues inline, no recursion",
      open(STATE).read().strip() == "Rocinante-12B-v1.1.Q5_K_M.gguf" and len(_kcalls) == 1
      and "Active model" in out, out[-900:])
check("picker temp cleaned", _kcalls and not os.path.isdir(os.path.dirname(_kcalls[0][-1])))
out = run_pty(dict(POP), inp=b"3\nb\n0\n")
check("picker popout cancel", "no selection" in out and open(STATE).read().strip() == "unholy-v2-13b.Q4_K_M.gguf", out[-600:])
out = run_pty(dict(POP, FAKE_TERM_MODE="close"), inp=b"3\n0\n")
check("picker window closed = no selection", "no selection" in out)
out = run_pty(dict(POP, FAKE_TERM_MODE="crash"), inp=b"3\n0\n")
check("picker child crash = no selection", "no selection" in out)
out = run_pty(dict(POP, FAKE_TERM_MODE="fail"), inp=b"3\nb\n0\n")
check("picker launch fail falls back inline", "picking here" in out and "Pick a Model" in out)

# live resize: partial "1" survives, then "4" completes Doctor at new size
def _spawn_pty(size=(190,46)):
    open(STATE,"w").write("unholy-v2-13b.Q4_K_M.gguf\n")
    if os.path.exists(DISPLAY_FILE): os.remove(DISPLAY_FILE)
    env = dict(os.environ)
    env.update({"PATH":BIN+os.pathsep+"/usr/bin:/bin","FAKE_LOG":LOG,"FAKE_TLOG":TLOG,
      "AI_HOME":FAKEHOME,"FAKE_MODELS":MODELS_FILE,"AI_STATE_FILE":STATE,
      "AI_TAGS_FILE":os.path.join(HERE,"tags.json"),"AI_LOAD_BIN":os.path.join(BIN,"ai-load"),
      "AI_NVIDIA_SMI":os.path.join(BIN,"nvidia-smi"),"TERM":"xterm-256color",
      "AI_KOBOLD_URL":DOWN,"AI_TAVERN_URL":DOWN,"AI_KOKORO_URL":DOWN,
      "AI_INNKEEPER_URL":DOWN,"AI_OLLAMA_URL":DOWN,"AI_DISPLAY_FILE":DISPLAY_FILE,
      "AI_DOCTOR_FILE":DOCTOR_FILE,"AI_PROBE_TIMEOUT":"0.3"})
    env.pop("WAYLAND_DISPLAY",None); env.pop("DISPLAY",None); env.pop("NO_COLOR",None)
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH",size[1],size[0],0,0))
    proc = subprocess.Popen([sys.executable,MENU], stdin=slave, stdout=slave,
                            stderr=slave, env=env, close_fds=True)
    os.close(slave); return proc, master
def _drain(master, seconds=1.0):
    out, end = b"", time.time() + seconds
    while time.time() < end:
        if select.select([master],[],[],0.1)[0]:
            try: chunk = os.read(master, 65536)
            except OSError: break
            if not chunk: break
            out += chunk
    return out.decode("utf-8","replace")
open(TLOG,"w").close()
_proc, _master = _spawn_pty()
_first = _drain(_master, 2)
_probes = len(tool_calls())
os.write(_master, b"1"); _drain(_master, 0.3)
fcntl.ioctl(_master, termios.TIOCSWINSZ, struct.pack("HHHH",24,80,0,0))
os.kill(_proc.pid, signal.SIGWINCH)
_resized = _drain(_master, 1)
_probes_after_resize = len(tool_calls())
os.write(_master, b"4\n"); _after = _drain(_master, 2)
os.write(_master, b"\n0\n"); _drain(_master, 1)
_proc.wait(timeout=10); os.close(_master)
check("SIGWINCH redraws new size, partial input preserved",
      "page 1/" in _resized and "> 1" in _resized and "MiTSUMi Doctor" in _after
      and _probes_after_resize == _probes,
      repr((_resized[-500:], _after[-500:])))
_proc, _master = _spawn_pty(); _drain(_master, 2)
os.write(_master, b"\x03"); _out = _drain(_master, 1)
_proc.wait(timeout=10); os.close(_master)
check("Ctrl-C restores normal screen", _proc.returncode == 0 and "\033[?1049l" in _out)
_proc, _master = _spawn_pty(); _drain(_master, 2)
os.write(_master, b"\x04"); _out = _drain(_master, 1)
_proc.wait(timeout=10); os.close(_master)
check("Ctrl-D/EOF restores normal screen", _proc.returncode == 0 and "\033[?1049l" in _out)
_proc, _master = _spawn_pty(); _drain(_master, 2)
os.write(_master, b"19\x7f6\n"); _out = _drain(_master, 2)
os.write(_master, b"\n0\n"); _drain(_master, 1)
_proc.wait(timeout=10); os.close(_master)
check("fitted backspace edits input", "FAKE ai-gpu" in _out, repr(_out[-400:]))


# ---------------- completion smoke / integration / regression ----------------
# Inserted just before the final print/sys.exit.  This layer deliberately
# does not re-count the base suite's unit-style checks as new coverage: the
# main-number and submenu sweeps below are single-launch completion smokes
# (state carries between screens), and the rest exercises seams between
# layers -- palette/continue/modes/Doctor-fix/profiles/downloads/remote/
# black-box/restore/attract, neighbouring ai-load and ai-bedtime contracts,
# installer upgrades, corrupt/missing state, and fitted PTY behaviour.
# Everything is fake commands, loopback, or a temp home; no live network,
# services, sudo, downloads, or user config are touched.
import http.client as _int_http
import urllib.parse as _int_urlparse

_INT_COUNTS = {"smoke": 0, "integration": 0, "PTY": 0, "regression": 0}
def _int_check(category, name, ok, extra=""):
    _INT_COUNTS[category] += 1
    check("[%s] %s" % (category, name), bool(ok), str(extra))

# The base suite may leave the imported module in classic/inline/pop-out
# child state and pointing at the process's real home for paths it never
# used.  Reset every path/tool this layer can reach before calling mod.
os.environ.update({"FAKE_LOG": LOG, "FAKE_TLOG": TLOG,
                   "FAKE_MODELS": MODELS_FILE,
                   "AI_LOAD_BIN": os.path.join(BIN, "ai-load")})
def _int_reset_mod():
    mod.DISPLAY_MODE, mod.OUTPUT_MODE = "auto", "auto"
    mod.NO_BANNER, mod.CHILD_MODE, mod._alt_active = False, False, False
    mod.ST.on = True
    mod._models = None
    mod.STATE = STATE
    mod.TAGS_FILE = os.path.join(HERE, "tags.json")
    mod.GUIDE = os.path.join(HERE, "MODEL-GUIDE.md")
    mod.SMI = os.path.join(BIN, "nvidia-smi")
    for _attr, _name in (
            ("PACTL", "pactl"), ("WPCTL", "wpctl"), ("UPSC", "upsc"),
            ("KSCREEN", "kscreen-doctor"), ("SYSTEMCTL", "systemctl"),
            ("SUDO", "sudo"), ("PODMAN", "podman"),
            ("JOURNALCTL", "journalctl"), ("RPMOSTREE", "rpm-ostree"),
            ("FLATPAK", "flatpak"), ("PKILL", "pkill"), ("OLLAMA", "ollama"),
            ("TIMEDATECTL", "timedatectl"), ("SS", "ss"), ("CURL", "curl"),
            ("BLUETOOTHCTL", "bluetoothctl"), ("PARECORD", "parecord"),
            ("PAPLAY", "paplay"), ("SMARTCTL", "smartctl"),
            ("SYSTEMD_INHIBIT", "systemd-inhibit")):
        setattr(mod, _attr, os.path.join(BIN, _name))
    mod.HF_BIN = "/nonexistent-hf-integration"
    mod.QRENCODE = "/nonexistent-qrencode-integration"
    mod.STEAM_BIN = "/nonexistent-steam-integration"
    mod.URLS = {k: DOWN for k in mod.URLS}
_int_reset_mod()

def _int_home(name):
    home = os.path.join(TMP, "integration", name, "home")
    cfg = os.path.join(home, ".config", "ai-model")
    os.makedirs(cfg, exist_ok=True)
    extra = {
        "AI_HOME": home,
        "AI_INHIBIT_STATE": os.path.join(cfg, "inhibit.pid"),
        "AI_NIGHT_STATE": os.path.join(cfg, "night.json"),
        "AI_BENCH_LOG": os.path.join(cfg, "benchmarks.log"),
        "AI_DISPLAY_FILE": os.path.join(cfg, "display.json"),
        "AI_DOCTOR_FILE": os.path.join(cfg, "last-doctor.txt"),
        "AI_HF_BIN": "/nonexistent-hf-integration",
        "AI_QRENCODE": "/nonexistent-qrencode-integration",
        "AI_STEAM_BIN": "/nonexistent-steam-integration",
    }
    return home, cfg, extra

def _int_point_mod(home, cfg):
    _int_reset_mod()
    mod.HOME, mod.CONFIG_DIR = home, cfg
    mod.DECK_STATE_FILE = os.path.join(cfg, "deck.json")
    mod.BLACK_BOX_FILE = os.path.join(cfg, "black-box.jsonl")
    mod.MODEL_MEMORY_FILE = os.path.join(cfg, "model-memory.json")
    mod.PROFILES_FILE = os.path.join(cfg, "profiles.json")
    mod.DOWNLOADS_FILE = os.path.join(cfg, "downloads.json")
    mod.MODES_FILE = os.path.join(cfg, "modes.json")
    mod.RESTORE_DIR = os.path.join(home, "ai", "backups", "restore-points")
    mod.DISPLAY_FILE = os.path.join(cfg, "display.json")
    mod.DOCTOR_FILE = os.path.join(cfg, "last-doctor.txt")
    mod.INHIBIT_STATE = os.path.join(cfg, "inhibit.pid")
    mod.NIGHT_STATE = os.path.join(cfg, "night.json")

def _int_write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data if isinstance(data, bytes) else data.encode())
    return path

def _int_json(path):
    with open(path) as f:
        return json.load(f)

def _int_inputs(*items):
    return "\n".join(str(x) for x in items) + "\n"

def _int_events(cfg):
    path = os.path.join(cfg, "black-box.jsonl")
    if not os.path.exists(path):
        return []
    out = []
    for line in open(path):
        try:
            out.append(json.loads(line))
        except Exception:
            pass
    return out

# --- smoke: launch/quit, then every main number in ONE launch --------------
_home, _cfg, _env = _int_home("launch")
r, _calls = run_menu("0\n", extra=_env)
_int_check("smoke", "completed deck launches and quits clean (plain pipe)",
           r.returncode == 0 and "MiTSUMi" in r.stdout
           and "m modes  / find  c continue  e extras  h help" in r.stdout
           and "\033" not in r.stdout and r.stdout.isascii(), r.stdout[-700:])

_home, _cfg, _env = _int_home("main-sweep")
_int_write(os.path.join(_home, ".local", "bin", "ai-foo"), "#!/bin/bash\n")
r, _calls = run_menu(_int_inputs(
    1, "",                         # ai-nike, pause
    2, "",                         # ai-bedtime, pause
    3, "b", "",                    # picker back; non-tty pause
    4, "",                         # ai-load, pause
    5, 1, "", 2, 1, "", 3, "/rocinante", 1, "", 4, "", "b",
    # manage: guide, import --scan, check --plan, ai-models, back
    6, "", "",                     # quick card blank cancels, pause
    7, "",                         # ai-makecard
    8, "",                         # ai-innkeeper (down)
    9, "",                         # fine-tune status
    10, "",                        # Doctor report
    11, "b",                       # machine
    12, "",                        # ai-gpu
    13, "b",                       # services
    14, "b",                       # system tools
    15, "", "",                    # backup Enter=no, pause
    16, "", "",                    # stop everything Enter=no, pause
    0), extra=_env)
_int_main_ids = [e.get("data", {}).get("id") for e in _int_events(_cfg)]
_int_check("smoke", "one launch dispatches main 1-16",
           r.returncode == 0 and all(("main:%d" % n) in _int_main_ids
                                     for n in range(1, 17)),
           repr((_int_main_ids, r.stderr)))
_int_check("smoke", "main sweep external argv exact and in order",
           _calls == [["ai-nike"], ["ai-bedtime"], ["ai-load"],
                      ["ai-makecard"], ["ai-innkeeper"],
                      ["ai-import", "--scan"],
                      ["ai-load", "--plan", "Rocinante-12B-v1.1.Q5_K_M.gguf"],
                      ["ai-models"], ["ai-gpu"]], repr(_calls))
_int_check("smoke", "main sweep screens render (picker/guide/tools/Doctor)",
           all(x in r.stdout for x in (
               "Pick a Model", "Which Model for What", "status only",
               "MANAGE MODELS", "MiTSUMi Doctor (read-only)", "MACHINE",
               "SERVICES", "SYSTEM TOOLS")), r.stdout[-1200:])
_int_check("smoke", "main sweep Enter=no keeps backup and services alone",
           "Skipped." in r.stdout and "Kept running." in r.stdout
           and not os.path.isdir(os.path.join(_home, "ai", "backups"))
           and ["ai-stop"] not in _calls, r.stdout[-700:])

# --- smoke: every machine submenu row, safe answers only -------------------
_home, _cfg, _env = _int_home("machine-sweep")
r, _calls = run_menu(_int_inputs(
    11,
    1, "b", "",                    # sound back, pause
    2, "", "",                     # bluetooth, mic Enter=no, pause
    3, 2, "", "", 3, "", "", 4, "", "", "b",  # GPU cap rows; free card below
    4, "", "",                     # UPS Enter=no
    5, "",                         # displays report
    6, "b", "",                    # night back
    7, 1, "", "", 2, "", 3, "", "", "b",  # desktop rescue rows
    8, "", "",                     # don't sleep Enter=no
    9, "",                         # network report (loopback fakes)
    10, "", "",                    # speed Enter=no
    11, "", "",                    # SMART Enter=no
    "b", 0), extra=_env)
_int_check("smoke", "machine submenu: every row enters and returns",
           r.returncode == 0 and all(x in r.stdout for x in (
               "bluez_sink.headset", "Connected Bluetooth", "Power cap:",
               "UPS cyberpower:", "Samsung C27F390", "Brightness now:",
               "DESKTOP RESCUE", "Keep-awake:", "Local IP:", "Egress:",
               "MACHINE")), r.stdout[-1400:])
_int_check("smoke", "machine sweep safe answers change nothing",
           not tool_has("set-sink-mute") and not tool_has("-pl")
           and not tool_has("plasma-plasmashell") and not tool_has("smartctl")
           and not tool_has("parecord") and not tool_has("brightness.30")
           and not os.path.exists(os.path.join(_cfg, "inhibit.pid")),
           repr(tool_calls()))
# Isolated so a crash here cannot hide the rest of the machine sweep.
r, _calls = run_menu(_int_inputs(11, 3, 1, "", "b", "b", 0), extra=_env)
_int_check("smoke", "GPU free-the-card with no compute processes",
           r.returncode == 0 and "No GPU compute processes" in r.stdout,
           r.stderr or r.stdout[-500:])

# --- smoke: model tools, services rows, system tools in one launch ---------
_home, _cfg, _env = _int_home("system-sweep")
_int_write(os.path.join(_home, "ai", "models", "a.gguf"), b"SAME" * 500)
_int_write(os.path.join(_home, "ai", "models", "b.gguf"), b"SAME" * 500)
r, _calls = run_menu(_int_inputs(
    5, 7, "", 8, "", 9, "", "b",  # manage: hogs / dupes / bench-down
    13, 1, "b", 2, "b", 3, "b", 4, "", "", 5, "b", "b",
    14, 1, "", 2, "", 3, "", "", 4, "", 5, "", 6, "", "", "b",
    0), extra=_env)
_int_check("smoke", "model/services/system submenus: every row returns",
           r.returncode == 0 and all(x in r.stdout for x in (
               "deletes nothing", "duplicate set", "Kobold is down",
               "no known launcher", "5001", "Check only", "booted",
               "something broke", "OOM", "old-box")), r.stdout[-1400:])
_int_check("smoke", "system sweep confirms default no (pin/rm/unload)",
           not tool_has("pin", "0")
           and not any(c[:2] == ["podman", "rm"] for c in tool_calls())
           and not any(c[:2] == ["ollama", "stop"] for c in tool_calls())
           and os.path.exists(os.path.join(_home, "ai", "models", "b.gguf")),
           repr(tool_calls()))

# --- smoke: extras list and each new screen's clean exit -------------------
# Phone Remote is exercised directly on 127.0.0.1 below instead of letting
# its menu probe for a LAN address in a test.
_home, _cfg, _env = _int_home("extras-sweep")
r, _calls = run_menu(_int_inputs(
    "e",
    1, "b",                        # palette
    2, "b",                        # continue (picked model)
    3, "b",                        # modes
    4, "",                         # Doctor Fix: Enter = fix none
    5, "b",                        # profiles
    6, "b",                        # downloads
    8, "b",                        # black box
    9, "b",                        # restore points
    10, "b",                       # model memory
    11, "",                        # attract plain message, pause
    12, "",                        # idle setting blank cancels
    13, "b",                       # display/output
    14, "",                        # help
    "b", 0), extra=_env)
_int_check("smoke", "extras: palette/continue/modes/fix/profiles/downloads",
           r.returncode == 0 and all(x in r.stdout for x in (
               "EXTRAS", "PALETTE", "CONTINUE", "ONE-TAP MODES",
               "DOCTOR - FIX IT", "CHARACTER / SESSION PROFILES",
               "HF DOWNLOADS")), r.stdout[-1400:])
_int_check("smoke", "extras: black box/restore/memory/attract/display/help",
           all(x in r.stdout for x in (
               "BLACK BOX", "RESTORE POINTS", "MODEL MEMORY",
               "Attract needs a color terminal", "DISPLAY / OUTPUT",
               "MiTSUMi KEYS")) and _calls == [], r.stdout[-1200:])
r, _calls = run_menu(_int_inputs("h", "", "d", "b", "a", "", "m", "b", 0),
                     extra=_env)
_int_check("smoke", "top-level h/d/a/m keys, plain attract stays plain",
           r.returncode == 0 and "model prune stays parked" in r.stdout
           and "\033" not in r.stdout and r.stdout.isascii(), r.stdout[-700:])

# --- integration: palette seams ---------------------------------------------
_home, _cfg, _env = _int_home("palette")
r, _calls = run_menu(_int_inputs("/sound", 1, "b", "", 0), extra=_env)
_int_check("integration", "palette /sound top row is Sound, back is clean",
           r.returncode == 0 and "Default:" in r.stdout
           and "bluez_sink.headset" in r.stdout and _calls == [],
           r.stdout[-800:])
r, _calls = run_menu(_int_inputs("/doctor", 1, "", 0), extra=_env)
_int_check("integration", "palette /doctor runs main Doctor, saves report",
           "MiTSUMi Doctor (read-only)" in r.stdout
           and "end Doctor" in open(os.path.join(_cfg, "last-doctor.txt")).read(),
           r.stdout[-800:])
r, _calls = run_menu(_int_inputs("/rocinante", 1, 3, "", "b", 0), extra=_env)
_int_check("integration", "palette model -> details -> plan, picked untouched",
           _calls == [["ai-load", "--plan", "Rocinante-12B-v1.1.Q5_K_M.gguf"]]
           and open(STATE).read().strip() == "unholy-v2-13b.Q4_K_M.gguf"
           and "Prune stays parked" in r.stdout, repr(_calls) + r.stdout[-600:])
r, _calls = run_menu(_int_inputs("/rm -rf everything", "b", 0), extra=_env)
_int_check("regression", "palette typed text is search only, never a command",
           r.returncode == 0 and _calls == [], repr(_calls))

# --- integration: model memory survives a restart ---------------------------
_home, _cfg, _env = _int_home("memory")
r, _calls = run_menu(_int_inputs(
    "/rocinante", "*1", 1, 2, 2, 5, 4, "integration favourite", "b", "b", 0),
    extra=_env)
_int_mem = _int_json(os.path.join(_cfg, "model-memory.json"))
_int_entry = next(iter(_int_mem.get("models", {}).values()), {})
_int_deck = _int_json(os.path.join(_cfg, "deck.json"))
_int_check("integration", "palette favorite + rating + note saved privately",
           _int_entry.get("favorite") is True and _int_entry.get("rating") == 5
           and _int_entry.get("note") == "integration favourite"
           and "model:Rocinante-12B-v1.1.Q5_K_M.gguf" in _int_deck.get("favorites", [])
           and _stat.S_IMODE(os.stat(os.path.join(_cfg, "model-memory.json")).st_mode) == 0o600,
           repr((_int_entry, _int_deck)))
r, _calls = run_menu(_int_inputs("e", 10, 1, "b", "b", "b", 0), extra=_env)
_int_check("integration", "model memory remembered list after restart",
           "Rocinante-12B" in r.stdout and "fav" in r.stdout and "5/5" in r.stdout,
           r.stdout[-800:])

# --- integration: continue + ai-bedtime metadata contract -------------------
_home, _cfg, _env = _int_home("continue-bedtime")
_int_write(os.path.join(_home, "ai", "bedtime", "story-one", "state.json"),
           json.dumps({"title": "Moon Tram", "style": "cartoon",
                       "shelf": "draft", "created": "2026-12-15T01:02:03",
                       "story": "SECRET-STORY-TEXT", "prompt": "SECRET-PROMPT"}))
_int_write(os.path.join(_home, "ai", "bedtime", "story-one", "story.txt"),
           "SECRET-STORY-TEXT")
r, _calls = run_menu(_int_inputs("c", "b", 0), extra=_env)
_int_check("integration", "continue bedtime is whitelisted metadata only",
           "Bedtime: Moon Tram" in r.stdout and "cartoon" in r.stdout
           and "SECRET-STORY-TEXT" not in r.stdout
           and "SECRET-PROMPT" not in r.stdout, r.stdout[-800:])
r, _calls = run_menu(_int_inputs("c", 2, "", "b", 0), extra=_env)
_int_check("integration", "continue bedtime launches ai-bedtime with no args",
           _calls == [["ai-bedtime"]] and "SECRET" not in r.stdout, repr(_calls))

_home, _cfg, _env = _int_home("continue-main")
r, _calls = run_menu(_int_inputs(16, "", 0), extra=_env)
r, _calls = run_menu(_int_inputs("c", "b", 0), extra=_env)
_int_check("integration", "continue resolves a direct main-menu last action",
           "Last: Status" in r.stdout and "stale:" not in r.stdout,
           r.stdout.rsplit("CONTINUE", 1)[-1][:500])

# --- integration: modes (cancel, work journey, bedtime contract) ------------
_home, _cfg, _env = _int_home("modes")
r, _calls = run_menu(_int_inputs("m", 1, "", "", "b", 0), extra=_env)
_int_check("integration", "mode plan first; Enter cancels Play untouched",
           "PLAY MODE - PLAN FIRST" in r.stdout and "Left as-is." in r.stdout
           and _calls == [], r.stdout[-900:])
r, _calls = run_menu(_int_inputs("m", 5, "y", "", "b", 0), extra=_env)
_int_deck = _int_json(os.path.join(_cfg, "deck.json"))
_int_check("integration", "Work mode journey: status-only, state recorded",
           "WORK MODE - PLAN FIRST" in r.stdout and "actual status shown" in r.stdout
           and _calls == [] and _int_deck.get("last_mode") == "work"
           and _int_deck.get("last_mode_ok") is True, r.stdout[-900:])
_int_point_mod(_home, _cfg)
open(STATE, "w").write("unholy-v2-13b.Q4_K_M.gguf\n")
_int_snap = mod.cockpit_snapshot(_status(), MODELS)
_int_check("integration", "cockpit snapshot reads run_mode's last_mode",
           _int_snap.get("mode") == "work", repr(_int_snap))

_home, _cfg, _env = _int_home("mode-bedtime")
_int_write(os.path.join(_cfg, "modes.json"), json.dumps(
    {"version": 1, "modes": {"bedtime": {"keep_awake": False}}}))
r, _calls = run_menu(_int_inputs("m", 2, "y", "", "b", 0), extra=_env)
_int_check("integration", "Bedtime mode launches ai-bedtime no args, own menu",
           _calls == [["ai-bedtime"]]
           and "no story, style, or timer is chosen here" in r.stdout,
           repr(_calls) + r.stdout[-700:])

# --- integration: Doctor Fix cancel + mocked verified repair ----------------
_home, _cfg, _env = _int_home("doctor-fix")
_int_env_fix = dict(_env, FAKE_MUTE="no", FAKE_TZ="America/Los_Angeles")
_int_stale = os.path.join(_cfg, "inhibit.pid")
_int_write(_int_stale, "999999\n")
r, _calls = run_menu(_int_inputs("f", 1, "", "", "", 0),
                     state="Rocinante-12B-v1.1.Q5_K_M.gguf", urls=UP,
                     extra=_int_env_fix)
_int_check("integration", "Doctor Fix repair Enter=no leaves stale file",
           "Stale keep-awake pid file" in r.stdout and "Left as-is." in r.stdout
           and os.path.exists(_int_stale), r.stdout[-1000:])
r, _calls = run_menu(_int_inputs("f", 1, "y", "", 0),
                     state="Rocinante-12B-v1.1.Q5_K_M.gguf", urls=UP,
                     extra=_int_env_fix)
_int_check("integration", "Doctor Fix stale keep-awake repaired + re-probed",
           not os.path.exists(_int_stale) and "no stale file" in r.stdout
           and "No findings." in r.stdout, r.stdout[-1000:])

# --- integration: profile configure -> launch -------------------------------
_home, _cfg, _env = _int_home("profiles")
r, _calls = run_menu(_int_inputs(
    "e", 5,
    2, 1, 1, 7, 24576, "b", "", "b",   # configure MiTSUMi from picked
    1, 1, "y", "", "b",                # launch it (fake ai-nike)
    "b", "b", 0),
    state="Rocinante-12B-v1.1.Q5_K_M.gguf", extra=_env)
_int_profiles = _int_json(os.path.join(_cfg, "profiles.json"))
_int_profile = _int_profiles.get("profiles", {}).get("MiTSUMi", {})
_int_check("integration", "profile configure saves picked/context/voice label",
           _int_profile.get("model") == "Rocinante-12B-v1.1.Q5_K_M.gguf"
           and _int_profile.get("context") == 24576
           and _int_profile.get("voice") == "af_heart", repr(_int_profile))
_int_check("integration", "profile launch plan -> fake ai-nike, state recorded",
           _calls == [["ai-nike"]] and "PROFILE MITSUMI - PLAN FIRST" in r.stdout
           and _int_json(os.path.join(_cfg, "deck.json")).get("last_profile") == "MiTSUMi",
           repr(_calls) + r.stdout[-800:])

# --- integration: fake HF download across restarts --------------------------
_home, _cfg, _env = _int_home("downloads")
_int_hf = os.path.join(TMP, "integration", "hf-fake")
_int_write(_int_hf, '''#!/usr/bin/env python3
import json, os, sys
with open(os.environ["FAKE_TLOG"], "a") as f:
    f.write(json.dumps(["hf"] + sys.argv[1:]) + "\\n")
dest = sys.argv[sys.argv.index("--local-dir") + 1]
path = os.path.join(dest, sys.argv[3])
os.makedirs(os.path.dirname(path), exist_ok=True)
open(path, "wb").write(b"FAKE-GGUF" * 100)
print("fake hf done")
''')
os.chmod(_int_hf, 0o755)
_int_env_dl = dict(_env, AI_HF_BIN=_int_hf)
r, _calls = run_menu(_int_inputs(
    "e", 6,
    1, "owner/model", "model-Q4_K_M.gguf", "", "y", "",
    2, 1, "y", "",
    "b", "b", 0), extra=_int_env_dl)
_int_dl_file = os.path.join(_home, "ai", "downloads", "model-Q4_K_M.gguf")
_int_deadline = time.time() + 4
while time.time() < _int_deadline and not os.path.exists(_int_dl_file):
    time.sleep(0.05)
_int_hf_calls = [c for c in tool_calls() if c[:1] == ["hf"]]
_int_check("integration", "download queue -> background fake hf exact argv",
           os.path.exists(_int_dl_file) and _int_hf_calls == [[
               "hf", "download", "owner/model", "model-Q4_K_M.gguf",
               "--local-dir", os.path.join(_home, "ai", "downloads")]],
           repr((_int_hf_calls, r.stdout[-600:])))
r, _calls = run_menu(_int_inputs(
    "e", 6, 4, 1, "", 6, 1, "y", "", "b", "b", 0), extra=_int_env_dl)
_int_queue = _int_json(os.path.join(_cfg, "downloads.json"))
_int_rows = _int_queue if isinstance(_int_queue, list) else _int_queue.get("items", [])
_int_check("integration", "download verified after restart, sha recorded",
           bool(_int_rows) and _int_rows[0].get("status") == "complete"
           and bool(_int_rows[0].get("sha256")) and "sha256:" in r.stdout,
           repr(_int_rows))
_int_check("integration", "complete GGUF offered to fake ai-import on confirm",
           _calls == [["ai-import"]], repr(_calls))
r, _calls = run_menu(_int_inputs(
    "e", 6, 1, "owner/kokoro", "model.gguf", "", "", "b", "b", 0),
    extra=_int_env_dl)
_int_check("regression", "Kokoro download refused at the queue door",
           "Kokoro/voice downloads are refused" in r.stdout and _calls == [],
           r.stdout[-700:])

# --- integration: phone remote on loopback, auth + explicit confirm ---------
_home, _cfg, _env = _int_home("remote")
_int_point_mod(_home, _cfg)
_int_saved = {k: getattr(mod, k) for k in
              ("probe_all", "service_change", "service_is_up", "_inhibit_pid")}
_int_remote_calls = []
try:
    mod.probe_all = lambda: {"kobold": (False, None), "tavern": False,
                             "kokoro": False, "innkeeper": False,
                             "ollama": False, "vram": (816, 12288, 11095),
                             "hog": None}
    mod.service_is_up = lambda key: False
    mod._inhibit_pid = lambda: None
    def _int_service_change(key, action):
        _int_remote_calls.append((key, action))
        return True, "%s probed up after %s" % (key, action)
    mod.service_change = _int_service_change
    _int_token = "integration-token-1234567890"
    _int_server = mod.make_remote_server(token=_int_token, host="127.0.0.1", port=0)
    _int_port = _int_server.server_address[1]
    _int_thread = threading.Thread(
        target=lambda: _int_server.serve_forever(poll_interval=0.05), daemon=True)
    _int_thread.start()
    def _int_req(method, path, form=None):
        conn = _int_http.HTTPConnection("127.0.0.1", _int_port, timeout=4)
        body = _int_urlparse.urlencode(form) if form is not None else None
        headers = ({"Content-Type": "application/x-www-form-urlencoded"}
                   if body is not None else {})
        conn.request(method, path, body=body, headers=headers)
        resp = conn.getresponse()
        text = resp.read().decode("utf-8", "replace")
        conn.close()
        return resp.status, text
    try:
        _int_noauth = _int_req("GET", "/status")
        _int_auth = _int_req("GET", "/status?t=" + _int_token)
        _int_base = {"token": _int_token, "action": "service",
                     "service": "kokoro", "op": "start"}
        _int_unconfirmed = _int_req("POST", "/action", _int_base)
        _int_calls_before = list(_int_remote_calls)
        _int_confirmed = _int_req("POST", "/action",
                                  dict(_int_base, confirm="yes"))
        _int_shell = _int_req("POST", "/action",
                              {"token": _int_token, "action": "shell",
                               "op": "id", "confirm": "yes"})
    finally:
        _int_server.shutdown(); _int_server.server_close()
        _int_thread.join(timeout=3)
finally:
    for _k, _v in _int_saved.items():
        setattr(mod, _k, _v)
_int_check("integration", "phone remote loopback: token required, status ok",
           _int_noauth[0] == 401 and _int_auth[0] == 200
           and json.loads(_int_auth[1]).get("name") == "MiTSUMi",
           repr((_int_noauth, _int_auth)))
_int_check("integration", "phone remote POST needs confirm=yes, then directed",
           _int_unconfirmed[0] == 400 and _int_calls_before == []
           and _int_confirmed[0] == 200
           and _int_remote_calls == [("kokoro", "start")],
           repr((_int_unconfirmed, _int_confirmed[0], _int_remote_calls)))
_int_bb_text = open(os.path.join(_cfg, "black-box.jsonl")).read() \
    if os.path.exists(os.path.join(_cfg, "black-box.jsonl")) else ""
_int_check("integration", "phone remote refuses shell; token never logged",
           _int_shell[0] == 400 and _int_token not in _int_bb_text,
           repr(_int_shell))

# --- integration: black-box undo and restore point journeys -----------------
_home, _cfg, _env = _int_home("black-box")
_int_target = os.path.join(_cfg, "profiles.json")
_int_write(_int_target, json.dumps({"current": "new"}))
_int_write(os.path.join(_cfg, "black-box.jsonl"), json.dumps({
    "id": "integration1", "when": "2026-12-15T12:00:00-08:00",
    "kind": "profile", "summary": "integration-undo profile",
    "data": {}, "undo": {"type": "json-state", "path": _int_target,
                         "data": {"current": "old"}}}) + "\n")
r, _calls = run_menu(_int_inputs(
    "e", 8, 2, "integration-undo", 1, "y", "", "b", "b", 0), extra=_env)
_int_check("integration", "black box search -> confirmed JSON undo + .old",
           _int_json(_int_target) == {"current": "old"}
           and _int_json(_int_target + ".old") == {"current": "new"}
           and "JSON restored" in r.stdout, r.stdout[-800:])

_home, _cfg, _env = _int_home("restore")
_int_write(os.path.join(_home, ".local", "bin", "ai-foo"), "#!/bin/bash\necho one\n")
os.chmod(os.path.join(_home, ".local", "bin", "ai-foo"), 0o755)
_int_cfg_file = os.path.join(_cfg, "tags.json")
_int_write(_int_cfg_file, '{"mine": 1}\n')
r, _calls = run_menu(_int_inputs(
    "e", 9, 1, "integration", "y", "", "b", "b", 0), extra=_env)
_int_points = os.listdir(os.path.join(_home, "ai", "backups", "restore-points")) \
    if os.path.isdir(os.path.join(_home, "ai", "backups", "restore-points")) else []
_int_check("integration", "restore point created and manifest-verified",
           len(_int_points) == 1 and "Verified:" in r.stdout, r.stdout[-800:])
_int_write(_int_cfg_file, '{"mine": 2}\n')
r, _calls = run_menu(_int_inputs(
    "e", 9, 3, 1, "y", "", "b", "b", 0), extra=_env)
_int_check("integration", "restore preview -> pre-backup, .old, verified",
           open(_int_cfg_file).read() == '{"mine": 1}\n'
           and open(_int_cfg_file + ".old").read() == '{"mine": 2}\n'
           and "Pre-restore point:" in r.stdout
           and "sha256-checked" in r.stdout, r.stdout[-1000:])

# --- integration: full pick -> mode -> continue journey ---------------------
_home, _cfg, _env = _int_home("journey")
r, _calls = run_menu(_int_inputs(
    3, "/rocinante", 1, "", "",
    "m", 5, "y", "", "b",
    "c", "b", 0), extra=_env)
_int_deck = _int_json(os.path.join(_cfg, "deck.json"))
_int_check("integration", "journey pick+Work+continue agrees on state",
           open(STATE).read().strip() == "Rocinante-12B-v1.1.Q5_K_M.gguf"
           and _int_deck.get("last_mode") == "work"
           and "Work mode" in r.stdout and "stale:" not in r.stdout,
           r.stdout[-1000:])
r, _calls = run_menu(_int_inputs("c", 1, "", "b", 0), extra=_env)
_int_check("integration", "continue last mode re-plans; Enter still cancels",
           "WORK MODE - PLAN FIRST" in r.stdout and "Left as-is." in r.stdout
           and _calls == [], r.stdout[-800:])

# --- PTY: cockpit exact sizes, refresh, attract, idle, pop-out --------------
_home, _cfg, _env = _int_home("cockpit")
_int_point_mod(_home, _cfg)
open(STATE, "w").write("unholy-v2-13b.Q4_K_M.gguf\n")
_int_cockpit = {"cap": 130.0, "temp": 55.0, "ups": "charge 100%",
                "disk": "100 GiB free / 500", "picked": "unholy-v2-13b.Q4_K_M",
                "running": "Rocinante-12B-v1.1.Q5_K_M", "mode": "work",
                "clock": "Tue 12:00:00", "keep_awake": False}
for _cols, _rows, _want in ((150, 35, "cockpit"), (190, 46, "cockpit"),
                            (149, 35, None)):
    _lines, _meta = mod.main_screen(_status(), MODELS, "a tip", _cols, _rows,
                                   cockpit=_int_cockpit)
    _frame = mod.fitted_frame(_lines, " " * _meta["margin"] + "> ", "",
                              _cols, _rows)
    _plain = mod._ESC_RE.sub("", "\n".join(_frame))
    _int_check("PTY", "cockpit exact frame %dx%d (%s)" % (_cols, _rows, _meta["layout"]),
               len(_frame) == _rows
               and max(mod.visible_width(x) for x in _frame) <= _cols - 1
               and ((_meta["layout"] == "cockpit" and "COCKPIT" in _plain
                     and "Stop Everything" in _plain and "Quit" in _plain)
                    if _want else _meta["layout"] != "cockpit"),
               repr((_meta, _plain[-500:])))

# _spawn_pty inherits os.environ, so steer its config/refresh only for the
# spawn and put the process environment back afterwards.
def _int_spawn(home_cfg, size, refresh=None):
    saved = {k: os.environ.get(k) for k in ("AI_CONFIG_DIR", "AI_COCKPIT_REFRESH")}
    os.environ["AI_CONFIG_DIR"] = home_cfg
    if refresh is not None:
        os.environ["AI_COCKPIT_REFRESH"] = str(refresh)
    try:
        return _spawn_pty(size)
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

_home, _cfg, _env = _int_home("cockpit-pty")
open(TLOG, "w").close()
_proc, _master = _int_spawn(_cfg, (190, 46), refresh=0.2)
try:
    _int_first = _drain(_master, 1.6)
    os.write(_master, b"1")
    _drain(_master, 0.1)
    _int_refreshed = _drain(_master, 0.9)
    os.write(_master, b"\x150\n")       # Ctrl-U, then quit
    _drain(_master, 0.6)
finally:
    _proc.wait(timeout=10); os.close(_master)
_int_check("PTY", "cockpit refresh ticks and preserves partial input",
           _proc.returncode == 0 and _int_first.count("COCKPIT") >= 2
           and "COCKPIT" in _int_refreshed and "> 1" in _int_refreshed,
           repr((_int_first.count("COCKPIT"), _int_refreshed[-500:])))

_home, _cfg, _env = _int_home("attract-pty")
_proc, _master = _int_spawn(_cfg, (80, 24))
try:
    _drain(_master, 1.6)
    os.write(_master, b"a\n")
    _int_attract = _drain(_master, 1.8)
    os.write(_master, b"x")              # any single key wakes
    _int_woke = _drain(_master, 1.2)
    os.write(_master, b"0\n")
    _drain(_master, 0.6)
finally:
    _proc.wait(timeout=10); os.close(_master)
_int_check("PTY", "attract entry, any-key wake, clean exit",
           _proc.returncode == 0 and "any key wakes" in _int_attract
           and "selekta // local ai deck" in _int_attract
           and "Start MiTSUMi" in _re.sub(r"\033\[[0-9;]*m", "", _int_woke),
           repr((_int_attract[-500:], _int_woke[-500:])))

# Idle attract's fitted_ask sentinel, at test speed in a real PTY.  The
# minutes->seconds policy itself is checked directly just below.
_int_idle_script = os.path.join(TMP, "integration", "idle-pty.py")
_int_write(_int_idle_script, '''
import importlib.machinery, importlib.util, sys
loader = importlib.machinery.SourceFileLoader("deck", sys.argv[1])
spec = importlib.util.spec_from_loader("deck", loader)
mod = importlib.util.module_from_spec(spec); loader.exec_module(mod)
mod.ST.on = True
c, meta = mod.fitted_ask(lambda c, r: (["idle screen"], {"margin": 0}),
                         idle_seconds=0.2)
mod.leave_alt()
print("IDLE-RESULT", repr(c))
''')
_master, _slave = pty.openpty()
fcntl.ioctl(_slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))
_proc = subprocess.Popen([sys.executable, _int_idle_script, MENU],
                         stdin=_slave, stdout=_slave, stderr=_slave,
                         env=dict(os.environ, TERM="xterm-256color"),
                         close_fds=True)
os.close(_slave)
_int_idle_out = _drain(_master, 2)
_proc.wait(timeout=10); os.close(_master)
_int_check("PTY", "fitted idle sentinel fires with no typed input",
           _proc.returncode == 0 and "IDLE-RESULT" in _int_idle_out
           and "idle" in _int_idle_out.split("IDLE-RESULT", 1)[1],
           repr(_int_idle_out[-400:]))
_home, _cfg, _env = _int_home("idle-policy")
_int_point_mod(_home, _cfg)
_int_write(os.path.join(_cfg, "deck.json"), json.dumps({"attract_idle_minutes": 2}))
_int_idle_on = mod.attract_idle_seconds()
_int_write(os.path.join(_cfg, "deck.json"), json.dumps({"attract_idle_minutes": 0}))
_int_check("regression", "attract idle policy: minutes, off by default value",
           _int_idle_on == 120 and mod.attract_idle_seconds() == 0)

_home, _cfg, _env = _int_home("palette-popout")
open(TLOG, "w").close()
out = run_pty(dict(POP, **_env), inp=b"/doctor\n1\nq\n0\n", size=(120, 36))
_int_check("PTY", "palette Doctor uses pop-out report, child q closes",
           tool_has("konsole", "--child-report", "doctor")
           and "MiTSUMi Doctor" in out
           and os.path.exists(os.path.join(_cfg, "last-doctor.txt")),
           out[-800:])
out = run_pty(dict(_env), inp=b"e\nb\nm\nb\nh\nb\n0\n", size=(80, 24))
_int_check("PTY", "fitted extras/modes/help at 80x24, screen restored",
           all(x in out for x in ("EXTRAS", "ONE-TAP MODES", "MiTSUMi KEYS"))
           and "\033[?1049h" in out and "\033[?1049l" in out, out[-700:])
out = run_pty(dict(_env), args=("--classic",), inp=b"h\n\n0\n", size=(80, 24))
_int_check("PTY", "classic display keeps new help scrolling, no alt screen",
           "MiTSUMi KEYS" in out and "\033[?1049h" not in out, out[-700:])

# --- regression: corrupt / missing state and neighbouring contracts --------
_home, _cfg, _env = _int_home("corrupt-deck")
_int_deck_path = os.path.join(_cfg, "deck.json")
_int_write(_int_deck_path, "{not json")
r, _calls = run_menu("0\n", extra=_env)
_int_check("regression", "corrupt deck state launches and quits clean",
           r.returncode == 0 and open(_int_deck_path).read() == "{not json",
           r.stdout[-500:] + r.stderr)

_home, _cfg, _env = _int_home("corrupt-configs")
_int_corrupt = {}
for _name in ("modes.json", "profiles.json", "downloads.json",
              "model-memory.json", "display.json"):
    _int_corrupt[_name] = "{broken " + _name
    _int_write(os.path.join(_cfg, _name), _int_corrupt[_name])
_int_write(os.path.join(_cfg, "black-box.jsonl"), "not json\n{also bad\n")
r, _calls = run_menu(_int_inputs(
    "m", 5, "", "", "b",
    "e", 5, 4, "", "b", 6, "b", 8, "b", 10, 1, "", "b", "b",
    0), extra=_env)
_int_check("regression", "corrupt modes/profiles/downloads/memory degrade",
           r.returncode == 0 and "corrupt" in r.stdout
           and "WORK MODE - PLAN FIRST" in r.stdout, r.stdout[-1400:])
_int_check("regression", "corrupt configs are left byte-for-byte untouched",
           all(open(os.path.join(_cfg, n)).read() == v
               for n, v in _int_corrupt.items()),
           repr({n: open(os.path.join(_cfg, n)).read() for n in _int_corrupt}))

_home, _cfg, _env = _int_home("missing")
r, _calls = run_menu(_int_inputs("c", "", "h", "", 0), state=None, extra=_env)
_int_check("regression", "missing picked/deck/story/card state is plain",
           r.returncode == 0 and "Nothing to continue yet" in r.stdout
           and "(none - 3 picks one)" in r.stdout, r.stdout[-800:])

_home, _cfg, _env = _int_home("ai-load")
_int_point_mod(_home, _cfg)
_int_models = mod.get_models(refresh=True)
_int_check("regression", "ai-load --list-json contract fields consumed",
           len(_int_models) == len(MODELS)
           and all(all(k in m for k in ("rel", "name", "ctx", "size_bytes"))
                   for m in _int_models), repr(_int_models[:1]))
r, _calls = run_menu(_int_inputs(11, "/qwen3-14b", 1, "", 4, "", 0), extra=_env)
_int_check("regression", "ai-load plan exact, then load no args; state kept",
           _calls == [["ai-load", "--plan", "qwen3-14b-abliterated-Q4_K_M.gguf"],
                      ["ai-load"]]
           and open(STATE).read().strip() == "unholy-v2-13b.Q4_K_M.gguf",
           repr(_calls))
r, _calls = run_menu(_int_inputs(2, "", 0), extra=_env)
_int_check("regression", "ai-bedtime item 2 contract: no arguments ever",
           _calls == [["ai-bedtime"]], repr(_calls))

_int_bad_load = os.path.join(TMP, "integration", "ai-load-bad")
_int_write(_int_bad_load, "#!/bin/sh\necho 'not json'\n")
os.chmod(_int_bad_load, 0o755)
r, _calls = run_menu("0\n", extra=dict(_env, AI_LOAD_BIN=_int_bad_load))
_int_check("regression", "ai-load bad JSON: deck still launches clean",
           r.returncode == 0 and "stale - not in the model list" in r.stdout,
           r.stdout[-600:] + r.stderr)
r, _calls = run_menu(_int_inputs(3, "", 0),
                     extra=dict(_env, AI_LOAD_BIN="/nonexistent-ai-load"))
_int_check("regression", "ai-load missing: picker says so, no crash",
           r.returncode == 0 and "ai-load --list-json gave no models" in r.stdout,
           r.stdout[-600:] + r.stderr)

# --- regression: installer fresh, upgrade, one .old generation -------------
_int_install_home = os.path.join(TMP, "integration", "install-home")
os.makedirs(_int_install_home, exist_ok=True)
def _int_install():
    env = dict(os.environ); env["HOME"] = _int_install_home
    return subprocess.run(["bash", os.path.join(HERE, "install.sh")],
                          capture_output=True, text=True, env=env, timeout=20)
_int_r = _int_install()
_int_bin = os.path.join(_int_install_home, ".local", "bin", "ai-menu")
_int_icfg = os.path.join(_int_install_home, ".config", "ai-model")
_int_check("regression", "installer fresh: deck executable, tags+guide in",
           _int_r.returncode == 0 and os.access(_int_bin, os.X_OK)
           and open(_int_bin, "rb").read() == open(MENU, "rb").read()
           and open(os.path.join(_int_icfg, "tags.json"), "rb").read()
               == open(os.path.join(HERE, "tags.json"), "rb").read()
           and os.path.exists(os.path.join(_int_icfg, "MODEL-GUIDE.md"))
           and not os.path.exists(_int_bin + ".old"),
           _int_r.stdout + _int_r.stderr)
_int_write(_int_bin, "PREVIOUS DECK\n")
_int_write(os.path.join(_int_icfg, "tags.json"), '{"mine": true}\n')
_int_write(os.path.join(_int_icfg, "MODEL-GUIDE.md"), "my guide\n")
_int_write(os.path.join(_int_icfg, "deck.json"), '{"last_mode": "work"}\n')
_int_write(os.path.join(_int_icfg, "profiles.json"), '{"profiles": {"Mine": {}}}\n')
_int_r = _int_install()
_int_check("regression", "installer upgrade: .old first, all config preserved",
           _int_r.returncode == 0
           and open(_int_bin + ".old").read() == "PREVIOUS DECK\n"
           and open(_int_bin, "rb").read() == open(MENU, "rb").read()
           and open(os.path.join(_int_icfg, "tags.json")).read() == '{"mine": true}\n'
           and open(os.path.join(_int_icfg, "MODEL-GUIDE.md")).read() == "my guide\n"
           and open(os.path.join(_int_icfg, "deck.json")).read() == '{"last_mode": "work"}\n'
           and "Mine" in open(os.path.join(_int_icfg, "profiles.json")).read(),
           _int_r.stdout + _int_r.stderr)
_int_r = _int_install()
_int_check("regression", "installer re-run: .old is one generation only",
           _int_r.returncode == 0
           and open(_int_bin + ".old", "rb").read() == open(MENU, "rb").read(),
           _int_r.stdout + _int_r.stderr)

# Leave the imported module and process environment as neutral as we found
# them (the final summary needs none of this layer's temp paths).
_int_reset_mod()
print("integration layer checks: " + ", ".join(
    "%s %d" % (k, _INT_COUNTS[k])
    for k in ("smoke", "integration", "PTY", "regression")))

print("\n%d pass, %d fail" % (PASS, FAIL))
sys.exit(1 if FAIL else 0)

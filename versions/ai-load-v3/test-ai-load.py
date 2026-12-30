#!/usr/bin/env python3
# Sandbox tests for ai-load + ai-model: synthetic GGUFs at real audit sizes,
# fake Kobold / nvidia-smi / ollama / pkill. Nothing live is touched.
import json, os, pty, re, select, socket, struct, subprocess, sys
import tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
PASS = FAIL = 0
def check(name, cond, extra=""):
    global PASS, FAIL
    if cond:
        PASS += 1; print("  ok   %s" % name)
    else:
        FAIL += 1; print("  FAIL %s  %s" % (name, extra))

def s(x):
    b = x.encode(); return struct.pack("<Q", len(b)) + b
def kv_str(k, v): return s(k) + struct.pack("<I", 8) + s(v)
def kv_u32(k, v): return s(k) + struct.pack("<II", 4, v)
def kv_arr(k, vals):
    return s(k) + struct.pack("<IIQ", 9, 4, len(vals)) + b"".join(
        struct.pack("<I", v) for v in vals)

def make_gguf(path, size, arch, train, layers, embd, heads, kv,
              klen=None, swa=None):
    pairs = [kv_str("general.architecture", arch),
             kv_u32(arch + ".context_length", train),
             kv_u32(arch + ".block_count", layers),
             kv_u32(arch + ".embedding_length", embd),
             kv_u32(arch + ".attention.head_count", heads),
             kv_arr(arch + ".attention.head_count_kv", kv) if isinstance(kv, list)
             else kv_u32(arch + ".attention.head_count_kv", kv)]
    if klen:
        pairs += [kv_u32(arch + ".attention.key_length", klen),
                  kv_u32(arch + ".attention.value_length", klen)]
    if swa:
        pairs.append(kv_u32(arch + ".attention.sliding_window", swa))
    pairs.append(s("tokenizer.ggml.tokens") + struct.pack("<IIQ", 9, 8, 2)
                 + s("a") + s("bb"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(b"GGUF" + struct.pack("<IQQ", 3, 0, len(pairs)) + b"".join(pairs))
        f.truncate(size)   # sparse, real size

FAKE_KOBOLD = '''#!/usr/bin/env python3
import json, os, sys, time
from http.server import BaseHTTPRequestHandler, HTTPServer
args = sys.argv[1:]
if os.environ.get("FAKE_KOBOLD_ARGS"):
    open(os.environ["FAKE_KOBOLD_ARGS"], "w").write(json.dumps(args))
if os.environ.get("FAKE_KOBOLD_PID"):
    open(os.environ["FAKE_KOBOLD_PID"], "w").write(str(os.getpid()))
mode = os.environ.get("FAKE_KOBOLD_MODE", "serve")
if mode == "die":
    print("ggml_backend_cuda_buffer_type_alloc_buffer: allocating 6600.00 MiB"
          " on device 0: cudaMalloc failed: out of memory", flush=True)
    print("llama_init_from_model: failed to initialize the context", flush=True)
    os.abort()
if mode == "hang":
    print("loading tensors forever", flush=True); time.sleep(300)
port = int(args[args.index("--port") + 1])
model = os.path.basename(args[args.index("--model") + 1])
model = model[:-5] if model.endswith(".gguf") else model
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        body = json.dumps({"result": "koboldcpp/" + model}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body))); self.end_headers()
        self.wfile.write(body)
HTTPServer(("127.0.0.1", port), H).serve_forever()
'''
FAKE_SMI = '''#!/usr/bin/env python3
import os, sys
def value(name, default):
    # FAKE_GPU_FREE_SEQ / FAKE_GPU_APPS_SEQ: ";;"-separated values, one per
    # call (last repeats), counted in FAKE_SMI_STATE.<name> — simulates
    # VRAM releasing a few polls after a model is stopped.
    seq = os.environ.get(name + "_SEQ")
    if seq is None:
        return os.environ.get(name, default)
    parts = seq.split(";;")
    f = os.environ["FAKE_SMI_STATE"] + "." + name
    try: n = int(open(f).read())
    except Exception: n = 0
    open(f, "w").write(str(n + 1))
    return parts[min(n, len(parts) - 1)]
a = " ".join(sys.argv)
if "compute-apps" in a: print(value("FAKE_GPU_APPS", ""))
elif "memory.total" in a: print(os.environ.get("FAKE_GPU_TOTAL", "12288"))
elif "memory.free" in a: print(value("FAKE_GPU_FREE", "11127"))
'''
FAKE_OLLAMA = '''#!/usr/bin/env python3
import os, sys
if sys.argv[1:2] == ["ps"]:
    print("NAME ID SIZE")
    if not os.environ.get("FAKE_OLLAMA_EMPTY"): print("stheno-8b abc 5GB")
elif sys.argv[1:2] == ["stop"] and os.environ.get("FAKE_OLLAMA_LOG"):
    open(os.environ["FAKE_OLLAMA_LOG"], "a").write(" ".join(sys.argv[1:]) + "\\n")
'''
FAKE_PKILL = '''#!/usr/bin/env python3
import os, signal
pid = int(open(os.environ["FAKE_OLD_PID"]).read())
try: os.kill(pid, signal.SIGKILL if "-9" in __import__("sys").argv else signal.SIGTERM)
except ProcessLookupError: pass
'''

def free_port():
    with socket.socket() as x:
        x.bind(("127.0.0.1", 0)); return x.getsockname()[1]

with tempfile.TemporaryDirectory() as d:
    models, bins = os.path.join(d, "models"), os.path.join(d, "bin")
    os.makedirs(models); os.makedirs(bins)
    for name, body in [("koboldcpp", FAKE_KOBOLD), ("nvidia-smi", FAKE_SMI),
                       ("ollama", FAKE_OLLAMA), ("pkill", FAKE_PKILL)]:
        p = os.path.join(bins, name); open(p, "w").write(body); os.chmod(p, 0o755)

    # Real audit rows: (rel, bytes, arch, train, layers, embd, heads, kv, klen, swa)
    REAL = [
        ("unholy-v2-13b.Q4_K_M.gguf", 7866929632, "llama", 4096, 40, 5120, 40, 40, None, None),
        ("llama2-13b-tiefighter.Q4_K_M.gguf", 7865956288, "llama", 4096, 40, 5120, 40, 40, None, None),
        ("Rocinante-12B-v1.1.Q5_K_M.gguf", 8727630784, "llama", 1024000, 40, 5120, 32, 8, 128, None),
        ("deepseek-r1-distill-qwen-14b.gguf", 8988109952, "qwen2", 131072, 48, 5120, 40, 8, None, None),
        ("Fallen-Gemma3-12B-v1.Q4_K_M.gguf", 7300778464, "gemma3", 131072, 48, 3840, 16, 8, 256, 1024),
        ("Gemma4-12B-QAT.gguf", 7381381760, "gemma4", 262144, 48, 3840, 16, [1]*8 + [8]*40, 512, 1024),
        ("Qwen3.5-9B-Defiant-Q5_K_M.gguf", 7667854624, "qwen35", 262144, 32, 4096, 16, 4, 256, None),
        ("muse-525m-aidungeon-Q8_0.gguf", 560656896, "llama", 2048, 26, 1280, 16, 4, 80, None),
        ("Llama-3.1-8B-Stheno-v3.4.Q5_K_M.gguf", 5732988128, "llama", 131072, 32, 4096, 32, 8, None, None),
        ("llm/Qwen3-8B-Hivemind-Q4_K_M.gguf", 4669552000, "qwen3", 262144, 72, 2560, 32, 8, 128, None),
        ("rp/Fallen-Gemma3-4B-v1.Q4_K_M.gguf", 2489894144, "gemma3", 131072, 34, 2560, 8, 4, 256, 1024),
        ("qwen3-14b-abliterated-Q4_K_M.gguf", 9001753792, "qwen3", 40960, 40, 5120, 40, 8, 128, None),
        ("Castor-E4B-v1c-Q8_0.gguf", 8086292512, "gemma4", 131072, 42, 2560, 8, 2, 512, 512),
        ("sex_roleplay-3.2-1b.gguf", 955458976, "llama", 131072, 16, 2048, 32, 8, 64, None),
    ]
    for rel, size, *meta in REAL:
        make_gguf(os.path.join(models, rel), size, *meta)
    os.link(os.path.join(models, "unholy-v2-13b.Q4_K_M.gguf"),
            os.path.join(models, "rp", "unholy-v2-13b.Q4_K_M.gguf"))
    make_gguf(os.path.join(models, "img", "Chroma1-HD-Q5_K_M.gguf"),
              6650777760, "llama", 4096, 40, 5120, 40, 40)
    make_gguf(os.path.join(models, "dup.gguf"), 1000000, "llama", 4096, 2, 512, 4, 4)
    make_gguf(os.path.join(models, "rp", "dup.gguf"), 2000000, "llama", 4096, 2, 512, 4, 4)
    with open(os.path.join(models, "broken.gguf"), "wb") as f:
        f.write(b"nope"); f.truncate(5 * 1024**3)
    # Strays / other-local-work files that must be ignored and untouched
    strays = ["--jinja", "fuckmamkre.gguf.txt", "tp.json",
              "img/checkpoint.safetensors", "sdxl/model.safetensors",
              "img/unet/diffusion.safetensors", "img/vae/vae.safetensors"] + \
             ["llm/model-0000%d-of-00004.safetensors" % i for i in range(1, 5)]
    for rel in strays:
        p = os.path.join(models, rel); os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "w").write("keep-me:" + rel)

    state = os.path.join(d, "state", "current")
    base_env = dict(os.environ, AI_MODELS_DIR=models, AI_STATE_FILE=state,
                    KOBOLD_BIN=os.path.join(bins, "koboldcpp"),
                    AI_NVIDIA_SMI=os.path.join(bins, "nvidia-smi"),
                    AI_OLLAMA_BIN=os.path.join(bins, "ollama"),
                    AI_PKILL_BIN=os.path.join(bins, "pkill"),
                    AI_KOBOLD_LOG=os.path.join(d, "kobold.log"),
                    AI_LOAD_POLL="0.2", FAKE_GPU_FREE="11127",
                    AI_VRAM_WAIT="5", AI_VRAM_POLL="0.1", AI_VRAM_STABLE="0.4")
    def env_for(port, **kw):
        e = dict(base_env, AI_KOBOLD_URL="http://127.0.0.1:%d" % port)
        e.update(kw); return e
    def run(script, args, env, inp=None):
        return subprocess.run([sys.executable, os.path.join(HERE, script)] + args,
                              capture_output=True, text=True, env=env, input=inp,
                              timeout=60)

    port = free_port(); E = env_for(port)
    print("== context sizing (real audit rows) ==")
    table = {}
    for rel, size, *_ in REAL:
        r = run("ai-load", ["--ctx", rel], E)
        table[rel] = int(r.stdout.strip())
        plan = run("ai-load", ["--plan", rel], E).stdout
        total = float(re.search(r"total\s+(\d+) MiB", plan).group(1))
        print("  %-46s ctx %5d  file+KV %.0f MiB" % (rel, table[rel], total))
        check("%s fits 10752 budget" % os.path.basename(rel), total <= 10752, plan)
    check("unholy is 4096", table["unholy-v2-13b.Q4_K_M.gguf"] == 4096)
    check("tiefighter 4096", table["llama2-13b-tiefighter.Q4_K_M.gguf"] == 4096)
    check("muse capped by train 2048", table["muse-525m-aidungeon-Q8_0.gguf"] == 2048)
    check("Rocinante 24576", table["Rocinante-12B-v1.1.Q5_K_M.gguf"] == 24576, table)
    check("DeepSeek 16384", table["deepseek-r1-distill-qwen-14b.gguf"] == 16384)
    check("Gemma4 kv-array 8192", table["Gemma4-12B-QAT.gguf"] == 8192)
    r = run("ai-load", ["--ctx", "unholy-v2-13b.Q4_K_M.gguf"], E)
    check("--ctx prints only number", r.stdout == "4096\n" and r.returncode == 0, repr(r.stdout))
    plan = run("ai-load", ["--plan", "unholy-v2-13b.Q4_K_M.gguf"], E).stdout
    check("unholy KV matches live 1806 MiB", "1806 MiB" in plan, plan)
    plan = run("ai-load", ["--plan", "broken.gguf"], E).stdout
    check("broken metadata fallback capped 8192",
          "unreadable" in plan and re.search(r"context\s+8192", plan), plan)

    print("== listing / resolution ==")
    rows = json.loads(run("ai-load", ["--list-json"], E).stdout)
    rels = [x["rel"] for x in rows]
    check("hardlink listed once", sum("unholy" in x for x in rels) == 1, rels)
    check("copies recorded", any("rp/unholy-v2-13b.Q4_K_M.gguf" in x["copies"] for x in rows))
    check("image folder excluded", not any("Chroma" in x for x in rels))
    check("rp-only present", "rp/Fallen-Gemma3-4B-v1.Q4_K_M.gguf" in rels)
    check("llm-only present", "llm/Qwen3-8B-Hivemind-Q4_K_M.gguf" in rels)
    check("safetensors/strays ignored",
          all(x.endswith(".gguf") for x in rels) and
          not any(w in " ".join(rels) for w in ("safetensors", "jinja", "tp.json", ".txt")), rels)
    check("strays untouched", all(open(os.path.join(models, x)).read() == "keep-me:" + x
                                  for x in strays))
    r = run("ai-load", ["--ctx", "dup.gguf"], E)
    check("different inodes ambiguous", r.returncode != 0 and "Ambiguous" in (r.stdout + r.stderr), r.stderr)
    r = run("ai-load", ["--ctx", "rp/dup.gguf"], E)
    check("explicit relative path works", r.returncode == 0, r.stderr)
    r = run("ai-load", ["--ctx", "nope.gguf"], E)
    check("missing refused", r.returncode != 0)
    r = run("ai-load", ["--ctx", "llm/model-00001-of-00004.safetensors"], E)
    check("safetensors shard refused", r.returncode != 0)
    r = run("ai-load", ["--ctx", "img/Chroma1-HD-Q5_K_M.gguf"], E)
    check("image gguf refused", r.returncode != 0)

    print("== picker ==")
    idx = rels.index("rp/Fallen-Gemma3-4B-v1.Q4_K_M.gguf") + 1
    r = run("ai-model", [], E, inp="%d\n" % idx)
    check("picker writes relative path",
          open(state).read().strip() == "rp/Fallen-Gemma3-4B-v1.Q4_K_M.gguf", r.stdout)
    check("picker shows ctx+size", "ctx" in r.stdout and "GiB" in r.stdout)
    r = run("ai-model", [], E, inp="0\n")
    check("picker marks current", "<-- current" in r.stdout and "Cancelled" in r.stdout)
    r = run("ai-model", [], E, inp="banana\n")
    check("picker invalid input", r.returncode == 1 and "Not a valid" in r.stdout)
    r = run("ai-model", [], E, inp="999\n")
    check("picker out of range", r.returncode == 1)
    r = run("ai-load", ["--ctx"], E)
    check("state round-trip", r.stdout.strip() == str(table["rp/Fallen-Gemma3-4B-v1.Q4_K_M.gguf"]))

    def kill_pidfile(p):
        try: os.kill(int(open(p).read()), 9)
        except Exception: pass

    print("== launch paths ==")
    # success + explicit ctx + quantkv + ollama stop
    port = free_port(); args_f, pid_f, oll_f = (os.path.join(d, x) for x in ("args", "pid", "oll"))
    E2 = env_for(port, FAKE_KOBOLD_MODE="serve", FAKE_KOBOLD_ARGS=args_f,
                 FAKE_KOBOLD_PID=pid_f, FAKE_OLLAMA_LOG=oll_f)
    r = run("ai-load", ["muse-525m-aidungeon-Q8_0.gguf", "1500"], E2)
    args = json.load(open(args_f))
    check("launch success verified by API", r.returncode == 0 and "Kobold up" in r.stdout, r.stdout + r.stderr)
    check("explicit ctx respected", args[args.index("--contextsize") + 1] == "1500", args)
    check("--quantkv 1 always", args[args.index("--quantkv") + 1] == "1", args)
    check("ollama model stopped", "stop stheno-8b" in open(oll_f).read())
    # already running same / different (non-interactive)
    r = run("ai-load", ["muse-525m-aidungeon-Q8_0.gguf"], E2)
    check("same model already up, no ctx claim",
          r.returncode == 0 and "already up" in r.stdout and "ctx" not in r.stdout, r.stdout)
    r = run("ai-load", ["unholy-v2-13b.Q4_K_M.gguf"], E2)
    check("different non-interactive refused", r.returncode == 1 and "ai-stop" in r.stdout, r.stdout)
    kill_pidfile(pid_f); time.sleep(0.3)

    # death detection
    port = free_port()
    t0 = time.time()
    r = run("ai-load", ["unholy-v2-13b.Q4_K_M.gguf"],
            env_for(port, FAKE_KOBOLD_MODE="die"))
    check("death detected fast", time.time() - t0 < 10 and r.returncode == 1, r.stdout)
    check("death shows CUDA OOM lines", "out of memory" in r.stdout and "signal" in r.stdout, r.stdout)

    # timeout
    port = free_port(); pid_f = os.path.join(d, "hangpid")
    t0 = time.time()
    r = run("ai-load", ["muse-525m-aidungeon-Q8_0.gguf"],
            env_for(port, FAKE_KOBOLD_MODE="hang", AI_LOAD_TIMEOUT="2",
                    FAKE_KOBOLD_PID=pid_f))
    alive = True
    try: os.kill(int(open(pid_f).read()), 0)
    except ProcessLookupError: alive = False
    check("timeout nonzero, prompt, child stopped",
          r.returncode == 1 and time.time() - t0 < 15 and not alive, r.stdout)

    # preflight refusal: the WildLifeC case
    port = free_port(); args_f = os.path.join(d, "never-args")
    r = run("ai-load", ["deepseek-r1-distill-qwen-14b.gguf"],
            env_for(port, FAKE_GPU_FREE="3267", FAKE_KOBOLD_ARGS=args_f,
                    FAKE_GPU_APPS="463673, Z:\\home\\tsumi\\go\\wild\\WildLifeC-Win64-Shipping.exe, 7468\n3703, /usr/bin/kwin_wayland, 127"))
    check("preflight refuses", r.returncode == 1 and "3267" in r.stdout, r.stdout)
    check("game hog refuses even at smallest context",
          "even at the smallest context 1024" in r.stdout and "reduced" not in r.stdout,
          r.stdout)
    check("preflight names the game", "WildLifeC" in r.stdout and "7468" in r.stdout, r.stdout)
    check("no launch attempted", not os.path.exists(args_f))
    r = run("ai-load", ["unholy-v2-13b.Q4_K_M.gguf", "32768"],
            env_for(free_port(), FAKE_GPU_FREE="11127", FAKE_KOBOLD_ARGS=args_f))
    check("explicit huge ctx preflighted + train warning",
          r.returncode == 1 and "trained context" in r.stdout and not os.path.exists(args_f), r.stdout)
    # marginal model: nominal 24576 needs 11158, actual free 11127
    args_f, pid_f = os.path.join(d, "shrink-args"), os.path.join(d, "shrinkpid")
    r = run("ai-load", ["qwen3-14b-abliterated-Q4_K_M.gguf"],
            env_for(free_port(), FAKE_GPU_FREE="11127", FAKE_KOBOLD_MODE="serve",
                    FAKE_KOBOLD_ARGS=args_f, FAKE_KOBOLD_PID=pid_f))
    args = json.load(open(args_f)) if os.path.exists(args_f) else []
    check("marginal nominal auto-shrinks and launches",
          r.returncode == 0 and "Kobold up" in r.stdout, r.stdout + r.stderr)
    check("auto-shrink line names old/new/free",
          "Context reduced from 24576 to 16384 because only 11127 MiB" in r.stdout,
          r.stdout)
    check("fake Kobold got 16384",
          "--contextsize" in args and args[args.index("--contextsize") + 1] == "16384",
          args)
    kill_pidfile(pid_f); time.sleep(0.3)
    # explicit context is never silently shrunk
    args_f = os.path.join(d, "explicit-never-args")
    r = run("ai-load", ["qwen3-14b-abliterated-Q4_K_M.gguf", "24576"],
            env_for(free_port(), FAKE_GPU_FREE="11127", FAKE_KOBOLD_ARGS=args_f,
                    FAKE_GPU_APPS="3703, /usr/bin/kwin_wayland, 127"))
    check("explicit marginal ctx refuses, no launch",
          r.returncode == 1 and "11158" in r.stdout and "11127" in r.stdout
          and "reduced" not in r.stdout and not os.path.exists(args_f), r.stdout)
    # fallback metadata: assumed KV scales, so auto-shrink works there too
    args_f, pid_f = os.path.join(d, "fb-args"), os.path.join(d, "fbpid")
    r = run("ai-load", ["broken.gguf"],
            env_for(free_port(), FAKE_GPU_FREE="7000", FAKE_KOBOLD_MODE="serve",
                    FAKE_KOBOLD_ARGS=args_f, FAKE_KOBOLD_PID=pid_f))
    args = json.load(open(args_f)) if os.path.exists(args_f) else []
    check("fallback model auto-shrinks 8192 to 4096",
          r.returncode == 0 and "Context reduced from 8192 to 4096" in r.stdout
          and "--contextsize" in args
          and args[args.index("--contextsize") + 1] == "4096", r.stdout)
    kill_pidfile(pid_f); time.sleep(0.3)
    # lagging VRAM release (live 2026-12-14 switch bug): API down but the
    # old model resident for a few polls, then free — must load at nominal,
    # not refuse or shrink. Stopped Ollama model triggers the same wait
    # path as a stopped Kobold.
    args_f, pid_f = os.path.join(d, "lag-args"), os.path.join(d, "lagpid")
    r = run("ai-load", ["Rocinante-12B-v1.1.Q5_K_M.gguf"],
            env_for(free_port(), FAKE_KOBOLD_MODE="serve",
                    FAKE_KOBOLD_ARGS=args_f, FAKE_KOBOLD_PID=pid_f,
                    FAKE_SMI_STATE=os.path.join(d, "smi-lag"),
                    FAKE_GPU_FREE_SEQ="1073;;1073;;1073;;1073;;11095",
                    AI_VRAM_STABLE="2"))
    args = json.load(open(args_f)) if os.path.exists(args_f) else []
    check("lagging VRAM release waits, loads nominal",
          r.returncode == 0 and "Waiting" in r.stdout and "Kobold up" in r.stdout
          and "reduced" not in r.stdout and "--contextsize" in args
          and args[args.index("--contextsize") + 1] == "24576",
          r.stdout + r.stderr)
    kill_pidfile(pid_f); time.sleep(0.3)
    # VRAM never releases: bounded wait, then refuse with no launch
    args_f = os.path.join(d, "stuck-never-args"); t0 = time.time()
    r = run("ai-load", ["Rocinante-12B-v1.1.Q5_K_M.gguf"],
            env_for(free_port(), FAKE_GPU_FREE="1073", FAKE_KOBOLD_ARGS=args_f,
                    FAKE_GPU_APPS="2277549, [No data], 10020\n"
                                  "3703, /usr/bin/kwin_wayland, 80"))
    check("VRAM never releases: bounded refusal, no launch",
          r.returncode == 1 and time.time() - t0 < 10 and "Waiting" in r.stdout
          and "1073" in r.stdout and "10020" in r.stdout
          and not os.path.exists(args_f), r.stdout)
    # stopped pid gone but the game remains: refuse at once, naming the
    # game, even with a huge wait budget (WildLifeC behavior preserved)
    game = "463673, Z:\\home\\tsumi\\go\\wild\\WildLifeC-Win64-Shipping.exe, 7468"
    both = "4242, /usr/bin/ollama, 5000\n" + game
    args_f = os.path.join(d, "hog-never-args"); t0 = time.time()
    r = run("ai-load", ["deepseek-r1-distill-qwen-14b.gguf"],
            env_for(free_port(), FAKE_GPU_FREE="3267", FAKE_KOBOLD_ARGS=args_f,
                    FAKE_SMI_STATE=os.path.join(d, "smi-hog"),
                    FAKE_GPU_APPS_SEQ=both + ";;" + both + ";;" + game,
                    AI_VRAM_WAIT="30", AI_VRAM_STABLE="30"))
    check("stopped pid gone, game hog still refuses fast",
          r.returncode == 1 and time.time() - t0 < 10 and "WildLifeC" in r.stdout
          and "even at the smallest context 1024" in r.stdout
          and not os.path.exists(args_f), r.stdout)
    # cold load (nothing stopped) never waits, even when short of nominal
    args_f, pid_f = os.path.join(d, "cold-args"), os.path.join(d, "coldpid")
    t0 = time.time()
    r = run("ai-load", ["qwen3-14b-abliterated-Q4_K_M.gguf"],
            env_for(free_port(), FAKE_GPU_FREE="11127", FAKE_KOBOLD_MODE="serve",
                    FAKE_KOBOLD_ARGS=args_f, FAKE_KOBOLD_PID=pid_f,
                    FAKE_OLLAMA_EMPTY="1",
                    AI_VRAM_WAIT="30", AI_VRAM_STABLE="30"))
    check("cold load no extra wait",
          r.returncode == 0 and time.time() - t0 < 10
          and "Waiting" not in r.stdout
          and "Context reduced from 24576 to 16384" in r.stdout, r.stdout)
    kill_pidfile(pid_f); time.sleep(0.3)
    # nvidia-smi missing -> note + proceed (die mode proves launch was tried)
    r = run("ai-load", ["muse-525m-aidungeon-Q8_0.gguf"],
            env_for(free_port(), AI_NVIDIA_SMI="/nonexistent/nvidia-smi",
                    FAKE_KOBOLD_MODE="die"))
    check("missing nvidia-smi noted, proceeds",
          "skipping VRAM preflight" in r.stdout and "died" in r.stdout, r.stdout)

    print("== interactive switch (pty) ==")
    port = free_port()
    old_pid, new_pid = os.path.join(d, "oldpid"), os.path.join(d, "newpid")
    old_env = env_for(port, FAKE_KOBOLD_MODE="serve", FAKE_KOBOLD_PID=old_pid)
    old = subprocess.Popen([os.path.join(bins, "koboldcpp"), "--model",
                            os.path.join(models, "muse-525m-aidungeon-Q8_0.gguf"),
                            "--port", str(port)], env=old_env,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(50):
        try:
            socket.create_connection(("127.0.0.1", port), 0.2).close(); break
        except OSError: time.sleep(0.1)
    # Ollama empty + lagging free VRAM: the stopped Kobold alone must
    # trigger the release wait (the exact live switch case).
    E3 = env_for(port, FAKE_KOBOLD_MODE="serve", FAKE_KOBOLD_PID=new_pid,
                 FAKE_OLD_PID=old_pid, AI_STOP_TIMEOUT="5",
                 FAKE_OLLAMA_EMPTY="1", AI_VRAM_STABLE="2",
                 FAKE_SMI_STATE=os.path.join(d, "smi-switch"),
                 FAKE_GPU_FREE_SEQ="1073;;1073;;1073;;11095")
    master, slave = pty.openpty()
    proc = subprocess.Popen([sys.executable, os.path.join(HERE, "ai-load"),
                             "sex_roleplay-3.2-1b.gguf"], env=E3,
                            stdin=slave, stdout=slave, stderr=slave, close_fds=True)
    os.close(slave); out = b""; sent = False; deadline = time.time() + 30
    while time.time() < deadline:
        rl, _, _ = select.select([master], [], [], 0.2)
        if rl:
            try: out += os.read(master, 4096)
            except OSError: break
        if b"[y/N]" in out and not sent:
            os.write(master, b"y\n"); sent = True
        if proc.poll() is not None and not rl: break
    proc.wait(timeout=10); text = out.decode(errors="replace")
    check("interactive y stops old, waits for VRAM, loads new",
          proc.returncode == 0 and "Stopped" in text and "Waiting" in text
          and "Kobold up" in text, text)
    kill_pidfile(new_pid)
    if old.poll() is None: old.kill()

print("\n%d pass, %d fail" % (PASS, FAIL))
sys.exit(1 if FAIL else 0)

#!/usr/bin/env python3
"""Independent adversarial tests for ../ai-menu. Temp HOME, fakes, loopback only."""
import contextlib, fcntl, hashlib, http.client, io, json, os, pty, re, select
import signal, socket, struct, subprocess, sys, tarfile, tempfile, termios, threading, time
from importlib.machinery import SourceFileLoader

HERE = os.path.dirname(os.path.abspath(__file__))
PRODUCT = os.path.join(HERE, "..", "ai-menu")
ROOT = os.environ.get("ADV_ROOT") or tempfile.mkdtemp(prefix="mitsumi-adv-")
HOME = os.path.join(ROOT, "home"); BIN = os.path.join(ROOT, "bin")
CFG = os.path.join(HOME, ".config", "ai-model")
for d in (HOME, BIN, CFG, os.path.join(HOME, ".local", "bin"),
          os.path.join(HOME, "ai", "downloads"), os.path.join(HOME, "ai", "backups", "restore-points")):
    os.makedirs(d, exist_ok=True)
os.environ.update({
    "ADV_ROOT": ROOT, "HOME": HOME, "AI_HOME": HOME, "AI_CONFIG_DIR": CFG,
    "AI_STATE_FILE": os.path.join(CFG, "current"), "AI_TAGS_FILE": os.path.join(CFG, "tags.json"),
    "AI_MODEL_GUIDE": os.path.join(CFG, "MODEL-GUIDE.md"), "AI_DISPLAY_FILE": os.path.join(CFG, "display.json"),
    "AI_DOCTOR_FILE": os.path.join(CFG, "last-doctor.txt"), "AI_DECK_STATE": os.path.join(CFG, "deck.json"),
    "AI_BLACK_BOX": os.path.join(CFG, "black-box.jsonl"), "AI_MODEL_MEMORY": os.path.join(CFG, "model-memory.json"),
    "AI_PROFILES_FILE": os.path.join(CFG, "profiles.json"), "AI_DOWNLOADS_FILE": os.path.join(CFG, "downloads.json"),
    "AI_MODES_FILE": os.path.join(CFG, "modes.json"), "AI_INHIBIT_STATE": os.path.join(CFG, "inhibit.pid"),
    "AI_NIGHT_STATE": os.path.join(CFG, "night-mode.json"), "AI_BENCH_LOG": os.path.join(CFG, "benchmarks.log"),
    "AI_RESTORE_DIR": os.path.join(HOME, "ai", "backups", "restore-points"),
    "AI_LOAD_BIN": os.path.join(BIN, "ai-load"), "AI_PROBE_TIMEOUT": "0.05", "AI_SERVICE_WAIT": "0.2",
    "AI_KILL_WAIT": "0.3", "AI_POPOUT_TIMEOUT": "2", "PATH": BIN + ":/usr/bin:/bin",
    "AI_KOBOLD_URL": "http://127.0.0.1:9", "AI_TAVERN_URL": "http://127.0.0.1:9",
    "AI_KOKORO_URL": "http://127.0.0.1:9", "AI_INNKEEPER_URL": "http://127.0.0.1:9",
    "AI_OLLAMA_URL": "http://127.0.0.1:9", "AI_EGRESS_URL": "http://127.0.0.1:9/",
})
for v in ("AI_NVIDIA_SMI","AI_PACTL","AI_WPCTL","AI_UPSC","AI_KSCREEN","AI_SYSTEMCTL","AI_SUDO",
          "AI_PODMAN","AI_JOURNALCTL","AI_RPM_OSTREE","AI_FLATPAK","AI_PKILL","AI_OLLAMA_BIN",
          "AI_TIMEDATECTL","AI_SS","AI_CURL","AI_SYSTEMD_INHIBIT","AI_BLUETOOTHCTL","AI_SMARTCTL",
          "AI_HF_BIN","AI_QRENCODE","AI_STEAM_BIN"):
    os.environ[v] = os.path.join(BIN, "missing-" + v.lower())

def script(name, body):
    p = os.path.join(BIN, name)
    with open(p, "w") as f: f.write("#!/usr/bin/env python3\n" + body)
    os.chmod(p, 0o755); return p
if not os.path.exists(os.path.join(BIN, "ai-load")):
    script("ai-load", "print('[]')\n")
m = SourceFileLoader("aimenu_adv", PRODUCT).load_module()
RESULTS = []
def check(name, fn):
    try:
        r = fn(); ok, detail = (r if isinstance(r, tuple) else (bool(r), ""))
    except Exception as e:
        ok, detail = False, "%s: %s" % (type(e).__name__, e)
    RESULTS.append((bool(ok), name, str(detail)))
    print("%s %s%s" % ("PASS" if ok else "FAIL", name, (" -- " + str(detail)) if detail and not ok else ""))
def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    mode = "wb" if isinstance(data, bytes) else "w"
    with open(path, mode) as f: f.write(data if isinstance(data, (str, bytes)) else json.dumps(data))
def read(path):
    with open(path) as f: return f.read()
@contextlib.contextmanager
def patch(**kw):
    old = {k: getattr(m, k) for k in kw}
    for k, v in kw.items(): setattr(m, k, v)
    try: yield
    finally:
        for k, v in old.items(): setattr(m, k, v)
def quiet(fn, *a, **kw):
    out = io.StringIO()
    with contextlib.redirect_stdout(out): r = fn(*a, **kw)
    return r, out.getvalue()
def answers(*vals):
    it = iter(vals); return lambda prompt="": next(it)
def model(rel="a/Model.gguf", **kw):
    d = {"rel": rel, "name": os.path.basename(rel), "ctx": 8192, "size_bytes": 123456789, "copies": []}
    d.update(kw); return d
def status(**kw):
    d = {"kobold": (True, "Model"), "tavern": True, "kokoro": False, "innkeeper": True,
         "ollama": False, "vram": (1000, 12000, 11000), "hog": None}; d.update(kw); return d
def snap(**kw):
    d = {"cap": 130.0, "temp": 50.0, "ups": "charge 100%", "disk": "10 GiB free / 100",
         "picked": "Model", "running": "Model", "mode": "play", "clock": "Tue 12:00:00",
         "keep_awake": False}; d.update(kw); return d
def reset():
    for n in ("deck.json","black-box.jsonl","model-memory.json","profiles.json","downloads.json",
              "modes.json","tags.json","display.json","inhibit.pid","night-mode.json","benchmarks.log","current"):
        p = os.path.join(CFG, n)
        if os.path.islink(p) or os.path.isfile(p): os.remove(p)
    m._models = []; m._SYS_DL_PROCS.clear(); m.ST.on = False; m.DISPLAY_MODE = "auto"
    m.OUTPUT_MODE = "auto"; m.NO_BANNER = False; m.CHILD_MODE = False
ANSI = re.compile(r"\033(?:\[[0-?]*[ -/]*[@-~]|\]8;;[^\033\a]*(?:\033\\|\a))")
def plain(s): return ANSI.sub("", s)

# ---------- layout ----------
def layout_tests():
    reset(); m.ST.on = True; m.DISPLAY_MODE = "full"
    sizes = [(10,2),(10,5),(23,7),(40,10),(63,15),(64,16),(77,24),(78,25),(91,34),(92,35),
             (99,35),(100,36),(149,35),(150,35),(151,36),(200,60),(500,80),(78,45),(92,44)]
    def matrix():
        bad=[]
        for c,r in sizes:
            lines,meta=m.main_screen(status(),[model()],"tip "*30,c,r,cockpit=snap())
            f=m.fitted_frame(lines,"> ","x"*600,c,r)
            if len(f)!=r or any(m.visible_width(x)>c-1 for x in f): bad.append((c,r,len(f),max(m.visible_width(x) for x in f)))
        return not bad, bad
    check("main fitted exact rows/widths awkward matrix", matrix)
    def tiny():
        out=[]
        for c,r in [(1,1),(5,1),(9,2),(10,1)]:
            lines,_=m.main_screen(status(),[],"tip",c,r)
            f=m.fitted_frame(lines,"> ","abc",c,r); out.append((c,r,len(f),max([m.visible_width(x) for x in f]+[0])))
        return all(n==r and w<max(c,1) for c,r,n,w in out), out
    check("main fitted 1-row/sub-10-col terminal exact, no wrap", tiny)
    def cockpit_bounds():
        got={}
        for c,r in [(149,35),(150,34),(150,35),(150,60),(300,35)]:
            lines,meta=m.main_screen(status(),[model()],"tip",c,r,cockpit=snap())
            f=m.fitted_frame(lines,"> ","",c,r)
            got[(c,r)]=(meta.get("layout"),len(f),max(m.visible_width(x) for x in f),"COCKPIT" in plain("\n".join(f)))
        ok=got[(150,35)][0]=="cockpit" and got[(149,35)][0]!="cockpit" and got[(150,34)][0]!="cockpit" \
           and all(v[1]==r and v[2]<=c-1 for (c,r),v in got.items())
        return ok, got
    check("cockpit thresholds 149/150 x 34/35 exact", cockpit_bounds)
    def cockpit_hostile():
        s=snap(running="界"*100,picked="e\u0301"*100,ups="x"*200,mode=["weird"],cap=None,temp=None)
        lines,_=m.main_screen(status(vram=None),[],"界"*100,150,35,cockpit=s)
        f=m.fitted_frame(lines,"> ","界"*100,150,35)
        return len(f)==35 and max(m.visible_width(x) for x in f)<=149, max(m.visible_width(x) for x in f)
    check("cockpit wide/combining/long values clipped", cockpit_hostile)
    def attract_matrix():
        bad=[]
        for c,r in [(10,2),(23,4),(24,5),(40,10),(79,25),(80,26),(150,35),(500,80)]:
            f=m.attract_screen(c,r,{"running":"界"*80,"picked":"x"*200,"vram":"1/2","services":"y"*100,"models":"3"},tick=6)
            if len(f)!=r or any(m.visible_width(x)>c-1 for x in f): bad.append((c,r,len(f),max(m.visible_width(x) for x in f)))
        return not bad,bad
    check("attract exact rows/widths matrix", attract_matrix)
    def attract_plain():
        m.ST.on=False
        f=m.attract_screen(80,26,{"running":"Model","picked":"a.gguf"},tick=1)
        return all(x.isascii() and "\033" not in x for x in f), repr(f[:3])
    check("attract plain pure ASCII", attract_plain)
    m.ST.on=True
    def long_search():
        lines,_=m.model_list_screen([model("x/"+"n"*200+".gguf")],"Search: "+"q"*500,{},None,None,60,12)
        f=m.fitted_frame(lines,"> ","",60,12)
        return len(f)==12 and max(m.visible_width(x) for x in f)<=59
    check("500-char search title/model frame cannot wrap", long_search)
    def paging():
        seen=set(); page=0
        while True:
            lines,meta=m.main_screen(status(),[],"tip",40,10,page=page)
            seen |= set(re.findall(r"(?m)^\s*(\d{1,2})\s",plain("\n".join(lines))))
            if page+1>=meta["pages"]: break
            page+=1
        return set(str(i) for i in range(21))<=seen, sorted(seen,key=int)
    check("tiny main paging still exposes stable 0-20", paging)
    def boundaries():
        vals={}
        for c,r in [(78,45),(92,35),(92,25),(91,35),(92,24)]:
            vals[(c,r)]=m.main_screen(status(),[],"t",c,r)[1]["layout"]
        return vals[(78,45)]=="big-single" and vals[(92,35)]=="big-two" and vals[(92,25)]=="compact-two",vals
    check("big/compact layout boundaries", boundaries)
    def esc_data():
        m.ST.on=False; evil="\033]52;c;RkFLRQ==\aModel"
        lines,_=m.header_lines(status(kobold=(True,evil)),[],78,reserve=True)
        return "\033" not in "\n".join(lines), repr(lines[1])
    check("plain header neutralizes Kobold OSC52/model escapes", esc_data)

# ---------- PTY / plain subprocess ----------
def pty_child(scenario):
    m.ST.on=True; m.DISPLAY_MODE="full"; tick=[0]
    def build(c,r): return ["SIZE %dx%d TICK %d"%(c,r,tick[0])],{}
    def refresh(): tick[0]+=1
    try:
        c,_=m.fitted_ask(build,refresh=refresh if scenario=="refresh" else None,refresh_seconds=0.2)
        sys.stdout.write("\nRESULT %r\n"%c)
    except m.Quit:
        sys.stdout.write("\nQUIT-CLEAN\n")
    sys.stdout.flush(); return 0
def run_pty(scenario="basic", cols=60, rows=12):
    master,slave=pty.openpty()
    fcntl.ioctl(slave,termios.TIOCSWINSZ,struct.pack("HHHH",rows,cols,0,0))
    env=dict(os.environ,TERM="xterm-256color"); env.pop("NO_COLOR",None)
    p=subprocess.Popen([sys.executable,os.path.abspath(__file__),"--pty",scenario],
                       stdin=slave,stdout=slave,stderr=slave,env=env,close_fds=True)
    os.close(slave); return p,master
def drain(fd,seconds=0.5,until=None):
    out=b""; end=time.time()+seconds
    while time.time()<end:
        r,_,_=select.select([fd],[],[],0.05)
        if r:
            try: data=os.read(fd,65536)
            except OSError: break
            if not data: break
            out+=data
            if until and until in out: break
    return out
def finish(p,fd):
    if p.poll() is None: p.kill()
    p.wait(timeout=3); os.close(fd)
def pty_tests():
    def resize():
        p,fd=run_pty(); out=drain(fd,1,b"SIZE 60x12"); os.write(fd,b"abc"); time.sleep(.1); out+=drain(fd,.2)
        fcntl.ioctl(fd,termios.TIOCSWINSZ,struct.pack("HHHH",35,150,0,0)); p.send_signal(signal.SIGWINCH)
        out+=drain(fd,1,b"SIZE 150x35"); os.write(fd,b"\n"); out+=drain(fd,1,b"RESULT")
        ok=b"SIZE 150x35" in out and b"RESULT 'abc'" in out; finish(p,fd); return ok,out[-300:]
    check("PTY SIGWINCH redraw preserves typed input",resize)
    def arrow():
        p,fd=run_pty(); drain(fd,1,b"SIZE"); os.write(fd,b"\x1b[Aq\n"); out=drain(fd,0.8,b"RESULT")
        ok=b"RESULT 'q'" in out; finish(p,fd); return ok,out[-200:]
    check("PTY arrow key does not swallow typed-ahead q+Enter",arrow)
    def editing():
        p,fd=run_pty(); drain(fd,1,b"SIZE"); os.write(fd,"junk\x15éx\x7f\n".encode()); out=drain(fd,1,b"RESULT")
        ok="RESULT 'é'".encode() in out; finish(p,fd); return ok,out[-200:]
    check("PTY UTF-8 + Ctrl-U + backspace",editing)
    def ctrlc():
        p,fd=run_pty(); drain(fd,1,b"SIZE"); os.write(fd,b"\x03"); out=drain(fd,1,b"QUIT-CLEAN")
        ok=b"QUIT-CLEAN" in out; finish(p,fd); return ok,out[-200:]
    check("PTY Ctrl-C clean Quit",ctrlc)
    def refresh():
        p,fd=run_pty("refresh"); drain(fd,1,b"SIZE"); os.write(fd,b"a"); out=drain(fd,1,b"TICK 1")
        os.write(fd,b"\n"); out+=drain(fd,1,b"RESULT"); ok=b"TICK 1" in out and b"RESULT 'a'" in out
        finish(p,fd); return ok,out[-200:]
    check("PTY cockpit-style refresh preserves typed input",refresh)
    def non_tty():
        reset(); r=subprocess.run([sys.executable,PRODUCT,"--plain"],input="q\n",text=True,
                                  capture_output=True,timeout=10,env=os.environ)
        return r.returncode==0 and "\033" not in r.stdout and r.stdout.isascii() and "MiTSUMi" in r.stdout,(r.returncode,r.stderr[-200:])
    check("non-tty --plain pure ASCII, no alt screen",non_tty)
    def upper_q():
        reset(); r=subprocess.run([sys.executable,PRODUCT,"--plain"],input="Q\nq\n",text=True,
                                  capture_output=True,timeout=10,env=os.environ)
        return "> ?" not in r.stdout,"qmark=%s menus~%d"%("> ?" in r.stdout,r.stdout.count("tip:"))
    check("main uppercase Q quits like other case-insensitive keys",upper_q)
    def eof():
        reset(); r=subprocess.run([sys.executable,PRODUCT,"--plain"],input="",text=True,
                                  capture_output=True,timeout=10,env=os.environ)
        return r.returncode==0 and "Traceback" not in r.stderr,r.stderr[-200:]
    check("non-tty EOF clean",eof)

# ---------- corrupt state / secrets ----------
def state_tests():
    def display():
        reset(); write(m.DISPLAY_FILE,{"display":["full"],"output":7}); return m.load_display_prefs()==("auto","auto")
    check("display wrong types default",display)
    def recents():
        reset(); write(m.DECK_STATE_FILE,{"recents":123}); m.record_action("main:1","Start"); return True
    check("deck recents=int does not crash record_action",recents)
    def favs():
        reset(); write(m.DECK_STATE_FILE,{"favorites":123,"recents":[]}); return isinstance(m.palette_search(""),list)
    check("deck favorites=int does not crash palette",favs)
    def tags():
        reset(); write(m.TAGS_FILE,{"models":["a/Model.gguf"]}); return isinstance(m.tag_entry(model(),m.load_tags()),dict)
    check("tags models=list does not crash picker",tags)
    def models_dict():
        reset(); write(m.STATE,"a.gguf\n"); m._models={"rel":"a.gguf"}; lines,_=m.header_lines(status(),m.get_models(),78,True); return bool(lines)
    check("ai-load JSON object (not list) does not crash header",models_dict)
    def model_fields():
        reset(); write(m.STATE,"a.gguf\n"); lines,_=m.header_lines(status(),[{"rel":"a.gguf","name":"a.gguf","ctx":"many","size_bytes":"big"}],78,True); return bool(lines)
    check("ai-load wrong-type ctx/size does not crash header",model_fields)
    def modes_corrupt():
        reset(); write(m.MODES_FILE,"{bad"); cfg,w,s=m._load_modes_config(); return s=="corrupt" and read(m.MODES_FILE)=="{bad"
    check("corrupt modes defaults + untouched",modes_corrupt)
    def profiles_corrupt():
        reset(); write(m.PROFILES_FILE,"{bad"); ok,_=quiet(m._save_profiles,{}); return not ok and read(m.PROFILES_FILE)=="{bad"
    check("corrupt profiles save refused + untouched",profiles_corrupt)
    def memory_corrupt():
        reset(); write(m.MODEL_MEMORY_FILE,"{bad"); return m.update_model_memory(model(),favorite=True) is None and read(m.MODEL_MEMORY_FILE)=="{bad"
    check("corrupt model memory untouched",memory_corrupt)
    def downloads_dup():
        reset(); row={"id":"x","repo":"o/r","filename":"a.gguf","dest":HOME+"/ai/downloads"}
        write(m.DOWNLOADS_FILE,{"items":[row,row]}); before=read(m.DOWNLOADS_FILE)
        return m._sys_dl_add("o/r","b.gguf")[0] is None and read(m.DOWNLOADS_FILE)==before
    check("duplicate download rows refused + untouched",downloads_dup)
    def bench():
        reset(); write(os.environ["AI_BENCH_LOG"],'"not-a-row"\n{"when":"x","model":"M","tok_s":"fast"}\n')
        with patch(_kobold=lambda:(False,None)): quiet(m.benchmark)
        return True
    check("benchmark wrong-type history rows do not crash",bench)
    def idle_nan():
        reset(); write(m.DECK_STATE_FILE,'{"attract_idle_minutes": NaN}'); return m.attract_idle_seconds()==0
    check("attract idle NaN treated off",idle_nan)
    def kobold_int():
        class R(io.BytesIO):
            def __enter__(self): return self
            def __exit__(self,*a): pass
        old=m.urllib.request.urlopen; m.urllib.request.urlopen=lambda *a,**k:R(b'{"result":123}')
        try: return m._kobold()==(True,None),m._kobold()
        finally: m.urllib.request.urlopen=old
    check("Kobold result=int does not crash probe",kobold_int)
    def brightness_shape():
        fake=subprocess.CompletedProcess([],0,stdout='{"outputs":["x", {"name":null,"brightness":true}]}',stderr="")
        with patch(capture=lambda *a,**k:fake): return m._brightness() is None
    check("kscreen wrong-type outputs/bool brightness safe",brightness_shape)
    def blackbox_lines():
        reset(); write(m.BLACK_BOX_FILE,'bad\n[]\n{"id":"1","summary":"ok"}\n'); return len(m.black_box_events())==1
    check("black box corrupt/non-dict lines skipped",blackbox_lines)
    S="FAKESECRET123456"
    check("redact Authorization Bearer",lambda:(S not in m.redact("Authorization: Bearer "+S),m.redact("Authorization: Bearer "+S)))
    check("redact JSON-string token",lambda:(S not in m.redact('{"token": "%s"}'%S),m.redact('{"token": "%s"}'%S)))
    check("redact bare hf_ token",lambda:(S not in m.redact("hf_"+S),m.redact("hf_"+S)))
    check("redact URL query + key",lambda:S not in json.dumps(m.redact({"u":"http://x/?t="+S,"api_key":S})))
    def deck_label():
        reset(); m.record_action("profile:x","Profile token="+S); return S not in read(m.DECK_STATE_FILE),read(m.DECK_STATE_FILE)
    check("record_action label secret not persisted in deck.json",deck_label)
    def bb_print():
        reset(); _,out=quiet(m._sys_black_box_print,[{"when":"now","kind":"x","summary":"token="+S}])
        return S not in out,out
    check("black-box list redacts pre-existing secret summary",bb_print)
    def doctor_esc():
        reset()
        with patch(probe_all=lambda:status(kobold=(True,"\033]52;c;RkFLRQ==\aM")),_hogs=lambda:[],
                   _gpu_extra=lambda:(None,None),_ups=lambda:None,_timezone=lambda:"UTC",
                   _sound=lambda:None,_inhibit_pid=lambda:None):
            t=m.doctor_text()
        return "\033" not in t,repr(t.splitlines()[1])
    check("Doctor 'no ANSI ever' vs hostile model name",doctor_esc)

# ---------- downloads / palette injection ----------
def fake_hf(body=None):
    return script("hf", body or (
        "import json,os,sys\n"
        "open(%r,'w').write(json.dumps(sys.argv[1:]))\n"%os.path.join(ROOT,"hf-argv.json")+
        "dest=sys.argv[sys.argv.index('--local-dir')+1]; p=os.path.join(dest,sys.argv[3])\n"
        "os.makedirs(os.path.dirname(p),exist_ok=True); open(p,'wb').write(b'model')\n"))
def download_tests():
    def traversal():
        reset(); cases=[("o/r","../x.gguf",None),("o/r","/x.gguf",None),("o/r","a//b.gguf",None),
            ("o/r","x.gguf",ROOT+"/outside"),("o/r","x.gguf",HOME+"/.config/ai-model"),
            ("o/r","x.gguf",HOME+"/.local/bin"),("../r","x.gguf",None),("https://x/r","x.gguf",None)]
        return all(not m.validate_download(*c)["ok"] for c in cases),[m.validate_download(*c) for c in cases]
    check("download traversal/guarded/URL refused",traversal)
    def symlink_dest():
        reset(); outside=os.path.join(ROOT,"outside"); os.makedirs(outside,exist_ok=True)
        link=os.path.join(HOME,"ai","escape")
        if not os.path.islink(link): os.symlink(outside,link)
        sub=os.path.join(HOME,"ai","downloads","sub")
        if not os.path.islink(sub): os.symlink(outside,sub)
        return not m.validate_download("o/r","x.gguf",link)["ok"] and not m.validate_download("o/r","sub/x.gguf")["ok"]
    check("download symlink dest/subdir escape refused",symlink_dest)
    def traps():
        cases=[("o/kokoro","m.gguf"),("o/r","voices.gguf"),("o/r","ggml-base.en.bin"),
               ("o/whisper","model.BIN"),("o/r",".env"),("o/r","id_rsa"),("o/r","x.pem"),("o/r","--token.gguf")]
        return all(not m.validate_download(*c)["ok"] for c in cases),[m.validate_download(*c) for c in cases]
    check("download Kokoro/voice/Whisper/secret/option traps",traps)
    def argv_injection():
        reset(); m.HF_BIN=fake_hf(); pwn=os.path.join(ROOT,"pwn")
        if os.path.exists(pwn): os.remove(pwn)
        fn="$(touch${IFS}"+pwn+").gguf"; item,msg=m._sys_dl_add("o/r",fn)
        if not item: return False,msg
        ok,msg=m.start_download(item["id"]); argv=json.load(open(os.path.join(ROOT,"hf-argv.json")))
        return ok and argv[2]==fn and not os.path.exists(pwn),(argv,msg)
    check("download shell-metachar filename is one argv, no shell",argv_injection)
    def palette_shell():
        reset(); pwn=os.path.join(ROOT,"pwn-palette"); m.palette_search("; touch "+pwn+" $(id)")
        return not os.path.exists(pwn)
    check("palette typed shell text is search only",palette_shell)
    def attempts():
        reset(); m.HF_BIN=fake_hf()
        write(m.DOWNLOADS_FILE,{"items":[{"id":"x","repo":"o/r","filename":"m.gguf",
              "dest":HOME+"/ai/downloads","status":"queued","attempts":"many"}]})
        return m.start_download("x")[0]
    check("download attempts=string does not crash after launching hf",attempts)
    def reused_unrelated():
        reset(); p=subprocess.Popen([sys.executable,"-c","import time;time.sleep(30)"],start_new_session=True)
        try:
            write(m.DOWNLOADS_FILE,{"items":[{"id":"x","repo":"o/r","filename":"m.gguf","dest":HOME+"/ai/downloads","status":"running","pid":p.pid}]})
            m._sys_dl_stop("x"); return p.poll() is None
        finally: p.kill(); p.wait()
    check("download reused unrelated PID not killed",reused_unrelated)
    def reused_matching():
        reset(); p=subprocess.Popen([sys.executable,"-c","import time;time.sleep(30)","download","o/r","m.gguf"],start_new_session=True)
        try:
            write(m.DOWNLOADS_FILE,{"items":[{"id":"x","repo":"o/r","filename":"m.gguf","dest":HOME+"/ai/downloads","status":"running","pid":p.pid}]})
            ok,msg=m._sys_dl_stop("x"); time.sleep(.1)
            return p.poll() is None,("innocent non-hf killed=%s ok=%s %s"%(p.poll() is not None,ok,msg))
        finally:
            if p.poll() is None: p.kill()
            p.wait()
    check("download reused PID identity requires hf executable, not argv words",reused_matching)
    def missing():
        reset(); m.HF_BIN=os.path.join(BIN,"no-hf"); item,_=m._sys_dl_add("o/r","m.gguf")
        ok,msg=m.start_download(item["id"]); return not ok and m.download_queue()[0]["status"]=="queued",msg
    check("missing hf keeps row queued",missing)
    def symlink_output():
        reset(); victim=os.path.join(ROOT,"victim"); write(victim,"x")
        m.HF_BIN=script("hf","import os,sys\nd=sys.argv[sys.argv.index('--local-dir')+1]\n"
                             "p=os.path.join(d,sys.argv[3])\n"
                             "os.path.lexists(p) and os.remove(p)\nos.symlink(%r,p)\n"%victim)
        item,_=m._sys_dl_add("o/r","link.gguf"); ok,msg=m.start_download(item["id"])
        return not ok and m.download_queue()[0]["status"]=="failed",msg
    check("hf exit 0 symlink output not verified complete",symlink_output)
    def term_ignore():
        reset(); m.HF_BIN=script("hf","import signal,time\nsignal.signal(signal.SIGTERM,signal.SIG_IGN)\ntime.sleep(30)\n")
        item,_=m._sys_dl_add("o/r","slow.gguf"); m.start_download(item["id"]); proc=m._SYS_DL_PROCS[item["id"]]
        try:
            ok,msg=m._sys_dl_stop(item["id"]); return not ok and proc.poll() is None,msg
        finally: proc.kill(); proc.wait()
    check("download stop SIGTERM only, ignored TERM reported",term_ignore)
    def duplicate():
        reset(); a,_=m._sys_dl_add("o/r","m.gguf"); b,msg=m._sys_dl_add("o/r","m.gguf")
        return a and b is None,msg
    check("download duplicate queue row refused",duplicate)

# ---------- restore ----------
def archive(name="x.tar.gz", entries=None, members=None, manifest=None):
    entries=entries if entries is not None else [(".config/ai-model/x.json",b"{}",0o600)]
    if manifest is None:
        manifest={"version":1,"created":"now","reason":"t","files":[
            {"path":p,"sha256":hashlib.sha256(d).hexdigest(),"size":len(d),"mode":mode} for p,d,mode in entries]}
    if members is None:
        members=[("MANIFEST.json",json.dumps(manifest).encode(),None)]+[("files/"+p,d,None) for p,d,_ in entries]
    path=os.path.join(m.RESTORE_DIR,name); os.makedirs(m.RESTORE_DIR,exist_ok=True)
    with tarfile.open(path,"w:gz") as t:
        for n,d,kind in members:
            i=tarfile.TarInfo(n)
            if kind=="symlink": i.type=tarfile.SYMTYPE; i.linkname="/etc/passwd"; t.addfile(i)
            elif kind=="hardlink": i.type=tarfile.LNKTYPE; i.linkname="/etc/passwd"; t.addfile(i)
            else: i.size=len(d); i.mode=0o600; t.addfile(i,io.BytesIO(d))
    return path
def restore_tests():
    def unsafe_paths():
        reset(); outs=[]
        for i,p in enumerate(["../x.json","/tmp/x.json",".config/ai-model/../../x.json",
                              ".ssh/id_rsa",".config/ai-model/token.json",".config/ai-model/m.gguf"]):
            outs.append(m._sys_restore_inspect(archive("u%d.tar.gz"%i,[(p,b"{}",0o600)]))[1])
        return all(outs),outs
    check("restore traversal/absolute/ssh/secret/model refused",unsafe_paths)
    def links_dup():
        reset(); e=[(".config/ai-model/x.json",b"{}",0o600)]
        man={"version":1,"files":[{"path":e[0][0],"sha256":hashlib.sha256(b"{}").hexdigest(),"size":2,"mode":0o600}]}
        base=[("MANIFEST.json",json.dumps(man).encode(),None)]
        a=m._sys_restore_inspect(archive("sym.tar.gz",members=base+[("files/"+e[0][0],b"","symlink")]))[1]
        b=m._sys_restore_inspect(archive("hard.tar.gz",members=base+[("files/"+e[0][0],b"","hardlink")]))[1]
        c=m._sys_restore_inspect(archive("dup.tar.gz",members=base+[("files/"+e[0][0],b"{}",None)]*2))[1]
        return all((a,b,c)),(a,b,c)
    check("restore symlink/hardlink/duplicate members refused",links_dup)
    def tamper():
        reset(); p=archive("tamper.tar.gz",[(".config/ai-model/x.json",b"{}",0o600)],
            members=None)
        # rebuild with manifest for {} but member []
        man={"version":1,"files":[{"path":".config/ai-model/x.json","sha256":hashlib.sha256(b"{}").hexdigest(),"size":2,"mode":0o600}]}
        p=archive("tamper.tar.gz",members=[("MANIFEST.json",json.dumps(man).encode(),None),
                                           ("files/.config/ai-model/x.json",b"[]",None)])
        return bool(m._sys_restore_inspect(p)[1])
    check("restore hash tamper refused",tamper)
    def manifest_dup_extra():
        reset(); row={"path":".config/ai-model/x.json","sha256":hashlib.sha256(b"{}").hexdigest(),"size":2,"mode":0o600}
        p=archive("mdup.tar.gz",manifest={"version":1,"files":[row,row]})
        q=archive("extra.tar.gz",members=[("MANIFEST.json",json.dumps({"version":1,"files":[row]}).encode(),None),
                  ("files/.config/ai-model/x.json",b"{}",None),("files/.config/ai-model/y.json",b"{}",None)])
        return bool(m._sys_restore_inspect(p)[1]) and bool(m._sys_restore_inspect(q)[1])
    check("restore duplicate manifest / extra member refused",manifest_dup_extra)
    def float_mode():
        reset(); p=archive("float.tar.gz",[(".config/ai-model/float.json",b"{}",384.0)])
        man,err=m._sys_restore_inspect(p); return bool(err),("inspect accepted mode=%r"%(man["files"][0]["mode"] if man else err))
    check("restore manifest mode=384.0 refused (not chmod crash)",float_mode)
    def bool_size():
        reset(); row={"path":".config/ai-model/x.json","sha256":hashlib.sha256(b"x").hexdigest(),"size":True,"mode":0o600}
        p=archive("bool.tar.gz",manifest={"version":1,"files":[row]},
                  members=[("MANIFEST.json",json.dumps({"version":1,"files":[row]}).encode(),None),
                           ("files/.config/ai-model/x.json",b"x",None)])
        return bool(m._sys_restore_inspect(p)[1]),m._sys_restore_inspect(p)
    check("restore manifest size=true refused",bool_size)
    def parent_symlink():
        reset(); outside=os.path.join(ROOT,"restore-out"); os.makedirs(outside,exist_ok=True)
        link=os.path.join(CFG,"sub")
        if os.path.islink(link): os.remove(link)
        os.symlink(outside,link); p=archive("parent.tar.gz",[(".config/ai-model/sub/x.json",b"{}",0o600)])
        with patch(confirm=lambda t:True): ok,out=quiet(m.restore_point,p)
        os.remove(link); return not ok and not os.path.exists(os.path.join(outside,"x.json")),out
    check("restore symlinked destination parent refused",parent_symlink)
    def outside():
        reset(); p=archive("ok.tar.gz"); q=os.path.join(ROOT,"copy.tar.gz")
        import shutil; shutil.copy(p,q); link=os.path.join(m.RESTORE_DIR,"link.tar.gz")
        if os.path.islink(link): os.remove(link)
        os.symlink(p,link); return bool(m._sys_restore_inspect(q)[1]) and bool(m._sys_restore_inspect(link)[1])
    check("restore outside-dir and symlinked archive refused",outside)
    def old_backup():
        reset(); write(os.path.join(CFG,"x.json"),"old"); write(os.path.join(HOME,".local","bin","ai-test"),"#!/bin/sh\n")
        p=archive("restore.tar.gz",[(".config/ai-model/x.json",b"new",0o600)])
        with patch(confirm=lambda t:True): ok,out=quiet(m.restore_point,p)
        return ok and read(os.path.join(CFG,"x.json"))=="new" and read(os.path.join(CFG,"x.json.old"))=="old",out
    check("restore writes .old + pre-backup and verifies",old_backup)
    def enter_no():
        reset(); write(os.path.join(CFG,"x.json"),"old"); p=archive("no.tar.gz",[(".config/ai-model/x.json",b"new",0o600)])
        with patch(ask=lambda prompt="":""): ok,_=quiet(m.restore_point,p)
        return not ok and read(os.path.join(CFG,"x.json"))=="old"
    check("restore confirm Enter=no",enter_no)
    def secret_content():
        reset(); S="FAKESECRET123456"; write(m.DECK_STATE_FILE,{"note":"token="+S})
        write(os.path.join(HOME,".local","bin","ai-test"),"x")
        p,_=quiet(m.create_restore_point,"t",False)
        with tarfile.open(p) as t: blob=b"".join(t.extractfile(x).read() for x in t.getmembers() if x.isreg())
        return S.encode() not in blob,"secret content in restore archive"
    check("restore point excludes secret content, not just filenames",secret_content)

# ---------- profiles/memory/modes/services ----------
def behavior_tests():
    def profile_traversal():
        reset(); write(m.PROFILES_FILE,{"profiles":{"T":{"model":"../../etc/passwd","launch":"ai-nike","services":[]}}})
        write(m.STATE,"other.gguf\n"); calls=[]
        with patch(get_models=lambda refresh=False:[],_kobold=lambda:(False,None),run=lambda a:calls.append(a) or 0,confirm=lambda t:True):
            ok,out=quiet(m.launch_profile,"T")
        return not ok and not calls,out
    check("profile traversal/unknown model refused",profile_traversal)
    def profile_stale():
        reset(); write(m.PROFILES_FILE,{"profiles":{"T":{"model":"gone.gguf","launch":"ai-nike","services":[]}}})
        write(m.STATE,"gone.gguf\n"); calls=[]
        with patch(get_models=lambda refresh=False:[],_kobold=lambda:(False,None),
                   run=lambda a:calls.append(a) or 0,confirm=lambda t:True,_mode_probe_summary=lambda:None):
            ok,out=quiet(m.launch_profile,"T")
        return not calls,("launched=%s ok=%s %s"%(calls,ok,out))
    check("profile stale model equal to picked is not launched blind",profile_stale)
    def profile_sanitize():
        reset(); write(m.PROFILES_FILE,{"profiles":{"T":{"model":None,"launch":"rm -rf /","services":["kokoro;id"],"context":True}}})
        p=m.load_profiles()["T"]; return p["launch"]=="none" and p["services"]==[] and p["context"] is None,p
    check("profile command/service/context injection sanitized",profile_sanitize)
    def memory_ambig_size():
        data={"models":{"a":{"name":"M.gguf","size_bytes":10},"b":{"name":"M.gguf","size_bytes":10}}}
        return m._ux_memory_match(data,model("z/M.gguf",size_bytes=10))==(None,None)
    check("model memory ambiguous name+size no guess",memory_ambig_size)
    def memory_ambig_alias():
        data={"models":{"a":{"rel":"x/M.gguf","note":"first"},"b":{"rel":"x/M.gguf","note":"second"}}}
        got=m._ux_memory_match(data,model("x/M.gguf")); return got==(None,None),got
    check("model memory ambiguous duplicate rel no first-wins guess",memory_ambig_alias)
    def memory_alias_type():
        reset(); write(m.MODEL_MEMORY_FILE,{"models":{"rel:x/M.gguf":{"rel":"x/M.gguf","aliases":"old.gguf"}}})
        e=m.update_model_memory(model("x/M.gguf"),favorite=True)
        return "o" not in e["aliases"] and "old.gguf" in e["aliases"],e["aliases"]
    check("model memory aliases=string not exploded to chars",memory_alias_type)
    def memory_inode():
        data={"models":{"a":{"rel":"x/M.gguf","note":"rel"},"b":{"inode":5,"dev":6,"note":"inode"}}}
        return m._ux_memory_match(data,model("x/M.gguf",inode=5,dev=6))[1]["note"]=="inode"
    check("model memory inode precedence",memory_inode)
    def rating_bool():
        try: m.update_model_memory(model(),rating=True); return False
        except ValueError: return True
    check("model memory rating=true rejected",rating_bool)
    def confirms():
        vals=[]
        for a in ("","yes","n","y","Y"):
            with patch(ask=lambda prompt="",a=a:a): vals.append(m.confirm("x"))
        return vals==[False,False,False,True,True],vals
    check("confirm Enter/yes/n=no, y/Y=yes",confirms)
    def import_confirm():
        reset(); calls=[]
        with patch(fitted_enabled=lambda:False,ask=lambda prompt="":"2",confirm=lambda t:False,
                   run=lambda a:calls.append(a) or 0):
            quiet(m.import_menu)
        return not calls,calls
    check("ai-import move action requires confirm beyond menu number",import_confirm)
    def night_overwrite():
        reset(); write(m.NIGHT_STATE,{"DP":90})
        fake=subprocess.CompletedProcess([],0,stdout="",stderr="")
        with patch(_brightness=lambda:{"DP":30},ask=lambda prompt="":"1",confirm=lambda t:True,capture=lambda *a,**k:fake):
            quiet(m.night_mode)
        return json.load(open(m.NIGHT_STATE))=={"DP":90},read(m.NIGHT_STATE)
    check("night mode re-dim preserves original undo",night_overwrite)
    def night_undo_fail():
        reset(); write(m.NIGHT_STATE,{"DP":90})
        with patch(_brightness=lambda:{"DP":30},ask=lambda prompt="":"2",confirm=lambda t:True,capture=lambda *a,**k:None):
            quiet(m.night_mode)
        return os.path.exists(m.NIGHT_STATE),"undo deleted despite failed kscreen"
    check("night undo failure keeps undo file",night_undo_fail)
    def inhibit_negative():
        reset(); write(m.INHIBIT_STATE,"-1\n"); got=m._inhibit_pid(); return got is None,got
    check("inhibit pid=-1 rejected (read-only check; never signalled)",inhibit_negative)
    def inhibit_reused():
        reset(); p=subprocess.Popen([sys.executable,"-c","import time;time.sleep(30)","sleepy-not-inhibitor"])
        try: write(m.INHIBIT_STATE,str(p.pid)); got=m._inhibit_pid(); return got is None,got
        finally: p.kill(); p.wait()
    check("inhibit reused PID with 'sleep' word rejected",inhibit_reused)
    def restart_survived():
        reset(); calls=[]
        with patch(_kobold=lambda:(True,None),_tcp=lambda u:True,fitted_enabled=lambda:False,
                   ask=answers("1","3",""),confirm=lambda t:True,pause=lambda:None,
                   _svc_action=lambda k,a:calls.append((k,a)),_wait_port=lambda k,w:True):
            quiet(m.services_menu)
        return calls==[("kobold","stop")],calls
    check("service restart does not start second after stop survives",restart_survived)
    def mode_config_injection():
        reset(); write(m.MODES_FILE,{"modes":{"game":{"command":"touch pwn","gpu_cap_watts":"130;id"},
              "work":{"services":["kokoro;id"]},"blackout":{"brightness":999}}})
        cfg,w,_=m._load_modes_config(); return "command" not in json.dumps(cfg) and cfg["modes"]["work"]["services"]==[],cfg
    check("modes.json commands/injection ignored",mode_config_injection)
    def mode_partial():
        reset(); write(m.MODES_FILE,{"modes":{"work":{"services":["kokoro"],"keep_awake":None}}})
        down=status(kobold=(False,None),tavern=False,innkeeper=False,vram=None)
        with patch(probe_all=lambda:down,_inhibit_pid=lambda:None,confirm=lambda t:True,
                   service_change=lambda k,a:(False,"podman failed")):
            ok,out=quiet(m.run_mode,"work")
        return not ok and "FAILED" in out and "Partial" in out,out
    check("mode partial service failure named, not claimed",mode_partial)
    def brightness_partial():
        fake=subprocess.CompletedProcess([],0,stdout="",stderr="")
        with patch(capture=lambda *a,**k:fake,_brightness=lambda:{"DP":30}):
            ok,msg=m.set_brightness_map({"DP":30,"bad name;id":30})
        return not ok,(ok,msg)
    check("brightness invalid screen not silently counted success",brightness_partial)
    def timeout_tool():
        slow=script("slow","import time;time.sleep(2)\n"); t=time.time()
        return m.capture([slow],0.2) is None and time.time()-t<1
    check("capture timeout bounded",timeout_tool)
    check("missing tool capture n/a",lambda:m.capture([os.path.join(BIN,"nope")],1) is None)
    def containers_option():
        reset(); calls=[]
        def cap(argv,timeout=4,inp=None):
            calls.append(argv)
            if argv[1:2]==["ps"]: return subprocess.CompletedProcess(argv,0,stdout="-a evil Exited (0)\n",stderr="")
            return subprocess.CompletedProcess(argv,0,stdout="",stderr="")
        with patch(capture=cap,cap_out=lambda *a,**k:"x",confirm=lambda t:True): quiet(m.containers)
        rm=[c for c in calls if len(c)>1 and c[1]=="rm"]; return not rm or "-a" not in rm[0],calls
    check("containers validates IDs before podman rm argv",containers_option)
    def snapshot_shape():
        fake=subprocess.CompletedProcess([],0,stdout='{"deployments":[{"booted":true,"checksum":123,"version":"1"}]}',stderr="")
        with patch(capture=lambda *a,**k:fake,confirm=lambda t:False): quiet(m.snapshot)
        return True
    check("snapshot wrong-type checksum does not crash",snapshot_shape)
    def free_enter():
        reset(); p=subprocess.Popen([sys.executable,"-c","import time;time.sleep(30)"])
        try:
            with patch(_hogs=lambda:[(p.pid,"fake",100)],_vram=lambda:None,ask=lambda prompt="":""):
                quiet(m.free_the_card)
            return p.poll() is None
        finally: p.kill(); p.wait()
    check("free-the-card Enter keeps PID",free_enter)
    def stale_continue():
        reset(); write(m.DECK_STATE_FILE,{"last_action":{"id":"model:gone.gguf","label":"gone"},
              "last_model":{"rel":"gone.gguf"}}); m._models=[]
        os.environ["AI_BEDTIME_DIR"]=os.path.join(ROOT,"no-bed"); os.environ["AI_MAKECARD_CARDS"]=os.path.join(ROOT,"no-cards")
        items=m.continue_items(); return items and all(not x["available"] for x in items),items
    check("continue stale action/model unavailable",stale_continue)
    def bedtime_meta():
        reset(); base=os.path.join(ROOT,"bed"); d=os.path.join(base,"s1"); os.makedirs(d,exist_ok=True)
        write(os.path.join(d,"state.json"),{"title":"T","style":"cartoon","created":"2026-12-15","story":"SECRETSTORY","prompt":"SECRET"})
        write(os.path.join(d,"story.txt"),"SECRETSTORY"); os.environ["AI_BEDTIME_DIR"]=base
        got=m._ux_latest_bedtime(); return "SECRET" not in json.dumps(got),got
    check("continue bedtime metadata only, no story",bedtime_meta)

# ---------- phone remote ----------
def phone_tests():
    reset(); TOKEN="FAKETOKEN1234567890ABCDEF"; calls=[]
    remote_status={"name":"MiTSUMi","services":{"kobold":True,"tavern":False,"kokoro":False,"innkeeper":False,"ollama":False},
      "running_model":"<script>alert(1)</script>","vram_mib":None,"keep_awake":False,"mode":None,"downloads":{}}
    old={k:getattr(m,k) for k in ("_sys_remote_status","service_change","set_keep_awake","_inhibit_pid","service_is_up")}
    m._sys_remote_status=lambda:dict(remote_status); m._inhibit_pid=lambda:None
    m.service_is_up=lambda k:k=="kobold"
    m.service_change=lambda k,a:(calls.append((k,a)) or (True,"done"))
    m.set_keep_awake=lambda on:(calls.append(("awake",on)) or (True,"done"))
    srv=m.make_remote_server(token=TOKEN,host="127.0.0.1",port=0); port=srv.server_address[1]
    th=threading.Thread(target=lambda:srv.serve_forever(poll_interval=.05),daemon=True); th.start()
    def req(method,path,body=None,headers=None):
        c=http.client.HTTPConnection("127.0.0.1",port,timeout=3)
        try:
            c.request(method,path,body=body,headers=headers or {}); r=c.getresponse()
            return r.status,r.read().decode("utf-8","replace"),dict(r.getheaders())
        finally: c.close()
    form={"Content-Type":"application/x-www-form-urlencoded"}
    try:
        check("phone no/wrong token 401",lambda:req("GET","/status")[0]==401 and req("GET","/status?t=wrongwrongwrong")[0]==401)
        check("phone query/header/Bearer token auth",lambda: req("GET","/status?t="+TOKEN)[0]==200
              and req("GET","/status",headers={"X-MiTSUMi-Token":TOKEN})[0]==200
              and req("GET","/status",headers={"Authorization":"Bearer "+TOKEN})[0]==200)
        check("phone status does not echo token",lambda:TOKEN not in req("GET","/status?t="+TOKEN)[1])
        def nonascii():
            try: s,b,_=req("GET","/status?t=%C3%A9%C3%A9"); return s==401,(s,b)
            except Exception as e: return False,"%s: %s"%(type(e).__name__,e)
        check("phone non-ASCII token gets 401, not dropped handler",nonascii)
        check("phone XSS model escaped + CSP",lambda:(lambda r:"<script>alert" not in r[1] and "Content-Security-Policy" in r[2])(req("GET","/?t="+TOKEN)))
        check("phone HEAD/PUT/DELETE/PATCH/OPTIONS 405",lambda:all(req(x,"/status?t="+TOKEN)[0]==405 for x in ("HEAD","PUT","DELETE","PATCH","OPTIONS")))
        check("phone TRACE cannot act",lambda:req("TRACE","/action")[0] in (405,501) and not calls)
        def confirms():
            calls.clear()
            a=req("POST","/action","token=%s&action=keep-awake&op=on"%TOKEN,form)[0]
            b=req("POST","/action","token=%s&action=keep-awake&op=on&confirm=no&confirm=yes"%TOKEN,form)[0]
            c=req("POST","/action","token=%s&action=keep-awake&op=on&confirm=YES"%TOKEN,form)[0]
            return (a,b,c)==(400,400,400) and not calls,((a,b,c),calls)
        check("phone confirm missing/duplicate/case refused",confirms)
        def body_limits():
            a=req("POST","/action","x"*4097,form)[0]
            b=req("POST","/action","token="+TOKEN,{"Content-Type":"text/plain"})[0]
            s=socket.create_connection(("127.0.0.1",port),timeout=3)
            s.sendall(b"POST /action HTTP/1.1\r\nHost: x\r\nContent-Type: application/x-www-form-urlencoded\r\nTransfer-Encoding: chunked\r\n\r\n0\r\n\r\n")
            raw=s.recv(4096); s.close()
            return a==400 and b==400 and b" 400 " in raw,(a,b,raw[:80])
        check("phone oversize/wrong-ctype/chunked body refused",body_limits)
        def routes():
            calls.clear()
            a=req("POST","/action?t="+TOKEN,"action=keep-awake&op=on&confirm=yes",form)[0]
            b=req("POST","/action","token=%s&action=service&service=kobold&op=start&confirm=yes"%TOKEN,form)[0]
            c=req("POST","/action","token=%s&action=service&service=kobold%%3Bid&op=stop&confirm=yes"%TOKEN,form)[0]
            d=req("POST","/action","token=%s&action=mode&op=game&confirm=yes"%TOKEN,form)[0]
            return (a,b,c,d)==(401,400,400,400) and not calls,((a,b,c,d),calls)
        check("phone query-only token/desktop/unknown/mode routes refused",routes)
        def good_and_log():
            calls.clear(); s,b,_=req("POST","/action","token=%s&action=service&service=kobold&op=stop&confirm=yes"%TOKEN,form)
            bb=read(m.BLACK_BOX_FILE) if os.path.exists(m.BLACK_BOX_FILE) else ""
            return s==200 and calls==[("kobold","stop")] and TOKEN not in bb,(s,calls,bb)
        check("phone valid confirmed stop; token absent black box",good_and_log)
        def exception():
            m.set_keep_awake=lambda on:(_ for _ in ()).throw(RuntimeError(TOKEN))
            s,b,_=req("POST","/action","token=%s&action=keep-awake&op=on&confirm=yes"%TOKEN,form)
            return s==500 and TOKEN not in b and "Traceback" not in b,(s,b)
        check("phone action exception 500 without token/traceback",exception)
        check("phone unknown path 404 before auth leak",lambda:req("GET","/../deck.json?t="+TOKEN)[0]==404)
    finally:
        srv.shutdown(); srv.server_close(); th.join(3)
        for k,v in old.items(): setattr(m,k,v)

# ---------- pop-out ----------
def popout_tests():
    def invalid():
        reset(); d=os.path.join(ROOT,"child"); os.makedirs(d,exist_ok=True)
        return m.child_report("rm",os.path.join(d,"started"))==2 and m.child_report("guide","relative/started")==2 \
               and m.child_report("guide",os.path.join(d,"evil"))==2
    check("popout child report name/path validation",invalid)
    def marker_symlink():
        reset(); d=os.path.join(ROOT,"child2"); os.makedirs(d,exist_ok=True)
        victim=os.path.join(ROOT,"marker-victim"); write(victim,"keep"); marker=os.path.join(d,"started")
        if os.path.islink(marker): os.remove(marker)
        os.symlink(victim,marker); reports=dict(m.REPORTS); reports["guide"]=("Guide",lambda:None)
        with patch(REPORTS=reports,ask=lambda prompt="":""): quiet(m.child_report,"guide",marker)
        return read(victim)=="keep",repr(read(victim))
    check("popout marker symlink does not truncate target",marker_symlink)
    def picker_dirs():
        reset(); a=os.path.join(ROOT,"ca"); b=os.path.join(ROOT,"cb"); os.makedirs(a,exist_ok=True); os.makedirs(b,exist_ok=True)
        write(os.path.join(a,"request.json"),{"mode":"pick"})
        return m.child_picker(os.path.join(a,"request.json"),os.path.join(b,"result.json"),os.path.join(a,"started"))==2
    check("popout picker mismatched dirs refused",picker_dirs)
    def picker_bad():
        reset(); d=os.path.join(ROOT,"cc"); os.makedirs(d,exist_ok=True)
        write(os.path.join(d,"request.json"),{"mode":"load;id","display":"classic"})
        return m.child_picker(os.path.join(d,"request.json"),os.path.join(d,"result.json"),os.path.join(d,"started"))==2
    check("popout picker bad mode refused",picker_bad)
    def stale_result():
        reset()
        def launch(args,marker):
            write(marker,"started"); write(args[2],{"rel":"../../etc/passwd"}); return "ok"
        with patch(launch_popout=launch,get_models=lambda refresh=False:[model()]):
            got,_=quiet(m.popout_picker,"pick")
        return got is None,got
    check("popout picker traversal/stale result rejected by parent",stale_result)
    def no_recurse():
        reset(); m.CHILD_MODE=True; m.ST.on=True; return not m.should_popout()
    check("popout child never pops out again",no_recurse)
    def argv():
        reset(); a=m.popout_argv(["--child-report","guide;touch pwn","/tmp/x/started"],("konsole","/fake/konsole"))
        return isinstance(a,list) and "guide;touch pwn" in a and "-c" not in a,a
    check("popout terminal argv list, no shell",argv)
    def timeout():
        reset(); m.POPOUT_TIMEOUT=0.2
        slow=script("konsole","import time;time.sleep(2)\n"); os.environ["AI_POPOUT_TERMINAL"]=slow
        try:
            t=time.time(); got=m.launch_popout(["--child-report","guide",ROOT+"/started"],ROOT+"/started")
            return got=="timeout" and time.time()-t<1,got
        finally: os.environ.pop("AI_POPOUT_TERMINAL",None); m.POPOUT_TIMEOUT=2
    check("popout terminal timeout bounded",timeout)

def main():
    if sys.argv[1:2]==["--pty"]: return pty_child(sys.argv[2] if len(sys.argv)>2 else "basic")
    layout_tests(); pty_tests(); state_tests(); download_tests(); restore_tests()
    behavior_tests(); phone_tests(); popout_tests()
    passed=sum(x[0] for x in RESULTS); failed=[x for x in RESULTS if not x[0]]
    print("\n%d checks: %d passed, %d failed"%(len(RESULTS),passed,len(failed)))
    for _,n,d in failed: print("BUG: %s -- %s"%(n,d[:500]))
    print("temp root:",ROOT)
    return 1 if failed else 0
if __name__=="__main__": sys.exit(main())

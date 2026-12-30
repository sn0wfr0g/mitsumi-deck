#!/usr/bin/env python3
"""Visual QA: render fitted ai-menu frames to PNGs (fake status only)."""
import importlib.machinery, importlib.util, os, re, sys, tempfile
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
MENU = os.path.join(HERE, "..", "ai-menu")
_loader = importlib.machinery.SourceFileLoader("ai_menu_mod", MENU)
_spec = importlib.util.spec_from_loader("ai_menu_mod", _loader)
mod = importlib.util.module_from_spec(_spec); _loader.exec_module(mod)
mod.ST.on = True; mod.DISPLAY_MODE = "auto"; mod.NO_BANNER = False
_tmp = tempfile.mkdtemp()
mod.STATE = os.path.join(_tmp, "current")
open(mod.STATE, "w").write("unholy-v2-13b.Q4_K_M.gguf\n")

def model(rel, ctx, gib):
    return {"rel": rel, "name": os.path.basename(rel), "copies": [rel],
            "size_bytes": int(gib * 1024**3), "ctx": ctx, "arch": "llama",
            "fallback": False}
MODELS = [model("Rocinante-12B-v1.1.Q5_K_M.gguf", 24576, 8.13),
          model("unholy-v2-13b.Q4_K_M.gguf", 4096, 7.33)]
ST = {"kobold": (True, "Rocinante-12B-v1.1.Q5_K_M"), "tavern": True,
      "kokoro": True, "innkeeper": False, "ollama": True,
      "vram": (11561, 12288, 349), "hog": None}
COCKPIT = {"cap": 130.0, "temp": 52.0,
           "ups": "charge 100%, load 29%, runtime 15 min, status OL",
           "disk": "585 GiB free / 1861", "picked": "unholy-v2-13b.Q4_K_M",
           "running": "Rocinante-12B-v1.1.Q5_K_M", "mode": "none",
           "clock": "Tue 13:16:46", "keep_awake": False}
TIP = "Explicit context is never auto-shrunk; the automatic one is."

BG = (24, 25, 29); FG = (205, 210, 215)
BASIC = {30:(40,40,40),31:(220,70,70),32:(60,200,110),33:(230,180,60),
         34:(80,120,230),35:(190,80,200),36:(0,185,175),37:(235,235,235),
         90:(130,135,140),91:(255,110,110),92:(110,255,150),
         93:(255,220,110),94:(130,160,255),95:(255,110,255),
         96:(110,255,255),97:(255,255,255)}
def x256(n):
    if n < 16:
        return list(BASIC.values())[n % 9]
    if n >= 232:
        v = 8 + (n - 232) * 10; return (v, v, v)
    n -= 16; lv = [0, 95, 135, 175, 215, 255]
    return (lv[n // 36], lv[(n // 6) % 6], lv[n % 6])

ESC = re.compile(r"\033\[([0-9;]*)m|\033\]8;;[^\033]*\033\\|\033\[[0-9;?]*[A-Za-z]")
def cells(line):
    fg, bg, bold, out, pos = FG, None, False, [], 0
    while pos < len(line):
        m = ESC.match(line, pos)
        if m:
            if m.group(1) is not None:
                codes = [int(c) if c else 0 for c in m.group(1).split(";")]
                i = 0
                while i < len(codes):
                    c = codes[i]
                    if c == 0: fg, bg, bold = FG, None, False
                    elif c == 1: bold = True
                    elif c in BASIC: fg = BASIC[c]
                    elif c == 38 and codes[i+1:i+2] == [5]:
                        fg = x256(codes[i+2]); i += 2
                    elif c == 48 and codes[i+1:i+2] == [5]:
                        bg = x256(codes[i+2]); i += 2
                    i += 1
            pos = m.end(); continue
        out.append((line[pos], fg, bg, bold)); pos += 1
    return out

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"
def render(frame, cols, rows, path):
    cw, ch = 9, 18
    im = Image.new("RGB", (cols * cw, rows * ch), BG)
    dr = ImageDraw.Draw(im)
    fonts = (ImageFont.truetype(FONT, 14), ImageFont.truetype(BOLD, 14))
    for y, line in enumerate(frame):
        for x, (c, fg, bg, bold) in enumerate(cells(line)):
            if x >= cols or c == " " and bg is None: continue
            X, Y = x * cw, y * ch
            if bg is not None:
                dr.rectangle([X, Y, X + cw - 1, Y + ch - 1], fill=bg)
            if c == "█":
                dr.rectangle([X, Y, X + cw - 1, Y + ch - 1], fill=fg)
            elif c == "▀":
                dr.rectangle([X, Y, X + cw - 1, Y + ch // 2 - 1], fill=fg)
            elif c == "▄":
                dr.rectangle([X, Y + ch // 2, X + cw - 1, Y + ch - 1], fill=fg)
            elif c != " ":
                dr.text((X, Y + 1), c, font=fonts[bold], fill=fg)
    im.save(path)

SIZES = [(188, 50), (190, 55), (190, 46), (160, 42), (150, 35),
         (120, 36), (100, 30), (80, 24), (60, 20), (36, 10)]
if __name__ == "__main__":
    for cols, rows in SIZES:
        cockpit = COCKPIT if cols >= 150 else None
        lines, meta = mod.main_screen(ST, MODELS, TIP, cols, rows,
                                      cockpit=cockpit)
        frame = mod.fitted_frame(lines, " " * meta["margin"] + "> ", "",
                                 cols, rows)
        name = "main-%dx%d.png" % (cols, rows)
        render(frame, cols, rows, os.path.join(HERE, name))
        print(name, meta)
    frame = mod.attract_screen(188, 50,
        {"time": "Tue 2026-12-15  13:16", "running": "Rocinante-12B",
         "picked": "unholy-v2-13b", "vram": "11,561 / 12,288 MiB used",
         "services": "tavern up  kokoro up  innkeeper down  ollama up",
         "models": "60 in the list"}, tick=3)
    render(frame, 188, 50, os.path.join(HERE, "attract-188x50.png"))
    print("attract-188x50.png")

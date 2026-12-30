# MiTSUMi menu v4 (ai-menu)

v2's body, v3's skin. Jimi: "v2 was way cleaner and faster" — v2 was
699 lines, v3 grew to 7,566. v4 is ~930 lines, stdlib only.

## What came from where

From **v2** (the lean dispatcher):
- Dispatcher/display only. Every action runs the existing `ai-*`
  command that already does the work; `ai-nike` keeps its name.
  Model rows/contexts come from `ai-load --list-json` — sizing logic
  lives in exactly one place, never duplicated in the menu.
- Status probed live on every redraw, parallel, short timeouts
  (Kobold 5001 API for the running model name, TCP for Tavern 8000 /
  Kokoro 8880 / Innkeeper 48912 / Ollama 11434, one `nvidia-smi`
  for VRAM + GPU hog when free VRAM is low and Kobold is down).
  Failures render `down`/`?`, never a guess; a dead service costs
  one timeout and cannot stall the redraw.
- Category-first model picker over `--list-json` + editable
  `~/.config/ai-model/tags.json`; picked≠running named in the header
  with the fix; stale pick named plainly.
- Honest buttons: Fine-Tune says it is not built; Adventure and
  Library Manager say "not installed yet" until `--adventure` /
  `ai-library` actually exist. Stop Everything confirms first.
- Plain mode is pure ASCII: `--plain`, `NO_COLOR`, `TERM=dumb`, or
  non-TTY all disable color and OSC 8 links. Links only to services
  that probed up.

From **v3** (the skin and tree):
- HUD tree, daily up top, rare one drill-down away:
  PLAY (Start MiTSUMi, Bedtime, Adventure) ·
  MODELS (pIck, Load/Switch, Manage >) ·
  MAKE (PromPt, Cards >, Library ManageR) ·
  MACHINE (dOctor, liGhts, keyboarD) ·
  SYSTEM (Status, serVices, sYstem Tools >, backUp, Stop) · 0 Quit.
- Solid bright-white labels — no alternating row colors, no dim
  description column beside bright text (readability rule, Dec 22).
  Bright teal numbers, purple-to-hot-pink gradient section bars,
  hot-pink capital shortcut letter inside each label (Shift+letter;
  Stop's X sits in the key column). Numbers also work; exit always
  visible; Enter redraws with fresh probes.

Dropped from v3 on purpose: fitted alternate-screen frames, pop-out
windows, command palette, display/output modes, machine-tools
screens (sound/UPS/network/logs/...), black box, restore points.
If one of those earns its way back, it returns as a dispatched
`ai-*` command or a submenu entry, not as menu-internal machinery.

## Adventure / Library Manager

Entries exist ahead of the features (built in parallel). Adventure
checks `ai-bedtime --help` for `--adventure` at launch; Library
Manager looks for `ai-library` on PATH (`AI_LIBRARY_BIN` /
`AI_BEDTIME_BIN` override). Missing → plain "not installed yet",
nothing run, no crash.

## Tests

`test-ai-menu-v4.py` — mocked probes/launches, no live services:
tree order, shortcut uniqueness (main + submenus) and hot-letter
presence, plain/color rendering, dead-service and mismatch header
rendering, probe-failure defaults, dispatch argv for every entry,
not-installed paths, stop confirmation, backup tarball contents,
every main entry and submenu driven end-to-end through the main
loop, quit/back/EOF from every screen, narrow-terminal (60/80/200)
rendering, parallel-probe timing.

Run: `python3 -m unittest test-ai-menu-v4`

Not tested here (needs selekta): live service probes against real
Kobold/Tavern/Kokoro, real `ai-load --list-json` shape, Konsole
color/OSC 8 rendering, actual `ai-*` command behavior.

## Install (when Jimi says go — not done by this build)

Back up the live menu first (`cp ~/.local/bin/ai-menu
~/.local/bin/ai-menu.old`), copy this `ai-menu` in, chmod +x, smoke
test. Nothing here installs itself.

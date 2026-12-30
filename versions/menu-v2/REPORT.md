# MiTSUMi menu-v2 — build report

2026-12-14. **Banner redo not installed, selekta untouched by this pass**
(the thin-banner version was installed live and worked; see Skin). Built
against the live
scripts in `live/.local/bin/` (all 19 entries read), `DESIGN.md`,
`MODEL-GUIDE.md`, `MOCKUP.txt`, and the new `ai-load --list-json` interface.

## Skin (Jimi's redirect)

Oldschool BBS/warez .nfo look, original art (no group logo copied), exact
capitalization **MiTSUMi** in banner and labels:

- Banner redo 2026-12-14 (live screenshot: the first thin figlet-style art
  was small and illegible in a big empty box): **MiTSUMi in bold block
  letters**, 73 cols x 8 rows of art filling the 78-col frame, bright-cyan
  `█` face over a magenta `▓` shadow offset one cell right/down, lowercase
  i's dotted and shorter than the caps, exact `MiTSUMi` in tagline/labels.
  Plain mode is the same letterforms in pure ASCII (`#` face, `:` shadow).
  Boxed banner on first draw only (11 lines with borders/tagline); one-line
  `░▒▓ MiTSUMi ▓▒░` banner on every redraw after, and on terminals too
  narrow for the block letters. `--no-banner` skips the big one entirely.
  Frame capped at 78 cols; verified every banner line exactly 78 cols at
  80 and 116, color and plain, and legibility checked in a rendered
  monospace PNG (`banner-preview.png`). First draw is four lines taller
  than the thin banner (about 37 lines with VRAM), redraws unchanged.
- CP437-style Unicode borders/bars in color mode (`╔═║`, `▓▒░ PLAY ░▒▓───`),
  pure-ASCII fallback (`+===+`, `==[ PLAY ]---`, `.: tip:`) for `--plain`,
  `NO_COLOR`, `TERM=dumb`, and non-TTY — asserted ASCII-only and zero escapes.
- Classic ANSI palette, foreground only: bright-cyan banner face with
  magenta shadow, bright magenta section bars/numbers, alternating
  bright-white / cyan rows, grey dim,
  bright green up, amber warn, red failure only. No blinking, no background
  colors (Konsole transparency safe), meaning never in color alone.
- `.nfo` tip footer, state-first then rotating; every tip checked true of the
  installed scripts.
- OSC 8 Ctrl-click links only for probed-up Tavern/Kobold/Innkeeper; Kokoro
  plain text; down services never linked.

## Defaults chosen (easy to change)

- Grouped numbering, dim command names shown, no Train button:
  PLAY 1 Start MiTSUMi (`ai-nike`), 2 Pick, 3 Load/switch, 4 Guide;
  MAKE 5 Quick card, 6 Deep card, 7 Card manager;
  MODELS 8 Import (submenu: scan / import / missing), 9 Check (`--plan`),
  10 Ollama models; SYSTEM 11 Status, 12 Services (Tavern / Kokoro),
  13 Stop everything (confirms); 0 quit. Blank Enter redraws fresh probes.
- Picker opens on categories with counts + Everything + `/` search.
  Multi-quant models are **not** hidden; recommended quant marked
  `rec quant`, guide picks `try-first`, Qwen3.5/Gemma4/Castor
  `untested arch`, `*` running / `o` picked. Picking writes the same state
  file as `ai-model`, then offers `Load it now? [y/N]`.
- Terminal only; `ai-gui` untouched.
- Pause (`[Enter] back to menu`) after actions so output is not scrolled away.
- Header probes in parallel, ~0.4 s timeouts: picked (via `--list-json`),
  running model from Kobold's API only, Tavern/Kokoro/Innkeeper/Ollama
  (Ollama only when up), VRAM, top GPU hog named only when free VRAM < 2048
  MiB and Kobold down, picked≠running amber line. Never claims a loaded
  context; load reminder says nominal and points at ai-load's own line.
- `tags.json` editable, seeded from the guide: 60 models, primary counts
  RP 26 / chat 3 / instruct 12 / thinking 3 / small 11 / llm 1 / untagged 4,
  plus second tags (forge 6 etc. — counts overlap and the picker says so),
  12 untested-arch, 5 recommended quants. New downloads show as untagged.
  Caveat: seeded from the pasted picker listing, not generated on selekta;
  tag lookup also falls back to copies/basename, and anything unmatched is
  visibly untagged rather than hidden.

## Live-script findings (read before wiring)

- `ai-cf` → `/home/tsumi/.local/bin/ai-forge`, `ai-cfw` → `.../ai-forge-v`:
  absolute symlinks, broken only in extraction. Not wired separately.
- **`ai-stop` gap:** `docker stop kokoro-tts`, but Kokoro runs under podman —
  Kokoro may survive "stop everything." Menu says so in the confirmation and
  points at Services > Kokoro toggle. Also `pkill -f "node server.js"` is
  broad (any node server.js), and nothing is verified after. Not patched here
  (existing commands untouched); a one-line `podman` fix is the obvious
  follow-up, with Jimi's go.
- `ai-kok` is a blind podman toggle, no port check. Menu probes 8880 before,
  waits bounded (3 s) for a state change, reports the probed state.
- `ai-innkeeper` has no already-up check and would start a second server;
  menu probes 48912 first and just links it when up.
- `ai-forge` (quiet grep filter, usage still says `ai-cf`) and `ai-forge-v`
  (no usage guard) both call `/home/tsumi/ai/forge-wizard.py`, which was not
  in the tarball — its live state is unverified. Menu requires an existing
  story file, optional `--char`, asks verbose; wizard errors stay visible.
- `ai-makecard` depends on `~/.local/bin/makecard` + `~/ai/makecard/card.py`
  (not in tarball), has its own Kobold/VRAM guard and menu; dispatched as-is.
- `ai-setup` sources `~/.local/lib/aibuild/common.sh` (not in tarball),
  purpose not established from the wrapper. **Not wired.**
- `ai-conf` rewrites `registry.json` on every call and its built-in default
  roles are the old Stheno-era ones if the registry is missing. Menu never
  calls it.
- `ai-import`: `--scan`/`--missing` change no models (it does `mkdir -p` its
  dirs first); plain import moves loose GGUFs and offers Ollama creates.
  Submenu puts scan first. Registry paths are top-level only — menu does not
  rely on the registry.
- `ai-gui`: top-level-only picker, writes bare names. Left untouched.
- `ai-nike` = podman Kokoro + `ai-load` + `ai-st`; `ai-st` checks 8000 first;
  `ai-gpu` = nvidia-smi + ollama ps; `ai-models` = ollama list. All dispatched
  with no invented arguments.
- Tarball `ai-load` was pre-VRAM-wait patch; interface used here
  (`--list-json`, `--plan`, bare load) is the same.

## Tests actually run

`test-ai-menu.py`: **70 pass, 0 fail** (68 + plain block banner + narrow
terminal one-line banner, after the banner redo). Fake ai-* commands logging argv, fake
Kobold HTTP API + TCP services, fake nvidia-smi, fake `--list-json`.
Covered: header down/up/mismatch/matched/unreadable/no-picked/stale/hog/
smi-failure; every dispatch exact argv (incl. import and services submenus,
quick card quiet/verbose/char/missing/blank); innkeeper already-up; Kokoro
probed state; stop confirm no/yes; picker counts, category pick writes
state, search, load-now, multi-quant + rec/untested markers, untagged new
download, everything, no matches, invalid number, `--plan` leaves state
untouched; EOF at menu/picker/submenu; invalid/blank; 80-col fit; 116-col
frame cap; pty ANSI palette + CP437 + OSC8 up-only + no background/blink;
`NO_COLOR`/`--plain`/`TERM=dumb`/non-TTY zero escapes; plain pure ASCII;
banner first-draw-only; `--no-banner`; tags 60/counts/untested/rec.
`py_compile` clean. One test bug caught and fixed during the run (VRAM
assertion matched a tip); art lines re-aligned to common width. Banner
redo also caught a real bug before delivery: the run-painter dropped
trailing spaces, so art rows were short of the right border — fixed and
re-verified at exactly 78 cols.

## Files / install list

| File | Lines | Bytes | SHA256 | Installs to |
|---|---:|---:|---|---|
| `ai-menu` | 699 | 26,812 | `a9bd60b1b4b5dd1b09daf027c8f69ccd4ca3ab7497cdb0723f30a6853ac8ac87` | `~/.local/bin/ai-menu` (`.old` backup first, chmod +x) |
| `ai-menu.old` | 671 | 24,730 | `aa8199c867f1274c518a3b710c30b45cd5d65d4e4edb6c323ada807f9505e8b8` | thin-banner version, stays in workspace |
| `banner-preview.png` | — | 19,389 | — | rendered banner check, stays in workspace |
| `tags.json` | 382 | 7,558 | `59c9f5a0a54af38358609f1d33f52d166194c84c6618c989cfb69ec45f264d58` | `~/.config/ai-model/tags.json` |
| `MODEL-GUIDE.md` | 203 | 12,220 | `0235f324d063dcb63236dd12ff4f42c5655ee5e4c4d483106ae9b7b73adc64ee` | `~/.config/ai-model/MODEL-GUIDE.md` |
| `test-ai-menu.py` | 314 | 16,536 | `964b284362e6889acad6d6068cf6333b4c04f9bb8ac604c7fe1d1cca7afbb8d6` | stays in workspace |

## Live-only untested

Real Konsole rendering (font CP437 glyphs, transparency, OSC 8 Ctrl-click),
real Kobold/Tavern/Kokoro/Innkeeper/Ollama probes and timing, `ai-load
--list-json` speed on the real 60 (header caches per process; picker
refreshes), tags exact coverage against live `--list-json`, interactive
sub-menus of ai-makecard/ai-import under the dispatcher, forge-wizard
existence, and whether the banner height fits Jimi's actual Konsole window.
First live step: install with hashes + `.old`, run `ai-menu`, check header
against known state, picker counts, then one harmless dispatch (Status).

# Mastermind: the local AI stack — whole-process review (2026-12-10)

## What the system actually is

Three subsystems sharing one GPU (RTX 3060, 12GB), one models folder
(`~/ai/models`), one menu (`ai-menu`), one GUI (`ai-gui`).

1. **RP stack (Nike)** — KoboldCpp :5001 + SillyTavern :8000 + Kokoro TTS :8880
   + SillyInnkeeper :48912 (a front end for ST, not its own system).
   Entry: `ai-nike` → `ai-load` → `ai-st`. Model pick lives in
   `~/.config/ai-model/current`. Context sized by `ai-load`'s tier table.
2. **Card forge (makecard)** — Ollama :11434. Models: `stheno-card` (prose),
   `stheno-8b` (condense), `qwen2.5:14b` (cast extract + harness judge),
   `hf.co/bartowski/L3-8B-Stheno-v3.2-GGUF:Q4_K_M` (struct).
   Pipeline: story → condense → card.py 12 stages → assemble → harness →
   install.py → ST characters dir. Menu: `makecard` (`mc`).
   Parallel forge: `ai-forge` / `ai-forge-v` → `~/ai/forge-wizard.py`
   (not yet reviewed — file not received).
3. **Model intake** — `hf download` → loose .gguf in ~ / Downloads →
   `ai-import` moves it to `~/ai/models` → manual `ollama create` with a
   hand-written Modelfile.

## Friction inventory (evidence, not vibes)

1. **VRAM contention is managed by hand, per tool.** `ai-load` stops Ollama
   models; `ai-makecard` asks about stopping Kobold. Nothing records which
   mode the box is in. Kobold 12B holds ~11.2GB; Ollama calls 500 while
   it's up.
2. **Two card forges.** makecard (card.py pipeline) and forge-wizard.py.
   Overlapping, unclear division of labour.
3. **Model identity is fragmented.** The same model exists as a GGUF file,
   an Ollama name, and a Kobold `--model` path — three namespaces, nothing
   linking them. `ai-model` only knows GGUFs.
4. **Model names hardcoded in 5+ files.** card.py (prose + struct),
   condense.py, cast.py, harness.py (char + judge), Modelfile.
   Swapping a model = editing 5 files.
5. **Context size in 4 places.** `ai-load` tiers, Modelfile `num_ctx 8192`,
   card.py `NUM_CTX 8192`, condense.py `8192`.
6. **Intake is 3 manual steps** (download → move → `ollama create`), and
   Ollama creation is undocumented per model — `stheno-8b`'s origin is
   unknown; if the Ollama blobs are lost, recreation is guesswork.
7. **No status view.** Answering "what's running" means checking 5 ports
   plus `nvidia-smi`.
8. **Flat menu, growing.** 12 entries and counting; the GUI mirrors it.
9. **KoboldCpp 1.107.3 is too old for Qwen3.5/Gemma 4** (needs 1.126.2+),
   and per-family launch flags (Qwen3.5 `--jinja --jinjathink false`) live
   nowhere.
10. **Small known bugs unclosed.** `ai-kok` calls `docker` (podman alias)
    and prints "started" while Kokoro never starts; Kokoro health is never
    verified by a real :8880 response. GPU power cap is volatile and resets
    on reboot. Zero-byte junk files (`--jinja`, `--lora`, `-m`, `--mmproj`)
    sit in the models dir since Nov 27.

## The streamlined architecture

### A. One mode switch — `ai-mode` (biggest win)
Two modes, `rp` and `forge`, recorded in `~/.config/ai-model/mode`.
- `ai-nike` = switch to `rp`: stop Ollama models, load Kobold, start ST.
- `ai-makecard` / `ai-forge` = switch to `forge`: stop Kobold, use Ollama.
- `ai-load` and the makecard guard read the mode file instead of each
  doing their own detection. Switching is one command; menu and GUI show
  the current mode.

### B. One model registry — `~/.config/ai-model/registry`
One row per model: GGUF filename, size, Ollama name (or blank), purpose
(`rp` / `forge-prose` / `forge-struct` / `condense` / `judge`), Kobold
flags (e.g. `qwen35-nothink`). `ai-import` populates it on move;
`ai-model` reads it for the picker (shows purpose + Ollama status);
`ollama create` reads it; `ai-load` reads flags from it.

### C. One config lookup — `ai-conf <role>`
`ai-conf prose` → model name, etc. Roles: prose, struct, condense, judge.
Backed by one JSON file (`~/.config/ai-model/models.json`) that both bash
and Python read. card.py / condense.py / cast.py / harness.py stop
hardcoding model names and call `ai-conf` instead. Swapping a model =
one edit, one place.

### D. One-click intake — `ai-import` v2
Scan ~ (depth 1), ~/Downloads (depth 2), ~/Desktop, ~/ai (depth 2,
excluding `models/`) for `*.gguf` → move to `~/ai/models` (never
overwrite, skip dupes / empty / partial) → per new file: size → context
tier (same table as `ai-load`) → generate Modelfile from template →
`ollama create <slug>` → register in the registry → report. Also flags
`.safetensors` / `.bin` as needs-conversion and flags junk files for
cleanup. `ollama create` is disk/CPU only, safe anytime; *running* the new
Ollama model while Kobold is up still needs forge mode (that's what the
mode switch is for).

### E. Status dashboard — `ai-status`
One screen: Kobold (model, ctx, up/down), Ollama (loaded models), ST,
Kokoro, Innkeeper (up/down each), current pick, VRAM used/free, models
dir size. The GUI home screen shows the same — this is the "more useful"
half of the GUI work.

### F. Menu restructure
`ai-menu` becomes 4 submenus, GUI mirrors them: 1) Play (nike, st,
innkeeper), 2) Forge (makecard submenu, forge, forge-v), 3) Models (pick,
load, import, ollama, status), 4) System (gpu, stop, exit). No more flat
15-item list.

### G. Merge the forges (pending the wizard file)
Once `forge-wizard.py` is reviewed: either the wizard is a frontend and
card.py is the engine (wire wizard → card.py, one pipeline), or they're
duplicates (pick one, park the other). The decision needs the file.

### H. Kobold upgrade + per-family flags
Upgrade to 1.126.2+ for Qwen3.5/Gemma; `ai-load` applies flags from the
registry per model family. Separate, riskier step — his call, after the
foundation is in.

### I. Close the small bugs in the same pass
- `ai-kok` → podman directly, verified by a real :8880 response, not the
  "started" echo (smoketest rule).
- GPU cap set at stack start (`ai-nike` / `ai-load`); persistent unit only
  if verified installed.
- `ai-import` flags the zero-byte junk files for cleanup.

## Build order
1. Registry + `ai-conf` (foundation — everything else reads it).
2. Mode switch (`ai-mode`; wire into `ai-nike`, `ai-load`, `ai-makecard`).
3. Intake v2 (`ai-import` + `ollama create` + Modelfile templates).
4. Menu restructure + GUI fluff (dashboard + 4 sections).
5. Forge merge (after the wizard file arrives).
6. Kobold upgrade (separate, his call).

## Still owed
- `~/ai/forge-wizard.py` + `ai-kok` / `ai-gpu` / `ai-models` / `ai-stop` /
  `ai-st` / `ai-innkeeper` sources (tarball requested 2026-12-10, incoming).
- `ollama list` + `ls ~/ai/models/` output (what's actually installed vs
  what the scripts assume).
- His pick on the order above (default: registry first).

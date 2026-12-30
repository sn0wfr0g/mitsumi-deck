# Deep dive: speed, ease of use, user-friendliness (2026-12-10)

Extends `process-mastermind-2026-12-10.md` (structure: mode switch, registry,
one-click intake, status, forge merge). This doc is the UX layer on top of
that structure: what makes the whole thing *fast*, *one-command*, and
*impossible to get lost in*.

## Design principles

1. **State visible, not hidden.** Every screen shows mode, current model,
   what's running, VRAM. He should never run a diagnostic to answer
   "where am I." (Dec 6–7: the Stheno swap that never landed, the ST
   looping, "is the model loaded?" — all state-invisibility failures.)
2. **One command, zero flags, for the things he does daily.** Flags exist
   for scripts, not for him.
3. **Never lose work.** Archive, never delete. Resume, never restart.
   (Already the pattern in the card.py fingerprint fix.)

## Speed

### Keep models warm
- **Ollama `keep_alive` during builds.** card.py makes 12+ sequential calls
  alternating between two models (struct → prose → struct → prose).
  Ollama's default 5-minute idle unload means a slow stage can trigger a
  reload of the next model. Set `OLLAMA_KEEP_ALIVE=30m` (or `-1`) for the
  duration of a forge run — one env var on the makecard wrapper.
- **Group the struct stages.** 00_dossier and 09_rules are the only struct
  stages; run them back-to-back at the start so the pipeline swaps models
  once (struct → prose) instead of twice. card.py's STAGES order is the
  only change; dependencies still hold (09_rules only needs 00_dossier).
- **Test a single-model forge.** The struct model exists for JSON
  reliability (dossier, rules, meta, lorebook). If `stheno-card` can do
  those four calls reliably, the pipeline uses one model and the swap
  disappears entirely. This is a test, not an assumption: run the struct
  calls against stheno-card on a real build and compare. If it fails,
  keep two models and the grouped order above.

### Don't pay load costs twice
- **Kobold stays up.** `ai-stop` is explicit, never a side effect of
  anything else. `ai-load` already refuses to switch while a different
  model runs — extend that: if the requested model *is* the running model,
  `ai-nike` just starts ST and goes. No reload, no waiting.
- **Condense cache.** Condense is the slowest forge step for big stories
  (chunked, up to 6 reduce passes). Cache by source hash: if `story.txt`
  was already condensed from the same source file, skip it. Same
  fingerprint idea as card.py.
- **Quick harness by default.** 10 turns × (char + judge) ≈ 4 min.
  Menu offers "quick test" (`--turns 5`) first, full 10 as the second
  option. `--turns` already exists; the menu just never surfaced it.

### What won't help (say no to these)
- **Parallel stages.** 01_anatomy, 02_body, 04_psyche, 09_rules only need
  the dossier, so they *could* run concurrently — but Ollama serializes
  on one 12GB GPU anyway. No wall-clock win, more failure modes.
- **Bigger context for everything.** The tier table exists because 12GB
  is 12GB. Don't fight it; the registry's per-model ctx is the right lever.

## Ease of use

### One dispatcher: `ai`
Twelve commands (`ai-nike`, `ai-load`, `ai-model`, `ai-gui`, `ai-import`,
`ai-makecard`, `ai-forge`, `mc`, `ai-st`, `ai-kok`, `ai-gpu`, `ai-models`,
`ai-stop`, `ai-innkeeper`) is a memory test. One dispatcher with
subcommands — `ai play`, `ai forge story.txt`, `ai import`, `ai status`,
`ai stop` — and the old names keep working as aliases. Scripts call the
dispatcher; the menu and GUI call the dispatcher. One verb per job.

### Defaults that remove decisions
- `ai play` with no pick loads the current pick (already true via
  `ai-load`); if nothing is picked, it asks once, then remembers.
- Forge defaults to `~/ai/makecard/story.txt` (already true).
- The VRAM guard asks only when there's a real choice. If Ollama is idle,
  `ai-nike` stops it silently; if Kobold is down, the forge just runs.
  Prompts appear only on genuine conflicts (different model running,
  Kobold up during forge).

### Plain-language errors
Every failure mode gets one line of what happened + the one command that
fixes it. Examples from the record: Ollama 500 while Kobold holds VRAM →
"Forge needs the GPU — Kobold is up. Run: ai-mode forge"; Ollama not
running → "Ollama isn't up. Run: systemctl --user start ollama"; model
not found → "No Ollama model called X — run: ai import". No tracebacks
to the user, ever; the traceback goes to the log.

### One log
Kobold → /tmp/kobold.log, harness → out/harness/, everything else →
stdout. Add `ai-log` (tails the log for the current mode) and make the
GUI status screen show the last few lines. Debugging stops being a
treasure hunt.

### A real doctor — `ai-doctor`
The makecard `doctor` was dropped as redundant with `ai-gpu`, but neither
is a system check. `ai-doctor` prints one checklist with fix commands:
Kobold version (warn if < 1.126.2 and Qwen3.5/Gemma present), Ollama
models present vs registry (stheno-card, stheno-8b, qwen2.5:14b), disk
space in ~/ai/models, all five ports answering, GPU cap. This is the
front door when something feels off.

## User-friendly, for Jimi specifically

### Startup self-checks (kill "is it loaded?" at the root)
- `ai-nike`, after Kobold answers on :5001, checks that SillyTavern on
  :8000 is actually pointed at Kobold :5001 (its stored `api_server`) and
  warns if it isn't. The Dec 7 ST looping incident was a backend that
  worked and a frontend that didn't — catch it at startup, not after ten
  minutes of looping.
- Kokoro: verify a real :8880 response before printing ready, never trust
  the "started" echo (smoketest rule; the `ai-kok` docker/podman bug is
  the case in point).

### Pipeline state you can see
The forge is a pipeline (story → condensed → dossier → 12 stages → card
→ tested → installed) but its state is implicit in which files exist.
A tiny state file (`out/.pipeline`: story hash, stage reached, timestamps)
lets the menu/GUI show "Story X: 7/12 stages, card built, not tested"
and offer Resume vs Start over. Combined with the fingerprint, resume is
safe. No more "did that build finish?"

### Card library
`out/cards/` accumulates JSON; install.py picks newest by mtime. A cards
view (menu + GUI) lists each card with name, date, and harness score if
tested (reports already exist in `out/harness/` — link them). The output
of the forge becomes navigable instead of a pile of files.

### Notifications when long jobs finish
Card builds and harness runs take minutes. `notify-send` (or kdialog
`--passivepopup`) on completion — "Card built: <name>" / "Harness done:
voice 4.2, collapses 0/10" — so he can walk away and get pinged. Built
for how he actually works (ADHD, many threads, long loads).

### The GUI: four big buttons, state in the title
The "cooler and more useful" GUI is not more buttons — it's fewer, bigger
ones with the state visible: header shows mode + current model + VRAM;
four sections (Play / Forge / Models / System) matching the restructured
menu; the status/dashboard is the home screen, not a submenu. kdialog can
do this with `--menu` + a `--textbox` status panel; if it ever feels too
thin, the next step up is a tiny Python/Qt window, not more kdialog.

## Build order (merged with the mastermind)
1. Registry + `ai-conf` (foundation).
2. Mode switch (`ai-mode`; wire into `ai-nike`, `ai-load`, `ai-makecard`).
3. Intake v2 (`ai-import` + `ollama create` + Modelfile templates).
4. Status/dashboard + `ai-doctor` + startup self-checks (the UX core).
5. Menu restructure + GUI fluff (four sections, state in the title).
6. Forge merge (after the wizard file arrives).
7. Kobold upgrade (separate, his call).
8. Speed pass last: keep_alive, grouped struct stages, single-model test,
   condense cache, quick harness, notifications.

## Still owed
- `~/ai/forge-wizard.py` + `ai-kok` / `ai-gpu` / `ai-models` / `ai-stop` /
  `ai-st` / `ai-innkeeper` sources (tarball requested, incoming).
- `ollama list` + `ls ~/ai/models/` output.
- His pick on which item goes first (default: registry + mode switch).

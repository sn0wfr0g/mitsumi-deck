# MiTSUMi Deck

A TUI command deck (Python, terminal) for a local LLM stack:
KoboldCpp + SillyTavern + Kokoro TTS + Ollama on an RTX 3060 12GB,
Bazzite Linux.

## Layout

- `bin/` — **the current, full functioning version.** This is what runs
  today. `bin/ai-menu` is the deck; the other `bin/ai-*` files are the
  tools it launches.
- `tests/` — mocked test suites for the current version.
- `docs/` — specs for the current version (FORMAT SPEC v2, adventure /
  isolate / tag-library design).
- `docs/research/` — research notes and plans. Reference only.
- `versions/` — **archival.** Earlier iterations (menu2, menu-v2,
  menu-v3 build layers, ai-load-v3, ai-focus, ai-kbd, ai-lights,
  ai-voices, ai-prompt, ai-bedtime snapshots, including `.old`
  backups). Kept for history; not maintained, may not run as-is.

Personal content is never committed here: no stories, saved prompts,
characters, or `tags.json` (gitignored). Code and docs only.

## Current tools (`bin/`)

- `ai-menu` — the deck: cockpit status, grouped menu, palette
- `ai-bedtime` — standalone bedtime narrator (local model + Kokoro
  character voices, drafts/library, phone controls)
- `ai-prompt` — prompt generator from a story / concept / tags
- `ai-load`, `ai-model` — model loading and management for KoboldCpp
- `ai-voices` — drop-in extra Kokoro voice packs
- `ai_lights.py`, `ai_kbd.py` — smart bulb and keyboard light effects

## Menu design

HUD-style: daily actions on the main screen, rare stuff one drill-down
away. PLAY launches, MODELS picks the brain, MAKE creates, MACHINE is
the box, SYSTEM is the plumbing. Numbered rows with a hot-pink
capital-letter shortcut inside each label (PromPt = Shift+P).
High-contrast solid labels; no alternating row colors, no dim
description column beside bright text.

## Tests

Mocked suites in `tests/`; ai-bedtime's suite is 135 tests, all passing
as of 2026-12-30.

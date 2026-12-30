# ai-rest.tgz review — 2026-12-10

Tarball extracted to `~/workspace/local-ai/scratch/rest/`. 8 files arrived
(ai-import and ai-makecard were absent — tar skipped them, they don't exist
on selekta yet). Ownership warnings on extract are harmless.

## Paste state (ground truth from disk)

| File | On disk? | State |
|---|---|---|
| ai-menu | yes, 33 lines | entries 10 (ai-model) + 11 (ai-load) present; **entry 12 (ai-makecard) missing** |
| ai-load | yes, 115 lines | v2 with the interactive switch prompt — matches what was delivered |
| ai-model | yes, 42 lines | matches delivered version |
| ai-nike | yes, 6 lines | rewired version (podman start + ai-load + ai-st) |
| ai-gui | yes, 94 lines | **OLD buggy version** — radiolist item is size only, no scan entry |
| ai-import | no | never pasted |
| ai-makecard | no | never pasted |

## ~/ai/card.py — orphan ancestor of makecard/card.py (221 lines)

- MODEL_STRUCT = `qwen2.5:14b` (makecard uses the bartowski L3-8B Stheno).
- 11 stages, no 02_wardrobe; 02_body folds wardrobe in.
- Sections written as `.md` (makecard uses `.json`).
- `OUT = "out"` — relative path, runs from cwd, not BASE-anchored.
- **No cache at all**: rebuilds every stage every run. So it has NO stale-leak
  bug — but also no resume, no --only/--punch/--lorebook/--assemble/--fresh,
  no fingerprint.
- Writes a plain `out/card.json` (no spec/data V2 wrapper, character_book: None).
- Nothing in the reviewed scripts calls it (makecard → makecard/card.py,
  wizard → forge-gate/card2png). Verdict: **orphan, leave it alone.** Do not
  patch it; the live card builder is makecard/card.py (patched, verified
  grep story_fingerprint = 2).

## card2png.py (43 lines)

- Embeds a card JSON into a PNG as a `tEXt` "chara" chunk (base64).
- With an image arg: strips old chara/ccv3 chunks, embeds into the image.
- Without: generates a blank 512x768 dark PNG and embeds the card.
- Sharp edge: **overwrites the output PNG with no backup.** The wizard calls
  it with the SillyTavern characters path directly, so re-forging the same
  character name clobbers the ST file silently. (install.py DOES back up;
  the wizard path doesn't.) Fix candidate for a later block: back up
  existing PNG before writing, or have the wizard write to a staging name.

## forge-gate.py (81 lines) — the wizard's quality gate, well designed

- Parses the wizard's raw JSON (with fallback extraction).
- Overwrites system_prompt + post_history_instructions with canonical
  dual-mode fields (Storyteller default / Character on request) — this is
  why wizard cards have the dual-mode prompt.
- fix_labels: rewrites `Name:` line prefixes to `{{char}}:` in mes_example.
- If "character mode" is missing from mes_example, calls Ollama
  `stheno-8b:latest` to generate the exchange (repair path).
- Dedupes alternate_greetings, trims tags to 8.
- Prints GATE OK + diagnostics. No cross-story state. No fix needed.

## ai-nike on disk (6 lines) — good news on the ai-kok hazard

```bash
podman start kokoro-tts 2>/dev/null
ai-load || exit 1
ai-st
```

- It does NOT call ai-kok. The toggle hazard (second call stops Kokoro)
  does not touch ai-nike — ai-kok is only a menu-button concern now.
- Gaps: never verifies :8880 answers; if the `kokoro-tts` container doesn't
  exist, `podman start` fails silently and Kokoro just never starts.
  (Startup self-checks in a later block cover this.)

## ai-load / ai-model on disk

- ai-load matches delivered v2: ctx tiers, --ctx mode, interactive
  switch prompt, Ollama stop before launch, real-response wait.
- ai-model matches delivered version: smallest-first list, current marker,
  writes ~/.config/ai-model/current, prints ctx via ai-load --ctx.

## Block 1 delivered this turn: registry + ai-conf + ai-import v2

- `ai-conf` (Python): registry at `~/.config/ai-model/registry.json`.
  Roles seeded from the known models: prose=stheno-card,
  struct=hf.co/bartowski/L3-8B-Stheno-v3.2-GGUF:Q4_K_M,
  condense=stheno-8b, judge=qwen2.5:14b, wizard=stheno-8b.
  Commands: `ai-conf <role>`, `roles`, `list`, `ollama <gguf>`,
  `register <gguf> <ollama|-> <purpose> [flags]`, `set <role> <model>`.
- `ai-import` v2 (bash): scans ~ (depth 1), ~/Downloads (depth 2),
  ~/Desktop (depth 1), ~/ai (depth 2, excluding models/). Moves loose
  .gguf files into ~/ai/models (never overwrites, skips dupes / empty /
  partial downloads). Per new model offers an Ollama name (suggested slug,
  Enter accepts) and runs `ollama create` from a generated Modelfile
  (kept at ~/.local/share/makecard/modelfiles/<slug>.Modelfile, with
  family stop token: qwen <|im_end|>, gemma <end_of_turn>, llama-family
  <|eot_id|>, unknown omitted; num_ctx from ai-load --ctx). Disk-space
  warning before create. Registers the GGUF→Ollama link.
  Modes: `--scan` (list only), `--ollama` (create for GGUFs already in
  models/ with no Ollama model), `--init` (register what's already in
  models/, no moves/creates), `--yes` (accept suggested names).
  Junk report lists --jinja/-m/*.txt/0-byte files and .safetensors/.bin
  (needs conversion) — lists only, never deletes.
- Sandbox-tested (fake HOME, stub ollama/ai-load): scan lists 5 loose
  files and moves nothing; --init registers existing GGUFs and reports
  unlinked Ollama models; --yes moves 4 files, creates 4 Ollama models
  with correct slugs and Modelfiles, registers all rows; second run finds
  only the empty file and skips it; --ollama links the pre-existing
  Stheno GGUF. One bug caught and fixed in testing: the needs-conversion
  report listed the same .safetensors file twice (overlapping find roots).
- Install (both are NEW files, no .old backup needed):
  curl both to ~/.local/bin, chmod +x, then `ai-import --scan` (read-only
  first run), then `ai-import --init` to seed the registry, then `ai-import`
  to move + create.

## Still to build (proposed order, from the mastermind)

2. Mode switch (ai-mode rp/forge) + wire into ai-nike/ai-load/ai-makecard.
3. ai-makecard re-delivery + ai-menu entry 12 (not on disk) + fixed ai-gui
   re-delivery + ai-import entry in the menu/GUI.
4. Status/dashboard, ai-doctor, startup self-checks (ST→Kobold 5001,
   Kokoro :8880 answers).
5. Small fixes: ai-stop docker→podman; ai-kok start/stop/status args;
   wizard pkill→ask + "the diner" prompt fix; card2png backup.
6. KoboldCpp upgrade — separate, riskier, his call.

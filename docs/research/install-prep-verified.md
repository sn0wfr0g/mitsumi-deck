# Install Prep — Verified 2026-10-10

Facts below were taken from live pages opened/searched on 2026-10-10. Anything a source did not state is marked **UNCONFIRMED**.

---

## 1. SillyTavern-MemoryBooks (STMB)

**Repo (verified):** https://github.com/aikohanasaki/SillyTavern-MemoryBooks
- Author: aikohanasaki (Aiko Hanasaki). Listed as "Memory Books" in community extension lists with this exact URL.
- What it does: turns scenes / auto-selected chat portions into structured lorebook (World Info) entries for long-term memory.

**Active / maintained (verified from the GitHub repo page):**
- Public repo, not archived, default branch `main`, 901 commits, ~314 stars, 49 forks, AGPL-3.0.
- Created 2025-06-12. Its own docs (Start_Here.md, changelog.md, USER_GUIDE.md) showed "Last Updated: 10 days ago" in the search index at check time, and the copyright in the README runs 2024–2026 — i.e., actively developed, not abandoned.
- No GitHub Releases (0 releases/tags) — you install from the repo/branch directly, not a release zip.

**Installation (verified from the extension's own Start_Here / AI Reference Manual):**
- Primary method is SillyTavern's in-app installer:
  1. Open SillyTavern → Extensions panel → **Install Extension**
  2. Paste the official repo URL: `https://github.com/aikohanasaki/SillyTavern-MemoryBooks`
  3. Install, reload SillyTavern if prompted, open a character/group chat.
- Verify it loaded: "Memory Books" appears in the magic-wand Extensions menu beside the chat input, and/or scene chevrons ► / ◄ appear in expanded message actions. If not: wait ~10s, refresh, confirm installed+enabled in the Extensions panel, reopen the chat.
- **SillyTavern Extras is NOT required** (stated explicitly in the docs).
- Manual git clone (alternative): the extension's own docs only describe the in-app installer. The manual path is SillyTavern's standard extension location, confirmed from the MemoryBooks codebase (a fork's CLAUDE.md states it "lives under SillyTavern's `data/<user>/extensions/` directory") and from other current ST extensions' documented manual installs:
  - Per-user: `cd SillyTavern/data/default-user/extensions && git clone https://github.com/aikohanasaki/SillyTavern-MemoryBooks`
  - All-users alternative used by ST extensions generally: `SillyTavern/public/scripts/extensions/third-party/`
  - Then reload/restart SillyTavern.
  - Note: folder-name casing on clone will be `SillyTavern-MemoryBooks` (GitHub normalizes the repo name; the owner's other links use lowercase `sillytavern-memorybooks` interchangeably — same repo).

**Requirements (verified from Start_Here.md "Requirements" and changelog.md):**
- **SillyTavern 1.14.0 or later**; latest compatible release recommended.
  - ⚠️ Discrepancy flagged: one in-repo manual file (`userguides/1 Memory_Books_AI_Reference_Manual.md`) states "SillyTavern 1.18.0 or later." Start_Here (the current quickstart) and the changelog both say 1.14.0+. Installing the current ST release satisfies either reading.
- A working AI connection; a model that follows instructions and returns **valid JSON**.
- Permission to install third-party extensions.
- **KoboldCpp-specific gotcha (from the repo's own guides):** local/Text-Completion backends work most reliably when exposed through an **OpenAI-compatible Chat Completion endpoint**, and ST must have a **Chat Completion preset** available even if normal roleplay uses Text Completion. Docs' KoboldCpp recipe:
  - API: Chat Completion, source: Custom OpenAI-compatible
  - Endpoint: `http://localhost:5001/v1` (docs also mention `127.0.0.1:5000/v1` as an alternative)
  - Any nonblank value in the custom API key field (ST requires one)
  - Model ID format `koboldcpp/modelname` — do **not** include `.gguf`
  - Import any Chat Completion preset so one exists; set its max response length to at least 2048 (4096 recommended) to avoid cut-offs.
  - Recommended first STMB profile: **Current SillyTavern Settings** (uses the active ST connection/model/temperature) — prove one memory works before customizing.

**Lorebook setup / first-memory steps (verified from Start_Here + USER_GUIDE):**
1. Decide three things for the first memory: (1) which Memory Book (lorebook) receives the entry, (2) which profile/connection generates it, (3) which messages are the scene.
2. Storage: solo chat → one chat-bound or **auto-created** Memory Book is the recommended starting layout (enable auto-create and STMB will create/bind a lorebook if none exists). A dedicated Memory Book is recommended (clearer budgeting/order/export) but is a recommendation, not a requirement. Group chat → one group Memory Book.
3. Mark a scene: click ► on the first message, ◄ on the last (buttons appear in expanded message actions a few seconds after chat load).
4. Create: magic-wand menu → **Memory Books** → confirm Current Scene range, Active Lorebook, and profile → **Create Memory**. For a first memory, keep default options in any confirmation window.
5. Optional automation (USER_GUIDE Quick Start): turn ON "Auto-create memory summaries," set Auto-Summary Interval to 20–30 messages, buffer 0–2, and create one manual memory first to prime the chat.

---

## 2. Sphiratrioth Presets (for Rocinante 12B / Magnum v4 12B on KoboldCpp via SillyTavern)

**Source (verified):** Hugging Face repo — https://huggingface.co/sphiratrioth666/SillyTavern-Presets-Sphiratrioth
- This is a Hugging Face repo, not GitHub. The Anthracite team themselves pointed a Magnum v4 user to this repo for KoboldCpp + SillyTavern roleplay parameters (discussion on anthracite-org/magnum-v4-12b).
- Requires SillyTavern **1.13.1+** (stated on the repo card).
- Repo state note: HF card showed "Last Updated: 283 days ago" in the search index — the preset pack itself appears stable/older, not freshly updated. Treat as a known-good static pack, not an actively churned one.

**Applicability (verified from the repo card's Suggested Models list):**
- Explicitly suggested: **Rocinante (12B)** and **Magnum V2/V4 (27B/12B)**, plus Mistral Nemo Instruct 12B and other 12Bs (Lyra V4, Neona, Celeste, Nemo Unleashed…).
- Included template families: Mistral, Mistral V7-Tekken, ChatML, LLAMA3, Alpaca, Metharme/Pygmalion.

**Which files to use for Rocinante 12B and Magnum v4 12B (both are Mistral-Nemo fine-tunes):**
- The pack's "Golden Rule": match the CONTEXT TEMPLATE and INSTRUCT TEMPLATE to the model's native template. For a Mistral-Nemo fine-tune, use the files named:
  - `Sphiratrioth - Mistral [CONTEXT TEMPLATE]` (context/story string)
  - `Sphiratrioth - Mistral [INSTRUCT TEMPLATE]` (instruct template)
  - A Sphiratrioth system-prompt preset (1st-person or 3rd-person variant) from the sysprompt set
  - A Sphiratrioth TextGen Settings (sampler) preset (below)
- ⚠️ Per-model-card template caveat: Rocinante-X discussion notes in the wild mention Mistral v3 Tekken / Metharme variants — the pack includes "Mistral V7-Tekken" templates. If a specific model card prescribes a different template than plain Mistral, the pack author's own rule says the model card wins. For plain Rocinante 12B v1.1 / Magnum v4 12B, the Mistral pair is the pack's prescribed starting point; the exact on-disk filenames beyond the bracketed naming pattern above are **UNCONFIRMED** (the HF file tree did not render in the text fetcher — verify filenames in the repo's Files tab at download time).

**How the files are installed (verified from the repo README):**
- Context JSONs → `SillyTavern/data/default-user/context`
- Instruct JSONs → `SillyTavern/data/default-user/instruct`
- TextGen Settings JSONs → `SillyTavern/data/default-user/TextGen Settings` (copy the JSON files only, not subfolders)
- System prompts → `SillyTavern/data/default-user/sysprompt`
- Then in ST: "A" tab (Response Formatting) → load Context Template, enable Instruct Mode, load Instruct Template, click "Bind to Context," load System Prompt → "Sliders" tab → load the Settings preset from Text Completion Presets.
- Author warns: always start a NEW chat after switching presets; hot-swapping mid-chat can trap the old prompt.

**Sampler settings (verified from the repo README):**
- Sampler stack used: **Min-P + Temperature + DRY**, with Repetition Penalty optional; all other samplers neutralized. Stated order: min-p runs before temperature. Author explicitly dislikes XTC.
- Named TextGen presets and their stated temperatures:
  - `Sphiratrioth - Grounded` — Temperature 0.7 / 1.0 / 1.3 (author's ratings: instruction-following PERFECT, formatting PERFECT, creativity MEDIUM, repetition LOW)
  - `Sphiratrioth - Creative` — Temperature 0.7 / 1.0 / 1.3 (instruction-following GOOD, creativity HIGH, repetition LOW)
  - `Sphiratrioth - Classic` — Temperature 0.7 / 1.0 / 1.3 (instruction-following PERFECT, creativity MEDIUM, repetition MEDIUM)
  - Plus a GM (Game Master) preset variant.
- Response-length variants: `[150T]` (max tokens 150, conversational) and `[350]` (max tokens 350, roleplay/storytelling).
- The numeric Min-P and DRY values inside the individual JSON files are **UNCONFIRMED** — the README names the samplers but does not print their values; read them off the loaded preset in ST's Sliders tab after import.
- Cross-check from Anthracite (model authors, HF discussion for magnum-v4-12b, speaking generally about 12B models, not about Sphiratrioth files specifically): starting points of Temp = 1 with Min-P = 0.02, or Temp = 1 with Min-P = 0.1, or Temp = 1 + 2.0 NSigma + Min-P 0.01, with ~1.03 repetition penalty "to taste."

**Context size for a 12 GB GPU:**
- **UNCONFIRMED from the Sphiratrioth source** — the repo card/README state no context-length or VRAM recommendation.
- The only source-stated mechanism found: the official KoboldCpp wiki says extended context is set with `--contextsize` (e.g. 4096, 8192) and that KoboldCpp supports up to 32k context for GGUF models. That is a capability statement, not a 12 GB recommendation. Pick the actual value at install time based on the GGUF quant loaded (the earlier in-house stack research suggested the 8–16K band for 12B on 12 GB, but no live source checked today states that figure — treat as unconfirmed here).

---

## Sources opened/searched 2026-10-10
- https://github.com/aikohanasaki/SillyTavern-MemoryBooks (repo page, README)
- MemoryBooks docs via GitHub search index: Start_Here.md, USER_GUIDE.md, changelog.md, AI Reference Manual (incl. the 1.18.0 discrepancy), old readme-EN KoboldCpp tips
- https://huggingface.co/sphiratrioth666/SillyTavern-Presets-Sphiratrioth (repo card + README, opened in full)
- https://huggingface.co/anthracite-org/magnum-v4-12b/discussions/10 (Anthracite parameter suggestions + pointer to Sphiratrioth)
- https://github.com/LostRuins/koboldcpp/wiki (context-size mechanism)
- Community extension lists confirming the MemoryBooks URL: jjmcdn/sillytavern-extensions-and-themes; flan/sillytavern.diy extensions/worldinfo

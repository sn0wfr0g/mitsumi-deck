# Nike — MemoryBooks wiring card (prepared 2026-10-10, from install-prep-verified.md)

Use this ONLY when the MemoryBooks step arrives. Do not interrupt the
current Text Completion wiring — roleplay stays on Text Completion.

## Why this card exists
SillyTavern-MemoryBooks (core to the build, Jimi's call 2026-10-10) works
most reliably with local backends when the memory-generation connection
goes through an OpenAI-compatible Chat Completion endpoint — separate
from the Text Completion connection used for roleplay. ST also needs a
Chat Completion preset to exist even if roleplay never uses it.

## The second connection (for MemoryBooks profile only)
- API: Chat Completion
- Source: Custom (OpenAI-compatible)
- Endpoint: http://localhost:5001/v1
- API key field: any nonblank value (ST requires one; Kobold ignores it)
- Model ID: koboldcpp/Rocinante-12B-v1.1.Q5_K_M  (no .gguf suffix)
- Import any Chat Completion preset so one exists; set its max response
  length to at least 2048 (4096 recommended) or memories get cut off.

## First memory test
- MemoryBooks profile: "Current SillyTavern Settings" first — prove one
  memory works before customizing.
- Install: ST Extensions panel → Install Extension →
  https://github.com/aikohanasaki/SillyTavern-MemoryBooks
- Verify: "Memory Books" in the magic-wand menu by the chat input, and
  scene chevrons in expanded message actions.
- Mark a scene (► first message, ◄ last) → wand menu → Memory Books →
  Create Memory. Solo chat: let it auto-create/bind a Memory Book.
- Optional later: auto-create summaries every 20–30 messages, buffer 0–2,
  after one manual memory has primed the chat.

Source for all of the above: ~/workspace/local-ai/install-prep-verified.md
(verified live 2026-10-10 from the MemoryBooks repo's own docs).

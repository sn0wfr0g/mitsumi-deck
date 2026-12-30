# ai-focus — Phase 1 voice check-in loop

Product name: **TBD** (Jimi's to remember/pick; not invented here).
An AI companion in the room — never presented as a real person.
Phase 1 of the Nov 9 body-double spec: timed spoken check-ins through
one work block, replies by voice/text/phone, spoken close ending in
"the day is counted." **No screen watching, no screenshots.**

## Use

```bash
ai-focus --check                      # Kokoro/player/Whisper/mic report, starts nothing
ai-focus "packing for storage"        # 50-min block, check-in every 10
ai-focus --minutes 25 --checkin 10 "job applications"
ai-focus --status                     # current/last block from state file
```

During a block, type any reply, or: `v` voice reply (records ~8s,
local Whisper), `back`, `stuck` (smallest-next-step + 5-min
micro-block), `switching to X`, `pause`, `resume`, `status`, `stop`.

Phone: the run prints a LAN URL with a random per-run token. Open it
on the Fold (home Wi-Fi only — plain HTTP, **never port-forward**).
Same state as the terminal: task, timer, last check-in, reply box
(phone keyboard dictation works), Back/Stuck/Pause/Resume/End.

## Pieces (all local)

- Voice out: Kokoro-FastAPI `http://127.0.0.1:8880`, voice `af_heart`
  (`--voice` to change; `lang_code` always sent). If Kokoro is down,
  check-ins degrade to text — the block never crashes.
- Voice in: whisper.cpp binary (`whisper-cli`/`whisper-cpp` on PATH
  or `~/ai/whisper.cpp/`) + ggml model `~/ai/voice/ggml-base.en.bin`
  (never converted). Missing binary = clear error, typed replies
  still work. Override: `AI_FOCUS_WHISPER_BIN`,
  `AI_FOCUS_WHISPER_MODEL`, or `AI_FOCUS_STT_CMD='cmd {wav}'`
  (stdout = transcript).
- Mic: `arecord` / `pw-record` / `ffmpeg`, 16kHz mono, temp file
  deleted after transcription. Audio never leaves the box.
- State: `~/.local/state/ai-focus/state.json` (shared terminal+phone),
  finished blocks appended to `sessions.jsonl` beside it.
  Override dir via `AI_FOCUS_STATE`.

Quiet between check-ins by design. Halfway gets its own gentle check
on longer blocks. Missed check-in slots are skipped, never burst-nagged.

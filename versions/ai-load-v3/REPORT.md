# ai-load / ai-model permanent fix — report

VRAM-release patch (2026-12-14) sandbox-tested only, not yet installed.
The previous ai-load/ai-model were installed live Dec 14; a real switch
Unholy -> Rocinante found the bug this patch fixes: stop waited only for
the Kobold API to go down, preflight saw 1073 MiB free (old pid holding
10020 MiB) and refused, with 11095 MiB free seconds later.

## Files

| file | lines | bytes | sha256 |
|---|---:|---:|---|
| ai-load | 515 | 21172 | `ca616ee9734c06b144951ec2ac988074875a64d12cd7d6dfadd02b0567ad75c6` |
| ai-model | 61 | 2344 | `a6b7a716dfdbd2181559893b5a468049b1ec0e55893167c335a0a433f8e69a2a` |
| test-ai-load.py | 429 | 24052 | — |

**Paste length flag:** ai-load at 515 lines / 21.2 KB is a long heredoc.
A download link (with the sha256 above verified after download) is safer
than pasting it; ai-model is fine either way. Back up first per Jimi's rule:
`cp <file> <file>.old`, verify hash, then run.

## Design decisions

- Both are Python 3 with shebangs, same filenames/interface:
  `ai-load`, `ai-load <file>`, `ai-load <file> <ctx>`, `ai-load --ctx <file>`
  (number only), plus `--plan <file>` and machine `--list-json`.
  Metadata/sizing logic lives only in ai-load; ai-model calls `--list-json`.
- **GGUF text models only.** Top level + one level down, `*.gguf` only,
  `img/ sdxl/ chroma/ encoders/ .cache/` excluded. Safetensors (including
  the `llm/model-0000X-of-00004` shards), `--jinja`, `fuckmamkre.gguf.txt`,
  `tp.json`, and img subfolders are never listed, loaded, moved, renamed,
  or otherwise touched; explicit non-GGUF or image-folder paths are refused.
- Hardlink copies deduped by inode (top-level name shown, copies recorded).
  Bare name with different inodes refuses and lists both; `rp/foo.gguf`
  and full paths work.
- Context from real GGUF metadata (audit parser): trained ctx, layers,
  KV heads scalar or per-layer array, key/value length (fallback embd/heads).
  q8 KV = 34/32 bytes/element, Kobold's +256 tokens included,
  `--quantkv 1` always launched. SWA/hybrid savings ignored (conservative).
  Nominal budget = GPU total (nvidia-smi, fallback 12288) − 1536 MiB.
  Largest fitting tier of 32768…1024, never above trained ctx; an odd
  trained ctx ≤32768 is itself a candidate; train <1024 uses train.
  If nothing fits, smallest context is chosen and `--plan` says over budget.
  Unreadable/missing metadata: old file-size tiers capped at 8192,
  KV assumed 2048 MiB at the nominal context and scaled linearly with
  context (so load-time auto-shrink works there too), stated in `--plan`.
- Already-running preserved: same model says up (no unverified ctx claim);
  different + terminal asks y/N, stops (pkill, escalate -9, verify port
  dead); different + non-interactive refuses.
- **VRAM-release wait (live bug fix, 2026-12-14):** if ai-load just
  stopped Kobold and/or an Ollama model and free VRAM is short, it waits
  a bounded time before preflight (default 30s, `AI_VRAM_WAIT`; poll
  0.5s). Stopped Kobold/Ollama compute-app pids are captured before
  stopping: the wait ends when free reaches needed, or those pids are
  gone (whatever remains is somebody else's hog, named by preflight),
  or — no pid identified — free VRAM stops changing for 5s
  (`AI_VRAM_STABLE`). A cold load that stopped nothing never waits.
  Explicit ctx still never shrunk; the WildLifeC hog still refuses.
- Loaded Ollama models stopped first, then VRAM preflight: actual free vs
  file + KV(ctx) + 512 MiB. A non-explicit context that misses is
  auto-reduced to the largest candidate tier (trained ctx respected) that
  fits actual free, with one printed line naming old/new context and free
  MiB, then launched. Refusal before launching happens only when even the
  smallest candidate won't fit — print free/needed for that smallest
  context and top GPU compute processes (MiB, pid, name). Explicit ctx is
  never shrunk: it refuses if short, with a warning if above trained ctx.
  `--ctx`/`--plan`/picker stay nominal (total − reserve); `--plan` notes
  load-time auto-reduction. nvidia-smi missing/failing = note and proceed.
- Death detection: PID polled with the API; death stops immediately,
  prints exit/signal and capped error lines from /tmp/kobold.log, nonzero.
  180s timeout terminates the launched Kobold (decision: don't leave a
  hung process hogging VRAM) and shows log lines. Success only when the
  API answers, and the reported model must match if readable.
- ai-model sorting: alphabetical by model name — with 60 models he looks
  for a name, not a size. Each row: number, context ai-load will use,
  GiB, relative path, current marker (bare-name state only marks if
  unambiguous). Writes the relative path to the state file.
- Env overrides (defaults are the live paths): `AI_MODELS_DIR`,
  `AI_STATE_FILE`, `KOBOLD_BIN`, `AI_KOBOLD_URL`, `AI_KOBOLD_LOG`,
  `AI_NVIDIA_SMI`, `AI_OLLAMA_BIN`, `AI_PKILL_BIN`, `AI_LOAD_BIN`,
  `AI_LOAD_TIMEOUT`, `AI_LOAD_POLL`, `AI_STOP_TIMEOUT`, `AI_VRAM_WAIT`,
  `AI_VRAM_POLL`, `AI_VRAM_STABLE`.

## Chosen contexts (synthetic files at real audit sizes/metadata, 12288 MiB GPU)

| model | ctx | file+KV MiB |
|---|---:|---:|
| unholy-v2-13b.Q4_K_M | 4096 | 9309 |
| llama2-13b-tiefighter.Q4_K_M | 4096 | 9308 |
| Rocinante-12B-v1.1.Q5_K_M | 24576 | 10385 |
| deepseek-r1-distill-qwen-14b | 16384 | 10229 |
| Fallen-Gemma3-12B-v1.Q4_K_M | 16384 | 10278 |
| Gemma4-12B (KV array 1×8+8×40) | 8192 | 9915 |
| Qwen3.5-9B Defiant Q5 | 32768 | 9506 |
| muse-525m-aidungeon-Q8_0 | 2048 | 574 |
| Llama-3.1-8B-Stheno-v3.4.Q5_K_M | 32768 | 7660 |
| llm/Qwen3-8B-Hivemind (72 layers) | 32768 | 9387 |
| rp/Fallen-Gemma3-4B | 32768 | 4705 |
| qwen3-14b-abliterated-Q4_K_M | 24576 | 10646 |
| Castor-E4B-v1c-Q8_0 | 32768 | 10590 |
| sex_roleplay-3.2-1b | 32768 | 1459 |

Unholy KV in `--plan` = 1806 MiB, matching the verified live load
(1806.25 MiB at 4096 `--quantkv 1`).

**Marginal models (fixed, sandbox-tested):** nominal budget is 10752 MiB,
but preflight needs file+KV+512 against *actual* free. At the observed
11127 MiB free, qwen3-14b's nominal 24576 needs 11158 MiB, so ai-load now
prints the reduction and loads it at 16384 instead of refusing by 31 MiB;
explicit `24576` still refuses. Castor Q8 at 32768 needs ~11103 MiB and
passes unchanged at that free level. File size overstates CUDA weights
(unholy: 7503 file vs 7413 MiB buffer), so estimates stay conservative.
The WildLifeC case (3267 MiB free) still refuses before launching, because
even DeepSeek at its smallest candidate 1024 does not fit.

## Tests actually run

`python3 test-ai-load.py` → **66 pass, 0 fail** (exit 0), plus the earlier
`test-audit.py` → ALL TESTS PASS. One real bug was caught and fixed during
testing: bare-name resolution originally found the top-level file before
the ambiguity check (53 pass/1 fail → fixed → rerun clean).

Covered: all ctx rows above + budget sanity + train caps + fallback;
`--ctx` number-only; hardlink dedupe/copies; ambiguous different inodes;
relative paths; image exclusion; rp-only/llm-only; safetensors shards,
strays and img subfolders ignored, untouched (contents verified), and
explicitly refused; picker pick/current/cancel/invalid/out-of-range and
state round-trip; fake Kobold serve (API-verified success, explicit ctx,
`--quantkv 1`, Ollama stop recorded), same/different already-running,
death by abort with CUDA OOM log (fast, nonzero, error lines), hang with
2s timeout (nonzero, child stopped), WildLifeC preflight refusal naming
the game with no launch attempted (refusal reports smallest context 1024),
explicit huge ctx refused, qwen3-14b at 11127 MiB free auto-shrinking
24576→16384 with the printed line and fake Kobold receiving 16384,
explicit 24576 at 11127 free refusing with no launch, fallback-metadata
model auto-shrinking 8192→4096, missing nvidia-smi noted, and interactive
y-switch under a real pty. VRAM-release tests (stateful fake nvidia-smi):
lagging release 1073→11095 MiB after a few polls loads Rocinante at
nominal 24576 (no shrink); VRAM never releasing refuses bounded with no
launch; stopped pid gone but WildLifeC remaining refuses fast naming the
game despite a 30s wait budget; cold load with nothing stopped and a 30s
budget shrinks immediately with no wait; the pty y-switch itself now runs
with lagging free VRAM and Ollama empty, so the stopped Kobold alone
triggers the wait.

## Untested / live-only

- Real KoboldCpp, real nvidia-smi output formats, real Ollama/pkill on
  Bazzite (fakes matched the pasted live formats, but that is not proof).
- Whether his KoboldCpp build supports qwen35/gemma4 architectures at all,
  and actual compute-buffer sizes at 24576–32768 context.
- SWA/hybrid models get conservative (smaller than possible) contexts.
- ai-nike / ai-gui / ai-menu integration, and SillyTavern context settings
  (ST must be set to match; e.g. unholy 4096).
- First live steps should be read-only: `ai-load --plan` on a few models,
  `ai-model` listing, then one known load (unholy) before trusting the rest.

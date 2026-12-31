# Which model for what — the 60 text models

Built 2026-12-14 from the live `ai-model` picker listing Jimi pasted that day
(60 inode-deduped text GGUFs, nominal contexts from the new `ai-load`), plus
the project record. **Background prep only; nothing on selekta was touched.**

## How to read the labels

- **[record]** — established in this project: loaded live, used in the forge,
  folder purpose, GGUF metadata from the audit, or the picker listing itself.
- **[name]** — inference from the filename only (`RPMax`, `THINKING`,
  `abliterated`, `The-Writer`…). A name is marketing until the model is tried.
- **[suggestion]** — a try-first pick with reasoning, not a benchmark or a
  quality ranking. No model here has been benchmarked on selekta.
- Contexts are **nominal** (picker numbers). `ai-load` may auto-reduce a tier
  at load time if actual free VRAM is short; explicit contexts never shrink.
- **Unverified architectures [record]:** Gemma4 VERIFIED UNSUPPORTED 2026-12-30 (KoboldCpp: unknown model
  architecture 'gemma4', Castor-E4B load died). Qwen3.5 still unproven. That covers the six Qwen3.5
  files, Gemma4-12B, and the five Castor-E4B quants (Gemma4 per audit). First
  verified load removes the caveat; until then they are experiments, not
  defaults.
- Gemma/Qwen3.5 contexts are conservative [record]: `ai-load` ignores
  sliding-window/hybrid KV savings, so they may fit more than listed.

## Try first, by job [suggestion]

| Job | First pick | Why |
|---|---|---|
| RP / story, known good | `Rocinante-12B-v1.1.Q5_K_M` — 24576 | Only 12B RP model with a live-load record [record]; Q5 at 24576 is the new loader's stress test. |
| RP, longest memory | `MN-12B-Mag-Mell-R1.Q4_K_M` or `UnslopNemo-12B-v4.1.Q4_K_M` — 32768 | 12B class with full 32768 nominal [record: listing]; which writes better is untested [name]. |
| RP, old-school short | `unholy-v2-13b.Q4_K_M` — 4096 | Verified live load at 4096 q8 KV [record]. Llama-2, 4096-trained: short memory by design, set Tavern to 4096. |
| Chat / companion | `Llama-3.1-8B-Stheno-v3.4.Q5_K_M` — 32768 | Long project history [record], fast 8B, full context. Known flaw below. |
| Uncensored instruct | `qwen3-14b-abliterated-Q4_K_M` — 24576 nominal | Biggest plain instruct that fits [record: listing]; expect auto-shrink to 16384 at typical free VRAM [record: loader math]. |
| Thinking / reasoning | `deepseek-r1-distill-qwen-14b` — 16384 | The one dedicated reasoning distill [name]; its December failure was a game hogging VRAM, not the model [record]. |
| Small / fast | `rp/Fallen-Gemma3-4B-v1.Q4_K_M` — 32768 | 2.32 GiB, full context, RP folder [record]; leaves VRAM for everything else. |
| Card forge | current `meta-llama-3-1-8b-instruct-abliterated` roles | Already wired for prose+struct [record]. Do not swap forge models casually; see forge notes. |

Stheno's known flaw [record]: in forge prose it falls into memorized
wiki/forum/Reddit voice with placeholders and junk endings. That was observed
in card generation; whether it shows up in ordinary chat is Jimi's call from
use, not established here.

## Duplicates in spirit, and the 12 GB default

Exact duplicates: none [record — 2026-12-14 hash check, 0 identical
different-inode groups; hardlink pairs list once]. These are the same model
in several quants, or close variants:

| Model | Copies | Default on 12 GB [suggestion] |
|---|---|---|
| Castor-E4B-v1c | Q3 / Q4 / Q5 / Q6 / Q8, all 32768 | **Q6_K** (5.84 GiB): most of the quality, real headroom. Q8 fits on paper (~11,103 MiB needed vs 11,127 observed free [record]) but leaves almost nothing; Q3/Q4 only make sense beside another GPU load. Arch unverified. |
| L3-Dark-Planet-8B | Q4 / Q5, both 8192 | **Q5_K_M** — context is train-capped either way, so spend the VRAM on weights. |
| Gemmasutra-Mini-2B | Q4 / Q5, both 8192 | **Q5_K_M** — tiny either way. |
| Qwen3-4B-Hivemind | Q4 / Q6, both 32768 | **Q6_K** (3.08 GiB) — still small. |
| Meta-Llama-3.1-8B-abliterated | Q4 / Q5, both 32768 | **Q5_K_M** for chat; forge roles point at an Ollama model of this name [record], quant there unspecified — do not assume it is either file. |
| Kunoichi 7B | `kuno-kunoichi…SLERP` + `Kunoichi-DPO-v2` | Variants, not quants [name]. Try one; keep the one that writes better. |
| Rocinante 12B | v1.1 + `TheDrummer_Rocinante-X` | Variants [name]. v1.1 has the live record; X is the comparison run. |
| Qwen3.5-9B | four files, three Q4 + Defiant Q5 | Different finetunes [name], all arch-unverified. Prove one loads before comparing writing. |
| MN / Nemo 12B | Mag-Mell, CaptainErisNebula, Violet-Lotus, NemoMix, UnslopNemo | Five same-size 32768 siblings [record: listing]. This is a taste-test set, not five defaults. |

General quant rule [suggestion]: on a 12 GB card with q8 KV, Q5_K_M is the
sweet spot up to 12B, Q4_K_M when it buys a context tier, Q8 only for small
models. Nothing here needs deleting to make the picker usable — filters and
quant collapsing solve it without touching files.

## All 60, by primary tag

Primary tag only for menu seeding; several deserve a second tag in the tags
file (noted where obvious). `?` means the name and record do not establish a
purpose — Jimi tags those, nobody guesses for him.

### RP / story

| Model | Ctx | Basis |
|---|---:|---|
| Rocinante-12B-v1.1.Q5_K_M | 24576 | [record] loaded live; 12B RP tier |
| TheDrummer_Rocinante-X-12B-v1-Q5_K_M | 24576 | [name] Rocinante variant |
| magnum-v4-12b-Q5_K_M | 24576 | [record] bought as 12B RP tier |
| MN-12B-Mag-Mell-R1.Q4_K_M | 32768 | [record] imported to Ollama; RP is [name] |
| MN-CaptainErisNebula-12B-Chimera-v1.1-…Q4_K_M | 32768 | [name] |
| MN-Violet-Lotus-12B.Q4_K_M | 32768 | [name] |
| NemoMix-Unleashed-12B-Q4_K_M | 32768 | [name] |
| UnslopNemo-12B-v4.1.Q4_K_M | 32768 | [name] |
| Fallen-Gemma3-12B-v1.Q4_K_M | 16384 | [name] weak; Gemma3, 48 layers [record: audit] |
| Gemma-The-Writer-9B-HERETIC-…Q4_K_M | 8192 | [name] writing; 8192-trained Gemma2 class [record: audit] |
| Llama-3.1-8B-Stheno-v3.4.Q5_K_M | 32768 | [record] long RP/forge history; also chat + forge |
| Llama-3.1-8B-ArliAI-RPMax-v1.3.Q4_K_M | 32768 | [name] explicit RP |
| L3-8B-Lunaris-v1.Q4_K_M | 8192 | [name] weak |
| L3-Dark-Planet-8B-HERETIC-…Q4_K_M / Q5_K_M | 8192 | [name]; also uncensored |
| kuno-kunoichi-v1-DPO-v2-SLERP-7B-Q4_K_M-imat | 8192 | [name] |
| Kunoichi-DPO-v2-7B-Q4_K_M-imatrix | 8192 | [name] |
| Noromaid-7B-0.4-DPO.q4_k_m | 32768 | [name] |
| unholy-v2-13b.Q4_K_M | 4096 | [record] Llama-2, 40 KV heads, verified load |
| llama2-13b-tiefighter.Q4_K_M | 4096 | [record] same Llama-2 shape; RP is [name] |
| rp/Fallen-Gemma3-4B-v1.Q4_K_M | 32768 | [record] rp/ folder; also small/fast |
| Gemmasutra-Small-4B-v1a-Q5_K_M | 8192 | [name]; also small |
| Gemmasutra-Mini-2B-v1-Q4_K_M / Q5_K_M | 8192 | [name]; also small |
| sex_roleplay-3.2-1b-q4_k_m-imat | 32768 | [name] explicit; 1B, expect 1B limits |
| muse-525m-aidungeon-Q8_0 | 2048 | [record] 525M, 2048-trained; novelty/fastest |

### Chat / companion

| Model | Ctx | Basis |
|---|---:|---|
| Dolphin3.0-Llama3.1-8B-Q5_K_M | 32768 | [name] uncensored-leaning chat; also instruct |
| Llama-3.1-8B-Lexi-Uncensored_V2_Q4 | 32768 | [name] |
| Llama-3.2-3B-shiro.Q4_K_M | 32768 | [name] weak; also small |

Stheno and the abliterated Llama-3.1s are equally plausible here [suggestion];
they sit under RP and instruct respectively so each file has one primary tag.

### Uncensored instruct

| Model | Ctx | Basis |
|---|---:|---|
| qwen3-14b-abliterated-Q4_K_M | 24576 | [name]; auto-shrink expected [record] |
| Gemma4-12B-QAT-Uncensored-HauhauCS-Balanced-Q4_K_M | 8192 | [name]; Gemma4 arch unverified [record] |
| Qwen3-8B-abliterated.Q5_K_M | 32768 | [name] |
| Huihui-Qwen3-8B-abliterated-v2.i1-Q4_K_M | 32768 | [name] |
| meta-llama-3.1-8b-instruct-abliterated.Q4_K_M | 32768 | [name]; forge-adjacent, see below |
| Meta-Llama-3.1-8B-Instruct-abliterated.Q5_K_M | 32768 | [name]; forge-adjacent |
| Qwen3.5-9B-Claude-4.6-HighIQ-INSTRUCT-…Q4_K_M | 32768 | [name]; arch unverified [record] |
| Qwen3.5-9B-The-Defiant-Fable-…Q5_K_M | 32768 | [name]; arch unverified [record] |
| Qwen3.5-9B-Uncensored-HauhauCS-Aggressive-Q4_K_M | 32768 | [name]; arch unverified [record] |
| Qwen3-4B-Hivemind-…Q4_K_M-imat / Q6_K-imat | 32768 | [name]; also small |
| Llama-3.2-3B-Instruct-abliterated.Q4_K_M | 32768 | [name]; also small. Not the fine-tune base — that is HF weights, not GGUF [record] |

"Abliterated/heretic/uncensored" is the uploader's claim [name]. Nobody can
guarantee literally zero refusals under every phrasing — same caveat already
on record for the fine-tune base.

### Thinking / reasoning

| Model | Ctx | Basis |
|---|---:|---|
| deepseek-r1-distill-qwen-14b | 16384 | [name] R1 distill; December OOM was VRAM contention [record] |
| Qwen3.5-9B-Deckard-Claude-DIMOE-…Thinking.i1-Q4_K_M | 32768 | [name]; arch unverified [record] |
| Qwen3.5-2B-Claude-4.6-…THINKING.Q4_K_M | 32768 | [name]; 2B thinking is a curiosity until tried; arch unverified |

### Small / fast

| Model | Ctx | Basis |
|---|---:|---|
| Castor-E4B-v1c Q3/Q4/Q5/Q6/Q8 (5 files) | 32768 | [record] Gemma4 E4B, arch unverified; purpose `?` from name |
| gemma-3-4b-it-heretic-uncensored-abliterated-Extreme.Q4_K_M | 32768 | [name] |
| Gemma-3-it-4B-Uncensored-D_AU-Q4_k_m | 32768 | [name] |
| gemma-3-1b-it-heretic-extreme-…Q4_K_M | 32768 | [name] 0.75 GiB |
| Qwen3.5-4B-Uncensored-HauhauCS-Aggressive-Q4_K_M | 32768 | [name]; arch unverified [record] |
| Qwen2.5-3B-Instruct-abliterated.Q4_K_M | 32768 | [name] |
| Tenet-Qwen2.5-3B-Instruct-Abliterated-Unslop-v1-Q4_K_M | 32768 | [name] |

Small models earn their keep beside other GPU work, for quick tests, and as
draft/utility models [suggestion] — not as 12B replacements.

### Card-forge candidates

Forge reality first [record]: prose+struct roles currently run
`meta-llama-3-1-8b-instruct-abliterated` through Ollama/registry; Stheno was
the earlier prose model and produced the wiki/Reddit junk bug; `card.py` v3
sanitizer is built but not uploaded, at Jimi's word. A GGUF in this picker is
not automatically a forge model — forge use goes through Ollama registration
and `ai-conf` roles.

- Current: the abliterated Llama-3.1-8B line [record].
- Former: Stheno [record], flaw known.
- Plausible to test later [suggestion, untested]: a Qwen3 instruct for the
  struct role, Rocinante/Mag-Mell for prose — only as a deliberate forge pass
  with the regression stories, never a menu-side swap.

### Other project / llm

| Model | Ctx | Basis |
|---|---:|---|
| llm/Qwen3-8B-Hivemind-Inst-Hrtic-Ablit-Uncensored-Q4_K_M-imat | 32768 | [record] llm/ folder, 72 layers [audit]; Jimi said some models are for other local goals — which goal is not on record |

Image folders, safetensors, the `llm/` shards, and strays are out of scope
entirely [record]: never listed, tagged, moved, or touched by the menu.

### Purpose not established — Jimi tags these

| Model | Ctx | Note |
|---|---:|---|
| ggml-model-Q4_K_M | 8192 | Generic filename; identity unknown from name and record |
| Llama3BSNL.Q4_K_M | 32768 | Same size as Tadashinu, hashes differ [record] |
| Llama3Tadashinu.Q4_K_M | 32768 | See above |
| Ministrations-8B-v1-Q4_K_M | 32768 | Name establishes nothing |

Count check: 26 RP/story files (24 rows; Dark Planet and Gemmasutra Mini are
pairs) + 3 chat + 12 instruct (Hivemind 4B ×2) + 3 thinking + 11 small
(Castor ×5) + 1 llm + 4 untagged = **60**. Even so, the tags file should be
generated against `ai-load --list-json` and asserted to cover exactly the
listed paths, not hand-counted from this document.

## Practical notes for the menu

- Tavern context must match the loaded model [record] — the biggest daily
  gotcha is leaving 16384 set for a 4096 Llama-2, or 4096 set for a 32768 12B.
- 8192-capped models (Gemma2 class, Kunoichi, Lunaris, Dark Planet,
  Gemmasutra, Gemma4-12B nominal) are short-session models whatever their
  quality [record: listing/audit].
- First experiments worth one load each [suggestion]: one Qwen3.5 and one
  Gemma4, purely to prove or kill the architecture caveat; then the five
  Nemo siblings as a taste test with the same opening scene.

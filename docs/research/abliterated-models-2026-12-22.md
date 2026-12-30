# Abliterated / uncensored models for selekta — 2026-12-22

Hardware: RTX 3060 12GB, KoboldCpp GGUF, SillyTavern RP + ai-bedtime narration.
Sizes/contexts below are from HF repo pages/model cards checked 2026-12-22 unless
labeled estimate/inference. VRAM fit assumes q8 KV cache (ai-load default) and
24k-ish context unless noted; file size alone is not VRAM.

## Ranked shortlist (fits 12GB)

### 1. Rocinante-12B-v1.1 Q5_K_M — keep, archive first
- Repo: `TheDrummer/Rocinante-12B-v1.1-GGUF`, Q5_K_M file 8.13 GB (Q4_K_M 6.96 GB).
- Base: Mistral Nemo 12B merge/fine-tune by TheDrummer (RP tune, not a pure
  abliteration). GGUF header context 1,024,000 (Nemo rope); practical on
  selekta 24,576 verified live Dec 14.
- Why #1: already proven as the ai-bedtime narrator; known quantity beats
  benchmark claims. Inference: prose voice is the asset, not raw smarts.

### 2. Huihui-Qwen3-14B-abliterated-v2 Q4_K_M — best general uncensored
- Abliterated by huihui-ai from `Qwen/Qwen3-14B`; GGUF by mradermacher:
  `mradermacher/Huihui-Qwen3-14B-abliterated-v2-GGUF`, Q4_K_M 9.1 GB,
  Q5_K_M 10.6 GB (Q5 leaves little KV room on 12GB — expect context shrink).
- Context 40,960 (config.json max_position_embeddings). Apache-2.0.
- Also bartowski quants of v1: `bartowski/huihui-ai_Qwen3-14B-abliterated-GGUF`
  Q4_K_M 9.00 GB. Prefer v2 (huihui's own improvement note).
- Note: Qwen = Chinese lab → the family the Dec 2026 TRACE Act discussion
  targets (see policing). That argues for archiving this one, not deleting it.

### 3. Gemma4-12B-QAT-Uncensored-HauhauCS-Balanced Q4_K_M — current-gen, trial first
- Repo: `HauhauCS/Gemma4-12B-QAT-Uncensored-HauhauCS-Balanced`, single
  Q4_K_M file 6.87 GB (7,381,381,760 bytes; sha256
  59656d7494d6376ca97e9e20b64ea2e16cd97f12ec6d47bfccba91cb785b5134 per
  third-party file listing — verify against HF LFS oid before trusting).
- Base: Google Gemma 4 12B QAT; uncensored by HauhauCS; card claims
  0/465 refusals (creator claim, not independently verified here).
- Native context 262,144, BUT Gemma4 KV cache is heavy: third-party
  estimates put 8k context at ~13 GiB total with f16 KV. With q8 KV it may
  fit 12GB at modest context — estimate, unverified on selekta.
  KoboldCpp gemma4 arch support also unverified. Trial before relying on it;
  do not delete a keeper to make room until it loads and narrates well.
- Nov 2026 roundups name this the best 8–12GB uncensored pick (secondary
  source, treat as opinion).

### 4. UnslopNemo-12B-v4.1 Q5_K_M / Q4_K_M — keep one copy
- `mradermacher/UnslopNemo-12B-v4.1-i1-GGUF`: i1-Q4_K_M 7.6 GB,
  i1-Q5_K_M 8.8 GB. Base TheDrummer/UnslopNemo-12B-v4.1 (Mistral Nemo RP).
- Overlaps Rocinante's job. Keep whichever voice Jimi prefers; archiving
  both is cheap insurance, keeping both on the SSD is optional.

### 5. Huihui-gemma-4-12B-it-abliterated (mradermacher i1) — alternative Gemma4
- `mradermacher/Huihui-gemma-4-12B-it-abliterated-i1-GGUF`: i1-Q4_K_M
  7.5 GB, i1-Q5_K_M ~8.8 GB (card truncated in search; verify on page).
- Abliterated by huihui-ai from google/gemma-4-12B-it. Same KV/arch
  caveats as #3. Pick ONE Gemma4 to archive, not both.

### 6. Llama-3.2-3B-Instruct-abliterated Q8_0 — tiny insurance + fine-tune base
- Abliterated by huihui-ai from meta-llama/Llama-3.2-3B-Instruct.
  GGUF: `mradermacher/Llama-3.2-3B-Instruct-abliterated-GGUF` Q8_0 3.58 GB,
  Q5_K_M 2.41 GB. Context 128k (Llama 3.2 spec; not re-verified here).
- Already his ELI10 QLoRA base. Small enough to never be the space problem.

## Keep vs delete (current known keepers)

| Model | Verdict | Reason |
|---|---|---|
| Rocinante-12B Q5 | KEEP + archive | Bedtime default, proven |
| UnslopNemo-12B | KEEP one quant | RP alternate; delete duplicate quants |
| qwen3-14b abliterated | KEEP + archive | Best general uncensored; TRACE-target family |
| huihui Llama-3.2-3B | KEEP | 3.6 GB, fine-tune base |
| Stheno-8B | KEEP only for forge role | Old Llama-3 gen; known junk-voice flaw; re-downloadable from multiple mirrors (inference) |
| Unholy-v2-13B | DELETE candidate | 4096 ctx only, superseded by Rocinante/Unslop/Qwen; archive first only if sentimental |

General rule (inference): duplicate quants of the same model are the first
deletes; one Q4/Q5 per model is enough. Anything with many mirrors
(mradermacher/bartowski/RichardErkhov/QuantFactory) is re-downloadable
today; single-author RP tunes (TheDrummer) are the fragile ones.

## Policing: record vs rumor (as of 2026-12-22)

Record:
- HF content policy (effective 2025-04-10) does not ban abliterated/
  uncensored models as a class; it restricts content categories (malware/
  unauthorized access, non-consensual sexual content, CSAM). Enforcement
  is report-driven, case-by-case: gating, unranking, disabling.
  Sources: presenc.ai research summary (Nov 13, 2026);
  https://presenc.ai/research/huggingface-content-policy-enforcement-2026
- Oct 2026: HF disabled one GLM-5.3 derivative explicitly marketed
  "abliterated for offensive cyber." Two other repos (incl.
  huihui-ai Kimi-K2.7-Code abliterated GGUF) returned 404 around Oct 23;
  cause unconfirmed (platform vs author). Thousands of abliterated repos
  remained listed; counts cited range 6,500+ tagged (Transformer, July)
  to ~28k named/tagged. No platform-wide purge documented.
  Sources: https://deepentresearch.com/en/journal/uncensored-ai-model-removal ,
  https://ExplicitList.com/news/hugging-face-uncensored-models-scrutiny/
- NVIDIA agreed 2026-09-03 to acquire Hugging Face for ~$12.93B; not
  closed, expected H1 2027 pending approvals. Public statements pledge
  HF stays an open platform; nothing specific on uncensored models.
  Source: https://techcrunch.com/2026/09/03/nvidia-confirms-it-will-buy-hugging-face-for-12-9-billion/
- US law: no federal statute names abliteration (Nov 2026 survey:
  https://abliteration.org/magazine/law/us/ ). BUT the TRACE Act
  (H.R. 11301, introduced 2026-12-09 by Gottheimer/Moolenaar, referred to
  Energy & Commerce, no hearing/vote as of Dec 16) would require platforms
  serving US users to collect identity + log downloads/uploads of
  "covered models": foundation models from foreign entities of concern
  (China labs: Qwen, DeepSeek, Kimi, GLM) above a Commerce-set size
  threshold, their derivatives (fine-tune/merge/quantize — explicitly
  including abliterated GGUFs), and safeguard-removal tools. It is a
  registration/KYC bill, not a ban, and not law. It dies with the 119th
  Congress unless reintroduced in 2027.
  Sources: https://openagents.org/blog/posts/2026-12-13-open-weight-ai-bills-trace-safe-act ,
  https://www.technicalprepper.com/posts/trace-act-open-weight-models-explained/
- SAFE AI Act: discussion draft only (Dec 2, 2026), frontier-lab focused.

Rumor vs reality: "the government will police abliterated models" is
partly real but narrower than the rumor — the live pressure is (a) HF
case-by-case takedowns of cyber-marketed builds, (b) possible future
ID/logging for Chinese-origin model downloads, (c) ownership change at
HF. Nothing found bans possessing/running abliterated models locally, and
US/EU-origin bases (Mistral, Gemma, Llama) sit outside TRACE's foreign-
entity trigger as introduced. Inference: the realistic risk is friction
and disappearance of specific repos, not confiscation — which is exactly
what a local archive solves.

## Preservation: minimal insurance set

Archive offline (external drive / storage unit drive), one file each:
1. Rocinante-12B-v1.1-Q5_K_M.gguf — 8.13 GB
2. Huihui-Qwen3-14B-abliterated-v2 Q4_K_M — 9.1 GB
3. Gemma4-12B-QAT-Uncensored-HauhauCS-Balanced-Q4_K_M.gguf — 6.87 GB
   (only after it loads in KoboldCpp; else swap in UnslopNemo Q5 8.8 GB)
4. Llama-3.2-3B-Instruct-abliterated Q8_0 — 3.58 GB
Total ≈ 27.7 GB. Bare minimum (1+2) ≈ 17.2 GB.
Also archive: ai-bedtime/ai-load scripts + this file + model cards
(README/config) so future-you knows templates/samplers.

Verify hashes:
- On selekta: `sha256sum *.gguf > SHA256SUMS` in the archive folder.
- After copying: `sha256sum -c SHA256SUMS` on the destination.
- Cross-check against HF: each LFS file's oid on the repo files page is
  its sha256; `hf download` also verifies during download.
- Re-verify after any drive move; keep two copies if the drive is old.

## Sources
- https://huggingface.co/bartowski/huihui-ai_Qwen3-14B-abliterated-GGUF/blob/main/README.md
- https://huggingface.co/mradermacher/Huihui-Qwen3-14B-abliterated-v2-GGUF
- https://huggingface.co/HauhauCS/Gemma4-12B-QAT-Uncensored-HauhauCS-Balanced/blob/main/README.md
- https://huggingface.co/mradermacher/Huihui-gemma-4-12B-it-abliterated-i1-GGUF/blob/main/README.md
- https://huggingface.co/mradermacher/UnslopNemo-12B-v4.1-i1-GGUF
- https://huggingface.co/TheDrummer/Rocinante-12B-v1.1-GGUF/blob/main/Rocinante-12B-v1.1-Q2_K.gguf
- https://huggingface.co/mradermacher/Llama-3.2-3B-Instruct-abliterated-i1-GGUF/blob/main/README.md
- https://freakyjolly.com/best-uncensored-local-llms/
- Policing sources inline above.
